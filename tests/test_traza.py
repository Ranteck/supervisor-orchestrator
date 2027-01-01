import base64
from datetime import datetime, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

TESTS = Path(__file__).resolve().parent
FIXTURES = TESTS / "fixtures"
SCRIPTS_DIR = TESTS.parent / "skills" / "supervisar" / "scripts"
TRAZA_PATH = SCRIPTS_DIR / "traza"
COLECTOR_PATH = SCRIPTS_DIR / "colector"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import genai  # noqa: E402
import medidas  # noqa: E402


def _cargar_traza():
    loader = importlib.machinery.SourceFileLoader("traza_mod", str(TRAZA_PATH))
    spec = importlib.util.spec_from_loader("traza_mod", loader)
    modulo = importlib.util.module_from_spec(spec)
    loader.exec_module(modulo)
    return modulo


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
elif cmd == "orchestration-worker-show":
    did = args[args.index("--dispatch") + 1]
    path = fix_dir / f"{did}.json"
    dispatch = json.loads(path.read_text()) if path.exists() else {}
    if "error_code" in dispatch:
        print(json.dumps({"id": "show", "ok": False, "error": {"code": dispatch["error_code"]}}))
        sys.exit(1)
    text = json.dumps({"id": "show", "ok": True, "result": {"dispatch": dispatch}})
elif cmd == "terminal-list":
    text = (fix_dir / "terminal-list.json").read_text(encoding="utf-8")
elif cmd == "worktree-ps":
    text = json.dumps({"id": "wp", "ok": True, "result": {"worktrees": []}})
elif cmd == "terminal-read":
    print(json.dumps({"id": "tr", "ok": False, "error": {"code": "not_supported"}}))
    sys.exit(1)
else:
    print(json.dumps({"id": "fix", "ok": False, "error": {"code": "unknown_command"}}))
    sys.exit(1)

print(text.replace("$REPO", repo))
"""


class TrazaTest(unittest.TestCase):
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

        # Fases del intent demo en feat/demo.
        demo_dir = self.worktree / "intent/demo"
        demo_dir.mkdir(parents=True)
        (demo_dir / "intent.md").write_text("# Intención\nEstado: borrador\n", encoding="utf-8")
        self._git(self.worktree, "add", "intent/demo/intent.md")
        self._git(self.worktree, "commit", "-qm", "draft intent", date="2026-12-14T09:55:00Z")

        (demo_dir / "intent.md").write_text("# Intención\nAutor: Denis · Estado: aceptado · Fecha: 2026-12-14\n", encoding="utf-8")
        self._git(self.worktree, "add", "intent/demo/intent.md")
        self._git(self.worktree, "commit", "-qm", "accept intent", date="2026-12-14T10:00:30Z")

        (demo_dir / "spec.md").write_text("# Spec\nEstado: aceptado\n", encoding="utf-8")
        self._git(self.worktree, "add", "intent/demo/spec.md")
        self._git(self.worktree, "commit", "-qm", "accept spec", date="2026-12-14T10:03:15Z")

        (demo_dir / "plan.md").write_text("# Plan\nEstado: aceptado\n", encoding="utf-8")
        self._git(self.worktree, "add", "intent/demo/plan.md")
        self._git(self.worktree, "commit", "-qm", "accept plan", date="2026-12-14T10:04:30Z")

        sup_dir = self.repo / ".git/supervisar"
        sup_dir.mkdir(parents=True)
        (sup_dir / "run").write_text("run_sup\n", encoding="utf-8")
        (sup_dir / "terminal").write_text("term_sup\n", encoding="utf-8")

        self.fix_dir = self.base / "orca_fixtures"
        shutil.copytree(FIXTURES, self.fix_dir)

        (self.fix_dir / "ctx_w1.json").write_text(json.dumps({
            "dispatchedAt": "2026-12-14T10:05:00Z", "completedAt": "2026-12-14T10:07:00Z",
        }))
        self.otel_dir = self.base / "otel"
        self.otel_dir.mkdir()
        jsonl_src = (FIXTURES / "2026-12-14.jsonl").read_text(encoding="utf-8")
        (self.otel_dir / "2026-12-14.jsonl").write_text(
            jsonl_src.replace("$REPO", str(self.repo)),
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
        )

    def _git(self, cwd, *args, date=None):
        env = dict(os.environ)
        if date:
            env["GIT_AUTHOR_DATE"] = date
            env["GIT_COMMITTER_DATE"] = date
        subprocess.run(["git", "-C", str(cwd), *args], env=env, check=True, capture_output=True, text=True)

    def _correr_traza(self, *args, cwd=None, extra_env=None):
        env = dict(self.env)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            [sys.executable, str(TRAZA_PATH), *args],
            cwd=cwd or self.repo,
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )

    def _modelo(self, ahora=None):
        traza = _cargar_traza()
        with patch.dict(os.environ, self.env), \
             patch.object(traza, "_resolver_repo", return_value=(self.repo, self.repo, "run_sup", "term_sup")):
            modelo = traza._construir_modelo_traza("demo", ahora) if ahora else traza._construir_modelo_traza("demo")
        return traza, modelo

    def _mensajes(self, editar):
        ruta = self.fix_dir / "inbox.json"
        datos = json.loads(ruta.read_text())
        editar(datos["result"]["messages"])
        ruta.write_text(json.dumps(datos))

    def _fechas(self, dispatch, desde, hasta):
        (self.fix_dir / f"{dispatch}.json").write_text(json.dumps({
            "dispatchedAt": f"2026-12-14T{desde}Z", "completedAt": f"2026-12-14T{hasta}Z",
        }))

    def _aviso(self, **campos):
        self._mensajes(lambda ms: ms.append(dict(ms[3], id="aviso", thread_id=None, subject="aviso", **campos)))

    def _evento_suelto(self, handle, hora):
        (self.otel_dir / "2026-12-14.jsonl").write_text(json.dumps({
            "recibido": hora, "senal": "logs", "servicio": "codex_cli_rs", "nombre": "codex.sse_event",
            "recurso": {"orca.terminal.handle": handle}, "inicio": hora, "fin": None,
            "atributos": {"model": "gpt-6.2-sol", "input_token_count": 10, "output_token_count": 5},
        }) + "\n")

    def _agregar_intento_anterior(self):
        ruta = self.fix_dir / "worker-list-run_demo.json"
        datos = json.loads(ruta.read_text())
        workers = datos["result"]["workers"]
        workers.append(dict(workers[0], dispatchId="anterior", agentTerminalHandle="term_ant",
                            dispatchStatus="failed", workerState="stopped", projection={"outcome": "stopped"}))
        datos["result"]["page"]["total"] = 2
        ruta.write_text(json.dumps(datos))
        (self.fix_dir / "anterior.json").write_text(json.dumps({
            "dispatchedAt": "2026-12-14T10:05:00Z", "completedAt": "2026-12-14T10:05:05Z",
        }))

    def test_archivar_el_intent_no_retira_sus_fases(self):
        self._git(self.repo, "config", "diff.renames", "false")
        (self.worktree / "intent/archivo").mkdir()
        self._git(self.worktree, "mv", "intent/demo", "intent/archivo/demo")
        self._git(self.worktree, "commit", "-qm", "archive", date="2026-12-14T10:06:00Z")
        _, m = self._modelo()
        self.assertEqual([f["estado"] for f in m["fases"]], ["aceptada"] * 4)

    def test_plan_movido_fuera_recreado_y_reaceptado_usa_ultima_aceptacion(self):
        destino = self.worktree / "archivo-externo"
        destino.mkdir()
        self._git(self.worktree, "mv", "intent/demo/plan.md", "archivo-externo/plan.md")
        self._git(self.worktree, "commit", "-qm", "move plan out", date="2026-12-14T10:05:00Z")
        plan = self.worktree / "intent/demo/plan.md"
        plan.write_text("# Plan nuevo\nEstado: borrador\n", encoding="utf-8")
        self._git(self.worktree, "add", "intent/demo/plan.md")
        self._git(self.worktree, "commit", "-qm", "redraft plan", date="2026-12-14T10:06:00Z")
        plan.write_text("# Plan nuevo\nEstado: aceptado\n", encoding="utf-8")
        self._git(self.worktree, "add", "intent/demo/plan.md")
        self._git(self.worktree, "commit", "-qm", "reaccept plan", date="2026-12-14T10:07:00Z")
        sha = subprocess.check_output(
            ["git", "-C", str(self.worktree), "rev-parse", "HEAD"], text=True
        ).strip()
        _, m = self._modelo()
        self.assertEqual(m["fases"][2]["estado"], "aceptada")
        self.assertEqual(m["fases"][2]["fecha"], datetime(2026, 12, 14, 10, 7, 0, tzinfo=timezone.utc))
        self.assertEqual(m["fases"][2]["commit"], sha)

    def test_plan_movido_fuera_sin_reaceptar_no_queda_aceptado(self):
        destino = self.worktree / "archivo-externo"
        destino.mkdir()
        self._git(self.worktree, "mv", "intent/demo/plan.md", "archivo-externo/plan.md")
        self._git(self.worktree, "commit", "-qm", "move plan out", date="2026-12-14T10:05:00Z")
        plan = self.worktree / "intent/demo/plan.md"
        plan.write_text("# Plan nuevo\nEstado: borrador\n", encoding="utf-8")
        self._git(self.worktree, "add", "intent/demo/plan.md")
        self._git(self.worktree, "commit", "-qm", "redraft plan", date="2026-12-14T10:06:00Z")
        self._mensajes(lambda ms: ms.pop(0))
        _, m = self._modelo(datetime(2026, 12, 14, 10, 10, tzinfo=timezone.utc))
        self.assertNotEqual(m["fases"][2]["estado"], "aceptada")
        self.assertIsNone(m["fases"][2]["fecha"])
        self.assertEqual(m["fase_actual"], "plan")

    def test_archivar_conserva_fecha_original_con_diff_renames_true_y_false(self):
        fechas_esperadas = [
            datetime(2026, 12, 14, 10, 0, 30, tzinfo=timezone.utc),
            datetime(2026, 12, 14, 10, 3, 15, tzinfo=timezone.utc),
            datetime(2026, 12, 14, 10, 4, 30, tzinfo=timezone.utc),
        ]
        (self.worktree / "intent/archivo").mkdir()
        self._git(self.worktree, "mv", "intent/demo", "intent/archivo/demo")
        self._git(self.worktree, "commit", "-qm", "archive", date="2026-12-14T10:06:00Z")
        for valor in ("true", "false"):
            with self.subTest(diff_renames=valor):
                self._git(self.repo, "config", "diff.renames", valor)
                _, m = self._modelo()
                self.assertEqual([f["estado"] for f in m["fases"][:3]], ["aceptada"] * 3)
                self.assertEqual([f["fecha"] for f in m["fases"][:3]], fechas_esperadas)

    def test_sin_entregar_termina_en_la_primera_senal_aunque_se_entregue_despues(self):
        self._aviso(created_at="2026-12-14T10:04:30Z", delivered_at="2026-12-14T10:05:30Z")
        _, m = self._modelo()
        self.assertEqual(next(e["retenido_s"] for e in m["esperas_mensajes"] if e["id"] == "aviso"), 20)

    def test_un_traspaso_no_corta_la_espera_de_un_worker(self):
        self._aviso(to_handle="dispatch:ctx_w1", created_at="2026-12-14T10:06:59Z",
                    delivered_at="2026-12-14T10:07:20Z")
        self._evento_suelto("term_w1", "2026-12-14T10:07:30Z")
        _, m = self._modelo()
        self.assertEqual(next(e["avisado_s"] for e in m["esperas_mensajes"] if e["id"] == "aviso"), 10)

    def test_senal_es_la_telemetria_de_un_intento_anterior_y_no_un_despacho(self):
        self._agregar_intento_anterior()
        (self.fix_dir / "ctx_w1.json").write_text(json.dumps({"dispatchedAt": "2026-12-14T10:05:20Z"}))
        self._aviso(created_at="2026-12-14T10:05:10Z", delivered_at=None)
        self._evento_suelto("term_ant", "2026-12-14T10:05:40Z")
        _, m = self._modelo()
        self.assertEqual(next(e["retenido_s"] for e in m["esperas_mensajes"] if e["id"] == "aviso"), 30)

    def test_ultimo_despacho_sin_fin_no_toma_el_fin_del_anterior(self):
        self._agregar_intento_anterior()
        (self.fix_dir / "ctx_w1.json").write_text(json.dumps({"dispatchedAt": "2026-12-14T10:06:00Z"}))
        ruta = self.fix_dir / "task-list-run_demo.json"
        datos = json.loads(ruta.read_text())
        datos["result"]["tasks"][1]["status"] = "failed"
        ruta.write_text(json.dumps(datos))
        _, m = self._modelo()
        self.assertIsNone(m["participantes"][-1]["duracion_s"])

    def test_reaceptacion_reemplaza_fecha_y_commit(self):
        ruta = self.worktree / "intent/demo/plan.md"
        for nombre, minuto in (("borrador", 5), ("aceptado", 6)):
            ruta.write_text(f"Estado: {nombre}\n")
            self._git(self.worktree, "commit", "-qam", nombre, date=f"2026-12-14T10:0{minuto}:00Z")
        _, m = self._modelo()
        self.assertEqual(m["fases"][2]["fecha"].minute, 6)
        self.assertEqual(m["fases"][2]["duracion_s"], 165)

    def test_abierto_hasta_ahora_con_pregunta_de_dos_horas(self):
        def abrir(ms):
            del ms[:-2]
        self._mensajes(abrir)
        (self.otel_dir / "2026-12-14.jsonl").write_text("")
        ahora = datetime(2026, 12, 14, 12, 1, tzinfo=timezone.utc)
        _, m = self._modelo(ahora)
        self.assertEqual(m["tiempos"]["respuesta_s"], 7200)
        self.assertEqual(m["calculado"], ahora)
        self.assertEqual(m["fase_actual"], "implementación")
        self.assertEqual(m["agentes"][0]["estado"], "en curso")
        self.assertEqual(m["duracion_s"], 7260)

    def test_cierre_posterior_al_alta_no_se_extiende_por_aviso(self):
        def aviso(ms):
            ms.insert(0, dict(ms[2], id="aviso", created_at="2026-12-14T11:08:00Z"))
        self._mensajes(aviso)
        _, m = self._modelo()
        self.assertEqual(m["fin"].hour, 10)
        self.assertEqual(m["duracion_s"], 480)
        self.assertIsNone(m["fase_actual"])
        self.assertEqual([f["duracion_s"] for f in m["fases"]], [30, 165, 75, 210])
        self.assertEqual(m["fases"][-1]["fecha"], m["fin"])

    def test_aceptacion_previa_no_alarga_la_primera_alta(self):
        def mover(ms):
            ms[-1]["created_at"] = "2026-12-14T10:01:00Z"
        self._mensajes(mover)
        _, m = self._modelo()
        self.assertEqual(m["inicio"].minute, 1)
        self.assertIsNone(m["fases"][0]["duracion_s"])
        self.assertEqual(m["fases"][0]["fecha"].second, 30)
        self.assertEqual(m["fases"][1]["duracion_s"], 135)

    def test_entregado_a_dispatch_sin_telemetria_no_inventa_reaccion(self):
        def aviso(ms):
            ms.append(dict(ms[3], id="directo", thread_id=None, subject="aviso",
                           to_handle="dispatch:ctx_w1", created_at="2026-12-14T10:04:30Z",
                           delivered_at="2026-12-14T10:04:40Z"))
        self._mensajes(aviso)
        _, m = self._modelo()
        self.assertEqual(next(e["avisado_s"] for e in m["esperas_mensajes"] if e["id"] == "directo"), 0)

    def test_spec_retirado_y_plan_pendiente(self):
        for nombre in ("plan", "spec"):
            ruta = self.worktree / f"intent/demo/{nombre}.md"
            ruta.write_text("Estado: borrador\n")
        self._git(self.worktree, "commit", "-qam", "withdraw approvals", date="2026-12-14T10:05:00Z")
        self._mensajes(lambda ms: ms.pop(0))
        _, m = self._modelo(datetime(2026, 12, 14, 10, 10, tzinfo=timezone.utc))
        self.assertEqual(m["fase_actual"], "spec")
        self.assertEqual(m["fases"][1]["duracion_s"], 570)
        self.assertEqual(m["fases"][2]["estado"], "pendiente")
        self.assertIsNone(m["fases"][2]["fecha"])
        self.assertIsNone(m["fases"][2]["duracion_s"])

    def test_pregunta_pisa_estimado_pero_no_trabajo_medido(self):
        def retrasar(ms):
            ms[3].update(created_at="2026-12-14T10:06:00Z", delivered_at="2026-12-14T10:06:00Z")
        self._mensajes(retrasar)
        _, m = self._modelo()
        self.assertEqual(m["reparto"]["pregunta_abierta"], 290)
        t = m["tiempos"]
        self.assertEqual(t["trabajando_s"] + t["respuesta_s"] + t["quieto_s"] + t["sin_causa_s"], m["duracion_s"])
        self.assertTrue(t["aproximado"])

    def test_retenido_termina_con_la_siguiente_senal_y_entregado_sin_datos_no_suma(self):
        def avisos(ms):
            ms.append(dict(ms[3], id="aviso", thread_id=None, subject="aviso",
                           created_at="2026-12-14T10:04:30Z", delivered_at=None))
            ms.append(dict(ms[3], id="entregado", thread_id=None, subject="aviso",
                           to_handle="dispatch:ctx_w1", created_at="2026-12-14T10:05:00Z",
                           delivered_at="2026-12-14T10:05:10Z"))
        self._mensajes(avisos)
        _, m = self._modelo()
        esperas = {e["id"]: e for e in m["esperas_mensajes"]}
        self.assertEqual(esperas["aviso"]["retenido_s"], 20)
        self.assertEqual(esperas["entregado"]["avisado_s"], 0)
        self.assertEqual(m["tiempos"]["quieto_s"], 110)

    def test_sesiones_consecutivas_y_ultimo_estado(self):
        def repetir(ms):
            ms.append(dict(ms[-1], id="otra", created_at="2026-12-14T10:00:20Z"))
        self._mensajes(repetir)
        _, m = self._modelo()
        self.assertEqual([(a["estado"], a["duracion_s"]) for a in m["agentes"] if a["rol"] == "orquestador"],
                         [("traspasada", 420), ("terminada", 60)])

    def test_dispatch_define_duracion_y_aceptacion_gana_al_worker_parado(self):
        ruta = self.fix_dir / "worker-list-run_demo.json"
        datos = json.loads(ruta.read_text())
        worker = datos["result"]["workers"][0]
        worker.update(workerState="stopped", dispatchStatus="failed", projection={"outcome": "stopped"})
        ruta.write_text(json.dumps(datos))
        (self.fix_dir / "ctx_w1.json").write_text(json.dumps({
            "dispatchedAt": "2026-12-14T10:05:39Z", "completedAt": "2026-12-14T10:06:39Z",
        }))
        _, m = self._modelo()
        w = next(a for a in m["agentes"] if a["rol"] == "worker")
        self.assertEqual(w["duracion_s"], 60)
        self.assertEqual((w["estado"], w["marcas"]), ("terminado", []))
        ruta = self.fix_dir / "task-list-run_demo.json"
        datos = json.loads(ruta.read_text())
        datos["result"]["tasks"][1]["status"] = "blocked"
        ruta.write_text(json.dumps(datos))
        _, m = self._modelo()
        self.assertEqual(m["agentes"][-1]["marcas"], ["sin_entregar"])
        self.assertEqual(m["marcas"]["sin_entregar"], 1)

    def test_marcas_por_tarea_con_despacho(self):
        titulos = ["arreglo sin padre", "prueba final", "revisión intent/x", "revisión intent/x",
                   "impl cancelada", "impl relanzada", "revisión intent/x"]
        tareas, workers = [], []
        for i, titulo in enumerate(titulos):
            tareas.append(dict(id=str(i), task_title=titulo, status="completed",
                               created_at=f"2026-12-14T10:0{i}:00Z", completed_at=f"2026-12-14T10:0{i}:45Z"))
            workers.append(dict(taskId=str(i), dispatchId=f"d{i}", agentTerminalHandle=f"term_{i}",
                                dispatchStatus="completed"))
            (self.fix_dir / f"d{i}.json").write_text(json.dumps({
                "dispatchedAt": f"2026-12-14T10:0{i}:10Z", "completedAt": f"2026-12-14T10:0{i}:40Z",
            }))
        tareas[1]["result"] = json.dumps({"body": "prueba final: falla · commit abc"})
        tareas[4].update(status="failed", result="cancelado")
        workers[4]["dispatchStatus"] = "stopped"
        workers.append(dict(workers[5], dispatchId="anterior", agentTerminalHandle="term_ant",
                            dispatchStatus="failed"))
        (self.fix_dir / "anterior.json").write_text(json.dumps({
            "dispatchedAt": "2026-12-14T10:04:30Z", "completedAt": "2026-12-14T10:04:50Z",
        }))
        tareas[6].update(created_at=tareas[2]["created_at"])
        (self.fix_dir / "d6.json").write_text((self.fix_dir / "d2.json").read_text())
        for tipo, filas in (("worker", workers), ("task", tareas)):
            ruta = self.fix_dir / f"{tipo}-list-run_demo.json"
            datos = json.loads(ruta.read_text())
            datos["result"][tipo + "s"] = filas
            if tipo == "worker":
                datos["result"]["page"]["total"] = len(filas)
            ruta.write_text(json.dumps(datos))
        _, m = self._modelo()
        por_titulo = [a for a in m["agentes"] if a["titulo"]]
        self.assertEqual([a["marcas"] for a in por_titulo], [
            ["repetido"], ["repetido"], [], ["repetido"], ["sin_entregar"], ["repetido"], [],
        ])
        self.assertEqual(m["marcas"], {"repetido": 4, "sin_entregar": 1})
        self.assertEqual(por_titulo[5]["duracion_s"], 70)

    def test_consultas_exigen_worktree_y_mil_tokens_incluso_en_otlp(self):
        self._metricas_codex(("term_mil", "gpt-6.2-sol", 920, 0, 80),
                             ("term_999", "gpt-6.2-sol", 919, 0, 80),
                             ("term_fuera", "gpt-6.2-sol", 3000, 0, 80),
                             ("term_sup", "gpt-6.2-sol", 6000, 0, 80))
        ruta = self.otel_dir / "2026-12-14.jsonl"
        eventos = [json.loads(linea) for linea in ruta.read_text().splitlines()]
        for ev in eventos:
            wt = self.repo if ev["recurso"]["orca.terminal.handle"] == "term_fuera" else self.worktree
            ev["recurso"]["orca.worktree.id"] = f"repo::{wt}"
        ruta.write_text("".join(json.dumps(ev) + "\n" for ev in eventos))
        traza, m = self._modelo()
        self.assertEqual([a["handle"] for a in m["participantes"] if a["rol"] == "consulta"], ["term_mil"])
        self.assertEqual(m["consumo"]["entrada"], 920)
        self.assertIsNone(m["agentes"][-1]["estado"])
        self.assertIsNone(m["agentes"][-1]["titulo"])
        spans = traza.construir_otlp_payload(m)["resourceSpans"][0]["scopeSpans"][0]["spans"]
        self.assertEqual([self._attrs_dict(s)[genai.GEN_AI_USAGE_INPUT_TOKENS] for s in spans
                          if s["name"] == genai.GEN_AI_OPERACION_CHAT], [920])

    def test_consumo_parcial_suma_solo_valores_conocidos_y_separa_cache(self):
        _, m = self._modelo()
        self.assertEqual(m["consumo"], {"entrada": 530, "cache": 400, "salida": 235,
                                        "costo_usd": 0.06, "parcial": True})
        campos = ("entrada", "cache", "salida", "costo_usd", "parcial")
        self.assertEqual([m["agentes"][-1]["consumo"][c] for c in campos], [None] * 4 + [True])
        self._metricas_codex(("term_w1", "modelo-sin-tarifa", 450, 400, 50))
        _, m = self._modelo()
        self.assertIsNone(m["consumo"]["costo_usd"])
        self.assertTrue(m["agentes"][-1]["consumo"]["parcial"])
        self.assertTrue(m["consumo"]["parcial"])
        self.assertEqual(m["consumo"]["entrada"], 50)

    def test_markdown_y_otlp_usan_tramos_del_modelo_y_omiten_pendientes_sin_commit(self):
        self._git(self.worktree, "branch", "solo-intent", "HEAD~2")
        def abrir(ms):
            ms.pop(0)
            for msg in ms:
                msg["body"] = msg["body"].replace("feat/demo", "solo-intent")
        self._mensajes(abrir)
        traza, m = self._modelo(datetime(2026, 12, 14, 10, 10, tzinfo=timezone.utc))
        md = traza.render_markdown(m)
        self.assertIn("**Consumo total", md)
        self.assertIn("$0.0600", md)
        self.assertIn("9m 30s", md)
        self.assertIn("pendiente", md)
        spans = traza.construir_otlp_payload(m)["resourceSpans"][0]["scopeSpans"][0]["spans"]
        fases = {s["name"]: s for s in spans if s["name"].startswith("fase:")}
        self.assertEqual(set(fases), {"fase:intent", "fase:spec"})
        for f in m["fases"][:2]:
            span = fases["fase:" + f["fase"]]
            self.assertEqual(span["startTimeUnixNano"], traza._nanos_str(f["inicio"]))
            self.assertEqual(span["endTimeUnixNano"], traza._nanos_str(f["fin"]))

    def test_registro_no_expone_el_nombre_del_trabajo(self):
        r = self._correr_traza("demo")
        self.assertNotIn("demo", r.stderr.replace("run_demo", ""))
        self.assertNotIn("inexistente", self._correr_traza("inexistente").stderr)

    def test_despacho_sin_inicio_y_sin_telemetria_deja_duracion_nula(self):
        (self.fix_dir / "ctx_w1.json").write_text("{}")
        _, m = self._modelo()
        self.assertIsNone(m["participantes"][-1]["inicio"])
        self.assertIsNone(m["participantes"][-1]["duracion_s"])

    def test_linea_de_tiempo_completa_traspaso_worker_pregunta_retenido_y_cobertura(self):
        res = self._correr_traza("demo")
        self.assertEqual(res.returncode, 0, res.stderr)
        out = res.stdout

        expected_trace_id = hashlib.sha256(b"orca-run:run_demo").digest()[:16].hex()
        self.assertIn(f"**Trace ID:** `{expected_trace_id}`", out)
        self.assertIn("**Intent:** `intent/demo/intent.md`", out)
        self.assertIn("**Estado:** terminado", out)

        # Fases de git
        self.assertIn("`intent` aceptado: 2026-12-14T10:00:30Z", out)
        self.assertIn("`spec` aceptado: 2026-12-14T10:03:15Z", out)
        self.assertIn("`plan` aceptado: 2026-12-14T10:04:30Z", out)

        # Dos sesiones (traspaso) y worker
        self.assertIn("`term_orq_1` | orquestador", out)
        self.assertIn("`term_orq_2` | orquestador", out)
        self.assertIn("`term_w1` | worker", out)
        self.assertIn("2m 0s (cota, sin telemetría)", out)

        # Pregunta respondida por supervisor -> sin atribuir, y mensaje retenido
        self.assertIn("`msg_q1` | ¿Formato de salida?", out)
        self.assertIn("`msg_re_1` | 2026-12-14T10:03:00Z | 2026-12-14T10:03:40Z | supervisor | sin atribuir | 2m 0s", out)
        self.assertIn("mensaje `msg_re_1` a `run:run_demo` · entregado en 40s", out)

        # Reparto exacto que suma el total (480s = 8m 0s)
        self.assertIn("**Total:** 8m 0s", out)
        self.assertIn("**Trabajando:** 2m 50s (incluye cota sin telemetría)", out)
        self.assertIn("**Pregunta abierta:** 2m 0s (atribuida a Denis: 0s · sin atribuir: 2m 0s)", out)
        self.assertIn("**Agente quieto:** 1m 20s (retenido: 40s · avisado sin reacción: 40s)", out)
        self.assertIn("**Sin causa:** 1m 50s", out)

        # Consumo por agente (nunca 0 cuando falta -> sin datos)
        self.assertIn("`term_orq_1` | orquestador | claude-code | claude-opus-5-5 | 730 | 155 | $0.0350 (medido) | 10000 ms | 1", out)
        self.assertIn("`term_orq_2` | orquestador | claude-code | claude-opus-5-5 | 200 | 80 | $0.0250 (medido) | 20000 ms | 0", out)
        self.assertIn("`term_w1` | worker | antigravity | gemini-4-hydrogen-high | sin datos | sin datos | sin datos | sin datos | sin datos", out)

        # Cobertura
        self.assertIn("- `term_w1` (worker · impl paso 1: parser) · sin datos de telemetría", out)
        self.assertIn("`orca.terminal.handle`: `term_sup`", out)
        self.assertIn("`orca.terminal.handle`: `sin orca.terminal.handle`", out)

        # Logs JSON en stderr (REQ-9)
        eventos = [json.loads(line) for line in res.stderr.splitlines() if line.strip()]
        self.assertEqual(len(eventos), 1)
        self.assertEqual(eventos[0]["trace_id"], expected_trace_id)
        self.assertEqual(eventos[0]["outcome"], "success")
        self.assertEqual(eventos[0]["code"], "ok")

    def test_req2_y_req10_exportar_idempotente_a_colector(self):
        colector_out = self.base / "colector_out"
        proc = subprocess.Popen(
            [sys.executable, str(COLECTOR_PATH)],
            env=dict(self.env, SUPERVISAR_OTEL_PORT="0", SUPERVISAR_OTEL_DIR=str(colector_out), PYTHONUNBUFFERED="1"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        port = None
        for linea in proc.stderr:
            dato = json.loads(linea)
            if dato.get("event") == "colector.start":
                port = dato["port"]
                break
        self.assertIsNotNone(port)
        try:
            r1 = self._correr_traza("demo", "--exportar", extra_env={"SUPERVISAR_OTEL_PORT": str(port)})
            self.assertEqual(r1.returncode, 0, r1.stderr)
            r2 = self._correr_traza("demo", "--exportar", extra_env={"SUPERVISAR_OTEL_PORT": str(port)})
            self.assertEqual(r2.returncode, 0, r2.stderr)
        finally:
            if proc.poll() is None:
                proc.send_signal(signal.SIGTERM)
            proc.communicate(timeout=5)

        archivos = list(colector_out.glob("*.jsonl"))
        self.assertEqual(len(archivos), 1)
        lineas = [json.loads(line) for line in archivos[0].read_text(encoding="utf-8").splitlines()]
        self.assertGreater(len(lineas), 0)
        self.assertEqual(len(lineas) % 2, 0)
        mitad = len(lineas) // 2
        primera = [(x["trace_id"], x["span_id"], x["nombre"]) for x in lineas[:mitad]]
        segunda = [(x["trace_id"], x["span_id"], x["nombre"]) for x in lineas[mitad:]]
        self.assertEqual(primera, segunda)

        expected_trace_id = hashlib.sha256(b"orca-run:run_demo").digest()[:16].hex()
        self.assertTrue(all(tid == expected_trace_id for tid, _, _ in primera))
        expected_root_span = hashlib.sha256(b"intent:run_demo").digest()[:8].hex()
        self.assertEqual(primera[0][1], expected_root_span)

        # Logs de exportación
        logs_r1 = [json.loads(line) for line in r1.stderr.splitlines() if line.strip()]
        export_log = [ev for ev in logs_r1 if ev.get("event") == "traza.export"][0]
        self.assertEqual(export_log["trace_id"], expected_trace_id)
        self.assertEqual(export_log["outcome"], "success")
        self.assertEqual(export_log["destino"], "colector")

    def test_req11_exportar_langfuse_con_basic_auth(self):
        ruta = self.fix_dir / "task-list-run_demo.json"
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        tarea = next(t for t in datos["result"]["tasks"] if t["id"] == "task_w1_impl")
        titulo = "impl parser para cliente@example.test"
        tarea["task_title"] = titulo
        ruta.write_text(json.dumps(datos), encoding="utf-8")
        recibidos = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                cuerpo = self.rfile.read(length)
                recibidos.append((self.path, dict(self.headers), json.loads(cuerpo.decode("utf-8"))))
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b"{}")

        srv = HTTPServer(("127.0.0.1", 0), Handler)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        self.addCleanup(srv.shutdown)
        self.addCleanup(srv.server_close)

        env_dir = self.repo / "supervisar/langfuse"
        env_dir.mkdir(parents=True)
        secret = "sk-lf-secreto-prueba"
        (env_dir / ".env").write_text(
            f"SUPERVISAR_LANGFUSE_URL=http://127.0.0.1:{srv.server_port}\n"
            f"SUPERVISAR_LANGFUSE_PUBLIC_KEY=pk-lf-prueba\n"
            f"SUPERVISAR_LANGFUSE_SECRET_KEY={secret}\n",
            encoding="utf-8",
        )

        # Ejecuta desde el worktree para verificar resolución en raíz común.
        res = self._correr_traza("demo", "--exportar", cwd=self.worktree)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(len(recibidos), 1)
        path, headers, payload = recibidos[0]
        self.assertEqual(path, "/api/public/otel/v1/traces")
        esperado_auth = "Basic " + base64.b64encode(f"pk-lf-prueba:{secret}".encode("utf-8")).decode("ascii")
        self.assertEqual(headers.get("Authorization"), esperado_auth)
        self.assertNotIn(secret, res.stderr)
        self.assertNotIn(esperado_auth, res.stderr)
        spans = payload["resourceSpans"][0]["scopeSpans"][0]["spans"]
        self.assertTrue(any(s["name"] == "intent:demo" for s in spans))
        worker = next(s for s in spans if s["name"] == "worker:term_w1")
        attrs = {a["key"]: a["value"] for a in worker["attributes"]}
        self.assertIn(titulo, res.stdout)
        self.assertNotIn("cliente@example.test", json.dumps(payload))
        self.assertEqual(attrs[genai.GEN_AI_AGENT_NAME], {"stringValue": "worker:term_w1"})

    def _credencial(self, texto):
        carpeta = self.base / "credenciales"
        carpeta.mkdir(exist_ok=True)
        (carpeta / "langfuse-export").write_text(texto, encoding="utf-8")
        return {"CREDENTIALS_DIRECTORY": str(carpeta)}

    def test_exportar_con_credencial_de_systemd_no_usa_el_env(self):
        auth = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length", "0")))
                auth.append(self.headers.get("Authorization"))
                self.send_response(200)
                self.end_headers()

        srv = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        puerto_env, recibidos_env = self._servidor_registro()
        self._config_langfuse(self.repo, f"http://127.0.0.1:{puerto_env}")
        extra = self._credencial(
            f"SUPERVISAR_LANGFUSE_URL=http://127.0.0.1:{srv.server_port}\n"
            "SUPERVISAR_LANGFUSE_PUBLIC_KEY=pk-lf-credencial\n"
            "SUPERVISAR_LANGFUSE_SECRET_KEY=sk-lf-credencial\n")
        res = self._correr_traza("demo", "--exportar", extra_env=extra)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(auth, ["Basic " + base64.b64encode(b"pk-lf-credencial:sk-lf-credencial").decode("ascii")])
        self.assertEqual(recibidos_env, [])
        self.assertNotIn("sk-lf-credencial", res.stderr)

        (self.base / "credenciales/langfuse-export").unlink()
        res = self._correr_traza("demo", "--exportar", extra_env=extra)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(recibidos_env, ["/api/public/otel/v1/traces"])

    def test_exportar_con_credencial_invalida_falla_sin_caer_al_env_ni_al_colector(self):
        puerto, recibidos = self._servidor_registro()
        url = f"SUPERVISAR_LANGFUSE_URL=http://127.0.0.1:{puerto}\n"
        publica = "SUPERVISAR_LANGFUSE_PUBLIC_KEY=pk-lf-prueba\n"
        secreta = "SUPERVISAR_LANGFUSE_SECRET_KEY=sk-lf-secreto-prueba\n"
        casos = {
            "vacia": "",
            "incompleta": url,
            "sin URL": publica + secreta,
            "sin pública": url + secreta,
            "sin secreta": url + publica,
            "placeholder pública": url + "SUPERVISAR_LANGFUSE_PUBLIC_KEY=pk-lf-CHANGE_ME\n" + secreta,
            "placeholder secreta": url + publica + "SUPERVISAR_LANGFUSE_SECRET_KEY=sk-lf-CHANGE_ME\n",
        }

        def comprobar(caso):
            extra = self._credencial(casos[caso])
            extra["SUPERVISAR_OTEL_PORT"] = str(puerto)
            res = self._correr_traza("demo", "--exportar", extra_env=extra)
            self.assertNotEqual(res.returncode, 0, res.stderr)
            evento = json.loads(res.stderr.strip().splitlines()[-1])
            self.assertEqual(evento["code"], "invalid_langfuse_config")
            self.assertEqual(evento["operation"], "leer credencial Langfuse")
            self.assertNotIn("sk-lf-secreto-prueba", res.stderr)
            self.assertEqual(recibidos, [])

        for con_env in (False, True):
            if con_env:
                self._config_langfuse(self.repo, f"http://127.0.0.1:{puerto}")
            for caso in casos:
                with self.subTest(caso=caso, con_env=con_env):
                    comprobar(caso)

    def test_exportar_con_url_invalida_identifica_la_credencial_en_el_log(self):
        for url in ("ftp://localhost", "http://example.test"):
            with self.subTest(url=url):
                extra = self._credencial(
                    f"SUPERVISAR_LANGFUSE_URL={url}\n"
                    "SUPERVISAR_LANGFUSE_PUBLIC_KEY=pk-lf-prueba\n"
                    "SUPERVISAR_LANGFUSE_SECRET_KEY=sk-lf-secreto-prueba\n")
                res = self._correr_traza("demo", "--exportar", extra_env=extra)
                self.assertNotEqual(res.returncode, 0, res.stderr)
                evento = json.loads(res.stderr.strip().splitlines()[-1])
                self.assertEqual(evento["code"], "invalid_langfuse_url")
                self.assertEqual(evento["operation"], "validar URL Langfuse de la credencial")
                self.assertNotIn("sk-lf-secreto-prueba", res.stderr)

    def test_exportar_con_url_mal_formada_falla_sin_mandar_nada_ni_mostrarla(self):
        puerto, recibidos = self._servidor_registro()
        puerto_colector, recibidos_colector = self._servidor_registro()
        casos = {
            "IPv6 sin cerrar": ("http://[::1", "[::1"),
            "puerto no numérico": ("http://127.0.0.1:puertoFALSO", "puertoFALSO"),
            "puerto fuera de rango": ("http://127.0.0.1:99999", "99999"),
            "espacio": (f"http://127.0.0.1:{puerto}/ruta FALSA", "FALSA"),
            "tabulación": (f"http://127.0.0.1:{puerto}/ruta\tFALSA", "FALSA"),
            "consulta": (f"http://127.0.0.1:{puerto}/base?consultaFALSA=1", "consultaFALSA"),
            "fragmento": (f"http://127.0.0.1:{puerto}/base#anclaFALSA", "anclaFALSA"),
            "ruta con eñe": (f"http://127.0.0.1:{puerto}/campaña", "campa"),
            "ruta con tilde": (f"http://127.0.0.1:{puerto}/producción", "producci"),
            "host con %20": ("https://mi%20langfuse.example", "mi%20langfuse"),
            "usuario en la URL": (f"http://usuarioFALSO@127.0.0.1:{puerto}", "usuarioFALSO"),
        }
        fuentes = (("credencial", "validar URL Langfuse de la credencial"), (".env", "validar URL Langfuse"))
        for fuente, operacion in fuentes:
            for caso, (url, fragmento) in casos.items():
                with self.subTest(caso=caso, fuente=fuente):
                    extra = {}
                    if fuente == "credencial":
                        extra = self._credencial(
                            f"SUPERVISAR_LANGFUSE_URL={url}\n"
                            "SUPERVISAR_LANGFUSE_PUBLIC_KEY=pk-lf-prueba\n"
                            "SUPERVISAR_LANGFUSE_SECRET_KEY=sk-lf-prueba\n")
                    else:
                        shutil.rmtree(self.repo / "supervisar/langfuse", ignore_errors=True)
                        self._config_langfuse(self.repo, url)
                    extra["SUPERVISAR_OTEL_PORT"] = str(puerto_colector)
                    res = self._correr_traza("demo", "--exportar", extra_env=extra)
                    self.assertEqual(res.returncode, 1, res.stderr)
                    self.assertNotIn("Traceback", res.stderr)
                    self.assertNotIn(fragmento, res.stdout + res.stderr)
                    evento = json.loads(res.stderr.strip().splitlines()[-1])
                    self.assertEqual(evento["code"], "invalid_langfuse_url")
                    self.assertEqual(evento["operation"], operacion)
                    self.assertEqual(recibidos, [])
                    self.assertEqual(recibidos_colector, [])

    def test_exportar_con_host_que_idna_rechaza_falla_como_error_de_conexion(self):
        for host in ("x..invalid", "a" * 64 + ".invalid"):
            for fuente in ("credencial", ".env"):
                with self.subTest(host=host, fuente=fuente):
                    extra = {}
                    if fuente == "credencial":
                        extra = self._credencial(
                            f"SUPERVISAR_LANGFUSE_URL=https://{host}\n"
                            "SUPERVISAR_LANGFUSE_PUBLIC_KEY=pk-lf-prueba\n"
                            "SUPERVISAR_LANGFUSE_SECRET_KEY=sk-lf-prueba\n")
                    else:
                        shutil.rmtree(self.repo / "supervisar/langfuse", ignore_errors=True)
                        self._config_langfuse(self.repo, f"https://{host}")
                    extra["no_proxy"] = "*"  # un proxy del entorno evitaría el idna local
                    self._comprobar_error_de_conexion(extra, "langfuse", host)

    def test_exportar_a_un_servidor_que_no_habla_http_falla_como_error_de_conexion(self):
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length", "0")))
                self.wfile.write(b"basuraFALSA\r\n")

        srv = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        with self.subTest(destino="colector"):
            self._comprobar_error_de_conexion(
                {"SUPERVISAR_OTEL_PORT": str(srv.server_port)}, "colector", "basuraFALSA")
        with self.subTest(destino="langfuse"):
            self._config_langfuse(self.repo, f"http://127.0.0.1:{srv.server_port}")
            self._comprobar_error_de_conexion({}, "langfuse", "basuraFALSA")

    def _comprobar_error_de_conexion(self, extra, destino, fragmento):
        res = self._correr_traza("demo", "--exportar", extra_env=extra)
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertNotIn("Traceback", res.stderr)
        self.assertNotIn(fragmento, res.stdout + res.stderr)
        evento = json.loads(res.stderr.strip().splitlines()[-1])
        self.assertEqual(evento["code"], "export_connection_error")
        self.assertEqual(evento["operation"], f"exportar {destino}")

    def test_resolver_destino_acepta_las_url_base_validas(self):
        traza = _cargar_traza()
        entorno = {k: v for k, v in os.environ.items() if k != "CREDENTIALS_DIRECTORY"}
        for url in ("http://127.0.0.1:3000", "http://localhost:3000/", "http://[::1]:3000",
                    "https://langfuse.example.org", "https://host_interno.example:8443/base/",
                    "HTTPS://langfuse.example.org"):
            with self.subTest(url=url):
                shutil.rmtree(self.repo / "supervisar/langfuse", ignore_errors=True)
                self._config_langfuse(self.repo, url)
                with patch.dict(os.environ, entorno, clear=True):
                    endpoint, _, destino = traza._resolver_destino_export(self.repo)
                self.assertEqual(endpoint, url.rstrip("/") + "/api/public/otel/v1/traces")
                self.assertEqual(destino, "langfuse")

    def test_exportar_a_url_con_ruta_base_y_barra_final(self):
        puerto, recibidos = self._servidor_registro()
        self._config_langfuse(self.repo, f"http://127.0.0.1:{puerto}/base/")
        res = self._correr_traza("demo", "--exportar")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(recibidos, ["/base/api/public/otel/v1/traces"])

    def test_exportar_con_credencial_ilegible_falla_sin_caer_al_env_ni_al_colector(self):
        puerto_env, recibidos_env = self._servidor_registro()
        puerto_colector, recibidos_colector = self._servidor_registro()
        es_root = hasattr(os, "geteuid") and os.geteuid() == 0

        def restaurar(carpeta, credencial, restaurar_archivo):
            if carpeta.exists():
                os.chmod(carpeta, 0o700)
            if restaurar_archivo and credencial.exists():
                os.chmod(credencial, 0o600)

        casos = ("carpeta sin permisos", "archivo sin permisos", "directorio", "utf8 invalido")
        for con_env in (False, True):
            if con_env:
                self._config_langfuse(self.repo, f"http://127.0.0.1:{puerto_env}")
            for caso in casos:
                with self.subTest(caso=caso, con_env=con_env):
                    if es_root and "sin permisos" in caso:
                        self.skipTest("como root, chmod 000 no impide leer")
                    carpeta = self.base / f"cred-{caso.replace(' ', '-')}-{'env' if con_env else 'sin'}"
                    carpeta.mkdir()
                    credencial = carpeta / "langfuse-export"
                    restaurar_archivo = caso == "archivo sin permisos"
                    self.addCleanup(restaurar, carpeta, credencial, restaurar_archivo)
                    if caso == "carpeta sin permisos":
                        credencial.write_text("SUPERVISAR_LANGFUSE_SECRET_KEY=sk-lf-secreto-prueba\n", encoding="utf-8")
                        os.chmod(carpeta, 0)
                    elif caso == "archivo sin permisos":
                        credencial.write_text("SUPERVISAR_LANGFUSE_SECRET_KEY=sk-lf-secreto-prueba\n", encoding="utf-8")
                        os.chmod(credencial, 0)
                    elif caso == "directorio":
                        credencial.mkdir()
                    elif caso == "utf8 invalido":
                        credencial.write_bytes(b"SUPERVISAR_LANGFUSE_SECRET_KEY=sk-lf-secreto-prueba\n\xff\xfe\n")
                    extra = {
                        "CREDENTIALS_DIRECTORY": str(carpeta),
                        "SUPERVISAR_OTEL_PORT": str(puerto_colector),
                    }
                    res = self._correr_traza("demo", "--exportar", extra_env=extra)
                    self.assertNotEqual(res.returncode, 0, res.stderr)
                    evento = json.loads(res.stderr.strip().splitlines()[-1])
                    self.assertEqual(evento["code"], "langfuse_credential_unreadable")
                    self.assertEqual(evento["operation"], "leer credencial Langfuse")
                    self.assertNotIn("sk-lf-secreto-prueba", res.stderr)
                    self.assertEqual(recibidos_env, [])
                    self.assertEqual(recibidos_colector, [])

    def test_denis_en_pestana_consulta_sin_tarea_codex_con_y_sin_tarifa_y_retenido_abierto(self):
        # Escenario adicional: pregunta respondida por Denis en la pestaña (decisión:),
        # consulta sin tarea (Fable en worktree dedicado), Codex con tarifa estimada y otro
        # modelo Codex sin tarifa -> sin datos + cobertura, y mensaje todavía retenido.
        inbox_path = self.fix_dir / "inbox.json"
        inbox_data = json.loads(inbox_path.read_text(encoding="utf-8"))
        inbox_data["result"]["messages"] = [
            {
                "id": "msg_cierre_2",
                "run_id": "run_demo",
                "from_handle": "term_orq_1",
                "to_handle": "run:run_sup",
                "subject": "cierre: intent/demo/intent.md",
                "body": "resultado: terminado · def5678",
                "type": "status",
                "thread_id": None,
                "read": 1,
                "created_at": "2026-12-14T11:05:00Z",
                "delivered_at": "2026-12-14T11:05:00Z",
            },
            {
                "id": "msg_retenido",
                "run_id": "run_demo",
                "from_handle": "term_sup",
                "to_handle": "run:run_demo",
                "subject": "vigía: mensaje pendiente",
                "body": "revisar",
                "type": "handoff",
                "thread_id": None,
                "read": 0,
                "created_at": "2026-12-14T11:04:00Z",
                "delivered_at": None,
            },
            {
                "id": "msg_dec_denis",
                "run_id": "run_demo",
                "from_handle": "term_orq_1",
                "to_handle": "run:run_sup",
                "subject": "decisión: msg_q_denis",
                "body": "a) sí",
                "type": "status",
                "thread_id": None,
                "read": 1,
                "created_at": "2026-12-14T11:02:00Z",
                "delivered_at": "2026-12-14T11:02:00Z",
            },
            {
                "id": "msg_q_denis",
                "run_id": "run_demo",
                "from_handle": "term_orq_1",
                "to_handle": "run:run_sup",
                "subject": "pregunta: ¿Seguimos con Codex?",
                "body": "opciones: a) sí · b) no",
                "type": "status",
                "thread_id": None,
                "read": 1,
                "created_at": "2026-12-14T11:01:00Z",
                "delivered_at": "2026-12-14T11:01:00Z",
            },
            {
                "id": "msg_alta_1",
                "run_id": "run_demo",
                "from_handle": "term_orq_1",
                "to_handle": "run:run_sup",
                "subject": "alta: intent/demo/intent.md",
                "body": "proyecto: $REPO/demo · rama: feat/demo · run: run_demo · perfil: claude-personal",
                "type": "status",
                "thread_id": None,
                "read": 1,
                "created_at": "2026-12-14T11:00:00Z",
                "delivered_at": "2026-12-14T11:00:00Z",
            },
        ]
        inbox_path.write_text(json.dumps(inbox_data), encoding="utf-8")

        tasks_path = self.fix_dir / "task-list-run_demo.json"
        tasks_path.write_text(json.dumps({
            "id": "t", "ok": True,
            "result": {"tasks": [
                {
                    "id": "task_cx", "run_id": "run_demo", "parent_id": None,
                    "task_title": "8.4 diseño (Astra)", "status": "completed",
                    "created_at": "2026-12-14 11:02:30", "completed_at": "2026-12-14T11:03:30Z",
                },
                {
                    "id": "task_cx_unk", "run_id": "run_demo", "parent_id": None,
                    "task_title": "worker sin tarifa", "status": "completed",
                    "created_at": "2026-12-14 11:03:35", "completed_at": "2026-12-14T11:04:00Z",
                },
            ]},
        }), encoding="utf-8")

        workers_path = self.fix_dir / "worker-list-run_demo.json"
        workers_path.write_text(json.dumps({
            "id": "w", "ok": True,
            "result": {"workers": [
                {
                    "dispatchId": "ctx_astra", "taskId": "task_cx", "runId": "run_demo",
                    "agentTerminalHandle": "term_astra", "dispatchStatus": "completed",
                    "resource": {"worktreeId": f"repo::{self.repo}/demo-astra"},
                    "projection": {"provider": {"id": genai.PROVEEDOR_CODEX, "model": "gpt-6.3-astra"}},
                },
                {
                    "dispatchId": "ctx_cx_unk", "taskId": "task_cx_unk", "runId": "run_demo",
                    "agentTerminalHandle": "term_cx_unk", "dispatchStatus": "completed",
                    "resource": {"worktreeId": f"repo::{self.repo}/demo-unk"},
                    "projection": {"provider": {"id": genai.PROVEEDOR_CODEX, "model": "gpt-sin-tarifa"}},
                },
            ], "page": {"limit": 100, "total": 2, "hasMore": False, "nextCursor": None}},
        }), encoding="utf-8")

        (self.otel_dir / "2026-12-14.jsonl").write_text("\n".join([
            json.dumps({
                "recibido": "2026-12-14T11:00:30.000000Z", "senal": "logs", "servicio": genai.PROVEEDOR_CLAUDE_CODE,
                "recurso": {"service.name": genai.PROVEEDOR_CLAUDE_CODE, "orca.terminal.handle": "term_fable", "orca.worktree.id": f"repo::{self.worktree}"},
                "nombre": "claude_code.api_request", "inicio": "2026-12-14T11:00:30.000000Z", "fin": None,
                "atributos": {"session.id": "s_fable", "model": "claude-fable-5-2", "input_tokens": 1000, "output_tokens": 200, "cost_usd": 0.12, "duration_ms": 15000, "attempt": 1},
                "valor": None, "trace_id": None, "span_id": None,
            }),
            json.dumps({
                "recibido": "2026-12-14T11:03:00.000000Z", "senal": "logs", "servicio": "codex_cli_rs",
                "recurso": {"service.name": "codex_cli_rs", "orca.terminal.handle": "term_astra", "orca.worktree.id": f"repo::{self.repo}/demo-astra"},
                "nombre": "codex.sse_event", "inicio": "2026-12-14T11:03:00.000000Z", "fin": None,
                "atributos": {"conversation.id": "c_astra", "model": "gpt-6.3-astra", "input_token_count": 500, "output_token_count": 90},
                "valor": None, "trace_id": None, "span_id": None,
            }),
            json.dumps({
                "recibido": "2026-12-14T11:03:50.000000Z", "senal": "logs", "servicio": "codex_cli_rs",
                "recurso": {"service.name": "codex_cli_rs", "orca.terminal.handle": "term_cx_unk", "orca.worktree.id": f"repo::{self.repo}/demo-unk"},
                "nombre": "codex.sse_event", "inicio": "2026-12-14T11:03:50.000000Z", "fin": None,
                "atributos": {"conversation.id": "c_unk", "model": "gpt-sin-tarifa", "input_token_count": 500, "output_token_count": 90},
                "valor": None, "trace_id": None, "span_id": None,
            }),
        ]) + "\n", encoding="utf-8")

        res = self._correr_traza("demo")
        self.assertEqual(res.returncode, 0, res.stderr)
        out = res.stdout
        self.assertIn("atribuida a Denis: 1m 0s · sin atribuir: 0s", out)
        self.assertIn("retenido: 1m 0s", out)
        self.assertIn("`term_fable` | consulta", out)
        self.assertIn("`term_astra` | consulta", out)
        self.assertIn("500 | 90 | $0.0076 (estimado) | sin datos | sin datos", out)
        self.assertIn("500 | 90 | sin datos | sin datos | sin datos", out)
        self.assertIn("sin tarifa para gpt-sin-tarifa", out)
        self.assertIn("1000 | 200 | $0.1200 (medido)", out)
        self.assertIn("retenido (sin entregar)", out)

    def test_errores_y_degradacion(self):
        # 1) Slug inexistente
        r_missing = self._correr_traza("inexistente")
        self.assertNotEqual(r_missing.returncode, 0)
        self.assertEqual(r_missing.stdout, "")
        ev_missing = json.loads(r_missing.stderr.strip().splitlines()[-1])
        self.assertEqual(ev_missing["outcome"], "error")
        self.assertEqual(ev_missing["code"], "intent_not_found")
        self.assertIn("trace_id", ev_missing)

        # 2) Configuración Langfuse incompleta
        env_dir = self.repo / "supervisar/langfuse"
        env_dir.mkdir(parents=True)
        (env_dir / ".env").write_text("SUPERVISAR_LANGFUSE_URL=http://127.0.0.1:3000\n", encoding="utf-8")
        r_cfg = self._correr_traza("demo", "--exportar")
        self.assertNotEqual(r_cfg.returncode, 0)
        ev_cfg = json.loads(r_cfg.stderr.strip().splitlines()[-1])
        self.assertEqual(ev_cfg["outcome"], "error")
        self.assertEqual(ev_cfg["code"], "invalid_langfuse_config")
        (env_dir / ".env").unlink()

        # 3) Error HTTP al exportar
        class FailHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length", "0")))
                self.send_response(500)
                self.end_headers()

        srv = HTTPServer(("127.0.0.1", 0), FailHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        self.addCleanup(srv.server_close)
        r_http = self._correr_traza("demo", "--exportar", extra_env={"SUPERVISAR_OTEL_PORT": str(srv.server_port)})
        self.assertNotEqual(r_http.returncode, 0)
        ev_http = json.loads(r_http.stderr.strip().splitlines()[-1])
        self.assertEqual(ev_http["outcome"], "error")
        self.assertEqual(ev_http["code"], "export_http_error")
        self.assertEqual(ev_http["status"], 500)

        # 4) Línea corrupta en telemetría -> degraded, no falla ni traga silenciosamente
        with (self.otel_dir / "2026-12-14.jsonl").open("a", encoding="utf-8") as fh:
            fh.write("{json-roto\n")
        r_deg = self._correr_traza("demo")
        self.assertEqual(r_deg.returncode, 0, r_deg.stderr)
        ev_deg = json.loads(r_deg.stderr.strip().splitlines()[-1])
        self.assertEqual(ev_deg["outcome"], "degraded")
        self.assertEqual(ev_deg["code"], "partial_telemetry")
        self.assertEqual(ev_deg["invalid_telemetry_lines"], 1)

    def _servidor_registro(self):
        """Servidor local que anota cada pedido; rechaza los CONNECT de un proxy."""
        recibidos = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                return

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length", "0")))
                recibidos.append(self.path)
                self.send_response(200)
                self.end_headers()

            def do_CONNECT(self):
                recibidos.append(self.path)
                self.send_error(403)

        srv = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return srv.server_port, recibidos

    def _config_langfuse(self, raiz, url):
        env_dir = raiz / "supervisar/langfuse"
        env_dir.mkdir(parents=True)
        (env_dir / ".env").write_text(
            f"SUPERVISAR_LANGFUSE_URL={url}\n"
            "SUPERVISAR_LANGFUSE_PUBLIC_KEY=pk-lf-prueba\n"
            "SUPERVISAR_LANGFUSE_SECRET_KEY=sk-lf-prueba\n",
            encoding="utf-8",
        )

    def _usar_proxy(self, puerto):
        for clave in [c for c in self.env if c.lower().endswith("_proxy")]:
            del self.env[clave]
        for clave in ("http_proxy", "HTTP_PROXY", "https_proxy", "HTTPS_PROXY"):
            self.env[clave] = f"http://127.0.0.1:{puerto}"

    def test_exportar_desde_worktree_usa_la_configuracion_de_la_carpeta_principal(self):
        puerto_a, recibidos_a = self._servidor_registro()
        puerto_b, recibidos_b = self._servidor_registro()
        self._config_langfuse(self.worktree, f"http://127.0.0.1:{puerto_a}")
        self._config_langfuse(self.repo, f"http://127.0.0.1:{puerto_b}")
        res = self._correr_traza("demo", "--exportar", cwd=self.worktree)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(recibidos_b, ["/api/public/otel/v1/traces"])
        self.assertEqual(recibidos_a, [])

    def test_exportar_desde_worktree_sin_configuracion_principal_usa_el_colector(self):
        puerto_a, recibidos_a = self._servidor_registro()
        puerto_colector, recibidos_colector = self._servidor_registro()
        self._config_langfuse(self.worktree, f"http://127.0.0.1:{puerto_a}")
        res = self._correr_traza("demo", "--exportar", cwd=self.worktree,
                                 extra_env={"SUPERVISAR_OTEL_PORT": str(puerto_colector)})
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(recibidos_colector, ["/v1/traces"])
        self.assertEqual(recibidos_a, [])

    def test_exportar_a_loopback_va_directo(self):
        puerto_proxy, recibidos_proxy = self._servidor_registro()
        puerto, recibidos = self._servidor_registro()
        self._usar_proxy(puerto_proxy)
        extra = {"SUPERVISAR_OTEL_PORT": str(puerto)}
        for destino, ruta in (("colector", "/v1/traces"), ("langfuse", "/api/public/otel/v1/traces")):
            with self.subTest(destino=destino):
                if destino == "langfuse":
                    self._config_langfuse(self.repo, f"http://127.0.0.1:{puerto}")
                recibidos.clear()
                recibidos_proxy.clear()
                res = self._correr_traza("demo", "--exportar", extra_env=extra)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(recibidos_proxy, [])
                self.assertEqual(recibidos, [ruta])

    def test_exportar_fuera_de_loopback_usa_el_proxy_del_entorno(self):
        puerto_proxy, recibidos_proxy = self._servidor_registro()
        self._usar_proxy(puerto_proxy)
        self._config_langfuse(self.repo, "https://langfuse.invalid")
        res = self._correr_traza("demo", "--exportar")
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertEqual(recibidos_proxy, ["langfuse.invalid:443"])

    def test_exportar_sin_colector_registra_error_de_conexion(self):
        with socket.socket() as sin_colector:
            sin_colector.bind(("127.0.0.1", 0))
            res = self._correr_traza(
                "demo", "--exportar",
                extra_env={"SUPERVISAR_OTEL_PORT": str(sin_colector.getsockname()[1])},
            )
        self.assertEqual(res.returncode, 1, res.stderr)
        eventos = [json.loads(linea) for linea in res.stderr.splitlines()]
        self.assertEqual(len(eventos), 2)
        self.assertEqual(eventos[-1]["trace_id"], hashlib.sha256(b"orca-run:run_demo").hexdigest()[:32])
        self.assertEqual(eventos[-1]["outcome"], "error")
        self.assertEqual(eventos[-1]["code"], "export_connection_error")
        self.assertEqual(eventos[-1]["operation"], "exportar colector")

    def test_orca_inalcanzable_registra_error_de_lectura(self):
        orca = self.bin_dir / "orca"
        orca.write_text(
            "#!/bin/sh\nprintf '%s\\n' "
            """'{"ok":false,"id":"fix_offline","error":{"code":"daemon_unreachable"}}'\nexit 1\n""",
            encoding="utf-8",
        )
        res = self._correr_traza("demo")
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertEqual(res.stdout, "")
        evento = json.loads(res.stderr)
        self.assertEqual(evento["trace_id"], "0" * 32)
        self.assertEqual(evento["outcome"], "error")
        self.assertEqual(evento["code"], "daemon_unreachable")
        self.assertEqual(evento["operation"], "orca orchestration inbox")
        self.assertEqual(evento["request_id"], "fix_offline")

    def test_git_log_fallido_no_se_muestra_como_historial_vacio(self):
        git = self.bin_dir / "git"
        git.write_text(
            f"#!{sys.executable}\nimport os, sys\n"
            "if sys.argv[3:4] == ['log']:\n    sys.exit(128)\n"
            f"os.execv({shutil.which('git')!r}, sys.argv)\n",
            encoding="utf-8",
        )
        git.chmod(0o755)
        res = self._correr_traza("demo")
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertEqual(res.stdout, "")
        evento = json.loads(res.stderr)
        self.assertEqual(evento["trace_id"], hashlib.sha256(b"orca-run:run_demo").hexdigest()[:32])
        self.assertEqual(evento["outcome"], "error")
        self.assertEqual(evento["code"], "git_failed")
        self.assertEqual(evento["operation"], "leer fases git")

    def test_worker_list_lee_las_dos_paginas(self):
        path = self.fix_dir / "worker-list-run_demo.json"
        first = json.loads(path.read_text(encoding="utf-8"))
        workers = first["result"]["workers"]
        second_worker = dict(workers[0], dispatchId="ctx_second", taskId="task_second",
                             agentTerminalHandle="term_second", resource={})
        workers.extend({"dispatchId": f"ctx_extra_{n}"} for n in range(100 - len(workers)))
        first["result"]["page"] = {"limit": 100, "total": 101, "hasMore": True, "nextCursor": "second"}
        path.write_text(json.dumps(first), encoding="utf-8")
        (self.fix_dir / "worker-list-run_demo-second.json").write_text(json.dumps({
            "id": "w2", "ok": True, "result": {"workers": [second_worker],
            "page": {"limit": 100, "total": 101, "hasMore": False}},
        }), encoding="utf-8")

        res = self._correr_traza("demo")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("`term_w1` | worker |", res.stdout)
        self.assertIn("`term_second` | worker |", res.stdout)

    def test_worker_list_reporta_page_faltante_en_la_primera_respuesta(self):
        path = self.fix_dir / "worker-list-run_demo.json"
        first = json.loads(path.read_text(encoding="utf-8"))
        del first["result"]["page"]
        for count in (0, 100):
            with self.subTest(count=count):
                first["result"]["workers"] = [{"dispatchId": f"ctx_{n}"} for n in range(count)]
                path.write_text(json.dumps(first), encoding="utf-8")

                res = self._correr_traza("demo")
                self.assertEqual(res.returncode, 1)
                self.assertEqual(res.stdout, "")
                error = json.loads(res.stderr)
                self.assertEqual(error["code"], "invalid_page")
                self.assertEqual(error["operation"], "orca orchestration worker-list")
                self.assertEqual(error["request_id"], first["id"])

    def test_worker_list_reporta_pagina_incompleta_sin_cursor(self):
        path = self.fix_dir / "worker-list-run_demo.json"
        first = json.loads(path.read_text(encoding="utf-8"))
        first["result"]["page"] = {"limit": 100, "total": 2, "hasMore": True, "nextCursor": None}
        path.write_text(json.dumps(first), encoding="utf-8")
        incomplete = self._correr_traza("demo")
        self.assertEqual(incomplete.returncode, 1, incomplete.stdout)
        self.assertEqual(incomplete.stdout, "")
        error = json.loads(incomplete.stderr)
        self.assertEqual(error["code"], "truncated")
        self.assertEqual(error["operation"], "orca orchestration worker-list")
        self.assertEqual(error["request_id"], first["id"])

    def test_cobertura_muestra_telemetria_invalida_y_fuentes_orca_faltantes(self):
        for fuente in ("task-list", "worker-list"):
            (self.fix_dir / f"{fuente}-run_demo.json").unlink()
        with (self.otel_dir / "2026-12-14.jsonl").open("a", encoding="utf-8") as archivo:
            archivo.write("{json-roto\n")

        res = self._correr_traza("demo")
        self.assertEqual(res.returncode, 0, res.stderr)
        _, sep, cobertura = res.stdout.partition("## Cobertura")
        self.assertTrue(sep)
        self.assertIn("Líneas de telemetría inválidas: 1", cobertura)
        self.assertIn("Tareas: sin datos (`run_not_found`)", cobertura)
        self.assertIn("Workers: sin datos (`run_not_found`)", cobertura)

    def test_decisiones_del_supervisor_y_marcas_del_panel_quedan_sin_atribuir(self):
        inbox = self.fix_dir / "inbox.json"
        datos = json.loads(inbox.read_text(encoding="utf-8"))
        respuesta = next(m for m in datos["result"]["messages"] if m["id"] == "msg_re_1")
        for handle, cuerpo in (
            ("term_sup", "a"),
            ("term_b8d6b48e-bbda-48f7-97ac-28db8795217c", "ya resuelta (panel)"),
            ("term_orq_1", "ya resuelta (panel)"),
            ("term_panel", "ya resuelta (panel)"),
        ):
            with self.subTest(handle=handle, cuerpo=cuerpo):
                respuesta.update(
                    from_handle=handle, body=cuerpo, subject="decisión: msg_q1",
                    to_handle="run:run_sup", run_id="run_sup", thread_id=None,
                )
                inbox.write_text(json.dumps(datos), encoding="utf-8")
                res = self._correr_traza("demo")
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertIn(
                    "`msg_re_1` | 2026-12-14T10:03:00Z | 2026-12-14T10:03:40Z | supervisor | sin atribuir | 2m 0s",
                    res.stdout,
                )

    def test_pregunta_anulada_cierra_el_intervalo_sin_atribuirlo_a_denis(self):
        inbox = self.fix_dir / "inbox.json"
        datos = json.loads(inbox.read_text(encoding="utf-8"))
        respuesta = next(m for m in datos["result"]["messages"] if m["id"] == "msg_re_1")
        respuesta.update(
            from_handle="term_orq_1", body="anulada: la pregunta ya no aplica",
            subject="decisión: msg_q1", to_handle="run:run_sup", run_id="run_sup", thread_id=None,
        )
        inbox.write_text(json.dumps(datos), encoding="utf-8")

        res = self._correr_traza("demo")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn(
            "`msg_re_1` | 2026-12-14T10:03:00Z | 2026-12-14T10:03:40Z | orquestador | anulada | 2m 0s",
            res.stdout,
        )
        self.assertIn("atribuida a Denis: 0s · sin atribuir: 2m 0s", res.stdout)

    def test_pregunta_ignora_primera_respuesta_invalida_y_toma_la_primera_valida(self):
        inbox = self.fix_dir / "inbox.json"
        datos = json.loads(inbox.read_text(encoding="utf-8"))
        respuesta = next(m for m in datos["result"]["messages"] if m["id"] == "msg_re_1")
        respuesta.update(body="quizás XML")
        datos["result"]["messages"].insert(3, {
            "id": "msg_re_2",
            "run_id": "run_demo",
            "delivery_contract": "current_delivery",
            "from_handle": "run:run_sup",
            "to_handle": "run:run_demo",
            "subject": "Re: pregunta: ¿Formato de salida?",
            "body": "b) JSON",
            "type": "status",
            "priority": "normal",
            "thread_id": "msg_q1",
            "payload": None,
            "read": 1,
            "sequence": 103,
            "created_at": "2026-12-14T10:05:00Z",
            "delivered_at": "2026-12-14T10:05:10Z",
        })
        inbox.write_text(json.dumps(datos), encoding="utf-8")

        res = self._correr_traza("demo")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn(
            "`msg_re_2` | 2026-12-14T10:05:00Z | 2026-12-14T10:05:10Z | supervisor | sin atribuir | 4m 0s | telegram",
            res.stdout,
        )
        self.assertNotIn("`msg_re_1` | 2026-12-14T10:03:00Z", res.stdout)
        self.assertIn(
            "respuesta `msg_re_2` a `msg_q1` (supervisor · atribución: sin atribuir · canal: telegram)",
            res.stdout,
        )
        # 4m 0s de pregunta menos 10s en que el orquestador trabajó (10:03:50..10:04:00) = 3m 50s.
        self.assertIn("**Pregunta abierta:** 3m 50s", res.stdout)

    def test_pregunta_con_fecha_ilegible_muestra_sin_datos_sin_abortar(self):
        inbox = self.fix_dir / "inbox.json"
        datos = json.loads(inbox.read_text(encoding="utf-8"))
        datos["result"]["messages"].append({
            "id": "msg_q_bad",
            "run_id": "run_demo",
            "delivery_contract": "current_delivery",
            "from_handle": "term_orq_1",
            "to_handle": "run:run_sup",
            "subject": "pregunta: ¿Fecha rota?",
            "body": "opciones: a) sí · b) no",
            "type": "status",
            "priority": "normal",
            "thread_id": None,
            "payload": None,
            "read": 1,
            "sequence": 100,
            "created_at": "no-es-fecha",
            "delivered_at": "no-es-fecha",
        })
        inbox.write_text(json.dumps(datos), encoding="utf-8")

        res = self._correr_traza("demo")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("`msg_q_bad` | ¿Fecha rota? | sin datos: fecha ilegible", res.stdout)
        self.assertIn(
            "`msg_re_1` | 2026-12-14T10:03:00Z | 2026-12-14T10:03:40Z | supervisor | sin atribuir | 2m 0s | canal sin datos",
            res.stdout,
        )

        # Export OTLP también debe tolerar la pregunta sin fecha sin abortar.
        colector_out = self.base / "colector_bad_date"
        proc = subprocess.Popen(
            [sys.executable, str(COLECTOR_PATH)],
            env=dict(self.env, SUPERVISAR_OTEL_PORT="0", SUPERVISAR_OTEL_DIR=str(colector_out), PYTHONUNBUFFERED="1"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        port = None
        for linea in proc.stderr:
            dato = json.loads(linea)
            if dato.get("event") == "colector.start":
                port = dato["port"]
                break
        self.assertIsNotNone(port)
        try:
            r_exp = self._correr_traza("demo", "--exportar", extra_env={"SUPERVISAR_OTEL_PORT": str(port)})
            self.assertEqual(r_exp.returncode, 0, r_exp.stderr)
        finally:
            if proc.poll() is None:
                proc.send_signal(signal.SIGTERM)
            proc.communicate(timeout=5)

    def test_pregunta_reemplazada_anulada_y_canal_registro(self):
        inbox = self.fix_dir / "inbox.json"
        datos = json.loads(inbox.read_text(encoding="utf-8"))
        datos["result"]["messages"] = [
            m for m in datos["result"]["messages"] if m["id"] != "msg_re_1"
        ]
        datos["result"]["messages"].extend([
            {
                "id": "msg_q2",
                "run_id": "run_demo",
                "from_handle": "term_orq_1",
                "to_handle": "run:run_sup",
                "subject": "pregunta: ¿Cuál formato? (reemplaza a msg_q1)",
                "body": "opciones: a) Markdown · b) JSON",
                "type": "status",
                "thread_id": None,
                "read": 1,
                "created_at": "2026-12-14T10:02:00Z",
                "delivered_at": "2026-12-14T10:02:00Z",
            },
            {
                "id": "msg_r2",
                "run_id": "run_demo",
                "from_handle": "term_panel_tmp",
                "to_handle": "run:run_demo",
                "subject": "Re: pregunta: ¿Cuál formato?",
                "body": "a",
                "type": "status",
                "thread_id": "msg_q2",
                "read": 1,
                "created_at": "2026-12-14T10:05:00Z",
                "delivered_at": "2026-12-14T10:05:00Z",
            },
            {
                "id": "msg_q3",
                "run_id": "run_demo",
                "from_handle": "term_orq_1",
                "to_handle": "run:run_sup",
                "subject": "pregunta: ¿Borrar rama?",
                "body": "opciones: a) sí · b) no",
                "type": "status",
                "thread_id": None,
                "read": 1,
                "created_at": "2026-12-14T10:01:00Z",
                "delivered_at": "2026-12-14T10:01:00Z",
            },
            {
                "id": "msg_d3_anul",
                "run_id": "run_demo",
                "from_handle": "term_orq_1",
                "to_handle": "run:run_sup",
                "subject": "decisión: msg_q3",
                "body": "anulada: ya no aplica",
                "type": "status",
                "thread_id": None,
                "read": 1,
                "created_at": "2026-12-14T10:03:00Z",
                "delivered_at": "2026-12-14T10:03:00Z",
            },
            {
                "id": "msg_r3_def",
                "run_id": "run_demo",
                "from_handle": "run:run_sup",
                "to_handle": "run:run_demo",
                "subject": "Re: pregunta: ¿Borrar rama?",
                "body": "definitiva: a) sí",
                "type": "status",
                "thread_id": "msg_q3",
                "read": 1,
                "created_at": "2026-12-14T10:06:00Z",
                "delivered_at": "2026-12-14T10:06:00Z",
            },
        ])
        inbox.write_text(json.dumps(datos), encoding="utf-8")
        (self.repo / ".git/supervisar/respuestas.jsonl").write_text(
            json.dumps({"reply_id": "msg_r2", "canal": "panel"}) + "\n",
            encoding="utf-8",
        )

        res = self._correr_traza("demo")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("`msg_q1` | ¿Formato de salida? | 2026-12-14T10:01:00Z | — | reemplazada | — | reemplazada | sin atribuir | 4m 0s | —", res.stdout)
        self.assertIn("`msg_r2` | 2026-12-14T10:05:00Z | 2026-12-14T10:05:00Z | supervisor | sin atribuir | 3m 0s | panel", res.stdout)
        self.assertIn("`msg_d3_anul` | 2026-12-14T10:03:00Z | 2026-12-14T10:03:00Z | orquestador | anulada | 2m 0s | anulada", res.stdout)
        self.assertNotIn("msg_r3_def", res.stdout)

    def test_worker_de_revision_aparece_con_rol_concilio(self):
        ruta = self.fix_dir / "task-list-run_demo.json"
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        tarea = next(t for t in datos["result"]["tasks"] if t["id"] == "task_w1_impl")
        for titulo in ("concilio del plan", "code-review del cambio", "revisión del parser"):
            with self.subTest(titulo=titulo):
                tarea["task_title"] = titulo
                ruta.write_text(json.dumps(datos), encoding="utf-8")
                res = self._correr_traza("demo")
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertIn("`term_w1` | concilio", res.stdout)

    def test_worker_con_titulo_de_arreglo_o_impl_no_es_revisor(self):
        ruta = self.fix_dir / "task-list-run_demo.json"
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        tarea = next(t for t in datos["result"]["tasks"] if t["id"] == "task_w1_impl")
        for titulo in ("arreglo revisión: vigía", "impl consulta y code-review", "ajustes del concilio"):
            with self.subTest(titulo=titulo):
                tarea["task_title"] = titulo
                ruta.write_text(json.dumps(datos), encoding="utf-8")
                res = self._correr_traza("demo")
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertIn(f"| {titulo} | `term_w1` | worker |", res.stdout)

    def _evento_codex_worker(self, handle="term_w1", worktree=None, **atributos):
        ruta = self.otel_dir / "2026-12-14.jsonl"
        evento = {
            "recibido": "2026-12-14T10:06:00Z",
            "senal": "logs",
            "servicio": "codex_cli_rs",
            "recurso": {"orca.terminal.handle": handle},
            "nombre": "codex.sse_event",
            "inicio": "2026-12-14T10:06:00Z",
            "atributos": {
                "event.kind": "response.completed",
                "input_token_count": 400,
                "output_token_count": 80,
                **atributos,
            },
        }
        if worktree:
            evento["recurso"]["orca.worktree.id"] = f"repo::{worktree}"
        with ruta.open("a", encoding="utf-8") as archivo:
            archivo.write(json.dumps(evento) + "\n")

    def test_costo_codex_aplica_tarifa_cache_a_las_entradas_cacheadas(self):
        ruta = self.fix_dir / "worker-list-run_demo.json"
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        datos["result"]["workers"][0]["projection"]["provider"] = {
            "id": genai.PROVEEDOR_CODEX, "model": "gpt-6.3-astra",
        }
        ruta.write_text(json.dumps(datos), encoding="utf-8")
        self._evento_codex_worker(cached_token_count=300)
        self._evento_codex_worker()
        res = self._correr_traza("demo")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("800 | 160 | $0.0105 (estimado)", res.stdout)

    def test_tabla_de_participantes_muestra_proveedor_desde_telemetria(self):
        ruta = self.fix_dir / "worker-list-run_demo.json"
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        del datos["result"]["workers"][0]["projection"]["provider"]
        ruta.write_text(json.dumps(datos), encoding="utf-8")
        self._evento_codex_worker(model="gpt-6.2-sol")
        res = self._correr_traza("demo")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("`term_w1` | worker | codex / gpt-6.2-sol |", res.stdout)

    def test_consumo_abarca_dos_archivos_diarios(self):
        inbox = self.fix_dir / "inbox.json"
        datos = json.loads(inbox.read_text(encoding="utf-8"))
        alta = next(m for m in datos["result"]["messages"] if m["id"] == "msg_alta_1")
        alta.update(created_at="2026-12-13T23:58:00Z", delivered_at="2026-12-13T23:58:00Z")
        inbox.write_text(json.dumps(datos), encoding="utf-8")

        ruta = self.otel_dir / "2026-12-14.jsonl"
        filas = ruta.read_text(encoding="utf-8").splitlines(keepends=True)
        ruta.write_text("".join(filas[1:]), encoding="utf-8")
        evento = json.loads(filas[0])
        evento.update(inicio="2026-12-13T23:59:50Z", recibido="2026-12-13T23:59:50Z")
        (self.otel_dir / "2026-12-13.jsonl").write_text(json.dumps(evento) + "\n", encoding="utf-8")

        res = self._correr_traza("demo")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn(
            "`term_orq_1` | orquestador | claude-code | claude-opus-5-5 | 730 | 155 | $0.0350 (medido)",
            res.stdout,
        )

    def test_reparto_precedencia_y_suma_exacta(self):
        traza = _cargar_traza()
        # Precedencia: trabajando (0..15) pisa pregunta (10..30) y quieto (25..50);
        # pregunta (15..30) pisa quieto (25..30); resto hasta 60.4s es sin_causa.
        rep = traza._particionar_tiempo(
            0.0,
            60.4,
            trabajando_ivs=[(0.0, 15.0)],
            pregunta_ivs=[(10.0, 20.0, "Denis"), (20.0, 30.0, "sin atribuir")],
            quieto_ivs=[(25.0, 40.0, "retenido"), (40.0, 50.0, "avisado")],
        )
        self.assertEqual(rep["total"], 60)
        self.assertEqual(
            rep["trabajando"] + rep["pregunta_abierta"] + rep["agente_quieto"] + rep["sin_causa"],
            rep["total"],
        )
        self.assertEqual(rep["pregunta_denis"] + rep["pregunta_sin_atribuir"], rep["pregunta_abierta"])
        self.assertEqual(rep["quieto_retenido"] + rep["quieto_avisado"], rep["agente_quieto"])
        self.assertEqual(rep["trabajando"], 15)
        self.assertEqual(rep["pregunta_abierta"], 15)
        self.assertEqual(rep["pregunta_denis"], 5)
        self.assertEqual(rep["pregunta_sin_atribuir"], 10)
        self.assertEqual(rep["agente_quieto"], 20)
        self.assertEqual(rep["quieto_retenido"], 10)
        self.assertEqual(rep["quieto_avisado"], 10)
        self.assertEqual(rep["sin_causa"], 10)

    def test_reintentos_agrupa_dispatches_por_tarea_en_un_participante(self):
        inbox_path = self.fix_dir / "inbox.json"
        inbox_data = json.loads(inbox_path.read_text(encoding="utf-8"))
        inbox_data["result"]["messages"] = [
            {
                "id": "msg_cierre_r",
                "run_id": "run_demo",
                "from_handle": "term_orq_1",
                "to_handle": "run:run_sup",
                "subject": "cierre: intent/demo/intent.md",
                "body": "resultado: terminado · abc1234",
                "type": "status",
                "thread_id": None,
                "read": 1,
                "created_at": "2026-12-14T10:08:00Z",
                "delivered_at": "2026-12-14T10:08:00Z",
            },
            {
                "id": "msg_wd_r2",
                "run_id": "run_demo",
                "from_handle": "term_r2_agy",
                "to_handle": "run:run_demo",
                "subject": "Worker done: retry",
                "body": "Listo.",
                "type": "worker_done",
                "thread_id": None,
                "payload": json.dumps({"taskId": "task_retry", "dispatchId": "ctx_r2", "outcome": "succeeded"}),
                "read": 1,
                "created_at": "2026-12-14T10:07:00Z",
                "delivered_at": "2026-12-14T10:07:00Z",
            },
            {
                "id": "msg_limit_r1",
                "run_id": "run_demo",
                "from_handle": "term_r1_codex",
                "to_handle": "run:run_demo",
                "subject": "Worker hit its usage limit",
                "body": "Codex hit its usage limit.",
                "type": "escalation",
                "thread_id": None,
                "payload": json.dumps({"taskId": "task_retry", "dispatchId": "ctx_r1", "agent": "codex", "stopReason": "errored"}),
                "read": 1,
                "created_at": "2026-12-14T10:05:30Z",
                "delivered_at": "2026-12-14T10:05:30Z",
            },
            {
                "id": "msg_alta_r",
                "run_id": "run_demo",
                "from_handle": "term_orq_1",
                "to_handle": "run:run_sup",
                "subject": "alta: intent/demo/intent.md",
                "body": "proyecto: $REPO/demo · rama: feat/demo · run: run_demo · perfil: claude-personal",
                "type": "status",
                "thread_id": None,
                "read": 1,
                "created_at": "2026-12-14T10:00:00Z",
                "delivered_at": "2026-12-14T10:00:00Z",
            },
        ]
        inbox_path.write_text(json.dumps(inbox_data), encoding="utf-8")

        (self.fix_dir / "task-list-run_demo.json").write_text(json.dumps({
            "id": "t", "ok": True,
            "result": {"tasks": [
                {
                    "id": "task_retry", "run_id": "run_demo", "parent_id": None,
                    "task_title": "impl paso 1: retry", "status": "completed",
                    "result": json.dumps({"completedBy": "term_r2_agy", "outcome": "succeeded"}),
                    "created_at": "2026-12-14 10:05:00", "completed_at": "2026-12-14T10:07:00Z",
                },
                {
                    "id": "task_retry_inbox", "run_id": "run_demo", "parent_id": None,
                    "task_title": "impl paso 2: retry sin provider", "status": "completed",
                    "result": json.dumps({"completedBy": "term_r4_agy", "outcome": "succeeded"}),
                    "created_at": "2026-12-14 10:05:10", "completed_at": "2026-12-14T10:07:30Z",
                },
            ]},
        }), encoding="utf-8")

        (self.fix_dir / "worker-list-run_demo.json").write_text(json.dumps({
            "id": "w", "ok": True,
            "result": {"workers": [
                {
                    "dispatchId": "ctx_r2", "taskId": "task_retry", "runId": "run_demo",
                    "workerState": "succeeded", "dispatchStatus": "completed",
                    "agentTerminalHandle": "term_r2_agy", "terminalState": "released",
                    "resource": {"worktreeId": f"repo::{self.repo}/demo-w1", "releaseCompletedAt": "2026-12-14 10:07:01"},
                    "projection": {"provider": {"id": "antigravity", "model": "gemini-4-hydrogen-high"}, "outcome": "succeeded"},
                },
                {
                    "dispatchId": "ctx_r1", "taskId": "task_retry", "runId": "run_demo",
                    "workerState": "stopped", "dispatchStatus": "failed",
                    "agentTerminalHandle": "term_r1_codex", "terminalState": "retained",
                    "resource": {"worktreeId": f"repo::{self.repo}/demo-w1"},
                    "projection": {"provider": {"id": "codex", "model": "gpt-6.2-sol"}, "outcome": "stopped"},
                },
                {
                    "dispatchId": "ctx_r4", "taskId": "task_retry_inbox", "runId": "run_demo",
                    "workerState": "succeeded", "dispatchStatus": "completed",
                    "agentTerminalHandle": "term_r4_agy", "terminalState": "released",
                    "resource": {"worktreeId": f"repo::{self.repo}/demo-w2", "releaseCompletedAt": "2026-12-14 10:07:31"},
                    "projection": {"provider": None, "outcome": "succeeded"},
                },
                {
                    "dispatchId": "ctx_r3", "taskId": "task_retry_inbox", "runId": "run_demo",
                    "workerState": "stopped", "dispatchStatus": "failed",
                    "agentTerminalHandle": "term_r3_unknown", "terminalState": "retained",
                    "resource": {"worktreeId": f"repo::{self.repo}/demo-w2"},
                    "projection": {"provider": None, "outcome": "stopped"},
                },
            ], "page": {"limit": 100, "total": 4, "hasMore": False, "nextCursor": None}},
        }), encoding="utf-8")
        for did, desde, hasta in (("ctx_r1", "10:05:00", "10:05:30"), ("ctx_r2", "10:05:40", "10:07:00"),
                                  ("ctx_r3", "10:05:10", "10:05:40"), ("ctx_r4", "10:05:50", "10:07:30")):
            self._fechas(did, desde, hasta)
        (self.otel_dir / "2026-12-14.jsonl").write_text("", encoding="utf-8")
        self._evento_codex_worker("term_r1_codex")

        res = self._correr_traza("demo")
        self.assertEqual(res.returncode, 0, res.stderr)
        out = res.stdout

        # Un solo participante por tarea con el dispatch que la terminó.
        self.assertIn("`term_r2_agy` | worker | antigravity / gemini-4-hydrogen-high", out)
        self.assertNotIn("term_r1_codex", out)
        self.assertEqual(out.count("worker `impl paso 1: retry`"), 1)
        self.assertIn("1 (codex: stopped)", out)
        self.assertIn(
            "`term_r2_agy` | worker | antigravity | gemini-4-hydrogen-high | 400 | 80 | $0.0016 (estimado)",
            out,
        )

        self.assertIn("`term_r4_agy` | worker", out)
        self.assertNotIn("term_r3_unknown", out)
        self.assertEqual(out.count("worker `impl paso 2: retry sin provider`"), 1)
        self.assertIn("1 (sin datos: stopped)", out)

        self._evento_codex_worker("term_r2_agy", model="gpt-6.3-astra")
        res = self._correr_traza("demo")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn(
            "`term_r2_agy` | worker | codex | gpt-6.3-astra | 800 | 160 | $0.0080 (estimado)",
            res.stdout,
        )

    def test_otro_orquestador_con_alta_en_supervisor_no_cuenta_como_consulta(self):
        inbox_path = self.fix_dir / "inbox.json"
        inbox_data = json.loads(inbox_path.read_text(encoding="utf-8"))
        inbox_data["result"]["messages"] = [
            {
                "id": "msg_cierre_o",
                "run_id": "run_demo",
                "from_handle": "term_orq_1",
                "to_handle": "run:run_sup",
                "subject": "cierre: intent/demo/intent.md",
                "body": "resultado: terminado · abc1234",
                "type": "status",
                "thread_id": None,
                "read": 1,
                "created_at": "2026-12-14T10:08:00Z",
                "delivered_at": "2026-12-14T10:08:00Z",
            },
            {
                "id": "msg_coord_otro",
                "run_id": "run_otro",
                "from_handle": "term_otro_orq",
                "to_handle": "run:run_demo",
                "subject": "coordinación: otro y demo",
                "body": "Aviso de coordinación.",
                "type": "status",
                "thread_id": None,
                "read": 1,
                "created_at": "2026-12-14T10:03:00Z",
                "delivered_at": "2026-12-14T10:03:00Z",
            },
            {
                "id": "msg_consulta_real",
                "run_id": "run_demo",
                "from_handle": "term_consulta_real",
                "to_handle": "run:run_demo",
                "subject": "8.4: diseño listo",
                "body": "Respuesta.",
                "type": "status",
                "thread_id": None,
                "read": 1,
                "created_at": "2026-12-14T10:02:00Z",
                "delivered_at": "2026-12-14T10:02:00Z",
            },
            {
                "id": "msg_alta_otro",
                "run_id": "run_otro",
                "from_handle": "term_otro_orq",
                "to_handle": "run:run_sup",
                "subject": "alta: intent/otro/intent.md",
                "body": "proyecto: $REPO/otro · rama: feat/otro · run: run_otro · perfil: claude-personal",
                "type": "status",
                "thread_id": None,
                "read": 1,
                "created_at": "2026-12-14T10:01:00Z",
                "delivered_at": "2026-12-14T10:01:00Z",
            },
            {
                "id": "msg_alta_demo",
                "run_id": "run_demo",
                "from_handle": "term_orq_1",
                "to_handle": "run:run_sup",
                "subject": "alta: intent/demo/intent.md",
                "body": "proyecto: $REPO/demo · rama: feat/demo · run: run_demo · perfil: claude-personal",
                "type": "status",
                "thread_id": None,
                "read": 1,
                "created_at": "2026-12-14T10:00:00Z",
                "delivered_at": "2026-12-14T10:00:00Z",
            },
        ]
        inbox_path.write_text(json.dumps(inbox_data), encoding="utf-8")
        (self.fix_dir / "task-list-run_demo.json").write_text(json.dumps({"id": "t", "ok": True, "result": {"tasks": []}}), encoding="utf-8")
        (self.fix_dir / "worker-list-run_demo.json").write_text(json.dumps({
            "id": "w", "ok": True, "result": {"workers": [],
            "page": {"limit": 100, "total": 0, "hasMore": False, "nextCursor": None}},
        }), encoding="utf-8")
        (self.otel_dir / "2026-12-14.jsonl").write_text("", encoding="utf-8")

        res = self._correr_traza("demo")
        self.assertEqual(res.returncode, 0, res.stderr)
        out = res.stdout

        self.assertNotIn("term_otro_orq", out)
        self.assertNotIn("intent/otro/intent.md", out)
        self.assertNotIn("`term_otro_orq` | consulta", out)
        self.assertNotIn("consulta term_otro_orq", out)
        self.assertNotIn("term_consulta_real", out)

    def test_sesion_vieja_del_supervisor_no_es_consulta_ni_lleva_tokens_al_export(self):
        traza = _cargar_traza()
        inbox_msgs = json.loads(
            (self.fix_dir / "inbox.json").read_text(encoding="utf-8").replace("$REPO", str(self.repo))
        )["result"]["messages"]

        def _msg(id_, de, a, asunto, thread=None):
            return {
                "id": id_, "run_id": "run_demo", "from_handle": de, "to_handle": a,
                "subject": asunto, "body": "x", "type": "status", "thread_id": thread,
                "read": 1, "created_at": "2026-12-14T10:02:00Z", "delivered_at": "2026-12-14T10:02:00Z",
            }

        inbox_msgs += [
            _msg("msg_preg", "term_orq_1", "run:run_sup", "pregunta: ¿seguimos?"),
            _msg("msg_resp", "term_sup_vieja", "term_orq_1", "Re: pregunta: ¿seguimos?", thread="msg_preg"),
            _msg("msg_sup_vieja", "term_sup_vieja", "run:run_demo", "aviso del supervisor"),
            _msg("msg_real", "term_consulta_real", "run:run_demo", "8.4: diseño listo"),
        ]
        for term, tokens in (("term_sup_vieja", 7771), ("term_consulta_real", 5551)):
            self._evento_codex_worker(handle=term, input_token_count=tokens, worktree=self.worktree)
        with patch.dict("os.environ", self.env, clear=False), \
             patch.object(traza, "_resolver_repo", return_value=(self.repo, self.repo, "run_sup", "term_sup")), \
             patch.object(traza.estado, "inbox", return_value=inbox_msgs), \
             patch.object(traza.estado, "orca_rows", return_value=[]), \
             patch.object(traza.estado, "git", return_value=f"worktree {self.repo}\0worktree {self.worktree}\0"), \
             patch.object(traza, "_fases_git", return_value=[]):
            modelo = traza._construir_modelo_traza("demo")

        consultas = {p["handle"] for p in modelo["participantes"] if p["rol"] == "consulta"}
        self.assertNotIn("term_sup_vieja", consultas)
        self.assertIn("term_consulta_real", consultas)
        payload = traza.construir_otlp_payload(modelo)
        spans = payload["resourceSpans"][0]["scopeSpans"][0]["spans"]
        entradas = {
            self._attrs_dict(s).get(genai.GEN_AI_USAGE_INPUT_TOKENS)
            for s in spans if s["name"] == genai.GEN_AI_OPERACION_CHAT
        }
        self.assertNotIn(7771, entradas)
        self.assertIn(5551, entradas)

    @staticmethod
    def _attrs_dict(span):
        res = {}
        for item in span.get("attributes", []):
            val = item.get("value", {})
            if "stringValue" in val:
                res[item["key"]] = val["stringValue"]
            elif "boolValue" in val:
                res[item["key"]] = val["boolValue"]
            elif "intValue" in val:
                res[item["key"]] = int(val["intValue"])
            elif "doubleValue" in val:
                res[item["key"]] = val["doubleValue"]
        return res

    def test_req7_export_demo_tokens_solo_en_chat_sin_doble_conteo_igual_a_medidas(self):
        traza = _cargar_traza()
        inbox_msgs = json.loads(
            (self.fix_dir / "inbox.json").read_text(encoding="utf-8").replace("$REPO", str(self.repo))
        )["result"]["messages"]
        tasks = json.loads((self.fix_dir / "task-list-run_demo.json").read_text(encoding="utf-8"))["result"]["tasks"]
        workers = json.loads(
            (self.fix_dir / "worker-list-run_demo.json").read_text(encoding="utf-8").replace("$REPO", str(self.repo))
        )["result"]["workers"]
        with patch.dict("os.environ", self.env, clear=False), \
             patch.object(traza, "_resolver_repo", return_value=(self.repo, self.repo, "run_sup", "term_sup")), \
             patch.object(traza.estado, "inbox", return_value=inbox_msgs), \
             patch.object(
                 traza.estado, "orca_rows",
                 side_effect=lambda *args, **kw: (
                     tasks if args[:2] == ("orchestration", "task-list")
                     else workers if args[:2] == ("orchestration", "worker-list")
                     else []
                 ),
             ), \
             patch.object(traza.estado, "git", return_value=f"worktree {self.repo}\0worktree {self.worktree}\0"), \
             patch.object(traza, "_fases_git", return_value=[]):
            modelo = traza._construir_modelo_traza("demo")

        payload = traza.construir_otlp_payload(modelo)
        spans = payload["resourceSpans"][0]["scopeSpans"][0]["spans"]

        no_chat = [s for s in spans if s["name"] != genai.GEN_AI_OPERACION_CHAT]
        for sp in no_chat:
            attrs = self._attrs_dict(sp)
            self.assertNotIn(genai.GEN_AI_USAGE_INPUT_TOKENS, attrs, sp["name"])
            self.assertNotIn(genai.GEN_AI_USAGE_CACHE_READ_INPUT_TOKENS, attrs, sp["name"])
            self.assertNotIn(genai.GEN_AI_USAGE_OUTPUT_TOKENS, attrs, sp["name"])
            self.assertNotIn(genai.GEN_AI_USAGE_COST, attrs, sp["name"])

        chat_spans = [s for s in spans if s["name"] == genai.GEN_AI_OPERACION_CHAT]
        self.assertGreater(len(chat_spans), 0)
        caches_presentes = []
        for sp in chat_spans:
            attrs = self._attrs_dict(sp)
            self.assertEqual(attrs.get("orca.task.tipo"), "sin_tarea")
            self.assertIs(attrs.get("orca.vuelta"), False)
            if genai.GEN_AI_USAGE_CACHE_READ_INPUT_TOKENS in attrs:
                caches_presentes.append(attrs[genai.GEN_AI_USAGE_CACHE_READ_INPUT_TOKENS])
        self.assertEqual(caches_presentes, [400])

        inbox_msgs = json.loads((self.fix_dir / "inbox.json").read_text(encoding="utf-8"))["result"]["messages"]
        tasks = json.loads((self.fix_dir / "task-list-run_demo.json").read_text(encoding="utf-8"))["result"]["tasks"]
        workers = json.loads((self.fix_dir / "worker-list-run_demo.json").read_text(encoding="utf-8").replace("$REPO", str(self.repo)))["result"]["workers"]
        rep_medidas = medidas.medir_run(
            "run_demo",
            mensajes_globales=[
                {**m, "body": m["body"].replace("$REPO", str(self.repo))} if isinstance(m.get("body"), str) else m
                for m in inbox_msgs
            ],
            tasks=tasks,
            workers=workers,
            otel_dir=self.otel_dir,
            repo_worktrees={str(self.repo.resolve()), str(self.worktree.resolve())},
            root_path=self.repo,
            sup_terminal="term_sup",
            supervisor_run="run_sup",
        )
        total_in_medidas = rep_medidas["tokens"]["entrada_nueva"] + rep_medidas["tokens"]["cache_leida"]
        total_cache_medidas = rep_medidas["tokens"]["cache_leida"]
        total_out_medidas = rep_medidas["tokens"]["salida"]
        total_in_payload = sum(self._attrs_dict(s).get(genai.GEN_AI_USAGE_INPUT_TOKENS, 0) for s in spans)
        total_cache_payload = sum(self._attrs_dict(s).get(genai.GEN_AI_USAGE_CACHE_READ_INPUT_TOKENS, 0) for s in spans)
        total_out_payload = sum(self._attrs_dict(s).get(genai.GEN_AI_USAGE_OUTPUT_TOKENS, 0) for s in spans)
        total_cost_payload = sum(self._attrs_dict(s).get(genai.GEN_AI_USAGE_COST, 0.0) for s in spans)
        self.assertIn(genai.GEN_AI_USAGE_COST, genai.ATRIBUTOS_GEN_AI)
        self.assertEqual(total_in_payload, total_in_medidas)
        self.assertEqual(total_cache_payload, total_cache_medidas)
        self.assertEqual(total_out_payload, total_out_medidas)
        self.assertAlmostEqual(total_cost_payload, rep_medidas["costo_usd"])

    def test_req7_export_tarea_vuelta_intentos_anteriores_y_colector(self):
        inbox_path = self.fix_dir / "inbox.json"
        inbox_data = json.loads(inbox_path.read_text(encoding="utf-8"))
        inbox_data["result"]["messages"] = [
            {
                "id": "msg_cierre_exp",
                "run_id": "run_demo",
                "from_handle": "term_orq_1",
                "to_handle": "run:run_sup",
                "subject": "cierre: intent/demo/intent.md",
                "body": "resultado: terminado · abc1234",
                "type": "status",
                "thread_id": None,
                "read": 1,
                "created_at": "2026-12-14T10:20:00Z",
                "delivered_at": "2026-12-14T10:20:00Z",
            },
            {
                "id": "msg_alta_exp",
                "run_id": "run_demo",
                "from_handle": "term_orq_1",
                "to_handle": "run:run_sup",
                "subject": "alta: intent/demo/intent.md",
                "body": "proyecto: $REPO/demo · rama: feat/demo · run: run_demo · perfil: claude-personal",
                "type": "status",
                "thread_id": None,
                "read": 1,
                "created_at": "2026-12-14T10:00:00Z",
                "delivered_at": "2026-12-14T10:00:00Z",
            },
        ]
        inbox_path.write_text(json.dumps(inbox_data), encoding="utf-8")

        tasks = [
            {"id": "p1", "run_id": "run_demo", "parent_id": None, "task_title": "paso 1: uno",
             "status": "completed", "result": "aceptado: p1_c · abc",
             "created_at": "2026-12-14T10:01:00Z", "completed_at": "2026-12-14T10:04:00Z"},
            {"id": "p1_c", "run_id": "run_demo", "parent_id": "p1", "task_title": "impl paso 1",
             "status": "completed", "created_at": "2026-12-14T10:01:10Z", "completed_at": "2026-12-14T10:03:50Z",
             "dispatch_id": "d_p1_2"},
            {"id": "p2", "run_id": "run_demo", "parent_id": None, "task_title": "paso 2: dos",
             "status": "completed", "result": "aceptado: p2_arr · def",
             "created_at": "2026-12-14T10:04:10Z", "completed_at": "2026-12-14T10:07:00Z"},
            {"id": "p2_arr", "run_id": "run_demo", "parent_id": "p2", "task_title": "arreglo paso 2: fix",
             "status": "completed", "created_at": "2026-12-14T10:04:20Z", "completed_at": "2026-12-14T10:06:50Z",
             "dispatch_id": "d_p2_arr"},
            {"id": "p3", "run_id": "run_demo", "parent_id": None, "task_title": "paso 3: tres",
             "status": "in_progress", "result": None,
             "created_at": "2026-12-14T10:07:10Z", "completed_at": None},
            {"id": "p3_c", "run_id": "run_demo", "parent_id": "p3", "task_title": "impl paso 3",
             "status": "in_progress", "created_at": "2026-12-14T10:07:20Z", "completed_at": None,
             "dispatch_id": "d_p3_2"},
            {"id": "pf1", "run_id": "run_demo", "parent_id": None, "task_title": "prueba final",
             "status": "completed",
             "result": json.dumps({"body": "prueba final: falla · commit abc123\n- pytest -> exit 1"}),
             "created_at": "2026-12-14T10:10:00Z", "completed_at": "2026-12-14T10:12:00Z",
             "dispatch_id": "d_pf1"},
            {"id": "pf1_arr", "run_id": "run_demo", "parent_id": "pf1", "task_title": "arreglo prueba final: fix",
             "status": "completed", "created_at": "2026-12-14T10:12:10Z", "completed_at": "2026-12-14T10:14:00Z",
             "dispatch_id": "d_pf1_arr"},
            {"id": "arr_raiz", "run_id": "run_demo", "parent_id": None, "task_title": "arreglo: suelto",
             "status": "completed", "created_at": "2026-12-14T10:14:10Z", "completed_at": "2026-12-14T10:14:50Z",
             "dispatch_id": "d_arr_raiz"},
        ]
        workers = [
            {"dispatchId": "d_p1_1", "taskId": "p1_c", "runId": "run_demo", "agentTerminalHandle": "term_p1_d1",
             "dispatchStatus": "failed", "workerState": "stopped",
             "resource": {"worktreeId": f"repo::{self.repo}/demo-p1"},
             "projection": {"provider": {"id": "codex", "model": "gpt-6.2-sol"}, "outcome": "stopped"}},
            {"dispatchId": "d_p1_2", "taskId": "p1_c", "runId": "run_demo", "agentTerminalHandle": "term_p1_d2",
             "dispatchStatus": "completed", "workerState": "succeeded",
             "resource": {"worktreeId": f"repo::{self.repo}/demo-p1"},
             "projection": {"provider": {"id": "codex", "model": "gpt-6.2-sol"}, "outcome": "succeeded"}},
            {"dispatchId": "d_p2_arr", "taskId": "p2_arr", "runId": "run_demo", "agentTerminalHandle": "term_p2_arr",
             "dispatchStatus": "completed", "workerState": "succeeded",
             "resource": {"worktreeId": f"repo::{self.repo}/demo-p2"},
             "projection": {"provider": {"id": "codex", "model": "gpt-6.2-sol"}, "outcome": "succeeded"}},
            {"dispatchId": "d_p3_1", "taskId": "p3_c", "runId": "run_demo", "agentTerminalHandle": "term_p3_d1",
             "dispatchStatus": "failed", "workerState": "stopped",
             "resource": {"worktreeId": f"repo::{self.repo}/demo-p3"},
             "projection": {"provider": {"id": "codex", "model": "gpt-6.2-sol"}, "outcome": "stopped"}},
            {"dispatchId": "d_p3_2", "taskId": "p3_c", "runId": "run_demo", "agentTerminalHandle": "term_p3_d2",
             "dispatchStatus": "dispatched", "workerState": "working",
             "resource": {"worktreeId": f"repo::{self.repo}/demo-p3"},
             "projection": {"provider": {"id": "codex", "model": "gpt-6.2-sol"}, "outcome": "in_progress"}},
            {"dispatchId": "d_pf1", "taskId": "pf1", "runId": "run_demo", "agentTerminalHandle": "term_pf1",
             "dispatchStatus": "completed", "workerState": "succeeded",
             "resource": {"worktreeId": f"repo::{self.repo}/demo-pf1"},
             "projection": {"provider": {"id": "codex", "model": "gpt-6.2-sol"}, "outcome": "succeeded"}},
            {"dispatchId": "d_pf1_arr", "taskId": "pf1_arr", "runId": "run_demo", "agentTerminalHandle": "term_pf1_arr",
             "dispatchStatus": "completed", "workerState": "succeeded",
             "resource": {"worktreeId": f"repo::{self.repo}/demo-pf1a"},
             "projection": {"provider": {"id": "codex", "model": "gpt-6.2-sol"}, "outcome": "succeeded"}},
            {"dispatchId": "d_arr_raiz", "taskId": "arr_raiz", "runId": "run_demo", "agentTerminalHandle": "term_arr_raiz",
             "dispatchStatus": "completed", "workerState": "succeeded",
             "resource": {"worktreeId": f"repo::{self.repo}/demo-arr"},
             "projection": {"provider": {"id": "codex", "model": "gpt-6.2-sol"}, "outcome": "succeeded"}},
        ]
        (self.fix_dir / "task-list-run_demo.json").write_text(
            json.dumps({"id": "t", "ok": True, "result": {"tasks": tasks}}), encoding="utf-8"
        )
        (self.fix_dir / "worker-list-run_demo.json").write_text(
            json.dumps({"id": "w", "ok": True, "result": {"workers": workers, "page": {"limit": 100, "total": len(workers), "hasMore": False, "nextCursor": None}}}),
            encoding="utf-8",
        )

        def _ev_cx(ts, term, inp, out, *, cache=None, cost=None):
            atributos = {
                "conversation.id": f"c_{term}",
                "model": "gpt-6.2-sol",
                "input_token_count": inp,
                "output_token_count": out,
            }
            if cache is not None:
                atributos["cached_token_count"] = cache
            if cost is not None:
                atributos["cost_usd"] = cost
            return json.dumps({
                "recibido": ts, "senal": "logs", "servicio": "codex_cli_rs",
                "recurso": {"service.name": "codex_cli_rs", "orca.terminal.handle": term},
                "nombre": "codex.sse_event", "inicio": ts,
                "atributos": atributos,
            })

        (self.otel_dir / "2026-12-14.jsonl").write_text("\n".join([
            _ev_cx("2026-12-14T10:00:30Z", "term_orq_1", 100, 10),
            # Paso 1 aceptado con intento anterior parado -> no es vuelta, pero sus tokens sí se exportan
            _ev_cx("2026-12-14T10:02:00Z", "term_p1_d1", 150, 15),
            _ev_cx("2026-12-14T10:03:00Z", "term_p1_d2", 200, 20, cache=50, cost=0.02),
            # Paso 2 arreglo -> vuelta
            _ev_cx("2026-12-14T10:05:00Z", "term_p2_arr", 300, 30),
            # Paso 3 no aceptado con intento anterior parado -> vuelta en ambos intentos
            _ev_cx("2026-12-14T10:08:00Z", "term_p3_d1", 400, 40),
            _ev_cx("2026-12-14T10:09:00Z", "term_p3_d2", 500, 50),
            # Prueba final fallida + su arreglo hijo -> vuelta en ambos
            _ev_cx("2026-12-14T10:11:00Z", "term_pf1", 600, 60),
            _ev_cx("2026-12-14T10:13:00Z", "term_pf1_arr", 700, 70),
            # Arreglo sin padre -> vuelta con tipo arreglo_sin_padre
            _ev_cx("2026-12-14T10:14:30Z", "term_arr_raiz", 250, 25),
            # Supervisor y sin atribuir quedan fuera del payload
            _ev_cx("2026-12-14T10:15:00Z", "term_sup", 999, 99),
        ]) + "\n", encoding="utf-8")

        colector_out = self.base / "colector_req7"
        proc = subprocess.Popen(
            [sys.executable, str(COLECTOR_PATH)],
            env=dict(self.env, SUPERVISAR_OTEL_PORT="0", SUPERVISAR_OTEL_DIR=str(colector_out), PYTHONUNBUFFERED="1"),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        port = None
        for linea in proc.stderr:
            dato = json.loads(linea)
            if dato.get("event") == "colector.start":
                port = dato["port"]
                break
        self.assertIsNotNone(port)
        try:
            res = self._correr_traza("demo", "--exportar", extra_env={"SUPERVISAR_OTEL_PORT": str(port)})
            self.assertEqual(res.returncode, 0, res.stderr)
        finally:
            if proc.poll() is None:
                proc.send_signal(signal.SIGTERM)
            proc.communicate(timeout=5)

        archivos = list(colector_out.glob("*.jsonl"))
        self.assertEqual(len(archivos), 1)
        exportados = [json.loads(line) for line in archivos[0].read_text(encoding="utf-8").splitlines()]
        chats = [r for r in exportados if r["nombre"] == genai.GEN_AI_OPERACION_CHAT]
        no_chats = [r for r in exportados if r["nombre"] != genai.GEN_AI_OPERACION_CHAT]

        # Ningún span no-chat tiene tokens ni costo
        for r in no_chats:
            self.assertNotIn(genai.GEN_AI_USAGE_INPUT_TOKENS, r["atributos"], r["nombre"])
            self.assertNotIn(genai.GEN_AI_USAGE_CACHE_READ_INPUT_TOKENS, r["atributos"], r["nombre"])
            self.assertNotIn(genai.GEN_AI_USAGE_OUTPUT_TOKENS, r["atributos"], r["nombre"])
            self.assertNotIn(genai.GEN_AI_USAGE_COST, r["atributos"], r["nombre"])

        # Todos los chat (incluidos intentos anteriores term_p1_d1 y term_p3_d1) fueron preservados por el colector
        self.assertEqual(len(chats), 9)
        por_in = {r["atributos"][genai.GEN_AI_USAGE_INPUT_TOKENS]: r["atributos"] for r in chats}
        self.assertEqual(por_in[200][genai.GEN_AI_USAGE_CACHE_READ_INPUT_TOKENS], 50)
        self.assertAlmostEqual(por_in[200][genai.GEN_AI_USAGE_COST], 0.02)
        self.assertNotIn(genai.GEN_AI_USAGE_CACHE_READ_INPUT_TOKENS, por_in[300])
        self.assertNotIn(genai.GEN_AI_USAGE_COST, por_in[300])
        self.assertEqual(por_in[100]["orca.task.tipo"], "sin_tarea")
        self.assertIs(por_in[100]["orca.vuelta"], False)
        self.assertEqual(por_in[150]["orca.task.id"], "p1_c")
        self.assertEqual(por_in[150]["orca.task.tipo"], "construccion")
        self.assertIs(por_in[150]["orca.vuelta"], False)
        self.assertEqual(por_in[250]["orca.task.id"], "arr_raiz")
        self.assertEqual(por_in[250]["orca.task.tipo"], "arreglo_sin_padre")
        self.assertIs(por_in[250]["orca.vuelta"], True)
        self.assertEqual(por_in[250]["orca.vuelta.motivo"], "arreglo_sin_padre")
        self.assertEqual(por_in[300]["orca.task.id"], "p2_arr")
        self.assertEqual(por_in[300]["orca.task.tipo"], "arreglo")
        self.assertIs(por_in[300]["orca.vuelta"], True)
        self.assertEqual(por_in[300]["orca.vuelta.motivo"], "arreglo")
        self.assertEqual(por_in[400]["orca.task.id"], "p3_c")
        self.assertIs(por_in[400]["orca.vuelta"], True)
        self.assertEqual(por_in[400]["orca.vuelta.motivo"], "worker_parado_o_relanzado")
        self.assertEqual(por_in[700]["orca.task.id"], "pf1_arr")
        self.assertEqual(por_in[700]["orca.task.tipo"], "arreglo_prueba_final")
        self.assertIs(por_in[700]["orca.vuelta"], True)
        self.assertEqual(por_in[700]["orca.vuelta.motivo"], "prueba_final_fallida")

        # Suma total y suma de vueltas coinciden con medidas
        inbox_msgs = [
            {**m, "body": m["body"].replace("$REPO", str(self.repo))} if isinstance(m.get("body"), str) else m
            for m in inbox_data["result"]["messages"]
        ]
        rep_medidas = medidas.medir_run(
            "run_demo",
            mensajes_globales=inbox_msgs,
            tasks=tasks,
            workers=workers,
            otel_dir=self.otel_dir,
            repo_worktrees={str(self.repo.resolve()), str(self.worktree.resolve())},
            root_path=self.repo,
            sup_terminal="term_sup",
            supervisor_run="run_sup",
        )
        sum_in = sum(r["atributos"][genai.GEN_AI_USAGE_INPUT_TOKENS] for r in chats)
        sum_cache = sum(r["atributos"].get(genai.GEN_AI_USAGE_CACHE_READ_INPUT_TOKENS, 0) for r in chats)
        sum_out = sum(r["atributos"][genai.GEN_AI_USAGE_OUTPUT_TOKENS] for r in chats)
        self.assertEqual(sum_in, rep_medidas["tokens"]["entrada_nueva"] + rep_medidas["tokens"]["cache_leida"])
        self.assertEqual(sum_cache, rep_medidas["tokens"]["cache_leida"])
        self.assertEqual(sum_out, rep_medidas["tokens"]["salida"])

        sum_vueltas_in = sum(
            r["atributos"][genai.GEN_AI_USAGE_INPUT_TOKENS]
            for r in chats
            if r["atributos"].get("orca.vuelta") is True
        )
        sum_vueltas_out = sum(
            r["atributos"][genai.GEN_AI_USAGE_OUTPUT_TOKENS]
            for r in chats
            if r["atributos"].get("orca.vuelta") is True
        )
        self.assertEqual(
            sum_vueltas_in,
            rep_medidas["vueltas"]["tokens"]["entrada_nueva"] + rep_medidas["vueltas"]["tokens"]["cache_leida"],
        )
        self.assertEqual(sum_vueltas_out, rep_medidas["vueltas"]["tokens"]["salida"])

    def _metricas_codex(self, *turnos):
        """Líneas como las deja el colector: (terminal, modelo, entrada, caché, salida)."""
        (self.otel_dir / "2026-12-14.jsonl").write_text("".join(
            json.dumps({
                "recibido": "2026-12-14T10:06:00Z", "senal": "metrics", "servicio": "codex_exec",
                "recurso": {"orca.terminal.handle": handle}, "nombre": "codex.turn.token_usage",
                "inicio": None, "fin": "2026-12-14T10:06:00Z", "valor": None,
                "atributos": {"model": modelo, "input_token_count": entrada,
                              "cached_token_count": cache, "output_token_count": salida},
            }) + "\n"
            for handle, modelo, entrada, cache, salida in turnos
        ), encoding="utf-8")

    def _salida_traza(self):
        res = self._correr_traza("demo")
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout

    def test_codex_revision_sin_tarifa_queda_parcial_y_no_cambia_el_modelo(self):
        self._metricas_codex(("term_w1", "gpt-6.2-sol", 200, 20, 40),
                             ("term_w1", "codex-auto-review", 400, 40, 80))
        out = self._salida_traza()
        self.assertIn("| codex | gpt-6.2-sol | 600 | 120 | $0.0008 (estimado, parcial)", out)
        self.assertIn("- sin tarifa para codex-auto-review", out)

    def test_codex_cada_modelo_a_su_tarifa(self):
        self._metricas_codex(("term_w1", "gpt-6.3-astra", 400, 40, 80),
                             ("term_w1", "gpt-6.2-sol", 200, 20, 40))
        out = self._salida_traza()
        self.assertIn("| codex | gpt-6.3-astra | 600 | 120 | $0.0069 (estimado)", out)
        self.assertNotIn("sin tarifa para", out)

    def test_codex_reintento_parcial_sigue_parcial(self):
        ruta = self.fix_dir / "worker-list-run_demo.json"
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        previo = json.loads(json.dumps(datos["result"]["workers"][0]))
        previo.update(dispatchId="ctx_previo", agentTerminalHandle="term_previo",
                      workerState="stopped", dispatchStatus="failed", projection={"outcome": "stopped"})
        previo.pop("resource", None)
        datos["result"]["workers"].append(previo)
        datos["result"]["page"]["total"] = len(datos["result"]["workers"])
        ruta.write_text(json.dumps(datos), encoding="utf-8")
        self._metricas_codex(("term_w1", "gpt-6.2-sol", 200, 20, 40),
                             ("term_previo", "gpt-6.2-sol", 200, 20, 40),
                             ("term_previo", "codex-auto-review", 400, 40, 80))
        self.assertIn("| 800 | 160 | $0.0015 (estimado, parcial)", self._salida_traza())

    def test_codex_dos_terminales_no_se_mezclan(self):
        self._metricas_codex(("term_w1", "gpt-6.2-sol", 200, 20, 40),
                             ("term_orq_2", "gpt-6.3-astra", 400, 40, 80))
        out = self._salida_traza()
        self.assertIn("| codex | gpt-6.2-sol | 200 | 40 | $0.0008 (estimado) |", out)
        self.assertIn("| codex | gpt-6.3-astra | 400 | 80 | $0.0061 (estimado) |", out)

    def _codex(self, nombre, recibido="2026-12-14T10:06:00Z", handle="term_w1", inicio=None, fin=None,
               valor=None, **atributos):
        """Agrega una línea de métricas de Codex como la deja el colector."""
        with (self.otel_dir / "2026-12-14.jsonl").open("a", encoding="utf-8") as archivo:
            archivo.write(json.dumps({
                "recibido": recibido, "senal": "metrics", "servicio": "codex_exec",
                "recurso": {"orca.terminal.handle": handle}, "nombre": nombre,
                "inicio": inicio, "fin": fin or recibido, "valor": valor,
                "atributos": {"model": "gpt-6.2-sol", **atributos},
            }) + "\n")

    def _tokens_codex(self, entrada=200, salida=40, **kwargs):
        self._codex(genai.METRICA_TOKENS_CODEX, input_token_count=entrada, output_token_count=salida, **kwargs)

    def _duracion_codex(self, ms=900, **kwargs):
        self._codex("codex.turn.e2e_duration_ms", valor=ms, **kwargs)

    def test_codex_terminal_reutilizada_cada_tarea_cobra_lo_suyo(self):
        ruta = self.fix_dir / "task-list-run_demo.json"
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        segunda = dict(datos["result"]["tasks"][1], id="task_w2", task_title="impl paso 2: cli",
                       display_name="impl paso 2: cli", dispatch_id="ctx_w2",
                       created_at="2026-12-14 10:07:10", completed_at="2026-12-14T10:07:40Z")
        datos["result"]["tasks"].append(segunda)
        ruta.write_text(json.dumps(datos), encoding="utf-8")
        ruta = self.fix_dir / "worker-list-run_demo.json"
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        segundo = json.loads(json.dumps(datos["result"]["workers"][0]))
        segundo.update(dispatchId="ctx_w2", taskId="task_w2")
        datos["result"]["workers"].append(segundo)
        datos["result"]["page"]["total"] = 2
        ruta.write_text(json.dumps(datos), encoding="utf-8")
        self._fechas("ctx_w2", "10:07:10", "10:07:40")
        self._metricas_codex()
        self._tokens_codex(200, 40, recibido="2026-12-14T10:07:03Z")
        self._tokens_codex(400, 80, recibido="2026-12-14T10:07:45Z")
        filas = [l for l in self._salida_traza().splitlines() if l.startswith("| impl paso") and "codex" in l]
        self.assertEqual(len(filas), 2, filas)
        self.assertIn("impl paso 1", filas[0])
        self.assertIn("| 200 | 40 |", filas[0])
        self.assertIn("| 400 | 80 |", filas[1])

    def test_codex_tokens_en_dos_senales_usa_una_y_avisa_parcial(self):
        self._metricas_codex(("term_w1", "gpt-6.2-sol", 200, 20, 40))
        self._evento_codex_worker(model="gpt-6.2-sol")
        self.assertRegex(self._salida_traza(), r"\| 400 \| 80 \| \$[0-9.]+ \(estimado, parcial\)")

    def test_codex_turno_completo_en_envios_separados_no_es_parcial(self):
        self._metricas_codex()
        self._duracion_codex(recibido="2026-12-14T10:06:00Z")
        self._tokens_codex(recibido="2026-12-14T10:06:05Z")
        self.assertIn("| 200 | 40 | $0.0008 (estimado) |", self._salida_traza())

    def test_codex_turno_interrumpido_deja_el_total_parcial(self):
        self._metricas_codex()
        self._duracion_codex(recibido="2026-12-14T10:05:30Z")
        self._tokens_codex(recibido="2026-12-14T10:05:30Z")
        self._duracion_codex(recibido="2026-12-14T10:06:30Z")
        self.assertIn("| 200 | 40 | $0.0008 (estimado, parcial) |", self._salida_traza())

    def test_codex_solo_interrumpido_dice_sin_datos(self):
        self._metricas_codex()
        self._duracion_codex()
        out = self._salida_traza()
        self.assertIn("| sin datos | sin datos | sin datos | 900 ms |", out)
        self.assertIn("Consumo total", out)
        self.assertIn("parcial", out)
        self.assertNotIn("estimado, parcial", out)

    def test_codex_reintento_interrumpido_deja_el_total_parcial(self):
        ruta = self.fix_dir / "worker-list-run_demo.json"
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        previo = json.loads(json.dumps(datos["result"]["workers"][0]))
        previo.update(dispatchId="ctx_previo", agentTerminalHandle="term_previo",
                      workerState="stopped", dispatchStatus="failed", projection={"outcome": "stopped"})
        previo.pop("resource", None)
        datos["result"]["workers"].append(previo)
        datos["result"]["page"]["total"] = 2
        ruta.write_text(json.dumps(datos), encoding="utf-8")
        self._metricas_codex(("term_w1", "gpt-6.2-sol", 200, 20, 40))
        self._duracion_codex(handle="term_previo")
        self.assertIn("| 200 | 40 | $0.0008 (estimado, parcial) |", self._salida_traza())

    def test_codex_la_reaccion_se_mide_desde_el_inicio_del_turno(self):
        inbox = self.fix_dir / "inbox.json"
        datos = json.loads(inbox.read_text(encoding="utf-8"))
        mensaje = dict(datos["result"]["messages"][0], id="msg_lat", from_handle="term_orq_1",
                       to_handle="term_w1", subject="seguí", body="seguí", sequence=200,
                       created_at="2026-12-14T10:05:30Z", delivered_at="2026-12-14T10:05:30Z")
        datos["result"]["messages"].append(mensaje)
        inbox.write_text(json.dumps(datos), encoding="utf-8")
        self._metricas_codex()
        # El inicio de la línea es el de la ventana de exportación, no el del turno.
        ventana = {"recibido": "2026-12-14T10:06:30Z", "inicio": "2026-12-14T10:06:25Z"}
        self._duracion_codex(60000, **ventana)
        self._tokens_codex(**ventana)
        traza = _cargar_traza()
        with patch.dict("os.environ", self.env, clear=False), \
             patch.object(traza, "_resolver_repo", return_value=(self.repo, self.repo, "run_sup", "term_sup")):
            modelo = traza._construir_modelo_traza("demo")
        self.assertEqual(
            [e["avisado_s"] for e in modelo["esperas_mensajes"] if e["id"] == "msg_lat" and e["avisado_s"]], [])

    def test_codex_sin_eventos_dice_sin_datos(self):
        self._metricas_codex()
        ruta = self.fix_dir / "worker-list-run_demo.json"
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        datos["result"]["workers"][0]["projection"]["provider"] = {"id": "codex", "model": "gpt-6.2-sol"}
        ruta.write_text(json.dumps(datos), encoding="utf-8")
        self.assertIn("| codex | gpt-6.2-sol | sin datos | sin datos | sin datos |", self._salida_traza())

    def test_recientes_json_abierto_cerrado_6_dias_archivado_y_excluye_8_dias(self):
        from datetime import timedelta
        ahora = datetime.now(timezone.utc).replace(microsecond=0)
        ts = lambda delta: (ahora + delta).strftime("%Y-%m-%dT%H:%M:%SZ")

        def _msg(mid, run_id, de, a, asunto, cuerpo, creado, seq):
            return {
                "id": mid, "run_id": run_id, "delivery_contract": "current_delivery",
                "from_handle": de, "to_handle": a, "subject": asunto, "body": cuerpo,
                "type": "status", "priority": "normal", "thread_id": None, "payload": None,
                "read": 1, "sequence": seq, "created_at": creado, "delivered_at": creado,
            }

        # Intent archivado en disco (cerrado hace 6 días)
        arch_dir = self.repo / "intent/archivo/arch6"
        arch_dir.mkdir(parents=True)
        (arch_dir / "intent.md").write_text("# Archivado\nEstado: aceptado\n", encoding="utf-8")
        # Worktree del abierto
        wt_abierto = self.repo / "abierto"
        wt_abierto.mkdir()

        mensajes = [
            _msg("m_old_a", "run_abierto_viejo", "term_old", "run:run_sup",
                 "alta: intent/abierto/intent.md",
                 f"proyecto: {wt_abierto} · rama: feat/abierto · run: run_abierto_viejo · perfil: claude",
                 ts(timedelta(days=-3)), 1),
            _msg("m_old_c", "run_abierto_viejo", "term_old", "run:run_sup",
                 "cierre: intent/abierto/intent.md", "resultado: terminado · " + "a" * 40,
                 ts(timedelta(days=-2)), 2),
            _msg("m_ab_a", "run_abierto", "term_ab", "run:run_sup",
                 "alta: intent/abierto/intent.md",
                 f"proyecto: {wt_abierto} · rama: feat/abierto · run: run_abierto · perfil: claude",
                 ts(timedelta(hours=-2)), 3),
            _msg("m_arch_a", "run_arch6", "term_arch", "run:run_sup",
                 "alta: intent/arch6/intent.md",
                 f"proyecto: {self.repo}/arch6 · rama: feat/arch6 · run: run_arch6 · perfil: claude",
                 ts(timedelta(days=-7)), 4),
            _msg("m_arch_c", "run_arch6", "term_arch", "run:run_sup",
                 "cierre: intent/arch6/intent.md", "resultado: terminado · " + "b" * 40,
                 ts(timedelta(days=-6)), 5),
            _msg("m_aban_a", "run_aband3", "term_aban", "run:run_sup",
                 "alta: intent/aband3/intent.md",
                 f"proyecto: {self.repo}/aband3 · rama: feat/aband3 · run: run_aband3 · perfil: claude",
                 ts(timedelta(days=-4)), 6),
            _msg("m_aban_c", "run_aband3", "term_aban", "run:run_sup",
                 "cierre: intent/aband3/intent.md", "resultado: abandonado",
                 ts(timedelta(days=-3)), 7),
            _msg("m_v8_a", "run_viejo8", "term_v8", "run:run_sup",
                 "alta: intent/viejo8/intent.md",
                 f"proyecto: {self.repo}/viejo8 · rama: feat/viejo8 · run: run_viejo8 · perfil: claude",
                 ts(timedelta(days=-9)), 8),
            _msg("m_v8_c", "run_viejo8", "term_v8", "run:run_sup",
                 "cierre: intent/viejo8/intent.md", "resultado: terminado · " + "c" * 40,
                 ts(timedelta(days=-8)), 9),
        ]
        (self.fix_dir / "inbox.json").write_text(json.dumps({
            "id": "fix", "ok": True, "result": {"messages": mensajes, "count": len(mensajes)},
        }), encoding="utf-8")
        (self.fix_dir / "terminal-list.json").write_text(json.dumps({
            "id": "fix", "ok": True, "result": {"terminals": [
                {"handle": "term_sup", "worktreePath": str(self.repo)},
                {"handle": "term_ab", "worktreePath": str(wt_abierto)},
            ]},
        }), encoding="utf-8")
        for run_id in ("run_abierto", "run_abierto_viejo", "run_arch6", "run_aband3", "run_viejo8"):
            (self.fix_dir / f"task-list-{run_id}.json").write_text(json.dumps({
                "id": "t", "ok": True, "result": {"tasks": []},
            }), encoding="utf-8")

        res = self._correr_traza("--recientes", "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual(set(data.keys()), {"version", "trabajos"})
        self.assertEqual(data["version"], 1)
        for item in data["trabajos"]:
            self.assertEqual(set(item.keys()), {"run", "intent", "estado", "cerrado"})
        por_run = {item["run"]: item for item in data["trabajos"]}
        self.assertEqual(set(por_run.keys()), {"run_abierto", "run_arch6", "run_aband3"})
        self.assertEqual(por_run["run_abierto"]["intent"], "intent/abierto/intent.md")
        self.assertEqual(por_run["run_abierto"]["estado"], "abierto")
        self.assertIsNone(por_run["run_abierto"]["cerrado"])
        self.assertEqual(por_run["run_arch6"]["estado"], "terminado")
        self.assertEqual(por_run["run_arch6"]["cerrado"], ts(timedelta(days=-6)))
        self.assertEqual(por_run["run_aband3"]["estado"], "abandonado")
        self.assertEqual(por_run["run_aband3"]["cerrado"], ts(timedelta(days=-3)))

    def test_recientes_json_sin_supervisor_devuelve_lista_vacia(self):
        sin_sup = self.base / "sin_sup"
        sin_sup.mkdir()
        self._git(sin_sup, "init", "-q", "-b", "main")
        self._git(sin_sup, "config", "user.name", "Fixture")
        self._git(sin_sup, "config", "user.email", "fixture@example.test")
        (sin_sup / "README.md").write_text("x\n", encoding="utf-8")
        self._git(sin_sup, "add", "README.md")
        self._git(sin_sup, "commit", "-qm", "init", date="2026-12-14T10:00:00Z")

        res = self._correr_traza("--recientes", "--json", cwd=sin_sup)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout), {"version": 1, "trabajos": []})

    def test_json_claves_contrato_y_paridad_con_markdown(self):
        res_md = self._correr_traza("intent/demo/intent.md")
        res_js = self._correr_traza("intent/demo/intent.md", "--json")
        self.assertEqual(res_md.returncode, 0, res_md.stderr)
        self.assertEqual(res_js.returncode, 0, res_js.stderr)
        data = json.loads(res_js.stdout)

        # Exact keys from decisiones/1-contrato-de-la-linea.md
        self.assertEqual(set(data.keys()), {
            "version", "run", "intent", "trace_id", "estado", "calculado", "inicio",
            "duracion_s", "fase_actual", "fases", "tiempos", "consumo", "marcas", "agentes", "incompleto",
        })
        self.assertEqual(data["version"], 1)
        self.assertEqual(data["run"], "run_demo")
        self.assertEqual(data["intent"], "intent/demo/intent.md")
        self.assertEqual(data["estado"], "terminado")
        self.assertIsNone(data["fase_actual"])
        self.assertEqual(set(data["tiempos"].keys()), {
            "trabajando_s", "respuesta_s", "quieto_s", "sin_causa_s", "aproximado",
        })
        consumo_keys = {"entrada", "cache", "salida", "costo_usd", "parcial"}
        self.assertEqual(set(data["consumo"].keys()), consumo_keys)
        self.assertEqual(set(data["marcas"].keys()), {"sin_entregar", "repetido"})
        for fase in data["fases"]:
            self.assertEqual(set(fase.keys()), {"fase", "estado", "fecha", "duracion_s"})
        self.assertEqual(len(data["agentes"]), 3)
        for agente in data["agentes"]:
            self.assertEqual(set(agente.keys()), {
                "id", "rol", "titulo", "estado", "inicio", "duracion_s",
                "aproximada", "consumo", "marcas",
            })
            self.assertEqual(set(agente["consumo"].keys()), consumo_keys)
            self.assertRegex(agente["id"], r"^[0-9a-f]{16}$")

        # Parity with Markdown (same trace_id, duration, times, consumption)
        self.assertIn(f"**Trace ID:** `{data['trace_id']}`", res_md.stdout)
        self.assertIn("**Total:** 8m 0s", res_md.stdout)
        self.assertEqual(data["duracion_s"], 480)
        self.assertEqual(data["tiempos"], {
            "trabajando_s": 170, "respuesta_s": 120, "quieto_s": 80,
            "sin_causa_s": 110, "aproximado": True,
        })
        self.assertIn("**Trabajando:** 2m 50s", res_md.stdout)
        self.assertIn("**Pregunta abierta:** 2m 0s", res_md.stdout)
        self.assertIn("**Agente quieto:** 1m 20s", res_md.stdout)
        self.assertIn("**Sin causa:** 1m 50s", res_md.stdout)
        self.assertIn(f"entrada sin caché: {data['consumo']['entrada']}", res_md.stdout)
        self.assertIn(f"caché: {data['consumo']['cache']}", res_md.stdout)
        self.assertIn(f"salida: {data['consumo']['salida']}", res_md.stdout)
        self.assertIn(f"${data['consumo']['costo_usd']:.4f}", res_md.stdout)

    def test_json_sin_senuelos_ni_langfuse_ni_colector(self):
        senuelos = {
            "pregunta": "SENUELO_PREGUNTA_9f1a",
            "respuesta": "SENUELO_RESPUESTA_8e2b",
            "mensaje": "SENUELO_MENSAJE_7d3c",
            "cierre": "SENUELO_CIERRE_6c4d",
        }
        def editar(ms):
            for m in ms:
                if m["id"] == "msg_q1":
                    m["subject"] = f"pregunta: {senuelos['pregunta']}?"
                    m["body"] = f"opciones: a) si · b) no · contexto: {senuelos['pregunta']}"
                elif m["id"] == "msg_re_1":
                    m["subject"] = f"Re: pregunta: {senuelos['pregunta']}?"
                    m["body"] = f"a) {senuelos['respuesta']}"
                elif m["id"] == "msg_cierre_demo":
                    m["body"] = f"resultado: terminado · {senuelos['cierre']}"
            ms.append(dict(ms[3], id="msg_extra_senuelo", thread_id=None,
                           subject=f"aviso: {senuelos['mensaje']}", body=senuelos["mensaje"]))
        self._mensajes(editar)

        # Ensure no Langfuse env and collector port is closed
        with socket.socket() as closed_sock:
            closed_sock.bind(("127.0.0.1", 0))
            closed_port = closed_sock.getsockname()[1]
        res = self._correr_traza(
            "intent/demo/intent.md", "--json",
            extra_env={"SUPERVISAR_OTEL_PORT": str(closed_port)},
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual(data["version"], 1)
        for valor in senuelos.values():
            self.assertNotIn(valor, res.stdout)
            self.assertNotIn(valor, res.stderr)

    def test_json_sin_handles_con_sesion_y_consulta_reales(self):
        self._metricas_codex(("term_consulta_real", "gpt-6.2-sol", 1200, 100, 300))
        ruta = self.otel_dir / "2026-12-14.jsonl"
        ev = json.loads(ruta.read_text(encoding="utf-8").splitlines()[0])
        ev["recurso"]["orca.worktree.id"] = f"repo::{self.worktree}"
        ruta.write_text(json.dumps(ev) + "\n", encoding="utf-8")

        res = self._correr_traza("intent/demo/intent.md", "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertNotIn("term_", res.stdout)
        self.assertNotIn("term_", res.stderr)

        traza = _cargar_traza()
        data = json.loads(res.stdout)
        roles = [a["rol"] for a in data["agentes"]]
        self.assertIn("orquestador", roles)
        self.assertIn("consulta", roles)
        consulta = next(a for a in data["agentes"] if a["rol"] == "consulta")
        self.assertEqual(consulta["id"], traza.span_id_para_registro("consulta:run_demo:term_consulta_real"))
        self.assertIsNone(consulta["titulo"])
        self.assertIsNone(consulta["estado"])
        for a in data["agentes"]:
            if a["rol"] == "orquestador":
                self.assertIsNone(a["titulo"])

    def test_json_rutas_colisionadas_a_b_y_a_guion_b(self):
        def _msg(mid, run_id, de, asunto, cuerpo, creado, seq):
            return {
                "id": mid, "run_id": run_id, "delivery_contract": "current_delivery",
                "from_handle": de, "to_handle": "run:run_sup", "subject": asunto, "body": cuerpo,
                "type": "status", "priority": "normal", "thread_id": None, "payload": None,
                "read": 1, "sequence": seq, "created_at": creado, "delivered_at": creado,
            }

        mensajes = [
            _msg("m_ab_a", "run_slash", "term_slash", "alta: intent/a/b/intent.md",
                 f"proyecto: {self.repo}/a-b-slash · rama: feat/slash · run: run_slash · perfil: claude",
                 "2026-12-14T10:00:00Z", 1),
            _msg("m_ab_c", "run_slash", "term_slash", "cierre: intent/a/b/intent.md",
                 "resultado: terminado · abc1234", "2026-12-14T10:05:00Z", 2),
            _msg("m_dash_a", "run_dash", "term_dash", "alta: intent/a-b/intent.md",
                 f"proyecto: {self.repo}/a-b-dash · rama: feat/dash · run: run_dash · perfil: claude",
                 "2026-12-14T10:00:00Z", 3),
            _msg("m_dash_c", "run_dash", "term_dash", "cierre: intent/a-b/intent.md",
                 "resultado: terminado · def5678", "2026-12-14T10:06:00Z", 4),
        ]
        (self.fix_dir / "inbox.json").write_text(json.dumps({
            "id": "fix", "ok": True, "result": {"messages": mensajes, "count": len(mensajes)},
        }), encoding="utf-8")
        for run_id in ("run_slash", "run_dash"):
            (self.fix_dir / f"task-list-{run_id}.json").write_text(
                json.dumps({"id": "t", "ok": True, "result": {"tasks": []}}), encoding="utf-8"
            )
            (self.fix_dir / f"worker-list-{run_id}.json").write_text(
                json.dumps({"id": "w", "ok": True, "result": {
                    "workers": [], "page": {"limit": 100, "total": 0, "hasMore": False, "nextCursor": None},
                }}), encoding="utf-8"
            )

        r_slash = self._correr_traza("intent/a/b/intent.md", "--json")
        r_dash = self._correr_traza("intent/a-b/intent.md", "--json")
        self.assertEqual(r_slash.returncode, 0, r_slash.stderr)
        self.assertEqual(r_dash.returncode, 0, r_dash.stderr)
        d_slash = json.loads(r_slash.stdout)
        d_dash = json.loads(r_dash.stdout)
        self.assertEqual((d_slash["run"], d_slash["intent"]), ("run_slash", "intent/a/b/intent.md"))
        self.assertEqual((d_dash["run"], d_dash["intent"]), ("run_dash", "intent/a-b/intent.md"))

    def test_json_error_stdout_vacio_y_evento_en_stderr(self):
        r = self._correr_traza("intent/inexistente/intent.md", "--json")
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout, "")
        ev = json.loads(r.stderr.strip().splitlines()[-1])
        self.assertEqual(ev["outcome"], "error")
        self.assertEqual(ev["code"], "intent_not_found")
        self.assertNotIn("inexistente", r.stderr)

        r_rec = self._correr_traza("--recientes")
        self.assertNotEqual(r_rec.returncode, 0)
        self.assertEqual(r_rec.stdout, "")


    def test_fases_no_dependen_de_los_prefijos_del_diff_configurados(self):
        _, antes = self._modelo()
        for clave in ("diff.noprefix", "diff.mnemonicPrefix"):
            with self.subTest(clave):
                self._git(self.repo, "config", clave, "true")
                try:
                    _, despues = self._modelo()
                    self.assertEqual(despues["fases"], antes["fases"])
                finally:
                    self._git(self.repo, "config", "--unset", clave)

    def _commit_plan(self, texto, minuto):
        (self.worktree / "intent/demo/plan.md").write_text(texto, encoding="utf-8")
        self._git(self.worktree, "commit", "-qam", f"plan {minuto}", date=f"2026-12-14T10:{minuto}:00Z")

    def _fase_plan(self):
        with patch.dict(os.environ, self.env):
            fases = _cargar_traza()._fases_git(self.repo, "intent/demo/intent.md", "feat/demo", "t")
        return next((f for f in fases if f["fase"] == "plan"), None)

    MENCIONES = (
        "- marcar `Estado: aceptado` al firmar\n"
        "El artefacto pasa a Estado: aceptado con la firma.\n"
        "`Estado: aceptado`\n"
        "Finalización · «intent y plan en Estado: aceptado»\n"
        "Autor: Denis · Nota: «Estado: aceptado» solo citado\n"
    )

    def test_una_mencion_del_estado_aceptado_no_acepta(self):
        self._commit_plan("# Plan\nEstado: borrador\n", "05")
        self._commit_plan("# Plan\nEstado: borrador\n" + self.MENCIONES, "06")
        self.assertIsNone(self._fase_plan())

    def test_borrar_una_mencion_no_retira_la_aceptacion(self):
        self._commit_plan("# Plan\nEstado: aceptado\n\ncuerpo\n\n" + self.MENCIONES, "05")
        self._commit_plan("# Plan\nEstado: aceptado\n\ncuerpo\n", "06")
        self.assertEqual(self._fase_plan()["fecha"].minute, 4)

    def test_las_cabeceras_reales_aceptan(self):
        cabeceras = (
            "Estado: aceptado · Firmó: orquestador",
            "Estado: aceptado (`msg_1`, a)",
            "Estado: aceptado por Denis el 2026-12-14",
            "Autor: Denis · Estado: aceptado · Fecha: 2026-12-14",
        )
        for i, cabecera in enumerate(cabeceras):
            with self.subTest(cabecera=cabecera):
                self._commit_plan(f"# Plan {i}\nEstado: borrador\n", f"{10 + 2 * i}")
                self._commit_plan(f"# Plan {i}\n{cabecera}\n", f"{11 + 2 * i}")
                self.assertEqual(self._fase_plan()["fecha"].minute, 11 + 2 * i)

    def test_intento_anterior_en_la_misma_terminal_no_deja_el_consumo_parcial(self):
        ruta = self.fix_dir / "worker-list-run_demo.json"
        datos = json.loads(ruta.read_text())
        workers = datos["result"]["workers"]
        workers.append(dict(workers[0], dispatchId="anterior", dispatchStatus="failed",
                            workerState="stopped", projection={"outcome": "stopped"}))
        datos["result"]["page"]["total"] = 2
        ruta.write_text(json.dumps(datos))
        self._metricas_codex(("term_w1", "gpt-6.2-sol", 200, 20, 40))
        _, m = self._modelo()
        worker = next(a for a in m["agentes"] if a["rol"] == "worker")
        self.assertFalse(worker["consumo"]["parcial"])
        self.assertIn("repetido", worker["marcas"])
        self.assertEqual(next(c["reintentos"] for c in m["consumos"] if c["rol"] == "worker"), 1)

    def _sin_workers(self):
        for tipo in ("task", "worker"):
            ruta = self.fix_dir / f"{tipo}-list-run_demo.json"
            datos = json.loads(ruta.read_text())
            datos["result"][tipo + "s"] = []
            if tipo == "worker":
                datos["result"]["page"]["total"] = 0
            ruta.write_text(json.dumps(datos))

    def _json(self):
        res = self._correr_traza("demo", "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)

    def test_json_incompleto_si_orca_ya_no_tiene_el_run(self):
        self._sin_workers()
        datos = self._json()
        self.assertEqual((datos["incompleto"], datos["consumo"]["parcial"]), (False, False))
        for fuente in ("task-list", "worker-list"):
            with self.subTest(fuente=fuente):
                ruta = self.fix_dir / f"{fuente}-run_demo.json"
                guardado = ruta.read_text()
                ruta.unlink()
                datos = self._json()
                self.assertEqual((datos["incompleto"], datos["consumo"]["parcial"]), (True, True))
                ruta.write_text(guardado)

    def test_telemetria_invalida_deja_el_consumo_parcial(self):
        self._sin_workers()
        self.assertFalse(self._json()["consumo"]["parcial"])
        with (self.otel_dir / "2026-12-14.jsonl").open("a", encoding="utf-8") as archivo:
            archivo.write("{json-roto\n")
        self.assertTrue(self._json()["consumo"]["parcial"])

    def test_otlp_exporta_la_fase_aceptada_antes_de_la_primera_alta(self):
        def mover(ms):
            ms[-1]["created_at"] = "2026-12-14T10:01:00Z"
        self._mensajes(mover)
        traza, m = self._modelo()
        intent = m["fases"][0]
        spans = traza.construir_otlp_payload(m)["resourceSpans"][0]["scopeSpans"][0]["spans"]
        span = next((s for s in spans if s["name"] == "fase:intent"), None)
        self.assertIsNotNone(span)
        fecha = traza._nanos_str(intent["fecha"])
        self.assertEqual((span["startTimeUnixNano"], span["endTimeUnixNano"]), (fecha, fecha))
        self.assertEqual(self._attrs_dict(span)["orca.commit"], intent["commit"])

    def test_worker_activo_en_un_trabajo_abierto_dura_hasta_ahora(self):
        self._mensajes(lambda ms: ms.pop(0))
        for tipo, cambios in (("task", {"status": "dispatched"}),
                              ("worker", {"dispatchStatus": "dispatched", "workerState": "working",
                                          "projection": {"outcome": "in_progress"}})):
            ruta = self.fix_dir / f"{tipo}-list-run_demo.json"
            datos = json.loads(ruta.read_text())
            datos["result"][tipo + "s"][-1].update(cambios)
            ruta.write_text(json.dumps(datos))
        (self.fix_dir / "ctx_w1.json").write_text(json.dumps({"dispatchedAt": "2026-12-14T10:05:00Z"}))
        _, m = self._modelo(datetime(2026, 12, 14, 10, 10, tzinfo=timezone.utc))
        worker = m["agentes"][-1]
        self.assertEqual((worker["estado"], worker["marcas"], worker["duracion_s"]), ("trabajando", [], 300))

    def test_abandonado_con_plan_aceptado_no_tiene_implementacion(self):
        self._mensajes(lambda ms: ms[0].update(body="resultado: abandonado · abc1234"))
        _, m = self._modelo()
        self.assertEqual(m["fases"][2]["estado"], "aceptada")
        implementacion = m["fases"][3]
        self.assertEqual((implementacion["estado"], implementacion["fecha"], implementacion["duracion_s"]),
                         ("no aplica", None, None))
        self.assertIsNone(m["fase_actual"])

    def test_un_traspaso_corta_la_espera_de_la_sesion_vieja(self):
        for entregado, delivered, avisado in (("10:05:10", "10:05:10", 110), ("10:07:20", None, 0)):
            with self.subTest(entregado=entregado):
                original = (self.fix_dir / "inbox.json").read_text()
                self._aviso(created_at="2026-12-14T10:05:00Z", delivered_at=f"2026-12-14T{entregado}Z")
                _, m = self._modelo()
                espera = next(e for e in m["esperas_mensajes"] if e["id"] == "aviso")
                self.assertEqual(
                    (espera["delivered_at"].strftime("%H:%M:%S") if espera["delivered_at"] else None,
                     espera["avisado_s"]), (delivered, avisado))
                (self.fix_dir / "inbox.json").write_text(original)

    def test_worker_show_sin_el_despacho_deja_la_duracion_nula_y_otro_error_corta(self):
        ruta = self.fix_dir / "ctx_w1.json"
        ruta.write_text(json.dumps({"error_code": "dispatch_not_found"}))
        self.assertIsNone(next(a for a in self._json()["agentes"] if a["rol"] == "worker")["duracion_s"])
        ruta.write_text(json.dumps({"error_code": "runtime_unavailable"}))
        res = self._correr_traza("demo", "--json")
        self.assertEqual((res.returncode, res.stdout), (1, ""))

    def test_json_marca_aproximada_solo_sin_telemetria(self):
        aproximadas = {(a["rol"], a["aproximada"]) for a in self._json()["agentes"]}
        self.assertEqual(aproximadas, {("worker", True), ("orquestador", False)})

if __name__ == "__main__":
    unittest.main()
