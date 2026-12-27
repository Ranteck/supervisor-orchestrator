import ast
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
SCRIPTS_DIR = TESTS.parent / "skills" / "supervisar" / "scripts"
ORCA_SCRIPTS_DIR = TESTS.parent.parent / "supervisar-orca" / "scripts"
CONTROL_PY = SCRIPTS_DIR / "control.py"


class ControlTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

        self.repo = self.base / "repo"
        self.repo.mkdir()
        self._git(self.repo, "init", "-q", "-b", "main")
        self._git(self.repo, "config", "user.name", "Fixture")
        self._git(self.repo, "config", "user.email", "fixture@example.test")
        self._git(self.repo, "commit", "-q", "--allow-empty", "-m", "init")

        self.wt = self.base / "wt"
        self._git(self.repo, "worktree", "add", "-q", "-b", "feat/demo", str(self.wt))

        self.other_repo = self.base / "other"
        self.other_repo.mkdir()
        self._git(self.other_repo, "init", "-q", "-b", "main")
        self._git(self.other_repo, "config", "user.name", "Fixture")
        self._git(self.other_repo, "config", "user.email", "fixture@example.test")
        self._git(self.other_repo, "commit", "-q", "--allow-empty", "-m", "other")

        self.sup_dir = self.repo / ".git" / "supervisar"
        self.sup_dir.mkdir(parents=True, exist_ok=True)
        (self.sup_dir / "run").write_text("run_sup\n", encoding="utf-8")

        self.other_sup_dir = self.other_repo / ".git" / "supervisar"
        self.other_sup_dir.mkdir(parents=True, exist_ok=True)
        (self.other_sup_dir / "run").write_text("run_other\n", encoding="utf-8")

        self.orca_dir = self.base / "orca_bin"
        self.orca_dir.mkdir()
        self.inbox_file = self.base / "inbox.json"
        self.inbox_file.write_text(json.dumps([]), encoding="utf-8")
        self.orca = self.orca_dir / "orca"
        self.orca.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys\n"
            "from pathlib import Path\n"
            "args = sys.argv[1:]\n"
            "if os.environ.get('CONTROL_FAIL_ORCA') == '1':\n"
            "    print(json.dumps({'ok': False, 'error': {'code': 'orca_down'}}))\n"
            "    sys.exit(1)\n"
            "if args[:2] == ['orchestration', 'inbox']:\n"
            "    msgs = json.loads(Path(os.environ['CONTROL_INBOX']).read_text(encoding='utf-8'))\n"
            "    print(json.dumps({'id': 'req_1', 'ok': True, 'result': {'messages': msgs}}))\n"
            "    sys.exit(0)\n"
            "print(json.dumps({'ok': False, 'error': {'code': 'unexpected'}}))\n"
            "sys.exit(1)\n",
            encoding="utf-8",
        )
        self.orca.chmod(0o755)

        self._old_path = os.environ.get("PATH", "")
        self._old_inbox = os.environ.get("CONTROL_INBOX")
        self._old_fail = os.environ.get("CONTROL_FAIL_ORCA")
        os.environ["PATH"] = f"{self.orca_dir}:{self._old_path}"
        os.environ["CONTROL_INBOX"] = str(self.inbox_file)
        os.environ.pop("CONTROL_FAIL_ORCA", None)
        self.addCleanup(self._restore_env)

    def _restore_env(self):
        os.environ["PATH"] = self._old_path
        if self._old_inbox is None:
            os.environ.pop("CONTROL_INBOX", None)
        else:
            os.environ["CONTROL_INBOX"] = self._old_inbox
        if self._old_fail is None:
            os.environ.pop("CONTROL_FAIL_ORCA", None)
        else:
            os.environ["CONTROL_FAIL_ORCA"] = self._old_fail

    @staticmethod
    def _git(cwd, *args):
        subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True)

    @staticmethod
    def _import_control():
        if str(SCRIPTS_DIR) not in sys.path:
            sys.path.insert(0, str(SCRIPTS_DIR))
        import control  # noqa: E402
        return control

    def _set_messages(self, messages):
        self.inbox_file.write_text(json.dumps(messages), encoding="utf-8")

    def _write_respuestas(self, entries):
        reg = self.sup_dir / "respuestas.jsonl"
        reg.write_text(
            "".join(
                (entry if isinstance(entry, str) else json.dumps(entry, ensure_ascii=False)) + "\n"
                for entry in entries
            ),
            encoding="utf-8",
        )

    def test_carpeta_resuelve_git_common_dir_desde_repo_y_worktree(self):
        control = self._import_control()
        esperada = (self.repo / ".git" / "supervisar").resolve()
        self.assertEqual(control.carpeta(self.repo).resolve(), esperada)
        self.assertEqual(control.carpeta(str(self.wt)).resolve(), esperada)
        self.assertIsInstance(control.carpeta(self.repo), Path)

        fuera = self.base / "no_git"
        fuera.mkdir()
        for bad in (fuera, self.base / "no_existe"):
            with self.subTest(bad=bad):
                with self.assertRaises(Exception):
                    control.carpeta(bad)

    def test_agregar_escribe_bajo_flock_sin_mezclar_concurrencia(self):
        control = self._import_control()
        carpeta = self.base / "estado_dir"
        total = 40

        def worker(i):
            control.agregar(carpeta, "eventos.jsonl", {"idx": i, "texto": f"línea ñ {i}"})

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(worker, range(total)))

        archivo = carpeta / "eventos.jsonl"
        self.assertTrue(archivo.is_file())
        leidos = [json.loads(line) for line in archivo.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(leidos), total)
        self.assertEqual({item["idx"] for item in leidos}, set(range(total)))

        source = CONTROL_PY.read_text(encoding="utf-8")
        self.assertIn("fcntl.flock", source)

        for bad_name in ("../escape.jsonl", "/tmp/abs.jsonl", "", "."):
            with self.subTest(bad_name=bad_name):
                with self.assertRaises(Exception):
                    control.agregar(carpeta, bad_name, {"ok": True})

    def test_respuesta_de_denis_canales_validos_y_normalizacion(self):
        control = self._import_control()
        casos = [
            ("panel", "a", "a"),
            ("bot", "b) Exportar", "b"),
            ("supervisor", "A) Continuar", "a"),
            ("panel", "Exportar", "b"),
            ("bot", "definitiva: a)", "a"),
            ("supervisor", "Definitiva: b) Exportar", "b"),
        ]
        for idx, (canal, body, esperado) in enumerate(casos, start=1):
            qid = f"msg_q_{idx}"
            rid = f"msg_r_{idx}"
            self._set_messages([
                {
                    "id": qid,
                    "created_at": "2026-12-20T10:00:00Z",
                    "subject": "pregunta: ¿Qué hacemos?",
                    "body": "opciones: a) Continuar · b) Exportar",
                    "from_handle": "term_orq",
                    "to_handle": "run:run_sup",
                },
                {
                    "id": rid,
                    "created_at": "2026-12-20T10:01:00Z",
                    "subject": "Re: ¿Qué hacemos?",
                    "body": body,
                    "from_handle": "term_sup",
                    "to_handle": "run:run_orq",
                    "thread_id": qid,
                },
            ])
            self._write_respuestas([{"reply_id": rid, "canal": canal}])
            with self.subTest(canal=canal, body=body):
                self.assertEqual(control.respuesta_de_denis(self.repo, qid), esperado)
                self.assertEqual(control.respuesta_de_denis(self.wt, qid), esperado)

    def test_respuesta_de_denis_rechaza_reglas_y_decision(self):
        control = self._import_control()
        self._set_messages([
            {
                "id": "msg_q_reglas",
                "created_at": "2026-12-20T10:00:00Z",
                "subject": "pregunta: ¿Reglas?",
                "body": "opciones: a) sí · b) no",
                "from_handle": "term_orq",
                "to_handle": "run:run_sup",
            },
            {
                "id": "msg_r_reglas",
                "created_at": "2026-12-20T10:01:00Z",
                "subject": "Re: ¿Reglas?",
                "body": "a",
                "from_handle": "term_sup",
                "to_handle": "run:run_orq",
                "thread_id": "msg_q_reglas",
            },
            {
                "id": "msg_q_dec",
                "created_at": "2026-12-20T10:02:00Z",
                "subject": "pregunta: ¿Decisión?",
                "body": "opciones: a) sí · b) no",
                "from_handle": "term_orq",
                "to_handle": "run:run_sup",
            },
            {
                "id": "msg_dec_only",
                "created_at": "2026-12-20T10:03:00Z",
                "subject": "decisión: msg_q_dec",
                "body": "a) sí",
                "from_handle": "term_orq",
                "to_handle": "run:run_sup",
            },
        ])
        self._write_respuestas([{"reply_id": "msg_r_reglas", "canal": "reglas"}])
        self.assertIsNone(control.respuesta_de_denis(self.repo, "msg_q_reglas"))
        self.assertIsNone(control.respuesta_de_denis(self.repo, "msg_q_dec"))

    def test_respuesta_de_denis_conflicto_con_y_sin_definitiva(self):
        control = self._import_control()
        base_msgs = [
            {
                "id": "msg_q",
                "created_at": "2026-12-20T10:00:00Z",
                "subject": "pregunta: ¿Formato?",
                "body": "opciones: a) CSV · b) JSON",
                "from_handle": "term_orq",
                "to_handle": "run:run_sup",
            },
            {
                "id": "msg_r1",
                "created_at": "2026-12-20T10:01:00Z",
                "subject": "Re: ¿Formato?",
                "body": "a) CSV",
                "from_handle": "term_sup",
                "to_handle": "run:run_orq",
                "thread_id": "msg_q",
            },
            {
                "id": "msg_dec",
                "created_at": "2026-12-20T10:02:00Z",
                "subject": "decisión: msg_q",
                "body": "b) JSON",
                "from_handle": "term_orq",
                "to_handle": "run:run_sup",
            },
        ]
        self._set_messages(base_msgs)
        self._write_respuestas([{"reply_id": "msg_r1", "canal": "panel"}])
        self.assertIsNone(control.respuesta_de_denis(self.repo, "msg_q"))

        with_def = [
            *base_msgs,
            {
                "id": "msg_def",
                "created_at": "2026-12-20T10:03:00Z",
                "subject": "Re: ¿Formato?",
                "body": "definitiva: b) JSON",
                "from_handle": "term_sup",
                "to_handle": "run:run_orq",
                "thread_id": "msg_q",
            },
        ]
        self._set_messages(with_def)
        self._write_respuestas([
            {"reply_id": "msg_r1", "canal": "panel"},
            {"reply_id": "msg_def", "canal": "panel"},
        ])
        self.assertEqual(control.respuesta_de_denis(self.repo, "msg_q"), "b")

        # definitiva enviada por reglas no cuenta
        self._write_respuestas([
            {"reply_id": "msg_r1", "canal": "panel"},
            {"reply_id": "msg_def", "canal": "reglas"},
        ])
        self.assertIsNone(control.respuesta_de_denis(self.repo, "msg_q"))

    def test_respuesta_de_denis_reemplazo_y_anulacion_ganan_a_definitiva(self):
        control = self._import_control()
        self._set_messages([
            {
                "id": "msg_q_reemp",
                "created_at": "2026-12-20T10:00:00Z",
                "subject": "pregunta: ¿Vieja?",
                "body": "opciones: a) sí · b) no",
                "from_handle": "term_orq",
                "to_handle": "run:run_sup",
            },
            {
                "id": "msg_r_def1",
                "created_at": "2026-12-20T10:01:00Z",
                "subject": "Re: ¿Vieja?",
                "body": "definitiva: a)",
                "from_handle": "term_sup",
                "to_handle": "run:run_orq",
                "thread_id": "msg_q_reemp",
            },
            {
                "id": "msg_q_nueva",
                "created_at": "2026-12-20T10:02:00Z",
                "subject": "pregunta: ¿Nueva? (reemplaza a msg_q_reemp)",
                "body": "opciones: a) sí · b) no",
                "from_handle": "term_orq",
                "to_handle": "run:run_sup",
            },
            {
                "id": "msg_r_nueva",
                "created_at": "2026-12-20T10:03:00Z",
                "subject": "Re: ¿Nueva?",
                "body": "b",
                "from_handle": "term_sup",
                "to_handle": "run:run_orq",
                "thread_id": "msg_q_nueva",
            },
            {
                "id": "msg_q_anul",
                "created_at": "2026-12-20T10:04:00Z",
                "subject": "pregunta: ¿Anulada?",
                "body": "opciones: a) sí · b) no",
                "from_handle": "term_orq",
                "to_handle": "run:run_sup",
            },
            {
                "id": "msg_r_def2",
                "created_at": "2026-12-20T10:05:00Z",
                "subject": "Re: ¿Anulada?",
                "body": "definitiva: a)",
                "from_handle": "term_sup",
                "to_handle": "run:run_orq",
                "thread_id": "msg_q_anul",
            },
            {
                "id": "msg_anul",
                "created_at": "2026-12-20T10:06:00Z",
                "subject": "decisión: msg_q_anul",
                "body": "anulada: ya no aplica",
                "from_handle": "term_orq",
                "to_handle": "run:run_sup",
            },
        ])
        self._write_respuestas([
            {"reply_id": "msg_r_def1", "canal": "panel"},
            {"reply_id": "msg_r_nueva", "canal": "bot"},
            {"reply_id": "msg_r_def2", "canal": "supervisor"},
        ])
        self.assertIsNone(control.respuesta_de_denis(self.repo, "msg_q_reemp"))
        self.assertEqual(control.respuesta_de_denis(self.repo, "msg_q_nueva"), "b")
        self.assertIsNone(control.respuesta_de_denis(self.repo, "msg_q_anul"))

    def test_respuesta_de_denis_otro_proyecto_y_registro_a_medias(self):
        control = self._import_control()
        self._set_messages([
            {
                "id": "msg_q_other_inbox",
                "created_at": "2026-12-20T10:00:00Z",
                "subject": "pregunta: ¿Otro proyecto?",
                "body": "opciones: a) sí · b) no",
                "from_handle": "term_other",
                "to_handle": "run:run_other",
            },
            {
                "id": "msg_r_other_inbox",
                "created_at": "2026-12-20T10:01:00Z",
                "subject": "Re: ¿Otro proyecto?",
                "body": "a",
                "from_handle": "term_sup",
                "to_handle": "run:run_other_orq",
                "thread_id": "msg_q_other_inbox",
            },
            {
                "id": "msg_alta_other",
                "created_at": "2026-12-20T10:02:00Z",
                "subject": "alta: intent/x/intent.md",
                "body": f"proyecto: {self.other_repo} · rama: feat/x · run: run_x",
                "from_handle": "term_other_wt",
                "to_handle": "run:run_sup",
            },
            {
                "id": "msg_q_other_alta",
                "created_at": "2026-12-20T10:03:00Z",
                "subject": "pregunta: ¿Otra repo?",
                "body": "opciones: a) sí · b) no",
                "from_handle": "term_other_wt",
                "to_handle": "run:run_sup",
            },
            {
                "id": "msg_r_other_alta",
                "created_at": "2026-12-20T10:04:00Z",
                "subject": "Re: ¿Otra repo?",
                "body": "a",
                "from_handle": "term_sup",
                "to_handle": "run:run_x",
                "thread_id": "msg_q_other_alta",
            },
            {
                "id": "msg_q_medias",
                "created_at": "2026-12-20T10:05:00Z",
                "subject": "pregunta: ¿A medias?",
                "body": "opciones: a) sí · b) no",
                "from_handle": "term_orq",
                "to_handle": "run:run_sup",
            },
            {
                "id": "msg_r_medias",
                "created_at": "2026-12-20T10:06:00Z",
                "subject": "Re: ¿A medias?",
                "body": "a",
                "from_handle": "term_sup",
                "to_handle": "run:run_orq",
                "thread_id": "msg_q_medias",
            },
        ])
        self._write_respuestas([
            {"reply_id": "msg_r_other_inbox", "canal": "panel"},
            {"reply_id": "msg_r_other_alta", "canal": "panel"},
            '{"reply_id": "msg_r_medias", "canal":',
        ])
        (self.other_sup_dir / "respuestas.jsonl").write_text(
            json.dumps({"reply_id": "msg_r_other_inbox", "canal": "panel"}) + "\n",
            encoding="utf-8",
        )

        # Otro proyecto (otro inbox o alta en otra repo)
        self.assertIsNone(control.respuesta_de_denis(self.repo, "msg_q_other_inbox"))
        self.assertIsNone(control.respuesta_de_denis(self.repo, "msg_q_other_alta"))
        # Registro a medias (línea truncada)
        self.assertIsNone(control.respuesta_de_denis(self.repo, "msg_q_medias"))

        # Sin respuestas.jsonl también devuelve None
        (self.sup_dir / "respuestas.jsonl").unlink()
        self.assertIsNone(control.respuesta_de_denis(self.repo, "msg_q_medias"))

    def test_docstring_documenta_tanda_y_contratos(self):
        tree = ast.parse(CONTROL_PY.read_text(encoding="utf-8"))
        doc = ast.get_docstring(tree) or ""
        for token in ("tanda:", "carpeta", "agregar", "respuesta_de_denis", "fcntl.flock"):
            self.assertIn(token, doc)

    def test_estado_y_responder_no_importan_control_ni_modulos_nuevos(self):
        stdlib = sys.stdlib_module_names
        for nombre in ("estado", "responder"):
            canonico = SCRIPTS_DIR / nombre
            copia = ORCA_SCRIPTS_DIR / nombre
            self.assertTrue(copia.is_file(), f"falta copia {copia}")
            self.assertEqual(canonico.read_bytes(), copia.read_bytes(), f"{nombre} difiere en supervisar-orca")
            tree = ast.parse(canonico.read_text(encoding="utf-8"))
            imported = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    imported.update(alias.name.split(".")[0] for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imported.add(node.module.split(".")[0])
            self.assertNotIn("control", imported)
            self.assertEqual(imported - stdlib, set(), f"{nombre} importa módulos fuera de stdlib: {imported - stdlib}")

    def test_carpeta_control_usa_supervisar_control_dir_si_esta(self):
        import hashlib
        control = self._import_control()
        common = (self.repo / ".git").resolve()
        key = hashlib.sha256(os.fsencode(common)).hexdigest()
        custom = self.base / "custom-control"
        old = os.environ.get("SUPERVISAR_CONTROL_DIR")
        os.environ["SUPERVISAR_CONTROL_DIR"] = str(custom)
        try:
            self.assertEqual(control.carpeta_control(common), custom / "repos" / key)
        finally:
            if old is None:
                os.environ.pop("SUPERVISAR_CONTROL_DIR", None)
            else:
                os.environ["SUPERVISAR_CONTROL_DIR"] = old

    def test_respuesta_de_denis_estricta(self):
        control = self._import_control()
        aceptadas = [
            ("opciones: a) Continuar (recomendada) · b) Rechazar", "a", "a"),
            ("opciones: a) Continuar (recomendada) · b) Rechazar", "a)", "a"),
            ("opciones: a) Continuar (recomendada) · b) Rechazar", "a.", "a"),
            ("opciones: a) Continuar (recomendada) · b) Rechazar", "A", "a"),
            ("opciones: a) Continuar (recomendada) · b) Rechazar", "a) Continuar", "a"),
            ("opciones: a) Continuar (recomendada) · b) Rechazar", "a) Continuar (recomendada)", "a"),
            ("opciones: a) Continuar [recomendado] · b) Rechazar", "a) Continuar [recomendado]", "a"),
            ("opciones: a) Continuar (recomendada) · b) Rechazar", "Continuar", "a"),
            ("opciones: a) Continuar (recomendada) · b) Rechazar", "Continuar (recomendada)", "a"),
            ("opciones: a) Continuar (recomendada) · b) Rechazar", "definitiva: a)", "a"),
            ("opciones: a) Continuar (recomendada) · b) Rechazar", "definitiva: a) Continuar", "a"),
            ("opciones: a) Continuar (recomendada) · b) Rechazar", "definitiva: a) Continuar (recomendada)", "a"),
            ("opciones: a) Continuar (recomendada) · b) Rechazar", "definitiva: Continuar", "a"),
            ("opciones: a) CSV (UTF-8) · b) JSON", "a) CSV (UTF-8)", "a"),
            ("opciones: a) CSV (UTF-8) · b) JSON", "CSV (UTF-8)", "a"),
        ]
        for idx, (q_body, r_body, esperado) in enumerate(aceptadas, start=1):
            qid, rid = f"msg_qe_{idx}", f"msg_re_{idx}"
            self._set_messages([
                {
                    "id": qid, "created_at": "2026-12-20T10:00:00Z",
                    "subject": "pregunta: ¿Autorizás?", "body": q_body,
                    "from_handle": "term_orq", "to_handle": "run:run_sup",
                },
                {
                    "id": rid, "created_at": "2026-12-20T10:01:00.250Z",
                    "subject": "Re: ¿Autorizás?", "body": r_body,
                    "from_handle": "term_sup", "to_handle": "run:run_orq", "thread_id": qid,
                },
            ])
            self._write_respuestas([{"reply_id": rid, "canal": "panel"}])
            with self.subTest(caso="aceptada", body=r_body):
                self.assertEqual(control.respuesta_de_denis(self.repo, qid, estricta=True), esperado)
                self.assertEqual(
                    control.respuesta_de_denis_con_fecha(self.repo, qid, estricta=True),
                    (esperado, "2026-12-20T10:01:00.250Z"),
                )

        rechazadas = [
            ("opciones: a) Continuar (recomendada) · b) Rechazar", "a, pero todavía no"),
            ("opciones: a) Continuar (recomendada) · b) Rechazar", "a - no, mejor no"),
            ("opciones: a) Continuar (recomendada) · b) Rechazar", "a) Continuar, pero todavía no"),
            ("opciones: a) Continuar (recomendada) · b) Rechazar", "a. pero no"),
            ("opciones: a) Continuar (recomendada) · b) Rechazar", "definitiva: a, pero todavía no"),
            ("opciones: a) Continuar (recomendada) · b) Rechazar", "definitiva: a - no, mejor no"),
            ("opciones: a) Continuar (recomendada) · b) Rechazar", "a) Continuar (extra)"),
            ("opciones: a) Autorizar · b) Rechazar", "dale"),
            ("opciones: a) Autorizar · b) Rechazar", "a) Autorizar, dale"),
            ("sin opciones", "sí"),
        ]
        for idx, (q_body, r_body) in enumerate(rechazadas, start=1):
            qid, rid = f"msg_qr_{idx}", f"msg_rr_{idx}"
            self._set_messages([
                {
                    "id": qid, "created_at": "2026-12-20T10:00:00Z",
                    "subject": "pregunta: ¿Autorizás?", "body": q_body,
                    "from_handle": "term_orq", "to_handle": "run:run_sup",
                },
                {
                    "id": rid, "created_at": "2026-12-20T10:01:00Z",
                    "subject": "Re: ¿Autorizás?", "body": r_body,
                    "from_handle": "term_sup", "to_handle": "run:run_orq", "thread_id": qid,
                },
            ])
            self._write_respuestas([{"reply_id": rid, "canal": "panel"}])
            with self.subTest(caso="rechazada", body=r_body):
                self.assertIsNone(control.respuesta_de_denis(self.repo, qid, estricta=True))

        # Sin estricta sigue aceptando matices (usado por las preguntas de una tanda).
        self._set_messages([
            {
                "id": "msg_q_tanda", "created_at": "2026-12-20T10:00:00Z",
                "subject": "pregunta: ¿Formato?", "body": "opciones: a) CSV · b) JSON",
                "from_handle": "term_orq", "to_handle": "run:run_sup",
            },
            {
                "id": "msg_r_tanda", "created_at": "2026-12-20T10:01:00Z",
                "subject": "Re: ¿Formato?", "body": "a, pero con UTF-8",
                "from_handle": "term_sup", "to_handle": "run:run_orq", "thread_id": "msg_q_tanda",
            },
        ])
        self._write_respuestas([{"reply_id": "msg_r_tanda", "canal": "panel"}])
        self.assertEqual(control.respuesta_de_denis(self.repo, "msg_q_tanda"), "a")
        self.assertIsNone(control.respuesta_de_denis(self.repo, "msg_q_tanda", estricta=True))

        # Respuesta posterior de Denis que no elige la misma opción de forma estricta invalida.
        for idx, (r1, r2, esperado_estricto) in enumerate([
            ("a", "no, pará", None),
            ("a", "a, pero todavía no", None),
            ("a", "a) Continuar", "a"),
            ("definitiva: a", "no, pará", None),
            ("definitiva: a", "a, pero mejor no", None),
            ("definitiva: a", "a) Continuar", "a"),
        ], start=1):
            qid = f"msg_qs_{idx}"
            self._set_messages([
                {
                    "id": qid, "created_at": "2026-12-20T10:00:00Z",
                    "subject": "pregunta: ¿Autorizás?", "body": "opciones: a) Continuar · b) Rechazar",
                    "from_handle": "term_orq", "to_handle": "run:run_sup",
                },
                {
                    "id": f"msg_r1_{idx}", "created_at": "2026-12-20T10:01:00Z",
                    "subject": "Re: ¿Autorizás?", "body": r1,
                    "from_handle": "term_sup", "to_handle": "run:run_orq", "thread_id": qid,
                },
                {
                    "id": f"msg_r2_{idx}", "created_at": "2026-12-20T10:02:00Z",
                    "subject": "Re: ¿Autorizás?", "body": r2,
                    "from_handle": "term_sup", "to_handle": "run:run_orq", "thread_id": qid,
                },
            ])
            self._write_respuestas([
                {"reply_id": f"msg_r1_{idx}", "canal": "panel"},
                {"reply_id": f"msg_r2_{idx}", "canal": "panel"},
            ])
            with self.subTest(caso="posterior", r1=r1, r2=r2):
                self.assertEqual(control.respuesta_de_denis(self.repo, qid, estricta=True), esperado_estricto)

    def test_definitiva_vacia_no_cuenta_como_respuesta(self):
        control = self._import_control()
        base = {"from_handle": "term_sup", "to_handle": "run:run_orq", "thread_id": "msg_qv"}
        self._set_messages([
            {"id": "msg_qv", "created_at": "2026-12-20T10:00:00Z", "subject": "pregunta: ¿Seguimos?",
             "body": "sin opciones", "from_handle": "term_orq", "to_handle": "run:run_sup"},
            dict(base, id="msg_v1", created_at="2026-12-20T10:01:00Z", subject="Re: q", body="sí"),
            dict(base, id="msg_v2", created_at="2026-12-20T10:02:00Z", subject="Re: q", body="definitiva:"),
        ])
        self._write_respuestas([{"reply_id": "msg_v1", "canal": "panel"}])
        self.assertEqual(control.respuesta_de_denis(self.repo, "msg_qv"), "sí")

    def test_agregar_separa_linea_sin_salto_y_trunca_si_falla_escritura(self):
        from unittest import mock
        control = self._import_control()
        carpeta = self.base / "r8_dir"
        carpeta.mkdir()
        archivo = carpeta / "reg.jsonl"

        # Sin salto de línea final -> empieza línea nueva.
        archivo.write_bytes(b'{"a":1}')
        control.agregar(carpeta, "reg.jsonl", {"b": 2})
        self.assertEqual(archivo.read_bytes(), b'{"a":1}\n{"b":2}\n')
        lineas = [json.loads(l) for l in archivo.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(lineas, [{"a": 1}, {"b": 2}])

        # Si os.write falla tras escritura parcial, trunca al tamaño original.
        original = archivo.read_bytes()
        real_write = os.write
        llamadas = []

        def failing_write(fd, data):
            llamadas.append(1)
            if len(llamadas) == 1:
                return real_write(fd, bytes(data)[:5])
            raise OSError("disk full")

        with mock.patch("control.os.write", side_effect=failing_write):
            with self.assertRaises(OSError):
                control.agregar(carpeta, "reg.jsonl", {"c": 3})
        self.assertEqual(archivo.read_bytes(), original)

        # Si os.fsync falla tras escribir todo, también trunca al tamaño original.
        with mock.patch("control.os.fsync", side_effect=OSError("io error")):
            with self.assertRaises(OSError):
                control.agregar(carpeta, "reg.jsonl", {"d": 4})
        self.assertEqual(archivo.read_bytes(), original)

        # En archivo vacío que falla al escribir, queda vacío.
        vacio = carpeta / "vacio.jsonl"
        vacio.write_bytes(b"")
        with mock.patch("control.os.write", side_effect=OSError("no space")):
            with self.assertRaises(OSError):
                control.agregar(carpeta, "vacio.jsonl", {"x": 1})
        self.assertEqual(vacio.read_bytes(), b"")


if __name__ == "__main__":
    unittest.main()
