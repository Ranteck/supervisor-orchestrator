import ast
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
SCRIPTS_DIR = TESTS.parent / "skills" / "supervisar" / "scripts"
FIRMA = SCRIPTS_DIR / "firma"
NIVEL = SCRIPTS_DIR / "nivel"


class FirmaTests(unittest.TestCase):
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
            "if os.environ.get('FIRMA_FAIL_ORCA') == '1':\n"
            "    print(json.dumps({'ok': False, 'error': {'code': 'orca_down'}}))\n"
            "    sys.exit(1)\n"
            "if args[:2] == ['orchestration', 'inbox']:\n"
            "    msgs = json.loads(Path(os.environ['FIRMA_INBOX']).read_text(encoding='utf-8'))\n"
            "    print(json.dumps({'id': 'req_i', 'ok': True, 'result': {'messages': msgs}}))\n"
            "    sys.exit(0)\n"
            "if args[:2] == ['orchestration', 'worker-list']:\n"
            "    run_id = args[args.index('--run') + 1]\n"
            "    p = Path(os.environ['FIRMA_WORKERS']) / f'{run_id}.json'\n"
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
            "    p = Path(os.environ['FIRMA_TASKS']) / f'{run_id}.json'\n"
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

        self.env = dict(
            os.environ,
            HOME=str(self.home),
            PATH=f"{self.orca_dir}:{os.environ['PATH']}",
            FIRMA_INBOX=str(self.inbox_file),
            FIRMA_WORKERS=str(self.workers_dir),
            FIRMA_TASKS=str(self.tasks_dir),
        )
        self.env.pop("ORCA_TERMINAL_HANDLE", None)
        self.env.pop("FIRMA_FAIL_ORCA", None)

    @staticmethod
    def _git(cwd, *args):
        proc = subprocess.run(
            ["git", "-C", str(cwd), *args],
            check=True,
            capture_output=True,
            text=True,
        )
        return proc.stdout.strip()

    def _run(self, *args, cwd=None, handle=None, fail_orca=False):
        env = dict(self.env)
        if handle is not None:
            env["ORCA_TERMINAL_HANDLE"] = handle
        if fail_orca:
            env["FIRMA_FAIL_ORCA"] = "1"
        return subprocess.run(
            [sys.executable, str(FIRMA), *args],
            cwd=cwd or self.wt,
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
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
        reg = self.sup_dir / "respuestas.jsonl"
        reg.write_text(
            "".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries),
            encoding="utf-8",
        )

    def _commit_file(self, repo_dir, relpath, content, msg="commit"):
        target = repo_dir / relpath
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        self._git(repo_dir, "add", relpath)
        self._git(repo_dir, "commit", "-q", "-m", msg)
        return self._git(repo_dir, "rev-parse", "HEAD")

    def _set_nivel(self, valor):
        proc = subprocess.run(
            [sys.executable, str(NIVEL), "fijar", valor, "--proyecto", str(self.repo)],
            env={**self.env, "ORCA_TERMINAL_HANDLE": "term_sup"},
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(proc.returncode, 0)

    def _setup_signed_intent(self, slug="demo", run_id="run_demo", orq_handle="term_orq"):
        rel = f"intent/{slug}/intent.md"
        self._commit_file(
            self.wt,
            rel,
            f"# Intención: {slug}\nAutor: Denis · Estado: borrador · Fecha: 2026-12-20\n\n## Problema\nDemo.\n",
            f"intent {slug}",
        )
        h = self._run("huella", rel)
        self.assertEqual(h.returncode, 0, h.stderr)
        huella12 = h.stdout.strip()
        tanda = f"{slug}@{huella12}"
        msgs = [
            {
                "id": f"msg_alta_{slug}",
                "created_at": "2026-12-20T10:00:00Z",
                "subject": f"alta: {rel}",
                "body": f"proyecto: {self.wt} · rama: feat/demo · run: {run_id}",
                "from_handle": orq_handle,
                "to_handle": "run:run_sup",
            },
            {
                "id": f"msg_q1_{slug}",
                "created_at": "2026-12-20T10:01:00Z",
                "subject": "pregunta: ¿Formato?",
                "body": f"tanda: {tanda} 1/1 · opciones: a) CSV (recomendada) · b) JSON",
                "from_handle": orq_handle,
                "to_handle": "run:run_sup",
            },
            {
                "id": f"msg_r1_{slug}",
                "created_at": "2026-12-20T10:02:00Z",
                "subject": "Re: pregunta: ¿Formato?",
                "body": "a",
                "from_handle": "term_sup",
                "to_handle": f"run:{run_id}",
                "thread_id": f"msg_q1_{slug}",
            },
            {
                "id": f"msg_ap_{slug}",
                "created_at": "2026-12-20T10:03:00Z",
                "subject": f"pregunta: ¿Aprobás {rel}?",
                "body": f"versión: {huella12} · opciones: a) aprobar (recomendada) · b) corregir",
                "from_handle": orq_handle,
                "to_handle": "run:run_sup",
            },
            {
                "id": f"msg_rap_{slug}",
                "created_at": "2026-12-20T10:04:00Z",
                "subject": f"Re: pregunta: ¿Aprobás {rel}?",
                "body": "a) aprobar",
                "from_handle": "term_sup",
                "to_handle": f"run:{run_id}",
                "thread_id": f"msg_ap_{slug}",
            },
        ]
        self._set_inbox(msgs)
        self._write_respuestas([
            {"reply_id": f"msg_r1_{slug}", "canal": "panel"},
            {"reply_id": f"msg_rap_{slug}", "canal": "supervisor"},
        ])
        res = self._run("intent", slug, "--pregunta", f"msg_ap_{slug}", handle=orq_handle)
        self.assertEqual(res.returncode, 0, res.stderr)
        self._git(self.wt, "add", rel)
        self._git(self.wt, "commit", "-q", "-m", f"firma intent {slug}")
        return rel, huella12, msgs

    def _add_review(
        self,
        msgs,
        run_id,
        relpath,
        ctx_id,
        task_id,
        rev_handle,
        commit_sha,
        verdict="aprobado",
        task_title=None,
        task_created_at="2099-01-01 00:00:00",
        worker_outcome="succeeded",
        files_modified=None,
        first_line=None,
    ):
        title = task_title if task_title is not None else f"revisión {relpath}"
        line = first_line if first_line is not None else f"revisión: {relpath} · commit {commit_sha} · {verdict}"
        payload = {
            "taskId": task_id,
            "dispatchId": ctx_id,
            "outcome": worker_outcome,
            "filesModified": files_modified or [],
        }
        msgs.append({
            "id": f"msg_wd_{ctx_id}",
            "run_id": run_id,
            "created_at": "2099-01-01T00:01:00Z",
            "subject": f"Worker done: {title}",
            "body": line,
            "type": "worker_done",
            "from_handle": rev_handle,
            "to_handle": f"run:{run_id}",
            "payload": json.dumps(payload),
        })
        self._set_inbox(msgs)
        workers_path = self.workers_dir / f"{run_id}.json"
        workers = json.loads(workers_path.read_text(encoding="utf-8")) if workers_path.exists() else []
        workers.append({
            "dispatchId": ctx_id,
            "taskId": task_id,
            "runId": run_id,
            "workerState": worker_outcome,
            "dispatchStatus": "completed",
            "agentTerminalHandle": rev_handle,
            "terminalState": "released",
            "resource": {"terminalHandle": rev_handle, "priorOwnerDispatchIds": []},
            "projection": {"dispatchId": ctx_id, "role": "worker", "outcome": worker_outcome},
        })
        self._set_workers(run_id, workers)
        tasks_path = self.tasks_dir / f"{run_id}.json"
        tasks = json.loads(tasks_path.read_text(encoding="utf-8")) if tasks_path.exists() else []
        tasks.append({
            "id": task_id,
            "run_id": run_id,
            "parent_id": None,
            "task_title": title,
            "status": "completed",
            "result": json.dumps({"outcome": worker_outcome, "filesModified": files_modified or []}),
            "created_at": task_created_at,
            "completed_at": "2099-01-01T00:01:00Z",
            "assignee_handle": rev_handle,
            "dispatch_id": ctx_id,
        })
        self._set_tasks(run_id, tasks)

    def test_huella_ignora_estado_firmo_y_revision_pero_cambia_con_autor_fecha_y_cuerpo(self):
        rel = "intent/h1/intent.md"
        self._commit_file(
            self.wt, rel,
            "# Intención: h1\nAutor: Denis · Estado: borrador · Fecha: 2026-12-20\n\n## Problema\nUno.\n",
        )
        base = self._run("huella", rel)
        self.assertEqual(base.returncode, 0, base.stderr)
        h12 = base.stdout.strip()
        self.assertRegex(h12, r"^[0-9a-f]{12}$")
        ev = self._evento(base.stderr)
        self.assertEqual((ev["event"], ev["outcome"], ev["huella12"]), ("firma", "success", h12))

        # Cambiar valor de Estado y agregar Firmó/Revisión NO cambia la huella.
        self._commit_file(
            self.wt, rel,
            "# Intención: h1\nAutor: Denis · Estado: aceptado · Fecha: 2026-12-20 · Firmó: orquestador · Revisión: ctx_1\n\n## Problema\nUno.\n",
        )
        misma = self._run("huella", rel)
        self.assertEqual(misma.returncode, 0, misma.stderr)
        self.assertEqual(misma.stdout.strip(), h12)

        # Editar sin commitear NO cambia la huella de HEAD.
        (self.wt / rel).write_text("# Intención: h1\nAutor: Denis · Estado: borrador · Fecha: 2026-12-20\n\n## Problema\nEditado.\n", encoding="utf-8")
        sin_commit = self._run("huella", rel)
        self.assertEqual(sin_commit.returncode, 0, sin_commit.stderr)
        self.assertEqual(sin_commit.stdout.strip(), h12)

        # Cambiar Autor, Fecha o cuerpo SÍ cambia la huella.
        for variante in (
            "# Intención: h1\nAutor: Otro · Estado: borrador · Fecha: 2026-12-20\n\n## Problema\nUno.\n",
            "# Intención: h1\nAutor: Denis · Estado: borrador · Fecha: 2026-12-21\n\n## Problema\nUno.\n",
            "# Intención: h1\nAutor: Denis · Estado: borrador · Fecha: 2026-12-20\n\n## Problema\nDos.\n",
        ):
            self._commit_file(self.wt, rel, variante)
            otra = self._run("huella", rel)
            self.assertEqual(otra.returncode, 0, otra.stderr)
            self.assertNotEqual(otra.stdout.strip(), h12)

        # Archivo no commiteado en HEAD sale 4.
        (self.wt / "intent/h1/nuevo.md").write_text("Estado: borrador\n", encoding="utf-8")
        no_head = self._run("huella", "intent/h1/nuevo.md")
        self.assertEqual(no_head.returncode, 4, no_head.stderr)

    def test_firma_intent_spec_plan_y_verificar_desde_otro_worktree(self):
        _, _, msgs = self._setup_signed_intent("demo", "run_demo", "term_orq")
        intent_text = (self.wt / "intent/demo/intent.md").read_text(encoding="utf-8")
        self.assertIn("Estado: aceptado", intent_text)

        # Spec
        spec_rel = "intent/demo/spec.md"
        sha_spec = self._commit_file(self.wt, spec_rel, "# Spec: demo\nEstado: borrador\n\n- REQ-1 MUST: algo.\n")
        self._add_review(msgs, "run_demo", spec_rel, "ctx_rev_s", "task_rev_s", "term_rev_s", sha_spec[:8])
        res_spec = self._run("spec", "demo", "--revisor", "ctx_rev_s", handle="term_orq")
        self.assertEqual(res_spec.returncode, 0, res_spec.stderr)
        spec_cab = (self.wt / spec_rel).read_text(encoding="utf-8").splitlines()[1]
        self.assertEqual(spec_cab, "Estado: aceptado · Firmó: orquestador · Revisión: ctx_rev_s")
        self._git(self.wt, "add", spec_rel)
        self._git(self.wt, "commit", "-q", "-m", "firma spec")

        # Plan
        plan_rel = "intent/demo/plan.md"
        sha_plan = self._commit_file(self.wt, plan_rel, "# Plan: demo\nEstado: borrador\n\n1. Paso.\n")
        self._add_review(msgs, "run_demo", plan_rel, "ctx_rev_p", "task_rev_p", "term_rev_p", sha_plan)
        res_plan = self._run("plan", "demo", "--revisor", "ctx_rev_p", handle="term_orq")
        self.assertEqual(res_plan.returncode, 0, res_plan.stderr)
        plan_cab = (self.wt / plan_rel).read_text(encoding="utf-8").splitlines()[1]
        self.assertEqual(plan_cab, "Estado: aceptado · Firmó: orquestador · Revisión: ctx_rev_p")
        self._git(self.wt, "add", plan_rel)
        self._git(self.wt, "commit", "-q", "-m", "firma plan")

        # Verificar desde el repo principal (otra sesión/worktree) con --proyecto apuntando a wt y a repo.
        ver_wt = self._run("verificar", "demo", "--hasta", "plan", cwd=self.wt)
        self.assertEqual(ver_wt.returncode, 0, ver_wt.stderr)
        self.assertEqual(ver_wt.stdout.strip(), "válida")

        ver_main = self._run("verificar", "demo", "--hasta", "plan", "--proyecto", str(self.repo), cwd=self.repo)
        # Main repo no tiene feat/demo en HEAD todavía hasta que mergee, pero wt sí: probar otro worktree sobre feat/demo.
        wt2 = self.base / "wt2"
        self._git(self.repo, "worktree", "add", "-q", "--detach", str(wt2), "feat/demo")
        ver_wt2 = self._run("verificar", "demo", "--hasta", "plan", cwd=wt2)
        self.assertEqual(ver_wt2.returncode, 0, ver_wt2.stderr)
        self.assertEqual(ver_wt2.stdout.strip(), "válida")
        self.assertEqual(ver_main.returncode, 4)

    def test_regresion_critica_congela_firmas_del_proyecto(self):
        _, _, msgs = self._setup_signed_intent()
        registro = self.sup_dir / "firmas.jsonl"
        respuestas = self.sup_dir / "respuestas.jsonl"
        respuestas_originales = respuestas.read_text(encoding="utf-8")

        pregunta = dict(id="msg_critical", created_at="2026-12-20T11:00:00Z",
                        subject="pregunta: regresión crítica: export · pérdida de datos",
                        body="opciones: a) volver a foco (recomendada) · b) reanudar las firmas",
                        from_handle="term_export", to_handle="run:run_sup")
        segunda = dict(pregunta, id="msg_critical_2",
                       subject="pregunta: regresión crítica: import · main inutilizable")
        respuesta = dict(id="msg_answer_critical", created_at="2026-12-20T11:01:00Z",
                         subject="Re: " + pregunta["subject"], body="a", from_handle="term_sup",
                         to_handle="run:run_export", thread_id=pregunta["id"])
        anulada = dict(respuesta, subject="decisión: " + pregunta["id"],
                       body="anulada:", to_handle="run:run_sup")
        ajena = dict(pregunta, to_handle="run:run_other_sup")
        self._set_nivel("foco")
        self._set_nivel("segundo-plano")

        self._git(self.repo, "config", "supervisar.principal", "main")
        freno = SCRIPTS_DIR / "freno"
        instalacion = subprocess.run([str(freno), "instalar"], cwd=self.repo,
                                     env=self.env, capture_output=True, text=True)
        self.assertEqual(instalacion.returncode, 0, instalacion.stderr)

        for artefacto, anterior in (("spec", "intent"), ("plan", "spec")):
            rel = f"intent/demo/{artefacto}.md"
            borrador = f"# {artefacto}: demo\nEstado: borrador\n\nContenido.\n"
            sha = self._commit_file(self.wt, rel, borrador)
            ctx = f"ctx_rev_{artefacto}"
            self._add_review(msgs, "run_demo", rel, ctx, f"task_{artefacto}", f"term_{artefacto}", sha)
            original = registro.read_bytes()
            args = (artefacto, "demo", "--revisor", ctx)
            respuestas.write_text(respuestas_originales + json.dumps(
                {"reply_id": respuesta["id"], "canal": "panel"}) + "\n", encoding="utf-8")

            for caso, mail, msg_id in (
                ("abierta", [pregunta], pregunta["id"]),
                ("anulada", [pregunta, anulada], pregunta["id"]),
                ("dos", [pregunta, segunda, respuesta], segunda["id"]),
            ):
                with self.subTest(artefacto=artefacto, caso=caso):
                    self._set_inbox(msgs + mail)
                    try:
                        res = self._run(*args, handle="term_orq")
                        self.assertEqual(res.returncode, 4, res.stderr)
                        evento = self._evento(res.stderr)
                        self.assertEqual(evento["code"], "critical_regression_open")
                        self.assertEqual(evento["msg_id"], msg_id)
                        self.assertEqual(registro.read_bytes(), original)
                        self.assertEqual((self.wt / rel).read_text(), borrador)
                    finally:
                        registro.write_bytes(original)
                        (self.wt / rel).write_text(borrador)

            self._set_inbox(msgs + [pregunta])
            with self.subTest(artefacto=artefacto, caso="servir"):
                payload = dict(artefacto=artefacto, slug="demo", commit=sha,
                               evidencia=ctx, terminal="term_orq")
                pedido = dict(repo=str(self.repo), verbo="firmar", valor=json.dumps(payload))
                try:
                    res = subprocess.run([str(freno), "servir"], cwd=self.repo, env=self.env,
                                         input=json.dumps(pedido) + "\n", capture_output=True, text=True)
                    self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
                    servicio = json.loads(res.stdout)
                    self.assertEqual(servicio["status"], 4)
                    self.assertIn("critical_regression_open", servicio["message"])
                    self.assertIn(pregunta["id"], servicio["message"])
                    self.assertEqual(registro.read_bytes(), original)
                finally:
                    registro.write_bytes(original)

            res = self._run(*args, handle="term_orq", fail_orca=True)
            self.assertNotEqual(res.returncode, 0)
            self.assertEqual(registro.read_bytes(), original)
            res = self._run("verificar", "demo", "--hasta", anterior, fail_orca=True)
            self.assertEqual((res.returncode, res.stdout.strip()), (0, "válida"), res.stderr)

            for caso, mail in (
                ("ajena", [ajena]),
                ("importante sin contestar", [dict(pregunta, id="msg_importante",
                                                   subject="pregunta: regresión importante: export · no abre")]),
                ("respuesta a", [pregunta, respuesta]),
                ("respuesta b", [pregunta, dict(respuesta, body="b")]),
            ):
                with self.subTest(artefacto=artefacto, caso=caso):
                    self._set_inbox(msgs + mail)
                    res = self._run(*args, "--commit", sha, cwd=self.repo)
                    self.assertEqual(res.returncode, 0, res.stderr)

            self._set_inbox(msgs)
            res = self._run(*args, handle="term_orq")
            self.assertEqual(res.returncode, 0, res.stderr)
            self._git(self.wt, "add", rel)
            self._git(self.wt, "commit", "-q", "-m", f"firma {artefacto}")

        self._set_inbox(msgs + [pregunta])
        res = self._run("verificar", "demo", "--hasta", "plan")
        self.assertEqual((res.returncode, res.stdout.strip()), (0, "válida"), res.stderr)

    def test_regresion_critica_salida(self):
        _, _, msgs = self._setup_signed_intent()
        rel = "intent/demo/spec.md"
        borrador = "# spec: demo\nEstado: borrador\n\nContenido.\n"
        sha = self._commit_file(self.wt, rel, borrador)
        ctx = "ctx_rev_spec"
        self._add_review(msgs, "run_demo", rel, ctx, "task_spec", "term_spec", sha)
        registro = self.sup_dir / "firmas.jsonl"
        original = registro.read_bytes()
        respuestas = self.sup_dir / "respuestas.jsonl"
        respuestas_originales = respuestas.read_text()
        niveles = self.control / "niveles.jsonl"
        pregunta = dict(id="msg_critical", created_at="2026-12-20T11:00:00Z",
                        subject="pregunta: regresión crítica: export · pérdida de datos",
                        body="opciones: a) volver a foco (recomendada) · b) reanudar las firmas",
                        from_handle="term_export", to_handle="run:run_sup")
        nueva = dict(pregunta, id="msg_new", created_at="2026-12-20T12:00:00Z",
                     subject=pregunta["subject"] + " · reemplaza a msg_critical")
        tercera = dict(nueva, id="msg_third", created_at="2026-12-20T13:00:00Z",
                       subject=pregunta["subject"] + " · reemplaza a msg_new")
        ajena = dict(nueva, subject="pregunta: otra cosa · reemplaza a msg_critical")
        anulada = dict(pregunta, id="msg_cancel", created_at="2026-12-20T11:30:00Z",
                       subject="decisión: msg_critical", body="anulada:")

        def reply(q, body):
            return dict(id="msg_reply_" + q["id"], created_at="2026-12-20T14:00:00Z",
                        subject="Re: " + q["subject"], body=body, from_handle="term_sup",
                        to_handle="run:run_export", thread_id=q["id"])

        def cambio(fecha, nuevo="segundo-plano"):
            return json.dumps(dict(fecha=fecha, anterior="foco" if nuevo == "segundo-plano" else "segundo-plano",
                                   nuevo=nuevo, pestaña="term_sup")) + "\n"

        posterior = cambio("2026-12-20T11:30:00Z", "foco") + cambio("2026-12-20T12:00:00Z")
        # T3: posterior ocurre en 11:30/12:00, ANTES de reply (14:00), así que no libera.
        despues_reply = cambio("2026-12-20T14:01:00Z", "foco") + cambio("2026-12-20T14:02:00Z")
        despues_reply_ms = cambio("2026-12-20T14:00:00.500Z", "foco") + cambio("2026-12-20T14:00:00.800Z")
        foco_antes_ms = cambio("2026-12-20T14:00:00.100Z", "foco") + cambio("2026-12-20T14:00:00.800Z")
        despues_segundos_viejos = cambio("2026-12-20T14:00:01Z", "foco") + cambio("2026-12-20T14:00:02Z")
        despues_offset = cambio("2026-12-20T16:01:00+02:00", "foco") + cambio("2026-12-20T16:02:00+02:00")
        solo_foco_despues = cambio("2026-12-20T14:01:00Z", "foco")
        solo_sp_despues = cambio("2026-12-20T14:01:00Z", "segundo-plano")
        orden_inverso = cambio("2026-12-20T14:01:00Z", "segundo-plano") + cambio("2026-12-20T14:02:00Z", "foco")
        aviso = dict(anulada, id="msg_aviso", created_at="2026-12-20T15:00:00Z",
                     body="a) volver a foco")
        segunda = dict(nueva, subject=pregunta["subject"])
        casos = [
            ("reemplazada respondida", [pregunta, nueva, reply(nueva, "b")], None, None),
            ("solo vieja respondida", [pregunta, nueva, reply(pregunta, "b")], None, nueva["id"]),
            ("otro asunto", [pregunta, ajena, reply(ajena, "b")], None, pregunta["id"]),
            ("cadena", [pregunta, nueva, tercera, reply(tercera, "b")], None, None),
            ("anulada repreguntada", [pregunta, anulada, nueva, reply(nueva, "b")], None, None),
            ("a sin nivel", [pregunta, reply(pregunta, "a")], None, pregunta["id"]),
            # Cambiado por T3: antes bastaba foco tras la pregunta; ahora foco y segundo-plano deben ser tras la respuesta.
            ("a foco previo a respuesta", [pregunta, reply(pregunta, "a")], posterior, pregunta["id"]),
            ("a tras foco despues de respuesta", [pregunta, reply(pregunta, "a")], despues_reply, None),
            ("a solo foco despues", [pregunta, reply(pregunta, "a")], solo_foco_despues, pregunta["id"]),
            ("a solo sp despues", [pregunta, reply(pregunta, "a")], solo_sp_despues, pregunta["id"]),
            ("a orden inverso", [pregunta, reply(pregunta, "a")], orden_inverso, pregunta["id"]),
            ("a foco mismo segundo ms posterior", [pregunta, dict(reply(pregunta, "a"), created_at="2026-12-20T14:00:00.200Z")], despues_reply_ms, None),
            ("a foco mismo segundo ms anterior", [pregunta, dict(reply(pregunta, "a"), created_at="2026-12-20T14:00:00.200Z")], foco_antes_ms, pregunta["id"]),
            ("a foco en el mismo instante", [pregunta, reply(pregunta, "a")], cambio("2026-12-20T14:00:00Z", "foco") + cambio("2026-12-20T14:00:02Z"), pregunta["id"]),
            ("a dos segundo-plano sin foco", [pregunta, reply(pregunta, "a")], cambio("2026-12-20T14:01:00Z") + cambio("2026-12-20T14:02:00Z"), pregunta["id"]),
            ("a dos foco sin volver", [pregunta, reply(pregunta, "a")], cambio("2026-12-20T14:01:00Z", "foco") + cambio("2026-12-20T14:02:00Z", "foco"), pregunta["id"]),
            ("a registro viejo en segundos", [pregunta, reply(pregunta, "a")], despues_segundos_viejos, None),
            ("aviso posterior", [pregunta, reply(pregunta, "a"), aviso], despues_reply, None),
            ("a cambio anterior", [pregunta, reply(pregunta, "a")], cambio("2026-12-20T10:00:00Z"), pregunta["id"]),
            ("a cambio igual", [pregunta, reply(pregunta, "a")], cambio(pregunta["created_at"]), pregunta["id"]),
            ("a offset anterior", [pregunta, reply(pregunta, "a")], cambio("2026-12-20T12:00:00+02:00"), pregunta["id"]),
            ("a offset posterior", [pregunta, reply(pregunta, "a")], despues_offset, None),
            ("con matiz a", [pregunta, reply(pregunta, "a, pero todavía no")], despues_reply, pregunta["id"]),
            ("b con matiz", [pregunta, reply(pregunta, "b, pero mejor no")], None, pregunta["id"]),
            ("b definitiva con matiz", [pregunta, reply(pregunta, "definitiva: b, pero no")], None, pregunta["id"]),
            ("b seguida de no para", [pregunta, reply(pregunta, "b"), dict(reply(pregunta, "no, pará"), id="msg_r_late", created_at="2026-12-20T14:05:00Z")], None, pregunta["id"]),
            ("a sin cambios", [pregunta, reply(pregunta, "a")], "", pregunta["id"]),
            ("a bytes ilegibles", [pregunta, reply(pregunta, "a")], b"\xff", pregunta["id"]),
            ("a historia truncada", [pregunta, reply(pregunta, "a")], posterior + "no json", pregunta["id"]),
            ("a nivel invalido", [pregunta, reply(pregunta, "a")], cambio("2026-12-20T12:00:00Z", "otro"), pregunta["id"]),
            ("a ilegible", [pregunta, reply(pregunta, "a")], "no json", pregunta["id"]),
            ("a fecha ilegible", [pregunta, reply(pregunta, "a")], cambio("invalida"), pregunta["id"]),
            ("a fecha fuera de rango", [pregunta, reply(pregunta, "a")], cambio("9999-12-31T23:59:59-23:59"), pregunta["id"]),
            ("a pregunta fuera de rango", [dict(pregunta, created_at="0001-01-01T00:00:00+23:59"), reply(pregunta, "a")], posterior, pregunta["id"]),
            ("a pregunta ilegible", [dict(pregunta, created_at="invalida"), reply(pregunta, "a")], posterior, pregunta["id"]),
            ("b sin nivel", [pregunta, reply(pregunta, "b")], None, None),
            ("dos a y b", [pregunta, segunda, reply(pregunta, "a"), reply(segunda, "b")], None, pregunta["id"]),
            ("c", [dict(pregunta, body=pregunta["body"] + " · c) otra"), reply(pregunta, "c")], None, pregunta["id"]),
            ("sí", [dict(pregunta, body="sin opciones"), reply(pregunta, "sí")], None, pregunta["id"]),
        ]
        for asunto in ("Regresión crítica: export", "regresion critica: export",
                       "regresión  crítica: export", "regresión crítica:export",
                       "regresión crítica - export", "regresión crítica"):
            casos.append((asunto, [dict(pregunta, subject="pregunta: " + asunto)], None, pregunta["id"]))
        for asunto in ("pregunta: ¿Hay regresión crítica?", "pregunta: regresión críticamente grave",
                       "regresión crítica: export", "pregunta:regresión crítica: export"):
            casos.append((asunto, [dict(pregunta, subject=asunto)], None, None))

        for caso, mail, historial, bloqueada in casos:
            with self.subTest(caso=caso):
                niveles.unlink(missing_ok=True)
                if isinstance(historial, bytes):
                    niveles.write_bytes(historial)
                elif historial is not None:
                    niveles.write_text(historial)
                respuestas.write_text(respuestas_originales + "".join(
                    json.dumps({"reply_id": m["id"], "canal": "panel"}) + "\n"
                    for m in mail if m["subject"].startswith("Re:")))
                self._set_inbox(msgs + mail)
                try:
                    res = self._run("spec", "demo", "--revisor", ctx, handle="term_orq")
                    self.assertEqual(res.returncode, 4 if bloqueada else 0, res.stderr)
                    if bloqueada:
                        evento = self._evento(res.stderr)
                        self.assertEqual(evento["code"], "critical_regression_open")
                        self.assertEqual(evento["msg_id"], bloqueada)
                        if caso.startswith("a ") or caso == "dos a y b":
                            self.assertIn("foco", evento["detail"])
                        self.assertEqual(registro.read_bytes(), original)
                        self.assertEqual((self.wt / rel).read_text(), borrador)
                finally:
                    registro.write_bytes(original)
                    (self.wt / rel).write_text(borrador)

    def test_intent_tanda_incompleta_reglas_decision_y_cambio_de_version(self):
        rel = "intent/td/intent.md"
        self._commit_file(self.wt, rel, "# Intención: td\nAutor: Denis · Estado: borrador · Fecha: 2026-12-20\n")
        h12 = self._run("huella", rel).stdout.strip()
        tanda = f"td@{h12}"

        base_msgs = [
            {
                "id": "msg_alta_td", "created_at": "2026-12-20T10:00:00Z",
                "subject": f"alta: {rel}", "body": f"proyecto: {self.wt} · rama: feat/demo · run: run_td",
                "from_handle": "term_orq", "to_handle": "run:run_sup",
            },
            {
                "id": "msg_t1", "created_at": "2026-12-20T10:01:00Z",
                "subject": "pregunta: ¿Uno?", "body": f"tanda: {tanda} 1/2 · opciones: a) sí (recomendada) · b) no",
                "from_handle": "term_orq", "to_handle": "run:run_sup",
            },
            {
                "id": "msg_t2", "created_at": "2026-12-20T10:01:30Z",
                "subject": "pregunta: ¿Dos?", "body": f"tanda: {tanda} 2/2 · opciones: a) sí (recomendada) · b) no",
                "from_handle": "term_orq", "to_handle": "run:run_sup",
            },
            {
                "id": "msg_r1", "created_at": "2026-12-20T10:02:00Z",
                "subject": "Re: pregunta: ¿Uno?", "body": "a",
                "from_handle": "term_sup", "to_handle": "run:run_td", "thread_id": "msg_t1",
            },
            {
                "id": "msg_ap", "created_at": "2026-12-20T10:03:00Z",
                "subject": f"pregunta: ¿Aprobás {rel}?",
                "body": f"versión: {h12} · opciones: a) aprobar (recomendada) · b) corregir",
                "from_handle": "term_orq", "to_handle": "run:run_sup",
            },
            {
                "id": "msg_rap", "created_at": "2026-12-20T10:04:00Z",
                "subject": f"Re: pregunta: ¿Aprobás {rel}?", "body": "a",
                "from_handle": "term_sup", "to_handle": "run:run_td", "thread_id": "msg_ap",
            },
        ]
        self._set_inbox(base_msgs)
        self._write_respuestas([
            {"reply_id": "msg_r1", "canal": "panel"},
            {"reply_id": "msg_rap", "canal": "panel"},
        ])
        # Tanda incompleta (1/2) -> sale 4.
        r_inc = self._run("intent", "td", "--pregunta", "msg_ap")
        self.assertEqual(r_inc.returncode, 4, r_inc.stderr)
        self.assertEqual(self._evento(r_inc.stderr)["code"], "incomplete_batch")

        # La segunda pregunta contestada por reglas (estado la da complete, pero respuesta_de_denis no) -> sale 4.
        msgs_reglas = [
            *base_msgs,
            {
                "id": "msg_r2", "created_at": "2026-12-20T10:02:30Z",
                "subject": "Re: pregunta: ¿Dos?", "body": "a",
                "from_handle": "term_sup", "to_handle": "run:run_td", "thread_id": "msg_t2",
            },
        ]
        self._set_inbox(msgs_reglas)
        self._write_respuestas([
            {"reply_id": "msg_r1", "canal": "panel"},
            {"reply_id": "msg_r2", "canal": "reglas"},
            {"reply_id": "msg_rap", "canal": "panel"},
        ])
        r_reg = self._run("intent", "td", "--pregunta", "msg_ap")
        self.assertEqual(r_reg.returncode, 4, r_reg.stderr)
        self.assertEqual(self._evento(r_reg.stderr)["code"], "invalid_batch_answer")

        # Contestada por Denis pero aprobación con opción b) -> sale 4.
        self._write_respuestas([
            {"reply_id": "msg_r1", "canal": "panel"},
            {"reply_id": "msg_r2", "canal": "bot"},
            {"reply_id": "msg_rap", "canal": "panel"},
        ])
        msgs_b = [m if m["id"] != "msg_rap" else {**m, "body": "b) corregir"} for m in msgs_reglas]
        self._set_inbox(msgs_b)
        r_b = self._run("intent", "td", "--pregunta", "msg_ap")
        self.assertEqual(r_b.returncode, 4, r_b.stderr)
        self.assertEqual(self._evento(r_b.stderr)["code"], "approval_rejected")

        # Si una respuesta cambia el intent, la aprobación vieja (versión vieja) sale 4, y nueva aprobación sin otra tanda pasa.
        self._commit_file(self.wt, rel, "# Intención: td\nAutor: Denis · Estado: borrador · Fecha: 2026-12-20\n\nCambio.\n")
        h12_v2 = self._run("huella", rel).stdout.strip()
        self.assertNotEqual(h12_v2, h12)
        msgs_v1_ap = [m if m["id"] != "msg_rap" else {**m, "body": "a"} for m in msgs_reglas]
        self._set_inbox(msgs_v1_ap)
        r_old_v = self._run("intent", "td", "--pregunta", "msg_ap")
        self.assertEqual(r_old_v.returncode, 4, r_old_v.stderr)
        self.assertEqual(self._evento(r_old_v.stderr)["code"], "version_mismatch")

        # Pregunta de aprobación con tanda: adentro -> rechazada aunque versión coincida.
        msgs_con_tanda = [
            *msgs_v1_ap,
            {
                "id": "msg_ap_tanda", "created_at": "2026-12-20T10:05:00Z",
                "subject": f"pregunta: ¿Aprobás {rel}?",
                "body": f"tanda: td@{h12_v2} 1/1 · versión: {h12_v2} · opciones: a) aprobar · b) no",
                "from_handle": "term_orq", "to_handle": "run:run_sup",
            },
            {
                "id": "msg_rap_tanda", "created_at": "2026-12-20T10:05:30Z",
                "subject": "Re: pregunta", "body": "a",
                "from_handle": "term_sup", "to_handle": "run:run_td", "thread_id": "msg_ap_tanda",
            },
        ]
        self._set_inbox(msgs_con_tanda)
        self._write_respuestas([
            {"reply_id": "msg_r1", "canal": "panel"},
            {"reply_id": "msg_r2", "canal": "bot"},
            {"reply_id": "msg_rap", "canal": "panel"},
            {"reply_id": "msg_rap_tanda", "canal": "panel"},
        ])
        r_in_tanda = self._run("intent", "td", "--pregunta", "msg_ap_tanda")
        self.assertEqual(r_in_tanda.returncode, 4, r_in_tanda.stderr)
        self.assertEqual(self._evento(r_in_tanda.stderr)["code"], "approval_in_batch")

        # Nueva aprobación sin tanda y versión nueva -> pasa sin abrir otra tanda.
        msgs_v2_ok = [
            *msgs_v1_ap,
            {
                "id": "msg_ap_v2", "created_at": "2026-12-20T10:06:00Z",
                "subject": f"pregunta: ¿Aprobás {rel} v2?",
                "body": f"versión: {h12_v2} · opciones: a) aprobar (recomendada) · b) corregir",
                "from_handle": "term_orq", "to_handle": "run:run_sup",
            },
            {
                "id": "msg_rap_v2", "created_at": "2026-12-20T10:06:30Z",
                "subject": "Re: pregunta", "body": "a",
                "from_handle": "term_sup", "to_handle": "run:run_td", "thread_id": "msg_ap_v2",
            },
        ]
        self._set_inbox(msgs_v2_ok)
        self._write_respuestas([
            {"reply_id": "msg_r1", "canal": "panel"},
            {"reply_id": "msg_r2", "canal": "bot"},
            {"reply_id": "msg_rap", "canal": "panel"},
            {"reply_id": "msg_rap_v2", "canal": "panel"},
        ])
        r_ok = self._run("intent", "td", "--pregunta", "msg_ap_v2")
        self.assertEqual(r_ok.returncode, 0, r_ok.stderr)

    def test_spec_rechaza_fallos_y_dos_sin_aprobado_da_preguntar(self):
        _, _, msgs = self._setup_signed_intent("f1", "run_f1", "term_orq")
        spec_rel = "intent/f1/spec.md"
        sha1 = self._commit_file(self.wt, spec_rel, "# Spec: f1\nEstado: borrador\n\n- REQ-1 MUST: v1.\n")

        # 1) Sin veredicto
        self._add_review(msgs, "run_f1", spec_rel, "ctx_s0", "task_s0", "term_r0", sha1, first_line="revisión incompleta")
        r_nv = self._run("spec", "f1", "--revisor", "ctx_s0", handle="term_orq")
        self.assertEqual(r_nv.returncode, 4, r_nv.stderr)
        self.assertEqual(self._evento(r_nv.stderr)["code"], "missing_verdict")

        # 2) Otra ruta
        self._add_review(
            msgs, "run_f1", spec_rel, "ctx_otra", "task_otra", "term_otra", sha1,
            first_line=f"revisión: intent/otro/spec.md · commit {sha1} · aprobado",
        )
        r_ruta = self._run("spec", "f1", "--revisor", "ctx_otra", handle="term_orq")
        self.assertEqual(r_ruta.returncode, 4, r_ruta.stderr)
        self.assertEqual(self._evento(r_ruta.stderr)["code"], "wrong_path")

        # 3) Revisor que es el autor (misma terminal del orquestador, o terminal que modificó el archivo)
        self._add_review(msgs, "run_f1", spec_rel, "ctx_orq_self", "task_self", "term_orq", sha1)
        r_self = self._run("spec", "f1", "--revisor", "ctx_orq_self", handle="term_orq")
        self.assertEqual(r_self.returncode, 4, r_self.stderr)
        self.assertEqual(self._evento(r_self.stderr)["code"], "reviewer_is_author")

        self._add_review(
            msgs, "run_f1", spec_rel, "ctx_autor_w", "task_aw", "term_autor", sha1,
            task_title="escribir spec", files_modified=[spec_rel], first_line="listo",
        )
        self._add_review(msgs, "run_f1", spec_rel, "ctx_autor_rev", "task_ar", "term_autor", sha1)
        r_auth = self._run("spec", "f1", "--revisor", "ctx_autor_rev", handle="term_orq")
        self.assertEqual(r_auth.returncode, 4, r_auth.stderr)
        self.assertEqual(self._evento(r_auth.stderr)["code"], "reviewer_is_author")

        # 4) Revisor anterior al commit
        self._add_review(
            msgs, "run_f1", spec_rel, "ctx_old_t", "task_old_t", "term_old_t", sha1,
            task_created_at="2000-01-01 00:00:00",
        )
        r_old_t = self._run("spec", "f1", "--revisor", "ctx_old_t", handle="term_orq")
        self.assertEqual(r_old_t.returncode, 4, r_old_t.stderr)
        self.assertEqual(self._evento(r_old_t.stderr)["code"], "reviewer_before_commit")

        # 5) Commit viejo
        sha2 = self._commit_file(self.wt, spec_rel, "# Spec: f1\nEstado: borrador\n\n- REQ-1 MUST: v2.\n")
        self._add_review(msgs, "run_f1", spec_rel, "ctx_old_c", "task_old_c", "term_old_c", sha1)
        r_old_c = self._run("spec", "f1", "--revisor", "ctx_old_c", handle="term_orq")
        self.assertEqual(r_old_c.returncode, 4, r_old_c.stderr)
        self.assertEqual(self._evento(r_old_c.stderr)["code"], "stale_commit")

        # 6) Borrador sin commitear (editado en disco)
        (self.wt / spec_rel).write_text("# Spec: f1\nEstado: borrador\n\n- REQ-1 MUST: sucio.\n", encoding="utf-8")
        self._add_review(msgs, "run_f1", spec_rel, "ctx_dirty", "task_dirty", "term_dirty", sha2)
        r_dirty = self._run("spec", "f1", "--revisor", "ctx_dirty", handle="term_orq")
        self.assertEqual(r_dirty.returncode, 4, r_dirty.stderr)
        self.assertEqual(self._evento(r_dirty.stderr)["code"], "uncommitted_changes")
        self._git(self.wt, "checkout", "--", spec_rel)

        # 7) Dos revisiones seguidas sin aprobado -> primera con-cambios, segunda preguntar
        msgs_fresh = [m for m in msgs if not m["id"].startswith("msg_wd_")]
        self._set_workers("run_f1", [])
        self._set_tasks("run_f1", [])
        (self.sup_dir / "firmas.jsonl").write_text(
            "\n".join(
                l for l in (self.sup_dir / "firmas.jsonl").read_text(encoding="utf-8").splitlines()
                if json.loads(l).get("tipo") == "firma"
            ) + "\n",
            encoding="utf-8",
        )
        self._add_review(msgs_fresh, "run_f1", spec_rel, "ctx_r1", "task_r1", "term_r1", sha2, verdict="con-cambios")
        res1 = self._run("spec", "f1", "--revisor", "ctx_r1", handle="term_orq")
        self.assertEqual(res1.returncode, 4, res1.stderr)
        ev1 = self._evento(res1.stderr)
        self.assertEqual(ev1["code"], "con-cambios")

        self._add_review(msgs_fresh, "run_f1", spec_rel, "ctx_r2", "task_r2", "term_r2", sha2, verdict="rechazado")
        res2 = self._run("spec", "f1", "--revisor", "ctx_r2", handle="term_orq")
        self.assertEqual(res2.returncode, 4, res2.stderr)
        ev2 = self._evento(res2.stderr)
        self.assertEqual(ev2["code"], "preguntar")

    def test_intent_aceptado_en_foco_y_nivel_vuelto_a_foco(self):
        # Intent aceptado en foco (sin firmas.jsonl), luego proyecto pasa a segundo-plano -> falla firma.
        self._set_nivel("foco")
        self._commit_file(
            self.wt, "intent/foco1/intent.md",
            "# Intención: foco1\nAutor: Denis · Estado: aceptado · Fecha: 2026-12-20\n",
        )
        sha_s = self._commit_file(self.wt, "intent/foco1/spec.md", "# Spec: foco1\nEstado: borrador\n")
        msgs = [{
            "id": "msg_af", "created_at": "2026-12-20T10:00:00Z",
            "subject": "alta: intent/foco1/intent.md",
            "body": f"proyecto: {self.wt} · rama: feat/demo · run: run_foco1",
            "from_handle": "term_orq", "to_handle": "run:run_sup",
        }]
        self._add_review(msgs, "run_foco1", "intent/foco1/spec.md", "ctx_sf", "task_sf", "term_rf", sha_s)

        self._set_nivel("segundo-plano")
        r_ver = self._run("verificar", "foco1", "--hasta", "intent")
        self.assertEqual(r_ver.returncode, 4, r_ver.stderr)
        r_spec = self._run("spec", "foco1", "--revisor", "ctx_sf", handle="term_orq")
        self.assertEqual(r_spec.returncode, 4, r_spec.stderr)

        # Feature aceptada en segundo plano, luego vuelve a foco: plan en borrador espera firma de Denis.
        _, _, msgs2 = self._setup_signed_intent("vuelta", "run_vuelta", "term_orq")
        sha_sp = self._commit_file(self.wt, "intent/vuelta/spec.md", "# Spec: vuelta\nEstado: borrador\n")
        self._add_review(msgs2, "run_vuelta", "intent/vuelta/spec.md", "ctx_vs", "task_vs", "term_rvs", sha_sp)
        self.assertEqual(self._run("spec", "vuelta", "--revisor", "ctx_vs", handle="term_orq").returncode, 0)
        self._git(self.wt, "add", "intent/vuelta/spec.md")
        self._git(self.wt, "commit", "-q", "-m", "spec vuelta")

        sha_pl = self._commit_file(self.wt, "intent/vuelta/plan.md", "# Plan: vuelta\nEstado: borrador\n")
        self._add_review(msgs2, "run_vuelta", "intent/vuelta/plan.md", "ctx_vp", "task_vp", "term_rvp", sha_pl)

        self._set_nivel("foco")
        self.assertEqual(self._run("plan", "vuelta", "--revisor", "ctx_vp", handle="term_orq").returncode, 4)
        self.assertEqual(self._run("verificar", "vuelta", "--hasta", "plan").returncode, 4)

        # Cuando Denis firma el plan manualmente en foco, verificar devuelve no-delegado.
        self._commit_file(self.wt, "intent/vuelta/plan.md", "# Plan: vuelta\nEstado: aceptado\n")
        ver_foco = self._run("verificar", "vuelta", "--hasta", "plan")
        self.assertEqual(ver_foco.returncode, 0, ver_foco.stderr)
        self.assertEqual(ver_foco.stdout.strip(), "no-delegado")

    def test_cambio_en_spec_invalida_spec_y_plan_y_edicion_manual_no_firma(self):
        _, _, msgs = self._setup_signed_intent("inv", "run_inv", "term_orq")
        spec_rel = "intent/inv/spec.md"
        plan_rel = "intent/inv/plan.md"

        sha_s = self._commit_file(self.wt, spec_rel, "# Spec: inv\nEstado: borrador\n\n- REQ-1 MUST: uno.\n")
        self._add_review(msgs, "run_inv", spec_rel, "ctx_is", "task_is", "term_ris", sha_s)
        self.assertEqual(self._run("spec", "inv", "--revisor", "ctx_is", handle="term_orq").returncode, 0)
        self._git(self.wt, "add", spec_rel)
        self._git(self.wt, "commit", "-q", "-m", "spec inv")

        sha_p = self._commit_file(self.wt, plan_rel, "# Plan: inv\nEstado: borrador\n\n1. Uno.\n")
        self._add_review(msgs, "run_inv", plan_rel, "ctx_ip", "task_ip", "term_rip", sha_p)
        self.assertEqual(self._run("plan", "inv", "--revisor", "ctx_ip", handle="term_orq").returncode, 0)
        self._git(self.wt, "add", plan_rel)
        self._git(self.wt, "commit", "-q", "-m", "plan inv")

        # Archivo firmado y luego editado sin commitear -> sale 4.
        (self.wt / plan_rel).write_text("# Plan: inv\nEstado: aceptado · Firmó: orquestador · Revisión: ctx_ip\n\n1. Editado.\n", encoding="utf-8")
        self.assertEqual(self._run("verificar", "inv", "--hasta", "plan").returncode, 4)
        self._git(self.wt, "checkout", "--", plan_rel)

        # Cambiar una línea del spec y commitear invalida spec y plan, también desde otra sesión.
        sha_s2 = self._commit_file(
            self.wt, spec_rel,
            "# Spec: inv\nEstado: aceptado · Firmó: orquestador · Revisión: ctx_is\n\n- REQ-1 MUST: cambiado.\n",
        )
        wt2 = self.base / "wt_otro"
        self._git(self.repo, "worktree", "add", "-q", "--detach", str(wt2), "feat/demo")
        self.assertEqual(self._run("verificar", "inv", "--hasta", "spec", cwd=wt2).returncode, 4)
        self.assertEqual(self._run("verificar", "inv", "--hasta", "plan", cwd=wt2).returncode, 4)

        # Re-firmar el spec deja spec válido, pero el plan viejo sigue inválido hasta re-firmar el plan.
        self._add_review(msgs, "run_inv", spec_rel, "ctx_is2", "task_is2", "term_ris2", sha_s2)
        self.assertEqual(self._run("spec", "inv", "--revisor", "ctx_is2", handle="term_orq").returncode, 0)
        self._git(self.wt, "add", spec_rel)
        self._git(self.wt, "commit", "-q", "-m", "spec inv v2")
        self.assertEqual(self._run("verificar", "inv", "--hasta", "spec").returncode, 0)
        self.assertEqual(self._run("verificar", "inv", "--hasta", "plan").returncode, 4)

        # Editar la cabecera a mano en otro archivo sin firmas.jsonl no crea una firma.
        self._commit_file(
            self.wt, "intent/falsa/intent.md",
            "# Intención: falsa\nAutor: Denis · Estado: aceptado · Firmó: orquestador · Revisión: ctx_fake\n",
        )
        self.assertEqual(self._run("verificar", "falsa", "--hasta", "intent").returncode, 4)

    def test_dos_firmas_simultaneas_no_se_mezclan(self):
        msgs_all = []
        for slug, run_id in (("fa", "run_fa"), ("fb", "run_fb")):
            rel = f"intent/{slug}/intent.md"
            self._commit_file(self.wt, rel, f"# Intención: {slug}\nAutor: Denis · Estado: borrador · Fecha: 2026-12-20\n")
            h12 = self._run("huella", rel).stdout.strip()
            tanda = f"{slug}@{h12}"
            msgs_all.extend([
                {
                    "id": f"msg_alta_{slug}", "created_at": "2026-12-20T10:00:00Z",
                    "subject": f"alta: {rel}", "body": f"proyecto: {self.wt} · rama: feat/demo · run: {run_id}",
                    "from_handle": f"term_orq_{slug}", "to_handle": "run:run_sup",
                },
                {
                    "id": f"msg_q_{slug}", "created_at": "2026-12-20T10:01:00Z",
                    "subject": "pregunta: ¿Ok?", "body": f"tanda: {tanda} 1/1 · opciones: a) sí (recomendada) · b) no",
                    "from_handle": f"term_orq_{slug}", "to_handle": "run:run_sup",
                },
                {
                    "id": f"msg_rq_{slug}", "created_at": "2026-12-20T10:02:00Z",
                    "subject": "Re: pregunta", "body": "a",
                    "from_handle": "term_sup", "to_handle": f"run:{run_id}", "thread_id": f"msg_q_{slug}",
                },
                {
                    "id": f"msg_ap_{slug}", "created_at": "2026-12-20T10:03:00Z",
                    "subject": f"pregunta: ¿Aprobás {rel}?",
                    "body": f"versión: {h12} · opciones: a) aprobar · b) no",
                    "from_handle": f"term_orq_{slug}", "to_handle": "run:run_sup",
                },
                {
                    "id": f"msg_rap_{slug}", "created_at": "2026-12-20T10:04:00Z",
                    "subject": "Re: pregunta", "body": "a",
                    "from_handle": "term_sup", "to_handle": f"run:{run_id}", "thread_id": f"msg_ap_{slug}",
                },
            ])
        self._set_inbox(msgs_all)
        self._write_respuestas([
            {"reply_id": "msg_rq_fa", "canal": "panel"},
            {"reply_id": "msg_rap_fa", "canal": "panel"},
            {"reply_id": "msg_rq_fb", "canal": "bot"},
            {"reply_id": "msg_rap_fb", "canal": "bot"},
        ])

        with ThreadPoolExecutor(max_workers=2) as pool:
            f_a = pool.submit(self._run, "intent", "fa", "--pregunta", "msg_ap_fa")
            f_b = pool.submit(self._run, "intent", "fb", "--pregunta", "msg_ap_fb")
            res_a, res_b = f_a.result(), f_b.result()

        self.assertEqual(res_a.returncode, 0, res_a.stderr)
        self.assertEqual(res_b.returncode, 0, res_b.stderr)
        self._git(self.wt, "add", "intent/fa/intent.md", "intent/fb/intent.md")
        self._git(self.wt, "commit", "-q", "-m", "firmas paralelas")
        self.assertEqual(self._run("verificar", "fa", "--hasta", "intent").stdout.strip(), "válida")
        self.assertEqual(self._run("verificar", "fb", "--hasta", "intent").stdout.strip(), "válida")

    def test_error_orca_o_no_git_sale_1_y_docstring_documenta_contratos(self):
        no_git = self.base / "no_git"
        no_git.mkdir()
        res_ng = self._run("huella", "intent/x/intent.md", cwd=no_git)
        self.assertEqual(res_ng.returncode, 1, res_ng.stderr)
        self.assertEqual(self._evento(res_ng.stderr)["outcome"], "error")

        self._commit_file(self.wt, "intent/err/intent.md", "# Intención: err\nAutor: Denis · Estado: borrador · Fecha: 2026-12-20\n")
        res_orca = self._run("intent", "err", "--pregunta", "msg_x", fail_orca=True)
        self.assertEqual(res_orca.returncode, 1, res_orca.stderr)
        self.assertEqual(self._evento(res_orca.stderr)["outcome"], "error")

        tree = ast.parse(FIRMA.read_text(encoding="utf-8"))
        doc = ast.get_docstring(tree) or ""
        for token in ("firmas.jsonl", "huella", "intent", "spec", "plan", "verificar", "a)"):
            self.assertIn(token, doc)

    def test_raiz_verificar_sin_hasta_otro_run_y_reinicio_de_racha(self):
        # Intent raíz (slug == nombre del repo) y verificar sin --hasta.
        slug = self.repo.name
        rel = "intent/intent.md"
        self._commit_file(self.wt, rel, "# Intención: raíz\nAutor: Denis · Estado: borrador · Fecha: 2026-12-20\n")
        h12 = self._run("huella", rel).stdout.strip()
        tanda = f"{slug}@{h12}"
        msgs = [
            {
                "id": "msg_alta_r", "created_at": "2026-12-20T10:00:00Z",
                "subject": f"alta: {rel}", "body": f"proyecto: {self.wt} · rama: feat/demo · run: run_raiz",
                "from_handle": "term_orq", "to_handle": "run:run_sup",
            },
            {
                "id": "msg_qr", "created_at": "2026-12-20T10:01:00Z",
                "subject": "pregunta: ¿Raíz?", "body": f"tanda: {tanda} 1/1 · opciones: a) sí (recomendada) · b) no",
                "from_handle": "term_orq", "to_handle": "run:run_sup",
            },
            {
                "id": "msg_rqr", "created_at": "2026-12-20T10:02:00Z",
                "subject": "Re: pregunta", "body": "a",
                "from_handle": "term_sup", "to_handle": "run:run_raiz", "thread_id": "msg_qr",
            },
            {
                "id": "msg_apr", "created_at": "2026-12-20T10:03:00Z",
                "subject": f"pregunta: ¿Aprobás {rel}?",
                "body": f"versión: {h12} · opciones: a) aprobar · b) no",
                "from_handle": "term_orq", "to_handle": "run:run_sup",
            },
            {
                "id": "msg_rapr", "created_at": "2026-12-20T10:04:00Z",
                "subject": "Re: pregunta", "body": "a",
                "from_handle": "term_sup", "to_handle": "run:run_raiz", "thread_id": "msg_apr",
            },
        ]
        self._set_inbox(msgs)
        self._write_respuestas([
            {"reply_id": "msg_rqr", "canal": "panel"},
            {"reply_id": "msg_rapr", "canal": "panel"},
        ])
        self.assertEqual(self._run("intent", slug, "--pregunta", "msg_apr").returncode, 0)
        self._git(self.wt, "add", rel)
        self._git(self.wt, "commit", "-q", "-m", "intent raiz")
        self.assertEqual(self._run("verificar", slug).stdout.strip(), "válida")

        # Spec con una revisión vieja con-cambios ANTES de firmar v1, luego firma v1, luego cambio v2 con 1 con-cambios:
        # la racha se reinició con la firma, así que v2 con-cambios no dispara preguntar aún.
        spec_rel = "intent/spec.md"
        sha_s1 = self._commit_file(self.wt, spec_rel, "# Spec: raiz\nEstado: borrador\n\n- REQ-1 MUST: v1.\n")
        self._add_review(
            msgs, "run_raiz", spec_rel, "ctx_old_fail", "task_of", "term_rf1", sha_s1,
            verdict="con-cambios", task_created_at="2099-01-01 01:00:00",
        )
        r_old = self._run("spec", slug, "--revisor", "ctx_old_fail", handle="term_orq")
        self.assertEqual(r_old.returncode, 4, r_old.stderr)

        self._add_review(
            msgs, "run_raiz", spec_rel, "ctx_ok1", "task_ok1", "term_rf2", sha_s1,
            verdict="aprobado", task_created_at="2099-01-01 02:00:00",
        )
        r_ok1 = self._run("spec", slug, "--revisor", "ctx_ok1", handle="term_orq")
        self.assertEqual(r_ok1.returncode, 0, r_ok1.stderr)
        self._git(self.wt, "add", spec_rel)
        self._git(self.wt, "commit", "-q", "-m", "spec raiz v1")

        # Dispatch de otro run rechazado
        self._add_review(
            msgs, "run_ajeno", spec_rel, "ctx_ajeno", "task_aj", "term_aj", sha_s1,
            verdict="aprobado", task_created_at="2099-01-01 03:00:00",
        )
        r_aj = self._run("spec", slug, "--revisor", "ctx_ajeno", handle="term_orq")
        self.assertEqual(r_aj.returncode, 4, r_aj.stderr)
        self.assertEqual(self._evento(r_aj.stderr)["code"], "dispatch_not_in_run")

        # Nuevo cambio v2 con 1 con-cambios -> código con-cambios (no preguntar).
        sha_s2 = self._commit_file(
            self.wt, spec_rel,
            "# Spec: raiz\nEstado: aceptado · Firmó: orquestador · Revisión: ctx_ok1\n\n- REQ-1 MUST: v2.\n",
        )
        self._add_review(
            msgs, "run_raiz", spec_rel, "ctx_v2_fail", "task_v2f", "term_rf3", sha_s2,
            verdict="con-cambios", task_created_at="2099-01-02 00:00:00",
        )
        r_v2 = self._run("spec", slug, "--revisor", "ctx_v2_fail", handle="term_orq")
        self.assertEqual(r_v2.returncode, 4)
        self.assertEqual(self._evento(r_v2.stderr)["code"], "con-cambios")

    def test_commit_mode_signs_from_main_without_touching_worktree(self):
        slug = "srv"
        intent_rel = f"intent/{slug}/intent.md"
        sha_i = self._commit_file(
            self.wt, intent_rel,
            "# Intención: srv\nAutor: Denis · Estado: borrador · Fecha: 2026-12-20\n\n## Preguntas abiertas\nNinguna.\n",
        )
        h12_i = self._run("huella", intent_rel).stdout.strip()
        msgs = [
            {"id": "msg_alta_s", "created_at": "2026-12-20T10:00:00Z", "subject": f"alta: {intent_rel}",
             "body": f"proyecto: {self.wt} · rama: feat/demo · run: run_srv", "from_handle": "term_orq", "to_handle": "run:run_sup"},
            {"id": "msg_ap_s", "created_at": "2026-12-20T10:01:00Z", "subject": f"pregunta: ¿Aprobás {intent_rel}?",
             "body": f"versión: {h12_i} · opciones: a) aprobar · b) no", "from_handle": "term_orq", "to_handle": "run:run_sup"},
            {"id": "msg_rap_s", "created_at": "2026-12-20T10:02:00Z", "subject": "Re: pregunta",
             "body": "a", "from_handle": "term_sup", "to_handle": "run:run_srv", "thread_id": "msg_ap_s"},
        ]
        self._set_inbox(msgs)
        self._write_respuestas([{"reply_id": "msg_rap_s", "canal": "panel"}])

        # Cambio sin commitear en wt no bloquea --commit porque no mira el disco del worktree.
        (self.wt / intent_rel).write_text("dirty on disk", encoding="utf-8")
        res_i = self._run("intent", slug, "--pregunta", "msg_ap_s", "--commit", sha_i, cwd=self.repo)
        self.assertEqual(res_i.returncode, 0, res_i.stderr)
        # No escribe cabecera en wt ni en main.
        self.assertEqual((self.wt / intent_rel).read_text(encoding="utf-8"), "dirty on disk")
        self.assertFalse((self.repo / intent_rel).exists())

        # Restaurar archivo limpio en wt y seguir con spec.
        self._git(self.wt, "checkout", "--", intent_rel)
        spec_rel = f"intent/{slug}/spec.md"
        sha_s1 = self._commit_file(self.wt, spec_rel, "# Spec: srv\nEstado: borrador\n\n- REQ-1 MUST: uno.\n")
        self._add_review(msgs, "run_srv", spec_rel, "ctx_s_cc", "t_cc", "term_r1", sha_s1, verdict="con-cambios")
        res_cc = self._run("spec", slug, "--revisor", "ctx_s_cc", "--commit", sha_s1, "--autor", "term_orq", cwd=self.repo)
        self.assertEqual(res_cc.returncode, 4, res_cc.stderr)
        self.assertEqual(self._evento(res_cc.stderr)["code"], "con-cambios")

        self._add_review(msgs, "run_srv", spec_rel, "ctx_s_ok", "t_ok", "term_r2", sha_s1, verdict="aprobado")
        # Autor pasado por --autor bloquea si coincide con la terminal del revisor.
        res_aut = self._run("spec", slug, "--revisor", "ctx_s_ok", "--commit", sha_s1, "--autor", "term_r2", cwd=self.repo)
        self.assertEqual(res_aut.returncode, 4, res_aut.stderr)
        self.assertEqual(self._evento(res_aut.stderr)["code"], "reviewer_is_author")

        res_ok = self._run("spec", slug, "--revisor", "ctx_s_ok", "--commit", sha_s1, "--autor", "term_orq", cwd=self.repo)
        self.assertEqual(res_ok.returncode, 0, res_ok.stderr)

        # Nuevo commit que cambia spec respecto del revisado -> stale_commit.
        sha_s2 = self._commit_file(self.wt, spec_rel, "# Spec: srv\nEstado: borrador\n\n- REQ-1 MUST: dos.\n")
        res_stale = self._run("spec", slug, "--revisor", "ctx_s_ok", "--commit", sha_s2, "--autor", "term_orq", cwd=self.repo)
        self.assertEqual(res_stale.returncode, 4, res_stale.stderr)
        self.assertEqual(self._evento(res_stale.stderr)["code"], "stale_commit")

    def test_intent_sin_tanda_solo_si_preguntas_abiertas_dice_ninguna(self):
        # 1. Dice Ninguna. -> acepta sin tanda (con aprobación aparte de Denis).
        slug = "nodudas"
        rel = f"intent/{slug}/intent.md"
        self._commit_file(
            self.wt, rel,
            "# Intención: nodudas\nAutor: Denis · Estado: borrador · Fecha: 2026-12-20\n\n"
            "## Preguntas abiertas\nNinguna.\n",
        )
        h12 = self._run("huella", rel).stdout.strip()
        msgs = [
            {"id": "msg_alta_nd", "created_at": "2026-12-20T10:00:00Z", "subject": f"alta: {rel}",
             "body": f"proyecto: {self.wt} · rama: feat/demo · run: run_nd", "from_handle": "term_orq", "to_handle": "run:run_sup"},
            {"id": "msg_ap_nd", "created_at": "2026-12-20T10:01:00Z", "subject": f"pregunta: ¿Aprobás {rel}?",
             "body": f"versión: {h12} · opciones: a) aprobar · b) no", "from_handle": "term_orq", "to_handle": "run:run_sup"},
            {"id": "msg_rap_nd", "created_at": "2026-12-20T10:02:00Z", "subject": "Re: pregunta",
             "body": "a", "from_handle": "term_sup", "to_handle": "run:run_nd", "thread_id": "msg_ap_nd"},
        ]
        self._set_inbox(msgs)
        self._write_respuestas([{"reply_id": "msg_rap_nd", "canal": "panel"}])
        res_ok = self._run("intent", slug, "--pregunta", "msg_ap_nd")
        self.assertEqual(res_ok.returncode, 0, res_ok.stderr)

        # 2. Falta la sección, está vacía o es ambigua -> rechaza con 4.
        casos_mal = [
            ("sin_sec", "# Intención: x\nAutor: Denis · Estado: borrador\n\n## Problema\nX.\n"),
            ("vacia", "# Intención: x\nAutor: Denis · Estado: borrador\n\n## Preguntas abiertas\n\n## Cambios\n"),
            ("ambigua_cond", "# Intención: x\nAutor: Denis · Estado: borrador\n\n## Preguntas abiertas\nNinguna, si Denis acepta.\n"),
            ("ambigua_spec", "# Intención: x\nAutor: Denis · Estado: borrador\n\n## Preguntas abiertas\nNinguna previa al spec. Para el spec: qué va.\n"),
            ("con_pregunta", "# Intención: x\nAutor: Denis · Estado: borrador\n\n## Preguntas abiertas\n- ¿CSV o JSON?\n"),
        ]
        for sub_slug, contenido in casos_mal:
            with self.subTest(caso=sub_slug):
                s_rel = f"intent/{sub_slug}/intent.md"
                self._commit_file(self.wt, s_rel, contenido)
                sh12 = self._run("huella", s_rel).stdout.strip()
                self._set_inbox([
                    {"id": f"alta_{sub_slug}", "created_at": "2026-12-20T10:00:00Z", "subject": f"alta: {s_rel}",
                     "body": f"proyecto: {self.wt} · rama: feat/demo · run: run_{sub_slug}", "from_handle": "term_orq", "to_handle": "run:run_sup"},
                    {"id": f"ap_{sub_slug}", "created_at": "2026-12-20T10:01:00Z", "subject": f"pregunta: ¿Aprobás {s_rel}?",
                     "body": f"versión: {sh12} · opciones: a) aprobar · b) no", "from_handle": "term_orq", "to_handle": "run:run_sup"},
                    {"id": f"rap_{sub_slug}", "created_at": "2026-12-20T10:02:00Z", "subject": "Re: pregunta",
                     "body": "a", "from_handle": "term_sup", "to_handle": f"run:run_{sub_slug}", "thread_id": f"ap_{sub_slug}"},
                ])
                self._write_respuestas([{"reply_id": f"rap_{sub_slug}", "canal": "panel"}])
                res_bad = self._run("intent", sub_slug, "--pregunta", f"ap_{sub_slug}")
                self.assertEqual(res_bad.returncode, 4, res_bad.stderr)

    def test_sin_preguntas_abiertas_rechaza_ocultas_y_acepta_bloque_previo(self):
        # 1) Casos que deben rechazarse (exit 4) aunque tengan "Ninguna." en alguna parte.
        rechazar = [
            (
                "rep",
                "# Intención: rep\nAutor: Denis · Estado: borrador\n\n"
                "## Preguntas abiertas\nNinguna.\n\n## Preguntas abiertas\n- ¿Qué formato?\n",
            ),
            (
                "fence_bt",
                "# Intención: fence_bt\nAutor: Denis · Estado: borrador\n\n"
                "## Preguntas abiertas\n```\n- ¿Oculta?\n```\nNinguna.\n",
            ),
            (
                "fence_tilde",
                "# Intención: fence_tilde\nAutor: Denis · Estado: borrador\n\n"
                "## Preguntas abiertas\n~~~\n- ¿Oculta?\n~~~\nNinguna.\n",
            ),
            (
                "fence_bt_ninguna",
                "# Intención: fence_bt_ninguna\nAutor: Denis · Estado: borrador\n\n"
                "## Preguntas abiertas\n```\nNinguna.\n```\n",
            ),
            (
                "fence_tilde_ninguna",
                "# Intención: fence_tilde_ninguna\nAutor: Denis · Estado: borrador\n\n"
                "## Preguntas abiertas\n~~~\nNinguna.\n~~~\n",
            ),
            (
                "indented_code",
                "# Intención: indented_code\nAutor: Denis · Estado: borrador\n\n"
                "## Preguntas abiertas\nNinguna.\n    - ¿Oculta?\n",
            ),
            (
                "html_comment",
                "# Intención: html_comment\nAutor: Denis · Estado: borrador\n\n"
                "## Preguntas abiertas\nNinguna. <!-- ¿Oculta? -->\n",
            ),
        ]
        for sub_slug, contenido in rechazar:
            with self.subTest(caso=sub_slug):
                s_rel = f"intent/{sub_slug}/intent.md"
                self._commit_file(self.wt, s_rel, contenido)
                sh12 = self._run("huella", s_rel).stdout.strip()
                self._set_inbox([
                    {"id": f"alta_{sub_slug}", "created_at": "2026-12-20T10:00:00Z", "subject": f"alta: {s_rel}",
                     "body": f"proyecto: {self.wt} · rama: feat/demo · run: run_{sub_slug}", "from_handle": "term_orq", "to_handle": "run:run_sup"},
                    {"id": f"msg_ap_{sub_slug}", "created_at": "2026-12-20T10:01:00Z", "subject": f"pregunta: ¿Aprobás {s_rel}?",
                     "body": f"versión: {sh12} · opciones: a) aprobar · b) no", "from_handle": "term_orq", "to_handle": "run:run_sup"},
                    {"id": f"msg_rap_{sub_slug}", "created_at": "2026-12-20T10:02:00Z", "subject": "Re: pregunta",
                     "body": "a", "from_handle": "term_sup", "to_handle": f"run:run_{sub_slug}", "thread_id": f"msg_ap_{sub_slug}"},
                ])
                self._write_respuestas([{"reply_id": f"msg_rap_{sub_slug}", "canal": "panel"}])
                res = self._run("intent", sub_slug, "--pregunta", f"msg_ap_{sub_slug}")
                self.assertEqual(res.returncode, 4, f"{sub_slug}: {res.stdout} {res.stderr}")

        # 2) Sección falsa indentada o dentro de código antes de la real -> sigue pasando.
        aceptar = [
            (
                "ok_ind_prev",
                "# Intención: ok_ind_prev\nAutor: Denis · Estado: borrador\n\n"
                "    ## Preguntas abiertas\n    - ¿Ejemplo?\n\n"
                "## Preguntas abiertas\nNinguna.\n",
            ),
            (
                "ok_code_prev",
                "# Intención: ok_code_prev\nAutor: Denis · Estado: borrador\n\n"
                "```markdown\n## Preguntas abiertas\n- ¿Ejemplo?\n```\n\n"
                "## Preguntas abiertas\nNinguna.\n",
            ),
        ]
        for sub_slug, contenido in aceptar:
            with self.subTest(caso=sub_slug):
                s_rel = f"intent/{sub_slug}/intent.md"
                self._commit_file(self.wt, s_rel, contenido)
                sh12 = self._run("huella", s_rel).stdout.strip()
                self._set_inbox([
                    {"id": f"alta_{sub_slug}", "created_at": "2026-12-20T10:00:00Z", "subject": f"alta: {s_rel}",
                     "body": f"proyecto: {self.wt} · rama: feat/demo · run: run_{sub_slug}", "from_handle": "term_orq", "to_handle": "run:run_sup"},
                    {"id": f"msg_ap_{sub_slug}", "created_at": "2026-12-20T10:01:00Z", "subject": f"pregunta: ¿Aprobás {s_rel}?",
                     "body": f"versión: {sh12} · opciones: a) aprobar · b) no", "from_handle": "term_orq", "to_handle": "run:run_sup"},
                    {"id": f"msg_rap_{sub_slug}", "created_at": "2026-12-20T10:02:00Z", "subject": "Re: pregunta",
                     "body": "a", "from_handle": "term_sup", "to_handle": f"run:run_{sub_slug}", "thread_id": f"msg_ap_{sub_slug}"},
                ])
                self._write_respuestas([{"reply_id": f"msg_rap_{sub_slug}", "canal": "panel"}])
                res = self._run("intent", sub_slug, "--pregunta", f"msg_ap_{sub_slug}")
                self.assertEqual(res.returncode, 0, f"{sub_slug}: {res.stderr}")

    def test_tanda_y_aprobacion_exigen_run_del_alta_vigente_y_ruta_exacta(self):
        # 1) Sin alta -> rechaza con 4 aunque tenga Ninguna. y aprobación válida.
        rel_sa = "intent/sinalta/intent.md"
        self._commit_file(self.wt, rel_sa, "# Intención: sinalta\nAutor: Denis · Estado: borrador\n\n## Preguntas abiertas\nNinguna.\n")
        h_sa = self._run("huella", rel_sa).stdout.strip()
        self._set_inbox([
            {"id": "msg_ap_sa", "created_at": "2026-12-20T10:01:00Z", "subject": f"pregunta: ¿Aprobás {rel_sa}?",
             "body": f"versión: {h_sa} · opciones: a) aprobar · b) no", "from_handle": "term_orq", "to_handle": "run:run_sup"},
            {"id": "msg_rap_sa", "created_at": "2026-12-20T10:02:00Z", "subject": "Re: pregunta",
             "body": "a", "from_handle": "term_sup", "to_handle": "run:run_sa", "thread_id": "msg_ap_sa"},
        ])
        self._write_respuestas([{"reply_id": "msg_rap_sa", "canal": "panel"}])
        self.assertEqual(self._run("intent", "sinalta", "--pregunta", "msg_ap_sa").returncode, 4)

        # 2) Pregunta de aprobación anterior a toda alta -> rechaza con 4.
        rel_pre = "intent/prealta/intent.md"
        self._commit_file(self.wt, rel_pre, "# Intención: prealta\nAutor: Denis · Estado: borrador\n\n## Preguntas abiertas\nNinguna.\n")
        h_pre = self._run("huella", rel_pre).stdout.strip()
        msgs_pre = [
            {"id": "msg_ap_pre", "created_at": "2026-12-20T09:50:00Z", "subject": f"pregunta: ¿Aprobás {rel_pre}?",
             "body": f"versión: {h_pre} · opciones: a) aprobar · b) no", "from_handle": "term_orq", "to_handle": "run:run_sup"},
            {"id": "msg_rap_pre", "created_at": "2026-12-20T09:51:00Z", "subject": "Re: pregunta",
             "body": "a", "from_handle": "term_sup", "to_handle": "run:run_pre", "thread_id": "msg_ap_pre"},
            {"id": "msg_alta_pre", "created_at": "2026-12-20T10:00:00Z", "subject": f"alta: {rel_pre}",
             "body": f"proyecto: {self.wt} · rama: feat/demo · run: run_pre", "from_handle": "term_orq", "to_handle": "run:run_sup"},
        ]
        self._set_inbox(msgs_pre)
        self._write_respuestas([{"reply_id": "msg_rap_pre", "canal": "panel"}])
        self.assertEqual(self._run("intent", "prealta", "--pregunta", "msg_ap_pre").returncode, 4)

        # 3) Tanda y/o aprobación de un run anterior mientras hay un alta vigente más nuevo -> rechaza con 4.
        rel_rn = "intent/runnuevo/intent.md"
        self._commit_file(self.wt, rel_rn, "# Intención: runnuevo\nAutor: Denis · Estado: borrador\n\n## Preguntas abiertas\n- ¿Algo?\n")
        h_rn = self._run("huella", rel_rn).stdout.strip()
        self._set_inbox([
            {"id": "msg_alta_old", "created_at": "2026-12-20T10:00:00Z", "subject": f"alta: {rel_rn}",
             "body": f"proyecto: {self.wt} · rama: feat/demo · run: run_old", "from_handle": "term_old", "to_handle": "run:run_sup"},
            {"id": "msg_q_old", "created_at": "2026-12-20T10:01:00Z", "subject": "pregunta: ¿Algo?",
             "body": f"tanda: runnuevo@{h_rn} 1/1 · opciones: a) sí · b) no", "from_handle": "term_old", "to_handle": "run:run_sup"},
            {"id": "msg_rq_old", "created_at": "2026-12-20T10:02:00Z", "subject": "Re: pregunta",
             "body": "a", "from_handle": "term_sup", "to_handle": "run:run_old", "thread_id": "msg_q_old"},
            {"id": "msg_ap_old", "created_at": "2026-12-20T10:03:00Z", "subject": f"pregunta: ¿Aprobás {rel_rn}?",
             "body": f"versión: {h_rn} · opciones: a) aprobar · b) no", "from_handle": "term_old", "to_handle": "run:run_sup"},
            {"id": "msg_rap_old", "created_at": "2026-12-20T10:04:00Z", "subject": "Re: pregunta",
             "body": "a", "from_handle": "term_sup", "to_handle": "run:run_old", "thread_id": "msg_ap_old"},
            {"id": "msg_alta_new", "created_at": "2026-12-20T11:00:00Z", "subject": f"alta: {rel_rn}",
             "body": f"proyecto: {self.wt} · rama: feat/demo · run: run_new", "from_handle": "term_new", "to_handle": "run:run_sup"},
            {"id": "msg_ap_new", "created_at": "2026-12-20T11:01:00Z", "subject": f"pregunta: ¿Aprobás {rel_rn}?",
             "body": f"versión: {h_rn} · opciones: a) aprobar · b) no", "from_handle": "term_new", "to_handle": "run:run_sup"},
            {"id": "msg_rap_new", "created_at": "2026-12-20T11:02:00Z", "subject": "Re: pregunta",
             "body": "a", "from_handle": "term_sup", "to_handle": "run:run_new", "thread_id": "msg_ap_new"},
        ])
        self._write_respuestas([
            {"reply_id": "msg_rq_old", "canal": "panel"},
            {"reply_id": "msg_rap_old", "canal": "panel"},
            {"reply_id": "msg_rap_new", "canal": "panel"},
        ])
        # Aprobación nueva usando la tanda vieja -> rechaza.
        self.assertEqual(self._run("intent", "runnuevo", "--pregunta", "msg_ap_new").returncode, 4)
        # Aprobación vieja con alta nueva -> rechaza.
        self.assertEqual(self._run("intent", "runnuevo", "--pregunta", "msg_ap_old").returncode, 4)

        # 4) Otro slug que canoniza igual (a-b vs a/b): tanda de a-b no sirve para a/b.
        rel_ab = "intent/a-b/intent.md"
        rel_slash = "intent/a/b/intent.md"
        self._commit_file(self.wt, rel_ab, "# Intención: a-b\nAutor: Denis · Estado: borrador\n\n## Preguntas abiertas\n- ¿X?\n")
        self._commit_file(self.wt, rel_slash, "# Intención: a/b\nAutor: Denis · Estado: borrador\n\n## Preguntas abiertas\n- ¿Y?\n")
        h_ab = self._run("huella", rel_ab).stdout.strip()
        h_slash = self._run("huella", rel_slash).stdout.strip()
        self._set_inbox([
            {"id": "msg_alta_ab", "created_at": "2026-12-20T10:00:00Z", "subject": f"alta: {rel_ab}",
             "body": f"proyecto: {self.wt} · rama: feat/ab · run: run_ab", "from_handle": "term_ab", "to_handle": "run:run_sup"},
            {"id": "msg_q_ab", "created_at": "2026-12-20T10:01:00Z", "subject": "pregunta: ¿X?",
             "body": f"tanda: a-b@{h_ab} 1/1 · opciones: a) sí · b) no", "from_handle": "term_ab", "to_handle": "run:run_sup"},
            {"id": "msg_rq_ab", "created_at": "2026-12-20T10:02:00Z", "subject": "Re: pregunta",
             "body": "a", "from_handle": "term_sup", "to_handle": "run:run_ab", "thread_id": "msg_q_ab"},
            {"id": "msg_alta_slash", "created_at": "2026-12-20T10:03:00Z", "subject": f"alta: {rel_slash}",
             "body": f"proyecto: {self.wt} · rama: feat/slash · run: run_slash", "from_handle": "term_slash", "to_handle": "run:run_sup"},
            {"id": "msg_ap_slash", "created_at": "2026-12-20T10:04:00Z", "subject": f"pregunta: ¿Aprobás {rel_slash}?",
             "body": f"versión: {h_slash} · opciones: a) aprobar · b) no", "from_handle": "term_slash", "to_handle": "run:run_sup"},
            {"id": "msg_rap_slash", "created_at": "2026-12-20T10:05:00Z", "subject": "Re: pregunta",
             "body": "a", "from_handle": "term_sup", "to_handle": "run:run_slash", "thread_id": "msg_ap_slash"},
        ])
        self._write_respuestas([
            {"reply_id": "msg_rq_ab", "canal": "panel"},
            {"reply_id": "msg_rap_slash", "canal": "panel"},
        ])
        self.assertEqual(self._run("intent", "a/b", "--pregunta", "msg_ap_slash").returncode, 4)

        # 5) Traspaso manda un alta nueva con el mismo run -> sigue pasando.
        rel_tr = "intent/traspaso/intent.md"
        self._commit_file(self.wt, rel_tr, "# Intención: traspaso\nAutor: Denis · Estado: borrador\n\n## Preguntas abiertas\n- ¿Duda?\n")
        h_tr = self._run("huella", rel_tr).stdout.strip()
        self._set_inbox([
            {"id": "msg_alta_tr1", "created_at": "2026-12-20T10:00:00Z", "subject": f"alta: {rel_tr}",
             "body": f"proyecto: {self.wt} · rama: feat/tr · run: run_tr", "from_handle": "term_tr1", "to_handle": "run:run_sup"},
            {"id": "msg_q_tr", "created_at": "2026-12-20T10:01:00Z", "subject": "pregunta: ¿Duda?",
             "body": f"tanda: traspaso@{h_tr} 1/1 · opciones: a) sí · b) no", "from_handle": "term_tr1", "to_handle": "run:run_sup"},
            {"id": "msg_rq_tr", "created_at": "2026-12-20T10:02:00Z", "subject": "Re: pregunta",
             "body": "a", "from_handle": "term_sup", "to_handle": "run:run_tr", "thread_id": "msg_q_tr"},
            {"id": "msg_ap_tr", "created_at": "2026-12-20T10:03:00Z", "subject": f"pregunta: ¿Aprobás {rel_tr}?",
             "body": f"versión: {h_tr} · opciones: a) aprobar · b) no", "from_handle": "term_tr1", "to_handle": "run:run_sup"},
            {"id": "msg_rap_tr", "created_at": "2026-12-20T10:04:00Z", "subject": "Re: pregunta",
             "body": "a", "from_handle": "term_sup", "to_handle": "run:run_tr", "thread_id": "msg_ap_tr"},
            {"id": "msg_alta_tr2", "created_at": "2026-12-20T10:05:00Z", "subject": f"alta: {rel_tr}",
             "body": f"proyecto: {self.wt} · rama: feat/tr · run: run_tr", "from_handle": "term_tr2", "to_handle": "run:run_sup"},
        ])
        self._write_respuestas([
            {"reply_id": "msg_rq_tr", "canal": "panel"},
            {"reply_id": "msg_rap_tr", "canal": "panel"},
        ])
        res_tr = self._run("intent", "traspaso", "--pregunta", "msg_ap_tr", handle="term_tr2")
        self.assertEqual(res_tr.returncode, 0, res_tr.stderr)

    def test_lee_buzon_una_sola_vez_y_timeout_socket_supera_servicio(self):
        # Contar invocaciones a `orca orchestration inbox` durante `firma intent` con tanda de 2 preguntas.
        inbox_log = self.base / "inbox_calls.log"
        self.orca.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys\n"
            "from pathlib import Path\n"
            "args = sys.argv[1:]\n"
            "if args[:2] == ['orchestration', 'inbox']:\n"
            f"    with open({repr(str(inbox_log))}, 'a', encoding='utf-8') as f:\n"
            "        f.write('inbox\\n')\n"
            "    msgs = json.loads(Path(os.environ['FIRMA_INBOX']).read_text(encoding='utf-8'))\n"
            "    print(json.dumps({'id': 'req_i', 'ok': True, 'result': {'messages': msgs}}))\n"
            "    sys.exit(0)\n"
            "if args[:2] == ['worktree', 'ps']:\n"
            "    print(json.dumps({'id': 'req_wt', 'ok': True, 'result': {'worktrees': []}}))\n"
            "    sys.exit(0)\n"
            "if args[:2] == ['terminal', 'list']:\n"
            "    print(json.dumps({'id': 'req_tl', 'ok': True, 'result': {'terminals': []}}))\n"
            "    sys.exit(0)\n"
            "sys.exit(1)\n",
            encoding="utf-8",
        )
        self.orca.chmod(0o755)
        rel = "intent/once/intent.md"
        self._commit_file(self.wt, rel, "# Intención: once\nAutor: Denis · Estado: borrador\n\n## Preguntas abiertas\n- ¿1?\n- ¿2?\n")
        h12 = self._run("huella", rel).stdout.strip()
        self._set_inbox([
            {"id": "msg_alta_once", "created_at": "2026-12-20T10:00:00Z", "subject": f"alta: {rel}",
             "body": f"proyecto: {self.wt} · rama: feat/demo · run: run_once", "from_handle": "term_orq", "to_handle": "run:run_sup"},
            {"id": "msg_q1_once", "created_at": "2026-12-20T10:01:00Z", "subject": "pregunta: ¿1?",
             "body": f"tanda: once@{h12} 1/2 · opciones: a) sí · b) no", "from_handle": "term_orq", "to_handle": "run:run_sup"},
            {"id": "msg_q2_once", "created_at": "2026-12-20T10:01:30Z", "subject": "pregunta: ¿2?",
             "body": f"tanda: once@{h12} 2/2 · opciones: a) sí · b) no", "from_handle": "term_orq", "to_handle": "run:run_sup"},
            {"id": "msg_rq1_once", "created_at": "2026-12-20T10:02:00Z", "subject": "Re: pregunta",
             "body": "a", "from_handle": "term_sup", "to_handle": "run:run_once", "thread_id": "msg_q1_once"},
            {"id": "msg_rq2_once", "created_at": "2026-12-20T10:02:30Z", "subject": "Re: pregunta",
             "body": "a", "from_handle": "term_sup", "to_handle": "run:run_once", "thread_id": "msg_q2_once"},
            {"id": "msg_ap_once", "created_at": "2026-12-20T10:03:00Z", "subject": f"pregunta: ¿Aprobás {rel}?",
             "body": f"versión: {h12} · opciones: a) aprobar · b) no", "from_handle": "term_orq", "to_handle": "run:run_sup"},
            {"id": "msg_rap_once", "created_at": "2026-12-20T10:04:00Z", "subject": "Re: pregunta",
             "body": "a", "from_handle": "term_sup", "to_handle": "run:run_once", "thread_id": "msg_ap_once"},
        ])
        self._write_respuestas([
            {"reply_id": "msg_rq1_once", "canal": "panel"},
            {"reply_id": "msg_rq2_once", "canal": "panel"},
            {"reply_id": "msg_rap_once", "canal": "panel"},
        ])
        res = self._run("intent", "once", "--pregunta", "msg_ap_once")
        self.assertEqual(res.returncode, 0, res.stderr)
        calls = inbox_log.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(calls), 1, f"se esperaba 1 lectura de inbox, hubo {len(calls)}")

        # El cliente del socket debe esperar más que el máximo de `freno servir` (50 s).
        import importlib.machinery, importlib.util, socket as pysock
        loader = importlib.machinery.SourceFileLoader("firma_mod_test", str(FIRMA))
        spec_m = importlib.util.spec_from_loader("firma_mod_test", loader)
        firma_mod = importlib.util.module_from_spec(spec_m)
        loader.exec_module(firma_mod)
        timeouts = []
        orig_socket = pysock.socket
        rt_dir = self.base / "rt_timeout"
        rt_dir.mkdir()
        sock_file = rt_dir / "supervisar-freno.sock"
        srv = orig_socket(pysock.AF_UNIX)
        srv.bind(str(sock_file))
        srv.listen(1)
        self.addCleanup(srv.close)

        class _FakeResp:
            def __init__(self, conn):
                self._conn = conn
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def readline(self, *_a):
                return b'{"status":0,"message":""}\n'

        class _FakeClient:
            def __init__(self, *a, **kw):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *a):
                return False
            def settimeout(self, val):
                timeouts.append(val)
            def connect(self, *_a):
                pass
            def sendall(self, *_a):
                pass
            def makefile(self, *_a):
                return _FakeResp(self)

        old_runtime = os.environ.get("XDG_RUNTIME_DIR")
        old_sock = firma_mod._FRENO_SOCKET
        os.environ["XDG_RUNTIME_DIR"] = str(rt_dir)
        firma_mod._FRENO_SOCKET = rt_dir / "absent.sock"
        firma_mod.socket.socket = _FakeClient
        try:
            firma_mod._socket_firmar(self.wt, {"artefacto": "intent", "slug": "once", "commit": "0" * 40, "evidencia": "msg_ap_once", "terminal": ""})
        finally:
            firma_mod._FRENO_SOCKET = old_sock
            firma_mod.socket.socket = orig_socket
            if old_runtime is None:
                os.environ.pop("XDG_RUNTIME_DIR", None)
            else:
                os.environ["XDG_RUNTIME_DIR"] = old_runtime
        self.assertTrue(timeouts and timeouts[0] > 50, f"timeout del cliente ({timeouts}) debe superar 50 s")

    def test_error_claro_sin_traceback_si_falla_cabecera_tras_registrar_firma(self):
        rel = "intent/hdrfail/intent.md"
        self._commit_file(self.wt, rel, "# Intención: hdrfail\nAutor: Denis · Estado: borrador\n\n## Preguntas abiertas\nNinguna.\n")
        h12 = self._run("huella", rel).stdout.strip()
        self._set_inbox([
            {"id": "msg_alta_hf", "created_at": "2026-12-20T10:00:00Z", "subject": f"alta: {rel}",
             "body": f"proyecto: {self.wt} · rama: feat/demo · run: run_hf", "from_handle": "term_orq", "to_handle": "run:run_sup"},
            {"id": "msg_ap_hf", "created_at": "2026-12-20T10:01:00Z", "subject": f"pregunta: ¿Aprobás {rel}?",
             "body": f"versión: {h12} · opciones: a) aprobar · b) no", "from_handle": "term_orq", "to_handle": "run:run_sup"},
            {"id": "msg_rap_hf", "created_at": "2026-12-20T10:02:00Z", "subject": "Re: pregunta",
             "body": "a", "from_handle": "term_sup", "to_handle": "run:run_hf", "thread_id": "msg_ap_hf"},
        ])
        self._write_respuestas([{"reply_id": "msg_rap_hf", "canal": "panel"}])

        carpeta_intent = self.wt / "intent" / "hdrfail"
        carpeta_intent.chmod(0o555)
        self.addCleanup(carpeta_intent.chmod, 0o755)

        res = self._run("intent", "hdrfail", "--pregunta", "msg_ap_hf")
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertNotIn("Traceback", res.stderr)
        self.assertNotIn("Traceback", res.stdout)
        ev = self._evento(res.stderr)
        self.assertEqual(ev["outcome"], "error")
        self.assertTrue(ev.get("firma_registrada"))
        self.assertIn("registrada", ev["detail"].casefold())
        self.assertIn("Estado: aceptado", ev["detail"])
        self.assertIn("Firmó: Denis", ev["detail"])
        firmas_txt = (self.sup_dir / "firmas.jsonl").read_text(encoding="utf-8")
        self.assertIn('"slug":"hdrfail"', firmas_txt)

    def test_t1_aprobacion_estricta_pero_tanda_acepta_matiz(self):
        rel = "intent/estricto/intent.md"
        self._commit_file(self.wt, rel, "# Intención: estricto\nAutor: Denis · Estado: borrador · Fecha: 2026-12-20\n")
        h12 = self._run("huella", rel).stdout.strip()
        tanda = f"estricto@{h12}"

        def setup(r_tanda, r_ap_list):
            msgs = [
                {"id": "msg_alta_e", "created_at": "2026-12-20T10:00:00Z", "subject": f"alta: {rel}",
                 "body": f"proyecto: {self.wt} · rama: feat/demo · run: run_e", "from_handle": "term_orq", "to_handle": "run:run_sup"},
                {"id": "msg_qt", "created_at": "2026-12-20T10:01:00Z", "subject": "pregunta: ¿Formato?",
                 "body": f"tanda: {tanda} 1/1 · opciones: a) CSV (recomendada) · b) JSON", "from_handle": "term_orq", "to_handle": "run:run_sup"},
                {"id": "msg_rt", "created_at": "2026-12-20T10:02:00Z", "subject": "Re: ¿Formato?",
                 "body": r_tanda, "from_handle": "term_sup", "to_handle": "run:run_e", "thread_id": "msg_qt"},
                {"id": "msg_ap_e", "created_at": "2026-12-20T10:03:00Z", "subject": f"pregunta: ¿Aprobás {rel}?",
                 "body": f"versión: {h12} · opciones: a) aprobar (recomendada) · b) corregir", "from_handle": "term_orq", "to_handle": "run:run_sup"},
            ]
            reg = [{"reply_id": "msg_rt", "canal": "panel"}]
            for i, body in enumerate(r_ap_list, start=1):
                rid = f"msg_rap_e_{i}"
                msgs.append({
                    "id": rid, "created_at": f"2026-12-20T10:0{3 + i}:00Z", "subject": "Re: aprobación",
                    "body": body, "from_handle": "term_sup", "to_handle": "run:run_e", "thread_id": "msg_ap_e",
                })
                reg.append({"reply_id": rid, "canal": "panel"})
            self._set_inbox(msgs)
            self._write_respuestas(reg)

        for bad in (["a, pero todavía no"], ["a - no, mejor no"], ["definitiva: a, pero no"], ["a", "no, pará"]):
            with self.subTest(aprobacion=bad):
                setup("a", bad)
                res = self._run("intent", "estricto", "--pregunta", "msg_ap_e")
                self.assertEqual(res.returncode, 4, res.stderr)
                self.assertEqual(self._evento(res.stderr)["code"], "invalid_approval_answer")

        # La pregunta de la tanda sigue aceptando matiz, y con aprobación estricta firma.
        setup("a, pero con UTF-8", ["a) aprobar (recomendada)"])
        ok = self._run("intent", "estricto", "--pregunta", "msg_ap_e")
        self.assertEqual(ok.returncode, 0, ok.stderr)

    def test_t2_intent_rechaza_tanda_invalida(self):
        rel = "intent/tinv/intent.md"
        self._commit_file(
            self.wt, rel,
            "# Intención: tinv\nAutor: Denis · Estado: borrador · Fecha: 2026-12-20\n\n## Preguntas abiertas\nNinguna.\n",
        )
        h12 = self._run("huella", rel).stdout.strip()
        for idx, campo in enumerate((
            "tanda: ",
            "tanda: tinv",
            "tanda: tinv@zzzzzzzzzzzz 1/1",
            f"tanda: tinv@{h12} 2/1",
        ), start=1):
            qid = f"msg_tinv_{idx}"
            with self.subTest(campo=campo):
                self._set_inbox([
                    {"id": "msg_alta_ti", "created_at": "2026-12-20T10:00:00Z", "subject": f"alta: {rel}",
                     "body": f"proyecto: {self.wt} · rama: feat/demo · run: run_ti", "from_handle": "term_orq", "to_handle": "run:run_sup"},
                    {"id": qid, "created_at": "2026-12-20T10:01:00Z", "subject": "pregunta: ¿Duda?",
                     "body": f"{campo} · opciones: a) sí · b) no", "from_handle": "term_orq", "to_handle": "run:run_sup"},
                    {"id": "msg_ap_ti", "created_at": "2026-12-20T10:02:00Z", "subject": f"pregunta: ¿Aprobás {rel}?",
                     "body": f"versión: {h12} · opciones: a) aprobar · b) no", "from_handle": "term_orq", "to_handle": "run:run_sup"},
                    {"id": "msg_rap_ti", "created_at": "2026-12-20T10:03:00Z", "subject": "Re: aprobación",
                     "body": "a", "from_handle": "term_sup", "to_handle": "run:run_ti", "thread_id": "msg_ap_ti"},
                ])
                self._write_respuestas([{"reply_id": "msg_rap_ti", "canal": "panel"}])
                res = self._run("intent", "tinv", "--pregunta", "msg_ap_ti")
                self.assertEqual(res.returncode, 4, res.stderr)
                ev = self._evento(res.stderr)
                self.assertEqual(ev["code"], "invalid_batch")
                self.assertEqual(ev["pregunta"], qid)

    def test_t6_verificar_foco_comprueba_antecedentes_si_firmo_orquestador(self):
        _, _, msgs = self._setup_signed_intent("t6", "run_t6", "term_orq")
        spec_rel = "intent/t6/spec.md"
        plan_rel = "intent/t6/plan.md"
        sha_s = self._commit_file(self.wt, spec_rel, "# Spec: t6\nEstado: borrador\n\n- REQ-1 MUST: uno.\n")
        self._add_review(msgs, "run_t6", spec_rel, "ctx_t6s", "task_t6s", "term_t6s", sha_s)
        self.assertEqual(self._run("spec", "t6", "--revisor", "ctx_t6s", handle="term_orq").returncode, 0)
        self._git(self.wt, "add", spec_rel)
        self._git(self.wt, "commit", "-q", "-m", "spec t6")

        sha_p = self._commit_file(self.wt, plan_rel, "# Plan: t6\nEstado: borrador\n\n1. Paso.\n")
        self._add_review(msgs, "run_t6", plan_rel, "ctx_t6p", "task_t6p", "term_t6p", sha_p)
        self.assertEqual(self._run("plan", "t6", "--revisor", "ctx_t6p", handle="term_orq").returncode, 0)
        self._git(self.wt, "add", plan_rel)
        self._git(self.wt, "commit", "-q", "-m", "plan t6")

        self._set_nivel("foco")
        ok = self._run("verificar", "t6", "--hasta", "plan")
        self.assertEqual((ok.returncode, ok.stdout.strip()), (0, "no-delegado"), ok.stderr)

        # Cambiar intent (aceptado por Denis en foco): spec/plan con Firmó: orquestador quedan vencidos.
        self._commit_file(
            self.wt, "intent/t6/intent.md",
            "# Intención: t6\nAutor: Denis · Estado: aceptado · Fecha: 2026-12-20\n\n## Cambio\nNuevo alcance.\n",
        )
        res = self._run("verificar", "t6", "--hasta", "spec")
        self.assertEqual(res.returncode, 4, res.stderr)
        self.assertEqual(self._evento(res.stderr)["code"], "stale_antecedent")

    def test_revisor_e5_handle_ausente_from_handle_files_modified_y_rutas_absolutas(self):
        _, _, msgs_base = self._setup_signed_intent("e5", "run_e5", "term_orq")
        spec_rel = "intent/e5/spec.md"
        sha = self._commit_file(self.wt, spec_rel, "# Spec: e5\nEstado: borrador\n\n- REQ-1 MUST: uno.\n")

        def reset_run():
            self._set_workers("run_e5", [])
            self._set_tasks("run_e5", [])
            return list(msgs_base)

        # 1) Falta el handle del revisor
        msgs = reset_run()
        self._add_review(msgs, "run_e5", spec_rel, "ctx_nohandle", "t_nh", "", sha)
        r_nh = self._run("spec", "e5", "--revisor", "ctx_nohandle", handle="term_orq")
        self.assertEqual(r_nh.returncode, 4, r_nh.stderr)
        self.assertEqual(self._evento(r_nh.stderr)["code"], "missing_reviewer_handle")

        # 2) wd_msg.from_handle coincide con el from_handle de un autor
        msgs = reset_run()
        self._add_review(msgs, "run_e5", spec_rel, "ctx_aw_fh", "t_aw_fh", "term_autor_fh", sha,
                         task_title="escribir spec", files_modified=[spec_rel], first_line="listo")
        self._add_review(msgs, "run_e5", spec_rel, "ctx_rev_fh", "t_rev_fh", "term_rev_aparente", sha)
        for m in msgs:
            if m["id"] == "msg_wd_ctx_rev_fh":
                m["from_handle"] = "term_autor_fh"
        self._set_inbox(msgs)
        r_fh = self._run("spec", "e5", "--revisor", "ctx_rev_fh", handle="term_orq")
        self.assertEqual(r_fh.returncode, 4, r_fh.stderr)
        self.assertEqual(self._evento(r_fh.stderr)["code"], "reviewer_is_author")

        # 3) filesModified con ruta absoluta o ./ se normaliza
        for label, mod_path in (("abs", f"{self.wt.resolve()}/{spec_rel}"), ("dot", f"./{spec_rel}"),
                                ("punto intermedio", spec_rel.replace("/", "/./", 1)),
                                ("worktree borrado", f"/no/existe/wt/{spec_rel}")):
            with self.subTest(ruta=label):
                msgs = reset_run()
                self._add_review(msgs, "run_e5", spec_rel, "ctx_aw_p", "t_aw_p", "term_autor_p", sha,
                                 task_title="escribir spec", files_modified=[mod_path], first_line="listo")
                self._add_review(msgs, "run_e5", spec_rel, "ctx_rev_p", "t_rev_p", "term_autor_p", sha)
                r_p = self._run("spec", "e5", "--revisor", "ctx_rev_p", handle="term_orq")
                self.assertEqual(r_p.returncode, 4, r_p.stderr)
                self.assertEqual(self._evento(r_p.stderr)["code"], "reviewer_is_author")

        # 4) worker_done sin filesModified válido: posible autor; bloquea solo al revisor que coincide con él
        def posible_autor(msgs, ctx, handle, **payload):
            self._add_review(msgs, "run_e5", spec_rel, ctx, f"t_{ctx}", handle, sha,
                             task_title="preparar algo", first_line="listo")
            sin_archivos(msgs, ctx, **payload)

        def sin_archivos(msgs, ctx, **payload):
            for m in msgs:
                if m["id"] == f"msg_wd_{ctx}":
                    pl = json.loads(m["payload"])
                    pl.pop("filesModified", None)
                    m["payload"] = json.dumps({**pl, **payload})
            self._set_inbox(msgs)

        def revisar(msgs, ctx, handle, *, from_handle=None, prior=()):
            self._add_review(msgs, "run_e5", spec_rel, ctx, f"t_{ctx}", handle, sha)
            if from_handle:
                next(m for m in msgs if m["id"] == f"msg_wd_{ctx}")["from_handle"] = from_handle
                self._set_inbox(msgs)
            wpath = self.workers_dir / "run_e5.json"
            workers = json.loads(wpath.read_text(encoding="utf-8"))
            workers[-1]["resource"]["priorOwnerDispatchIds"] = list(prior)
            wpath.write_text(json.dumps(workers), encoding="utf-8")
            return self._run("spec", "e5", "--revisor", ctx, handle="term_orq")

        for caso, payload, revisor in (
            ("handle", {}, {"handle": "term_pa", "from_handle": "term_otra"}),
            ("from_handle", {}, {"handle": "term_otra", "from_handle": "term_pa"}),
            ("dispatch previo", {}, {"handle": "term_otra", "prior": ["ctx_pa"]}),
            ("reportedBy", {"reportedBy": "term_rep"}, {"handle": "term_rep", "from_handle": "term_otra"}),
            ("completedBy", {"completedBy": "term_comp"}, {"handle": "term_comp", "from_handle": "term_otra"}),
            ("lista inválida", {"filesModified": "spec.md"}, {"handle": "term_pa", "from_handle": "term_otra"}),
        ):
            with self.subTest(posible_autor=caso):
                msgs = reset_run()
                posible_autor(msgs, "ctx_pa", "term_pa", **payload)
                r_pa = revisar(msgs, "ctx_rev_pa", **revisor)
                self.assertEqual(r_pa.returncode, 4, r_pa.stderr)
                self.assertEqual(self._evento(r_pa.stderr)["code"], "reviewer_may_be_author")

        # Un revisor ajeno firma, aunque ni otro worker ni él declaren filesModified.
        msgs = reset_run()
        posible_autor(msgs, "ctx_pa", "term_pa")
        self._add_review(msgs, "run_e5", spec_rel, "ctx_rev_aj", "t_rev_aj", "term_ajeno", sha)
        sin_archivos(msgs, "ctx_rev_aj")
        r_aj = self._run("spec", "e5", "--revisor", "ctx_rev_aj", handle="term_orq")
        self.assertEqual(r_aj.returncode, 0, r_aj.stderr)
        self._git(self.wt, "checkout", "--", spec_rel)

        # 5) worker_done previo con filesModified: [] (ej. otro revisor) NO bloquea
        msgs = reset_run()
        self._add_review(msgs, "run_e5", spec_rel, "ctx_prev_empty", "t_prev_e", "term_rev_prev", sha,
                         verdict="con-cambios", files_modified=[])
        self._add_review(msgs, "run_e5", spec_rel, "ctx_rev_final", "t_rev_f", "term_rev_final", sha)
        r_ok = self._run("spec", "e5", "--revisor", "ctx_rev_final", handle="term_orq")
        self.assertEqual(r_ok.returncode, 0, r_ok.stderr)

    def test_e6_verificar_avisa_por_stderr_si_nivel_invalido_o_ilegible(self):
        self._commit_file(
            self.wt, "intent/e6/intent.md",
            "# Intención: e6\nAutor: Denis · Estado: aceptado · Fecha: 2026-12-20\n",
        )
        nivel_file = self.control / "nivel"
        for caso, esperado_code in (("invalido", "invalid_nivel"), ("directorio", "IsADirectoryError"), ("ausente", "ok")):
            with self.subTest(caso=caso):
                if nivel_file.is_dir():
                    nivel_file.rmdir()
                else:
                    nivel_file.unlink(missing_ok=True)
                if caso == "invalido":
                    nivel_file.write_text("basura\n", encoding="utf-8")
                elif caso == "directorio":
                    nivel_file.mkdir()
                res = self._run("verificar", "e6", "--hasta", "intent")
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(res.stdout.strip(), "no-delegado")
                ev = self._evento(res.stderr)
                # Sin archivo rige foco por defecto: no es una falla y no avisa.
                esperado = ("INFO", "success", "ok") if caso == "ausente" else ("WARNING", "degraded", esperado_code)
                self.assertEqual((ev["level"], ev["outcome"], ev["code"]), esperado)
                self.assertNotIn("aviso_nivel", ev)

    def test_e12_error_sin_traceback_al_registrar_revision_no_aprobada(self):
        _, _, msgs = self._setup_signed_intent("e12", "run_e12", "term_orq")
        spec_rel = "intent/e12/spec.md"
        sha = self._commit_file(self.wt, spec_rel, "# Spec: e12\nEstado: borrador\n\n- REQ-1 MUST: uno.\n")
        firmas_file = self.sup_dir / "firmas.jsonl"
        firmas_file.chmod(0o444)
        self.addCleanup(lambda: firmas_file.exists() and firmas_file.chmod(0o644))
        for ctx, first_line in (
            ("ctx_e12_nv", "sin formato de veredicto"),
            ("ctx_e12_cc", f"revisión: {spec_rel} · commit {sha} · con-cambios"),
        ):
            with self.subTest(ctx=ctx):
                self._add_review(msgs, "run_e12", spec_rel, ctx, f"task_{ctx}", f"term_{ctx}", sha, first_line=first_line)
                res = self._run("spec", "e12", "--revisor", ctx, handle="term_orq")
                self.assertEqual(res.returncode, 1, res.stderr)
                self.assertNotIn("Traceback", res.stderr)
                self.assertNotIn("Traceback", res.stdout)
                ev = self._evento(res.stderr)
                self.assertEqual(ev["outcome"], "error")
                self.assertEqual(ev["operation"], "escribir firmas.jsonl")

        # También ControlError (no solo OSError) al registrar revisión no aprobada.
        import importlib.machinery, importlib.util
        from unittest import mock
        firmas_file.chmod(0o644)
        loader = importlib.machinery.SourceFileLoader("firma_e12_test", str(FIRMA))
        spec_m = importlib.util.spec_from_loader("firma_e12_test", loader)
        firma_mod = importlib.util.module_from_spec(spec_m)
        loader.exec_module(firma_mod)
        old_env = {k: os.environ.get(k) for k in ("HOME", "PATH", "FIRMA_INBOX", "FIRMA_WORKERS", "FIRMA_TASKS")}
        os.environ.update({k: self.env[k] for k in old_env})
        try:
            self._add_review(msgs, "run_e12", spec_rel, "ctx_e12_ce", "task_e12_ce", "term_e12_ce", sha,
                             first_line=f"revisión: {spec_rel} · commit {sha} · con-cambios")
            with mock.patch.object(
                firma_mod.control, "agregar",
                side_effect=firma_mod.control.ControlError("agregar", "disk_full", "sin espacio"),
            ):
                with self.assertRaises(firma_mod.FirmaError) as ctx_err:
                    firma_mod._cmd_spec_o_plan(self.wt, self.sup_dir, "spec", "e12", "ctx_e12_ce", "uid_e12")
            self.assertEqual(ctx_err.exception.exit_code, 1)
            self.assertEqual(ctx_err.exception.code, "disk_full")
            self.assertEqual(ctx_err.exception.operation, "escribir firmas.jsonl")
        finally:
            for k, v in old_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_p6_p10_tabla_rechazos_revisor_y_mutantes(self):
        # 1) Pregunta freno: no aprueba el intent (firma:720)
        rel_fr = "intent/fr/intent.md"
        self._commit_file(
            self.wt, rel_fr,
            "# Intención: fr\nAutor: Denis · Estado: borrador\n\n## Preguntas abiertas\nNinguna.\n",
        )
        h_fr = self._run("huella", rel_fr).stdout.strip()
        self._set_inbox([
            {"id": "msg_alta_fr", "created_at": "2026-12-20T10:00:00Z", "subject": f"alta: {rel_fr}",
             "body": f"proyecto: {self.wt} · rama: feat/demo · run: run_fr", "from_handle": "term_orq", "to_handle": "run:run_sup"},
            {"id": "msg_ap_fr", "created_at": "2026-12-20T10:01:00Z", "subject": "pregunta: freno: integrar main",
             "body": f"versión: {h_fr} · opciones: a) Autorizar · b) Rechazar", "from_handle": "term_orq", "to_handle": "run:run_sup"},
            {"id": "msg_rap_fr", "created_at": "2026-12-20T10:02:00Z", "subject": "Re: freno",
             "body": "a", "from_handle": "term_sup", "to_handle": "run:run_fr", "thread_id": "msg_ap_fr"},
        ])
        self._write_respuestas([{"reply_id": "msg_rap_fr", "canal": "panel"}])
        r_fr = self._run("intent", "fr", "--pregunta", "msg_ap_fr")
        self.assertEqual(r_fr.returncode, 4, r_fr.stderr)
        self.assertEqual(self._evento(r_fr.stderr)["code"], "freno_not_approval")

        # 2) Tanda sin su última pregunta (1/2 enviada, 2/2 ausente) -> incomplete_batch
        rel_tp = "intent/tp/intent.md"
        self._commit_file(self.wt, rel_tp, "# Intención: tp\nAutor: Denis · Estado: borrador\n")
        h_tp = self._run("huella", rel_tp).stdout.strip()
        self._set_inbox([
            {"id": "msg_alta_tp", "created_at": "2026-12-20T10:00:00Z", "subject": f"alta: {rel_tp}",
             "body": f"proyecto: {self.wt} · rama: feat/demo · run: run_tp", "from_handle": "term_orq", "to_handle": "run:run_sup"},
            {"id": "msg_t1_tp", "created_at": "2026-12-20T10:01:00Z", "subject": "pregunta: ¿1?",
             "body": f"tanda: tp@{h_tp} 1/2 · opciones: a) sí · b) no", "from_handle": "term_orq", "to_handle": "run:run_sup"},
            {"id": "msg_rt1_tp", "created_at": "2026-12-20T10:02:00Z", "subject": "Re: 1",
             "body": "a", "from_handle": "term_sup", "to_handle": "run:run_tp", "thread_id": "msg_t1_tp"},
            {"id": "msg_ap_tp", "created_at": "2026-12-20T10:03:00Z", "subject": f"pregunta: ¿Aprobás {rel_tp}?",
             "body": f"versión: {h_tp} · opciones: a) aprobar · b) no", "from_handle": "term_orq", "to_handle": "run:run_sup"},
            {"id": "msg_rap_tp", "created_at": "2026-12-20T10:04:00Z", "subject": "Re: ap",
             "body": "a", "from_handle": "term_sup", "to_handle": "run:run_tp", "thread_id": "msg_ap_tp"},
        ])
        self._write_respuestas([
            {"reply_id": "msg_rt1_tp", "canal": "panel"},
            {"reply_id": "msg_rap_tp", "canal": "panel"},
        ])
        r_tp = self._run("intent", "tp", "--pregunta", "msg_ap_tp")
        self.assertEqual(r_tp.returncode, 4, r_tp.stderr)
        self.assertEqual(self._evento(r_tp.stderr)["code"], "incomplete_batch")

        # 3) Tabla de rechazos del revisor (P6) + dos sin-veredicto + firmante esperado + empate de fechas
        intent_rel, _, msgs_base = self._setup_signed_intent("p6", "run_p6", "term_orq_viejo")
        spec_rel = "intent/p6/spec.md"
        sha_main = self._commit_file(self.wt, spec_rel, "# Spec: p6\nEstado: borrador\n\n- REQ-1 MUST: uno.\n")

        # Commit en otra rama que no es ancestro de HEAD (con el mismo contenido)
        self._git(self.repo, "checkout", "-q", "-b", "rama-ajena")
        sha_ajeno = self._commit_file(self.repo, spec_rel, "# Spec: p6\nEstado: borrador\n\n- REQ-1 MUST: uno.\n")
        self._git(self.repo, "checkout", "-q", "main")

        # Otro repo para wrong_project_alta
        other_repo = self.base / "other_repo_p6"
        other_repo.mkdir()
        self._git(other_repo, "init", "-q", "-b", "main")
        self._git(other_repo, "config", "user.name", "Fixture")
        self._git(other_repo, "config", "user.email", "fixture@example.test")
        self._git(other_repo, "commit", "-q", "--allow-empty", "-m", "other")

        def reset_p6():
            self._set_workers("run_p6", [])
            self._set_tasks("run_p6", [])
            return list(msgs_base)

        # 3a) Título incorrecto
        msgs = reset_p6()
        self._add_review(msgs, "run_p6", spec_rel, "ctx_t", "t_t", "term_r", sha_main, task_title="revisar spec")
        r = self._run("spec", "p6", "--revisor", "ctx_t", handle="term_orq_nuevo")
        self.assertEqual((r.returncode, self._evento(r.stderr)["code"]), (4, "wrong_task_title"))

        # 3b) Worker fallido (outcome failed con workerState ok, y workerState failed con outcome succeeded)
        msgs = reset_p6()
        self._add_review(msgs, "run_p6", spec_rel, "ctx_f1", "t_f1", "term_r", sha_main, worker_outcome="failed")
        wpath = self.workers_dir / "run_p6.json"
        wdata = json.loads(wpath.read_text(encoding="utf-8"))
        wdata[0]["workerState"] = "completed"
        wpath.write_text(json.dumps(wdata), encoding="utf-8")
        r = self._run("spec", "p6", "--revisor", "ctx_f1", handle="term_orq_nuevo")
        self.assertEqual((r.returncode, self._evento(r.stderr)["code"]), (4, "worker_failed"))

        msgs = reset_p6()
        self._add_review(msgs, "run_p6", spec_rel, "ctx_f2", "t_f2", "term_r", sha_main, worker_outcome="succeeded")
        wdata = json.loads(wpath.read_text(encoding="utf-8"))
        wdata[0]["workerState"] = "failed"
        wpath.write_text(json.dumps(wdata), encoding="utf-8")
        r = self._run("spec", "p6", "--revisor", "ctx_f2", handle="term_orq_nuevo")
        self.assertEqual((r.returncode, self._evento(r.stderr)["code"]), (4, "worker_failed"))

        # 3c) Commit revisado que no es ancestro
        msgs = reset_p6()
        self._add_review(msgs, "run_p6", spec_rel, "ctx_na", "t_na", "term_r", sha_ajeno)
        r = self._run("spec", "p6", "--revisor", "ctx_na", handle="term_orq_nuevo")
        self.assertEqual((r.returncode, self._evento(r.stderr)["code"]), (4, "commit_not_ancestor"))

        # 3d) Alta de otro proyecto
        msgs = reset_p6()
        msgs_other = [
            {**m, "body": f"proyecto: {other_repo} · rama: feat/demo · run: run_p6"}
            if m["id"] == "msg_alta_p6" else m
            for m in msgs
        ]
        self._add_review(msgs_other, "run_p6", spec_rel, "ctx_wp", "t_wp", "term_r", sha_main)
        r = self._run("spec", "p6", "--revisor", "ctx_wp", handle="term_orq_nuevo")
        self.assertEqual((r.returncode, self._evento(r.stderr)["code"]), (4, "wrong_project_alta"))

        # 3e) Terminal del alta como autora (handle CLI distinto del del alta)
        msgs = reset_p6()
        self._add_review(msgs, "run_p6", spec_rel, "ctx_ta", "t_ta", "term_orq_viejo", sha_main)
        r = self._run("spec", "p6", "--revisor", "ctx_ta", handle="term_orq_nuevo")
        self.assertEqual((r.returncode, self._evento(r.stderr)["code"]), (4, "reviewer_is_author"))

        # 3f) Autor del antecedente (modificó intent.md)
        msgs = reset_p6()
        self._add_review(msgs, "run_p6", spec_rel, "ctx_ai", "t_ai", "term_autor_i", sha_main,
                         task_title="redactar intent", files_modified=[intent_rel], first_line="listo")
        self._add_review(msgs, "run_p6", spec_rel, "ctx_ri", "t_ri", "term_autor_i", sha_main)
        r = self._run("spec", "p6", "--revisor", "ctx_ri", handle="term_orq_nuevo")
        self.assertEqual((r.returncode, self._evento(r.stderr)["code"]), (4, "reviewer_is_author"))

        # 3g) priorOwnerDispatchIds comparte autoría
        msgs = reset_p6()
        self._add_review(msgs, "run_p6", spec_rel, "ctx_au", "t_au", "term_au", sha_main,
                         task_title="escribir spec", files_modified=[spec_rel], first_line="listo")
        self._add_review(msgs, "run_p6", spec_rel, "ctx_po", "t_po", "term_po", sha_main)
        wpath = self.workers_dir / "run_p6.json"
        wdata = json.loads(wpath.read_text(encoding="utf-8"))
        for w in wdata:
            if w["dispatchId"] == "ctx_po":
                w["resource"]["priorOwnerDispatchIds"] = ["ctx_au"]
        wpath.write_text(json.dumps(wdata), encoding="utf-8")
        r = self._run("spec", "p6", "--revisor", "ctx_po", handle="term_orq_nuevo")
        self.assertEqual((r.returncode, self._evento(r.stderr)["code"]), (4, "reviewer_is_author"))

        # 3h) Orquestador anterior tras un traspaso
        msgs = reset_p6()
        msgs.append({
            "id": "msg_alta_p6_traspaso", "created_at": "2026-12-20T10:05:00Z",
            "subject": f"alta: {intent_rel}",
            "body": f"proyecto: {self.wt} · rama: feat/demo · run: run_p6",
            "from_handle": "term_orq_nuevo", "to_handle": "run:run_sup",
        })
        self._add_review(msgs, "run_p6", spec_rel, "ctx_tr", "t_tr", "term_orq_viejo", sha_main)
        r = self._run("spec", "p6", "--revisor", "ctx_tr", handle="term_orq_nuevo")
        self.assertEqual((r.returncode, self._evento(r.stderr)["code"]), (4, "reviewer_is_author"))

        # 3i) Dos sin-veredicto seguidos -> primero missing_verdict, segundo preguntar
        msgs = reset_p6()
        self._add_review(msgs, "run_p6", spec_rel, "ctx_sv1", "t_sv1", "term_sv1", sha_main, first_line="nada 1")
        r1 = self._run("spec", "p6", "--revisor", "ctx_sv1", handle="term_orq_nuevo")
        self.assertEqual((r1.returncode, self._evento(r1.stderr)["code"]), (4, "missing_verdict"))
        self._add_review(msgs, "run_p6", spec_rel, "ctx_sv2", "t_sv2", "term_sv2", sha_main, first_line="nada 2")
        r2 = self._run("spec", "p6", "--revisor", "ctx_sv2", handle="term_orq_nuevo")
        self.assertEqual((r2.returncode, self._evento(r2.stderr)["code"]), (4, "preguntar"))

        # 3j) Empate de fechas task_dt == commit_dt acepta (firma:1253)
        from datetime import datetime, timezone
        ct_epoch = int(self._git(self.wt, "show", "-s", "--format=%ct", sha_main))
        ct_iso = datetime.fromtimestamp(ct_epoch, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        msgs = reset_p6()
        self._add_review(msgs, "run_p6", spec_rel, "ctx_eq", "t_eq", "term_eq", sha_main, task_created_at=ct_iso)
        r_eq = self._run("spec", "p6", "--revisor", "ctx_eq", handle="term_orq_nuevo")
        self.assertEqual(r_eq.returncode, 0, r_eq.stderr)

        # 3k) Firmante esperado inválido en firmas.jsonl (firma:827)
        firmas_path = self.sup_dir / "firmas.jsonl"
        regs = [json.loads(l) for l in firmas_path.read_text(encoding="utf-8").splitlines() if l.strip()]
        for reg in regs:
            if reg.get("tipo") == "firma" and reg.get("slug") == "p6" and reg.get("artefacto") == "intent":
                reg["firmante"] = "orquestador"
        firmas_path.write_text("".join(json.dumps(x) + "\n" for x in regs), encoding="utf-8")
        r_sig = self._run("verificar", "p6", "--hasta", "intent")
        self.assertEqual((r_sig.returncode, self._evento(r_sig.stderr)["code"]), (4, "invalid_signer"))

        # 3l) Cabecera de orquestador vencida en foco -> stale_orchestrator_header
        self._set_nivel("foco")
        self._commit_file(
            self.wt, "intent/hdr_foco/intent.md",
            "# Intención: hdr_foco\nAutor: Denis · Estado: aceptado · Fecha: 2026-12-20\n",
        )
        self._commit_file(
            self.wt, "intent/hdr_foco/spec.md",
            "# Spec: hdr_foco\nEstado: aceptado · Firmó: orquestador · Revisión: ctx_fake\n",
        )
        r_hf = self._run("verificar", "hdr_foco", "--hasta", "spec")
        self.assertEqual((r_hf.returncode, self._evento(r_hf.stderr)["code"]), (4, "stale_orchestrator_header"))



if __name__ == "__main__":
    unittest.main()
