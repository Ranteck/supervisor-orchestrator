from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
FIXTURES = TESTS / "fixtures"
SCRIPTS_DIR = TESTS.parent / "skills" / "supervisar" / "scripts"
METRICAS_PATH = SCRIPTS_DIR / "metricas"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import genai  # noqa: E402


FAKE_ORCA = """#!/usr/bin/env python3
import json
import os
from pathlib import Path
import sys

args = sys.argv[1:]
fix_dir = Path(os.environ["FIXTURE_ORCA_DIR"])
repo = os.environ["FIXTURE_REPO"]
cmd = "-".join(args[:2])

if cmd == "orchestration-inbox":
    text = (fix_dir / "inbox.json").read_text(encoding="utf-8")
elif cmd in ("orchestration-task-list", "orchestration-worker-list"):
    run_id = args[args.index("--run") + 1]
    prefix = "task-list" if cmd == "orchestration-task-list" else "worker-list"
    suffix = "-" + args[args.index("--cursor") + 1] if "--cursor" in args else ""
    path = fix_dir / f"{prefix}-{run_id}{suffix}.json"
    if not path.is_file():
        print(json.dumps({"id": "fix", "ok": False, "error": {"code": "run_not_found"}}))
        sys.exit(1)
    text = path.read_text(encoding="utf-8")
elif cmd == "terminal-list":
    text = (fix_dir / "terminal-list.json").read_text(encoding="utf-8")
else:
    print(json.dumps({"id": "fix", "ok": False, "error": {"code": "unknown_command"}}))
    sys.exit(1)

print(text.replace("$REPO", repo))
"""


def _msg(
    msg_id,
    subject,
    body="",
    *,
    from_handle="term_orq_1",
    to_handle="run:run_sup",
    created_at="2026-12-14T10:00:00Z",
    delivered_at=None,
    thread_id=None,
    run_id="run_demo_1",
    msg_type="status",
):
    return {
        "id": msg_id,
        "run_id": run_id,
        "from_handle": from_handle,
        "to_handle": to_handle,
        "subject": subject,
        "body": body,
        "type": msg_type,
        "thread_id": thread_id,
        "read": 1,
        "created_at": created_at,
        "delivered_at": delivered_at or created_at,
    }


def _claude_log(ts, terminal, worktree, *, session_id="s1", inp=100, cache=200, out=20, cost=0.01):
    return json.dumps({
        "recibido": ts,
        "senal": "logs",
        "servicio": "claude-code",
        "recurso": {
            "service.name": "claude-code",
            "orca.terminal.handle": terminal,
            "orca.worktree.id": f"repo::{worktree}",
        },
        "nombre": "claude_code.api_request",
        "inicio": ts,
        "atributos": {
            "session.id": session_id,
            "model": "claude-opus-5-5",
            "input_tokens": inp,
            "cache_read_tokens": cache,
            "output_tokens": out,
            "cost_usd": cost,
        },
    })


def _codex_log(ts, terminal, worktree, *, conv_id="c1", inp=80, cache=40, out=10):
    return json.dumps({
        "recibido": ts,
        "senal": "logs",
        "servicio": "codex_cli_rs",
        "recurso": {
            "service.name": "codex_cli_rs",
            "orca.terminal.handle": terminal,
            "orca.worktree.id": f"repo::{worktree}",
        },
        "nombre": "codex.sse_event",
        "inicio": ts,
        "atributos": {
            "conversation.id": conv_id,
            "model": "gpt-6.2-sol",
            "input_token_count": inp,
            "cached_token_count": cache,
            "output_token_count": out,
        },
    })


class MetricasTest(unittest.TestCase):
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
        self._git(self.repo, "commit", "-qm", "init", date="2026-12-14T09:50:00Z")

        self.worktree = self.repo / "demo"
        self._git(self.repo, "worktree", "add", "-qb", "feat/demo", str(self.worktree))

        self.sup_dir = self.repo / ".git/supervisar"
        self.sup_dir.mkdir(parents=True)
        (self.sup_dir / "run").write_text("run_sup\n", encoding="utf-8")
        (self.sup_dir / "terminal").write_text("term_sup\n", encoding="utf-8")

        self.fix_dir = self.base / "orca_fixtures"
        shutil.copytree(FIXTURES, self.fix_dir)

        self.otel_dir = self.base / "otel"
        self.otel_dir.mkdir()
        (self.otel_dir / "2026-12-14.jsonl").write_text(
            (FIXTURES / "2026-12-14.jsonl").read_text(encoding="utf-8").replace("$REPO", str(self.repo)),
            encoding="utf-8",
        )

        self.bin_dir = self.base / "bin"
        self.bin_dir.mkdir()
        orca_bin = self.bin_dir / "orca"
        orca_bin.write_text(FAKE_ORCA, encoding="utf-8")
        orca_bin.chmod(0o755)

        self.env = dict(
            os.environ,
            PATH=f"{self.bin_dir}:{os.environ['PATH']}",
            FIXTURE_ORCA_DIR=str(self.fix_dir),
            FIXTURE_REPO=str(self.repo),
            SUPERVISAR_OTEL_DIR=str(self.otel_dir),
            SUPERVISAR_AGY_DIR=str(self.base / "agy_vacio"),  # sin leer las bases reales de la máquina
            HOME=str(self.base / "home"),  # ni su registro de despachos
            SUPERVISAR_CONTROL_DIR=str(self.base / "control"),
        )

    def _git(self, cwd, *args, date=None):
        env = dict(os.environ)
        if date:
            env["GIT_AUTHOR_DATE"] = date
            env["GIT_COMMITTER_DATE"] = date
        subprocess.run(["git", "-C", str(cwd), *args], env=env, check=True, capture_output=True, text=True)

    def _correr_metricas(self, *args, cwd=None, extra_env=None):
        env = dict(self.env)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            [sys.executable, str(METRICAS_PATH), *args],
            cwd=cwd or self.repo,
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )

    def test_no_importa_traza_y_es_ejecutable(self):
        self.assertTrue(METRICAS_PATH.is_file())
        self.assertTrue(os.access(METRICAS_PATH, os.X_OK))
        src = METRICAS_PATH.read_text(encoding="utf-8")
        self.assertNotRegex(src, r"(?m)^\s*(?:import|from)\s+traza\b")
        self.assertIn("medidas.medir_run", src)
        self.assertIn("medidas.medir_rango", src)

    def test_rango_muestra_las_regresiones_del_rango_con_su_causa(self):
        self._git(self.repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")

        def commit(asunto, hora, *trailers):
            self._git(self.repo, "commit", "-q", "--allow-empty", "-m", asunto,
                      *(["-m", "\n".join(trailers)] if trailers else []), date=f"2026-12-14T{hora}:00:00Z")
            return subprocess.run(["git", "-C", str(self.repo), "rev-parse", "HEAD"],
                                  check=True, capture_output=True, text=True).stdout.strip()

        causa = commit("causa", "10")
        arreglo = commit("arreglo", "11", f"Fixes: {causa}", "Severity: importante")
        commit("arreglo sin causa", "12", "Fixes: \x1b[31mnada")

        md = self._correr_metricas("--desde", "2026-12-14", "--hasta", "2026-12-14")
        self.assertEqual(md.returncode, 0, md.stderr)
        seccion = md.stdout.split("## Regresiones", 1)[1]
        self.assertIn(f"causa `{causa[:7]}` · arreglo `{arreglo[:7]}`", seccion)
        self.assertIn("gravedad: importante", seccion)
        self.assertIn("commit directo en `main`", seccion)
        self.assertIn("Fixes:", seccion)
        self.assertIn("2026-12-14T09:50:00Z", seccion)
        self.assertIn("Sin resolver: 1", seccion)
        self.assertNotIn("\x1b", md.stdout)

        data = json.loads(self._correr_metricas("--desde", "2026-12-14", "--json").stdout)
        [proyecto] = data["regresiones"]
        self.assertEqual((proyecto["total"], proyecto["delegadas"]), (1, 0))
        self.assertEqual(proyecto["regresiones"][0]["causa"], causa)

        fuera = json.loads(self._correr_metricas("--desde", "2026-12-15", "--json").stdout)
        self.assertEqual(fuera["regresiones"][0]["total"], 0)
        self.assertNotIn("## Regresiones", self._correr_metricas("demo").stdout)

    def test_rango_con_el_reflog_roto_muestra_sin_datos_y_el_resto_igual(self):
        self._git(self.repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        self._git(self.repo, "commit", "-q", "--allow-empty", "-m", "uno", date="2026-12-14T10:00:00Z")
        with (self.repo / ".git" / "logs" / "refs" / "heads" / "main").open("a") as reflog:
            reflog.write("basura\n")

        res = self._correr_metricas("--desde", "2026-12-14")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("Sin datos: no se pudo contar", res.stdout.split("## Regresiones", 1)[1])
        evento = json.loads(res.stderr.strip().splitlines()[-1])
        self.assertEqual((evento["outcome"], evento["code"]), ("degraded", "partial_data"))
        self.assertEqual(evento["regresiones_fallidas"],
                         [{"proyecto": self.repo.name, "operation": "leer reflog", "code": "reflog_invalido"}])

    def test_rango_regresiones_sin_datos_nombran_el_proyecto_y_quedan_parciales(self):
        # Sin reflog de la principal o con firmas.jsonl ilegible no hay un cero.
        self._git(self.repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        reflog = self.repo / ".git" / "logs" / "refs" / "heads" / "main"
        firmas = self.sup_dir / "firmas.jsonl"
        guardado = reflog.read_bytes()
        for motivo in ("sin reflog de `main`", "no se pudo leer firmas.jsonl"):
            with self.subTest(motivo=motivo):
                if motivo.startswith("sin reflog"):
                    reflog.unlink()
                else:
                    reflog.write_bytes(guardado)
                    firmas.write_bytes(b"\xff\n")
                res = self._correr_metricas("--desde", "2026-12-14")
                self.assertEqual(res.returncode, 0, res.stderr)
                seccion = res.stdout.split("## Regresiones", 1)[1]
                self.assertIn(motivo, seccion)
                self.assertNotIn("de features delegadas: 0", seccion)
                evento = json.loads(res.stderr.strip().splitlines()[-1])
                self.assertEqual((evento["outcome"], evento["code"]), ("degraded", "partial_data"))
                self.assertEqual(evento["regresiones_sin_datos"], [self.repo.name])

    def test_rango_avisa_las_lineas_ilegibles_de_firmas_y_queda_parcial(self):
        self._git(self.repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        (self.sup_dir / "firmas.jsonl").write_text(
            '{"tipo": "firma", "ruta": "intent/demo/intent.md"}\nbasura\n[1]\n', encoding="utf-8")

        md = self._correr_metricas("--desde", "2026-12-14")
        self.assertEqual(md.returncode, 0, md.stderr)
        self.assertIn("**Líneas inválidas en firmas.jsonl:** 2", md.stdout)
        evento = json.loads(md.stderr.strip().splitlines()[-1])
        self.assertEqual((evento["outcome"], evento["code"]), ("degraded", "partial_data"))

        data = json.loads(self._correr_metricas("--desde", "2026-12-14", "--json").stdout)
        self.assertEqual(data["lineas_firmas_invalidas"], 2)

    def _fixture_workers_cerrados(self, casos, *, medir_orquestador=True):
        mensajes = [_msg(
            "m_alta", "alta: intent/demo/intent.md",
            f"proyecto: {self.worktree} · rama: feat/demo · run: run_demo · perfil: claude-personal",
            run_id="run_demo",
        )]
        workers = []
        tasks = []
        for nombre, payload in casos.items():
            did = f"ctx_{nombre}"
            handle = f"term_{nombre}"
            workers.append({
                "dispatchId": did, "taskId": nombre, "runId": "run_demo",
                "agentTerminalHandle": handle, "dispatchStatus": "completed", "workerState": "succeeded",
                "projection": {"provider": None},
            })
            tasks.append({
                "id": nombre, "task_title": nombre, "status": "completed", "dispatch_id": did,
                "created_at": "2026-12-14T10:02:00Z",
            })
            if payload is not None:
                mensajes.append({**_msg(
                    f"done_{nombre}", f"Worker done: {nombre}", from_handle=handle,
                    to_handle="run:run_demo", run_id="run_demo", msg_type="worker_done",
                    created_at="2026-12-14T10:03:00Z",
                ), "payload": payload})
        for nombre, key, rows in (
            ("inbox", "messages", mensajes),
            ("task-list-run_demo", "tasks", tasks),
            ("worker-list-run_demo", "workers", workers),
        ):
            result = {key: rows}
            if key == "workers":
                result["page"] = {"limit": 100, "total": len(rows), "hasMore": False, "nextCursor": None}
            (self.fix_dir / f"{nombre}.json").write_text(json.dumps({
                "id": nombre, "ok": True, "result": result,
            }), encoding="utf-8")
        orq = _claude_log("2026-12-14T10:01:00Z", "term_orq_1", self.worktree)
        (self.otel_dir / "2026-12-14.jsonl").write_text(
            orq + "\n" if medir_orquestador else "", encoding="utf-8",
        )

    def test_worker_cerrado_gemini_en_slug_rango_y_json(self):
        self._fixture_workers_cerrados({"gemini": json.dumps({
            "dispatchId": "ctx_gemini", "workerSettings": {"configured": {"model": "gemini-4-hydrogen-high"}},
        })})
        motivo = "Antigravity no emite telemetría"
        for args in [("demo",), ("--desde", "2026-12-14", "--hasta", "2026-12-14")]:
            with self.subTest(args=args):
                md = self._correr_metricas(*args)
                self.assertEqual(md.returncode, 0, md.stderr)
                if args == ("demo",):
                    self.assertIn(f"**Motivos:** {motivo}", md.stdout)
                    self.assertRegex(md.stdout, rf"gemini`.*term_gemini \(gemini-4-hydrogen-high\).*{motivo}")
                else:
                    self.assertIn(f"cobertura: 1 de 2 agentes ({motivo})", md.stdout)
                result = self._correr_metricas(*args, "--json")
                self.assertEqual(result.returncode, 0, result.stderr)
                run = json.loads(result.stdout)["runs"][0]
                self.assertEqual(run["cobertura"]["motivos"], [motivo])
                self.assertEqual(run["cobertura"]["agentes_con_datos"], 1)
                self.assertEqual(run["tareas"][0]["agente"], "term_gemini (gemini-4-hydrogen-high)")
                self.assertEqual(run["tareas"][0]["sin_datos_motivo"], motivo)
                self.assertIsNone(run["tareas"][0]["tokens"]["entrada_nueva"])

    def test_workers_cerrados_codex_claude_y_payloads_invalidos(self):
        modelos = {"codex": "gpt-6.2-sol", "claude": "claude-opus-5-5", "gemini": "gemini-4-hydrogen-high"}
        invalidos = {
            "sin_mensaje": None, "json_roto": "{", "no_objeto": "[]", "sin_campo": {},
            "dispatch_invalido": {"dispatchId": ["ctx_dispatch_invalido"]},
            "settings_invalidos": {"dispatchId": "ctx_settings_invalidos", "workerSettings": []},
            "config_invalida": {"dispatchId": "ctx_config_invalida", "workerSettings": {"configured": True}},
            "modelo_invalido": {"dispatchId": "ctx_modelo_invalido", "workerSettings": {"configured": {"model": 7}}},
        }
        self._fixture_workers_cerrados({
            **{nombre: {"dispatchId": f"ctx_{nombre}", "workerSettings": {"configured": {"model": modelo}}}
               for nombre, modelo in modelos.items()},
            **invalidos,
        })
        result = self._correr_metricas("demo", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        run = json.loads(result.stdout)["runs"][0]
        tareas = {t["id"]: t for t in run["tareas"]}
        motivo = "Antigravity no emite telemetría"
        for nombre, modelo in modelos.items():
            with self.subTest(nombre=nombre):
                self.assertEqual(tareas[nombre]["agente"], f"term_{nombre} ({modelo})")
                self.assertEqual(tareas[nombre]["sin_datos_motivo"], motivo if nombre == "gemini" else "sin telemetría")
        for nombre in invalidos:
            with self.subTest(nombre=nombre):
                self.assertEqual(tareas[nombre]["agente"], f"term_{nombre}")
                self.assertEqual(tareas[nombre]["sin_datos_motivo"], "sin telemetría")
        self.assertEqual(run["cobertura"]["motivos"], [motivo, "sin telemetría"])
        eventos = [json.loads(line) for line in result.stderr.splitlines()]
        self.assertEqual(len(eventos), 1)
        self.assertEqual(eventos[0]["code"], "partial_data")

    def test_cobertura_conserva_motivo_de_orquestador_sin_tokens(self):
        self._fixture_workers_cerrados({"gemini": {
            "dispatchId": "ctx_gemini", "workerSettings": {"configured": {"model": "gemini-4-hydrogen-high"}},
        }}, medir_orquestador=False)
        result = self._correr_metricas("demo", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        run = json.loads(result.stdout)["runs"][0]
        self.assertEqual(run["cobertura"]["motivos"], ["Antigravity no emite telemetría", "sin telemetría"])

    def test_req1_req2_req3_req4_req6_req8_multiples_runs_por_slug_markdown_y_json(self):
        # Registro con respuestas de panel/bot/supervisor/reglas + línea corrupta que se salta sin fallar.
        (self.sup_dir / "respuestas.jsonl").write_text("\n".join([
            json.dumps({"reply_id": "msg_r_panel", "canal": "panel"}),
            "{linea rota",
            json.dumps({"reply_id": "msg_r_bot", "canal": "bot"}),
            json.dumps({"reply_id": "msg_r_sup", "canal": "supervisor"}),
            json.dumps({"reply_id": "msg_r_reglas", "canal": "reglas"}),
        ]) + "\n", encoding="utf-8")

        mensajes = [
            # Run 1 (cerrado): preguntas variadas, vueltas, telemetría parcial
            _msg("m_alta_1", "alta: intent/demo/intent.md",
                 f"proyecto: {self.worktree} · rama: feat/demo · run: run_demo_1 · perfil: claude-personal",
                 from_handle="term_orq_1", created_at="2026-12-14T10:00:00Z", run_id="run_demo_1"),
            # Q1: Telegram, 40 min
            _msg("msg_q1", "pregunta: ¿Formato?", "opciones: a) MD · b) JSON",
                 from_handle="term_orq_1", created_at="2026-12-14T10:00:00Z", run_id="run_demo_1"),
            _msg("msg_r_tg", "Re: pregunta: ¿Formato?", "a) MD",
                 from_handle="run:run_sup", to_handle="run:run_demo_1", thread_id="msg_q1",
                 created_at="2026-12-14T10:40:00Z", run_id="run_demo_1"),
            # Q2: Panel vía registro, 20 min
            _msg("msg_q2", "pregunta: ¿Puerto?", "opciones: a) 4318 · b) 4319",
                 from_handle="term_orq_1", created_at="2026-12-14T10:00:00Z", run_id="run_demo_1"),
            _msg("msg_r_panel", "Re: pregunta: ¿Puerto?", "b) 4319",
                 from_handle="term_sup", to_handle="run:run_demo_1", thread_id="msg_q2",
                 created_at="2026-12-14T10:20:00Z", run_id="run_demo_1"),
            # Q3: Reglas (no cuenta como Denis)
            _msg("msg_q3", "pregunta: ¿Seguir regla?", "opciones: a) sí · b) no",
                 from_handle="term_orq_1", created_at="2026-12-14T10:00:00Z", run_id="run_demo_1"),
            _msg("msg_r_reglas", "Re: pregunta: ¿Seguir regla?", "a) sí",
                 from_handle="term_sup", to_handle="run:run_demo_1", thread_id="msg_q3",
                 created_at="2026-12-14T10:02:00Z", run_id="run_demo_1"),
            # Q4: Ya resuelta (panel)
            _msg("msg_q4", "pregunta: ¿Ya cerrada?", "opciones: a) sí · b) no",
                 from_handle="term_orq_1", created_at="2026-12-14T10:00:00Z", run_id="run_demo_1"),
            _msg("msg_d_panel", "decisión: msg_q4", "ya resuelta (panel)",
                 from_handle="term_orq_1", to_handle="run:run_sup",
                 created_at="2026-12-14T10:04:00Z", run_id="run_demo_1"),
            # Q5: Fecha ilegible -> sin datos, fuera de la mediana
            _msg("msg_q5", "pregunta: ¿Fecha rota?", "opciones: a) sí · b) no",
                 from_handle="term_orq_1", created_at="no-es-fecha", run_id="run_demo_1"),
            # Q6: Pestaña (decisión:)
            _msg("msg_q6", "pregunta: ¿Rama?", "opciones: a) feat · b) main",
                 from_handle="term_orq_1", created_at="2026-12-14T10:00:00Z", run_id="run_demo_1"),
            _msg("msg_d_tab", "decisión: msg_q6", "a) feat",
                 from_handle="term_orq_1", to_handle="run:run_sup",
                 created_at="2026-12-14T10:06:00Z", run_id="run_demo_1"),
            # Q7: Bot vía registro, 12 min
            _msg("msg_q7", "pregunta: ¿Bot?", "opciones: a) sí · b) no",
                 from_handle="term_orq_1", created_at="2026-12-14T10:00:00Z", run_id="run_demo_1"),
            _msg("msg_r_bot", "Re: pregunta: ¿Bot?", "a) sí",
                 from_handle="term_sup", to_handle="run:run_demo_1", thread_id="msg_q7",
                 created_at="2026-12-14T10:12:00Z", run_id="run_demo_1"),
            # Q8: Supervisor vía registro, 8 min
            _msg("msg_q8", "pregunta: ¿Supervisor?", "opciones: a) sí · b) no",
                 from_handle="term_orq_1", created_at="2026-12-14T10:00:00Z", run_id="run_demo_1"),
            _msg("msg_r_sup", "Re: pregunta: ¿Supervisor?", "b) no",
                 from_handle="term_sup", to_handle="run:run_demo_1", thread_id="msg_q8",
                 created_at="2026-12-14T10:08:00Z", run_id="run_demo_1"),
            # Q9: Abierta
            _msg("msg_q9", "pregunta: ¿Pendiente?", "opciones: a) sí · b) no",
                 from_handle="term_orq_1", created_at="2026-12-14T10:50:00Z", run_id="run_demo_1"),
            # Consulta sin tarea al run 1
            _msg("msg_consulta_1", "8.3: diseño", "Usar medidas.",
                 from_handle="term_fable", to_handle="run:run_demo_1",
                 created_at="2026-12-14T10:12:00Z", run_id="run_demo_1"),
            _msg("m_cierre_1", "cierre: intent/demo/intent.md", "resultado: terminado · abc1234",
                 from_handle="term_orq_1", created_at="2026-12-14T11:00:00Z", run_id="run_demo_1"),

            # Run 2 (segundo run del mismo intent, abierto, sin tasks/workers en Orca -> run_not_found)
            _msg("m_alta_2", "alta: intent/demo/intent.md",
                 f"proyecto: {self.repo}/demo2 · rama: feat/demo-2 · run: run_demo_2 · perfil: claude-personal",
                 from_handle="term_orq_2", created_at="2026-12-14T12:00:00Z", run_id="run_demo_2"),
            _msg("msg_q_r2", "pregunta: ¿Retomar?", "opciones: a) sí · b) no",
                 from_handle="term_orq_2", created_at="2026-12-14T12:05:00Z", run_id="run_demo_2"),
        ]
        (self.fix_dir / "inbox.json").write_text(json.dumps({
            "id": "fix-inbox", "ok": True, "result": {"messages": mensajes},
        }), encoding="utf-8")

        (self.fix_dir / "task-list-run_demo_1.json").write_text(json.dumps({
            "id": "t", "ok": True, "result": {"tasks": [
                {"id": "t_p1", "run_id": "run_demo_1", "parent_id": None, "task_title": "paso 1: base",
                 "status": "completed", "result": "aceptado: t_impl · abc", "created_at": "2026-12-14T10:01:00Z"},
                {"id": "t_impl", "run_id": "run_demo_1", "parent_id": "t_p1", "task_title": "impl paso 1",
                 "status": "completed", "dispatch_id": "ctx_impl", "created_at": "2026-12-14T10:02:00Z"},
                {"id": "t_arr", "run_id": "run_demo_1", "parent_id": "t_p1", "task_title": "arreglo paso 1",
                 "status": "completed", "dispatch_id": "ctx_arr", "created_at": "2026-12-14T10:05:00Z"},
                {"id": "t_conc", "run_id": "run_demo_1", "parent_id": "t_p1", "task_title": "concilio paso 1",
                 "status": "completed", "dispatch_id": "ctx_conc", "created_at": "2026-12-14T10:08:00Z"},
                {"id": "t_pf", "run_id": "run_demo_1", "parent_id": None, "task_title": "prueba final",
                 "status": "completed",
                 "result": json.dumps({"body": "prueba final: rechaza · falta test"}),
                 "dispatch_id": "ctx_pf", "created_at": "2026-12-14T10:20:00Z"},
                {"id": "t_arr_suelto", "run_id": "run_demo_1", "parent_id": None,
                 "task_title": "arreglo fuera de paso", "status": "completed",
                 "dispatch_id": "ctx_suelto", "created_at": "2026-12-14T10:25:00Z"},
            ]},
        }), encoding="utf-8")

        (self.fix_dir / "worker-list-run_demo_1.json").write_text(json.dumps({
            "id": "w", "ok": True, "result": {
                "workers": [
                    {"dispatchId": "ctx_impl", "taskId": "t_impl", "runId": "run_demo_1",
                     "agentTerminalHandle": "term_w_impl", "dispatchStatus": "completed", "workerState": "succeeded",
                     "resource": {"worktreeId": f"repo::{self.worktree}"},
                     "projection": {"provider": {"id": genai.PROVEEDOR_CLAUDE_CODE, "model": "claude-opus-5-5"}, "outcome": "succeeded"}},
                    {"dispatchId": "ctx_arr", "taskId": "t_arr", "runId": "run_demo_1",
                     "agentTerminalHandle": "term_w_arr", "dispatchStatus": "completed", "workerState": "succeeded",
                     "resource": {"worktreeId": f"repo::{self.worktree}"},
                     "projection": {"provider": {"id": genai.PROVEEDOR_CODEX, "model": "gpt-6.2-sol"}, "outcome": "succeeded"}},
                    {"dispatchId": "ctx_conc", "taskId": "t_conc", "runId": "run_demo_1",
                     "agentTerminalHandle": "term_w_conc", "dispatchStatus": "completed", "workerState": "succeeded",
                     "resource": {"worktreeId": f"repo::{self.worktree}"},
                     "projection": {"provider": {"id": "antigravity", "model": "gemini-4-hydrogen-high"}, "outcome": "succeeded"}},
                    {"dispatchId": "ctx_pf", "taskId": "t_pf", "runId": "run_demo_1",
                     "agentTerminalHandle": "term_w_pf", "dispatchStatus": "completed", "workerState": "succeeded",
                     "resource": {"worktreeId": f"repo::{self.worktree}"},
                     "projection": {"provider": {"id": genai.PROVEEDOR_CLAUDE_CODE, "model": "claude-opus-5-5"}, "outcome": "succeeded"}},
                    {"dispatchId": "ctx_suelto", "taskId": "t_arr_suelto", "runId": "run_demo_1",
                     "agentTerminalHandle": "term_w_suelto", "dispatchStatus": "completed", "workerState": "succeeded",
                     "resource": {"worktreeId": f"repo::{self.worktree}"},
                     "projection": {"provider": {"id": genai.PROVEEDOR_CODEX, "model": "gpt-6.2-sol"}, "outcome": "succeeded"}},
                ],
                "page": {"limit": 100, "total": 5, "hasMore": False, "nextCursor": None},
            },
        }), encoding="utf-8")

        (self.fix_dir / "terminal-list.json").write_text(json.dumps({
            "id": "term", "ok": True, "result": {"terminals": [
                {"handle": "term_sup", "worktreePath": str(self.repo)},
                {"handle": "term_orq_1", "worktreePath": str(self.worktree)},
            ]},
        }), encoding="utf-8")

        (self.otel_dir / "2026-12-14.jsonl").write_text("\n".join([
            _claude_log("2026-12-14T10:01:00Z", "term_orq_1", self.worktree, session_id="s_orq1", inp=100, cache=300, out=30, cost=0.01),
            _claude_log("2026-12-14T10:12:00Z", "term_fable", self.worktree, session_id="s_fable", inp=60, cache=120, out=15, cost=0.008),
            _claude_log("2026-12-14T10:03:00Z", "term_w_impl", self.worktree, session_id="s_impl", inp=200, cache=500, out=50, cost=0.02),
            _codex_log("2026-12-14T10:06:00Z", "term_w_arr", self.worktree, conv_id="c_arr", inp=90, cache=30, out=12),
            _claude_log("2026-12-14T10:21:00Z", "term_w_pf", self.worktree, session_id="s_pf", inp=40, cache=100, out=10, cost=0.005),
            _codex_log("2026-12-14T10:26:00Z", "term_w_suelto", self.worktree, conv_id="c_suelto", inp=50, cache=20, out=8),
        ]) + "\n", encoding="utf-8")

        # 1) Salida Markdown para <slug> con sus dos runs
        res = self._correr_metricas("demo")
        self.assertEqual(res.returncode, 0, res.stderr)
        out = res.stdout

        # Ambos runs presentes
        self.assertIn("run_demo_1", out)
        self.assertIn("run_demo_2", out)

        # REQ-1: espera mayor, mediana y por pregunta (incluyendo fecha ilegible sin datos)
        self.assertIn("40 min", out)
        self.assertIn("sin datos: fecha ilegible", out)

        # REQ-2: canales y aviso obligatorio de mensajes libres
        self.assertIn("### Respuestas por canal\n- **Respuestas de Denis:** 5\n", out)
        for linea_canal in (
            "- **telegram:** 1",
            "- **pestaña:** 1",
            "- **panel:** 1",
            "- **bot:** 1",
            "- **supervisor:** 1",
            "- **reglas:** 1 (no cuenta como Denis)",
            "- **ya resuelta (panel):** 1 (no cuenta como Denis)",
        ):
            self.assertIn(linea_canal, out)
        self.assertIn("Los mensajes libres en una pestaña no se cuentan.", out)

        # REQ-3 y REQ-6: tres números de tokens por agente/tarea, sin tarea por rol, sin telemetría y total parcial
        self.assertIn("impl paso 1", out)
        self.assertIn("term_w_impl", out)
        self.assertIn("concilio paso 1", out)
        self.assertRegex(out, r"concilio paso 1`.*sin datos: Antigravity no emite telemetría")
        self.assertIn("total parcial", out.lower())
        self.assertIn("orquestador", out)
        self.assertIn("consulta", out)

        # REQ-4: vueltas (arreglo, prueba final fallida y arreglo sin padre aparte)
        self.assertIn("arreglo paso 1", out)
        self.assertIn("prueba final", out)
        self.assertIn("arreglo fuera de paso", out)

        # REQ-6: cobertura N de M agentes y run_not_found en run_demo_2
        self.assertIn("5 de 6 agentes", out)
        self.assertIn("run_not_found", out)

        # REQ-8: costo siempre rotulado como estimación (nunca medido)
        self.assertIn("estimación", out)
        self.assertNotIn("medido", out.lower())

        # Logs estructurados en stderr (outcome degraded por línea inválida / sin telemetría / run_not_found)
        log_events = [json.loads(line) for line in res.stderr.splitlines() if line.strip()]
        self.assertEqual(len(log_events), 1)
        self.assertEqual(log_events[0]["event"], "metricas")
        self.assertEqual(log_events[0]["outcome"], "degraded")
        self.assertEqual(log_events[0]["modelos_worker_done"], 0)

        # 2) Salida --json con el mismo contenido
        res_json = self._correr_metricas("demo", "--json")
        self.assertEqual(res_json.returncode, 0, res_json.stderr)
        data = json.loads(res_json.stdout)
        self.assertEqual(data["modo"], "slug")
        self.assertEqual([r["run_id"] for r in data["runs"]], ["run_demo_1", "run_demo_2"])
        r1 = data["runs"][0]
        self.assertEqual(r1["preguntas"]["por_canal"]["telegram"], 1)
        self.assertEqual(r1["preguntas"]["por_canal"]["panel"], 1)
        self.assertEqual(r1["preguntas"]["por_canal"]["bot"], 1)
        self.assertEqual(r1["preguntas"]["por_canal"]["supervisor"], 1)
        self.assertEqual(r1["preguntas"]["por_canal"]["reglas"], 1)
        self.assertEqual(r1["preguntas"]["por_canal"]["ya resuelta (panel)"], 1)
        self.assertEqual(r1["preguntas"]["por_canal"]["pestaña"], 1)
        self.assertEqual(r1["preguntas"]["respuestas_denis"], 5)
        self.assertEqual(r1["preguntas"]["fechas_ilegibles"], 1)
        self.assertEqual(r1["cobertura"]["agentes_con_datos"], 5)
        self.assertEqual(r1["cobertura"]["agentes_total"], 6)
        self.assertEqual(r1["cobertura"]["lineas_registro_invalidas"], 1)
        self.assertEqual(r1["costo_rotulo"], "estimación")
        tareas_por_id = {t["id"]: t for t in r1["tareas"]}
        self.assertEqual(tareas_por_id["t_arr"]["tokens"], {"entrada_nueva": 60, "cache_leida": 30, "salida": 12})
        self.assertIn("term_w_impl", tareas_por_id["t_impl"]["agente"])

    def test_req5_req6_req8_resumen_rango_supervisor_y_sin_atribuir(self):
        mensajes = [
            # Run A (2026-12-14): terminado, respuesta en pestaña, con telemetría
            _msg("m_a1", "alta: intent/uno/intent.md",
                 f"proyecto: {self.worktree} · rama: feat/uno · run: run_a · perfil: claude-personal",
                 from_handle="term_orq_a", created_at="2026-12-14T10:00:00Z", run_id="run_a"),
            _msg("m_qa", "pregunta: ¿A?", "opciones: a) sí · b) no",
                 from_handle="term_orq_a", created_at="2026-12-14T10:01:00Z", run_id="run_a"),
            _msg("m_da", "decisión: m_qa", "a) sí",
                 from_handle="term_orq_a", created_at="2026-12-14T10:11:00Z", run_id="run_a"),
            _msg("m_ca", "cierre: intent/uno/intent.md", "resultado: terminado · aaa",
                 from_handle="term_orq_a", created_at="2026-12-14T11:00:00Z", run_id="run_a"),
            # Run B (2026-12-15 18:00, mismo intent, abierto, run_not_found en Orca)
            _msg("m_b1", "alta: intent/uno/intent.md",
                 f"proyecto: {self.repo}/uno2 · rama: feat/uno-2 · run: run_b · perfil: claude-personal",
                 from_handle="term_orq_b", created_at="2026-12-15T18:00:00Z", run_id="run_b"),
            # Run C (fuera de rango: 2026-12-13)
            _msg("m_c1", "alta: intent/viejo/intent.md",
                 f"proyecto: {self.repo}/viejo · rama: feat/viejo · run: run_c · perfil: claude-personal",
                 from_handle="term_orq_c", created_at="2026-12-13T09:00:00Z", run_id="run_c"),
        ]
        (self.fix_dir / "inbox.json").write_text(json.dumps({
            "id": "fix-inbox", "ok": True, "result": {"messages": mensajes},
        }), encoding="utf-8")
        (self.fix_dir / "task-list-run_a.json").write_text(json.dumps({
            "id": "t", "ok": True, "result": {"tasks": [
                {"id": "t_p1", "run_id": "run_a", "parent_id": None, "task_title": "paso 1: uno",
                 "status": "completed", "result": "aceptado: t_w1 · abc", "created_at": "2026-12-14T10:02:00Z"},
                {"id": "t_w1", "run_id": "run_a", "parent_id": "t_p1", "task_title": "arreglo paso 1",
                 "status": "completed", "dispatch_id": "ctx_a_arr", "created_at": "2026-12-14T10:03:00Z"},
            ]},
        }), encoding="utf-8")
        (self.fix_dir / "worker-list-run_a.json").write_text(json.dumps({
            "id": "w", "ok": True, "result": {
                "workers": [
                    {"dispatchId": "ctx_a_arr", "taskId": "t_w1", "runId": "run_a",
                     "agentTerminalHandle": "term_w_a", "dispatchStatus": "completed", "workerState": "succeeded",
                     "resource": {"worktreeId": f"repo::{self.worktree}"},
                     "projection": {"provider": {"id": genai.PROVEEDOR_CLAUDE_CODE, "model": "claude-opus-5-5"}, "outcome": "succeeded"}},
                ],
                "page": {"limit": 100, "total": 1, "hasMore": False, "nextCursor": None},
            },
        }), encoding="utf-8")
        (self.fix_dir / "terminal-list.json").write_text(json.dumps({
            "id": "term", "ok": True, "result": {"terminals": [
                {"handle": "term_sup", "worktreePath": str(self.repo)},
            ]},
        }), encoding="utf-8")

        (self.otel_dir / "2026-12-14.jsonl").write_text("\n".join([
            _claude_log("2026-12-14T10:04:00Z", "term_w_a", self.worktree, session_id="s_wa", inp=35, cache=65, out=7, cost=0.003),
            _claude_log("2026-12-14T10:05:00Z", "term_orq_a", self.worktree, session_id="s_orq_a", inp=120, cache=240, out=30, cost=0.015),
            _claude_log("2026-12-14T11:30:00Z", "term_sup", self.repo, session_id="s_sup", inp=70, cache=140, out=18, cost=0.009),
            _claude_log("2026-12-14T12:00:00Z", "term_suelta", self.repo, session_id="s_sa", inp=45, cache=90, out=11, cost=0.004),
        ]) + "\n", encoding="utf-8")

        res = self._correr_metricas("--desde", "2026-12-14", "--hasta", "2026-12-15")
        self.assertEqual(res.returncode, 0, res.stderr)
        out = res.stdout

        # Una fila por run dentro del rango (incluso al final del día --hasta) y fuera los demás
        self.assertIn("run_a", out)
        self.assertIn("run_b", out)
        self.assertNotIn("run_c", out)
        self.assertIn("terminado", out)
        self.assertIn("abierto", out)
        self.assertIn("10 min", out)
        self.assertIn("pestaña: 1", out)
        self.assertIn("entrada nueva: 35 · caché: 65 · salida: 7", out)
        self.assertIn("run_not_found", out)
        self.assertIn("2 de 2 agentes", out)

        # Líneas supervisor y sin atribuir + estimación + aviso de mensajes libres
        self.assertIn("supervisor", out.lower())
        self.assertIn("term_sup", out)
        self.assertIn("sin atribuir", out.lower())
        self.assertIn("estimación", out)
        self.assertIn("Los mensajes libres en una pestaña no se cuentan.", out)

        # --desde sin --hasta usa ahora y también funciona con --json
        res_open = self._correr_metricas("--desde", "2026-12-14", "--json")
        self.assertEqual(res_open.returncode, 0, res_open.stderr)
        data = json.loads(res_open.stdout)
        self.assertEqual(data["modo"], "rango")
        self.assertEqual([r["run_id"] for r in data["runs"]], ["run_a", "run_b"])
        self.assertEqual(data["supervisor"]["tokens"], {"entrada_nueva": 70, "cache_leida": 140, "salida": 18})
        self.assertEqual(data["sin_atribuir"]["tokens"], {"entrada_nueva": 45, "cache_leida": 90, "salida": 11})

    def test_fixtures_reales_con_metricas(self):
        res_slug = self._correr_metricas("demo")
        self.assertEqual(res_slug.returncode, 0, res_slug.stderr)
        self.assertIn("run_demo", res_slug.stdout)
        self.assertIn("canal sin datos", res_slug.stdout)
        self.assertIn("2 de 3 agentes", res_slug.stdout)

        res_rango = self._correr_metricas("--desde", "2026-12-14", "--hasta", "2026-12-14")
        self.assertEqual(res_rango.returncode, 0, res_rango.stderr)
        self.assertIn("run_demo", res_rango.stdout)
        self.assertIn("tokens (total parcial):", res_rango.stdout)
        self.assertIn("supervisor", res_rango.stdout.lower())
        self.assertIn("sin atribuir", res_rango.stdout.lower())

    def test_despachos_sin_registro_solo_agrega_el_aviso(self):
        for args in (["demo"], ["--desde", "2026-12-14", "--hasta", "2026-12-14"]):
            with self.subTest(args=args):
                res = self._correr_metricas(*args)
                self.assertEqual(res.returncode, 0, res.stderr)
                hoy, _, seccion = res.stdout.partition("\n\n## Despachos\n")
                self.assertTrue(hoy.startswith("# "))
                self.assertEqual(seccion.count("\n"), 1)
                self.assertIn("Sin registro de despachos", seccion)
                datos = json.loads(self._correr_metricas(*args, "--json").stdout)
                self.assertEqual(list(datos["despachos"]), ["aviso"])

    def test_despachos_con_registro_sale_por_slug_y_rango(self):
        registro = self.base / "home/.local/state/supervisar/despachos.jsonl"
        registro.parent.mkdir(parents=True)
        registro.write_text(json.dumps({
            "evento": "espera", "hora": "2026-12-14T10:00:00Z", "run": "run_demo", "bolsa": "codex",
        }) + "\n", encoding="utf-8")
        # El run-list falso no existe: por rango se avisa, y el resto de la salida sigue.
        rango = self._correr_metricas("--desde", "2026-12-14", "--hasta", "2026-12-14")
        self.assertEqual(rango.returncode, 0, rango.stderr)
        self.assertIn("Orca no devolvió la lista de runs", rango.stdout)
        slug = self._correr_metricas("demo")
        self.assertEqual(slug.returncode, 0, slug.stderr)
        self.assertIn("**Esperas por cuota:** codex: 1", slug.stdout)

    def test_metricas_ignora_eventos_de_reserva_de_integridad(self):
        registro = self.base / "home/.local/state/supervisar/despachos.jsonl"
        registro.parent.mkdir(parents=True)
        lineas = [
            {"evento": "reserva", "hora": "2026-12-14T10:00:00Z", "id": "i1", "bolsa": "codex",
             "clase": "integridad", "proyecto": "/repo", "vence": "2026-12-14T15:00:00Z"},
            {"evento": "terminada", "hora": "2026-12-14T10:15:00Z", "id": "i1"},
            {"evento": "reserva", "hora": "2026-12-14T10:20:00Z", "id": "i2", "bolsa": "codex",
             "clase": "integridad", "proyecto": "/repo", "vence": "2026-12-14T15:20:00Z"},
            {"evento": "anulada", "hora": "2026-12-14T10:21:00Z", "id": "i2"},
        ]
        registro.write_text("".join(json.dumps(x) + "\n" for x in lineas), encoding="utf-8")
        slug = self._correr_metricas("demo", "--json")
        self.assertEqual(slug.returncode, 0, slug.stderr)
        datos = json.loads(slug.stdout)["despachos"]
        self.assertEqual(datos["cobertura"]["con_linea"], 0)
        self.assertEqual(datos["esperas"], {})
        self.assertEqual(datos["lineas_invalidas"], 0)
        self.assertTrue(all(d["despacho"] not in ("i1", "i2") for d in datos["despachos"]))

    def test_errores_stderr_con_operacion_codigo_y_salida_distinta_de_cero(self):
        casos = [
            ([], "missing_target"),
            (["demo", "--desde", "2026-12-14"], "mutually_exclusive_args"),
            (["--hasta", "2026-12-15"], "missing_desde"),
            (["--desde", "no-es-fecha"], "invalid_date"),
            (["--desde", "2026-12-15", "--hasta", "2026-12-14"], "invalid_range"),
            (["../secreto"], "invalid_slug"),
            (["inexistente"], "intent_not_found"),
        ]
        for argv, expected_code in casos:
            with self.subTest(argv=argv):
                res = self._correr_metricas(*argv)
                self.assertNotEqual(res.returncode, 0)
                self.assertEqual(res.stdout.strip(), "")
                eventos = [json.loads(line) for line in res.stderr.splitlines() if line.strip()]
                self.assertEqual(len(eventos), 1)
                self.assertEqual(eventos[0]["outcome"], "error")
                self.assertEqual(eventos[0]["code"], expected_code)
                self.assertTrue(eventos[0]["operation"])

        # Falta supervisar/run -> error controlado
        (self.sup_dir / "run").unlink()
        res_missing = self._correr_metricas("demo")
        self.assertNotEqual(res_missing.returncode, 0)
        self.assertEqual(res_missing.stdout.strip(), "")
        ev_missing = json.loads(res_missing.stderr.strip())
        self.assertEqual(ev_missing["code"], "missing_run")
        self.assertTrue(ev_missing["operation"])

        # Registro respuestas.jsonl ilegible (es un directorio) -> registry_read_failed
        (self.sup_dir / "run").write_text("run_sup\n", encoding="utf-8")
        (self.sup_dir / "respuestas.jsonl").mkdir()
        res_reg_err = self._correr_metricas("demo")
        self.assertNotEqual(res_reg_err.returncode, 0)
        self.assertEqual(res_reg_err.stdout.strip(), "")
        ev_reg_err = json.loads(res_reg_err.stderr.strip())
        self.assertEqual(ev_reg_err["code"], "registry_read_failed")
        self.assertTrue(ev_reg_err["operation"])

    def test_slug_acota_telemetria_a_ventana_de_cada_run(self):
        mensajes = [
            # Run 1 (cerrado el 2026-12-10 10:00..11:00)
            _msg("m_v1_alta", "alta: intent/ventana/intent.md",
                 f"proyecto: {self.repo}/v1 · rama: feat/v1 · run: run_v1 · perfil: claude-personal",
                 from_handle="term_orq_v1", created_at="2026-12-10T10:00:00Z", run_id="run_v1"),
            _msg("m_v1_cierre", "cierre: intent/ventana/intent.md", "resultado: terminado · aaa111",
                 from_handle="term_orq_v1", created_at="2026-12-10T11:00:00Z", run_id="run_v1"),
            # Run 2 (cerrado el 2026-12-12 14:00..15:00)
            _msg("m_v2_alta", "alta: intent/ventana/intent.md",
                 f"proyecto: {self.repo}/v2 · rama: feat/v2 · run: run_v2 · perfil: claude-personal",
                 from_handle="term_orq_v2", created_at="2026-12-12T14:00:00Z", run_id="run_v2"),
            _msg("m_v2_cierre", "cierre: intent/ventana/intent.md", "resultado: terminado · bbb222",
                 from_handle="term_orq_v2", created_at="2026-12-12T15:00:00Z", run_id="run_v2"),
        ]
        (self.fix_dir / "inbox.json").write_text(json.dumps({
            "id": "fix-inbox", "ok": True, "result": {"messages": mensajes},
        }), encoding="utf-8")

        (self.fix_dir / "task-list-run_v1.json").write_text(json.dumps({
            "id": "t1", "ok": True, "result": {"tasks": [
                {"id": "t_v1", "run_id": "run_v1", "parent_id": None, "task_title": "impl v1",
                 "status": "completed", "dispatch_id": "ctx_v1", "created_at": "2026-12-10T10:10:00Z"},
            ]},
        }), encoding="utf-8")
        (self.fix_dir / "worker-list-run_v1.json").write_text(json.dumps({
            "id": "w1", "ok": True, "result": {
                "workers": [
                    {"dispatchId": "ctx_v1", "taskId": "t_v1", "runId": "run_v1",
                     "agentTerminalHandle": "term_w_v1", "dispatchStatus": "completed", "workerState": "succeeded",
                     "resource": {"worktreeId": f"repo::{self.repo}/v1"},
                     "projection": {"provider": {"id": genai.PROVEEDOR_CLAUDE_CODE, "model": "claude-opus-5-5"}, "outcome": "succeeded"}},
                ],
                "page": {"limit": 100, "total": 1, "hasMore": False, "nextCursor": None},
            },
        }), encoding="utf-8")

        (self.fix_dir / "task-list-run_v2.json").write_text(json.dumps({
            "id": "t2", "ok": True, "result": {"tasks": [
                {"id": "t_v2", "run_id": "run_v2", "parent_id": None, "task_title": "impl v2",
                 "status": "completed", "dispatch_id": "ctx_v2", "created_at": "2026-12-12T14:10:00Z"},
            ]},
        }), encoding="utf-8")
        (self.fix_dir / "worker-list-run_v2.json").write_text(json.dumps({
            "id": "w2", "ok": True, "result": {
                "workers": [
                    {"dispatchId": "ctx_v2", "taskId": "t_v2", "runId": "run_v2",
                     "agentTerminalHandle": "term_w_v2", "dispatchStatus": "completed", "workerState": "succeeded",
                     "resource": {"worktreeId": f"repo::{self.repo}/v2"},
                     "projection": {"provider": {"id": genai.PROVEEDOR_CLAUDE_CODE, "model": "claude-opus-5-5"}, "outcome": "succeeded"}},
                ],
                "page": {"limit": 100, "total": 1, "hasMore": False, "nextCursor": None},
            },
        }), encoding="utf-8")

        # Limpiar 2026-12-14.jsonl del setUp y crear varios días alrededor de ambos runs.
        (self.otel_dir / "2026-12-14.jsonl").unlink()
        (self.otel_dir / "2026-12-09.jsonl").write_text("\n".join([
            _claude_log("2026-12-09T12:00:00Z", "term_w_v1", self.repo / "v1", session_id="s_fuera_1", inp=900, cache=0, out=90),
            _claude_log("2026-12-09T12:05:00Z", "term_suelta_fuera", self.repo, session_id="s_sa_09", inp=500, cache=0, out=50),
        ]) + "\n", encoding="utf-8")
        (self.otel_dir / "2026-12-10.jsonl").write_text("\n".join([
            # Mismo día que run_v1, pero fuera de [10:00, 11:00]
            _claude_log("2026-12-10T09:30:00Z", "term_suelta_antes", self.repo, session_id="s_sa_antes", inp=300, cache=0, out=30),
            _claude_log("2026-12-10T11:30:00Z", "term_orq_v1", self.repo / "v1", session_id="s_orq_desp", inp=400, cache=0, out=40),
            # Dentro de la ventana de run_v1
            _claude_log("2026-12-10T10:15:00Z", "term_orq_v1", self.repo / "v1", session_id="s_orq_v1", inp=100, cache=200, out=10, cost=0.01),
            _claude_log("2026-12-10T10:20:00Z", "term_w_v1", self.repo / "v1", session_id="s_w_v1", inp=150, cache=300, out=20, cost=0.02),
            _claude_log("2026-12-10T10:25:00Z", "term_suelta_v1", self.repo, session_id="s_sa_v1", inp=40, cache=80, out=5, cost=0.002),
        ]) + "\n", encoding="utf-8")
        (self.otel_dir / "2026-12-11.jsonl").write_text("\n".join([
            # Día intermedio fuera de ambos runs
            _claude_log("2026-12-11T12:00:00Z", "term_orq_v1", self.repo / "v1", session_id="s_fuera_11", inp=700, cache=0, out=70),
            _claude_log("2026-12-11T12:10:00Z", "term_suelta_mid", self.repo, session_id="s_sa_11", inp=600, cache=0, out=60),
        ]) + "\n", encoding="utf-8")
        (self.otel_dir / "2026-12-12.jsonl").write_text("\n".join([
            # Mismo día que run_v2, fuera de [14:00, 15:00]
            _claude_log("2026-12-12T13:00:00Z", "term_suelta_12", self.repo, session_id="s_sa_12", inp=350, cache=0, out=35),
            # Dentro de la ventana de run_v2
            _claude_log("2026-12-12T14:15:00Z", "term_orq_v2", self.repo / "v2", session_id="s_orq_v2", inp=200, cache=400, out=30, cost=0.03),
            _claude_log("2026-12-12T14:20:00Z", "term_w_v2", self.repo / "v2", session_id="s_w_v2", inp=250, cache=500, out=40, cost=0.04),
            _claude_log("2026-12-12T14:25:00Z", "term_suelta_v2", self.repo, session_id="s_sa_v2", inp=60, cache=120, out=8, cost=0.004),
        ]) + "\n", encoding="utf-8")
        (self.otel_dir / "2026-12-13.jsonl").write_text("\n".join([
            # Evento en archivo vecino del día siguiente que cae dentro de run_v2 (margen +/- 1 día)
            _claude_log("2026-12-12T14:30:00Z", "term_w_v2", self.repo / "v2", session_id="s_w_v2_vecino", inp=25, cache=50, out=4, cost=0.003),
            # Fuera de la ventana de ambos runs
            _claude_log("2026-12-13T12:00:00Z", "term_orq_v2", self.repo / "v2", session_id="s_fuera_13", inp=800, cache=0, out=80),
            _claude_log("2026-12-13T12:10:00Z", "term_suelta_13", self.repo, session_id="s_sa_13", inp=750, cache=0, out=75),
        ]) + "\n", encoding="utf-8")
        # Día muy posterior con línea corrupta y eventos fuera de ambos runs: ninguno debe leerlo
        (self.otel_dir / "2026-12-15.jsonl").write_text("\n".join([
            "{linea rota fuera de ventana",
            _claude_log("2026-12-15T10:00:00Z", "term_suelta_15", self.repo, session_id="s_sa_15", inp=999, cache=0, out=99),
        ]) + "\n", encoding="utf-8")

        res = self._correr_metricas("ventana", "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual([r["run_id"] for r in data["runs"]], ["run_v1", "run_v2"])

        r1, r2 = data["runs"]
        self.assertEqual(r1["sin_tarea"]["orquestador"]["tokens"], {"entrada_nueva": 100, "cache_leida": 200, "salida": 10})
        self.assertEqual(r1["tareas"][0]["tokens"], {"entrada_nueva": 150, "cache_leida": 300, "salida": 20})
        self.assertEqual(r1["tokens"], {"entrada_nueva": 250, "cache_leida": 500, "salida": 30})
        self.assertEqual(r1["sin_atribuir_ventana"]["tokens"], {"entrada_nueva": 40, "cache_leida": 80, "salida": 5})
        self.assertEqual(r1["cobertura"]["lineas_telemetria_invalidas"], 0)

        self.assertEqual(r2["sin_tarea"]["orquestador"]["tokens"], {"entrada_nueva": 200, "cache_leida": 400, "salida": 30})
        self.assertEqual(r2["tareas"][0]["tokens"], {"entrada_nueva": 275, "cache_leida": 550, "salida": 44})
        self.assertEqual(r2["tokens"], {"entrada_nueva": 475, "cache_leida": 950, "salida": 74})
        self.assertEqual(r2["sin_atribuir_ventana"]["tokens"], {"entrada_nueva": 60, "cache_leida": 120, "salida": 8})
        self.assertEqual(r2["cobertura"]["lineas_telemetria_invalidas"], 0)

    def test_slug_run_abierto_acota_desde_primera_alta_hasta_ahora(self):
        mensajes = [
            _msg("m_ab_alta", "alta: intent/abierto/intent.md",
                 f"proyecto: {self.repo}/ab · rama: feat/ab · run: run_ab · perfil: claude-personal",
                 from_handle="term_orq_ab", created_at="2026-12-14T10:00:00Z", run_id="run_ab"),
        ]
        (self.fix_dir / "inbox.json").write_text(json.dumps({
            "id": "fix-inbox", "ok": True, "result": {"messages": mensajes},
        }), encoding="utf-8")
        (self.fix_dir / "task-list-run_ab.json").write_text(json.dumps({
            "id": "tab", "ok": True, "result": {"tasks": []},
        }), encoding="utf-8")
        (self.fix_dir / "worker-list-run_ab.json").write_text(json.dumps({
            "id": "wab", "ok": True, "result": {
                "workers": [],
                "page": {"limit": 100, "total": 0, "hasMore": False, "nextCursor": None},
            },
        }), encoding="utf-8")

        (self.otel_dir / "2026-12-13.jsonl").write_text(
            _claude_log("2026-12-13T10:00:00Z", "term_suelta_prev", self.repo, session_id="s_prev", inp=777, cache=0, out=77) + "\n",
            encoding="utf-8",
        )
        (self.otel_dir / "2026-12-14.jsonl").write_text("\n".join([
            _claude_log("2026-12-14T09:00:00Z", "term_orq_ab", self.repo / "ab", session_id="s_ab_antes", inp=999, cache=0, out=99),
            _claude_log("2026-12-14T10:15:00Z", "term_orq_ab", self.repo / "ab", session_id="s_ab_ok", inp=55, cache=110, out=9, cost=0.005),
            _claude_log("2026-12-14T10:20:00Z", "term_suelta_ab", self.repo, session_id="s_sa_ab", inp=15, cache=30, out=2, cost=0.001),
        ]) + "\n", encoding="utf-8")
        (self.otel_dir / "2099-01-01.jsonl").write_text("\n".join([
            "{linea rota futura",
            _claude_log("2099-01-01T10:00:00Z", "term_orq_ab", self.repo / "ab", session_id="s_ab_fut", inp=888, cache=0, out=88),
        ]) + "\n", encoding="utf-8")

        res_ab = self._correr_metricas("abierto", "--json")
        self.assertEqual(res_ab.returncode, 0, res_ab.stderr)
        data_ab = json.loads(res_ab.stdout)
        rab = data_ab["runs"][0]
        self.assertEqual(rab["sin_tarea"]["orquestador"]["tokens"], {"entrada_nueva": 55, "cache_leida": 110, "salida": 9})
        self.assertEqual(rab["sin_atribuir_ventana"]["tokens"], {"entrada_nueva": 15, "cache_leida": 30, "salida": 2})
        self.assertEqual(rab["cobertura"]["lineas_telemetria_invalidas"], 0)

    def test_costo_parcial_sin_worker_y_sin_colector_en_markdown(self):
        mensajes = [
            _msg("m_alta", "alta: intent/demo/intent.md",
                 f"proyecto: {self.worktree} · rama: feat/demo · run: run_demo · perfil: claude-personal",
                 from_handle="term_orq_1", created_at="2026-12-14T10:00:00Z", run_id="run_demo"),
        ]
        (self.fix_dir / "inbox.json").write_text(json.dumps({
            "id": "fix-inbox", "ok": True, "result": {"messages": mensajes},
        }), encoding="utf-8")
        (self.fix_dir / "task-list-run_demo.json").write_text(json.dumps({
            "id": "t", "ok": True, "result": {"tasks": [
                {"id": "t_p1", "run_id": "run_demo", "parent_id": None, "task_title": "paso 1: x",
                 "status": "completed", "result": "aceptado: t_arr · abc", "created_at": "2026-12-14T10:01:00Z"},
                {"id": "t_arr", "run_id": "run_demo", "parent_id": "t_p1", "task_title": "arreglo paso 1",
                 "status": "completed", "dispatch_id": "ctx_arr", "created_at": "2026-12-14T10:02:00Z"},
                {"id": "t_sin_w", "run_id": "run_demo", "parent_id": "t_p1", "task_title": "impl pendiente",
                 "status": "pending", "created_at": "2026-12-14T10:03:00Z"},
            ]},
        }), encoding="utf-8")
        (self.fix_dir / "worker-list-run_demo.json").write_text(json.dumps({
            "id": "w", "ok": True, "result": {
                "workers": [
                    {"dispatchId": "ctx_arr", "taskId": "t_arr", "runId": "run_demo",
                     "agentTerminalHandle": "term_w_arr", "dispatchStatus": "completed", "workerState": "succeeded",
                     "resource": {"worktreeId": f"repo::{self.worktree}"},
                     "projection": {"provider": {"id": genai.PROVEEDOR_CODEX, "model": "gpt-6.2-sol"}, "outcome": "succeeded"}},
                ],
                "page": {"limit": 100, "total": 1, "hasMore": False, "nextCursor": None},
            },
        }), encoding="utf-8")
        (self.fix_dir / "terminal-list.json").write_text(json.dumps({
            "id": "term", "ok": True, "result": {"terminals": [
                {"handle": "term_sup", "worktreePath": str(self.repo)},
            ]},
        }), encoding="utf-8")

        def _cx_mod(ts, term, mod, inp, out):
            return json.dumps({
                "recibido": ts, "senal": "logs", "servicio": "codex_cli_rs",
                "recurso": {"service.name": "codex_cli_rs", "orca.terminal.handle": term},
                "nombre": "codex.sse_event", "inicio": ts,
                "atributos": {"conversation.id": f"c_{term}_{mod}", "model": mod,
                              "input_token_count": inp, "output_token_count": out},
            })

        (self.otel_dir / "2026-12-14.jsonl").write_text("\n".join([
            _claude_log("2026-12-14T10:01:00Z", "term_orq_1", self.worktree, session_id="s_orq", inp=100, cache=200, out=20, cost=0.1),
            _cx_mod("2026-12-14T10:02:30Z", "term_w_arr", "gpt-6.2-sol", 100, 10),
            _cx_mod("2026-12-14T10:02:40Z", "term_w_arr", "gpt-desconocido", 50, 5),
            _cx_mod("2026-12-14T10:05:00Z", "term_sup", "gpt-6.2-sol", 100, 10),
            _cx_mod("2026-12-14T10:05:10Z", "term_sup", "gpt-desconocido", 40, 4),
            _cx_mod("2026-12-14T10:06:00Z", "term_sa", "gpt-6.2-sol", 100, 10),
            _cx_mod("2026-12-14T10:06:10Z", "term_sa", "gpt-desconocido", 30, 3),
        ]) + "\n", encoding="utf-8")

        res_slug = self._correr_metricas("demo")
        self.assertEqual(res_slug.returncode, 0, res_slug.stderr)
        out_slug = res_slug.stdout
        self.assertIn("(estimación parcial: sin tarifa gpt-desconocido)", out_slug)
        self.assertIn("2 de 2 agentes", out_slug)
        self.assertNotIn("total parcial", out_slug)
        self.assertIn("impl pendiente", out_slug)
        self.assertIn("sin datos: sin worker", out_slug)

        res_rango = self._correr_metricas("--desde", "2026-12-14", "--hasta", "2026-12-14")
        self.assertEqual(res_rango.returncode, 0, res_rango.stderr)
        out_rango = res_rango.stdout
        self.assertIn("(estimación parcial: sin tarifa gpt-desconocido)", out_rango)
        self.assertNotIn("total parcial", out_rango)
        # Supervisor y sin atribuir también muestran el aviso de tarifa parcial
        sup_line = next(l for l in out_rango.splitlines() if "**supervisor**" in l)
        sa_line = next(l for l in out_rango.splitlines() if "**sin atribuir**" in l)
        self.assertIn("(estimación parcial: sin tarifa gpt-desconocido)", sup_line)
        self.assertIn("(estimación parcial: sin tarifa gpt-desconocido)", sa_line)

        # Carpeta de telemetría inexistente
        shutil.rmtree(self.otel_dir)
        res_nodir = self._correr_metricas("demo")
        self.assertEqual(res_nodir.returncode, 0, res_nodir.stderr)
        self.assertIn("sin colector: no existe la carpeta de telemetría", res_nodir.stdout)

    def test_json_no_expone_respuesta_y_errores_run_terminal_y_bugs(self):
        mensajes = [
            _msg("m_alta", "alta: intent/demo/intent.md",
                 f"proyecto: {self.worktree} · rama: feat/demo · run: run_demo · perfil: claude-personal",
                 from_handle="term_orq_1", created_at="2026-12-14T10:00:00Z", run_id="run_demo"),
            _msg("m_q1", "pregunta: ¿Ok?", "opciones: a) sí · b) no",
                 from_handle="term_orq_1", created_at="2026-12-14T10:01:00Z", run_id="run_demo"),
            {**_msg("m_r1", "Re: ¿Ok?", "a) sí\nCUERPO_SECRETO_RESPUESTA",
                    from_handle="run:run_sup", to_handle="run:run_demo",
                    thread_id="m_q1", created_at="2026-12-14T10:02:00Z", run_id="run_demo"),
             "payload": json.dumps({"secreto_payload": "VALOR_SECRETO_PAYLOAD"})},
        ]
        (self.fix_dir / "inbox.json").write_text(json.dumps({
            "id": "fix-inbox", "ok": True, "result": {"messages": mensajes},
        }), encoding="utf-8")
        (self.fix_dir / "task-list-run_demo.json").write_text(json.dumps({
            "id": "t", "ok": True, "result": {"tasks": []},
        }), encoding="utf-8")
        (self.fix_dir / "worker-list-run_demo.json").write_text(json.dumps({
            "id": "w", "ok": True, "result": {
                "workers": [],
                "page": {"limit": 100, "total": 0, "hasMore": False, "nextCursor": None},
            },
        }), encoding="utf-8")

        for args in [("demo", "--json"), ("--desde", "2026-12-14", "--hasta", "2026-12-14", "--json")]:
            with self.subTest(args=args):
                res = self._correr_metricas(*args)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertNotIn("CUERPO_SECRETO_RESPUESTA", res.stdout)
                self.assertNotIn("VALOR_SECRETO_PAYLOAD", res.stdout)
                data = json.loads(res.stdout)
                for q in data["runs"][0]["preguntas"]["preguntas"]:
                    self.assertNotIn("respuesta", q)

        # Error al leer supervisar/terminal -> código y operación propios
        (self.sup_dir / "terminal").unlink()
        (self.sup_dir / "terminal").mkdir()
        res_term_err = self._correr_metricas("demo")
        self.assertNotEqual(res_term_err.returncode, 0)
        ev_term = json.loads(res_term_err.stderr.strip())
        self.assertEqual(ev_term["code"], "terminal_read_failed")
        self.assertIn("terminal", ev_term["operation"])
        (self.sup_dir / "terminal").rmdir()

        # Error al leer supervisar/run (UTF-8 inválido) -> código y operación propios
        (self.sup_dir / "run").write_bytes(b"\xff\xfe")
        res_run_err = self._correr_metricas("demo")
        self.assertNotEqual(res_run_err.returncode, 0)
        ev_run = json.loads(res_run_err.stderr.strip())
        self.assertEqual(ev_run["code"], "run_read_failed")
        self.assertIn("run", ev_run["operation"])

        # KeyError / TypeError / ValueError internos no son capturados en silencio
        import importlib.machinery
        import importlib.util
        from unittest import mock

        loader = importlib.machinery.SourceFileLoader("metricas_cli_test", str(METRICAS_PATH))
        spec = importlib.util.spec_from_loader("metricas_cli_test", loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        for exc in (KeyError("bug_key"), TypeError("bug_type"), ValueError("bug_val")):
            with self.subTest(exc=type(exc).__name__):
                with mock.patch.object(mod, "_resolver_repo", side_effect=exc):
                    with self.assertRaises(type(exc)):
                        mod.main(["demo"])

    def test_slug_intent_archivado(self):
        mensajes = [
            _msg("m_alta", "alta: intent/demo/intent.md",
                 f"proyecto: {self.worktree} · rama: feat/demo · run: run_demo · perfil: claude-personal",
                 from_handle="term_orq_1", created_at="2026-12-14T10:00:00Z", run_id="run_demo"),
        ]
        (self.fix_dir / "inbox.json").write_text(json.dumps({
            "id": "fix-inbox", "ok": True, "result": {"messages": mensajes},
        }), encoding="utf-8")
        (self.fix_dir / "task-list-run_demo.json").write_text(json.dumps({
            "id": "t_run_demo", "ok": True, "result": {"tasks": []},
        }), encoding="utf-8")
        (self.fix_dir / "worker-list-run_demo.json").write_text(json.dumps({
            "id": "w_run_demo", "ok": True, "result": {
                "workers": [],
                "page": {"limit": 100, "total": 0, "hasMore": False, "nextCursor": None},
            },
        }), encoding="utf-8")

        for slug in ("intent/archivo/demo", "intent/archivo/demo/intent.md"):
            with self.subTest(slug=slug):
                res = self._correr_metricas(slug, "--json")
                self.assertEqual(res.returncode, 0, res.stderr)
                data = json.loads(res.stdout)
                self.assertEqual([r["run_id"] for r in data["runs"]], ["run_demo"])

    def _escribir_hallazgos(self, eventos):
        (self.sup_dir / "hallazgos.jsonl").write_text(
            "".join(json.dumps(e) + "\n" for e in eventos), encoding="utf-8")

    def _fixture_verificacion(self, *, registro=True):
        self._fixture_workers_cerrados({"concilio": {"dispatchId": "ctx_concilio"}, "adversario 6.4": None})
        if registro:
            rev = {"tipo": "revision", "id": "r_" + "a" * 12, "fecha": "2026-12-14T10:20:00Z", "run": "run_demo",
                   "paso": "concilio", "sobre": "cierre", "base": "0" * 40, "commit": "1" * 40, "autor": "term_orq_1",
                   "revisores": [{"nombre": "a", "clave": "dispatch:ctx_concilio", "modelo": None, "effort": None},
                                 {"nombre": "b", "clave": "dispatch:ctx_otro", "modelo": None, "effort": None}]}
            hal = {"tipo": "hallazgo", "id": "h_" + "a" * 12, "revision": rev["id"], "encontrado_por": ["a"],
                   "severidad": "critico", "desenlace": "aplicado", "ubicacion": "x.py:1",
                   "titulo": "TEXTO-SENSIBLE-DEL-HALLAZGO"}
            esc = {"tipo": "escape", "id": "e_" + "a" * 12, "fecha": "2026-12-15T10:00:00Z", "autor": "term_x",
                   "de": rev["id"], "run": None, "paso": None, "donde": "otro-intent", "hallazgo": None, "titulo": "t"}
            self._escribir_hallazgos([rev, hal, esc])

    def test_req9_req10_req11_salida_de_verificacion_y_costo_por_paso(self):
        self._fixture_verificacion()
        md = self._correr_metricas("demo")
        self.assertEqual(md.returncode, 0, md.stderr)
        self.assertRegex(md.stdout, r"- \*\*concilio:\*\* 1 revisiones · 1 hallazgos · confirmados: 1 \(1 críticos\)"
                                    r" · únicos: 1 · escapes: 1")
        self.assertIn("confirmados por dólar: sin datos", md.stdout)  # sin telemetría: no hay dólares que dividir
        self.assertIn("### Costo por paso aceptado", md.stdout)
        self.assertIn("el orquestador no se reparte por paso", md.stdout)
        self.assertNotIn("TEXTO-SENSIBLE", md.stdout)
        # `adversario 6.4` es una tarea de verificación sin registro, no construcción.
        self.assertIn("- **adversario:** sin datos: sin registro · escapes: 0", md.stdout)
        self.assertNotIn("(construccion", md.stdout.split("adversario 6.4")[1].split("\n")[0])

    def test_req6_req10_sin_registro_y_json_sin_textos_de_hallazgos(self):
        self._fixture_verificacion(registro=False)
        md = self._correr_metricas("demo")
        self.assertIn("- **concilio:** sin datos: sin registro · escapes: 0", md.stdout)
        self._fixture_verificacion()
        result = self._correr_metricas("demo", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        run = json.loads(result.stdout)["runs"][0]
        self.assertEqual({p["paso"] for p in run["verificacion"]["pasos"]}, {"concilio", "adversario"})
        self.assertNotIn("TEXTO-SENSIBLE", result.stdout)
        self.assertIn("costo_por_paso", run)

    def test_req10_req11_req12_resumen_por_rango(self):
        self._fixture_verificacion()
        md = self._correr_metricas("--desde", "2026-12-14", "--hasta", "2026-12-14")
        self.assertEqual(md.returncode, 0, md.stderr)
        self.assertIn("## Verificación", md.stdout)
        self.assertIn("- **concilio:** 1 revisiones", md.stdout)
        self.assertIn("## Costo por intent cerrado", md.stdout)
        self.assertIn("## Turnos", md.stdout)
        result = self._correr_metricas("--desde", "2026-12-14", "--hasta", "2026-12-14", "--json")
        res = json.loads(result.stdout)
        self.assertEqual(res["intents"][0]["runs"], 1)
        self.assertIn("frios", res["turnos"])
        self.assertNotIn("TEXTO-SENSIBLE", result.stdout)


class FormatoVerificacionTest(unittest.TestCase):
    def test_cociente_con_costo_parcial_lo_dice_y_cada_revisor_muestra_el_suyo(self):
        import importlib.machinery
        import importlib.util

        loader = importlib.machinery.SourceFileLoader("metricas_fmt_test", str(METRICAS_PATH))
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("metricas_fmt_test", loader))
        loader.exec_module(mod)
        tokens = {"entrada_nueva": 1, "cache_leida": 0, "salida": 1}
        revisor = {"nombre": "a", "clave": "dispatch:ctx_1", "modelo": None, "effort": None, "hallazgos": 2,
                   "confirmados": 1, "unicos": None, "tokens": tokens, "costo_usd": 2.0, "cociente": 0.5,
                   "cociente_parcial": False}
        fila = {"paso": "concilio", "revisiones": 1, "hallazgos": 2, "confirmados": {"critico": 1, "importante": 0, "menor": 0},
                "total_confirmados": 1, "unicos": None, "sin_comparacion": 1, "escapes": 0, "sin_datos_motivo": None,
                "tokens": tokens, "costo_usd": 2.0, "costo_rotulo": "lista", "costo_parcial": True,
                "sin_tarifa_modelos": [], "cociente": 0.5, "cociente_parcial": True, "revisores": [revisor]}
        self.assertIn("confirmados por dólar: 0.50 (parcial)", mod._fmt_fila_verificacion(fila))
        completo = {**fila, "costo_parcial": False, "cociente_parcial": False}
        self.assertIn("confirmados por dólar: 0.50", mod._fmt_fila_verificacion(completo))
        self.assertNotIn("(parcial)", mod._fmt_fila_verificacion(completo).split("por dólar")[1])
        detalle = "\n".join(mod._lineas_verificacion([fila], "###", detalle=True))
        self.assertIn("confirmados por dólar: 0.50", detalle.split("`a`")[1])


class PilotoMetricasTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.fix_dir = self.base / "orca_fix"
        self.fix_dir.mkdir()
        self.bin_dir = self.base / "bin"
        self.bin_dir.mkdir()
        self.otel_dir = self.base / "otel"
        self.otel_dir.mkdir()
        self.control_dir = self.base / "control"
        self.control_dir.mkdir()
        orca = self.bin_dir / "orca"
        orca.write_text(FAKE_ORCA, encoding="utf-8")
        orca.chmod(0o755)
        self.inbox = []
        self._save_inbox()
        self.env = dict(
            os.environ,
            PATH=f"{self.bin_dir}:{os.environ['PATH']}",
            FIXTURE_ORCA_DIR=str(self.fix_dir),
            FIXTURE_REPO=str(self.base),
            SUPERVISAR_OTEL_DIR=str(self.otel_dir),
            SUPERVISAR_CONTROL_DIR=str(self.control_dir),
        )
        self.env.pop("SUPERVISAR_AHORA", None)

    def _save_inbox(self):
        (self.fix_dir / "inbox.json").write_text(
            json.dumps({"id": "fix-inbox", "ok": True, "result": {"messages": self.inbox}}),
            encoding="utf-8",
        )

    def _init_repo(self, name, sup_run, *, nivel_events=None):
        import hashlib
        repo = self.base / name
        repo.mkdir()
        subprocess.run(["git", "-C", str(repo), "init", "-q", "-b", "main"], check=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.name", "Fixture"], check=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.email", "fix@example.test"], check=True)
        (repo / "README.md").write_text("base\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "README.md"], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "init"], check=True)
        sup_dir = repo / ".git" / "supervisar"
        sup_dir.mkdir(parents=True, exist_ok=True)
        (sup_dir / "run").write_text(f"{sup_run}\n", encoding="utf-8")
        if nivel_events is not None:
            key = hashlib.sha256(os.fsencode((repo / ".git").resolve())).hexdigest()
            ctrl_dir = self.control_dir / "repos" / key
            ctrl_dir.mkdir(parents=True, exist_ok=True)
            (ctrl_dir / "niveles.jsonl").write_text(
                "".join(json.dumps(e) + "\n" for e in nivel_events), encoding="utf-8"
            )
        return repo

    def _run_piloto(self, *args, cwd=None, ahora=None):
        env = dict(self.env)
        if ahora:
            env["SUPERVISAR_AHORA"] = ahora
        return subprocess.run(
            [sys.executable, str(METRICAS_PATH), "--piloto", *args],
            cwd=cwd or self.base,
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )

    def test_piloto_sin_datos_en_ninguna_medida(self):
        repo_a = self._init_repo("repo-foco", "run_sup_a")
        res = self._run_piloto("--proyecto", str(repo_a), "--json", ahora="2026-12-20T12:00:00Z")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual(data["modo"], "piloto")
        self.assertIsNone(data["piloto_inicio"])
        self.assertEqual(data["cierres"], 0)
        self.assertIsNone(data["preguntas_fuera_tanda"]["promedio"])
        self.assertTrue(data["preguntas_fuera_tanda"]["sin_datos_motivo"])
        self.assertIsNone(data["decisiones_revertidas"]["proporcion"])
        self.assertTrue(data["decisiones_revertidas"]["sin_datos_motivo"])
        self.assertIsNone(data["espera_mayor_freno_s"])
        self.assertTrue(data["espera_mayor_freno_motivo"])

        md = self._run_piloto("--proyecto", str(repo_a), ahora="2026-12-20T12:00:00Z")
        self.assertEqual(md.returncode, 0, md.stderr)
        self.assertIn("sin datos", md.stdout.casefold())

    def test_piloto_tres_repos_cierres_repetidos_archivada_y_medidas_con_datos(self):
        # Repo 1: en foco (sin segundo-plano en niveles.jsonl), aunque tenga cierres no entran al piloto
        repo_foco = self._init_repo("repo-foco", "run_sup_foco")
        # Repo 2: segundo-plano desde 2026-12-01
        repo_2 = self._init_repo(
            "repo-dos", "run_sup_2",
            nivel_events=[{"fecha": "2026-12-01T10:00:00Z", "anterior": "foco", "nuevo": "segundo-plano", "pestaña": "term_s2"}],
        )
        # Repo 3: segundo-plano desde 2026-12-05
        repo_3 = self._init_repo(
            "repo-tres", "run_sup_3",
            nivel_events=[{"fecha": "2026-12-05T10:00:00Z", "anterior": "foco", "nuevo": "segundo-plano", "pestaña": "term_s3"}],
        )

        # Feature archivada en repo_2 con 2 decisiones (1 revertida de Firmó: orquestador, 1 sin revertir de Firmó: Denis)
        arch_dir = repo_2 / "intent" / "archivo" / "feat-a" / "decisiones"
        arch_dir.mkdir(parents=True)
        (repo_2 / "intent" / "archivo" / "feat-a" / "intent.md").write_text("# A\nEstado: aceptado\n", encoding="utf-8")
        (arch_dir / "1-d1.md").write_text(
            "# 1. D1\nEstado: revertida por Denis · 2026-12-10 · msg_r1 · Fecha: 2026-12-02 · Firmó: orquestador\n",
            encoding="utf-8",
        )
        (arch_dir / "2-d2.md").write_text(
            "# 2. D2\nEstado: aceptada · Fecha: 2026-12-02 · Firmó: orquestador\n",
            encoding="utf-8",
        )
        (arch_dir / "3-denis.md").write_text(
            "# 3. D3\nEstado: revertida por Denis · 2026-12-10 · msg_r2 · Fecha: 2026-12-02 · Firmó: Denis\n",
            encoding="utf-8",
        )
        (repo_2 / ".git" / "supervisar" / "firmas.jsonl").write_text(
            json.dumps({"tipo": "firma", "slug": "feat-a", "artefacto": "intent", "ruta": "intent/feat-a/intent.md", "firmante": "Denis"}) + "\n",
            encoding="utf-8",
        )

        # Feature activa cerrada en repo_3 con 4 decisiones de orquestador (0 revertidas)
        dec_3 = repo_3 / "intent" / "feat-b" / "decisiones"
        dec_3.mkdir(parents=True)
        (repo_3 / "intent" / "feat-b" / "intent.md").write_text("# B\nEstado: aceptado\n", encoding="utf-8")
        for idx in range(1, 5):
            (dec_3 / f"{idx}-d.md").write_text(
                f"# {idx}. D\nEstado: aceptada · Fecha: 2026-12-06 · Firmó: orquestador\n",
                encoding="utf-8",
            )
        (repo_3 / ".git" / "supervisar" / "firmas.jsonl").write_text(
            json.dumps({"tipo": "firma", "slug": "feat-b", "artefacto": "intent", "ruta": "intent/feat-b/intent.md", "firmante": "Denis"}) + "\n",
            encoding="utf-8",
        )

        # Feature en repo_foco (no delegada, no entra)
        self.inbox = [
            _msg("m_foco_a", "alta: intent/x/intent.md", f"proyecto: {repo_foco} · rama: feat/x · run: run_foco",
                 from_handle="term_f1", to_handle="run:run_sup_foco", created_at="2026-12-02T10:00:00Z", run_id="run_foco"),
            _msg("m_foco_c", "cierre: intent/x/intent.md", "resultado: terminado · " + "a" * 40,
                 from_handle="term_f1", to_handle="run:run_sup_foco", created_at="2026-12-03T10:00:00Z", run_id="run_foco"),

            # repo_2 feat-a: 1 pregunta en tanda, 2 fuera de tanda, 1 freno (espera 300s), Y cierre repetido!
            _msg("m_2_alta", "alta: intent/feat-a/intent.md", f"proyecto: {repo_2} · rama: feat/a · run: run_2a",
                 from_handle="term_2a", to_handle="run:run_sup_2", created_at="2026-12-02T10:00:00Z", run_id="run_2a"),
            _msg("m_2_tanda", "pregunta: ¿En tanda?",
                 "opciones: a) si (recomendada) · b) no · tanda: feat-a@1234567890ab 1/1 · contexto: intent/feat-a/intent.md",
                 from_handle="term_2a", to_handle="run:run_sup_2", created_at="2026-12-02T10:05:00Z", run_id="run_2a"),
            _msg("m_2_ft1", "pregunta: ¿Duda tardía 1?",
                 "opciones: a) x · b) y · contexto: app.py",
                 from_handle="term_2a", to_handle="run:run_sup_2", created_at="2026-12-02T10:10:00Z", run_id="run_2a"),
            _msg("m_2_ft2", "pregunta: ¿Duda tardía 2?",
                 "opciones: a) x · b) y · contexto: app.py",
                 from_handle="term_2a", to_handle="run:run_sup_2", created_at="2026-12-02T10:15:00Z", run_id="run_2a"),
            _msg("m_2_freno", "pregunta: freno: integrar main",
                 "opciones: a) Autorizar · b) Rechazar · permiso: {}",
                 from_handle="term_2a", to_handle="run:run_sup_2", created_at="2026-12-02T10:20:00Z", run_id="run_2a"),
            _msg("m_2_freno_r", "Re: pregunta", "a",
                 from_handle="term_sup_2", to_handle="term_2a", created_at="2026-12-02T10:25:00Z",
                 thread_id="m_2_freno", run_id="run_2a"),
            _msg("m_2_cierre1", "cierre: intent/feat-a/intent.md", "resultado: terminado · " + "b" * 40,
                 from_handle="term_2a", to_handle="run:run_sup_2", created_at="2026-12-02T11:00:00Z", run_id="run_2a"),
            _msg("m_2_cierre2", "cierre: intent/feat-a/intent.md", "resultado: terminado · " + "b" * 40,
                 from_handle="term_2a", to_handle="run:run_sup_2", created_at="2026-12-02T11:05:00Z", run_id="run_2a"),

            # repo_3 feat-b: 0 fuera de tanda, 1 freno (espera 900s)
            _msg("m_3_alta", "alta: intent/feat-b/intent.md", f"proyecto: {repo_3} · rama: feat/b · run: run_3b",
                 from_handle="term_3b", to_handle="run:run_sup_3", created_at="2026-12-06T10:00:00Z", run_id="run_3b"),
            _msg("m_3_freno", "pregunta: freno: publicar origin/main",
                 "opciones: a) Autorizar · b) Rechazar · permiso: {}",
                 from_handle="term_3b", to_handle="run:run_sup_3", created_at="2026-12-06T10:10:00Z", run_id="run_3b"),
            _msg("m_3_freno_r", "Re: pregunta", "a",
                 from_handle="term_sup_3", to_handle="term_3b", created_at="2026-12-06T10:25:00Z",
                 thread_id="m_3_freno", run_id="run_3b"),
            _msg("m_3_cierre", "cierre: intent/feat-b/intent.md", "resultado: terminado · " + "c" * 40,
                 from_handle="term_3b", to_handle="run:run_sup_3", created_at="2026-12-06T11:00:00Z", run_id="run_3b"),
        ]
        self._save_inbox()
        (repo_2 / ".git" / "supervisar" / "respuestas.jsonl").write_text(
            json.dumps({"reply_id": "m_2_freno_r", "canal": "supervisor"}) + "\n", encoding="utf-8"
        )
        (repo_3 / ".git" / "supervisar" / "respuestas.jsonl").write_text(
            json.dumps({"reply_id": "m_3_freno_r", "canal": "panel"}) + "\n", encoding="utf-8"
        )
        for rid in ("run_foco", "run_2a", "run_3b"):
            (self.fix_dir / f"worker-list-{rid}.json").write_text(
                json.dumps({"id": "w", "ok": True, "result": {"workers": [], "page": {"limit": 100, "total": 0, "hasMore": False, "nextCursor": None}}}),
                encoding="utf-8",
            )

        res = self._run_piloto(
            "--proyecto", str(repo_foco),
            "--proyecto", str(repo_2),
            "--proyecto", str(repo_3),
            "--json",
            ahora="2026-12-16T10:00:00Z",
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        # Cierres repetidos de feat-a cuentan una sola vez -> 2 features cerradas (feat-a y feat-b)
        self.assertEqual(data["cierres"], 2)
        self.assertEqual(data["piloto_inicio"], "2026-12-01T10:00:00Z")
        self.assertTrue(data["cumple_umbral"])  # >= 14 días (15 días)
        # Preguntas fuera de tanda: feat-a tiene 2 (tanda y freno aparte), feat-b tiene 0 -> total 2, max 2, promedio 1.0
        self.assertEqual(data["preguntas_fuera_tanda"]["total"], 2)
        self.assertEqual(data["preguntas_fuera_tanda"]["maximo"], 2)
        self.assertEqual(data["preguntas_fuera_tanda"]["promedio"], 1.0)
        # Decisiones revertidas sobre las que dicen Firmó: orquestador: 1 de 6 (2 en feat-a + 4 en feat-b; Firmó: Denis excluida)
        self.assertEqual(data["decisiones_revertidas"]["revertidas"], 1)
        self.assertEqual(data["decisiones_revertidas"]["total_orquestador"], 6)
        self.assertAlmostEqual(data["decisiones_revertidas"]["proporcion"], 1 / 6)
        # Espera mayor de un freno: 900s (15 min)
        self.assertEqual(data["espera_mayor_freno_s"], 900.0)

    def test_piloto_medidas_parciales_sin_frenos_ni_decisiones_orquestador(self):
        repo = self._init_repo(
            "repo-parcial", "run_sup_p",
            nivel_events=[{"fecha": "2026-12-10T10:00:00Z", "anterior": "foco", "nuevo": "segundo-plano", "pestaña": "term_sp"}],
        )
        feat = repo / "intent" / "feat-p"
        feat.mkdir(parents=True)
        (feat / "intent.md").write_text("# P\nEstado: aceptado\n", encoding="utf-8")
        (repo / ".git" / "supervisar" / "firmas.jsonl").write_text(
            json.dumps({"tipo": "firma", "slug": "feat-p", "artefacto": "intent", "ruta": "intent/feat-p/intent.md", "firmante": "Denis"}) + "\n",
            encoding="utf-8",
        )
        self.inbox = [
            _msg("m_p_a", "alta: intent/feat-p/intent.md", f"proyecto: {repo} · rama: feat/p · run: run_p",
                 from_handle="term_p", to_handle="run:run_sup_p", created_at="2026-12-11T10:00:00Z", run_id="run_p"),
            _msg("m_p_c", "cierre: intent/feat-p/intent.md", "resultado: terminado · " + "d" * 40,
                 from_handle="term_p", to_handle="run:run_sup_p", created_at="2026-12-11T11:00:00Z", run_id="run_p"),
        ]
        self._save_inbox()
        (self.fix_dir / "worker-list-run_p.json").write_text(
            json.dumps({"id": "w", "ok": True, "result": {"workers": [], "page": {"limit": 100, "total": 0, "hasMore": False, "nextCursor": None}}}),
            encoding="utf-8",
        )
        res = self._run_piloto("--proyecto", str(repo), "--json", ahora="2026-12-12T10:00:00Z")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual(data["cierres"], 1)
        self.assertFalse(data["cumple_umbral"])
        self.assertEqual(data["preguntas_fuera_tanda"]["total"], 0)
        self.assertIsNone(data["decisiones_revertidas"]["proporcion"])
        self.assertIn("orquestador", data["decisiones_revertidas"]["sin_datos_motivo"])
        self.assertIsNone(data["espera_mayor_freno_s"])
        self.assertIn("freno", data["espera_mayor_freno_motivo"])

        # Sin --piloto, --proyecto falla
        bad = subprocess.run(
            [sys.executable, str(METRICAS_PATH), "--proyecto", str(repo)],
            cwd=repo, env=self.env, capture_output=True, text=True,
        )
        self.assertEqual(bad.returncode, 1)

    def test_piloto_regresiones_sin_datos_nombran_el_proyecto_y_quedan_parciales(self):
        repos = {}
        for nombre in ("sin-reflog", "sin-firmas"):
            repo = repos[nombre] = self._init_repo(
                nombre, f"run_{nombre}",
                nivel_events=[{"fecha": "2026-12-10T10:00:00Z", "anterior": "foco",
                               "nuevo": "segundo-plano", "pestaña": "term_s"}],
            )
            subprocess.run(["git", "-C", str(repo), "symbolic-ref", "refs/remotes/origin/HEAD",
                            "refs/remotes/origin/main"], check=True)
        (repos["sin-reflog"] / ".git" / "logs" / "refs" / "heads" / "main").unlink()
        (repos["sin-firmas"] / ".git" / "supervisar" / "firmas.jsonl").write_bytes(b"\xff\n")
        args = [arg for repo in repos.values() for arg in ("--proyecto", str(repo))]

        res = self._run_piloto(*args, ahora="2026-12-12T10:00:00Z")
        self.assertEqual(res.returncode, 0, res.stderr)
        seccion = res.stdout.split("## Regresiones", 1)[1]
        sin_reflog, sin_firmas = seccion.split("### `sin-firmas`")
        self.assertIn("sin reflog de `main`", sin_reflog)
        self.assertIn("no se pudo leer firmas.jsonl", sin_firmas)
        self.assertNotIn("de features delegadas: 0", sin_firmas)
        evento = json.loads(res.stderr.strip().splitlines()[-1])
        self.assertEqual((evento["outcome"], evento["code"]), ("degraded", "partial_data"))
        self.assertEqual(evento["regresiones_sin_datos"], ["sin-reflog", "sin-firmas"])

    def test_piloto_regresiones_y_sus_preguntas_van_aparte_de_las_medidas(self):
        repo = self._init_repo(
            "repo-reg", "run_sup_r",
            nivel_events=[{"fecha": "2026-12-10T10:00:00Z", "anterior": "foco", "nuevo": "segundo-plano", "pestaña": "term_sr"}],
        )

        def git(*args):
            return subprocess.run(["git", "-C", str(repo), *args], check=True,
                                  capture_output=True, text=True).stdout.strip()

        git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        git("switch", "-q", "-c", "feat/p")
        git("commit", "-q", "--allow-empty", "-m", "causa")
        causa = git("rev-parse", "HEAD")
        git("switch", "-q", "main")
        git("merge", "-q", "--no-ff", "feat/p")
        git("commit", "-q", "--allow-empty", "-m", "arreglo", "-m", f"Fixes: {causa}")
        (repo / ".git" / "supervisar" / "firmas.jsonl").write_text(
            json.dumps({"tipo": "firma", "ruta": "intent/feat-p/intent.md"}) + "\n", encoding="utf-8")

        def pregunta(msg_id, asunto, minuto):
            return _msg(msg_id, f"pregunta: {asunto}", "opciones: a) x · b) y",
                        from_handle="term_p", to_handle="run:run_sup_r",
                        created_at=f"2026-12-11T10:{minuto}:00Z", run_id="run_p")

        self.inbox = [
            _msg("m_a", "alta: intent/feat-p/intent.md", f"proyecto: {repo} · rama: feat/p · run: run_p",
                 from_handle="term_p", to_handle="run:run_sup_r", created_at="2026-12-10T11:00:00Z", run_id="run_p"),
            pregunta("msg_comun", "¿Duda común?", "05"),
            pregunta("msg_imp", "regresión importante: feat-p · no abre", "10"),
            pregunta("msg_crit", "regresión crítica: feat-p · pierde datos · reemplaza a msg_imp", "15"),
            pregunta("msg_otra", "Regresion Importante: otra · no carga", "20"),
            _msg("m_c", "cierre: intent/feat-p/intent.md", "resultado: terminado · " + "d" * 40,
                 from_handle="term_p", to_handle="run:run_sup_r", created_at="2026-12-11T11:00:00Z", run_id="run_p"),
        ]
        self._save_inbox()
        (self.fix_dir / "worker-list-run_p.json").write_text(
            json.dumps({"id": "w", "ok": True, "result": {"workers": [], "page": {"limit": 100, "total": 0, "hasMore": False, "nextCursor": None}}}),
            encoding="utf-8",
        )

        res = self._run_piloto("--proyecto", str(repo), "--json", ahora="2026-12-12T10:00:00Z")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual(data["preguntas_fuera_tanda"]["total"], 1)
        self.assertEqual(data["cierres"], 1)
        [proyecto] = data["regresiones"]
        self.assertEqual((proyecto["total"], proyecto["delegadas"]), (1, 1))
        self.assertEqual(proyecto["por_feature"], {"intent/feat-p/intent.md": 1})
        self.assertEqual(proyecto["preguntas"], [
            {"slug": "feat-p", "critica": 1, "importante": 0},
            {"slug": "otra", "critica": 0, "importante": 1},
        ])

        md = self._run_piloto("--proyecto", str(repo), ahora="2026-12-12T10:00:00Z").stdout
        medidas_md, seccion = md.split("## Regresiones", 1)
        self.assertNotIn(causa[:7], medidas_md)
        self.assertIn(f"causa `{causa[:7]}`", seccion)
        self.assertIn("`intent/feat-p/intent.md` (delegada)", seccion)
        self.assertIn("`feat-p` (crítica: 1, importante: 0)", seccion)

    def test_piloto_un_reflog_roto_no_tira_las_medidas_ni_el_otro_proyecto(self):
        repos = {}
        for nombre in ("repo-sano", "repo-roto"):
            repo = repos[nombre] = self._init_repo(
                nombre, f"run_sup_{nombre[5:]}",
                nivel_events=[{"fecha": "2026-12-10T10:00:00Z", "anterior": "foco",
                               "nuevo": "segundo-plano", "pestaña": "term_s"}],
            )
            git = ["git", "-C", str(repo)]
            subprocess.run([*git, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main"], check=True)
            causa = subprocess.run([*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
            subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "arreglo", "-m", f"Fixes: {causa}"], check=True)
        with (repos["repo-roto"] / ".git" / "logs" / "refs" / "heads" / "main").open("a") as reflog:
            reflog.write("basura\n")
        args = [arg for repo in repos.values() for arg in ("--proyecto", str(repo))]

        res = self._run_piloto(*args, "--json", ahora="2026-12-12T10:00:00Z")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual([p["nombre"] for p in data["proyectos"]], ["repo-sano", "repo-roto"])
        sano, roto = data["regresiones"]
        self.assertEqual((sano["total"], sano["motivo"]), (1, None))
        self.assertIn("no se pudo contar", roto["motivo"])
        evento = json.loads(res.stderr.strip().splitlines()[-1])
        self.assertEqual((evento["outcome"], evento["regresiones"]), ("degraded", 1))
        self.assertEqual(evento["regresiones_fallidas"],
                         [{"proyecto": "repo-roto", "operation": "leer reflog", "code": "reflog_invalido"}])

        md = self._run_piloto(*args, ahora="2026-12-12T10:00:00Z")
        self.assertEqual(md.returncode, 0, md.stderr)
        self.assertIn("Sin datos: no se pudo contar", md.stdout.split("### `repo-roto`", 1)[1])

    def test_piloto_cierre_firmado_sin_alta_en_inbox_informa_faltante_nunca_cero_ni_meta_cumplida(self):
        repo = self._init_repo(
            "repo-sin-alta", "run_sup_sa",
            nivel_events=[{"fecha": "2026-12-10T10:00:00Z", "anterior": "foco", "nuevo": "segundo-plano", "pestaña": "term_sa"}],
        )
        feat = repo / "intent" / "feat-sa"
        feat.mkdir(parents=True)
        (feat / "intent.md").write_text("# SA\nEstado: aceptado\n", encoding="utf-8")
        (repo / ".git" / "supervisar" / "firmas.jsonl").write_text(
            json.dumps({"tipo": "firma", "slug": "feat-sa", "artefacto": "intent", "ruta": "intent/feat-sa/intent.md", "firmante": "Denis"}) + "\n",
            encoding="utf-8",
        )
        self.inbox = [
            _msg("m_sa_c", "cierre: intent/feat-sa/intent.md", "resultado: terminado · " + "e" * 40,
                 from_handle="term_sa_o", to_handle="run:run_sup_sa", created_at="2026-12-11T11:00:00Z", run_id="run_sa"),
        ]
        self._save_inbox()

        res = self._run_piloto("--proyecto", str(repo), "--json", ahora="2026-12-12T10:00:00Z")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual(data["cierres"], 1)
        f = data["features"][0]
        self.assertEqual(f["runs"], [])
        self.assertIsNone(f["fuera_de_tanda"])
        self.assertIsNone(f["en_tanda"])
        self.assertIsNone(f["frenos_cantidad"])
        self.assertTrue(f.get("preguntas_sin_datos_motivo"))

        pft = data["preguntas_fuera_tanda"]
        self.assertIsNone(pft["total"])
        self.assertIsNone(pft["promedio"])
        self.assertIsNone(pft["maximo"])
        self.assertIsNone(pft["cumple_meta"])
        self.assertTrue(pft["sin_datos_motivo"])

        self.assertIsNone(data["espera_mayor_freno_s"])
        self.assertIn("alta", data["espera_mayor_freno_motivo"])

        md = self._run_piloto("--proyecto", str(repo), ahora="2026-12-12T10:00:00Z")
        self.assertEqual(md.returncode, 0, md.stderr)
        self.assertIn("sin datos", md.stdout.casefold())
        self.assertNotIn("cumple (<=", md.stdout.casefold())

        # Mixto: otra feature sí tiene alta y 1 pregunta fuera de tanda, pero la de sin alta sigue faltante -> parcial y sin meta cumplida
        feat2 = repo / "intent" / "feat-con-alta"
        feat2.mkdir(parents=True)
        (feat2 / "intent.md").write_text("# CA\nEstado: aceptado\n", encoding="utf-8")
        (repo / ".git" / "supervisar" / "firmas.jsonl").write_text(
            json.dumps({"tipo": "firma", "slug": "feat-sa", "artefacto": "intent", "ruta": "intent/feat-sa/intent.md", "firmante": "Denis"}) + "\n"
            + json.dumps({"tipo": "firma", "slug": "feat-con-alta", "artefacto": "intent", "ruta": "intent/feat-con-alta/intent.md", "firmante": "Denis"}) + "\n",
            encoding="utf-8",
        )
        self.inbox.extend([
            _msg("m_ca_a", "alta: intent/feat-con-alta/intent.md", f"proyecto: {repo} · rama: feat/ca · run: run_ca",
                 from_handle="term_ca", to_handle="run:run_sup_sa", created_at="2026-12-11T12:00:00Z", run_id="run_ca"),
            _msg("m_ca_q", "pregunta: ¿Duda?", "opciones: a) x · b) y · contexto: app.py",
                 from_handle="term_ca", to_handle="run:run_sup_sa", created_at="2026-12-11T12:05:00Z", run_id="run_ca"),
            _msg("m_ca_c", "cierre: intent/feat-con-alta/intent.md", "resultado: terminado · " + "f" * 40,
                 from_handle="term_ca", to_handle="run:run_sup_sa", created_at="2026-12-11T13:00:00Z", run_id="run_ca"),
        ])
        self._save_inbox()
        (self.fix_dir / "worker-list-run_ca.json").write_text(
            json.dumps({"id": "w", "ok": True, "result": {"workers": [], "page": {"limit": 100, "total": 0, "hasMore": False, "nextCursor": None}}}),
            encoding="utf-8",
        )
        res_mix = self._run_piloto("--proyecto", str(repo), "--json", ahora="2026-12-12T10:00:00Z")
        self.assertEqual(res_mix.returncode, 0, res_mix.stderr)
        mix = json.loads(res_mix.stdout)
        self.assertTrue(mix["preguntas_fuera_tanda"].get("parcial"))
        self.assertIsNone(mix["preguntas_fuera_tanda"]["cumple_meta"])
        md_mix = self._run_piloto("--proyecto", str(repo), ahora="2026-12-12T10:00:00Z")
        self.assertEqual(md_mix.returncode, 0, md_mix.stderr)
        self.assertNotIn("no cumple (> 3)", md_mix.stdout.casefold())
        self.assertNotIn("cumple (<= 3)", md_mix.stdout.casefold())

    def test_piloto_lee_niveles_de_carpeta_control_e_ignora_ruta_vieja(self):
        repo = self._init_repo(
            "repo-ctrl", "run_sup_ctrl",
            nivel_events=[{"fecha": "2026-12-03T10:00:00Z", "anterior": "foco", "nuevo": "segundo-plano", "pestaña": "term_sc"}],
        )
        # Archivo en la ruta vieja no debe leerse ni pisar el inicio real.
        (repo / ".git" / "supervisar" / "niveles.jsonl").write_text(
            json.dumps({"fecha": "2026-12-01T10:00:00Z", "anterior": "foco", "nuevo": "segundo-plano", "pestaña": "term_old"}) + "\n",
            encoding="utf-8",
        )
        res = self._run_piloto("--proyecto", str(repo), "--json", ahora="2026-12-12T10:00:00Z")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual(data["piloto_inicio"], "2026-12-03T10:00:00Z")


if __name__ == "__main__":
    unittest.main()
