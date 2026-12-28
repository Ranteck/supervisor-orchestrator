import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

# Sin `__pycache__` junto a los scripts cargados, ni desde acá ni desde sus subprocesos.
sys.dont_write_bytecode = True
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

TESTS = Path(__file__).resolve().parent
SCRIPTS_DIR = TESTS.parent / "skills" / "supervisar" / "scripts"
RESPONDER = SCRIPTS_DIR / "responder"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import medidas  # noqa: E402


def _fake_lecturas(condicion="True"):
    """`run-show` y `terminal list` falsos, para cuando `condicion` se cumple."""
    return (
        f'if command in ("orchestration run-show", "terminal list") and {condicion}:\n'
        '    import subprocess, time\n'
        '    slow = json.loads(os.environ.get("FIXTURE_SLOW", "{}")).get(command)\n'
        '    if slow:\n'
        # Un hijo que hereda la salida, como el CLI real detrás de su lanzador.
        '        subprocess.run(["sleep", str(slow)])\n'
        '    if command == "orchestration run-show":\n'
        '        out = os.environ.get("FIXTURE_RUN_SHOW") or json.dumps(\n'
        '            {"ok": True, "result": {"run": {"coordinator_handle": "term_new"}}})\n'
        '    else:\n'
        '        out = os.environ.get("FIXTURE_TERMINALS") or json.dumps(\n'
        '            {"ok": True, "result": {"terminals": [{"handle": "term_new"}], "truncated": False}})\n'
        '        if out.startswith("@"):\n'
        '            out = open(out[1:]).read()\n'
        '    print(out)\n'
        '    sys.exit(int(os.environ.get("FIXTURE_EXIT") or out.startswith(\'{"ok": false\')))\n'
        f'if command == "orchestration inbox" and {condicion}:\n'
        '    import subprocess\n'
        '    slow = json.loads(os.environ.get("FIXTURE_SLOW", "{}")).get(command)\n'
        '    if slow:\n'
        '        subprocess.run(["sleep", str(slow)])\n'
        '    if os.environ.get("FIXTURE_BUZON_CRUDO"):\n'
        '        print(os.environ["FIXTURE_BUZON_CRUDO"])\n'
        '        sys.exit(0)\n'
    )


# `(handle, pane)` de cada mensaje que el buzón falso tiene por defecto.
_PANES = (("term_gone", "tab_gone:leaf_gone"), ("term_new", "tab_new:leaf_new"))


# Corre `responder` con un reloj que salta `FIXTURE_SALTO` segundos en cuanto la respuesta sale.
_CON_RELOJ = (
    "import importlib.machinery, importlib.util, os, sys, time, types\n"
    "loader = importlib.machinery.SourceFileLoader('responder_mod', sys.argv[1])\n"
    "mod = importlib.util.module_from_spec(importlib.util.spec_from_loader('responder_mod', loader))\n"
    "loader.exec_module(mod)\n"
    "def monotonic():\n"
    "    log = os.environ['FIXTURE_LOG']\n"
    "    salio = os.path.exists(log) and '\"reply\"' in open(log).read()\n"
    "    return time.monotonic() + (float(os.environ['FIXTURE_SALTO']) if salio else 0)\n"
    "mod.time = types.SimpleNamespace(monotonic=monotonic)\n"
    "sys.exit(mod.main(sys.argv[2:]))\n"
)


class ResponderTests(unittest.TestCase):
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

        self.worktree = self.base / "wt"
        self._git(self.repo, "worktree", "add", "-q", "-b", "feat/demo", str(self.worktree))

        self.orca_dir = self.base / "orca_bin"
        self.orca_dir.mkdir()
        self.orca = self.orca_dir / "orca"
        shutil.copy2(TESTS / "orca/orca", self.orca)
        script = self.orca.read_text(encoding="utf-8")
        self.orca.write_text(
            script.replace(
                "base = Path(",
                'if command == "orchestration reply" and "--body-file" in args:\n'
                '    idx = args.index("--body-file")\n'
                '    if idx + 1 < len(args) and args[idx + 1] == "-":\n'
                '        Path(os.environ["FIXTURE_REPO"], "reply_stdin.txt").write_bytes(sys.stdin.buffer.read())\n'
                'if command == "orchestration reply" and os.environ.get("FIXTURE_HANG_REPLY") == "1":\n'
                '    import time\n'
                '    time.sleep(5)\n'
                "base = Path(",
                1,
            ),
            encoding="utf-8",
        )
        self.orca.chmod(0o755)

        self.reply_fixture = self.orca_dir / "orchestration-reply.json"
        self._set_reply_payload({"id": "req_orca_1", "ok": True, "result": {"messageId": "msg_reply_1"}})

        self.log = self.base / "orca.log"
        self.env = dict(
            os.environ,
            PATH=f"{self.orca_dir}:{os.environ['PATH']}",
            FIXTURE_LOG=str(self.log),
            FIXTURE_REPO=str(self.base),
            FIXTURE_FAIL="",
        )

    def _git(self, cwd, *args):
        subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)

    def _set_reply_payload(self, payload):
        self.reply_fixture.write_text(json.dumps(payload), encoding="utf-8")

    def _run(self, *args, input_text=None, env=None):
        return subprocess.run(
            [sys.executable, str(RESPONDER), *args],
            input=input_text,
            env=env or self.env,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def _buzon(self, filas, carpeta):
        """Mensajes del buzón falso, del más viejo al más nuevo: `(handle que envió, su pane o None)`."""
        mensajes = [dict(id=f"msg_pane_{n}", created_at=f"2026-01-02T12:00:{n:02}Z", subject="nota", body="",
                         from_handle=handle, **({"sender_pane_key": pane} if pane else {}))
                    for n, (handle, pane) in enumerate(filas)]
        (carpeta / "orchestration-inbox-run_panes.json").write_text(
            json.dumps({"result": {"messages": mensajes}}), encoding="utf-8")

    def _orca_calls(self):
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text(encoding="utf-8").splitlines() if line.strip()]

    def _stderr_events(self, res):
        return [json.loads(line) for line in res.stderr.splitlines() if line.strip()]

    def test_req2_responde_canales_y_resuelve_git_common_dir_desde_worktree(self):
        reg_path = self.repo / ".git/supervisar/respuestas.jsonl"
        for idx, canal in enumerate(("panel", "bot", "supervisor", "reglas"), start=1):
            reply_id = f"msg_r_{idx}"
            self._set_reply_payload({"id": f"req_{idx}", "ok": True, "result": {"messageId": reply_id}})
            proyecto = self.worktree if canal == "supervisor" else self.repo
            cuerpo = f"a) respuesta secreta {idx}"
            res = self._run(
                "--id", f"msg_q_{idx}",
                "--canal", canal,
                "--proyecto", str(proyecto),
                "--body", cuerpo,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            out = json.loads(res.stdout)
            self.assertEqual(out["reply_id"], reply_id)
            self.assertEqual(out["canal"], canal)
            self.assertTrue(out["recorded"])
            events = self._stderr_events(res)
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["code"], "ok")
            self.assertEqual(events[0]["level"], "INFO")
            self.assertNotIn(cuerpo, res.stderr)

        lineas = [json.loads(l) for l in reg_path.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(
            lineas,
            [
                {"reply_id": "msg_r_1", "canal": "panel"},
                {"reply_id": "msg_r_2", "canal": "bot"},
                {"reply_id": "msg_r_3", "canal": "supervisor"},
                {"reply_id": "msg_r_4", "canal": "reglas"},
            ],
        )
        self.assertEqual(
            self._orca_calls()[0],
            ["orchestration", "reply", "--id", "msg_q_1", "--body", "a) respuesta secreta 1", "--json", "--full"],
        )

    def test_req2_dos_replies_a_una_pregunta_quedan_con_su_canal(self):
        self._set_reply_payload({"ok": True, "result": {"messageId": "msg_r1"}})
        r1 = self._run("--id", "msg_q1", "--canal", "bot", "--proyecto", str(self.repo), "--body", "a")
        self.assertEqual(r1.returncode, 0, r1.stderr)

        self._set_reply_payload({"ok": True, "result": {"messageId": "msg_r2"}})
        r2 = self._run("--id", "msg_q1", "--canal", "panel", "--proyecto", str(self.repo), "--body", "b")
        self.assertEqual(r2.returncode, 0, r2.stderr)

        reg_path = self.repo / ".git/supervisar/respuestas.jsonl"
        canales, invalidas = medidas.leer_registro_respuestas(reg_path)
        self.assertEqual(invalidas, 0)
        self.assertEqual(canales, {"msg_r1": "bot", "msg_r2": "panel"})

    def test_req2_body_con_guion_y_body_file_y_stdin(self):
        res_dash = self._run("--id", "msg_q1", "--canal", "panel", "--proyecto", str(self.repo), "--body=--help")
        self.assertEqual(res_dash.returncode, 0, res_dash.stderr)

        body_file = self.base / "cuerpo.txt"
        body_file.write_text("b) usar parquet\n", encoding="utf-8")
        self._set_reply_payload({"ok": True, "result": {"messageId": "msg_r_file"}})
        res_file = self._run(
            "--id", "msg_q2", "--canal", "supervisor", "--proyecto", str(self.repo), "--body-file", str(body_file)
        )
        self.assertEqual(res_file.returncode, 0, res_file.stderr)

        self._set_reply_payload({"ok": True, "result": {"messageId": "msg_r_stdin"}})
        res_stdin = self._run(
            "--id", "msg_q3", "--canal", "bot", "--proyecto", str(self.repo), "--body-file", "-",
            input_text="c) desde stdin\n",
        )
        self.assertEqual(res_stdin.returncode, 0, res_stdin.stderr)

        self.assertEqual(
            self._orca_calls(),
            [
                ["orchestration", "reply", "--id", "msg_q1", "--body=--help", "--json", "--full"],
                ["orchestration", "reply", "--id", "msg_q2", "--body-file", str(body_file), "--json", "--full"],
                ["orchestration", "reply", "--id", "msg_q3", "--body-file", "-", "--json", "--full"],
            ],
        )
        self.assertEqual((self.base / "reply_stdin.txt").read_text(encoding="utf-8"), "c) desde stdin\n")

    def test_req2_registro_sin_permiso_envia_reply_y_sale_con_cero(self):
        if os.geteuid() == 0:
            self.skipTest("root ignora permisos de escritura")
        sup_dir = self.repo / ".git/supervisar"
        sup_dir.mkdir(parents=True, exist_ok=True)
        reg_path = sup_dir / "respuestas.jsonl"
        reg_path.write_text("", encoding="utf-8")
        reg_path.chmod(0o444)
        self.addCleanup(lambda: reg_path.exists() and reg_path.chmod(0o644))

        with self.subTest("archivo_solo_lectura"):
            res = self._run("--id", "msg_q1", "--canal", "panel", "--proyecto", str(self.repo), "--body", "a) sí")
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(len(self._orca_calls()), 1)
            out = json.loads(res.stdout)
            self.assertEqual(out["reply_id"], "msg_reply_1")
            self.assertFalse(out["recorded"])
            events = self._stderr_events(res)
            self.assertEqual(events[0]["level"], "WARNING")
            self.assertEqual(events[0]["code"], "registry_write_failed")
            self.assertEqual(reg_path.read_text(encoding="utf-8"), "")

        reg_path.chmod(0o644)
        reg_path.unlink()
        sup_dir.chmod(0o555)
        self.addCleanup(lambda: sup_dir.exists() and sup_dir.chmod(0o755))
        with self.subTest("directorio_solo_lectura"):
            res = self._run("--id", "msg_q2", "--canal", "bot", "--proyecto", str(self.repo), "--body", "b")
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(len(self._orca_calls()), 2)
            self.assertFalse(reg_path.exists())
            events = self._stderr_events(res)
            self.assertEqual(events[0]["level"], "WARNING")
            self.assertEqual(events[0]["code"], "registry_write_failed")

    def test_req2_reply_fallido_sale_distinto_de_cero_sin_escribir_linea(self):
        env_fail = dict(self.env, FIXTURE_FAIL="orchestration reply")
        res = self._run(
            "--id", "msg_q1", "--canal", "supervisor", "--proyecto", str(self.repo),
            "--body", "texto confidencial", env=env_fail,
        )
        self.assertNotEqual(res.returncode, 0)
        self.assertFalse((self.repo / ".git/supervisar/respuestas.jsonl").exists())
        events = self._stderr_events(res)
        self.assertEqual(events[0]["level"], "ERROR")
        self.assertEqual(events[0]["operation"], "orca orchestration reply")
        self.assertEqual(events[0]["orca_code"], "fixture_error")
        self.assertNotIn("texto confidencial", res.stderr)

        self._set_reply_payload({"id": "req_fail", "ok": False, "error": {"code": "message_not_found"}})
        res_ok_false = self._run("--id", "msg_q1", "--canal", "panel", "--proyecto", str(self.repo), "--body", "a")
        self.assertNotEqual(res_ok_false.returncode, 0)
        self.assertFalse((self.repo / ".git/supervisar/respuestas.jsonl").exists())

    def test_req2_sin_message_id_no_escribe_nada_y_avisa(self):
        for label, payload in (
            ("sin_campo", '{"id": "req_1", "ok": true, "result": {}}'),
            ("vacio", '{"id": "req_2", "ok": true, "result": {"messageId": "  "}}'),
            ("no_json", "not-json"),
        ):
            with self.subTest(case=label):
                self.reply_fixture.write_text(payload, encoding="utf-8")
                res = self._run("--id", "msg_q1", "--canal", "bot", "--proyecto", str(self.repo), "--body", "a")
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertFalse((self.repo / ".git/supervisar/respuestas.jsonl").exists())
                events = self._stderr_events(res)
                self.assertEqual(events[0]["level"], "WARNING")

    def test_req2_req6_linea_corrupta_se_salta_y_cuenta_sin_datos(self):
        sup_dir = self.repo / ".git/supervisar"
        sup_dir.mkdir(parents=True, exist_ok=True)
        reg_path = sup_dir / "respuestas.jsonl"
        reg_path.write_text("{corrupto\n", encoding="utf-8")

        self._set_reply_payload({"ok": True, "result": {"messageId": "msg_r_ok"}})
        res = self._run("--id", "msg_q1", "--canal", "supervisor", "--proyecto", str(self.repo), "--body", "a")
        self.assertEqual(res.returncode, 0, res.stderr)

        canales, invalidas = medidas.leer_registro_respuestas(reg_path)
        self.assertEqual(invalidas, 1)
        self.assertEqual(canales, {"msg_r_ok": "supervisor"})

        mensajes = [
            {
                "id": "msg_q1",
                "subject": "pregunta: ¿Uno?",
                "body": "opciones: a) sí · b) no",
                "from_handle": "term_orq",
                "to_handle": "run:run_sup",
                "created_at": "2026-12-14T10:00:00Z",
            },
            {
                "id": "msg_r_ok",
                "subject": "Re: ¿Uno?",
                "body": "a",
                "from_handle": "term_sup",
                "to_handle": "run:run_demo",
                "thread_id": "msg_q1",
                "created_at": "2026-12-14T10:01:00Z",
            },
            {
                "id": "msg_q2",
                "subject": "pregunta: ¿Dos?",
                "body": "opciones: a) sí · b) no",
                "from_handle": "term_orq",
                "to_handle": "run:run_sup",
                "created_at": "2026-12-14T10:02:00Z",
            },
            {
                "id": "msg_r_sin_dato",
                "subject": "Re: ¿Dos?",
                "body": "b",
                "from_handle": "term_sup",
                "to_handle": "run:run_demo",
                "thread_id": "msg_q2",
                "created_at": "2026-12-14T10:03:00Z",
            },
        ]
        analisis = medidas.analizar_preguntas(
            mensajes, registro_canales=canales, lineas_registro_invalidas=invalidas
        )
        self.assertEqual(analisis["por_canal"]["supervisor"], 1)
        self.assertEqual(analisis["por_canal"]["canal sin datos"], 1)
        self.assertEqual(analisis["lineas_registro_invalidas"], 1)

    def test_validacion_temprana_no_llama_orca(self):
        no_git = self.base / "no_git"
        no_git.mkdir()
        cases = [
            ("--id", "msg_q1", "--canal", "whatsapp", "--proyecto", str(self.repo), "--body", "a"),
            ("--id", "--bad", "--canal", "panel", "--proyecto", str(self.repo), "--body", "a"),
            ("--id", "msg_q1", "--canal", "panel", "--proyecto", str(self.base / "ausente"), "--body", "a"),
            ("--id", "msg_q1", "--canal", "panel", "--proyecto", str(no_git), "--body", "a"),
            ("--id", "msg_q1", "--canal", "panel", "--proyecto", str(self.repo), "--body", ""),
            ("--id", "msg_q1", "--canal", "panel", "--proyecto", str(self.repo), "--body-file", str(self.base / "no.txt")),
        ]
        for args in cases:
            with self.subTest(args=args):
                res = self._run(*args)
                self.assertNotEqual(res.returncode, 0)
        self.assertEqual(self._orca_calls(), [])

    def test_req2_timeout_orca_sale_con_3_warning_unknown_sin_registro(self):
        wrapper = (
            "import importlib.machinery, importlib.util, subprocess, sys\n"
            "real_run = subprocess.run\n"
            "def wrapped_run(cmd, *a, **kw):\n"
            "    if list(cmd[:3]) == ['orca', 'orchestration', 'reply']:\n"
            "        assert kw.get('timeout') == 30, kw.get('timeout')\n"
            "        kw = {**kw, 'timeout': 0.35}\n"
            "    return real_run(cmd, *a, **kw)\n"
            "subprocess.run = wrapped_run\n"
            "loader = importlib.machinery.SourceFileLoader('responder_mod', sys.argv[1])\n"
            "spec = importlib.util.spec_from_loader('responder_mod', loader)\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "loader.exec_module(mod)\n"
            "sys.exit(mod.main(sys.argv[2:]))\n"
        )
        env_hang = dict(self.env, FIXTURE_HANG_REPLY="1")
        res = subprocess.run(
            [
                sys.executable,
                "-c",
                wrapper,
                str(RESPONDER),
                "--id", "msg_q_timeout",
                "--canal", "supervisor",
                "--proyecto", str(self.repo),
                "--body", "respuesta secreta",
            ],
            env=env_hang,
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(res.returncode, 3, res.stderr)
        self.assertEqual(res.stdout.strip(), "")
        self.assertFalse((self.repo / ".git/supervisar/respuestas.jsonl").exists())
        self.assertEqual(
            self._orca_calls(),
            [["orchestration", "reply", "--id", "msg_q_timeout", "--body", "respuesta secreta", "--json", "--full"]],
        )
        events = self._stderr_events(res)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["level"], "WARNING")
        self.assertEqual(events[0]["outcome"], "unknown")
        self.assertEqual(events[0]["code"], "orca_timeout")
        self.assertEqual(events[0]["operation"], "orca orchestration reply")
        self.assertIn("no se sabe si la respuesta salió", events[0]["detail"])
        self.assertNotIn("respuesta secreta", res.stderr)

    def test_req2_otros_errores_orca_siguen_saliendo_con_1(self):
        self.orca.chmod(0o644)
        # Sin el resto del PATH: la búsqueda seguiría hasta el `orca` del sistema.
        solo_git = self.base / "solo_git"
        solo_git.mkdir()
        (solo_git / "git").symlink_to(shutil.which("git"))
        res = self._run("--id", "msg_q_err", "--canal", "supervisor", "--proyecto", str(self.repo), "--body", "a",
                        env={**self.env, "PATH": f"{self.orca_dir}:{solo_git}"})
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertFalse((self.repo / ".git/supervisar/respuestas.jsonl").exists())
        events = self._stderr_events(res)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["level"], "ERROR")
        self.assertEqual(events[0]["outcome"], "error")
        self.assertEqual(events[0]["operation"], "orca orchestration reply")

    def _preparar_tanda_env(self, messages):
        fixtures = self.base / "fixtures_orca"
        if fixtures.exists():
            shutil.rmtree(fixtures)
        shutil.copytree(TESTS / "orca", fixtures)
        (self.repo / ".git/supervisar").mkdir(parents=True, exist_ok=True)
        (self.repo / ".git/supervisar/run").write_text("run_sup\n", encoding="utf-8")
        inbox = fixtures / "orchestration-inbox-run_sup.json"
        payload = json.loads(inbox.read_text(encoding="utf-8"))
        payload["result"]["messages"] = [
            dict(
                id="msg_alta_t",
                created_at="2026-01-02T12:00:00Z",
                subject="alta: intent/export/intent.md",
                body=f"proyecto: {self.worktree} · rama: feat/demo · run: run_export",
                from_handle="term_new",
            ),
            *messages,
        ]
        inbox.write_text(json.dumps(payload), encoding="utf-8")
        reply_counter = self.base / "reply_counter.txt"
        reply_counter.write_text("0", encoding="utf-8")

        orca_tanda = self.orca_dir / "orca"
        base_orca = (TESTS / "orca/orca").read_text(encoding="utf-8")
        extra = (
            'if command == "orchestration reply":\n'
            '    cnt_p = Path(os.environ["FIXTURE_REPO"]) / "reply_counter.txt"\n'
            '    n = int(cnt_p.read_text(encoding="utf-8")) + 1\n'
            '    cnt_p.write_text(str(n), encoding="utf-8")\n'
            '    print(json.dumps({"id": f"req_{n}", "ok": True, "result": {"messageId": f"msg_rep_{n}"}}))\n'
            '    sys.exit(0)\n'
            "base = Path("
        )
        # Replace fixture base lookup with our copied fixtures directory and reply handler.
        patched = base_orca.replace(
            "base = Path(__file__).resolve().parent",
            f"base = Path({str(fixtures)!r})",
            1,
        ).replace("base = Path(", extra, 1)
        orca_tanda.write_text(patched, encoding="utf-8")
        orca_tanda.chmod(0o755)
        return dict(self.env, FIXTURE_REPO=str(self.base), ORCA_TERMINAL_HANDLE="term_sup")

    def test_pestania_que_pregunto_ya_no_existe_entrega_al_run_del_alta(self):
        alta = dict(subject="alta: intent/export/intent.md", created_at="2026-01-02T12:00:30Z",
                    body=f"proyecto: {self.worktree} · rama: feat/demo · run: run_export")
        env = self._preparar_tanda_env([
            dict(alta, id="msg_alta_old", from_handle="term_old"),
            dict(id="msg_q", created_at="2026-01-02T12:01:00Z", subject="pregunta: ¿Formato?",
                 body="opciones: a) CSV · b) JSON", from_handle="term_old"),
            dict(alta, id="msg_alta_new", created_at="2026-01-02T12:02:00Z", from_handle="term_new"),
        ])
        script = self.orca.read_text(encoding="utf-8").replace(
            'if command == os.environ.get("FIXTURE_FAIL"):',
            'if command == "orchestration reply":\n'
            '    print(json.dumps({"ok": False, "error": {"code": "terminal_not_found", "data": {"effectsApplied": False}}}))\n'
            '    sys.exit(1)\n'
            'if command == "orchestration send":\n'
            '    print(json.dumps({"ok": True, "result": {"messageId": "msg_sent"}}))\n'
            '    sys.exit(0)\n'
            'if command == os.environ.get("FIXTURE_FAIL"):', 1)
        self.orca.write_text(script, encoding="utf-8")

        res = self._run("--id", "msg_q", "--canal", "panel", "--proyecto", str(self.repo),
                        "--body", "a) CSV", env=env)

        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn(["orchestration", "send", "--to", "run:run_export", "--thread-id", "msg_q",
                       "--subject", "Re: pregunta: ¿Formato?", "--body", "a) CSV", "--json", "--full"], self._orca_calls())
        self.assertIn('"reply_id":"msg_sent"', (self.repo / ".git/supervisar/respuestas.jsonl").read_text())

    def _preparar_pestania_cerrada(self, *messages, reply_error=None, sucesora=True):
        """term_old preguntó y ya no existe; el send falso deja la respuesta en el buzón de run_export."""
        alta = dict(subject="alta: intent/export/intent.md", created_at="2026-01-02T12:00:30Z",
                    body=f"proyecto: {self.worktree} · rama: feat/demo · run: run_export")
        # Sin una alta posterior de la pestaña nueva, estado da el run por caído.
        nueva = [dict(alta, id="msg_alta_new", created_at="2026-01-02T12:02:30Z", from_handle="term_new")]
        env = self._preparar_tanda_env(
            [dict(alta, id="msg_alta_old", from_handle="term_old"), *messages, *(nueva if sucesora else [])])
        error = reply_error or {"code": "terminal_not_found", "data": {"effectsApplied": False}}
        enviado = self.base / "enviado"
        enviado.unlink(missing_ok=True)
        fake = (
            'if command == "orchestration reply":\n'
            '    if "-" in args:\n'
            '        sys.stdin.buffer.read()\n'
            f'    print({json.dumps(json.dumps({"id": "req_dead", "ok": False, "error": error}))})\n'
            '    sys.exit(1)\n'
            'if command == "orchestration send":\n'
            f'    Path({str(enviado)!r}).touch()\n'
            '    if os.environ.get("FIXTURE_FAIL_SEND") == "1":\n'
            '        print(json.dumps({"ok": False, "error": {"code": "runtime_error"}}))\n'
            '        sys.exit(1)\n'
            '    if os.environ.get("FIXTURE_HANG_SEND") == "1":\n'
            '        import time\n'
            '        time.sleep(5)\n'
            '    if "--body" in args:\n'
            '        body = args[args.index("--body") + 1]\n'
            '    else:\n'
            '        source = args[args.index("--body-file") + 1]\n'
            '        body = sys.stdin.read() if source == "-" else Path(source).read_text()\n'
            '    row = {"id": "msg_sent", "created_at": "2026-12-01T00:00:00Z", "from_handle": "term_sup",\n'
            '           "subject": args[args.index("--subject") + 1], "body": body,\n'
            '           "thread_id": args[args.index("--thread-id") + 1]}\n'
            f'    Path({str(self.base / "fixtures_orca")!r}, "orchestration-inbox-run_export.json").write_text(\n'
            '        json.dumps({"result": {"messages": [row]}}))\n'
            '    warnings = json.loads(os.environ.get("FIXTURE_SEND_WARNINGS", "[]"))\n'
            # Como Orca: solo `--full` trae el código de cada aviso; sin él llegan como texto suelto.
            '    full = "--full" in args\n'
            '    result = {"message": {"id": "msg_sent"}} if full else {"messageId": "msg_sent"}\n'
            '    if warnings:\n'
            '        result["warnings"] = warnings if full else [str(w) for w in warnings]\n'
            '    print(json.dumps({"ok": True, "result": result}))\n'
            '    sys.exit(0)\n'
            # Solo después del send: `estado` también lee `terminal list` y no debe ver esto.
            + _fake_lecturas(f"Path({str(enviado)!r}).exists()")
        )
        marker = 'if command == os.environ.get("FIXTURE_FAIL"):'
        self.orca.write_text(self.orca.read_text(encoding="utf-8").replace(marker, fake + marker, 1), encoding="utf-8")
        return env

    def _sends(self):
        return [c for c in self._orca_calls() if c[:2] == ["orchestration", "send"]]

    def _pregunta_de_la_cerrada(self, msg_id="msg_q", extra=""):
        return dict(id=msg_id, created_at="2026-01-02T12:01:00Z", subject="pregunta: ¿Formato?",
                    body=extra + "opciones: a) CSV (recomendada) · b) JSON", from_handle="term_old")

    def test_pestania_cerrada_no_manda_dos_veces_y_avisa_en_warn(self):
        env = self._preparar_pestania_cerrada(self._pregunta_de_la_cerrada())
        args = ("--id", "msg_q", "--canal", "panel", "--proyecto", str(self.repo), "--body", "a) CSV")

        first = self._run(*args, env=env)
        self.assertEqual(first.returncode, 0, first.stderr)
        warning, done = self._stderr_events(first)
        self.assertEqual((warning["level"], warning["code"], warning["run"], warning["orca_code"],
                          warning["orca_request_id"]),
                         ("WARNING", "sent_to_run", "run_export", "terminal_not_found", "req_dead"))
        self.assertEqual(done["level"], "INFO")
        self.assertNotIn("a) CSV", first.stderr)

        # La pregunta ya figura respondida: un reintento no vuelve a mandar.
        second = self._run(*args, env=env)
        self.assertEqual(second.returncode, 1, second.stderr)
        self.assertEqual(len(self._sends()), 1)

    def test_pestania_cerrada_en_tanda(self):
        tanda = "export@0123456789ab"
        env = self._preparar_pestania_cerrada(
            self._pregunta_de_la_cerrada("msg_q1", f"tanda: {tanda} 1/2 · "),
            self._pregunta_de_la_cerrada("msg_q2", f"tanda: {tanda} 2/2 · "),
        )
        res = self._run("--tanda", tanda, "--recomendadas", "--canal", "supervisor",
                        "--proyecto", str(self.repo), env=env)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual([(c[c.index("--thread-id") + 1], c[c.index("--body") + 1]) for c in self._sends()],
                         [("msg_q1", "a) CSV"), ("msg_q2", "a) CSV")])

    def test_pestania_cerrada_cuerpo_por_stdin_y_por_archivo(self):
        body_file = self.base / "cuerpo.txt"
        body_file.write_text("b) JSON\nsegunda línea\n", encoding="utf-8")
        sent = self.base / "fixtures_orca/orchestration-inbox-run_export.json"
        for body_arg, input_text in (("-", "b) JSON\nsegunda línea\n"), (str(body_file), None)):
            with self.subTest(body_file=body_arg):
                env = self._preparar_pestania_cerrada(self._pregunta_de_la_cerrada())
                res = self._run("--id", "msg_q", "--canal", "panel", "--proyecto", str(self.repo),
                                "--body-file", body_arg, input_text=input_text, env=env)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(self._sends()[-1][-4:], ["--body-file", body_arg, "--json", "--full"])
                row = json.loads(sent.read_text(encoding="utf-8"))["result"]["messages"][0]
                self.assertEqual((row["subject"], row["body"]),
                                 ("Re: pregunta: ¿Formato?", "b) JSON\nsegunda línea\n"))

    def test_pestania_cerrada_send_vencido_queda_sin_saber(self):
        wrapper = (
            "import importlib.machinery, importlib.util, subprocess, sys\n"
            "real_run = subprocess.run\n"
            "def wrapped_run(cmd, *a, **kw):\n"
            "    if list(cmd[:3]) == ['orca', 'orchestration', 'send']:\n"
            "        kw = {**kw, 'timeout': 0.35}\n"
            "    return real_run(cmd, *a, **kw)\n"
            "subprocess.run = wrapped_run\n"
            "loader = importlib.machinery.SourceFileLoader('responder_mod', sys.argv[1])\n"
            "spec = importlib.util.spec_from_loader('responder_mod', loader)\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "loader.exec_module(mod)\n"
            "sys.exit(mod.main(sys.argv[2:]))\n"
        )
        env = self._preparar_pestania_cerrada(self._pregunta_de_la_cerrada())
        res = subprocess.run(
            [sys.executable, "-c", wrapper, str(RESPONDER), "--id", "msg_q", "--canal", "panel",
             "--proyecto", str(self.repo), "--body", "a) CSV"],
            env=dict(env, FIXTURE_HANG_SEND="1"), capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(res.returncode, 3, res.stderr)
        event = self._stderr_events(res)[-1]
        self.assertEqual((event["operation"], event["outcome"], event["code"]),
                         ("orca orchestration send", "unknown", "orca_timeout"))
        self.assertIn("no se sabe si la respuesta salió", event["detail"])
        self.assertEqual((event["msg_id"], event["run"], event["reply_orca_code"]),
                         ("msg_q", "run_export", "terminal_not_found"))
        self.assertEqual(len(self._sends()), 1)
        self.assertFalse((self.repo / ".git/supervisar/respuestas.jsonl").exists())
        self.assertNotIn("sent_to_run", [e["code"] for e in self._stderr_events(res)])

    def test_pestania_cerrada_otro_error_de_orca_no_usa_el_desvio(self):
        for error in (
            {"code": "message_not_found", "data": {"effectsApplied": False}},
            {"code": "terminal_not_found", "data": {"effectsApplied": True}},
            {"code": "terminal_not_found"},
        ):
            with self.subTest(error=error):
                env = self._preparar_pestania_cerrada(self._pregunta_de_la_cerrada(), reply_error=error)
                res = self._run("--id", "msg_q", "--canal", "panel", "--proyecto", str(self.repo),
                                "--body", "a) CSV", env=env)
                self.assertEqual(res.returncode, 1, res.stderr)
                self.assertEqual(self._stderr_events(res)[-1]["code"], error["code"])
                self.assertEqual(self._sends(), [])

    def test_pestania_cerrada_pregunta_sin_run_da_error_claro(self):
        env = self._preparar_pestania_cerrada(
            dict(self._pregunta_de_la_cerrada(), from_handle="term_desconocida"))
        res = self._run("--id", "msg_q", "--canal", "panel", "--proyecto", str(self.repo),
                        "--body", "a) CSV", env=env)
        self.assertEqual(res.returncode, 1, res.stderr)
        event = self._stderr_events(res)[-1]
        self.assertEqual(event["detail"],
                         "La pestaña que preguntó ya no existe. Pedile al supervisor que retome ese trabajo y repita la pregunta.")
        self.assertEqual((event["code"], event["orca_code"], event["orca_request_id"]),
                         ("tab_gone_without_run", "terminal_not_found", "req_dead"))
        self.assertEqual(self._sends(), [])

    def _aviso_de_la_guardia(self):
        return dict(self._pregunta_de_la_cerrada(), from_handle="term_desconocida",
                    body="opciones: a) Visto · contexto: Aviso de la guardia.")

    def test_pestania_cerrada_aviso_sin_run_va_al_run_del_supervisor(self):
        env = self._preparar_pestania_cerrada(self._aviso_de_la_guardia())
        res = self._run("--id", "msg_q", "--canal", "panel", "--proyecto", str(self.worktree),
                        "--body", "a) Visto", env=env)
        self.assertEqual(res.returncode, 0, res.stderr)
        [send] = self._sends()
        self.assertEqual(send[send.index("--to") + 1], "run:run_sup")
        self.assertEqual(send[send.index("--thread-id") + 1], "msg_q")
        state = subprocess.run([sys.executable, str(SCRIPTS_DIR / "estado"), "--json", "--pregunta", "msg_q"],
                               cwd=self.repo, env=env, capture_output=True, text=True, timeout=10)
        closed = json.loads(state.stdout)["closed_questions"]["msg_q"]
        self.assertEqual((closed["reason"], closed["answers"]), ("answered", ["a) Visto"]))

    def test_pestania_cerrada_aviso_sin_run_de_supervisor_valido_da_error_claro(self):
        run_file = self.repo / ".git/supervisar/run"
        for contenido in (None, "invalido\n"):
            with self.subTest(run=contenido):
                env = self._preparar_pestania_cerrada(self._aviso_de_la_guardia())
                if contenido is None:
                    run_file.unlink()
                else:
                    run_file.write_text(contenido, encoding="utf-8")
                res = self._run("--id", "msg_q", "--canal", "panel", "--proyecto", str(self.repo),
                                "--body", "a) Visto", env=env)
                self.assertEqual(res.returncode, 1, res.stderr)
                # Sin un run válido `estado` ya falla antes del desvío.
                self.assertEqual(self._stderr_events(res)[-1]["code"], "estado_failed")
                self.assertEqual(self._sends(), [])

    def test_pestania_cerrada_entrega_pregunta_en_conflicto_o_de_un_caido(self):
        conflict = (
            dict(id="msg_r", created_at="2026-01-02T12:02:00Z", subject="Re: ¿Formato?",
                 body="a", from_handle="term_sup", thread_id="msg_q"),
            dict(id="msg_d", created_at="2026-01-02T12:03:00Z", subject="decisión: msg_q",
                 body="b", from_handle="term_old"),
        )
        for name, messages, sucesora in (("conflicts", conflict, True), ("caidos", (), False)):
            with self.subTest(lista=name):
                env = self._preparar_pestania_cerrada(
                    self._pregunta_de_la_cerrada(), *messages, sucesora=sucesora)
                state = subprocess.run([sys.executable, str(SCRIPTS_DIR / "estado"), "--json", "--pregunta", "msg_q"],
                                       cwd=self.repo, env=env, capture_output=True, text=True, timeout=10)
                report = json.loads(state.stdout)
                self.assertEqual(report["questions"], [], "el caso no prueba la lista esperada")
                self.assertTrue(report[name])
                before = len(self._sends())
                res = self._run("--id", "msg_q", "--canal", "panel", "--proyecto", str(self.repo),
                                "--body", "definitiva: a", env=env)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(len(self._sends()), before + 1)

    def test_pestania_cerrada_send_fallido_no_dice_que_envio(self):
        env = self._preparar_pestania_cerrada(self._pregunta_de_la_cerrada())
        res = self._run("--id", "msg_q", "--canal", "panel", "--proyecto", str(self.repo),
                        "--body", "a) CSV", env=dict(env, FIXTURE_FAIL_SEND="1"))
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertEqual([(e["operation"], e["code"]) for e in self._stderr_events(res)],
                         [("orca orchestration send", "runtime_error")])
        error = self._stderr_events(res)[-1]
        self.assertEqual((error["msg_id"], error["run"], error["reply_orca_code"], error["orca_code"]),
                         ("msg_q", "run_export", "terminal_not_found", "runtime_error"))

    def test_pestania_cerrada_pregunta_cerrada_usa_otro_codigo(self):
        answer = dict(id="msg_r", created_at="2026-01-02T12:03:00Z", subject="decisión: msg_q",
                      body="b", from_handle="term_new")
        env = self._preparar_pestania_cerrada(self._pregunta_de_la_cerrada(), answer)
        res = self._run("--id", "msg_q", "--canal", "panel", "--proyecto", str(self.repo),
                        "--body", "a) CSV", env=env)
        self.assertEqual(res.returncode, 1, res.stderr)
        event = self._stderr_events(res)[-1]
        self.assertEqual((event["code"], event["orca_code"]), ("question_closed", "terminal_not_found"))
        self.assertIn("ya está respondida, anulada o reemplazada", event["detail"])
        self.assertNotIn("repita", event["detail"])
        self.assertEqual(self._sends(), [])

    def test_pestania_cerrada_estado_fallido_conserva_el_codigo_de_orca(self):
        env = self._preparar_pestania_cerrada(self._pregunta_de_la_cerrada())
        res = self._run("--id", "msg_q", "--canal", "panel", "--proyecto", str(self.repo),
                        "--body", "a) CSV", env=dict(env, FIXTURE_FAIL="orchestration inbox"))
        self.assertEqual(res.returncode, 1, res.stderr)
        event = self._stderr_events(res)[-1]
        self.assertEqual((event["operation"], event["code"], event["orca_code"], event["orca_request_id"]),
                         ("ejecutar estado", "estado_failed", "terminal_not_found", "req_dead"))

    def test_pestania_cerrada_envio_en_espera_avisa_en_warn(self):
        for code in ("recipient_delivery_held", "recipient_unreachable"):
            with self.subTest(code=code):
                env = self._preparar_pestania_cerrada(self._pregunta_de_la_cerrada())
                warnings = [{"code": code, "recipient": "run:run_export", "message": "texto libre de Orca"}]
                res = self._run("--id", "msg_q", "--canal", "panel", "--proyecto", str(self.repo), "--body", "a) CSV",
                                env=dict(env, FIXTURE_SEND_WARNINGS=json.dumps(warnings)))
                self.assertEqual(res.returncode, 0, res.stderr)
                out = json.loads(res.stdout)
                self.assertEqual((out["en_espera"], out["recorded"]), (code, True))
                held = [e for e in self._stderr_events(res) if e["code"] == code]
                self.assertEqual([(e["level"], e["run"]) for e in held], [("WARNING", "run_export")])
                self.assertNotIn("texto libre de Orca", res.stderr)

    def test_pestania_cerrada_envio_sin_aviso_no_queda_en_espera(self):
        env = self._preparar_pestania_cerrada(self._pregunta_de_la_cerrada())
        warnings = [{"code": "legacy_terminal_recipient"}, "texto suelto"]
        res = self._run("--id", "msg_q", "--canal", "panel", "--proyecto", str(self.repo), "--body", "a) CSV",
                        env=dict(env, FIXTURE_SEND_WARNINGS=json.dumps(warnings)))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertNotIn("en_espera", json.loads(res.stdout))

    def _enviar_a_la_cerrada(self, **fixtures):
        env = self._preparar_pestania_cerrada(self._pregunta_de_la_cerrada())
        self._buzon(_PANES, self.base / "fixtures_orca")
        inicio = time.monotonic()
        res = self._run("--id", "msg_q", "--canal", "panel", "--proyecto", str(self.repo), "--body", "a) CSV",
                        env=dict(env, **{f"FIXTURE_{k.upper()}": v for k, v in fixtures.items()}))
        self.duro = time.monotonic() - inicio
        self.assertEqual(res.returncode, 0, res.stderr)
        out = json.loads(res.stdout)
        self.assertEqual((out["reply_id"], out["recorded"]), ("msg_sent", True))
        return out, self._stderr_events(res)

    @staticmethod
    def _run_show(**run):
        return json.dumps({"ok": True, "result": {"run": run}})

    @staticmethod
    def _terminals(*handles, truncated=False):
        return json.dumps({"ok": True, "result": {"terminals": [{"handle": h} for h in handles],
                                                  "truncated": truncated}})

    def test_pestania_cerrada_run_sin_pestania_viva_queda_en_espera(self):
        casos = {
            "sin pestaña atada": dict(run_show=self._run_show(coordinator_handle=None)),
            "atado a una que no está": dict(run_show=self._run_show(coordinator_handle="term_gone")),
        }
        for name, fixtures in casos.items():
            with self.subTest(name):
                out, events = self._enviar_a_la_cerrada(**fixtures)
                self.assertEqual(out.get("en_espera"), "recipient_not_bound")
                self.assertEqual([(e["level"], e["run"]) for e in events if e["code"] == "recipient_not_bound"],
                                 [("WARNING", "run_export")])
        self.assertIn(["orchestration", "run-show", "--id", "run_export", "--full", "--json"], self._orca_calls())

    def test_pestania_cerrada_run_con_pestania_viva_no_queda_en_espera(self):
        casos = {"completa": self._terminals("term_new"),
                 "truncada pero la incluye": self._terminals("term_new", truncated=True)}
        for name, terminals in casos.items():
            with self.subTest(name):
                out, events = self._enviar_a_la_cerrada(terminals=terminals)
                self.assertNotIn("en_espera", out)
                self.assertEqual([e["code"] for e in events], ["sent_to_run", "ok"])

    def test_pestania_cerrada_comprobacion_fallida_queda_como_enviado(self):
        otra = self._run_show(coordinator_handle="term_gone")
        casos = {
            "run-show falla": (dict(run_show='{"ok": false, "error": {"code": "run_not_found"}}'), "run_not_found"),
            "run-show ilegible": (dict(run_show="{{{"), "invalid_output"),
            "run-show sin el campo": (dict(run_show=self._run_show(id="run_export")), "invalid_output"),
            "handle que no es texto": (dict(run_show=self._run_show(coordinator_handle=7)), "invalid_output"),
            "lista falla": (dict(run_show=otra, terminals='{"ok": false, "error": {"code": "runtime_error"}}'),
                            "runtime_error"),
            "lista ilegible": (dict(run_show=otra, terminals='{"ok": true, "result": {"terminals": {"a": 1}}}'),
                               "invalid_output"),
            "lista truncada": (dict(run_show=otra, terminals=self._terminals("term_new", truncated=True)),
                               "truncated"),
        }
        for name, (fixtures, cause) in casos.items():
            with self.subTest(name):
                out, events = self._enviar_a_la_cerrada(**fixtures)
                self.assertNotIn("en_espera", out)
                self.assertEqual([(e["level"], e.get("cause_code"), e["run"]) for e in events
                                  if e["code"] == "recipient_check_failed"], [("WARNING", cause, "run_export")])

    def test_pestania_cerrada_comprobacion_lenta_respeta_el_tope(self):
        casos = {
            "run-show colgado": ({"orchestration run-show": 20}, {}),
            "las dos juntas": ({"orchestration run-show": 2, "terminal list": 2},
                               dict(run_show=self._run_show(coordinator_handle="term_gone"))),
        }
        for name, (slow, fixtures) in casos.items():
            with self.subTest(name):
                out, events = self._enviar_a_la_cerrada(slow=json.dumps(slow), **fixtures)
                self.assertNotIn("en_espera", out)
                self.assertIn("orca_timeout", [e.get("cause_code") for e in events])
                # El tope compartido lo prueba `orca_timeout`; el reloj, holgado para CI, solo caza un cuelgue.
                self.assertLess(self.duro, 8)

    def test_pestania_cerrada_envio_ya_en_espera_no_mira_el_run(self):
        env = self._preparar_pestania_cerrada(self._pregunta_de_la_cerrada())
        res = self._run("--id", "msg_q", "--canal", "panel", "--proyecto", str(self.repo), "--body", "a) CSV",
                        env=dict(env, FIXTURE_SEND_WARNINGS=json.dumps([{"code": "recipient_delivery_held"}])))
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertNotIn("run-show", [c[1] for c in self._orca_calls()])

    def _responder_por_reply(self, to_handle=None, *, warnings=(), salto=None, buzon=_PANES, **fixtures):
        """El `reply` normal sale bien y, como Orca, solo con `--full` dice a quién fue y el código de cada aviso."""
        self._buzon(buzon, self.orca_dir)
        message = {"id": "msg_reply_1", **({} if to_handle is None else {"to_handle": to_handle})}
        fake = (
            'if command == "orchestration reply":\n'
            '    full = "--full" in args\n'
            f'    message, warnings = json.loads({json.dumps(json.dumps([message, list(warnings)]))})\n'
            '    result = {"message": message} if full else {"messageId": message["id"]}\n'
            '    if warnings:\n'
            '        result["warnings"] = warnings if full else [str(w) for w in warnings]\n'
            '    print(json.dumps({"id": "req_reply", "ok": True, "result": result}))\n'
            '    sys.exit(0)\n'
        ) + _fake_lecturas()
        marker = 'if command == os.environ.get("FIXTURE_FAIL"):'
        original = (TESTS / "orca/orca").read_text(encoding="utf-8")
        self.orca.write_text(original.replace(marker, fake + marker, 1), encoding="utf-8")
        self.log.unlink(missing_ok=True)
        env = dict(self.env, **{f"FIXTURE_{k.upper()}": v for k, v in fixtures.items()})
        cmd = [str(RESPONDER), "--id", "msg_q", "--canal", "panel", "--proyecto", str(self.repo), "--body", "a) CSV"]
        if salto is not None:
            cmd = ["-c", _CON_RELOJ, *cmd]
            env["FIXTURE_SALTO"] = str(salto)
        inicio = time.monotonic()
        res = subprocess.run([sys.executable, *cmd], env=env, capture_output=True, text=True, timeout=10)
        self.duro = time.monotonic() - inicio
        self.assertEqual(res.returncode, 0, res.stderr)
        out = json.loads(res.stdout)
        self.assertEqual((out["reply_id"], out["recorded"]), ("msg_reply_1", True))
        return out, self._stderr_events(res)

    def _lecturas(self):
        return [c for c in self._orca_calls() if c[:2] in (["orchestration", "run-show"], ["terminal", "list"])]

    def test_reply_a_un_run_sin_pestania_viva_queda_en_espera(self):
        casos = {
            "sin pestaña atada": dict(run_show=self._run_show(coordinator_handle=None)),
            "atado a una que no está": dict(run_show=self._run_show(coordinator_handle="term_gone")),
        }
        for name, fixtures in casos.items():
            with self.subTest(name):
                out, events = self._responder_por_reply("run:run_asker", **fixtures)
                self.assertEqual(out.get("en_espera"), "recipient_not_bound")
                self.assertEqual(
                    [(e["level"], e["operation"], e["run"], e["msg_id"], e["orca_request_id"])
                     for e in events if e["code"] == "recipient_not_bound"],
                    [("WARNING", "orca orchestration run-show", "run_asker", "msg_q", "req_reply")])
                self.assertEqual(self._lecturas()[0],
                                 ["orchestration", "run-show", "--id", "run_asker", "--full", "--json"])

    def test_reply_a_un_run_con_pestania_viva_no_queda_en_espera(self):
        out, events = self._responder_por_reply("run:run_asker")
        self.assertNotIn("en_espera", out)
        self.assertEqual([e["code"] for e in events], ["ok"])
        self.assertEqual(len(self._lecturas()), 2)

    def test_reply_a_una_pestania_viva_no_mira_su_run(self):
        # Quien preguntó sin `run-use` recibe la respuesta aunque su run no tenga coordinador.
        out, events = self._responder_por_reply("term_new", run_show=self._run_show(coordinator_handle=None))
        self.assertNotIn("en_espera", out)
        self.assertEqual([e["code"] for e in events], ["ok"])
        self.assertEqual([c[:2] for c in self._lecturas()], [["terminal", "list"]])

    def test_reply_a_una_pestania_cerrada_queda_en_espera(self):
        out, events = self._responder_por_reply("term_gone")
        self.assertEqual(out.get("en_espera"), "recipient_not_bound")
        self.assertEqual(
            [(e["level"], e["operation"], e["terminal_id"]) for e in events if e["code"] == "recipient_not_bound"],
            [("WARNING", "orca terminal list", "term_gone")])

    def test_reply_a_una_fila_de_pestania_muerta_queda_en_espera(self):
        casos = {"muerta": ("exited", False, "recipient_not_bound"), "dormida": ("exited", True, None),
                 "viva": ("running", True, None)}
        for name, (verdict, connected, en_espera) in casos.items():
            with self.subTest(name):
                fila = {"handle": "term_new", "tabId": "tab_new", "leafId": "leaf_new",
                        "verdict": verdict, "connected": connected}
                terminals = json.dumps({"ok": True, "result": {"terminals": [fila], "truncated": False}})
                out, _ = self._responder_por_reply("run:run_asker", terminals=terminals)
                self.assertEqual(out.get("en_espera"), en_espera)

    def test_reply_retenido_avisa_sin_comprobar_al_destinatario(self):
        for code in ("recipient_delivery_held", "recipient_unreachable"):
            with self.subTest(code=code):
                out, events = self._responder_por_reply(
                    "term_new", warnings=[{"code": code, "message": "texto libre de Orca"}])
                self.assertEqual(out.get("en_espera"), code)
                self.assertEqual([(e["level"], e["operation"]) for e in events if e["code"] == code],
                                 [("WARNING", "orca orchestration reply")])
                self.assertNotIn("texto libre de Orca", json.dumps(events))
                self.assertEqual(self._lecturas(), [])

    def test_reply_sin_destinatario_conocido_no_informa_nada(self):
        for to_handle in (None, "dispatch:ctx_1", "run:", "term_", 7, "run:--help x"):
            with self.subTest(to_handle=to_handle):
                out, events = self._responder_por_reply(to_handle)
                self.assertNotIn("en_espera", out)
                self.assertEqual([e["code"] for e in events], ["ok"])
                self.assertEqual(self._lecturas(), [])

    def _lista(self, *filas):
        return json.dumps({"ok": True, "result": {"terminals": list(filas), "truncated": False}})

    def _fallos(self, events):
        return [(e["level"], e.get("cause_code")) for e in events if e["code"] == "recipient_check_failed"]

    def test_reply_a_una_pestania_despertada_con_otro_handle_no_queda_en_espera(self):
        despertada = self._lista({"handle": "term_despertada", "tabId": "tab_a", "leafId": "leaf_a", "connected": True})
        casos = {
            "coordinador del run": ("run:run_asker", (("term_antes", "tab_a:leaf_a"),)),
            "pestaña que preguntó": ("term_antes", (("term_antes", "tab_a:leaf_a"),)),
            # Las respuestas que Orca registra a nombre de un handle no traen pane.
            "el último mensaje no trae pane": ("term_antes", (("term_antes", "tab_a:leaf_a"), ("term_antes", None))),
        }
        for name, (to_handle, buzon) in casos.items():
            with self.subTest(name):
                out, events = self._responder_por_reply(
                    to_handle, buzon=buzon, terminals=despertada,
                    run_show=self._run_show(coordinator_handle="term_antes"))
                self.assertNotIn("en_espera", out)
                self.assertEqual([e["code"] for e in events], ["ok"])

    def test_reply_a_un_pane_sin_pestania_viva_queda_en_espera(self):
        casos = {
            "el pane no está": self._lista({"handle": "term_otra", "tabId": "tab_b", "leafId": "leaf_b"}),
            "el pane está muerto": self._lista({"handle": "term_otra", "tabId": "tab_gone", "leafId": "leaf_gone",
                                                "verdict": "exited", "connected": False}),
        }
        for name, terminals in casos.items():
            with self.subTest(name):
                out, _ = self._responder_por_reply("term_gone", terminals=terminals)
                self.assertEqual(out.get("en_espera"), "recipient_not_bound")

    def test_reply_sin_pane_conocido_es_una_duda(self):
        casos = {"sin mensajes": (), "de otro handle": (("term_otro", "tab_a:leaf_a"),),
                 "sin pane": (("term_gone", None),)}
        for name, buzon in casos.items():
            with self.subTest(name):
                out, events = self._responder_por_reply("term_gone", buzon=buzon)
                self.assertNotIn("en_espera", out)
                self.assertEqual(self._fallos(events), [("WARNING", "unknown_pane")])

    def test_reply_con_buzon_ilegible_o_lento_es_una_duda(self):
        casos = {
            "falla": (dict(fail="orchestration inbox"), "fixture_error"),
            "no es JSON": (dict(buzon_crudo="{{{"), "invalid_output"),
            "sin lista": (dict(buzon_crudo='{"ok": true, "result": {"messages": {"a": 1}}}'), "invalid_output"),
            "filas que no son objetos": (dict(buzon_crudo='{"ok": true, "result": {"messages": [1]}}'),
                                         "invalid_output"),
            "colgado": (dict(slow=json.dumps({"orchestration inbox": 20})), "orca_timeout"),
            "las tres juntas": (dict(slow=json.dumps({"orchestration run-show": 1.2, "terminal list": 1.2,
                                                      "orchestration inbox": 1.2})), "orca_timeout"),
        }
        for name, (fixtures, cause) in casos.items():
            with self.subTest(name):
                to_handle = "run:run_asker" if name == "las tres juntas" else "term_gone"
                if to_handle.startswith("run:"):
                    fixtures["run_show"] = self._run_show(coordinator_handle="term_gone")
                out, events = self._responder_por_reply(to_handle, **fixtures)
                self.assertNotIn("en_espera", out)
                self.assertEqual(self._fallos(events), [("WARNING", cause)])
                self.assertLess(self.duro, 8)

    def test_reply_a_un_run_sin_pestania_atada_no_mira_el_buzon(self):
        self._responder_por_reply("run:run_asker", run_show=self._run_show(coordinator_handle=None))
        self.assertEqual([c[:2] for c in self._orca_calls()],
                         [["orchestration", "reply"], ["orchestration", "run-show"]])

    def test_reply_lectura_dudosa_no_da_por_sin_lector(self):
        llena = self.base / "lista_llena.json"
        llena.write_text(self._terminals(*["term_x"] * 10_000), encoding="utf-8")
        anidado = self.base / "anidado.json"
        # Cuánto anidado desborda depende de la pila: con 16 MB, 100_000 niveles no alcanzan.
        anidado.write_text("[" * 2_000_000, encoding="utf-8")
        nulo = dict(coordinator_handle=None)
        casos = {
            "lista llena sin aviso de Orca": ("term_gone", dict(terminals=f"@{llena}"), "truncated"),
            "sin ok": ("run:run_asker", dict(run_show=json.dumps({"result": {"run": nulo}})), "invalid_output"),
            "salida 1": ("run:run_asker", dict(run_show=self._run_show(**nulo), exit="1"), "invalid_output"),
            "JSON demasiado anidado": ("term_gone", dict(terminals=f"@{anidado}"), "RecursionError"),
        }
        for name, (to_handle, fixtures, cause) in casos.items():
            with self.subTest(name):
                out, events = self._responder_por_reply(to_handle, **fixtures)
                self.assertNotIn("en_espera", out)
                self.assertEqual(self._fallos(events), [("WARNING", cause)])

    def test_reply_retenido_sin_id_de_mensaje_conserva_la_espera(self):
        self._set_reply_payload({"ok": True, "result": {"warnings": [{"code": "recipient_delivery_held"}]}})
        res = self._run("--id", "msg_q", "--canal", "panel", "--proyecto", str(self.repo), "--body", "a")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout), {"reply_id": None, "canal": "panel", "recorded": False,
                                                  "en_espera": "recipient_delivery_held"})

    def _tanda_con_replies(self, *replies, **fixtures):
        """Una tanda con tantas preguntas como `replies`: `(to_handle, código de aviso de Orca o None)` de cada envío."""
        tanda = "export@0123456789ab"
        env = self._preparar_tanda_env([
            dict(id=f"msg_t{n}", created_at=f"2026-01-02T12:0{n}:00Z", subject=f"pregunta: ¿{n}?",
                 body=f"tanda: {tanda} {n}/{len(replies)} · opciones: a) si (recomendada) · b) no",
                 from_handle="term_new")
            for n in range(1, len(replies) + 1)])
        enviados = self.base / "enviados"
        enviados.unlink(missing_ok=True)
        fake = (
            'if command == "orchestration reply":\n'
            f'    enviados = Path({str(enviados)!r})\n'
            '    n = len(enviados.read_text()) if enviados.exists() else 0\n'
            '    enviados.write_text("x" * (n + 1))\n'
            f'    to_handle, code = json.loads({json.dumps(json.dumps(replies))})[n]\n'
            '    print(json.dumps({"ok": True, "result": {"message": {"id": f"msg_rep_{n}", "to_handle": to_handle},\n'
            '                      "warnings": [{"code": code}] if code else []}}))\n'
            '    sys.exit(0)\n'
            # Solo después del primer envío: `estado` también lee `terminal list` y no debe ver esto.
            + _fake_lecturas(f"Path({str(enviados)!r}).exists()")
        )
        marker = 'if command == os.environ.get("FIXTURE_FAIL"):'
        self.orca.write_text(self.orca.read_text(encoding="utf-8").replace(marker, fake + marker, 1), encoding="utf-8")
        env.update({f"FIXTURE_{k.upper()}": v for k, v in fixtures.items()})
        res = self._run("--tanda", tanda, "--recomendadas", "--canal", "supervisor",
                        "--proyecto", str(self.repo), env=env)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.events = self._stderr_events(res)
        return [r.get("en_espera") for r in json.loads(res.stdout)["results"]]

    def test_tanda_no_informa_la_retencion_por_su_propio_aviso_anterior(self):
        held = "recipient_delivery_held"
        casos = {"run": "run:run_a", "pestaña": "term_new"}
        for name, destino in casos.items():
            with self.subTest(name):
                self.assertEqual(self._tanda_con_replies((destino, None), (destino, held), (destino, held)),
                                 [None, None, None])
                self.assertEqual([(e["level"], e["msg_id"]) for e in self.events if e["code"] == "held_by_own_notice"],
                                 [("INFO", "msg_t2"), ("INFO", "msg_t3")])
                self.assertNotIn("WARNING", [e["level"] for e in self.events])

    def test_tanda_informa_las_demas_esperas(self):
        held, lejos = "recipient_delivery_held", "recipient_unreachable"
        casos = {
            "la primera retención y las que siguen": (
                (("run:run_a", held), ("run:run_a", held)), {}, [held, held]),
            "otro destinatario u otro aviso": (
                (("run:run_a", None), ("run:run_b", held), ("run:run_a", lejos)), {}, [None, held, lejos]),
            "tras una sin lector": (
                (("run:run_a", None), ("run:run_a", held)),
                dict(run_show=self._run_show(coordinator_handle=None)), ["recipient_not_bound", held]),
        }
        for name, (replies, fixtures, esperado) in casos.items():
            with self.subTest(name):
                self.assertEqual(self._tanda_con_replies(*replies, **fixtures), esperado)

    def test_reply_comprobacion_fallida_o_lenta_queda_como_enviado(self):
        casos = {
            "run-show falla": ("run:run_asker", dict(run_show='{"ok": false, "error": {"code": "run_not_found"}}'),
                               "run_not_found"),
            "lista falla": ("term_gone", dict(terminals='{"ok": false, "error": {"code": "runtime_error"}}'),
                            "runtime_error"),
            "lista truncada": ("term_gone", dict(terminals=self._terminals("term_new", truncated=True)), "truncated"),
            "lista colgada": ("term_gone", dict(slow=json.dumps({"terminal list": 20})), "orca_timeout"),
        }
        for name, (to_handle, fixtures, cause) in casos.items():
            with self.subTest(name):
                out, events = self._responder_por_reply(to_handle, **fixtures)
                self.assertNotIn("en_espera", out)
                self.assertEqual([(e["level"], e.get("cause_code")) for e in events
                                  if e["code"] == "recipient_check_failed"], [("WARNING", cause)])
                self.assertLess(self.duro, 8)

    def test_tope_total_vencido_no_comprueba_y_avisa(self):
        out, events = self._responder_por_reply("term_gone", salto=19)
        self.assertNotIn("en_espera", out)
        self.assertEqual(self._lecturas(), [])
        self.assertEqual([(e["level"], e.get("cause_code")) for e in events if e["code"] == "recipient_check_failed"],
                         [("WARNING", "out_of_time")])

    def test_antes_del_tope_total_si_comprueba(self):
        out, _ = self._responder_por_reply("term_gone", salto=17)
        self.assertEqual(out.get("en_espera"), "recipient_not_bound")

    def test_pestania_cerrada_con_el_tope_total_vencido_no_mira_el_run(self):
        env = self._preparar_pestania_cerrada(self._pregunta_de_la_cerrada())
        res = subprocess.run(
            [sys.executable, "-c", _CON_RELOJ, str(RESPONDER), "--id", "msg_q", "--canal", "panel",
             "--proyecto", str(self.repo), "--body", "a) CSV"],
            env=dict(env, FIXTURE_SALTO="19", FIXTURE_RUN_SHOW=self._run_show(coordinator_handle=None)),
            capture_output=True, text=True, timeout=10,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertNotIn("en_espera", json.loads(res.stdout))
        self.assertNotIn("run-show", [c[1] for c in self._orca_calls()])
        self.assertEqual([e.get("cause_code") for e in self._stderr_events(res)
                          if e["code"] == "recipient_check_failed"], ["out_of_time"])

    def test_tanda_recomendadas_solo_contesta_abiertas_elegibles_de_esa_tanda(self):
        tanda = "export@0123456789ab"
        otra = "export@fedcba987654"
        env = self._preparar_tanda_env([
            # 1: abierta, sin conflicto, con recomendada -> DEBE contestarse
            dict(id="msg_ok_1", created_at="2026-01-02T12:01:00Z", subject="pregunta: ¿Formato?",
                 body=f"tanda: {tanda} 1/6 · opciones: a) CSV · b) JSON (recomendada)", from_handle="term_new"),
            # 2: abierta, sin conflicto, con recomendada -> DEBE contestarse
            dict(id="msg_ok_2", created_at="2026-01-02T12:02:00Z", subject="pregunta: ¿Salida?",
                 body=f"tanda: {tanda} 2/6 · opciones: a) archivo (recomendado) · b) stdout", from_handle="term_new"),
            # 3: conflicto en esa tanda -> NO tocar
            dict(id="msg_conf", created_at="2026-01-02T12:03:00Z", subject="pregunta: ¿Conflicto?",
                 body=f"tanda: {tanda} 3/6 · opciones: a) uno (recomendada) · b) dos", from_handle="term_new"),
            dict(id="msg_c_r", created_at="2026-01-02T12:03:10Z", subject="Re: ¿Conflicto?",
                 body="a", from_handle="term_sup", thread_id="msg_conf"),
            dict(id="msg_c_d", created_at="2026-01-02T12:03:20Z", subject="decisión: msg_conf",
                 body="b", from_handle="term_new"),
            # 4: freno en esa tanda -> NO tocar
            dict(id="msg_freno", created_at="2026-01-02T12:04:00Z", subject="pregunta: freno: integrar a main",
                 body=f"tanda: {tanda} 4/6 · opciones: a) habilitar (recomendada) · b) cancelar", from_handle="term_new"),
            # 5: aprobación en esa tanda -> NO tocar
            dict(id="msg_aprob", created_at="2026-01-02T12:05:00Z", subject="pregunta: ¿Aprobás intent/export/intent.md?",
                 body=f"tanda: {tanda} 5/6 · versión: 0123456789ab · opciones: a) sí (recomendada) · b) no",
                 from_handle="term_new"),
            # 6: sin recomendada -> NO tocar
            dict(id="msg_sin_rec", created_at="2026-01-02T12:06:00Z", subject="pregunta: ¿Sin recomendada?",
                 body=f"tanda: {tanda} 6/6 · opciones: a) uno · b) dos", from_handle="term_new"),
            # Otra tanda -> NO tocar
            dict(id="msg_otra", created_at="2026-01-02T12:07:00Z", subject="pregunta: ¿Otra tanda?",
                 body=f"tanda: {otra} 1/1 · opciones: a) sí (recomendada) · b) no", from_handle="term_new"),
            # Sin tanda -> NO tocar
            dict(id="msg_suelta", created_at="2026-01-02T12:08:00Z", subject="pregunta: ¿Suelta?",
                 body="opciones: a) sí (recomendada) · b) no", from_handle="term_new"),
        ])

        res = self._run(
            "--tanda", tanda, "--recomendadas", "--canal", "supervisor", "--proyecto", str(self.repo),
            env=env,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        replies = [c for c in self._orca_calls() if c[:2] == ["orchestration", "reply"]]
        self.assertEqual(
            replies,
            [
                ["orchestration", "reply", "--id", "msg_ok_1", "--body", "b) JSON", "--json", "--full"],
                ["orchestration", "reply", "--id", "msg_ok_2", "--body", "a) archivo", "--json", "--full"],
            ],
        )
        reg_path = self.repo / ".git/supervisar/respuestas.jsonl"
        canales, invalidas = medidas.leer_registro_respuestas(reg_path)
        self.assertEqual(invalidas, 0)
        self.assertEqual(canales, {"msg_rep_1": "supervisor", "msg_rep_2": "supervisor"})

    def test_responder_tanda_recomendadas_no_debe_pisar_texto_libre(self):
        tanda = "export@0123456789ab"
        env = self._preparar_tanda_env([
            dict(id="msg_oldest", created_at="2026-01-02T12:01:00Z", subject="pregunta: ¿Formato?",
                 body=f"tanda: {tanda} 1/1 · opciones: a) sí (recomendada) · b) no", from_handle="term_new"),
            dict(id="msg_reply", created_at="2026-01-02T12:02:00Z", subject="Re: ¿Formato?",
                 body="esperá, no quiero la recomendada", from_handle="term_sup", thread_id="msg_oldest"),
        ])
        res = self._run("--tanda", tanda, "--recomendadas", "--canal", "panel",
                        "--proyecto", str(self.repo), env=env)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual((self.base / "reply_counter.txt").read_text(), "0",
                         "responder --tanda --recomendadas envió la opción recomendada pese al texto libre")

    def test_tanda_sin_control_py_corre_copiado_solo(self):
        tanda = "export@0123456789ab"
        env = self._preparar_tanda_env([
            dict(id="msg_ok_1", created_at="2026-01-02T12:01:00Z", subject="pregunta: ¿Solo?",
                 body=f"tanda: {tanda} 1/1 · opciones: a) sí (recomendada) · b) no", from_handle="term_new"),
        ])
        with tempfile.TemporaryDirectory() as solo:
            for name in ("responder", "estado", "avisos"):
                shutil.copy2(SCRIPTS_DIR / name, Path(solo) / name)
            res = subprocess.run(
                [sys.executable, str(Path(solo) / "responder"),
                 "--tanda", tanda, "--recomendadas", "--canal", "supervisor"],
                cwd=self.repo,
                env=env,
                capture_output=True,
                text=True,
                timeout=10,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            replies = [c for c in self._orca_calls() if c[:2] == ["orchestration", "reply"]]
            self.assertEqual(replies, [["orchestration", "reply", "--id", "msg_ok_1", "--body", "a) sí", "--json", "--full"]])

    def test_tanda_argumentos_invalidos_no_llama_orca(self):
        for args in (
            ("--tanda", "export@0123456789ab", "--canal", "supervisor", "--proyecto", str(self.repo)),
            ("--recomendadas", "--canal", "supervisor", "--proyecto", str(self.repo)),
            ("--tanda", "invalida", "--recomendadas", "--canal", "supervisor", "--proyecto", str(self.repo)),
            ("--tanda", "export@0123456789ab", "--recomendadas", "--id", "msg_1", "--canal", "supervisor", "--proyecto", str(self.repo)),
        ):
            with self.subTest(args=args):
                res = self._run(*args)
                self.assertNotEqual(res.returncode, 0)
        self.assertEqual(self._orca_calls(), [])

    def test_tanda_defensa_freno_y_aprobacion_por_cada_senal_sola(self):
        tanda = "export@0123456789ab"
        env = self._preparar_tanda_env([
            # Control elegible -> DEBE contestarse
            dict(id="msg_ok", created_at="2026-01-02T12:01:00Z", subject="pregunta: ¿Formato?",
                 body=f"tanda: {tanda} 1/5 · opciones: a) CSV (recomendada) · b) JSON", from_handle="term_new"),
            # Señal 1 sola: prefijo freno: (sin version ni palabra de aprobación)
            dict(id="msg_solo_freno", created_at="2026-01-02T12:02:00Z", subject="pregunta: freno: integrar a main",
                 body=f"tanda: {tanda} 2/5 · opciones: a) sí (recomendada) · b) no", from_handle="term_new"),
            # Señal 2 sola: campo versión: (sin freno: ni palabra de aprobación)
            dict(id="msg_solo_version", created_at="2026-01-02T12:03:00Z", subject="pregunta: ¿Qué nombre usar?",
                 body=f"tanda: {tanda} 3/5 · versión: 0123456789ab · opciones: a) alfa (recomendada) · b) beta",
                 from_handle="term_new"),
            # Señal 3a sola: ¿Aprobás ...? (sin freno: ni version)
            dict(id="msg_solo_aprobas", created_at="2026-01-02T12:04:00Z", subject="pregunta: ¿Aprobás el cambio?",
                 body=f"tanda: {tanda} 4/5 · opciones: a) sí (recomendada) · b) no", from_handle="term_new"),
            # Señal 3b sola: aprobación: (sin freno: ni version)
            dict(id="msg_solo_aprobacion", created_at="2026-01-02T12:05:00Z", subject="pregunta: aprobación: nuevo esquema",
                 body=f"tanda: {tanda} 5/5 · opciones: a) sí (recomendada) · b) no", from_handle="term_new"),
        ])

        res = self._run(
            "--tanda", tanda, "--recomendadas", "--canal", "supervisor", "--proyecto", str(self.repo),
            env=env,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        replies = [c for c in self._orca_calls() if c[:2] == ["orchestration", "reply"]]
        self.assertEqual(replies, [["orchestration", "reply", "--id", "msg_ok", "--body", "a) CSV", "--json", "--full"]])
