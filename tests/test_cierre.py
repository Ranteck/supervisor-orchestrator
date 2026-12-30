import hashlib
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
REPO_ROOT = TESTS.parents[1]
SCRIPTS_DIR = TESTS.parent / "skills" / "supervisar" / "scripts"
CIERRE = SCRIPTS_DIR / "cierre"
FIRMA = SCRIPTS_DIR / "firma"
FALLIDO = (
    "chequeo fallido en una prueba final que aprueba (repetí el comando idéntico en una línea posterior"
    " o, en una prueba negativa, marcá `→ exit <n> (esperado)`)"
)


def _load_cierre():
    loader = importlib.machinery.SourceFileLoader("supervisar_cierre_test", str(CIERRE))
    spec = importlib.util.spec_from_loader("supervisar_cierre_test", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class CierreTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

        self.repo = self.base / "repo"
        self.repo.mkdir()
        self._git(self.repo, "init", "-q", "-b", "main")
        self._git(self.repo, "config", "user.name", "Fixture")
        self._git(self.repo, "config", "user.email", "fixture@example.test")
        (self.repo / "README.md").write_text("base\n", encoding="utf-8")
        self._git(self.repo, "add", "README.md")
        self._git(self.repo, "commit", "-q", "-m", "init")

        self.wt = self.base / "wt"
        self._git(self.repo, "worktree", "add", "-q", "-b", "feat/demo", str(self.wt))

        self.sup_dir = self.repo / ".git" / "supervisar"
        self.sup_dir.mkdir(parents=True, exist_ok=True)
        (self.sup_dir / "run").write_text("run_sup\n", encoding="utf-8")
        (self.sup_dir / "terminal").write_text("term_sup\n", encoding="utf-8")
        self.home = self.base / "home"
        self.control = self.home / ".local/state/supervisar-control/repos" / hashlib.sha256(
            os.fsencode((self.repo / ".git").resolve())).hexdigest()
        self.control.mkdir(parents=True)
        (self.control / "nivel").write_text("segundo-plano\n", encoding="utf-8")

        self.orca_dir = self.base / "orca_bin"
        self.orca_dir.mkdir()
        self.inbox_file = self.base / "inbox.json"
        self.workers_dir = self.base / "workers"
        self.tasks_dir = self.base / "tasks"
        self.workers_dir.mkdir()
        self.tasks_dir.mkdir()
        self._set_inbox([])

        self.orca = self.orca_dir / "orca"
        self.orca.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys\n"
            "from pathlib import Path\n"
            "args = sys.argv[1:]\n"
            "if os.environ.get('CIERRE_FAIL_ORCA') == '1':\n"
            "    print(json.dumps({'ok': False, 'error': {'code': 'orca_down'}}))\n"
            "    sys.exit(1)\n"
            "if args[:2] == ['orchestration', 'inbox']:\n"
            "    msgs = json.loads(Path(os.environ['CIERRE_INBOX']).read_text(encoding='utf-8'))\n"
            "    print(json.dumps({'id': 'req_i', 'ok': True, 'result': {'messages': msgs}}))\n"
            "    sys.exit(0)\n"
            "if args[:2] == ['orchestration', 'worker-list']:\n"
            "    run_id = args[args.index('--run') + 1]\n"
            "    p = Path(os.environ['CIERRE_WORKERS']) / f'{run_id}.json'\n"
            "    workers = json.loads(p.read_text(encoding='utf-8')) if p.exists() else []\n"
            "    print(json.dumps({\n"
            "        'id': 'req_w', 'ok': True,\n"
            "        'result': {\n"
            "            'workers': workers,\n"
            "            'page': {'limit': 100, 'total': len(workers), 'hasMore': False, 'nextCursor': None},\n"
            "        },\n"
            "    }))\n"
            "    sys.exit(0)\n"
            "if args[:2] == ['orchestration', 'task-list']:\n"
            "    run_id = args[args.index('--run') + 1]\n"
            "    p = Path(os.environ['CIERRE_TASKS']) / f'{run_id}.json'\n"
            "    tasks = json.loads(p.read_text(encoding='utf-8')) if p.exists() else []\n"
            "    print(json.dumps({'id': 'req_t', 'ok': True, 'result': {'runId': run_id, 'tasks': tasks}}))\n"
            "    sys.exit(0)\n"
            "if args[:2] == ['worktree', 'ps']:\n"
            "    print(json.dumps({'id': 'req_wt', 'ok': True, 'result': {'worktrees': []}}))\n"
            "    sys.exit(0)\n"
            "if args[:2] == ['terminal', 'list']:\n"
            "    print(json.dumps({'id': 'req_tl', 'ok': True, 'result': {'terminals': []}}))\n"
            "    sys.exit(0)\n"
            "print(json.dumps({'ok': False, 'error': {'code': 'unexpected'}}))\n"
            "sys.exit(1)\n",
            encoding="utf-8",
        )
        self.orca.chmod(0o755)

        self.otel_dir = self.base / "otel"
        self.otel_dir.mkdir()

        self.env = dict(
            os.environ,
            HOME=str(self.home),
            PATH=f"{self.orca_dir}:{os.environ['PATH']}",
            CIERRE_INBOX=str(self.inbox_file),
            CIERRE_WORKERS=str(self.workers_dir),
            CIERRE_TASKS=str(self.tasks_dir),
            SUPERVISAR_OTEL_DIR=str(self.otel_dir),
        )
        self.env.pop("ORCA_TERMINAL_HANDLE", None)
        self.env.pop("CIERRE_FAIL_ORCA", None)
        self.env.pop("SUPERVISAR_AHORA", None)
        self.env.pop("SUPERVISAR_CONTROL_DIR", None)

    @staticmethod
    def _git(cwd, *args):
        proc = subprocess.run(
            ["git", "-C", str(cwd), *args],
            check=True,
            capture_output=True,
            text=True,
        )
        return proc.stdout.strip()

    def _run(self, *args, cwd=None, fail_orca=False, ahora=None):
        env = dict(self.env)
        if fail_orca:
            env["CIERRE_FAIL_ORCA"] = "1"
        if ahora is not None:
            env["SUPERVISAR_AHORA"] = ahora
        return subprocess.run(
            [sys.executable, str(CIERRE), *args],
            cwd=cwd or self.wt,
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )

    @staticmethod
    def _evento(stderr):
        lineas = [line for line in stderr.splitlines() if line.strip()]
        assert len(lineas) == 1, f"se esperaba un solo evento JSON en stderr, llegó: {stderr!r}"
        return json.loads(lineas[0])

    def _set_inbox(self, messages):
        self.inbox_file.write_text(json.dumps(messages, ensure_ascii=False), encoding="utf-8")

    def _set_workers(self, run_id, workers):
        (self.workers_dir / f"{run_id}.json").write_text(
            json.dumps(workers, ensure_ascii=False), encoding="utf-8"
        )

    def _set_tasks(self, run_id, tasks):
        (self.tasks_dir / f"{run_id}.json").write_text(
            json.dumps(tasks, ensure_ascii=False), encoding="utf-8"
        )

    def _write_respuestas(self, entries):
        (self.sup_dir / "respuestas.jsonl").write_text(
            "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries),
            encoding="utf-8",
        )

    def _write_hallazgos(self, eventos):
        (self.sup_dir / "hallazgos.jsonl").write_text(
            "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in eventos),
            encoding="utf-8",
        )

    def _huella(self, relpath):
        res = subprocess.run(
            [sys.executable, str(FIRMA), "huella", relpath],
            cwd=self.wt,
            env=self.env,
            capture_output=True,
            text=True,
            check=True,
        )
        return res.stdout.strip()

    def _sha256_canon(self, path: Path) -> str:
        import hashlib
        raw = path.read_text(encoding="utf-8")
        lines = raw.splitlines(keepends=True)
        for i, l in enumerate(lines):
            if "Estado:" in l:
                eol = "\n" if l.endswith("\n") else ""
                core = l.rstrip("\r\n")
                parts = [
                    "Estado:" if p.partition(":")[0].strip() == "Estado"
                    else p
                    for p in core.split(" · ")
                    if p.partition(":")[0].strip() not in ("Firmó", "Revisión")
                ]
                lines[i] = " · ".join(parts) + eol
                break
        return hashlib.sha256("".join(lines).encode("utf-8")).hexdigest()

    def _crear_feature_firmada(self, slug="demo", *, nivel="segundo-plano", archivar=False):
        (self.control / "nivel").write_text(f"{nivel}\n", encoding="utf-8")
        base = self.wt / "intent" / slug
        base.mkdir(parents=True, exist_ok=True)
        (base / "intent.md").write_text(
            f"# Intención: {slug}\nEstado: aceptado · Firmó: Denis\n\n## Resultado esperado\nFunciona.\n",
            encoding="utf-8",
        )
        (base / "spec.md").write_text(
            f"# Spec: {slug}\nEstado: aceptado · Firmó: orquestador · Revisión: ctx_spec\n\n## Requisitos\n- REQ-1 MUST: anda.\n",
            encoding="utf-8",
        )
        (base / "plan.md").write_text(
            f"# Plan: {slug}\nEstado: aceptado · Firmó: orquestador · Revisión: ctx_plan\n\n"
            "## Entrega y vuelta atrás\n"
            "Antes de la prueba final: tests verdes.\n"
            "Después del merge: nada.\n"
            "Comprobación: exit 0.\n"
            "Señal para volver atrás: fallo.\n"
            "Cómo deshacer: git revert <sha>.\n",
            encoding="utf-8",
        )
        (self.wt / "app.py").write_text("def ok():\n    return True\n", encoding="utf-8")
        self._git(self.wt, "add", f"intent/{slug}", "app.py")
        self._git(self.wt, "commit", "-q", "-m", f"feat({slug}): impl")
        sha_impl = self._git(self.wt, "rev-parse", "HEAD")

        if nivel == "segundo-plano":
            hi = self._sha256_canon(base / "intent.md")
            hs = self._sha256_canon(base / "spec.md")
            hp = self._sha256_canon(base / "plan.md")
            firmas = [
                {
                    "tipo": "firma", "fecha": "2026-12-20T10:00:00Z", "slug": slug,
                    "artefacto": "intent", "ruta": f"intent/{slug}/intent.md",
                    "huella": hi, "huella12": hi[:12], "commit": sha_impl,
                    "firmante": "Denis", "pregunta": "msg_aprob", "tanda": f"{slug}@{hi[:12]}",
                    "antecedentes": {},
                },
                {
                    "tipo": "firma", "fecha": "2026-12-20T10:05:00Z", "slug": slug,
                    "artefacto": "spec", "ruta": f"intent/{slug}/spec.md",
                    "huella": hs, "huella12": hs[:12], "commit": sha_impl,
                    "firmante": "orquestador", "revisor": "ctx_spec", "run": "run_1",
                    "veredicto": "aprobado",
                    "antecedentes": {f"intent/{slug}/intent.md": hi},
                },
                {
                    "tipo": "firma", "fecha": "2026-12-20T10:10:00Z", "slug": slug,
                    "artefacto": "plan", "ruta": f"intent/{slug}/plan.md",
                    "huella": hp, "huella12": hp[:12], "commit": sha_impl,
                    "firmante": "orquestador", "revisor": "ctx_plan", "run": "run_1",
                    "veredicto": "aprobado",
                    "antecedentes": {f"intent/{slug}/intent.md": hi, f"intent/{slug}/spec.md": hs},
                },
            ]
            (self.sup_dir / "firmas.jsonl").write_text(
                "".join(json.dumps(f) + "\n" for f in firmas), encoding="utf-8"
            )

        if archivar:
            arch_base = self.wt / "intent" / "archivo" / slug
            arch_base.parent.mkdir(parents=True, exist_ok=True)
            self._git(self.wt, "mv", f"intent/{slug}", f"intent/archivo/{slug}")
            self._git(self.wt, "commit", "-q", "-m", f"docs: archive {slug}")
            base = arch_base
        return base, sha_impl

    def _escribir_avance(self, base: Path, contenido: str, *, commit=True):
        (base / "avance.md").write_text(contenido, encoding="utf-8")
        if commit:
            rel = (base / "avance.md").relative_to(self.wt)
            self._git(self.wt, "add", str(rel))
            self._git(self.wt, "commit", "-q", "-m", "docs: avance")

    def _alta_msg(self, slug="demo", run_id="run_1"):
        return {
            "id": f"msg_alta_{run_id}",
            "created_at": "2026-12-20T10:00:00Z",
            "subject": f"alta: intent/{slug}/intent.md",
            "body": f"proyecto: {self.wt} · rama: feat/demo · run: {run_id}",
            "from_handle": f"term_orq_{run_id}",
            "to_handle": "run:run_sup",
            "run_id": run_id,
        }

    # --- Tests de cierre frena ---

    def test_frena_pasa_cuando_todo_valido_y_head_difiere_solo_en_intent(self):
        base, sha = self._crear_feature_firmada("demo")
        self._escribir_avance(
            base,
            f"# Avance\n\n"
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f"pytest → exit 0\n"
            f"Resultado esperado · \"Funciona\" → cumple · app.py:1\n"
            f"Resultado esperado · \"En vivo\" → no verificable · sin red en test\n"
            f"Restricciones · \"Sin secretos\" → cumple · revisado\n"
            f"Flujo · \"Punta a punta\" → cumple · test verde\n",
        )
        res = self._run("frena", "demo")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        ev = self._evento(res.stderr)
        self.assertEqual(ev["outcome"], "success")

    def test_frena_falla_si_firma_plan_invalida_tras_editar_plan(self):
        base, sha = self._crear_feature_firmada("demo")
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f"pytest → exit 0\n"
            f"Resultado esperado · \"Funciona\" → cumple · app.py:1\n",
        )
        # Actualizar plan sin re-firmar invalida firma verificar --hasta plan
        (base / "plan.md").write_text(
            (base / "plan.md").read_text(encoding="utf-8") + "\nNota extra.\n",
            encoding="utf-8",
        )
        self._git(self.wt, "add", f"intent/demo/plan.md")
        self._git(self.wt, "commit", "-q", "-m", "docs: edit plan")

        res = self._run("frena", "demo")
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
        ev = self._evento(res.stderr)
        self.assertEqual(ev["outcome"], "rejected")
        self.assertEqual(ev["code"], "signature_mismatch")

    def test_frena_manda_ultima_prueba_final_aunque_anterior_aprobara(self):
        base, sha1 = self._crear_feature_firmada("demo")
        (self.wt / "app.py").write_text("def ok():\n    return False\n", encoding="utf-8")
        self._git(self.wt, "add", "app.py")
        self._git(self.wt, "commit", "-q", "-m", "fix: second")
        sha2 = self._git(self.wt, "rev-parse", "HEAD")

        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf1\n\n"
            f"prueba final: aprueba · commit {sha1}\n"
            f"pytest → exit 0\n"
            f"Resultado esperado · \"Funciona\" → cumple · app.py:1\n\n"
            f"## 2026-12-20 · prueba final · run run_1 · task_pf2\n\n"
            f"prueba final: falla · commit {sha2}\n"
            f"Resultado esperado · \"Funciona\" → no cumple · falló\n",
        )
        res = self._run("frena", "demo")
        self.assertEqual(res.returncode, 4)

    def test_frena_aprobada_sin_lineas_de_revision(self):
        base, sha = self._crear_feature_firmada("demo")
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f"pytest → exit 0\n",
        )
        res = self._run("frena", "demo")
        self.assertEqual(res.returncode, 4)

    def test_frena_linea_de_revision_incomprensible(self):
        base, sha = self._crear_feature_firmada("demo")
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f"pytest → exit 0\n"
            f"Resultado esperado · \"Funciona\" → dudoso · sin evidencia clara\n",
        )
        res = self._run("frena", "demo")
        self.assertEqual(res.returncode, 4)

    def test_frena_commit_posterior_fuera_de_intent(self):
        base, sha = self._crear_feature_firmada("demo")
        (self.wt / "app.py").write_text("def ok():\n    return 42\n", encoding="utf-8")
        self._git(self.wt, "add", "app.py")
        self._git(self.wt, "commit", "-q", "-m", "feat: post test code change")
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f"pytest → exit 0\n"
            f"Resultado esperado · \"Funciona\" → cumple · app.py:1\n",
        )
        res = self._run("frena", "demo")
        self.assertEqual(res.returncode, 4)

    def test_frena_reglas_de_bloqueo_y_junta_todos_los_motivos(self):
        casos = [
            ("no_cumple", 'Resultado esperado · "Funciona" → no cumple · falta X'),
            ("restricciones_nv", 'Restricciones · "Sin secretos" → no verificable · sin probar'),
            ("flujo_nv", 'Flujo de punta a punta · "Cierre" → no verificable · sin probar'),
            ("freno_nv", 'Resultado esperado · "El freno detiene push" → no verificable · sin probar'),
        ]
        for nombre, linea in casos:
            with self.subTest(nombre=nombre):
                self.setUp()
                base, sha = self._crear_feature_firmada("demo")
                self._escribir_avance(
                    base,
                    f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
                    f"prueba final: aprueba · commit {sha}\n"
                    f"pytest → exit 0\n"
                    f"{linea}\n",
                )
                res = self._run("frena", "demo")
                self.assertEqual(res.returncode, 4, res.stdout)

        # Dos bloqueos + firma inválida: salen todos los motivos juntos
        self.setUp()
        base, sha = self._crear_feature_firmada("demo")
        (base / "plan.md").write_text(
            (base / "plan.md").read_text(encoding="utf-8") + "\nCambio.\n", encoding="utf-8"
        )
        self._git(self.wt, "add", "intent/demo/plan.md")
        self._git(self.wt, "commit", "-q", "-m", "docs: change plan")
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f"pytest → exit 0\n"
            f'Resultado esperado · "Punto A" → no cumple · falta A\n'
            f'Restricciones · "Punto B" → no verificable · falta B\n',
        )
        res = self._run("frena", "demo")
        self.assertEqual(res.returncode, 4)
        self.assertIn("Punto A", res.stdout)
        self.assertIn("Punto B", res.stdout)
        ev = self._evento(res.stderr)
        self.assertGreaterEqual(len(ev.get("motivos", [])), 3)
        self.assertTrue(any(m.get("code") == "signature_mismatch" for m in ev["motivos"]), ev["motivos"])

    def test_frena_excepcion_de_denis_vale_solo_para_su_punto_y_sha(self):
        base, sha = self._crear_feature_firmada("demo")
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f"pytest → exit 0\n"
            f'Restricciones · "Sin secretos en disco" → no verificable · falta probar\n',
        )
        self._set_inbox([
            self._alta_msg("demo", "run_1"),
            {
                "id": "msg_exc_1",
                "created_at": "2026-12-20T11:00:00Z",
                "subject": 'pregunta: ¿Aceptás Restricciones · "Sin secretos en disco"?',
                "body": f'opciones: a) Aceptar · b) Rechazar · punto: Restricciones · "Sin secretos en disco" · versión: {sha} · contexto: intent/demo/avance.md',
                "from_handle": "term_orq_run_1",
                "to_handle": "run:run_sup",
            },
            {
                "id": "msg_rep_1",
                "created_at": "2026-12-20T11:01:00Z",
                "subject": "Re: pregunta",
                "body": "a",
                "thread_id": "msg_exc_1",
                "from_handle": "term_sup",
                "to_handle": "term_orq_run_1",
            },
        ])
        self._write_respuestas([{"reply_id": "msg_rep_1", "canal": "supervisor"}])

        # Con la excepción válida para ese punto y SHA: pasa
        ok = self._run("frena", "demo")
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)

        # No vale si vino por canal reglas
        self._write_respuestas([{"reply_id": "msg_rep_1", "canal": "reglas"}])
        self.assertEqual(self._run("frena", "demo").returncode, 4)

        # Restaurar canal válido, pero agregar otro punto bloqueante -> ese otro sigue frenando
        self._write_respuestas([{"reply_id": "msg_rep_1", "canal": "supervisor"}])
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f"pytest → exit 0\n"
            f'Restricciones · "Sin secretos en disco" → no verificable · falta probar\n'
            f'Flujo · "Cierre limpio" → no verificable · sin probar\n',
        )
        otro = self._run("frena", "demo")
        self.assertEqual(otro.returncode, 4)
        self.assertIn("Cierre limpio", otro.stdout)

        # Otra prueba final con otro SHA: la excepción del SHA anterior NO vale
        (self.wt / "app.py").write_text("def ok():\n    return 2\n", encoding="utf-8")
        self._git(self.wt, "add", "app.py")
        self._git(self.wt, "commit", "-q", "-m", "feat: v2")
        sha2 = self._git(self.wt, "rev-parse", "HEAD")
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf2\n\n"
            f"prueba final: aprueba · commit {sha2}\n"
            f"pytest → exit 0\n"
            f'Restricciones · "Sin secretos en disco" → no verificable · falta probar\n',
        )
        self.assertEqual(self._run("frena", "demo").returncode, 4)

    def test_frena_revision_con_flecha_en_evidencia_no_se_descarta(self):
        base, sha = self._crear_feature_firmada("demo")
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f"pytest → exit 0\n"
            f'Resultado esperado · "Funciona" → cumple · app.py:1\n'
            f'Restricciones · "no publicar" → no cumple · bash t.sh → exit 1\n',
        )
        res = self._run("frena", "demo")
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
        self.assertIn("no publicar", res.stdout)

        # Una revisión válida cuya evidencia incluye una flecha de comando sí pasa
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f"pytest → exit 0\n"
            f'Resultado esperado · "Funciona" → cumple · pytest → exit 0\n',
        )
        ok = self._run("frena", "demo")
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)

    def test_frena_detecta_rename_fuera_de_intent_tras_prueba_final(self):
        base, sha = self._crear_feature_firmada("demo")
        self._git(self.wt, "mv", "app.py", "intent/app.py")
        self._git(self.wt, "commit", "-q", "-m", "refactor: move app under intent")
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f"pytest → exit 0\n"
            f'Resultado esperado · "Funciona" → cumple · app.py:1\n',
        )
        res = self._run("frena", "demo")
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
        self.assertIn("app.py", res.stdout)
        ev = self._evento(res.stderr)
        self.assertTrue(any(m.get("code") == "commit_after_prueba_final" for m in ev.get("motivos", [])))

    def test_frena_excepcion_requiere_punto_exacto_y_cita_no_vacia(self):
        # 1. Excepción para "no publicar documentos" no cubre "publicar" por subcadena ni otra sección
        base, sha = self._crear_feature_firmada("demo")
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f"pytest → exit 0\n"
            f'Restricciones · "publicar" → no verificable · sin probar\n',
        )
        self._set_inbox([
            self._alta_msg("demo", "run_1"),
            {
                "id": "msg_exc_sub",
                "created_at": "2026-12-20T11:00:00Z",
                "subject": 'pregunta: ¿Aceptás Restricciones · "no publicar documentos"?',
                "body": f'opciones: a) Aceptar · b) Rechazar · punto: Restricciones · "no publicar documentos" · versión: {sha}',
                "from_handle": "term_orq_run_1",
                "to_handle": "run:run_sup",
            },
            {
                "id": "msg_rep_sub",
                "created_at": "2026-12-20T11:01:00Z",
                "subject": "Re: pregunta",
                "body": "a",
                "thread_id": "msg_exc_sub",
                "from_handle": "term_sup",
                "to_handle": "term_orq_run_1",
            },
        ])
        self._write_respuestas([{"reply_id": "msg_rep_sub", "canal": "supervisor"}])
        res_sub = self._run("frena", "demo")
        self.assertEqual(res_sub.returncode, 4, res_sub.stdout + res_sub.stderr)

        # 2. Misma cita pero distinta sección no exceptúa
        self._set_inbox([
            self._alta_msg("demo", "run_1"),
            {
                "id": "msg_exc_sec",
                "created_at": "2026-12-20T11:00:00Z",
                "subject": 'pregunta: ¿Aceptás Flujo · "publicar"?',
                "body": f'opciones: a) Aceptar · b) Rechazar · punto: Flujo · "publicar" · versión: {sha}',
                "from_handle": "term_orq_run_1",
                "to_handle": "run:run_sup",
            },
            {
                "id": "msg_rep_sec",
                "created_at": "2026-12-20T11:01:00Z",
                "subject": "Re: pregunta",
                "body": "a",
                "thread_id": "msg_exc_sec",
                "from_handle": "term_sup",
                "to_handle": "term_orq_run_1",
            },
        ])
        self._write_respuestas([{"reply_id": "msg_rep_sec", "canal": "supervisor"}])
        self.assertEqual(self._run("frena", "demo").returncode, 4)

        # 3. Pregunta sin campo punto: (solo en subject) no exceptúa
        self._set_inbox([
            self._alta_msg("demo", "run_1"),
            {
                "id": "msg_exc_nopunto",
                "created_at": "2026-12-20T11:00:00Z",
                "subject": 'pregunta: ¿Aceptás Restricciones · "publicar"?',
                "body": f"opciones: a) Aceptar · b) Rechazar · versión: {sha}",
                "from_handle": "term_orq_run_1",
                "to_handle": "run:run_sup",
            },
            {
                "id": "msg_rep_nopunto",
                "created_at": "2026-12-20T11:01:00Z",
                "subject": "Re: pregunta",
                "body": "a",
                "thread_id": "msg_exc_nopunto",
                "from_handle": "term_sup",
                "to_handle": "term_orq_run_1",
            },
        ])
        self._write_respuestas([{"reply_id": "msg_rep_nopunto", "canal": "supervisor"}])
        self.assertEqual(self._run("frena", "demo").returncode, 4)

        # 4. Línea de revisión sin cita no se acepta por mención aunque exista pregunta con esa sección
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f"pytest → exit 0\n"
            f"Restricciones → no verificable · sin probar\n",
        )
        self._set_inbox([
            self._alta_msg("demo", "run_1"),
            {
                "id": "msg_exc_nocita",
                "created_at": "2026-12-20T11:00:00Z",
                "subject": "pregunta: ¿Aceptás Restricciones?",
                "body": f'opciones: a) Aceptar · b) Rechazar · punto: Restricciones · "" · versión: {sha}',
                "from_handle": "term_orq_run_1",
                "to_handle": "run:run_sup",
            },
            {
                "id": "msg_rep_nocita",
                "created_at": "2026-12-20T11:01:00Z",
                "subject": "Re: pregunta",
                "body": "a",
                "thread_id": "msg_exc_nocita",
                "from_handle": "term_sup",
                "to_handle": "term_orq_run_1",
            },
        ])
        self._write_respuestas([{"reply_id": "msg_rep_nocita", "canal": "supervisor"}])
        self.assertEqual(self._run("frena", "demo").returncode, 4)

    def test_frena_excepcion_rechaza_formato_opciones_invertido_o_invalido(self):
        base, sha = self._crear_feature_firmada("demo")
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f"pytest → exit 0\n"
            f'Restricciones · "Sin secretos en disco" → no verificable · falta probar\n',
        )
        for bad_opts in (
            "a) Rechazar · b) Aceptar",
            "a) Sí · b) No",
            "a) Aceptar",
            "1) Aceptar · 2) Rechazar",
        ):
            with self.subTest(opciones=bad_opts):
                self._set_inbox([
                    self._alta_msg("demo", "run_1"),
                    {
                        "id": "msg_exc_bad",
                        "created_at": "2026-12-20T11:00:00Z",
                        "subject": 'pregunta: ¿Aceptás Restricciones · "Sin secretos en disco"?',
                        "body": f'opciones: {bad_opts} · punto: Restricciones · "Sin secretos en disco" · versión: {sha}',
                        "from_handle": "term_orq_run_1",
                        "to_handle": "run:run_sup",
                    },
                    {
                        "id": "msg_rep_bad",
                        "created_at": "2026-12-20T11:01:00Z",
                        "subject": "Re: pregunta",
                        "body": "a",
                        "thread_id": "msg_exc_bad",
                        "from_handle": "term_sup",
                        "to_handle": "term_orq_run_1",
                    },
                ])
                self._write_respuestas([{"reply_id": "msg_rep_bad", "canal": "supervisor"}])
                res = self._run("frena", "demo")
                self.assertEqual(res.returncode, 4, f"no debía aceptar con {bad_opts!r}: {res.stdout}")

    def test_frena_excepcion_rechaza_b_y_respuesta_no_estricta(self):
        base, sha = self._crear_feature_firmada("demo")
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f"pytest → exit 0\n"
            f'Restricciones · "Sin secretos en disco" → no verificable · falta probar\n',
        )
        for idx, resp_bodies in enumerate((
            ("b",),
            ("b) Rechazar",),
            ("a, pero todavía no",),
            ("definitiva: a, pero no",),
            ("a", "no, pará"),
        ), start=1):
            qid = f"msg_exc_deny_{idx}"
            msgs = [
                self._alta_msg("demo", "run_1"),
                {
                    "id": qid,
                    "created_at": "2026-12-20T11:00:00Z",
                    "subject": 'pregunta: ¿Aceptás Restricciones · "Sin secretos en disco"?',
                    "body": f'opciones: a) Aceptar · b) Rechazar · punto: Restricciones · "Sin secretos en disco" · versión: {sha} · contexto: intent/demo/avance.md',
                    "from_handle": "term_orq_run_1",
                    "to_handle": "run:run_sup",
                },
            ]
            reg = []
            for r_idx, r_body in enumerate(resp_bodies, start=1):
                rid = f"{qid}_r{r_idx}"
                msgs.append({
                    "id": rid,
                    "created_at": f"2026-12-20T11:0{r_idx}:00Z",
                    "subject": "Re: pregunta",
                    "body": r_body,
                    "thread_id": qid,
                    "from_handle": "term_sup",
                    "to_handle": "term_orq_run_1",
                })
                reg.append({"reply_id": rid, "canal": "supervisor"})
            self._set_inbox(msgs)
            self._write_respuestas(reg)
            with self.subTest(respuestas=resp_bodies):
                self.assertEqual(self._run("frena", "demo").returncode, 4)

    def test_parser_avance_real_en_intent_archivo(self):
        cierre = _load_cierre()
        archivos = sorted((REPO_ROOT / "intent" / "archivo").glob("*/avance.md"))
        self.assertTrue(archivos)
        # No pasaron por `cierre frena`: se fija lo que el parser devuelve hoy.
        sin_frena = {
            # Cerró en foco.
            "hook-handoff": ("aprueba", [
                "línea de revisión incomprensible: ENTREGA:",
                'línea de revisión incomprensible: Cambios · "meta 15 turnos',
            ]),
            # Cerró en foco.
            "panel-reabrir": (None, [
                "primera línea de prueba final inválida (línea 3): Entrega 3,",
                "línea de revisión incomprensible: Entrega 3,",
            ]),
            # Cerró en foco.
            "segundo-plano": ("aprueba", [
                "línea de revisión incomprensible: 10 → pasa:",
                'línea de revisión incomprensible: Resultado esperado · "Después sigue solo',
            ]),
            # Cerró en foco.
            "reparto-por-cuota": ("aprueba", [
                "línea de revisión incomprensible: entrega/lectura-real.json →",
            ]),
            # Cerró en foco.
            "review-md": ("aprueba", [
                f"{FALLIDO}: git status --porcelain, primera lectura → falla:",
            ]),
            # Cerró en foco.
            "telemetria-aislado": ("aprueba", [
                "línea de revisión incomprensible: menor · supervisar/skills/supervisar/scripts/traza:569",
            ]),
            # Cerró en foco.
            "revision-por-riesgo": ("aprueba", [
                "línea de revisión incomprensible: Finalización · intent, spec, plan",
            ]),
            # Cerró en foco.
            "observabilidad-panel": ("aprueba", [
                "línea de revisión incomprensible: Pasos «Después del merge» de esta entrega →",
                "línea de revisión incomprensible: Captura real a 371 px",
                'línea de revisión incomprensible: Preguntas abiertas · "Ninguna" → cumple',
                "línea de revisión incomprensible: Flujo · traza → panel → cumple en datos reales",
            ]),
            # Cerró en foco.
            "aviso-frenada": ("aprueba", [
                "línea de revisión incomprensible: - `git rev-parse HEAD` →",
                "línea de revisión incomprensible: - `python3 .../supervisar/scripts/nivel` →",
                "línea de revisión incomprensible: - `python3 .../supervisar/scripts/grafos` →",
                "línea de revisión incomprensible: - `intent/aviso-frenada/plan.md:62-67` tiene",
            ]),
            # Cerró en foco.
            "dividir-supervisar": ("aprueba", [
                "línea de revisión incomprensible: claude plugin validate → no verificable",
            ]),
            # Cerró en foco.
            "tests-tocados": ("aprueba", [
                "línea de revisión incomprensible: - Entrega: los cinco campos",
            ]),
            # Anterior al script `cierre`.
            "menos-tokens": ("aprueba", [
                f"{FALLIDO}: configurar.py ver, aplicar interrumpido en total−2, aplicar mismo código, "
                f"deshacer --home temporal · clave personal {clave} → exit 0/1 (corte deliberado)/0/0"
                for clave in ("presente", "ausente")
            ]),
        }
        for p in archivos:
            with self.subTest(archivo=str(p.relative_to(REPO_ROOT))):
                text = p.read_text(encoding="utf-8")
                parsed = cierre.parsear_ultima_prueba_final(text)
                if p.parent.name in sin_frena:
                    veredicto, inicios = sin_frena[p.parent.name]
                    self.assertEqual(parsed["veredicto"], veredicto)
                    # Cada error se compara con su línea completa del informe, no solo con el inicio.
                    lineas = [linea.strip() for linea in text.splitlines()]
                    esperados = []
                    for inicio in inicios:
                        prefijo, _, comienzo = inicio.partition(": ")
                        linea = [l for l in lineas if l.startswith(comienzo)][-1]
                        esperados.append(f"{prefijo}: {linea}")
                    self.assertEqual(parsed["errores"], esperados)
                    continue
                self.assertEqual(parsed["veredicto"], "aprueba")
                # Un intent en foco puede cerrar con prosa, sin líneas de revisión; delegado, `frena` lo rechaza.
                if "→ cumple" not in text.rpartition("prueba final: aprueba")[2]:
                    self.assertEqual(parsed["revisiones"], [])
                    continue
                self.assertTrue(parsed["revisiones"])
                self.assertEqual(parsed["errores"], [])

    def _frena_con_chequeos(self, base, sha, chequeos, veredicto="aprueba"):
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: {veredicto} · commit {sha}\n"
            + "".join(f"{linea}\n" for linea in chequeos)
            + 'Resultado esperado · "Funciona" → cumple · app.py:1\n',
        )
        return self._run("frena", "demo")

    def test_frena_chequeos_fallidos_o_ausentes_con_aprueba(self):
        base, sha = self._crear_feature_firmada("demo")
        casos = {
            "exit_1": ["pytest → exit 1"],
            "falla": ["Escenario principal → falla · no responde"],
            "lista_de_exits": ["corrida repetida → exit 0/1/0"],
            "segundo_resultado": ["ruff → exit 0 · ok; mypy → exit 2"],
            "exito_y_despues_fallo": ["pytest → exit 0", "pytest → exit 1"],
            "otro_comando_no_repite": ["pytest tests → exit 1", "pytest → exit 0"],
            "falla_esperado": ["Escenario negativo → falla (esperado)"],
            "esperado_despegado": ["test ! -e x → exit 1 · salida vacía (esperado)"],
        }
        for nombre, chequeos in casos.items():
            with self.subTest(nombre):
                res = self._frena_con_chequeos(base, sha, chequeos)
                self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
                self.assertIn("chequeo fallido", res.stdout)
                self.assertIn(chequeos[0] if nombre == "otro_comando_no_repite" else chequeos[-1], res.stdout)
        for nombre, chequeos in {
            "ninguno": [],
            "resultado_en_cita": ['nota: el log decía "pytest → exit 0"', "salida: `pytest → exit 0`"],
        }.items():
            with self.subTest(nombre):
                res = self._frena_con_chequeos(base, sha, chequeos)
                self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
                self.assertIn("sin ninguna línea de chequeo", res.stdout)

    def test_frena_admite_repeticion_que_pasa_prueba_negativa_y_citas(self):
        base, sha = self._crear_feature_firmada("demo")
        casos = {
            "repeticion_exit": ["pytest → exit 1", "pytest → exit 0"],
            "repeticion_escenario": ["Escenario principal → falla · timeout", "Escenario principal → pasa"],
            "negativa_esperada": ["grep -q secreto app.py → exit 1 (esperado)"],
            "fallo_solo_en_cita": ['E1 → pasa · el test espera "cmd → exit 1"'],
            "comando_con_comillas": ['grep -q "a → b" app.py → exit 0'],
        }
        for nombre, chequeos in casos.items():
            with self.subTest(nombre):
                res = self._frena_con_chequeos(base, sha, chequeos)
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    @staticmethod
    def _errores_de_chequeos(*chequeos):
        return _load_cierre().parsear_ultima_prueba_final(
            "## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {'a' * 40}\n"
            + "".join(f"{linea}\n" for linea in chequeos)
        )["errores"]

    def _assert_frenan(self, casos):
        for nombre, chequeos in casos.items():
            with self.subTest(nombre):
                errores = self._errores_de_chequeos("ruff → exit 0", *chequeos)
                self.assertEqual(len(errores), 1, errores)
                self.assertTrue(errores[0].startswith(FALLIDO), errores)
                self.assertTrue(errores[0].endswith(chequeos[-1]), errores)

    def _assert_pasan(self, casos):
        for nombre, chequeos in casos.items():
            with self.subTest(nombre):
                self.assertEqual(self._errores_de_chequeos(*chequeos), [])

    def test_parser_lee_flecha_ascii_y_linea_entre_comillas_invertidas(self):
        self._assert_frenan({
            "flecha_ascii": ["pytest -> exit 1"],
            "comillas": ["`pytest → exit 1`"],
            "vineta_y_comillas": ["- `pytest → exit 1`"],
            "numero_comillas_y_ascii": ["2. `pytest -> exit 1`"],
        })
        self._assert_pasan({"solo_ascii": ["pytest -> exit 0"], "solo_comillas": ["- `pytest → exit 0`"]})

    def test_parser_saltea_solo_la_linea_de_repo_adicional(self):
        self._assert_frenan({"repo_con_chequeo": ["repo ../otro · pytest → exit 1"]})
        self._assert_pasan({"repo_y_sha": ["ruff → exit 0", f"repo ../otro · commit {'b' * 40}"]})

    def test_parser_falla_pegado_al_exit(self):
        self._assert_frenan({
            "mayusculas": ["E81 → exit 0 · FALLA el criterio 1"],
            "minusculas": ["E81 → exit 0 · falla el criterio 1"],
        })
        self._assert_pasan({
            "falla_suelta": ["pytest → exit 0 · 0 fail, sin falla; primer intento exit 1; recuperado"],
        })

    def test_parser_ignora_el_parentesis_que_sigue_a_un_resultado(self):
        self._assert_pasan({
            "tras_pasa": ["S8 → pasa (merge sin OK → exit 128)"],
            "tras_exit": ["S9 → exit 0 (sin OK (frena) → exit 4) · ok"],
        })
        self._assert_frenan({
            "despues_del_parentesis": ["S8 → pasa (merge → exit 128); mypy → exit 2"],
            "parentesis_sin_cerrar": ["S8 → pasa (merge → exit 128"],
        })

    def test_parser_esperado_limpia_un_fallo_anterior(self):
        self._assert_pasan({"repetido": ["grep x f → exit 2", "grep x f → exit 1 (esperado)"]})

    def test_parser_clave_sin_numeracion_vineta_ni_comillas(self):
        self._assert_pasan({
            "numeracion": ["1. pytest → exit 1", "7. pytest → exit 0"],
            "vineta": ["- pytest → exit 1", "pytest → exit 0"],
            "comando_entre_comillas": ["`pytest -q` → exit 1", "pytest -q → exit 0"],
            "linea_entre_comillas": ["- `pytest → exit 1`", "pytest → exit 0"],
        })

    def test_parser_lee_listas_de_exit_enteras(self):
        self._assert_frenan({
            "con_espacios": ["corrida → exit 0 / 1 / 0"],
            "con_comas": ["corrida → exit 0, exit 1"],
        })
        self._assert_pasan({"todos_cero": ["corrida → exit 0 / 0, exit 0"]})

    def test_parser_chequeo_fallido_dice_como_resolverlo(self):
        [error] = self._errores_de_chequeos("pytest → exit 1")
        self.assertIn("repetí el comando idéntico en una línea posterior", error)
        self.assertIn("(esperado)", error)

    def test_parser_limites_de_lo_que_cuenta_como_chequeo(self):
        self._assert_pasan({
            "causa_no_frena": ["pytest → exit 0", "causa: x → exit 1"],
            "no_solo_la_ultima": ["pytest → exit 0", 'salida → "exit 0" y "pytest → exit 0"'],
            "previa_cuenta": ["escenario → previa"],
        })
        [error] = self._errores_de_chequeos('grep "a" f → exit 1', 'grep "b" f → exit 0')
        self.assertTrue(error.endswith('grep "a" f → exit 1'), error)

    def test_parser_lineas_de_causa_con_capa_no_cambian_el_veredicto(self):
        causas = [
            "causa: «npm test → exit 1» por timeout · capa: test · cambio: espera explícita",
            "causa: la revisión marcó no cumple en «Flujo» · capa: ninguna, proveedor caído · cambio: reintentar",
            "causa: sin confirmar, puertos → exit 1 · capa: pendiente · cambio: repetir 20 veces",
            "causa: falta en «prueba final → exit 1 · no verificable»: falta la capa",
        ]
        self._assert_pasan({"cierre_sano": ["pytest → exit 0", *causas]})
        [error] = self._errores_de_chequeos("pytest → exit 1", *causas)
        self.assertTrue(error.endswith("pytest → exit 1"), error)

    def test_parser_falla_no_exige_chequeos(self):
        cierre = _load_cierre()
        for chequeos in ("", "pytest → exit 1\n"):
            parsed = cierre.parsear_ultima_prueba_final(
                "## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
                f"prueba final: falla · commit {'a' * 40}\n{chequeos}"
            )
            self.assertEqual(parsed["errores"], [])

    # --- Tests de cierre resumen ---

    def test_resumen_ordena_lo_mas_dudoso_segun_hallazgos_y_sobre_archivada(self):
        base, sha = self._crear_feature_firmada("demo")
        dec_dir = base / "decisiones"
        dec_dir.mkdir()
        # 1: limpia en todo salvo Sin verificar:
        (dec_dir / "1-cache.md").write_text(
            "# 1. Caché\nEstado: aceptada · Fecha: 2026-12-20 · Firmó: orquestador\n\n"
            "## Opciones\n- **A.** Pros: simple. Contras: lento.\n- **B.** Pros: rápido. Contras: complejo.\n\n"
            "## Elegida y por qué\nA, por simple.\nSin verificar: latencia bajo carga\n\n"
            "## Cómo revertirla\nRevertir caché.\n",
            encoding="utf-8",
        )
        # 2: nadie más revisó (solo autor, sin revisor independiente)
        (dec_dir / "2-cola.md").write_text(
            "# 2. Cola\nEstado: aceptada · Fecha: 2026-12-20 · Firmó: orquestador\n\n"
            "## Opciones\n- **X.** Pros: ok. Contras: no.\n- **Y.** Pros: no. Contras: si.\n\n"
            "## Elegida y por qué\nX.\nSin verificar: ninguno\n\n"
            "## Cómo revertirla\nRevertir cola.\n",
            encoding="utf-8",
        )
        # 3: tuvo riesgo aceptado / disenso
        (dec_dir / "3-retry.md").write_text(
            "# 3. Reintentos\nEstado: aceptada · Fecha: 2026-12-20 · Firmó: orquestador\n\n"
            "## Opciones\n- **R1.** Pros: ok. Contras: .\n- **R2.** Pros: .\n\n"
            "## Elegida y por qué\nR1.\nSin verificar: ninguno\n\n"
            "## Cómo revertirla\nRevertir retry.\n",
            encoding="utf-8",
        )
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f'Resultado esperado · "Métrica en prod" → no verificable · sin tráfico real\n',
        )
        # Archivar antes del resumen
        self._git(self.wt, "add", "intent/demo")
        self._git(self.wt, "commit", "-q", "-m", "docs: add decisions")
        (self.wt / "intent" / "archivo").mkdir(parents=True, exist_ok=True)
        self._git(self.wt, "mv", "intent/demo", "intent/archivo/demo")
        self._git(self.wt, "commit", "-q", "-m", "docs: archive demo")

        self._write_hallazgos([
            # 1: revisada independientemente, sin riesgo/descartado -> queda 3ra (solo Sin verificar)
            {"tipo": "revision", "id": "r_" + "1" * 12, "fecha": "2026-12-20T10:15:00Z",
             "run": "run_1", "paso": "concilio", "sobre": "decision:demo/1",
             "base": "0" * 40, "commit": sha, "autor": "term_orq",
             "revisores": [{"nombre": "rev", "clave": "dispatch:ctx_1", "modelo": None, "effort": None}]},
            # 2: solo el propio autor -> no cuenta como revisada -> queda 2da
            {"tipo": "revision", "id": "r_" + "2" * 12, "fecha": "2026-12-20T10:16:00Z",
             "run": "run_1", "paso": "concilio", "sobre": "decision:demo/2",
             "base": "0" * 40, "commit": sha, "autor": "term_orq",
             "revisores": [{"nombre": "autor", "clave": "terminal:term_orq", "modelo": None, "effort": None}]},
            # 3: revisada independientemente con riesgo aceptado -> queda 1ra
            {"tipo": "revision", "id": "r_" + "3" * 12, "fecha": "2026-12-20T10:17:00Z",
             "run": "run_1", "paso": "concilio", "sobre": "decision:demo/3",
             "base": "0" * 40, "commit": sha, "autor": "term_orq",
             "revisores": [{"nombre": "rev", "clave": "dispatch:ctx_2", "modelo": None, "effort": None}]},
            {"tipo": "hallazgo", "id": "h_" + "3" * 12, "revision": "r_" + "3" * 12,
             "encontrado_por": ["rev"], "severidad": "importante", "desenlace": "riesgo",
             "ubicacion": "decision:demo/3", "titulo": "Riesgo de backoff"},
        ])

        res = self._run("resumen", "demo")
        self.assertEqual(res.returncode, 0, res.stderr)
        out = res.stdout
        self.assertIn("## Lo más dudoso", out)
        self.assertIn("Métrica en prod", out)
        self.assertIn("## Qué se hizo", out)
        self.assertIn("## Qué se descartó", out)
        self.assertIn("## Costo", out)
        self.assertIn("## Cómo revertir", out)

        # Orden dentro de Lo más dudoso: no verificable, luego 3 (riesgo), 2 (sin revisor), 1 (Sin verificar)
        pos_nv = out.index("Métrica en prod")
        pos_3 = out.index("Reintentos")
        pos_2 = out.index("Cola")
        pos_1 = out.index("Caché")
        self.assertLess(pos_nv, pos_3)
        self.assertLess(pos_3, pos_2)
        self.assertLess(pos_2, pos_1)
        self.assertIn("Revertir retry", out)
        self.assertIn("Revertir cola", out)
        self.assertIn("Revertir caché", out)

        # Un hallazgo del revisor de cierre (prueba-final) sobre decisión 1 la sube sobre la 2; nada la baja
        self._write_hallazgos([
            {"tipo": "revision", "id": "r_" + "1" * 12, "fecha": "2026-12-20T10:15:00Z",
             "run": "run_1", "paso": "concilio", "sobre": "decision:demo/1",
             "base": "0" * 40, "commit": sha, "autor": "term_orq",
             "revisores": [{"nombre": "rev", "clave": "dispatch:ctx_1", "modelo": None, "effort": None}]},
            {"tipo": "revision", "id": "r_" + "4" * 12, "fecha": "2026-12-20T10:30:00Z",
             "run": "run_1", "paso": "prueba-final", "sobre": "decision:demo/1",
             "base": "0" * 40, "commit": sha, "autor": "term_orq",
             "revisores": [{"nombre": "pf", "clave": "dispatch:ctx_pf", "modelo": None, "effort": None}]},
            {"tipo": "hallazgo", "id": "h_" + "4" * 12, "revision": "r_" + "4" * 12,
             "encontrado_por": ["pf"], "severidad": "importante", "desenlace": "aplicado",
             "ubicacion": "decision:demo/1", "titulo": "Falta timeout"},
            # Revisión limpia de prueba-final sobre decisión 2 NO la baja
            {"tipo": "revision", "id": "r_" + "5" * 12, "fecha": "2026-12-20T10:31:00Z",
             "run": "run_1", "paso": "prueba-final", "sobre": "decision:demo/2",
             "base": "0" * 40, "commit": sha, "autor": "term_orq",
             "revisores": [{"nombre": "pf", "clave": "dispatch:ctx_pf", "modelo": None, "effort": None}]},
        ])
        res2 = self._run("resumen", "demo")
        self.assertEqual(res2.returncode, 0, res2.stderr)
        self.assertLess(res2.stdout.index("Caché"), res2.stdout.index("Cola"))

    def test_resumen_costo_parcial_si_falta_tarifa_o_cobertura(self):
        base, sha = self._crear_feature_firmada("demo", archivar=True)
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f'Resultado esperado · "Funciona" → cumple · app.py:1\n',
        )
        self._set_inbox([self._alta_msg("demo", "run_1")])
        self._set_tasks("run_1", [
            {"id": "t_1", "task_title": "paso 1: algo", "status": "completed", "parent_id": None, "dispatch_id": "ctx_w1"},
            {"id": "t_2", "task_title": "paso 2: otro", "status": "completed", "parent_id": None, "dispatch_id": "ctx_w2"},
        ])
        self._set_workers("run_1", [
            {"dispatchId": "ctx_w1", "taskId": "t_1", "agentTerminalHandle": "term_w1",
             "projection": {"provider": {"id": "claude-code", "model": "claude-opus-5-5"}}},
            {"dispatchId": "ctx_w2", "taskId": "t_2", "agentTerminalHandle": "term_w2",
             "projection": {"provider": {"id": "openai", "model": "modelo-sin-tarifa-x"}}},
        ])
        ev1 = {
            "recibido": "2026-12-20T10:02:00Z",
            "senal": "logs",
            "servicio": "claude-code",
            "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_w1", "orca.worktree.id": f"repo::{self.wt}"},
            "nombre": "claude_code.api_request",
            "inicio": "2026-12-20T10:02:00Z",
            "atributos": {"session.id": "s1", "model": "claude-opus-5-5", "input_tokens": 100, "cache_read_tokens": 0, "output_tokens": 20, "cost_usd": 0.05},
        }
        ev2 = {
            "recibido": "2026-12-20T10:03:00Z",
            "senal": "logs",
            "servicio": "codex_cli_rs",
            "recurso": {"service.name": "codex_cli_rs", "orca.terminal.handle": "term_w2", "orca.worktree.id": f"repo::{self.wt}"},
            "nombre": "codex.sse_event",
            "inicio": "2026-12-20T10:03:00Z",
            "atributos": {"conversation.id": "c1", "model": "modelo-sin-tarifa-x", "input_token_count": 80, "cached_token_count": 0, "output_token_count": 10},
        }
        (self.otel_dir / "2026-12-20.jsonl").write_text(
            json.dumps(ev1) + "\n" + json.dumps(ev2) + "\n",
            encoding="utf-8",
        )
        res = self._run("resumen", "demo")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("parcial", res.stdout.casefold())

    # --- Tests de cierre revertir ---

    def test_revertir_archivada_commitea_solo_decision_sin_arrastrar_ni_repetir(self):
        base, _ = self._crear_feature_firmada("demo", archivar=True)
        dec_dir = base / "decisiones"
        dec_dir.mkdir()
        dec_file = dec_dir / "1-elegir.md"
        dec_file.write_text(
            "# 1. Elegir\nEstado: aceptada · Fecha: 2026-12-19 · Firmó: orquestador\n\n"
            "## Contexto\nctx\n\n## Opciones\n- **A.** Pros: x. Contras: y.\n\n"
            "## Elegida y por qué\nA\nSin verificar: ninguno\n\n"
            "## Cómo revertirla\nDeshacer A.\n\n## Quién decidió\norquestador\n",
            encoding="utf-8",
        )
        self._git(self.wt, "add", str(dec_file.relative_to(self.wt)))
        self._git(self.wt, "commit", "-q", "-m", "docs: add decision 1")

        # Dejar otro archivo staged en el índice y otro sucio en el worktree
        (self.wt / "staged.txt").write_text("staged\n", encoding="utf-8")
        self._git(self.wt, "add", "staged.txt")
        (self.wt / "app.py").write_text("dirty\n", encoding="utf-8")

        res = self._run("revertir", "demo", "1", "--fuente", "msg_rev_1", ahora="2026-12-20T12:00:00Z")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

        contenido = dec_file.read_text(encoding="utf-8")
        self.assertIn("Estado: revertida por Denis · 2026-12-20 · msg_rev_1", contenido)
        self.assertIn("Firmó: orquestador", contenido)

        committed = self._git(self.wt, "show", "--name-only", "--format=", "HEAD").splitlines()
        self.assertEqual(committed, ["intent/archivo/demo/decisiones/1-elegir.md"])
        self.assertEqual(self._git(self.wt, "diff", "--cached", "--name-only").splitlines(), ["staged.txt"])
        self.assertEqual((self.wt / "app.py").read_text(encoding="utf-8"), "dirty\n")

        # Repetir con la misma decisión no hace otro commit
        head_antes = self._git(self.wt, "rev-parse", "HEAD")
        res2 = self._run("revertir", "demo", "1", "--fuente", "msg_rev_1", ahora="2026-12-21T12:00:00Z")
        self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)
        self.assertEqual(self._git(self.wt, "rev-parse", "HEAD"), head_antes)

    def test_revertir_no_saltea_hooks_y_restaura_si_hook_rechaza(self):
        base, _ = self._crear_feature_firmada("demo", archivar=True)
        dec_dir = base / "decisiones"
        dec_dir.mkdir()
        dec_file = dec_dir / "1-elegir.md"
        original = (
            "# 1. Elegir\nEstado: aceptada · Fecha: 2026-12-19 · Firmó: orquestador\n\n"
            "## Cómo revertirla\nDeshacer.\n"
        )
        dec_file.write_text(original, encoding="utf-8")
        self._git(self.wt, "add", str(dec_file.relative_to(self.wt)))
        self._git(self.wt, "commit", "-q", "-m", "docs: add decision 1")

        hook = self.repo / ".git" / "hooks" / "pre-commit"
        hook.write_text("#!/usr/bin/env sh\necho hook_blocked >&2\nexit 1\n", encoding="utf-8")
        hook.chmod(0o755)

        res = self._run("revertir", "demo", "1", "--fuente", "term_sup")
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
        self.assertEqual(dec_file.read_text(encoding="utf-8"), original)

    def test_revertir_sale_4_sin_tocar_si_decision_tiene_cambios_stageados_o_sin_commitear(self):
        base, _ = self._crear_feature_firmada("demo", archivar=True)
        dec_dir = base / "decisiones"
        dec_dir.mkdir()
        dec_file = dec_dir / "1-elegir.md"
        committed_txt = (
            "# 1. Elegir\nEstado: aceptada · Fecha: 2026-12-19 · Firmó: orquestador\n\n"
            "## Cómo revertirla\nDeshacer.\n"
        )
        dec_file.write_text(committed_txt, encoding="utf-8")
        rel_dec = str(dec_file.relative_to(self.wt))
        self._git(self.wt, "add", rel_dec)
        self._git(self.wt, "commit", "-q", "-m", "docs: add decision 1")

        # Caso 1: cambio ajeno ya stageado en el mismo archivo de la decisión
        staged_txt = committed_txt + "\nNota ajena stageada.\n"
        dec_file.write_text(staged_txt, encoding="utf-8")
        self._git(self.wt, "add", rel_dec)
        head_antes = self._git(self.wt, "rev-parse", "HEAD")

        res_staged = self._run("revertir", "demo", "1", "--fuente", "msg_rev_1")
        self.assertEqual(res_staged.returncode, 4, res_staged.stdout + res_staged.stderr)
        self.assertEqual(self._git(self.wt, "rev-parse", "HEAD"), head_antes)
        self.assertEqual(dec_file.read_text(encoding="utf-8"), staged_txt)
        self.assertEqual(self._git(self.wt, "diff", "--cached", "--name-only").splitlines(), [rel_dec])

        # Caso 2: cambio sin commitear en el worktree sobre el archivo de la decisión
        self._git(self.wt, "reset", "-q", "HEAD", "--", rel_dec)
        dirty_txt = committed_txt + "\nCambio local sin stage.\n"
        dec_file.write_text(dirty_txt, encoding="utf-8")

        res_dirty = self._run("revertir", "demo", "1", "--fuente", "msg_rev_1")
        self.assertEqual(res_dirty.returncode, 4, res_dirty.stdout + res_dirty.stderr)
        self.assertEqual(self._git(self.wt, "rev-parse", "HEAD"), head_antes)
        self.assertEqual(dec_file.read_text(encoding="utf-8"), dirty_txt)

    def test_resumen_descarta_opciones_no_elegidas_y_lee_como_deshacer_multilinea(self):
        base, sha = self._crear_feature_firmada("demo")
        (base / "plan.md").write_text(
            "# Plan: demo\nEstado: aceptado · Firmó: orquestador · Revisión: ctx_plan\n\n"
            "## Entrega y vuelta atrás\n"
            "Antes de la prueba final: ok.\n"
            "Después del merge: nada.\n"
            "Comprobación: ok.\n"
            "Señal para volver atrás: fallo.\n"
            "Cómo deshacer: primer paso del plan\n"
            "  y segundo paso en otra línea.\n",
            encoding="utf-8",
        )
        dec_dir = base / "decisiones"
        dec_dir.mkdir()
        (dec_dir / "1-op.md").write_text(
            "# 1. Opciones\nEstado: aceptada · Fecha: 2026-12-20 · Firmó: orquestador\n\n"
            "## Opciones\n"
            "- **Opción A — hacer X.** Pros: p. Contras: c.\n"
            "- **Opción B — hacer Y.** Pros: p. Contras: c.\n\n"
            "## Elegida y por qué\n**Opción B**, porque conviene.\n\n"
            "## Cómo revertirla\nVolver a A.\n",
            encoding="utf-8",
        )
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f'Resultado esperado · "Funciona" → cumple · app.py:1\n',
        )
        res = self._run("resumen", "demo")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("segundo paso en otra línea", res.stdout)
        descarto_sec = res.stdout.split("## Qué se descartó", 1)[1].split("## Costo", 1)[0]
        self.assertIn("Opción A", descarto_sec)
        self.assertNotIn("Opción B", descarto_sec)

    # --- Tests de revisión de rama (T4, R2, T5, E7, E6, R5, E12, P4, P12) ---

    def test_frena_ignora_cambios_en_intent_con_acentos_y_espacios_y_pycache(self):
        base, sha = self._crear_feature_firmada("demo")
        nota_con_acento = base / "notas con acento áéí.md"
        nota_con_acento.write_text("inicial\n", encoding="utf-8")
        self._git(self.wt, "add", str(nota_con_acento.relative_to(self.wt)))
        self._git(self.wt, "commit", "-q", "-m", "docs: nota con acento")
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f"pytest → exit 0\n"
            f'Resultado esperado · "Funciona" → cumple · app.py:1\n',
        )
        # Modificar archivo con acentos/espacios dentro de intent/ (primera fila de git status empieza con " M ").
        nota_con_acento.write_text("modificado\n", encoding="utf-8")
        (base / "más espacio ñ.md").write_text("nuevo\n", encoding="utf-8")
        # __pycache__ generado por scripts.
        pycache = self.wt / "scripts" / "__pycache__"
        pycache.mkdir(parents=True)
        (pycache / "cierre.cpython-312.pyc").write_bytes(b"\x00\x01")

        res = self._run("frena", "demo")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_frena_rechaza_archivo_sin_commitear_fuera_de_intent(self):
        base, sha = self._crear_feature_firmada("demo")
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f"pytest → exit 0\n"
            f'Resultado esperado · "Funciona" → cumple · app.py:1\n',
        )
        (self.wt / "extra.py").write_text("x = 1\n", encoding="utf-8")
        res = self._run("frena", "demo")
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
        ev = self._evento(res.stderr)
        self.assertEqual(ev["code"], "uncommitted_changes")
        self.assertIn("extra.py", res.stdout)

    def test_frena_rechaza_rename_sin_commitear_de_afuera_a_intent(self):
        base, sha = self._crear_feature_firmada("demo")
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f"pytest → exit 0\n"
            f'Resultado esperado · "Funciona" → cumple · app.py:1\n',
        )
        self._git(self.wt, "mv", "app.py", "intent/app.py")
        res = self._run("frena", "demo")
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
        ev = self._evento(res.stderr)
        self.assertTrue(any(m.get("code") == "uncommitted_changes" for m in ev["motivos"]), ev)

    def test_frena_punto_bloqueante_sin_cita_es_error_de_formato(self):
        base, sha = self._crear_feature_firmada("demo")
        for line in (
            "Restricciones → no verificable · sin probar",
            "Resultado esperado → no cumple · falta X",
        ):
            with self.subTest(line=line):
                self._escribir_avance(
                    base,
                    f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
                    f"prueba final: aprueba · commit {sha}\n"
                    f"pytest → exit 0\n"
                    f"{line}\n",
                )
                res = self._run("frena", "demo")
                self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
                ev = self._evento(res.stderr)
                self.assertEqual(ev["code"], "invalid_prueba_final")
                self.assertIn("cita", res.stdout.casefold())

    def test_parser_no_cumple_o_no_verificable_incomprensible_va_a_errores(self):
        cierre = _load_cierre()
        sha = "a" * 40
        for line in (
            'Restricciones · "X" → no cumple',
            'Revisión: Restricciones · "X" → no verificable',
            "Revisión: algo no cumple",
            'nota: Restricciones · "X" no verificable',
            '- Restricciones · "X" no cumple',
            "pytest → exit 1 (no cumple)",
            "El instalador no cumple lo pedido",
            'Revisión: Restricciones · "X" → "no cumple" · falta',
            "Revisión: Restricciones · «X» → `no verificable` · sin probar",
            'Revisión: Restricciones · "X" → dudoso · sin evidencia',
            'Revisión: Restricciones · "X" -> `no cumple` · falta',
            'nota: Restricciones · "X" → `no cumple` · falta',
            'nota: Restricciones · "X" → `no cumple` · la entrada → salida cambió',
            'Revisión: Restricciones · "X" → `no cumple` · pytest → exit 1',
            'Revisión: Restricciones · "X" → falla',
            'Restricciones · "X" → `no cumple` · a → cumple · b',
            'Revisión: Restricciones · "X" → `no cumple` · a → cumple · b',
            'nota: Restricciones · "X" -> `no cumple` · a → cumple · b',
            'Restricciones · "X → `no cumple` · a" → cumple · b',
            'Restricciones · "X → `no cumple` · falta "y" → cumple · b',
            'Restricciones · X" → `no cumple` · "y → cumple · b',
            'Restricciones · «X -> "no verificable" · a» → cumple · b',
            'Restricciones · "X → cumple · b',
        ):
            with self.subTest(line=line):
                texto = (
                    f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
                    f"prueba final: aprueba · commit {sha}\n"
                    f"pytest → exit 0\n"
                    f"{line}\n"
                )
                parsed = cierre.parsear_ultima_prueba_final(texto)
                self.assertTrue(parsed["errores"], f"debía ir a errores: {line!r} -> {parsed}")

        # Una flecha dentro de la cita no es un veredicto.
        parsed_cita = cierre.parsear_ultima_prueba_final(
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f"pytest → exit 0\n"
            f'Resultado esperado · "de A → B" → cumple · app.py:1\n'
        )
        self.assertEqual(parsed_cita["errores"], [])
        self.assertEqual(parsed_cita["revisiones"][0]["veredicto"], "cumple")

        # Con formato completo y prefijo Revisión:, no se descarta en silencio: se parsea como revisión bloqueante.
        parsed_rev = cierre.parsear_ultima_prueba_final(
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f"pytest → exit 0\n"
            f'Revisión: Restricciones · "X" → no verificable · sin probar\n'
        )
        self.assertEqual(parsed_rev["errores"], [])
        self.assertEqual(len(parsed_rev["revisiones"]), 1)
        self.assertTrue(cierre._es_punto_bloqueante(parsed_rev["revisiones"][0]))

    def test_parser_causa_y_deuda_no_frenan(self):
        base, sha = self._crear_feature_firmada("demo")
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f"pytest → exit 0\n"
            f'Resultado esperado · "Funciona" → cumple · app.py:1\n'
            f"causa: el test marcó no cumple por fixture vieja\n"
            f"deuda · pruebas · impacto 2 · riesgo 1 · esfuerzo 1 · no verificable sin red\n"
            f"Deuda: dos puntos no verificable ya registrados\n"
            f"nota: todo bien por acá\n"
            f"nota: el flujo entrada → salida quedó igual\n",
        )
        res = self._run("frena", "demo")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_frena_exige_valida_en_segundo_plano_y_acepta_no_delegado_en_foco(self):
        # 1. En segundo-plano, si firma verificar devolviera no-delegado con exit 0, cierre frena debe rechazar.
        base, sha = self._crear_feature_firmada("demo", nivel="segundo-plano")
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f"pytest → exit 0\n"
            f'Resultado esperado · "Funciona" → cumple · app.py:1\n',
        )
        wrapper = (
            "import importlib.machinery, importlib.util, subprocess, sys\n"
            "real_run = subprocess.run\n"
            "def fake_run(cmd, *a, **kw):\n"
            "    if len(cmd) >= 5 and str(cmd[1]).endswith('/firma') and 'verificar' in cmd:\n"
            "        return subprocess.CompletedProcess(cmd, 0, stdout='no-delegado\\n', stderr='{\"event\":\"firma\",\"outcome\":\"success\"}\\n')\n"
            "    return real_run(cmd, *a, **kw)\n"
            "subprocess.run = fake_run\n"
            "loader = importlib.machinery.SourceFileLoader('cierre_mod', sys.argv[1])\n"
            "spec = importlib.util.spec_from_loader('cierre_mod', loader)\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "loader.exec_module(mod)\n"
            "sys.exit(mod.main(sys.argv[2:]))\n"
        )
        res = subprocess.run(
            [sys.executable, "-c", wrapper, str(CIERRE), "--proyecto", str(self.wt), "frena", "demo"],
            env=self.env, capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
        ev = self._evento(res.stderr)
        self.assertEqual(ev["code"], "unexpected_firma_result")

        # 2. En foco con artefactos firmados por Denis, no-delegado sigue valiendo.
        base_f, sha_f = self._crear_feature_firmada("foco-feat", nivel="foco")
        for art in ("spec.md", "plan.md"):
            p = base_f / art
            p.write_text(p.read_text(encoding="utf-8").replace("Firmó: orquestador", "Firmó: Denis"), encoding="utf-8")
        self._git(self.wt, "add", "intent/foco-feat")
        self._git(self.wt, "commit", "-q", "-m", "docs: denis signs")
        self._escribir_avance(
            base_f,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha_f}\n"
            f"pytest → exit 0\n"
            f'Resultado esperado · "Funciona" → cumple · app.py:1\n',
        )
        ok = self._run("frena", "foco-feat")
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)

    def test_frena_con_nivel_ilegible_frena(self):
        base, sha = self._crear_feature_firmada("demo")
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f"pytest → exit 0\n"
            f'Resultado esperado · "Funciona" → cumple · app.py:1\n',
        )
        for label, raw in (("basura", b"otra-cosa\n"), ("utf8_roto", b"\xff\xfe\n")):
            with self.subTest(case=label):
                (self.control / "nivel").write_bytes(raw)
                res = self._run("frena", "demo")
                self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
                ev = self._evento(res.stderr)
                self.assertEqual(ev["code"], "invalid_nivel")

    def test_resumen_medidas_error_sale_como_sin_datos_sin_traceback(self):
        base, sha = self._crear_feature_firmada("demo")
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f'Resultado esperado · "Funciona" → cumple · app.py:1\n',
        )
        wrapper = (
            "import importlib.machinery, importlib.util, sys\n"
            "loader = importlib.machinery.SourceFileLoader('cierre_mod', sys.argv[1])\n"
            "spec = importlib.util.spec_from_loader('cierre_mod', loader)\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "loader.exec_module(mod)\n"
            "def boom(*a, **kw):\n"
            "    raise mod.medidas.MedidasError('leer decisiones', 'bad_decision', 'falló')\n"
            "mod.medidas.leer_decisiones_feature = boom\n"
            "sys.exit(mod.main(sys.argv[2:]))\n"
        )
        res = subprocess.run(
            [sys.executable, "-c", wrapper, str(CIERRE), "--proyecto", str(self.wt), "resumen", "demo"],
            env=self.env, capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertNotIn("Traceback", res.stderr)
        self.assertIn("sin datos", res.stdout.casefold())
        ev = self._evento(res.stderr)
        self.assertEqual(ev["outcome"], "degraded")

    def test_resumen_medidas_error_al_medir_un_run_sale_como_sin_datos(self):
        base, sha = self._crear_feature_firmada("demo", archivar=True)
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f'Resultado esperado · "Funciona" → cumple · app.py:1\n',
        )
        self._set_inbox([self._alta_msg("demo", "run_1")])
        self._set_tasks("run_1", [])
        self._set_workers("run_1", [])
        wrapper = (
            "import importlib.machinery, importlib.util, sys\n"
            "loader = importlib.machinery.SourceFileLoader('cierre_mod', sys.argv[1])\n"
            "spec = importlib.util.spec_from_loader('cierre_mod', loader)\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "loader.exec_module(mod)\n"
            "def boom(*a, **kw):\n"
            "    raise mod.medidas.MedidasError('medir run', 'boom_medir', 'falló')\n"
            "mod.medidas.medir_run = boom\n"
            "sys.exit(mod.main(sys.argv[2:]))\n"
        )
        res = subprocess.run(
            [sys.executable, "-c", wrapper, str(CIERRE), "--proyecto", str(self.wt), "resumen", "demo"],
            env=self.env, capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertNotIn("Traceback", res.stderr)
        self.assertIn("sin datos: boom_medir", res.stdout)
        self.assertEqual(self._evento(res.stderr)["outcome"], "degraded")

    def test_resumen_hallazgos_que_no_se_pueden_leer_salen_como_sin_datos(self):
        self._crear_feature_firmada("demo", archivar=True)
        wrapper = (
            "import importlib.machinery, importlib.util, sys\n"
            "loader = importlib.machinery.SourceFileLoader('cierre_mod', sys.argv[1])\n"
            "spec = importlib.util.spec_from_loader('cierre_mod', loader)\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "loader.exec_module(mod)\n"
            "def boom(*a, **kw):\n"
            "    raise PermissionError('denegado')\n"
            "mod.medidas.leer_hallazgos = boom\n"
            "sys.exit(mod.main(sys.argv[2:]))\n"
        )
        res = subprocess.run(
            [sys.executable, "-c", wrapper, str(CIERRE), "--proyecto", str(self.wt), "resumen", "demo"],
            env=self.env, capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("Hallazgos: sin datos: PermissionError", res.stdout)
        self.assertEqual(self._evento(res.stderr)["outcome"], "degraded")

    def test_main_cierra_con_evento_ante_medidas_error_inesperado(self):
        self._crear_feature_firmada("demo")
        wrapper = (
            "import importlib.machinery, importlib.util, sys\n"
            "loader = importlib.machinery.SourceFileLoader('cierre_mod', sys.argv[1])\n"
            "spec = importlib.util.spec_from_loader('cierre_mod', loader)\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "loader.exec_module(mod)\n"
            "def boom(*a, **kw):\n"
            "    raise mod.medidas.MedidasError('buscar feature', 'boom_medidas', 'falló')\n"
            "mod.medidas.buscar_feature_dir = boom\n"
            "sys.exit(mod.main(sys.argv[2:]))\n"
        )
        res = subprocess.run(
            [sys.executable, "-c", wrapper, str(CIERRE), "--proyecto", str(self.wt), "resumen", "demo"],
            env=self.env, capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertNotIn("Traceback", res.stderr)
        ev = self._evento(res.stderr)
        self.assertEqual(ev["outcome"], "error")
        self.assertEqual(ev["code"], "boom_medidas")

    def test_revertir_timeout_git_commit_restaura_decision(self):
        base, _ = self._crear_feature_firmada("demo", archivar=True)
        dec_dir = base / "decisiones"
        dec_dir.mkdir()
        dec_file = dec_dir / "1-elegir.md"
        original = (
            "# 1. Elegir\nEstado: aceptada · Fecha: 2026-12-19 · Firmó: orquestador\n\n"
            "## Cómo revertirla\nDeshacer.\n"
        )
        dec_file.write_text(original, encoding="utf-8")
        self._git(self.wt, "add", str(dec_file.relative_to(self.wt)))
        self._git(self.wt, "commit", "-q", "-m", "docs: add decision 1")

        wrapper = (
            "import importlib.machinery, importlib.util, subprocess, sys\n"
            "real_run = subprocess.run\n"
            "def fake_run(cmd, *a, **kw):\n"
            "    if len(cmd) >= 4 and cmd[0] == 'git' and 'commit' in cmd:\n"
            "        raise subprocess.TimeoutExpired(cmd, 20)\n"
            "    return real_run(cmd, *a, **kw)\n"
            "subprocess.run = fake_run\n"
            "loader = importlib.machinery.SourceFileLoader('cierre_mod', sys.argv[1])\n"
            "spec = importlib.util.spec_from_loader('cierre_mod', loader)\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "loader.exec_module(mod)\n"
            "sys.exit(mod.main(sys.argv[2:]))\n"
        )
        res = subprocess.run(
            [sys.executable, "-c", wrapper, str(CIERRE), "--proyecto", str(self.wt),
             "revertir", "demo", "1", "--fuente", "msg_rev_1"],
            env=self.env, capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(res.returncode, 1, res.stderr)
        ev = self._evento(res.stderr)
        self.assertEqual(ev["code"], "TimeoutExpired")
        self.assertEqual(dec_file.read_text(encoding="utf-8"), original)

    def test_frena_prueba_final_falla_con_todo_en_cumple(self):
        base, sha = self._crear_feature_firmada("demo")
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: falla · commit {sha}\n"
            f'Resultado esperado · "Funciona" → cumple · app.py:1\n',
        )
        res = self._run("frena", "demo")
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
        ev = self._evento(res.stderr)
        self.assertEqual(ev["code"], "prueba_final_failed")

    def test_frena_commit_probado_no_es_ancestro_de_head(self):
        base, _ = self._crear_feature_firmada("demo")
        # Crear un commit en otra rama que existe como objeto pero no es ancestro de HEAD.
        self._git(self.wt, "branch", "otra-rama")
        self._git(self.wt, "checkout", "-q", "otra-rama")
        (self.wt / "otro.txt").write_text("otro\n", encoding="utf-8")
        self._git(self.wt, "add", "otro.txt")
        self._git(self.wt, "commit", "-q", "-m", "other branch commit")
        other_sha = self._git(self.wt, "rev-parse", "HEAD")
        self._git(self.wt, "checkout", "-q", "feat/demo")

        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {other_sha}\n"
            f"pytest → exit 0\n"
            f'Resultado esperado · "Funciona" → cumple · app.py:1\n',
        )
        res = self._run("frena", "demo")
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
        ev = self._evento(res.stderr)
        self.assertEqual(ev["code"], "tested_commit_not_ancestor")

    def test_frena_avance_sin_commitear_sale_4(self):
        base, sha = self._crear_feature_firmada("demo")
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f"pytest → exit 0\n"
            f'Resultado esperado · "Funciona" → cumple · app.py:1\n',
            commit=True,
        )
        # Editar avance.md sin commitearlo.
        (base / "avance.md").write_text(
            (base / "avance.md").read_text(encoding="utf-8") + "\nLinea sin commitear.\n",
            encoding="utf-8",
        )
        res = self._run("frena", "demo")
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
        ev = self._evento(res.stderr)
        self.assertEqual(ev["code"], "uncommitted_avance")

    def test_resumen_costo_completo_no_marca_parcial(self):
        base, sha = self._crear_feature_firmada("demo", archivar=True)
        self._escribir_avance(
            base,
            f"## 2026-12-20 · prueba final · run run_1 · task_pf\n\n"
            f"prueba final: aprueba · commit {sha}\n"
            f'Resultado esperado · "Funciona" → cumple · app.py:1\n',
        )
        self._set_inbox([self._alta_msg("demo", "run_1")])
        self._set_tasks("run_1", [
            {"id": "t_1", "task_title": "paso 1: algo", "status": "completed", "parent_id": None, "dispatch_id": "ctx_w1"},
        ])
        self._set_workers("run_1", [
            {"dispatchId": "ctx_w1", "taskId": "t_1", "agentTerminalHandle": "term_w1",
             "projection": {"provider": {"id": "claude-code", "model": "claude-opus-5-5"}}},
        ])
        ev_orq = {
            "recibido": "2026-12-20T10:01:00Z",
            "senal": "logs",
            "servicio": "claude-code",
            "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_orq_run_1", "orca.worktree.id": f"repo::{self.wt}"},
            "nombre": "claude_code.api_request",
            "inicio": "2026-12-20T10:01:00Z",
            "atributos": {"session.id": "s_orq", "model": "claude-opus-5-5", "input_tokens": 50, "cache_read_tokens": 0, "output_tokens": 10, "cost_usd": 0.02},
        }
        ev1 = {
            "recibido": "2026-12-20T10:02:00Z",
            "senal": "logs",
            "servicio": "claude-code",
            "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_w1", "orca.worktree.id": f"repo::{self.wt}"},
            "nombre": "claude_code.api_request",
            "inicio": "2026-12-20T10:02:00Z",
            "atributos": {"session.id": "s1", "model": "claude-opus-5-5", "input_tokens": 100, "cache_read_tokens": 0, "output_tokens": 20, "cost_usd": 0.05},
        }
        (self.otel_dir / "2026-12-20.jsonl").write_text(
            json.dumps(ev_orq) + "\n" + json.dumps(ev1) + "\n", encoding="utf-8"
        )
        res = self._run("resumen", "demo")
        self.assertEqual(res.returncode, 0, res.stderr)
        ev = self._evento(res.stderr)
        self.assertEqual(ev["outcome"], "success")
        costo_sec = res.stdout.split("## Costo", 1)[1].split("## Cómo revertir", 1)[0]
        self.assertIn("$0.0700", costo_sec)
        self.assertNotIn("parcial", costo_sec.casefold())


if __name__ == "__main__":
    unittest.main()
