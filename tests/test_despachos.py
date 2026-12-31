from datetime import datetime
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

SKILLS = Path(__file__).resolve().parents[1] / "skills"
sys.path.insert(0, str(SKILLS / "repartir" / "scripts"))

import despachos  # noqa: E402

FAKE_ORCA = """#!/usr/bin/env python3
import json, os, sys
from pathlib import Path

args = sys.argv[1:]
base = Path(os.environ["FIXTURE_DIR"])
name = args[1]
if "--run" in args:
    name += "-" + args[args.index("--run") + 1]
if "--cursor" in args:
    name += "-" + args[args.index("--cursor") + 1]
path = base / (name + ".json")
if not path.is_file():
    print(json.dumps({"ok": False, "error": {"code": "boom"}}))
    sys.exit(1)
print(path.read_text())
"""

REPARTO = {"version": 1, "tipos": {
    "implementar": {"implementa": True, "arreglo": False},
    "arreglo": {"implementa": True, "arreglo": True},
    "prueba-final": {"implementa": False, "arreglo": False},
}}


def hora(minuto):
    return f"2026-12-20T10:{minuto:02d}:00Z"


def fecha(minuto):
    return datetime.fromisoformat(f"2026-12-20T10:{minuto:02d}:00+00:00")


class DespachosTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.fix = base / "orca"
        self.control = base / "control"
        self.registro = base / ".local/state/supervisar/despachos.jsonl"
        for carpeta in (self.fix, self.control / "cuotas", self.registro.parent, base / "bin"):
            carpeta.mkdir(parents=True)
        (base / "bin/orca").write_text(FAKE_ORCA)
        (base / "bin/orca").chmod(0o755)
        self.reparto = base / "reparto.json"
        self.reparto.write_text(json.dumps(REPARTO))
        env = mock.patch.dict(os.environ, {
            "HOME": str(base), "PATH": f"{base / 'bin'}:{os.environ['PATH']}", "FIXTURE_DIR": str(self.fix),
            "SUPERVISAR_CONTROL_DIR": str(self.control), "SUPERVISAR_REPARTO": str(self.reparto),
        })
        env.start()
        self.addCleanup(env.stop)
        self.workers, self.tasks, self.lineas, self.mensajes = {}, {}, [], []

    def despacho(self, did, *, run="run_a", task=None, tipo="implementar", minuto=0, linea=True, done=None,
                 outcome="succeeded", term=None, padre=None, bolsa="codex", modelo="m1", vivo=False,
                 cierre=None, fin_tarea=None, creada=None):
        task = task or f"task_{did}"
        term = term or f"term_{did}"
        estado = "dispatched" if done is None and vivo else "completed" if done is not None else "failed"
        # Orca lista primero lo más nuevo.
        self.workers.setdefault(run, []).insert(0, {
            "dispatchId": did, "taskId": task, "runId": run, "agentTerminalHandle": term,
            "dispatchStatus": estado,
            "resource": {"releaseCompletedAt": hora(cierre) if cierre is not None else None},
            "projection": {"liveness": {"verdict": "live" if vivo else "exited"},
                           "provider": {"id": "codex", "model": modelo}},
        })
        self.tasks.setdefault(run, {})[task] = {
            "id": task, "parent_id": padre, "created_at": hora(minuto if creada is None else creada),
            "completed_at": hora(fin_tarea) if fin_tarea is not None else None,
        }
        if linea:
            self.lineas.append({
                "evento": "despacho", "hora": hora(minuto), "run": run, "despacho": did, "tarea": task,
                "terminal": term, "tipo": tipo, "bolsa": bolsa, "modelo": modelo, "campo_nuevo": 1,
            })
        if done is not None:
            self.mensajes.append({"type": "worker_done", "created_at": hora(done),
                                  "payload": json.dumps({"dispatchId": did, "outcome": outcome})})

    def lectura(self, minuto, libre, bolsa="codex"):
        with (self.control / "cuotas/2026-12-20.jsonl").open("a") as fh:
            fh.write(json.dumps({"hora": hora(minuto), "bolsa": bolsa, "codigo": "ok",
                                 "ventanas": {"5h": {"libre": libre, "renueva": None}}}) + "\n")

    def medir(self, run_ids=("run_a",), desde=None, hasta=None, extra=""):
        runs = sorted(set(self.workers) | set(run_ids or ()))
        (self.fix / "run-list.json").write_text(json.dumps(
            {"ok": True, "result": {"runs": [{"id": r} for r in runs], "nextCursor": None}}))
        for run in runs:
            filas = self.workers.get(run, [])
            (self.fix / f"worker-list-{run}.json").write_text(json.dumps({"ok": True, "result": {
                "workers": filas, "page": {"total": len(filas), "hasMore": False, "nextCursor": None}}}))
            (self.fix / f"task-list-{run}.json").write_text(json.dumps(
                {"ok": True, "result": {"tasks": list(self.tasks.get(run, {}).values())}}))
        self.registro.write_text("".join(json.dumps(x) + "\n" for x in self.lineas) + extra)
        return despachos.seccion(list(run_ids) if run_ids is not None else None, desde, hasta, self.mensajes)

    def resultados(self, datos):
        return {d["despacho"]: d["resultado"] for d in datos["despachos"]}

    def test_cuatro_resultados_y_en_curso(self):
        self.despacho("ok", done=5)
        self.despacho("malo", done=5, outcome="failed", minuto=1)
        self.despacho("revisor", tipo="prueba-final", done=5, outcome="failed", minuto=1)
        self.despacho("impl", done=5, padre="paso1", minuto=1)
        self.despacho("fix", tipo="arreglo", done=20, padre="paso1", minuto=10)
        self.despacho("corte", minuto=2, cierre=9)
        self.despacho("muerto", minuto=2, cierre=9, bolsa="gemini")
        self.despacho("vivo", minuto=3, vivo=True)
        self.lectura(4, 1)
        md, datos = self.medir()
        self.assertEqual(self.resultados(datos), {
            "ok": "aceptado", "malo": "fallido", "revisor": "aceptado", "impl": "con_arreglo", "fix": "aceptado",
            "corte": "cortado_por_cuota", "muerto": "fallido", "vivo": "en_curso",
        })
        self.assertEqual(datos["totales"]["aceptado"], 3)
        self.assertEqual(datos["cortes"], {"codex": 1})
        self.assertIn("## Despachos", md)
        self.assertIn("cortado por cuota", md)

    def test_arreglo_sin_padre_no_se_atribuye(self):
        self.despacho("impl", done=5)
        self.despacho("fix", tipo="arreglo", done=20, minuto=10)
        self.assertEqual(self.resultados(self.medir()[1])["impl"], "aceptado")

    def test_corte_solo_con_lectura_de_uno_o_menos_entre_despacho_y_fin(self):
        self.despacho("antes", minuto=10, cierre=20)
        self.despacho("dos", minuto=30, cierre=40, bolsa="gemini")
        self.lectura(9, 0)
        self.lectura(21, 0)
        self.lectura(35, 2, "gemini")
        self.assertEqual(self.resultados(self.medir()[1]), {"antes": "fallido", "dos": "fallido"})

    def test_sin_fin_no_se_infiere_corte(self):
        self.despacho("x", minuto=1)
        self.lectura(2, 0)
        self.assertEqual(self.resultados(self.medir()[1]), {"x": "fallido"})

    def test_reglas_de_fin(self):
        # Cada lectura en cero cae antes del fin más temprano solo si la regla elige bien.
        self.despacho("tarea", minuto=0, fin_tarea=10, cierre=30, bolsa="a")
        self.despacho("cierre", minuto=0, fin_tarea=30, cierre=10, bolsa="b")
        self.despacho("siguiente", minuto=0, cierre=30, term="t", bolsa="c")
        self.despacho("despues", minuto=10, term="t", done=12)
        # La tarea terminó con el reintento: su fin no es el del primer intento.
        self.despacho("intento1", task="r", minuto=0, cierre=30, fin_tarea=10, bolsa="d")
        self.despacho("intento2", task="r", minuto=15, done=20, fin_tarea=10)
        for bolsa in "abcd":
            self.lectura(20, 0, bolsa)
        resultados = self.resultados(self.medir()[1])
        self.assertEqual({k: resultados[k] for k in ("tarea", "cierre", "siguiente", "intento1", "intento2")}, {
            "tarea": "fallido", "cierre": "fallido", "siguiente": "fallido",
            "intento1": "cortado_por_cuota", "intento2": "aceptado",
        })

    def test_duracion_solo_de_entregados_por_tipo_y_modelo(self):
        self.despacho("a", minuto=0, done=10)
        self.despacho("b", minuto=0, done=20)
        self.despacho("c", minuto=0, cierre=50)
        md, datos = self.medir()
        self.assertEqual(datos["duraciones"], [{"tipo": "implementar", "modelo": "m1", "casos": 2, "mediana_s": 900}])
        self.assertIn("2 casos", md)

    def test_cobertura_por_rango_incluye_runs_sin_alta_y_desde_la_primera_linea(self):
        self.despacho("con", minuto=10, done=12)
        self.despacho("sin", run="run_b", minuto=20, done=22, linea=False)
        self.despacho("viejo", run="run_b", minuto=5, done=6, linea=False)
        md, datos = self.medir(run_ids=None, desde=fecha(0), hasta=fecha(59))
        self.assertEqual(datos["cobertura"], {"con_linea": 1, "total": 2, "faltan": {"run_b": ["sin"]}})
        self.assertEqual(self.resultados(datos)["sin"], "sin_registro")
        self.assertIn("1 de 2", md)
        self.assertIn("run_b", md)

    def test_linea_inventada_ignorada_y_lineas_invalidas_contadas(self):
        self.despacho("real", done=5)
        self.lineas.append({"evento": "despacho", "hora": hora(1), "run": "run_a", "despacho": "falso",
                            "tipo": "implementar"})
        self.lineas.append({"evento": "otro"})
        md, datos = self.medir(extra='no es json\n{"evento": "despacho"}\n')
        self.assertEqual(list(self.resultados(datos)), ["real"])
        self.assertEqual(datos["lineas_invalidas"], 2)
        self.assertIn("Líneas inválidas:** 2", md)

    def test_esperas_seguidas_como_una(self):
        def espera(minuto, run="run_a", bolsa="codex"):
            self.lineas.append({"evento": "espera", "hora": hora(minuto), "run": run, "bolsa": bolsa,
                                "tipo": "implementar", "renueva": None})

        espera(1)
        espera(3)
        self.despacho("a", minuto=11, done=12)
        espera(20)
        md, datos = self.medir()
        self.assertEqual(datos["esperas"], {"codex": {"cantidad": 2, "duracion_s": 600, "abiertas": 1}})
        self.assertIn("codex: 2", md)

    def test_orca_que_no_responde_o_pagina_se_nota(self):
        self.despacho("a", done=5)
        self.medir()
        (self.fix / "worker-list-run_a.json").unlink()
        md, datos = despachos.seccion(["run_a"], None, None, self.mensajes)
        self.assertEqual(datos["runs_sin_leer"], ["run_a"])
        self.assertIsNone(datos["cobertura"])
        self.assertIn("run_a", md)
        self.assertNotIn("0 de 0", md)

    def test_run_list_paginado(self):
        self.despacho("a", done=5)
        self.despacho("b", run="run_b", done=8, minuto=6)
        self.medir(run_ids=None, desde=fecha(0), hasta=fecha(59))
        for nombre, run, cursor in (("run-list", "run_a", "p2"), ("run-list-p2", "run_b", None)):
            (self.fix / f"{nombre}.json").write_text(json.dumps(
                {"ok": True, "result": {"runs": [{"id": run}], "nextCursor": cursor}}))
        datos = despachos.seccion(None, fecha(0), fecha(59), self.mensajes)[1]
        self.assertEqual(datos["cobertura"]["total"], 2)

    def test_sin_registro_solo_avisa(self):
        md, datos = despachos.seccion(["run_a"], None, None, [])
        self.assertIn("Sin registro de despachos", md)
        self.assertNotIn("0", md)
        self.assertEqual(list(datos), ["aviso"])

    def test_sin_reparto_lo_dice_y_no_clasifica(self):
        self.despacho("a", done=5)
        self.reparto.write_text("{")
        md, datos = self.medir()
        self.assertEqual(self.resultados(datos), {"a": "sin_clasificar"})
        self.assertIn("reparto.json", md)

    def espera(self, minuto, run="run_a", bolsa="codex"):
        self.lineas.append({"evento": "espera", "hora": hora(minuto), "run": run, "bolsa": bolsa,
                            "tipo": "implementar", "renueva": None})

    def test_run_nulo_se_une_por_el_id_y_la_espera_queda_abierta(self):
        self.despacho("a", done=5)
        self.lineas[-1]["run"] = None
        self.espera(1, run=None)
        self.espera(7, run=None)
        self.despacho("b", minuto=9, done=12)
        datos = self.medir(run_ids=None, desde=fecha(0), hasta=fecha(59))[1]
        self.assertEqual(datos["lineas_invalidas"], 0)
        self.assertEqual(self.resultados(datos)["a"], "aceptado")
        self.assertEqual(datos["esperas"], {"codex": {"cantidad": 2, "duracion_s": None, "abiertas": 2}})

    def test_terminal_ausente_no_coincide_con_nada(self):
        self.despacho("a", vivo=True)
        self.despacho("b", minuto=5, vivo=True)
        for fila in (*self.workers["run_a"], *self.lineas):
            fila.pop("agentTerminalHandle", None)
            fila.pop("terminal", None)
        self.assertEqual(self.resultados(self.medir()[1]), {"a": "en_curso", "b": "en_curso"})

    def test_una_implementacion_posterior_no_es_arreglo(self):
        self.despacho("impl", done=5, padre="paso1")
        self.despacho("otra", done=20, padre="paso1", minuto=10)
        self.assertEqual(self.resultados(self.medir()[1])["impl"], "aceptado")

    def test_en_curso_pide_despachado_vivo_y_sin_otro_en_la_terminal(self):
        self.despacho("salido", vivo=True)
        self.workers["run_a"][0]["projection"]["liveness"]["verdict"] = "exited"
        self.despacho("fallado", vivo=True)
        self.workers["run_a"][0]["dispatchStatus"] = "failed"
        self.despacho("viejo", vivo=True, term="t")
        self.despacho("nuevo", minuto=5, vivo=True, term="t")
        self.assertEqual(self.resultados(self.medir()[1]), {
            "salido": "fallido", "fallado": "fallido", "viejo": "fallido", "nuevo": "en_curso"})

    def test_sin_outcome_no_es_entrega_buena(self):
        self.despacho("a", done=5)
        self.mensajes[0]["payload"] = json.dumps({"dispatchId": "a"})
        self.assertEqual(self.resultados(self.medir()[1]), {"a": "fallido"})

    def test_hasta_filtra_despachos_y_esperas(self):
        self.despacho("dentro", minuto=1, done=2)
        self.despacho("fuera", minuto=30, done=31)
        self.espera(40)
        datos = self.medir(run_ids=None, desde=fecha(0), hasta=fecha(20))[1]
        self.assertEqual(list(self.resultados(datos)), ["dentro"])
        self.assertEqual(datos["esperas"], {})

    def test_una_linea_que_orca_no_conoce_no_corta_la_espera(self):
        self.espera(1)
        self.lineas.append({"evento": "despacho", "hora": hora(3), "run": "run_a", "despacho": "falso",
                            "tipo": "implementar"})
        self.despacho("a", minuto=11, done=12)
        self.assertEqual(self.medir()[1]["esperas"]["codex"]["duracion_s"], 600)

    def test_saltea_runs_de_enlace_al_bot(self):
        self.despacho("real", run="run_real", minuto=10, done=12)
        self.despacho("enlace", run="run_enlace", minuto=15, done=16, linea=False)
        self.medir(run_ids=None, desde=fecha(0), hasta=fecha(59))
        (self.fix / "run-list.json").write_text(json.dumps({"ok": True, "result": {"runs": [
            {"id": "run_real", "objective": "intent/demo/intent.md"},
            {"id": "run_enlace", "objective": "bot: ir a la pestaña"},
        ], "nextCursor": None}}))
        datos = despachos.seccion(None, fecha(0), fecha(59), self.mensajes)[1]
        self.assertEqual(list(self.resultados(datos)), ["real"])
        self.assertEqual(datos["cobertura"], {"con_linea": 1, "total": 1, "faltan": {}})

    def test_ignora_reservas_cierres_y_anulaciones_de_integridad(self):
        self.despacho("real", done=5)
        self.lineas.append({"evento": "reserva", "hora": hora(1), "id": "i1", "bolsa": "codex",
                            "clase": "integridad", "proyecto": "/repo", "vence": hora(50)})
        self.lineas.append({"evento": "terminada", "hora": hora(6), "id": "i1"})
        self.lineas.append({"evento": "reserva", "hora": hora(7), "id": "i2", "bolsa": "codex",
                            "clase": "integridad", "proyecto": "/repo", "vence": hora(55)})
        self.lineas.append({"evento": "anulada", "hora": hora(8), "id": "i2"})
        md, datos = self.medir()
        self.assertEqual(list(self.resultados(datos)), ["real"])
        self.assertEqual(datos["cobertura"], {"con_linea": 1, "total": 1, "faltan": {}})
        self.assertEqual(datos["esperas"], {})
        self.assertEqual(datos["lineas_invalidas"], 0)
        self.assertNotIn("Líneas inválidas", md)


if __name__ == "__main__":
    unittest.main()
