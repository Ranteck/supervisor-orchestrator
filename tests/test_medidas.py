from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TESTS = Path(__file__).resolve().parent
FIXTURES = TESTS / "fixtures"
SCRIPTS_DIR = TESTS.parent / "skills" / "supervisar" / "scripts"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

import genai  # noqa: E402
import medidas  # noqa: E402
import test_agy_uso as fx  # noqa: E402  (fixtures de bases de agy)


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
    run_id="run_demo",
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


class MedidasTest(unittest.TestCase):
    def test_no_importa_traza(self):
        src = (SCRIPTS_DIR / "medidas.py").read_text(encoding="utf-8")
        self.assertNotRegex(src, r"(?m)^\s*(?:import|from)\s+traza\b")

    def test_req1_espera_abierta_anulada_reemplazada_mayor_y_mediana(self):
        ahora = datetime(2026, 12, 14, 11, 0, 0, tzinfo=timezone.utc)
        mensajes = [
            # Q1: respuesta inválida (5m) ignorada, válida a los 40m
            _msg("msg_q1", "pregunta: ¿Formato?", "opciones: a) MD · b) JSON", created_at="2026-12-14T10:00:00Z"),
            _msg("msg_r1_bad", "Re: pregunta: ¿Formato?", "quizás XML", from_handle="term_sup",
                 to_handle="run:run_demo", thread_id="msg_q1", created_at="2026-12-14T10:05:00Z"),
            _msg("msg_r1_ok", "Re: pregunta: ¿Formato?", "a) MD", from_handle="run:run_sup",
                 to_handle="run:run_demo", thread_id="msg_q1", created_at="2026-12-14T10:40:00Z"),
            # Q2: abierta hace 10m
            _msg("msg_q2", "pregunta: ¿Seguimos?", "opciones: a) sí · b) no", created_at="2026-12-14T10:50:00Z"),
            # Q3: anulada a los 15m, ignora definitiva posterior a los 30m
            _msg("msg_q3", "pregunta: ¿Borrar rama?", "opciones: a) sí · b) no", created_at="2026-12-14T10:00:00Z"),
            _msg("msg_d3_anul", "decisión: msg_q3", "anulada: ya no aplica", created_at="2026-12-14T10:15:00Z"),
            _msg("msg_r3_def", "Re: pregunta: ¿Borrar rama?", "definitiva: a) sí", from_handle="run:run_sup",
                 to_handle="run:run_demo", thread_id="msg_q3", created_at="2026-12-14T10:30:00Z"),
            # Q4 -> Q5 (reemplaza a msg_q4): Q4 a las 10:00, Q5 a las 10:10, Q5 respondida a las 10:20 (Q4=20m, Q5=10m)
            _msg("msg_q4", "pregunta: ¿Puerto?", "opciones: a) 4318 · b) 4319", created_at="2026-12-14T10:00:00Z"),
            _msg("msg_r4_bad", "Re: pregunta: ¿Puerto?", "c) otro", from_handle="term_sup",
                 to_handle="run:run_demo", thread_id="msg_q4", created_at="2026-12-14T10:05:00Z"),
            _msg("msg_q5", "pregunta: ¿Puerto? (reemplaza a msg_q4)", "opciones: a) 4318 · b) 4319",
                 created_at="2026-12-14T10:10:00Z"),
            _msg("msg_r5_ok", "Re: pregunta: ¿Puerto?", "b", from_handle="run:run_sup",
                 to_handle="run:run_demo", thread_id="msg_q5", created_at="2026-12-14T10:20:00Z"),
        ]
        res = medidas.analizar_preguntas(mensajes, ahora=ahora)
        por_id = {q["id"]: q for q in res["preguntas"]}

        self.assertEqual(por_id["msg_q1"]["estado"], "respondida")
        self.assertEqual(por_id["msg_q1"]["espera_s"], 40 * 60)
        self.assertEqual(por_id["msg_q1"]["respuesta_id"], "msg_r1_ok")

        self.assertEqual(por_id["msg_q2"]["estado"], "abierta")
        self.assertEqual(por_id["msg_q2"]["espera_s"], 10 * 60)

        self.assertEqual(por_id["msg_q3"]["estado"], "anulada")
        self.assertEqual(por_id["msg_q3"]["espera_s"], 15 * 60)
        self.assertEqual(por_id["msg_q3"]["respuesta_id"], "msg_d3_anul")

        self.assertEqual(por_id["msg_q4"]["estado"], "reemplazada")
        self.assertEqual(por_id["msg_q4"]["espera_s"], 20 * 60)
        self.assertEqual(por_id["msg_q5"]["estado"], "respondida")
        self.assertEqual(por_id["msg_q5"]["espera_s"], 10 * 60)

        # Esperas: 40m, 10m, 15m, 20m, 10m -> ordenada [10, 10, 15, 20, 40] -> mayor 40m, mediana 15m
        self.assertEqual(res["espera_mayor_s"], 40 * 60)
        self.assertEqual(res["espera_mediana_s"], 15 * 60)

    def test_req1_req6_fecha_ilegible_sin_datos_fuera_de_mediana(self):
        ahora = datetime(2026, 12, 14, 11, 0, 0, tzinfo=timezone.utc)
        mensajes = [
            _msg("msg_q_bad", "pregunta: ¿Fecha rota?", "opciones: a) sí · b) no", created_at="no-es-fecha"),
            _msg("msg_q1", "pregunta: ¿1?", "opciones: a) sí · b) no", created_at="2026-12-14T10:20:00Z"),
            _msg("msg_r1", "Re: pregunta: ¿1?", "a", from_handle="run:run_sup",
                 to_handle="run:run_demo", thread_id="msg_q1", created_at="2026-12-14T11:00:00Z"),
            _msg("msg_q2", "pregunta: ¿2?", "opciones: a) sí · b) no", created_at="2026-12-14T10:50:00Z"),
        ]
        res = medidas.analizar_preguntas(mensajes, ahora=ahora)
        por_id = {q["id"]: q for q in res["preguntas"]}

        self.assertIsNone(por_id["msg_q_bad"]["espera_s"])
        self.assertEqual(por_id["msg_q_bad"]["sin_datos_motivo"], "fecha ilegible")
        self.assertEqual(res["fechas_ilegibles"], 1)
        # Mayor 40m (2400s), mediana entre 40m y 10m = 25m (1500s)
        self.assertEqual(res["espera_mayor_s"], 40 * 60)
        self.assertEqual(res["espera_mediana_s"], 25 * 60)

    def test_req1_paridad_medidas_y_estado_en_no_anuladas(self):
        mensajes = [
            _msg("msg_alta", "alta: intent/demo/intent.md",
                 "proyecto: /tmp/demo · rama: feat/demo · run: run_demo · perfil: claude-personal",
                 created_at="2026-12-14T09:59:00Z"),
            # 1) Abierta
            _msg("msg_q_open", "pregunta: ¿Abierta?", "opciones: a) sí · b) no", created_at="2026-12-14T10:00:00Z"),
            # 2) Respondida con Re: válido tras Re: inválido
            _msg("msg_q_ok", "pregunta: ¿Válida?", "opciones: a) sí · b) no", created_at="2026-12-14T10:01:00Z"),
            _msg("msg_r_inv", "Re: ¿Válida?", "c", from_handle="term_sup", to_handle="run:run_demo",
                 thread_id="msg_q_ok", created_at="2026-12-14T10:02:00Z"),
            _msg("msg_r_ok", "Re: ¿Válida?", "b) no", from_handle="term_sup", to_handle="run:run_demo",
                 thread_id="msg_q_ok", created_at="2026-12-14T10:03:00Z"),
            # 3) Respondida por decisión en pestaña
            _msg("msg_q_tab", "pregunta: ¿Pestaña?", "opciones: a) sí · b) no", created_at="2026-12-14T10:04:00Z"),
            _msg("msg_d_tab", "decisión: msg_q_tab", "a) sí", created_at="2026-12-14T10:05:00Z"),
            # 4) Conflicto sin resolver
            _msg("msg_q_conf", "pregunta: ¿Conflicto?", "opciones: a) sí · b) no", created_at="2026-12-14T10:06:00Z"),
            _msg("msg_r_c1", "Re: ¿Conflicto?", "a", from_handle="term_sup", to_handle="run:run_demo",
                 thread_id="msg_q_conf", created_at="2026-12-14T10:07:00Z"),
            _msg("msg_d_c2", "decisión: msg_q_conf", "b) no", created_at="2026-12-14T10:08:00Z"),
            # 5) Conflicto resuelto con definitiva:
            _msg("msg_q_def", "pregunta: ¿Definitiva?", "opciones: a) sí · b) no", created_at="2026-12-14T10:09:00Z"),
            _msg("msg_r_d1", "Re: ¿Definitiva?", "a", from_handle="term_sup", to_handle="run:run_demo",
                 thread_id="msg_q_def", created_at="2026-12-14T10:10:00Z"),
            _msg("msg_d_d2", "decisión: msg_q_def", "b) no", created_at="2026-12-14T10:11:00Z"),
            _msg("msg_r_def", "Re: ¿Definitiva?", "definitiva: b) no", from_handle="term_sup", to_handle="run:run_demo",
                 thread_id="msg_q_def", created_at="2026-12-14T10:12:00Z"),
            # 6) Ya resuelta (panel)
            _msg("msg_q_panel", "pregunta: ¿Panel?", "opciones: a) sí · b) no", created_at="2026-12-14T10:13:00Z"),
            _msg("msg_d_panel", "decisión: msg_q_panel", "ya resuelta (panel)", created_at="2026-12-14T10:14:00Z"),
            # 7) Reemplazada sin respuesta válida previa -> nueva respondida
            _msg("msg_q_old", "pregunta: ¿Vieja?", "opciones: a) sí · b) no", created_at="2026-12-14T10:15:00Z"),
            _msg("msg_r_old_bad", "Re: ¿Vieja?", "ninguna", from_handle="term_sup", to_handle="run:run_demo",
                 thread_id="msg_q_old", created_at="2026-12-14T10:16:00Z"),
            _msg("msg_q_new", "pregunta: ¿Nueva? (reemplaza a msg_q_old)", "opciones: a) sí · b) no",
                 created_at="2026-12-14T10:17:00Z"),
            _msg("msg_r_new_ok", "Re: ¿Nueva?", "a", from_handle="term_sup", to_handle="run:run_demo",
                 thread_id="msg_q_new", created_at="2026-12-14T10:18:00Z"),
        ]
        sup_messages = [m for m in mensajes if m["to_handle"] == "run:run_sup"]
        reg, _, _, senders, _, _, _, _ = medidas.estado.identify(sup_messages)
        opened, conflicts, closed_q = medidas.estado.questions(
            sup_messages, mensajes, reg, {}, {}, senders, {"term_orq_1"}, "demo", "term_sup"
        )
        res = medidas.analizar_preguntas(mensajes, ahora=datetime(2026, 12, 14, 10, 30, 0, tzinfo=timezone.utc))
        med_por_id = {q["id"]: q for q in res["preguntas"]}

        for qid, qm in med_por_id.items():
            estado_respondida = closed_q.get(qid, {}).get("reason") == "answered"
            self.assertEqual(qm["respondida"], estado_respondida, f"Discrepancia en {qid}")
        self.assertEqual({q["msg_id"] for q in opened}, {q["id"] for q in res["preguntas"] if q["estado"] == "abierta"})
        self.assertEqual({q["msg_id"] for q in conflicts}, {q["id"] for q in res["preguntas"] if q["estado"] == "conflicto"})

    def test_req2_canales_ya_resuelta_panel_reglas_libres_definitiva_y_cadena(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg_path = Path(tmp) / "respuestas.jsonl"
            reg_path.write_text(
                "\n".join([
                    json.dumps({"reply_id": "msg_r_panel", "canal": "panel"}),
                    json.dumps({"reply_id": "msg_r_bot", "canal": "bot"}),
                    json.dumps({"reply_id": "msg_r_sup", "canal": "supervisor"}),
                    json.dumps({"reply_id": "msg_r_reglas", "canal": "reglas"}),
                    "{corrupto",
                    json.dumps({"reply_id": "msg_r_invalido_canal", "canal": "whatsapp"}),
                ]) + "\n",
                encoding="utf-8",
            )
            canales_reg, invalidas = medidas.leer_registro_respuestas(reg_path)
            self.assertEqual(invalidas, 2)

        mensajes = [
            # 1) Telegram
            _msg("msg_q_tg", "pregunta: ¿TG?", "opciones: a) sí · b) no", created_at="2026-12-14T10:00:00Z"),
            _msg("msg_r_tg", "Re: ¿TG?", "a", from_handle="run:run_sup", to_handle="run:run_demo",
                 thread_id="msg_q_tg", created_at="2026-12-14T10:01:00Z"),
            # 2) Pestaña (decisión:)
            _msg("msg_q_tab", "pregunta: ¿Tab?", "opciones: a) sí · b) no", created_at="2026-12-14T10:02:00Z"),
            _msg("msg_d_tab", "decisión: msg_q_tab", "b) no", created_at="2026-12-14T10:03:00Z"),
            # 3) Panel (registro)
            _msg("msg_q_panel", "pregunta: ¿Panel?", "opciones: a) sí · b) no", created_at="2026-12-14T10:04:00Z"),
            _msg("msg_r_panel", "Re: ¿Panel?", "a", from_handle="term_panel_tmp", to_handle="run:run_demo",
                 thread_id="msg_q_panel", created_at="2026-12-14T10:05:00Z"),
            # 4) Bot (registro)
            _msg("msg_q_bot", "pregunta: ¿Bot?", "opciones: a) sí · b) no", created_at="2026-12-14T10:06:00Z"),
            _msg("msg_r_bot", "Re: ¿Bot?", "a", from_handle="term_bot_tmp", to_handle="run:run_demo",
                 thread_id="msg_q_bot", created_at="2026-12-14T10:07:00Z"),
            # 5) Supervisor (registro)
            _msg("msg_q_sup", "pregunta: ¿Sup?", "opciones: a) sí · b) no", created_at="2026-12-14T10:08:00Z"),
            _msg("msg_r_sup", "Re: ¿Sup?", "a", from_handle="term_sup", to_handle="run:run_demo",
                 thread_id="msg_q_sup", created_at="2026-12-14T10:09:00Z"),
            # 6) Reglas (registro, NO cuenta como Denis)
            _msg("msg_q_reglas", "pregunta: ¿Hago commit?", "opciones: a) sí · b) no", created_at="2026-12-14T10:10:00Z"),
            _msg("msg_r_reglas", "Re: ¿Hago commit?", "a", from_handle="term_sup", to_handle="run:run_demo",
                 thread_id="msg_q_reglas", created_at="2026-12-14T10:11:00Z"),
            # 7) ya resuelta (panel) rotulada aparte
            _msg("msg_q_res_panel", "pregunta: ¿Resuelta?", "opciones: a) sí · b) no", created_at="2026-12-14T10:12:00Z"),
            _msg("msg_d_res_panel", "decisión: msg_q_res_panel", "ya resuelta (panel)", created_at="2026-12-14T10:13:00Z"),
            # 8) Sin registro ni Telegram (y una cuyo registro era corrupto) -> canal sin datos
            _msg("msg_q_sin_datos", "pregunta: ¿Sin datos?", "opciones: a) sí · b) no", created_at="2026-12-14T10:14:00Z"),
            _msg("msg_r_invalido_canal", "Re: ¿Sin datos?", "a", from_handle="term_sup", to_handle="run:run_demo",
                 thread_id="msg_q_sin_datos", created_at="2026-12-14T10:15:00Z"),
            # 9) Cadena reemplaza a: msg_q_c1 -> msg_q_c2 -> msg_q_c3 (respondida en TG, cuenta 1)
            _msg("msg_q_c1", "pregunta: ¿Cadena 1?", "opciones: a) sí · b) no", created_at="2026-12-14T10:16:00Z"),
            _msg("msg_q_c2", "pregunta: ¿Cadena 2? (reemplaza a msg_q_c1)", "opciones: a) sí · b) no",
                 created_at="2026-12-14T10:17:00Z"),
            _msg("msg_q_c3", "pregunta: ¿Cadena 3? (reemplaza a msg_q_c2)", "opciones: a) sí · b) no",
                 created_at="2026-12-14T10:18:00Z"),
            _msg("msg_r_c3", "Re: ¿Cadena 3?", "a", from_handle="run:run_sup", to_handle="run:run_demo",
                 thread_id="msg_q_c3", created_at="2026-12-14T10:19:00Z"),
            # 10) definitiva: con repregunta cerrada por decisión: del orquestador (relé, NO suma pestaña)
            _msg("msg_q_orig", "pregunta: ¿Orig?", "opciones: a) sí · b) no", created_at="2026-12-14T10:20:00Z"),
            _msg("msg_r_orig_1", "Re: ¿Orig?", "a", from_handle="term_sup", to_handle="run:run_demo",
                 thread_id="msg_q_orig", created_at="2026-12-14T10:21:00Z"),
            _msg("msg_d_orig_2", "decisión: msg_q_orig", "b", created_at="2026-12-14T10:22:00Z"),
            _msg("msg_q_rep", "pregunta: ¿Cuál vale? (reemplaza a msg_q_orig)", "opciones: a) sí · b) no",
                 created_at="2026-12-14T10:23:00Z"),
            _msg("msg_r_orig_def", "Re: ¿Orig?", "definitiva: b) no", from_handle="run:run_sup",
                 to_handle="run:run_demo", thread_id="msg_q_orig", created_at="2026-12-14T10:24:00Z"),
            _msg("msg_d_rep_rele", "decisión: msg_q_rep", "b) no", from_handle="term_orq_1",
                 created_at="2026-12-14T10:25:00Z"),
        ]
        res = medidas.analizar_preguntas(
            mensajes,
            registro_canales=canales_reg,
            lineas_registro_invalidas=invalidas,
            orchestrator_handles={"term_orq_1"},
        )
        self.assertEqual(res["por_canal"]["telegram"], 3)  # tg + c3 + orig_def
        self.assertEqual(res["por_canal"]["pestaña"], 1)   # solo msg_d_tab (NO msg_d_rep_rele)
        self.assertEqual(res["por_canal"]["panel"], 1)
        self.assertEqual(res["por_canal"]["bot"], 1)
        self.assertEqual(res["por_canal"]["supervisor"], 1)
        self.assertEqual(res["por_canal"]["reglas"], 1)
        self.assertEqual(res["por_canal"]["ya resuelta (panel)"], 1)
        self.assertEqual(res["por_canal"]["canal sin datos"], 1)
        # Denis = telegram(3) + pestaña(1) + panel(1) + bot(1) + supervisor(1) = 7 (sin reglas, sin ya resuelta, sin sin datos)
        self.assertEqual(res["respuestas_denis"], 7)
        self.assertTrue(res["mensajes_libres_no_contados"])
        self.assertIn("libres", res["aviso_mensajes_libres"].lower())
        self.assertEqual(res["lineas_registro_invalidas"], 2)

    def test_req3_req6_req8_tokens_tres_numeros_sin_tarea_y_costo_estimacion(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            otel_dir = base / "otel"
            otel_dir.mkdir()
            (otel_dir / "2026-12-14.jsonl").write_text("\n".join([
                # Orquestador Claude (con caché leída)
                json.dumps({
                    "recibido": "2026-12-14T10:00:30Z", "senal": "logs", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_orq_1",
                                "orca.worktree.id": f"repo::{base}/demo"},
                    "nombre": "claude_code.api_request", "inicio": "2026-12-14T10:00:30Z",
                    "atributos": {"session.id": "s_orq", "model": "claude-opus-5-5",
                                  "input_tokens": 100, "cache_read_tokens": 400, "output_tokens": 50, "cost_usd": 0.012},
                }),
                # Worker Codex con caché y sin cost_usd (estima con genai.estimar_costo)
                json.dumps({
                    "recibido": "2026-12-14T10:05:30Z", "senal": "logs", "servicio": "codex_cli_rs",
                    "recurso": {"service.name": "codex_cli_rs", "orca.terminal.handle": "term_w_cx",
                                "orca.worktree.id": f"repo::{base}/demo-cx"},
                    "nombre": "codex.sse_event", "inicio": "2026-12-14T10:05:30Z",
                    "atributos": {"conversation.id": "c_cx", "model": "gpt-6.3-astra",
                                  "input_token_count": 1000, "cached_token_count": 600, "output_token_count": 200},
                }),
                # Consulta sin tarea (Fable en worktree dedicado)
                json.dumps({
                    "recibido": "2026-12-14T10:02:00Z", "senal": "logs", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_fable",
                                "orca.worktree.id": f"repo::{base}/demo"},
                    "nombre": "claude_code.api_request", "inicio": "2026-12-14T10:02:00Z",
                    "atributos": {"session.id": "s_fable", "model": "claude-fable-5-2",
                                  "input_tokens": 300, "cache_read_tokens": 700, "output_tokens": 90, "cost_usd": 0.05},
                }),
                # Evento sin terminal en repo -> sin tarea / sin atribuir
                json.dumps({
                    "recibido": "2026-12-14T10:06:00Z", "senal": "logs", "servicio": "codex_cli_rs",
                    "recurso": {"service.name": "codex_cli_rs", "orca.worktree.id": f"repo::{base}"},
                    "nombre": "codex.sse_event", "inicio": "2026-12-14T10:06:00Z",
                    "atributos": {"conversation.id": "c_sin_term", "model": "gpt-6.2-sol",
                                  "input_token_count": 250, "cached_token_count": 50, "output_token_count": 30},
                }),
            ]) + "\n", encoding="utf-8")

            mensajes = [
                _msg("msg_alta", "alta: intent/demo/intent.md",
                     f"proyecto: {base}/demo · rama: feat/demo · run: run_demo · perfil: claude-personal",
                     from_handle="term_orq_1", created_at="2026-12-14T10:00:00Z"),
                _msg("msg_cierre", "cierre: intent/demo/intent.md", "resultado: terminado · abc123",
                     from_handle="term_orq_1", created_at="2026-12-14T10:10:00Z"),
            ]
            tasks = [
                {"id": "task_p1", "run_id": "run_demo", "parent_id": None, "task_title": "paso 1: api",
                 "status": "completed", "result": "aceptado: task_w_cx · abc123",
                 "created_at": "2026-12-14T10:04:00Z", "completed_at": "2026-12-14T10:09:00Z"},
                {"id": "task_w_cx", "run_id": "run_demo", "parent_id": "task_p1", "task_title": "impl paso 1",
                 "status": "completed", "created_at": "2026-12-14T10:05:00Z", "completed_at": "2026-12-14T10:06:30Z",
                 "dispatch_id": "ctx_cx"},
                {"id": "task_w_agy", "run_id": "run_demo", "parent_id": "task_p1", "task_title": "concilio paso 1",
                 "status": "completed", "created_at": "2026-12-14T10:07:00Z", "completed_at": "2026-12-14T10:08:30Z",
                 "dispatch_id": "ctx_agy"},
            ]
            workers = [
                {"dispatchId": "ctx_cx", "taskId": "task_w_cx", "runId": "run_demo",
                 "agentTerminalHandle": "term_w_cx", "dispatchStatus": "completed", "workerState": "succeeded",
                 "resource": {"worktreeId": f"repo::{base}/demo-cx"},
                 "projection": {"provider": {"id": genai.PROVEEDOR_CODEX, "model": "gpt-6.3-astra"}, "outcome": "succeeded"}},
                {"dispatchId": "ctx_agy", "taskId": "task_w_agy", "runId": "run_demo",
                 "agentTerminalHandle": "term_w_agy", "dispatchStatus": "completed", "workerState": "succeeded",
                 "resource": {"worktreeId": f"repo::{base}/demo-agy"},
                 "projection": {"provider": {"id": "antigravity", "model": "gemini-4-hydrogen-high"}, "outcome": "succeeded"}},
            ]
            repo_worktrees = {str((base).resolve()), str((base / "demo").resolve()),
                              str((base / "demo-cx").resolve()), str((base / "demo-agy").resolve())}

            res = medidas.medir_run(
                "run_demo",
                mensajes_globales=mensajes,
                tasks=tasks,
                workers=workers,
                otel_dir=otel_dir,
                repo_worktrees=repo_worktrees,
                root_path=base,
            )

            tareas_by_id = {t["id"]: t for t in res["tareas"]}
            # Worker Codex: 400 nueva, 600 cache, 200 salida; costo estimado con descuento de caché:
            # (400 * 8.0 + 600 * 0.4 + 200 * 40.0) / 1e6 = (3200 + 240 + 8000)/1e6 = 0.01144
            t_cx = tareas_by_id["task_w_cx"]
            self.assertEqual(t_cx["tokens"], {"entrada_nueva": 400, "cache_leida": 600, "salida": 200})
            self.assertAlmostEqual(t_cx["costo_usd"], 0.01144)
            self.assertEqual(t_cx["costo_rotulo"], "estimación")
            self.assertEqual(t_cx["tipo"], "construccion")

            # Worker Antigravity: sin telemetría -> None (nunca 0) + motivo
            t_agy = tareas_by_id["task_w_agy"]
            self.assertIsNone(t_agy["tokens"]["entrada_nueva"])
            self.assertIsNone(t_agy["tokens"]["cache_leida"])
            self.assertIsNone(t_agy["tokens"]["salida"])
            self.assertEqual(t_agy["sin_datos_motivo"], "sin telemetría")
            self.assertEqual(t_agy["tipo"], "concilio")
            self.assertTrue(res["cobertura"]["total_parcial"])

            # Sin tarea del run por rol: orquestador y consulta (sin_atribuir va aparte a nivel de ventana)
            st = res["sin_tarea"]
            self.assertEqual(set(st.keys()), {"orquestador", "consulta"})
            self.assertEqual(st["orquestador"]["tokens"], {"entrada_nueva": 100, "cache_leida": 400, "salida": 50})
            self.assertEqual(st["orquestador"]["costo_rotulo"], "estimación")
            self.assertEqual(st["consulta"]["tokens"], {"entrada_nueva": 300, "cache_leida": 700, "salida": 90})
            self.assertEqual(res["sin_atribuir_ventana"]["tokens"], {"entrada_nueva": 200, "cache_leida": 50, "salida": 30})
            self.assertEqual(res["sin_atribuir_ventana"]["alcance"], "ventana")

    def test_req3_req5_particion_con_logs_y_metricas_mismo_consumo(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            otel_dir = base / "otel"
            otel_dir.mkdir()

            def _ev_claude_log(ts, term, wt, inp, cache, out):
                return json.dumps({
                    "recibido": ts, "senal": "logs", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": term, "orca.worktree.id": wt},
                    "nombre": "claude_code.api_request", "inicio": ts,
                    "atributos": {"session.id": f"s_{term}", "model": "claude-opus-5-5",
                                  "input_tokens": inp, "cache_read_tokens": cache, "output_tokens": out, "cost_usd": 0.01},
                })

            def _ev_claude_metrics(ts, term, wt, inp, cache, out):
                return [
                    json.dumps({
                        "recibido": ts, "senal": "metrics", "servicio": "claude-code",
                        "recurso": {"service.name": "claude-code", "orca.terminal.handle": term, "orca.worktree.id": wt},
                        "nombre": "claude_code.token.usage", "inicio": ts,
                        "atributos": {"session.id": f"s_{term}", "model": "claude-opus-5-5", "type": "input"},
                        "valor": inp,
                    }),
                    json.dumps({
                        "recibido": ts, "senal": "metrics", "servicio": "claude-code",
                        "recurso": {"service.name": "claude-code", "orca.terminal.handle": term, "orca.worktree.id": wt},
                        "nombre": "claude_code.token.usage", "inicio": ts,
                        "atributos": {"session.id": f"s_{term}", "model": "claude-opus-5-5", "type": "cacheRead"},
                        "valor": cache,
                    }),
                    json.dumps({
                        "recibido": ts, "senal": "metrics", "servicio": "claude-code",
                        "recurso": {"service.name": "claude-code", "orca.terminal.handle": term, "orca.worktree.id": wt},
                        "nombre": "claude_code.token.usage", "inicio": ts,
                        "atributos": {"session.id": f"s_{term}", "model": "claude-opus-5-5", "type": "output"},
                        "valor": out,
                    }),
                ]

            wt_demo = f"repo::{base}/demo"
            wt_otro_repo = "repo::/otro/repo"
            lineas = [
                # Worker de tarea (logs + metrics del mismo consumo -> solo cuenta 1 vez: 100 nueva, 400 cache, 50 out)
                _ev_claude_log("2026-12-14T10:05:10Z", "term_w1", wt_demo, 100, 400, 50),
                *_ev_claude_metrics("2026-12-14T10:05:11Z", "term_w1", wt_demo, 100, 400, 50),
                # Orquestador compartido: en run_demo [10:00..10:06) -> (200, 800, 60) + metrics duplicada
                _ev_claude_log("2026-12-14T10:01:00Z", "term_orq_shared", wt_demo, 200, 800, 60),
                *_ev_claude_metrics("2026-12-14T10:01:01Z", "term_orq_shared", wt_demo, 200, 800, 60),
                # Misma terminal de orquestador en run_otro [10:06..10:20] -> ajeno respecto a run_demo: (300, 900, 70)
                _ev_claude_log("2026-12-14T10:08:00Z", "term_orq_shared", f"repo::{base}/otro", 300, 900, 70),
                # Supervisor actual (archivo terminal) + supervisor anterior (respondió pregunta): (40, 100, 10) + (50, 200, 20)
                _ev_claude_log("2026-12-14T10:02:00Z", "term_sup_now", f"repo::{base}", 40, 100, 10),
                *_ev_claude_metrics("2026-12-14T10:02:01Z", "term_sup_now", f"repo::{base}", 40, 100, 10),
                _ev_claude_log("2026-12-14T10:03:00Z", "term_sup_prev", f"repo::{base}", 50, 200, 20),
                # Sesión sin respuestas ni alta -> sin atribuir (60, 150, 15)
                _ev_claude_log("2026-12-14T10:04:00Z", "term_muda", f"repo::{base}", 60, 150, 15),
                # Otro repo -> ajenos (70, 300, 25)
                _ev_claude_log("2026-12-14T10:04:30Z", "term_externo", wt_otro_repo, 70, 300, 25),
            ]
            (otel_dir / "2026-12-14.jsonl").write_text("\n".join(lineas) + "\n", encoding="utf-8")

            mensajes = [
                _msg("msg_alta_demo", "alta: intent/demo/intent.md",
                     f"proyecto: {base}/demo · rama: feat/demo · run: run_demo · perfil: claude-personal",
                     from_handle="term_orq_shared", created_at="2026-12-14T10:00:00Z", run_id="run_demo"),
                _msg("msg_q", "pregunta: ¿Ok?", "opciones: a) sí · b) no",
                     from_handle="term_orq_shared", created_at="2026-12-14T10:02:30Z", run_id="run_demo"),
                _msg("msg_re_sup", "Re: ¿Ok?", "a", from_handle="term_sup_prev", to_handle="run:run_demo",
                     thread_id="msg_q", created_at="2026-12-14T10:03:10Z", run_id="run_demo"),
                _msg("msg_cierre_demo", "cierre: intent/demo/intent.md", "resultado: terminado · abc123",
                     from_handle="term_orq_shared", created_at="2026-12-14T10:06:00Z", run_id="run_demo"),
                _msg("msg_alta_otro", "alta: intent/otro/intent.md",
                     f"proyecto: {base}/otro · rama: feat/otro · run: run_otro · perfil: claude-personal",
                     from_handle="term_orq_shared", created_at="2026-12-14T10:06:30Z", run_id="run_otro"),
            ]
            tasks_por_run = {
                "run_demo": [
                    {"id": "t_p1", "run_id": "run_demo", "parent_id": None, "task_title": "paso 1: x",
                     "status": "completed", "result": "aceptado: t_w1 · abc",
                     "created_at": "2026-12-14T10:05:00Z", "completed_at": "2026-12-14T10:05:30Z"},
                    {"id": "t_w1", "run_id": "run_demo", "parent_id": "t_p1", "task_title": "impl paso 1",
                     "status": "completed", "created_at": "2026-12-14T10:05:05Z", "completed_at": "2026-12-14T10:05:25Z",
                     "dispatch_id": "ctx_w1"},
                ],
                "run_otro": [],
            }
            workers_por_run = {
                "run_demo": [
                    {"dispatchId": "ctx_w1", "taskId": "t_w1", "runId": "run_demo",
                     "agentTerminalHandle": "term_w1", "dispatchStatus": "completed", "workerState": "succeeded",
                     "resource": {"worktreeId": wt_demo},
                     "projection": {"provider": {"id": genai.PROVEEDOR_CLAUDE_CODE, "model": "claude-opus-5-5"}, "outcome": "succeeded"}},
                ],
                "run_otro": [],
            }
            repo_worktrees = {str(base.resolve()), str((base / "demo").resolve()), str((base / "otro").resolve())}

            res = medidas.medir_run(
                "run_demo",
                mensajes_globales=mensajes,
                tasks=tasks_por_run["run_demo"],
                workers=workers_por_run["run_demo"],
                tasks_por_run=tasks_por_run,
                workers_por_run=workers_por_run,
                otel_dir=otel_dir,
                repo_worktrees=repo_worktrees,
                root_path=base,
                sup_terminal="term_sup_now",
            )

            part = res["particion"]
            # Valores conocidos sin duplicar logs + metrics:
            # tareas: (100, 400, 50)
            # sin_tarea: orq(200, 800, 60)
            # supervisor: (40+50, 100+200, 10+20) = (90, 300, 30)
            # sin_atribuir: (60, 150, 15)
            # ajenos: run_otro(300, 900, 70) + otro_repo(70, 300, 25) = (370, 1200, 95)
            # total: (820, 2850, 250)
            self.assertEqual(part["tareas"], {"entrada_nueva": 100, "cache_leida": 400, "salida": 50})
            self.assertEqual(part["sin_tarea"], {"entrada_nueva": 200, "cache_leida": 800, "salida": 60})
            self.assertEqual(part["supervisor"], {"entrada_nueva": 90, "cache_leida": 300, "salida": 30})
            self.assertEqual(part["sin_atribuir"], {"entrada_nueva": 60, "cache_leida": 150, "salida": 15})
            self.assertEqual(part["ajenos"], {"entrada_nueva": 370, "cache_leida": 1200, "salida": 95})
            self.assertEqual(part["total"], {"entrada_nueva": 820, "cache_leida": 2850, "salida": 250})
            for k in ("entrada_nueva", "cache_leida", "salida"):
                self.assertEqual(
                    part["tareas"][k] + part["sin_tarea"][k] + part["supervisor"][k] + part["sin_atribuir"][k] + part["ajenos"][k],
                    part["total"][k],
                )

    def test_req4_vueltas_por_estructura(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            otel_dir = base / "otel"
            otel_dir.mkdir()

            def _ev_cx(ts, term, inp, out):
                return json.dumps({
                    "recibido": ts, "senal": "logs", "servicio": "codex_cli_rs",
                    "recurso": {"service.name": "codex_cli_rs", "orca.terminal.handle": term},
                    "nombre": "codex.sse_event", "inicio": ts,
                    "atributos": {"conversation.id": f"c_{term}", "model": "gpt-6.2-sol",
                                  "input_token_count": inp, "output_token_count": out},
                })

            (otel_dir / "2026-12-14.jsonl").write_text("\n".join([
                # Paso 1 aceptado con worker parado y relanzado -> NO es vuelta
                _ev_cx("2026-12-14T10:01:00Z", "t_p1_stop", 100, 10),
                _ev_cx("2026-12-14T10:02:00Z", "t_p1_ok", 200, 20),
                # Paso 2 aceptado con 2 arreglos, uno relanzado (2 dispatches) -> 2 vueltas
                _ev_cx("2026-12-14T10:03:00Z", "t_p2_arr1", 300, 30),
                _ev_cx("2026-12-14T10:04:00Z", "t_p2_arr2_d1", 400, 40),
                _ev_cx("2026-12-14T10:05:00Z", "t_p2_arr2_d2", 500, 50),
                # Paso 3 NO aceptado con worker parado/relanzado -> 1 vuelta
                _ev_cx("2026-12-14T10:06:00Z", "t_p3_d1", 600, 60),
                _ev_cx("2026-12-14T10:07:00Z", "t_p3_d2", 700, 70),
                # Prueba final 1 fallida por body + su arreglo hijo -> 1 vuelta con suma de ambos
                _ev_cx("2026-12-14T10:08:00Z", "t_pf1", 800, 80),
                _ev_cx("2026-12-14T10:09:00Z", "t_pf1_arr", 900, 90),
                # Prueba final 2 aprobada -> NO es vuelta
                _ev_cx("2026-12-14T10:10:00Z", "t_pf2", 150, 15),
                # Arreglo sin padre -> aparte
                _ev_cx("2026-12-14T10:11:00Z", "t_arr_raiz", 250, 25),
            ]) + "\n", encoding="utf-8")

            mensajes = [
                _msg("msg_alta", "alta: intent/demo/intent.md",
                     f"proyecto: {base}/demo · rama: feat/demo · run: run_demo · perfil: claude-personal",
                     created_at="2026-12-14T10:00:00Z"),
            ]
            tasks = [
                {"id": "p1", "run_id": "run_demo", "parent_id": None, "task_title": "paso 1: uno",
                 "status": "completed", "result": "aceptado: p1_c · abc",
                 "created_at": "2026-12-14T10:00:30Z", "completed_at": "2026-12-14T10:02:30Z"},
                {"id": "p1_c", "run_id": "run_demo", "parent_id": "p1", "task_title": "worker uno",
                 "status": "completed", "created_at": "2026-12-14T10:00:40Z", "completed_at": "2026-12-14T10:02:20Z",
                 "dispatch_id": "d_p1_2"},
                {"id": "p2", "run_id": "run_demo", "parent_id": None, "task_title": "paso 2: dos",
                 "status": "completed", "result": "aceptado: p2_arr2 · def",
                 "created_at": "2026-12-14T10:02:40Z", "completed_at": "2026-12-14T10:05:30Z"},
                {"id": "p2_arr1", "run_id": "run_demo", "parent_id": "p2", "task_title": "arreglo paso 2: lint",
                 "status": "completed", "created_at": "2026-12-14T10:02:50Z", "completed_at": "2026-12-14T10:03:20Z",
                 "dispatch_id": "d_p2_a1"},
                {"id": "p2_arr2", "run_id": "run_demo", "parent_id": "p2", "task_title": "arreglo paso 2: tests",
                 "status": "completed", "created_at": "2026-12-14T10:03:30Z", "completed_at": "2026-12-14T10:05:20Z",
                 "dispatch_id": "d_p2_a2_2"},
                {"id": "p3", "run_id": "run_demo", "parent_id": None, "task_title": "paso 3: tres",
                 "status": "in_progress", "result": None,
                 "created_at": "2026-12-14T10:05:40Z", "completed_at": None},
                {"id": "p3_c", "run_id": "run_demo", "parent_id": "p3", "task_title": "hija sin nombre arreglo",
                 "status": "in_progress", "created_at": "2026-12-14T10:05:50Z", "completed_at": None,
                 "dispatch_id": "d_p3_2"},
                {"id": "pf1", "run_id": "run_demo", "parent_id": None, "task_title": "prueba final",
                 "status": "completed",
                 "result": json.dumps({"body": "prueba final: falla · commit abc123\n- pytest -> exit 1"}),
                 "created_at": "2026-12-14T10:07:30Z", "completed_at": "2026-12-14T10:08:30Z",
                 "dispatch_id": "d_pf1"},
                {"id": "pf1_arr", "run_id": "run_demo", "parent_id": "pf1", "task_title": "arreglo prueba final: fix",
                 "status": "completed", "created_at": "2026-12-14T10:08:40Z", "completed_at": "2026-12-14T10:09:30Z",
                 "dispatch_id": "d_pf1_arr"},
                {"id": "pf2", "run_id": "run_demo", "parent_id": None, "task_title": "prueba final",
                 "status": "completed",
                 "result": json.dumps({"body": "prueba final: aprueba · commit def456\n- pytest -> exit 0"}),
                 "created_at": "2026-12-14T10:09:40Z", "completed_at": "2026-12-14T10:10:30Z",
                 "dispatch_id": "d_pf2"},
                {"id": "arr_raiz", "run_id": "run_demo", "parent_id": None, "task_title": "arreglo: suelto",
                 "status": "completed", "created_at": "2026-12-14T10:10:40Z", "completed_at": "2026-12-14T10:11:30Z",
                 "dispatch_id": "d_arr_raiz"},
            ]
            workers = [
                {"dispatchId": "d_p1_1", "taskId": "p1_c", "runId": "run_demo", "agentTerminalHandle": "t_p1_stop",
                 "dispatchStatus": "failed", "workerState": "stopped", "projection": {"outcome": "stopped"}},
                {"dispatchId": "d_p1_2", "taskId": "p1_c", "runId": "run_demo", "agentTerminalHandle": "t_p1_ok",
                 "dispatchStatus": "completed", "workerState": "succeeded", "projection": {"outcome": "succeeded"}},
                {"dispatchId": "d_p2_a1", "taskId": "p2_arr1", "runId": "run_demo", "agentTerminalHandle": "t_p2_arr1",
                 "dispatchStatus": "completed", "workerState": "succeeded", "projection": {"outcome": "succeeded"}},
                {"dispatchId": "d_p2_a2_1", "taskId": "p2_arr2", "runId": "run_demo", "agentTerminalHandle": "t_p2_arr2_d1",
                 "dispatchStatus": "failed", "workerState": "stopped", "projection": {"outcome": "stopped"}},
                {"dispatchId": "d_p2_a2_2", "taskId": "p2_arr2", "runId": "run_demo", "agentTerminalHandle": "t_p2_arr2_d2",
                 "dispatchStatus": "completed", "workerState": "succeeded", "projection": {"outcome": "succeeded"}},
                {"dispatchId": "d_p3_1", "taskId": "p3_c", "runId": "run_demo", "agentTerminalHandle": "t_p3_d1",
                 "dispatchStatus": "failed", "workerState": "stopped", "projection": {"outcome": "stopped"}},
                {"dispatchId": "d_p3_2", "taskId": "p3_c", "runId": "run_demo", "agentTerminalHandle": "t_p3_d2",
                 "dispatchStatus": "dispatched", "workerState": "working", "projection": {"outcome": "in_progress"}},
                {"dispatchId": "d_pf1", "taskId": "pf1", "runId": "run_demo", "agentTerminalHandle": "t_pf1",
                 "dispatchStatus": "completed", "workerState": "succeeded", "projection": {"outcome": "succeeded"}},
                {"dispatchId": "d_pf1_arr", "taskId": "pf1_arr", "runId": "run_demo", "agentTerminalHandle": "t_pf1_arr",
                 "dispatchStatus": "completed", "workerState": "succeeded", "projection": {"outcome": "succeeded"}},
                {"dispatchId": "d_pf2", "taskId": "pf2", "runId": "run_demo", "agentTerminalHandle": "t_pf2",
                 "dispatchStatus": "completed", "workerState": "succeeded", "projection": {"outcome": "succeeded"}},
                {"dispatchId": "d_arr_raiz", "taskId": "arr_raiz", "runId": "run_demo", "agentTerminalHandle": "t_arr_raiz",
                 "dispatchStatus": "completed", "workerState": "succeeded", "projection": {"outcome": "succeeded"}},
            ]

            res = medidas.medir_run(
                "run_demo",
                mensajes_globales=mensajes,
                tasks=tasks,
                workers=workers,
                otel_dir=otel_dir,
                repo_worktrees={str(base.resolve())},
                root_path=base,
            )

            vueltas = res["vueltas"]
            # Vueltas: p2_arr1 (300), p2_arr2 (400+500=900), p3_c (600+700=1300), pf1+pf1_arr (800+900=1700)
            # + arreglos_sin_padre: arr_raiz (250)
            vueltas_ids = {v["id"] for v in vueltas["items"]}
            self.assertEqual(vueltas_ids, {"p2_arr1", "p2_arr2", "p3_c", "pf1"})
            self.assertEqual(vueltas["cantidad"], 4)
            by_id = {v["id"]: v for v in vueltas["items"]}
            self.assertEqual(by_id["p2_arr2"]["tokens"]["entrada_nueva"], 900)
            self.assertEqual(by_id["p3_c"]["tokens"]["entrada_nueva"], 1300)
            self.assertEqual(by_id["pf1"]["tokens"]["entrada_nueva"], 1700)
            self.assertEqual(len(vueltas["arreglos_sin_padre"]), 1)
            self.assertEqual(vueltas["arreglos_sin_padre"][0]["id"], "arr_raiz")
            self.assertEqual(vueltas["arreglos_sin_padre"][0]["tokens"]["entrada_nueva"], 250)
            self.assertEqual(vueltas["total_vueltas_con_sin_padre"], 5)
            # Suma tokens vueltas: 300 + 900 + 1300 + 1700 + 250 = 4450
            self.assertEqual(vueltas["tokens"]["entrada_nueva"], 4450)

    def test_req5_req6_resumen_rango_runs_mismo_intent_supervisor_y_run_not_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            otel_dir = base / "otel"
            otel_dir.mkdir()
            (otel_dir / "2026-12-14.jsonl").write_text("\n".join([
                json.dumps({
                    "recibido": "2026-12-14T10:01:00Z", "senal": "logs", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_orq_a"},
                    "nombre": "claude_code.api_request", "inicio": "2026-12-14T10:01:00Z",
                    "atributos": {"session.id": "sa", "model": "claude-opus-5-5",
                                  "input_tokens": 100, "cache_read_tokens": 200, "output_tokens": 30, "cost_usd": 0.01},
                }),
                json.dumps({
                    "recibido": "2026-12-14T11:01:00Z", "senal": "logs", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_sup"},
                    "nombre": "claude_code.api_request", "inicio": "2026-12-14T11:01:00Z",
                    "atributos": {"session.id": "ss", "model": "claude-opus-5-5",
                                  "input_tokens": 50, "cache_read_tokens": 100, "output_tokens": 20, "cost_usd": 0.005},
                }),
                json.dumps({
                    "recibido": "2026-12-14T12:01:00Z", "senal": "logs", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_sup_silenciosa"},
                    "nombre": "claude_code.api_request", "inicio": "2026-12-14T12:01:00Z",
                    "atributos": {"session.id": "ss2", "model": "claude-opus-5-5",
                                  "input_tokens": 25, "cache_read_tokens": 75, "output_tokens": 10, "cost_usd": 0.002},
                }),
            ]) + "\n", encoding="utf-8")

            mensajes = [
                # Run A (primera alta 2026-12-14, segunda alta traspaso 2026-12-16 fuera de rango)
                _msg("m_a1", "alta: intent/demo/intent.md",
                     f"proyecto: {base}/demo · rama: feat/demo · run: run_a · perfil: claude-personal",
                     from_handle="term_orq_a", created_at="2026-12-14T10:00:00Z", run_id="run_a"),
                _msg("m_a2", "alta: intent/demo/intent.md",
                     f"proyecto: {base}/demo · rama: feat/demo · run: run_a · perfil: claude-personal",
                     from_handle="term_orq_a2", created_at="2026-12-16T10:00:00Z", run_id="run_a"),
                _msg("m_qa", "pregunta: ¿A?", "opciones: a) sí · b) no", from_handle="term_orq_a",
                     created_at="2026-12-14T10:02:00Z", run_id="run_a"),
                _msg("m_da", "decisión: m_qa", "a) sí", from_handle="term_orq_a",
                     created_at="2026-12-14T10:05:00Z", run_id="run_a"),
                _msg("m_ca", "cierre: intent/demo/intent.md", "resultado: terminado · abc",
                     from_handle="term_orq_a2", created_at="2026-12-16T11:00:00Z", run_id="run_a"),
                # Run B (comparte el mismo intent/demo/intent.md, abierto, run_not_found en Orca)
                _msg("m_b1", "alta: intent/demo/intent.md",
                     f"proyecto: {base}/demo2 · rama: feat/demo-2 · run: run_b · perfil: claude-personal",
                     from_handle="term_orq_b", created_at="2026-12-15T09:00:00Z", run_id="run_b"),
                # Run C (alta anterior al colector, 2026-12-10 -> fuera del rango 14..15)
                _msg("m_c1", "alta: intent/viejo/intent.md",
                     f"proyecto: {base}/viejo · rama: feat/viejo · run: run_c · perfil: claude-personal",
                     from_handle="term_orq_c", created_at="2026-12-10T09:00:00Z", run_id="run_c"),
            ]
            tasks_por_run = {"run_a": [], "run_b": None, "run_c": None}
            workers_por_run = {"run_a": [], "run_b": None, "run_c": None}

            res = medidas.medir_rango(
                desde=datetime(2026, 12, 14, 0, 0, 0, tzinfo=timezone.utc),
                hasta=datetime(2026, 12, 15, 23, 59, 59, tzinfo=timezone.utc),
                mensajes_globales=mensajes,
                tasks_por_run=tasks_por_run,
                workers_por_run=workers_por_run,
                otel_dir=otel_dir,
                repo_worktrees={str(base.resolve())},
                root_path=base,
                sup_terminal="term_sup",
            )
            filas = {r["run_id"]: r for r in res["runs"]}
            self.assertEqual(set(filas.keys()), {"run_a", "run_b"})
            self.assertEqual(filas["run_a"]["estado"], "terminado")
            self.assertEqual(filas["run_a"]["mayor_espera_s"], 3 * 60)
            self.assertEqual(filas["run_a"]["respuestas_pestana"], 1)
            self.assertEqual(filas["run_a"]["tokens"]["entrada_nueva"], 100)

            self.assertEqual(filas["run_b"]["estado"], "abierto")
            self.assertIn("run_not_found", filas["run_b"]["cobertura"]["motivos"])
            self.assertIsNone(filas["run_b"]["tokens"]["entrada_nueva"])

            self.assertEqual(res["supervisor"]["tokens"], {"entrada_nueva": 50, "cache_leida": 100, "salida": 20})
            self.assertEqual(res["sin_atribuir"]["tokens"], {"entrada_nueva": 25, "cache_leida": 75, "salida": 10})

            # Run C anterior al colector (2026-12-10 vs colector 2026-12-14)
            res_viejo = medidas.medir_run(
                "run_c",
                mensajes_globales=mensajes,
                tasks=None,
                workers=None,
                tasks_por_run=tasks_por_run,
                workers_por_run=workers_por_run,
                otel_dir=otel_dir,
                repo_worktrees={str(base.resolve())},
                root_path=base,
            )
            self.assertIn("anterior al colector", res_viejo["cobertura"]["motivos"])
            self.assertIn("run_not_found", res_viejo["cobertura"]["motivos"])

    def test_req3_req5_sin_atribuir_no_se_repite_en_runs_y_cierra_particion(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            otel_dir = base / "otel"
            otel_dir.mkdir()
            (otel_dir / "2026-12-14.jsonl").write_text("\n".join([
                # Orquestador run_1
                json.dumps({
                    "recibido": "2026-12-14T10:01:00Z", "senal": "logs", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_orq_1",
                                "orca.worktree.id": f"repo::{base}/r1"},
                    "nombre": "claude_code.api_request", "inicio": "2026-12-14T10:01:00Z",
                    "atributos": {"session.id": "s_o1", "model": "claude-opus-5-5",
                                  "input_tokens": 100, "cache_read_tokens": 200, "output_tokens": 20, "cost_usd": 0.01},
                }),
                # Worker run_1
                json.dumps({
                    "recibido": "2026-12-14T10:03:00Z", "senal": "logs", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_w1",
                                "orca.worktree.id": f"repo::{base}/r1"},
                    "nombre": "claude_code.api_request", "inicio": "2026-12-14T10:03:00Z",
                    "atributos": {"session.id": "s_w1", "model": "claude-opus-5-5",
                                  "input_tokens": 150, "cache_read_tokens": 300, "output_tokens": 30, "cost_usd": 0.02},
                }),
                # Orquestador run_2
                json.dumps({
                    "recibido": "2026-12-14T11:01:00Z", "senal": "logs", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_orq_2",
                                "orca.worktree.id": f"repo::{base}/r2"},
                    "nombre": "claude_code.api_request", "inicio": "2026-12-14T11:01:00Z",
                    "atributos": {"session.id": "s_o2", "model": "claude-opus-5-5",
                                  "input_tokens": 40, "cache_read_tokens": 80, "output_tokens": 10, "cost_usd": 0.005},
                }),
                # Supervisor
                json.dumps({
                    "recibido": "2026-12-14T11:30:00Z", "senal": "logs", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_sup"},
                    "nombre": "claude_code.api_request", "inicio": "2026-12-14T11:30:00Z",
                    "atributos": {"session.id": "s_sup", "model": "claude-opus-5-5",
                                  "input_tokens": 50, "cache_read_tokens": 100, "output_tokens": 12, "cost_usd": 0.006},
                }),
                # Consumo sin atribuir en la ventana
                json.dumps({
                    "recibido": "2026-12-14T12:00:00Z", "senal": "logs", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_suelta",
                                "orca.worktree.id": f"repo::{base}"},
                    "nombre": "claude_code.api_request", "inicio": "2026-12-14T12:00:00Z",
                    "atributos": {"session.id": "s_sa", "model": "claude-opus-5-5",
                                  "input_tokens": 75, "cache_read_tokens": 125, "output_tokens": 15, "cost_usd": 0.008},
                }),
                # Ajeno (otro repo)
                json.dumps({
                    "recibido": "2026-12-14T12:30:00Z", "senal": "logs", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_ext",
                                "orca.worktree.id": "repo::/otro/repo"},
                    "nombre": "claude_code.api_request", "inicio": "2026-12-14T12:30:00Z",
                    "atributos": {"session.id": "s_ext", "model": "claude-opus-5-5",
                                  "input_tokens": 25, "cache_read_tokens": 55, "output_tokens": 5, "cost_usd": 0.003},
                }),
            ]) + "\n", encoding="utf-8")

            mensajes = [
                _msg("m_1", "alta: intent/r1/intent.md",
                     f"proyecto: {base}/r1 · rama: feat/r1 · run: run_1 · perfil: claude-personal",
                     from_handle="term_orq_1", created_at="2026-12-14T10:00:00Z", run_id="run_1"),
                _msg("m_2", "alta: intent/r2/intent.md",
                     f"proyecto: {base}/r2 · rama: feat/r2 · run: run_2 · perfil: claude-personal",
                     from_handle="term_orq_2", created_at="2026-12-14T11:00:00Z", run_id="run_2"),
            ]
            tasks_por_run = {
                "run_1": [
                    {"id": "t_p1", "run_id": "run_1", "parent_id": None, "task_title": "paso 1: uno",
                     "status": "completed", "result": "aceptado: t_w1 · abc",
                     "created_at": "2026-12-14T10:02:00Z", "completed_at": "2026-12-14T10:04:00Z"},
                    {"id": "t_w1", "run_id": "run_1", "parent_id": "t_p1", "task_title": "impl paso 1",
                     "status": "completed", "created_at": "2026-12-14T10:02:30Z", "completed_at": "2026-12-14T10:03:30Z",
                     "dispatch_id": "ctx_w1"},
                ],
                "run_2": [],
            }
            workers_por_run = {
                "run_1": [
                    {"dispatchId": "ctx_w1", "taskId": "t_w1", "runId": "run_1",
                     "agentTerminalHandle": "term_w1", "dispatchStatus": "completed", "workerState": "succeeded",
                     "resource": {"worktreeId": f"repo::{base}/r1"},
                     "projection": {"provider": {"id": genai.PROVEEDOR_CLAUDE_CODE, "model": "claude-opus-5-5"}, "outcome": "succeeded"}},
                ],
                "run_2": [],
            }
            repo_worktrees = {str(base.resolve()), str((base / "r1").resolve()), str((base / "r2").resolve())}

            res_rango = medidas.medir_rango(
                desde=datetime(2026, 12, 14, 0, 0, 0, tzinfo=timezone.utc),
                hasta=datetime(2026, 12, 14, 23, 59, 59, tzinfo=timezone.utc),
                mensajes_globales=mensajes,
                tasks_por_run=tasks_por_run,
                workers_por_run=workers_por_run,
                otel_dir=otel_dir,
                repo_worktrees=repo_worktrees,
                root_path=base,
                sup_terminal="term_sup",
            )
            self.assertEqual(len(res_rango["runs"]), 2)
            self.assertEqual(res_rango["sin_atribuir"]["tokens"], {"entrada_nueva": 75, "cache_leida": 125, "salida": 15})
            for fila in res_rango["runs"]:
                self.assertEqual(set(fila["sin_tarea"].keys()), {"orquestador", "consulta"})
                self.assertNotIn("sin_atribuir", fila["sin_tarea"])
                self.assertNotIn("sin_atribuir", fila)
                self.assertNotIn("sin_atribuir_ventana", fila)

            res_run = medidas.medir_run(
                "run_1",
                mensajes_globales=mensajes,
                tasks=tasks_por_run["run_1"],
                workers=workers_por_run["run_1"],
                tasks_por_run=tasks_por_run,
                workers_por_run=workers_por_run,
                otel_dir=otel_dir,
                repo_worktrees=repo_worktrees,
                root_path=base,
                sup_terminal="term_sup",
            )
            self.assertEqual(set(res_run["sin_tarea"].keys()), {"orquestador", "consulta"})
            self.assertNotIn("sin_atribuir", res_run["sin_tarea"])
            self.assertEqual(res_run["sin_atribuir_ventana"]["tokens"], {"entrada_nueva": 75, "cache_leida": 125, "salida": 15})
            self.assertEqual(res_run["sin_atribuir_ventana"]["alcance"], "ventana")
            self.assertIn("ventana", res_run["sin_atribuir_ventana"]["rotulo"].lower())

            part = res_run["particion"]
            self.assertEqual(part["tareas"], {"entrada_nueva": 150, "cache_leida": 300, "salida": 30})
            self.assertEqual(part["sin_tarea"], {"entrada_nueva": 100, "cache_leida": 200, "salida": 20})
            self.assertEqual(part["supervisor"], {"entrada_nueva": 50, "cache_leida": 100, "salida": 12})
            self.assertEqual(part["sin_atribuir"], {"entrada_nueva": 75, "cache_leida": 125, "salida": 15})
            self.assertEqual(part["ajenos"], {"entrada_nueva": 65, "cache_leida": 135, "salida": 15})
            self.assertEqual(part["total"], {"entrada_nueva": 440, "cache_leida": 860, "salida": 92})
            for k in ("entrada_nueva", "cache_leida", "salida"):
                self.assertEqual(
                    part["tareas"][k] + part["sin_tarea"][k] + part["supervisor"][k] + part["sin_atribuir"][k] + part["ajenos"][k],
                    part["total"][k],
                )

    def test_fixtures_reales_y_errores_controlados(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            repo_str = str(base)
            inbox = json.loads((FIXTURES / "inbox.json").read_text(encoding="utf-8").replace("$REPO", repo_str))
            tasks = json.loads((FIXTURES / "task-list-run_demo.json").read_text(encoding="utf-8").replace("$REPO", repo_str))
            workers = json.loads((FIXTURES / "worker-list-run_demo.json").read_text(encoding="utf-8").replace("$REPO", repo_str))
            terminals = json.loads((FIXTURES / "terminal-list.json").read_text(encoding="utf-8").replace("$REPO", repo_str))
            otel_dir = base / "otel"
            otel_dir.mkdir()
            (otel_dir / "2026-12-14.jsonl").write_text(
                (FIXTURES / "2026-12-14.jsonl").read_text(encoding="utf-8").replace("$REPO", repo_str),
                encoding="utf-8",
            )

            res = medidas.medir_run(
                "run_demo",
                mensajes_globales=inbox["result"]["messages"],
                tasks=tasks["result"]["tasks"],
                workers=workers["result"]["workers"],
                otel_dir=otel_dir,
                repo_worktrees={str(base.resolve()), str((base / "demo").resolve()), str((base / "demo-w1").resolve())},
                root_path=base,
                sup_terminal="term_sup",
                supervisor_run="run_sup",
                terminals_list=terminals["result"]["terminals"],
            )
            self.assertEqual(res["estado"], "terminado")
            self.assertEqual(res["mayor_espera_s"], 120)
            self.assertEqual(res["preguntas"]["por_canal"]["canal sin datos"], 1)
            self.assertEqual(res["vueltas"]["cantidad"], 0)
            self.assertEqual(res["sin_tarea"]["orquestador"]["tokens"],
                             {"entrada_nueva": 530, "cache_leida": 400, "salida": 235})
            self.assertNotIn("sin_atribuir", res["sin_tarea"])
            self.assertEqual(res["sin_atribuir_ventana"]["tokens"],
                             {"entrada_nueva": 300, "cache_leida": 0, "salida": 45})
            self.assertEqual(res["particion"]["sin_atribuir"],
                             {"entrada_nueva": 300, "cache_leida": 0, "salida": 45})
            self.assertEqual(res["particion"]["supervisor"],
                             {"entrada_nueva": 60, "cache_leida": 0, "salida": 20})
            self.assertEqual(res["costo_rotulo"], "estimación")
            self.assertTrue(res["cobertura"]["total_parcial"])

            with self.assertRaises(medidas.MedidasError) as ctx:
                medidas.medir_run(
                    "run_inexistente",
                    mensajes_globales=inbox["result"]["messages"],
                    tasks=[],
                    workers=[],
                    otel_dir=otel_dir,
                )
            self.assertEqual(ctx.exception.code, "run_not_found")

            # Directorio pasado como registro -> MedidasError sin tragar OSError
            with self.assertRaises(medidas.MedidasError) as ctx_reg:
                medidas.leer_registro_respuestas(otel_dir)
            self.assertEqual(ctx_reg.exception.code, "registry_read_failed")

    def test_cadena_reemplaza_abierta_y_modelo_sin_tarifa(self):
        ahora = datetime(2026, 12, 14, 10, 30, 0, tzinfo=timezone.utc)
        mensajes = [
            _msg("msg_q1", "pregunta: ¿1?", "opciones: a) sí · b) no", created_at="2026-12-14T10:00:00Z"),
            _msg("msg_q2", "pregunta: ¿2? (reemplaza a msg_q1)", "opciones: a) sí · b) no", created_at="2026-12-14T10:10:00Z"),
        ]
        res = medidas.analizar_preguntas(mensajes, ahora=ahora)
        por_id = {q["id"]: q for q in res["preguntas"]}
        self.assertEqual(por_id["msg_q1"]["estado"], "reemplazada")
        self.assertEqual(por_id["msg_q1"]["espera_s"], 30 * 60)
        self.assertEqual(por_id["msg_q2"]["estado"], "abierta")
        self.assertEqual(por_id["msg_q2"]["espera_s"], 20 * 60)
        self.assertEqual(res["respuestas_denis"], 0)

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            otel_dir = base / "otel"
            otel_dir.mkdir()
            (otel_dir / "2026-12-14.jsonl").write_text(json.dumps({
                "recibido": "2026-12-14T10:01:00Z", "senal": "logs", "servicio": "codex_cli_rs",
                "recurso": {"service.name": "codex_cli_rs", "orca.terminal.handle": "term_orq_1"},
                "nombre": "codex.sse_event", "inicio": "2026-12-14T10:01:00Z",
                "atributos": {"conversation.id": "c1", "model": "gpt-desconocido",
                              "input_token_count": 100, "output_token_count": 20},
            }) + "\n", encoding="utf-8")
            alta = [_msg("m_alta", "alta: intent/demo/intent.md",
                         f"proyecto: {base}/demo · rama: feat/demo · run: run_demo · perfil: claude-personal",
                         from_handle="term_orq_1", created_at="2026-12-14T10:00:00Z")]
            r_unk = medidas.medir_run("run_demo", mensajes_globales=alta, tasks=[], workers=[],
                                      otel_dir=otel_dir, root_path=base)
            self.assertIsNone(r_unk["costo_usd"])
            self.assertIsNone(r_unk["costo_rotulo"])
            self.assertEqual(r_unk["sin_tarea"]["orquestador"]["sin_tarifa_modelos"], ["gpt-desconocido"])

    def test_tarea_con_intento_sin_tokens_propaga_total_parcial_y_motivo_al_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            otel_dir = base / "otel"
            otel_dir.mkdir()
            (otel_dir / "2026-12-14.jsonl").write_text("\n".join([
                json.dumps({
                    "recibido": "2026-12-14T10:01:00Z", "senal": "logs", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_orq"},
                    "nombre": "claude_code.api_request", "inicio": "2026-12-14T10:01:00Z",
                    "atributos": {"session.id": "s_orq", "model": "claude-opus-5-5",
                                  "input_tokens": 100, "cache_read_tokens": 200, "output_tokens": 20, "cost_usd": 0.01},
                }),
                json.dumps({
                    "recibido": "2026-12-14T10:03:00Z", "senal": "logs", "servicio": "codex_cli_rs",
                    "recurso": {"service.name": "codex_cli_rs", "orca.terminal.handle": "term_w_ok"},
                    "nombre": "codex.sse_event", "inicio": "2026-12-14T10:03:00Z",
                    "atributos": {"conversation.id": "c_ok", "model": "gpt-6.2-sol",
                                  "input_token_count": 120, "cached_token_count": 20, "output_token_count": 15},
                }),
            ]) + "\n", encoding="utf-8")

            mensajes = [
                _msg("m_alta", "alta: intent/demo/intent.md",
                     f"proyecto: {base}/demo · rama: feat/demo · run: run_demo · perfil: claude-personal",
                     from_handle="term_orq", created_at="2026-12-14T10:00:00Z"),
            ]
            tasks = [
                {"id": "t_1", "run_id": "run_demo", "parent_id": None, "task_title": "impl paso 1",
                 "status": "completed", "created_at": "2026-12-14T10:02:00Z", "dispatch_id": "ctx_ok"},
            ]
            workers = [
                {"dispatchId": "ctx_miss", "taskId": "t_1", "runId": "run_demo",
                 "agentTerminalHandle": "term_w_miss", "dispatchStatus": "failed", "workerState": "stopped",
                 "resource": {"releaseCompletedAt": "2026-12-14T10:02:30Z"}},
                {"dispatchId": "ctx_ok", "taskId": "t_1", "runId": "run_demo",
                 "agentTerminalHandle": "term_w_ok", "dispatchStatus": "completed", "workerState": "succeeded"},
            ]
            res = medidas.medir_run(
                "run_demo", mensajes_globales=mensajes, tasks=tasks, workers=workers,
                otel_dir=otel_dir, root_path=base,
            )
            self.assertTrue(res["tareas"][0]["total_parcial"])
            self.assertEqual(res["tareas"][0]["sin_datos_motivo"], "sin telemetría")
            self.assertTrue(res["cobertura"]["total_parcial"])
            self.assertIn("sin telemetría", res["cobertura"]["motivos"])

    def test_costo_parcial_y_sin_tarifa_llegan_a_todos_sin_volver_parcial_los_tokens(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            otel_dir = base / "otel"
            otel_dir.mkdir()

            def _cx(ts, term, mod, inp, out):
                return json.dumps({
                    "recibido": ts, "senal": "logs", "servicio": "codex_cli_rs",
                    "recurso": {"service.name": "codex_cli_rs", "orca.terminal.handle": term},
                    "nombre": "codex.sse_event", "inicio": ts,
                    "atributos": {"conversation.id": f"c_{term}_{mod}", "model": mod,
                                  "input_token_count": inp, "output_token_count": out},
                })

            (otel_dir / "2026-12-14.jsonl").write_text("\n".join([
                _cx("2026-12-14T10:01:00Z", "term_orq", "gpt-6.2-sol", 100, 10),
                _cx("2026-12-14T10:03:00Z", "term_w_arr", "gpt-6.2-sol", 200, 20),
                _cx("2026-12-14T10:04:00Z", "term_w_arr", "gpt-desconocido", 50, 5),
                _cx("2026-12-14T10:05:00Z", "term_sup", "gpt-6.2-sol", 100, 10),
                _cx("2026-12-14T10:06:00Z", "term_sup", "gpt-desconocido", 40, 4),
                _cx("2026-12-14T10:07:00Z", "term_sa", "gpt-6.2-sol", 100, 10),
                _cx("2026-12-14T10:08:00Z", "term_sa", "gpt-desconocido", 30, 3),
            ]) + "\n", encoding="utf-8")

            mensajes = [
                _msg("m_alta", "alta: intent/demo/intent.md",
                     f"proyecto: {base}/demo · rama: feat/demo · run: run_demo · perfil: claude-personal",
                     from_handle="term_orq", created_at="2026-12-14T10:00:00Z"),
            ]
            tasks_por_run = {"run_demo": [
                {"id": "p1", "run_id": "run_demo", "parent_id": None, "task_title": "paso 1: x",
                 "status": "completed", "result": "aceptado: t_arr · abc", "created_at": "2026-12-14T10:02:00Z"},
                {"id": "t_arr", "run_id": "run_demo", "parent_id": "p1", "task_title": "arreglo paso 1",
                 "status": "completed", "created_at": "2026-12-14T10:02:30Z", "dispatch_id": "ctx_arr"},
            ]}
            workers_por_run = {"run_demo": [
                {"dispatchId": "ctx_arr", "taskId": "t_arr", "runId": "run_demo",
                 "agentTerminalHandle": "term_w_arr", "dispatchStatus": "completed", "workerState": "succeeded"},
            ]}
            res = medidas.medir_rango(
                desde=datetime(2026, 12, 14, 0, 0, 0, tzinfo=timezone.utc),
                hasta=datetime(2026, 12, 14, 23, 59, 59, tzinfo=timezone.utc),
                mensajes_globales=mensajes,
                tasks_por_run=tasks_por_run,
                workers_por_run=workers_por_run,
                otel_dir=otel_dir,
                repo_worktrees={str(base.resolve())},
                root_path=base,
                sup_terminal="term_sup",
            )
            r = res["runs"][0]
            self.assertFalse(r["cobertura"]["total_parcial"])
            self.assertTrue(r["costo_parcial"])
            self.assertEqual(r["sin_tarifa_modelos"], ["gpt-desconocido"])
            self.assertFalse(r["tareas"][0]["total_parcial"])
            self.assertTrue(r["tareas"][0]["costo_parcial"])
            self.assertEqual(r["tareas"][0]["sin_tarifa_modelos"], ["gpt-desconocido"])
            self.assertFalse(r["vueltas"]["total_parcial"])
            self.assertTrue(r["vueltas"]["costo_parcial"])
            self.assertEqual(r["vueltas"]["sin_tarifa_modelos"], ["gpt-desconocido"])
            self.assertTrue(r["vueltas"]["items"][0]["costo_parcial"])
            self.assertEqual(r["vueltas"]["items"][0]["sin_tarifa_modelos"], ["gpt-desconocido"])
            self.assertFalse(res["supervisor"]["total_parcial"])
            self.assertTrue(res["supervisor"]["costo_parcial"])
            self.assertEqual(res["supervisor"]["sin_tarifa_modelos"], ["gpt-desconocido"])
            self.assertFalse(res["sin_atribuir"]["total_parcial"])
            self.assertTrue(res["sin_atribuir"]["costo_parcial"])
            self.assertEqual(res["sin_atribuir"]["sin_tarifa_modelos"], ["gpt-desconocido"])

    def test_tarea_sin_worker_particion_none_y_sin_colector(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            otel_dir = base / "otel"
            otel_dir.mkdir()
            (otel_dir / "2026-12-14.jsonl").write_text(json.dumps({
                "recibido": "2026-12-14T10:01:00Z", "senal": "logs", "servicio": "claude-code",
                "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_orq"},
                "nombre": "claude_code.api_request", "inicio": "2026-12-14T10:01:00Z",
                "atributos": {"session.id": "s_orq", "model": "claude-opus-5-5",
                              "input_tokens": 100, "cache_read_tokens": 200, "output_tokens": 20, "cost_usd": 0.01},
            }) + "\n", encoding="utf-8")

            mensajes = [
                _msg("m_alta", "alta: intent/demo/intent.md",
                     f"proyecto: {base}/demo · rama: feat/demo · run: run_demo · perfil: claude-personal",
                     from_handle="term_orq", created_at="2026-12-14T10:00:00Z"),
            ]
            tasks = [
                {"id": "t_sin_w", "run_id": "run_demo", "parent_id": None, "task_title": "tarea pendiente",
                 "status": "pending", "created_at": "2026-12-14T10:02:00Z"},
            ]
            res = medidas.medir_run(
                "run_demo", mensajes_globales=mensajes, tasks=tasks, workers=[],
                otel_dir=otel_dir, root_path=base,
            )
            self.assertEqual(res["cobertura"]["agentes_con_datos"], 1)
            self.assertEqual(res["cobertura"]["agentes_total"], 1)
            self.assertFalse(res["cobertura"]["total_parcial"])
            self.assertEqual(res["cobertura"]["motivos"], [])
            self.assertEqual(res["tareas"][0]["sin_datos_motivo"], "sin worker")
            self.assertFalse(res["tareas"][0]["total_parcial"])
            for clave in ("tareas", "supervisor", "sin_atribuir", "ajenos"):
                self.assertEqual(
                    res["particion"][clave],
                    {"entrada_nueva": None, "cache_leida": None, "salida": None},
                    f"particion[{clave}] debe conservar None",
                )

            # Sin carpeta del colector -> motivo distinto de sin telemetría
            res_no_dir = medidas.medir_run(
                "run_demo", mensajes_globales=mensajes, tasks=tasks, workers=[
                    {"dispatchId": "ctx_1", "taskId": "t_sin_w", "runId": "run_demo",
                     "agentTerminalHandle": "term_w1", "dispatchStatus": "completed", "workerState": "succeeded"},
                ],
                otel_dir=base / "no_existe", root_path=base,
            )
            self.assertEqual(
                res_no_dir["cobertura"]["motivos"],
                ["sin colector: no existe la carpeta de telemetría"],
            )
            self.assertEqual(
                res_no_dir["tareas"][0]["sin_datos_motivo"],
                "sin colector: no existe la carpeta de telemetría",
            )

    def test_rango_run_cerrado_acota_a_alta_cierre_y_coincide_con_slug(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            otel_dir = base / "otel"
            otel_dir.mkdir()

            def _ev(ts, term, wt, inp, out):
                return json.dumps({
                    "recibido": ts, "senal": "logs", "servicio": "claude-code",
                    "recurso": {
                        "service.name": "claude-code",
                        **({"orca.terminal.handle": term} if term else {}),
                        "orca.worktree.id": f"repo::{wt}",
                    },
                    "nombre": "claude_code.api_request", "inicio": ts,
                    "atributos": {"session.id": f"s_{term}_{ts}", "model": "claude-opus-5-5",
                                  "input_tokens": inp, "cache_read_tokens": 0, "output_tokens": out, "cost_usd": 0.01},
                })

            wt_demo = base / "demo"
            (otel_dir / "2026-12-14.jsonl").write_text("\n".join([
                # Antes de alta (en rango) -> sin atribuir
                _ev("2026-12-14T09:30:00Z", "term_orq", wt_demo, 300, 30),
                # Dentro de [10:00, 11:00]
                _ev("2026-12-14T10:05:00Z", "term_orq", wt_demo, 100, 10),
                _ev("2026-12-14T10:10:00Z", "term_w", wt_demo, 200, 20),
                _ev("2026-12-14T10:15:00Z", "term_fable", wt_demo, 50, 5),
                # Posterior al cierre (en rango) -> sin atribuir
                _ev("2026-12-14T11:30:00Z", "term_orq", wt_demo, 400, 40),
                _ev("2026-12-14T11:35:00Z", "term_w", wt_demo, 500, 50),
                _ev("2026-12-14T11:38:00Z", "term_fable", wt_demo, 60, 6),
                _ev("2026-12-14T11:40:00Z", None, wt_demo, 70, 7),
            ]) + "\n", encoding="utf-8")
            (otel_dir / "2026-12-15.jsonl").write_text(
                _ev("2026-12-15T12:00:00Z", "term_orq", wt_demo, 800, 80) + "\n",
                encoding="utf-8",
            )

            mensajes = [
                _msg("m_alta", "alta: intent/demo/intent.md",
                     f"proyecto: {wt_demo} · rama: feat/demo · run: run_cerrado · perfil: claude-personal",
                     from_handle="term_orq", created_at="2026-12-14T10:00:00Z", run_id="run_cerrado"),
                _msg("m_con", "8.3: consulta", "ok",
                     from_handle="term_fable", to_handle="run:run_cerrado",
                     created_at="2026-12-14T10:12:00Z", run_id="run_cerrado"),
                _msg("m_cierre", "cierre: intent/demo/intent.md", "resultado: terminado · abc123",
                     from_handle="term_orq", created_at="2026-12-14T11:00:00Z", run_id="run_cerrado"),
                # Otro run abierto en rango para forzar lectura de días posteriores
                _msg("m_ab", "alta: intent/ab/intent.md",
                     f"proyecto: {base}/ab · rama: feat/ab · run: run_ab · perfil: claude-personal",
                     from_handle="term_orq_ab", created_at="2026-12-14T12:00:00Z", run_id="run_ab"),
            ]
            tasks_por_run = {
                "run_cerrado": [
                    {"id": "t_w", "run_id": "run_cerrado", "parent_id": None, "task_title": "impl",
                     "status": "completed", "created_at": "2026-12-14T10:05:00Z", "dispatch_id": "ctx_w"},
                ],
                "run_ab": [],
            }
            workers_por_run = {
                "run_cerrado": [
                    {"dispatchId": "ctx_w", "taskId": "t_w", "runId": "run_cerrado",
                     "agentTerminalHandle": "term_w", "dispatchStatus": "completed", "workerState": "succeeded",
                     "resource": {"worktreeId": f"repo::{wt_demo}"}},
                ],
                "run_ab": [],
            }
            repo_wts = {str(base.resolve()), str(wt_demo.resolve()), str((base / "ab").resolve())}

            res_slug = medidas.medir_run(
                "run_cerrado",
                mensajes_globales=mensajes,
                tasks=tasks_por_run["run_cerrado"],
                workers=workers_por_run["run_cerrado"],
                tasks_por_run=tasks_por_run,
                workers_por_run=workers_por_run,
                otel_dir=otel_dir,
                repo_worktrees=repo_wts,
                root_path=base,
                t_min=datetime(2026, 12, 14, 10, 0, 0, tzinfo=timezone.utc),
                t_max=datetime(2026, 12, 14, 11, 0, 0, tzinfo=timezone.utc),
            )
            res_rango = medidas.medir_rango(
                desde=datetime(2026, 12, 14, 0, 0, 0, tzinfo=timezone.utc),
                hasta=datetime(2026, 12, 14, 23, 59, 59, tzinfo=timezone.utc),
                mensajes_globales=mensajes,
                tasks_por_run=tasks_por_run,
                workers_por_run=workers_por_run,
                otel_dir=otel_dir,
                repo_worktrees=repo_wts,
                root_path=base,
            )
            fila_cerrado = next(r for r in res_rango["runs"] if r["run_id"] == "run_cerrado")
            self.assertEqual(fila_cerrado["tokens"], {"entrada_nueva": 350, "cache_leida": 0, "salida": 35})
            self.assertEqual(fila_cerrado["tokens"], res_slug["tokens"])
            self.assertEqual(res_rango["sin_atribuir"]["tokens"], {"entrada_nueva": 1330, "cache_leida": 0, "salida": 133})

    def test_preguntas_no_se_mezclan_entre_runs_de_misma_terminal(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            otel_dir = base / "otel"
            otel_dir.mkdir()
            mensajes = [
                _msg("m_a1", "alta: intent/uno/intent.md",
                     f"proyecto: {base}/u · rama: feat/u · run: run_1 · perfil: claude-personal",
                     from_handle="term_shared", created_at="2026-12-14T10:00:00Z", run_id="run_1"),
                _msg("m_q1", "pregunta: ¿Run 1?", "opciones: a) sí · b) no",
                     from_handle="term_shared", to_handle="run:run_sup",
                     created_at="2026-12-14T10:05:00Z", run_id="run_1"),
                _msg("m_c1", "cierre: intent/uno/intent.md", "resultado: terminado · abc",
                     from_handle="term_shared", created_at="2026-12-14T10:30:00Z", run_id="run_1"),
                _msg("m_a2", "alta: intent/dos/intent.md",
                     f"proyecto: {base}/d · rama: feat/d · run: run_2 · perfil: claude-personal",
                     from_handle="term_shared", created_at="2026-12-14T11:00:00Z", run_id="run_2"),
                _msg("m_q2", "pregunta: ¿Run 2?", "opciones: a) sí · b) no",
                     from_handle="term_shared", to_handle="run:run_sup",
                     created_at="2026-12-14T11:05:00Z", run_id="run_2"),
            ]
            r1 = medidas.medir_run(
                "run_1", mensajes_globales=mensajes, tasks=[], workers=[],
                otel_dir=otel_dir, root_path=base, supervisor_run="run_sup",
            )
            r2 = medidas.medir_run(
                "run_2", mensajes_globales=mensajes, tasks=[], workers=[],
                otel_dir=otel_dir, root_path=base, supervisor_run="run_sup",
            )
            self.assertEqual([q["id"] for q in r1["preguntas"]["preguntas"]], ["m_q1"])
            self.assertEqual([q["id"] for q in r2["preguntas"]["preguntas"]], ["m_q2"])

    def test_pregunta_sin_responder_corta_espera_en_cierre_si_run_cerrado(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            otel_dir = base / "otel"
            otel_dir.mkdir()
            ahora = datetime(2026, 12, 14, 12, 0, 0, tzinfo=timezone.utc)
            mensajes = [
                _msg("m_a1", "alta: intent/c/intent.md",
                     f"proyecto: {base}/c · rama: feat/c · run: run_c · perfil: claude-personal",
                     from_handle="term_c", created_at="2026-12-14T10:00:00Z", run_id="run_c"),
                _msg("m_qc", "pregunta: ¿Cerrada?", "opciones: a) sí · b) no",
                     from_handle="term_c", created_at="2026-12-14T10:10:00Z", run_id="run_c"),
                _msg("m_cc", "cierre: intent/c/intent.md", "resultado: terminado · abc",
                     from_handle="term_c", created_at="2026-12-14T10:30:00Z", run_id="run_c"),
                _msg("m_a2", "alta: intent/a/intent.md",
                     f"proyecto: {base}/a · rama: feat/a · run: run_a · perfil: claude-personal",
                     from_handle="term_a", created_at="2026-12-14T10:00:00Z", run_id="run_a"),
                _msg("m_qa", "pregunta: ¿Abierta?", "opciones: a) sí · b) no",
                     from_handle="term_a", created_at="2026-12-14T10:10:00Z", run_id="run_a"),
            ]
            rc = medidas.medir_run(
                "run_c", mensajes_globales=mensajes, tasks=[], workers=[],
                otel_dir=otel_dir, root_path=base, ahora=ahora, supervisor_run="run_sup",
            )
            ra = medidas.medir_run(
                "run_a", mensajes_globales=mensajes, tasks=[], workers=[],
                otel_dir=otel_dir, root_path=base, ahora=ahora, supervisor_run="run_sup",
            )
            self.assertEqual(rc["preguntas"]["preguntas"][0]["espera_s"], 20 * 60)
            self.assertEqual(ra["preguntas"]["preguntas"][0]["espera_s"], 110 * 60)

    def test_terminal_reutilizada_no_superpone_inicio_con_uso_anterior(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            otel_dir = base / "otel"
            otel_dir.mkdir()
            (otel_dir / "2026-12-14.jsonl").write_text("\n".join([
                json.dumps({
                    "recibido": "2026-12-14T10:02:00Z", "senal": "logs", "servicio": "codex_cli_rs",
                    "recurso": {"service.name": "codex_cli_rs", "orca.terminal.handle": "term_reused"},
                    "nombre": "codex.sse_event", "inicio": "2026-12-14T10:02:00Z",
                    "atributos": {"conversation.id": "c1", "model": "gpt-6.2-sol",
                                  "input_token_count": 100, "output_token_count": 10},
                }),
                json.dumps({
                    "recibido": "2026-12-14T10:07:00Z", "senal": "logs", "servicio": "codex_cli_rs",
                    "recurso": {"service.name": "codex_cli_rs", "orca.terminal.handle": "term_reused"},
                    "nombre": "codex.sse_event", "inicio": "2026-12-14T10:07:00Z",
                    "atributos": {"conversation.id": "c2", "model": "gpt-6.2-sol",
                                  "input_token_count": 250, "output_token_count": 25},
                }),
            ]) + "\n", encoding="utf-8")

            mensajes = [
                _msg("m_a", "alta: intent/demo/intent.md",
                     f"proyecto: {base}/demo · rama: feat/demo · run: run_demo · perfil: claude-personal",
                     from_handle="term_orq", created_at="2026-12-14T10:00:00Z"),
                {**_msg("m_wd1", "Worker done: t1", from_handle="term_reused", to_handle="run:run_demo",
                        created_at="2026-12-14T10:05:00Z", msg_type="worker_done"),
                 "payload": json.dumps({"dispatchId": "ctx_1"})},
                {**_msg("m_wd2", "Worker done: t2", from_handle="term_reused", to_handle="run:run_demo",
                        created_at="2026-12-14T10:10:00Z", msg_type="worker_done"),
                 "payload": json.dumps({"dispatchId": "ctx_2"})},
            ]
            # Ambas tareas fueron creadas a las 10:00 antes de que term_reused se liberara de ctx_1 a las 10:05.
            tasks = [
                {"id": "t_1", "run_id": "run_demo", "parent_id": None, "task_title": "paso 1 impl",
                 "status": "completed", "created_at": "2026-12-14T10:00:00Z", "completed_at": "2026-12-14T10:05:00Z",
                 "dispatch_id": "ctx_1"},
                {"id": "t_2", "run_id": "run_demo", "parent_id": None, "task_title": "paso 2 impl",
                 "status": "completed", "created_at": "2026-12-14T10:00:00Z", "completed_at": "2026-12-14T10:10:00Z",
                 "dispatch_id": "ctx_2"},
            ]
            workers = [
                {"dispatchId": "ctx_1", "taskId": "t_1", "runId": "run_demo",
                 "agentTerminalHandle": "term_reused", "dispatchStatus": "completed", "workerState": "succeeded",
                 "resource": {"releaseCompletedAt": "2026-12-14T10:05:00Z"}},
                {"dispatchId": "ctx_2", "taskId": "t_2", "runId": "run_demo",
                 "agentTerminalHandle": "term_reused", "dispatchStatus": "completed", "workerState": "succeeded",
                 "resource": {"releaseCompletedAt": "2026-12-14T10:10:00Z"}},
            ]
            res = medidas.medir_run(
                "run_demo", mensajes_globales=mensajes, tasks=tasks, workers=workers,
                otel_dir=otel_dir, root_path=base,
            )
            por_id = {t["id"]: t for t in res["tareas"]}
            self.assertEqual(por_id["t_1"]["tokens"], {"entrada_nueva": 100, "cache_leida": 0, "salida": 10})
            self.assertEqual(por_id["t_2"]["tokens"], {"entrada_nueva": 250, "cache_leida": 0, "salida": 25})

    def test_paso_cancelado_queda_en_pasos_no_aceptado_y_sus_hijas_cuentan_como_vuelta(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            otel_dir = base / "otel"
            otel_dir.mkdir()
            (otel_dir / "2026-12-14.jsonl").write_text("\n".join([
                json.dumps({
                    "recibido": "2026-12-14T10:01:00Z", "senal": "logs", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_orq"},
                    "nombre": "claude_code.api_request", "inicio": "2026-12-14T10:01:00Z",
                    "atributos": {"session.id": "s_orq", "model": "claude-opus-5-5",
                                  "input_tokens": 100, "cache_read_tokens": 0, "output_tokens": 10, "cost_usd": 0.01},
                }),
                json.dumps({
                    "recibido": "2026-12-14T10:03:00Z", "senal": "logs", "servicio": "codex_cli_rs",
                    "recurso": {"service.name": "codex_cli_rs", "orca.terminal.handle": "term_h1"},
                    "nombre": "codex.sse_event", "inicio": "2026-12-14T10:03:00Z",
                    "atributos": {"conversation.id": "c_h1", "model": "gpt-6.2-sol",
                                  "input_token_count": 80, "output_token_count": 8},
                }),
            ]) + "\n", encoding="utf-8")

            mensajes = [
                _msg("m_a", "alta: intent/demo/intent.md",
                     f"proyecto: {base}/demo · rama: feat/demo · run: run_demo · perfil: claude-personal",
                     from_handle="term_orq", created_at="2026-12-14T10:00:00Z"),
            ]
            tasks = [
                {"id": "p_canc", "run_id": "run_demo", "parent_id": None, "task_title": "paso 1: cancelado",
                 "status": "failed", "result": "cancelado por cambio de alcance",
                 "created_at": "2026-12-14T10:01:30Z"},
                {"id": "t_hija", "run_id": "run_demo", "parent_id": "p_canc", "task_title": "impl paso 1",
                 "status": "failed", "created_at": "2026-12-14T10:02:00Z", "dispatch_id": "ctx_h1"},
            ]
            workers = [
                {"dispatchId": "ctx_h1", "taskId": "t_hija", "runId": "run_demo",
                 "agentTerminalHandle": "term_h1", "dispatchStatus": "failed", "workerState": "stopped",
                 "projection": {"outcome": "stopped"}},
            ]
            res = medidas.medir_run(
                "run_demo", mensajes_globales=mensajes, tasks=tasks, workers=workers,
                otel_dir=otel_dir, root_path=base,
            )
            self.assertEqual([p["id"] for p in res["pasos"]], ["p_canc"])
            self.assertFalse(res["pasos"][0]["aceptado"])
            self.assertEqual([t["id"] for t in res["tareas"]], ["t_hija"])
            self.assertEqual(res["cobertura"]["agentes_total"], 2)
            self.assertEqual(res["cobertura"]["agentes_con_datos"], 2)
            self.assertEqual(len(res["vueltas"]["items"]), 1)
            self.assertEqual(res["vueltas"]["items"][0]["id"], "t_hija")
            self.assertEqual(res["vueltas"]["items"][0]["motivo"], "worker_parado_o_relanzado")

    def test_utf8_invalido_en_registro_y_telemetria_se_salta_y_cuenta(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            reg_path = base / "respuestas.jsonl"
            reg_path.write_bytes(
                (json.dumps({"reply_id": "m_r1", "canal": "panel"}) + "\n").encode("utf-8")
                + b"\xff\xfe{\"reply_id\":\"m_bad\"}\n"
                + (json.dumps({"reply_id": "m_r2", "canal": "bot"}) + "\n").encode("utf-8")
            )
            otel_dir = base / "otel"
            otel_dir.mkdir()
            ev1 = json.dumps({
                "recibido": "2026-12-14T10:01:00Z", "senal": "logs", "servicio": "claude-code",
                "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_orq"},
                "nombre": "claude_code.api_request", "inicio": "2026-12-14T10:01:00Z",
                "atributos": {"session.id": "s1", "model": "claude-opus-5-5",
                              "input_tokens": 50, "cache_read_tokens": 0, "output_tokens": 5, "cost_usd": 0.01},
            }).encode("utf-8")
            ev2 = json.dumps({
                "recibido": "2026-12-14T10:02:00Z", "senal": "logs", "servicio": "claude-code",
                "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_orq"},
                "nombre": "claude_code.api_request", "inicio": "2026-12-14T10:02:00Z",
                "atributos": {"session.id": "s1", "model": "claude-opus-5-5",
                              "input_tokens": 70, "cache_read_tokens": 0, "output_tokens": 7, "cost_usd": 0.01},
            }).encode("utf-8")
            (otel_dir / "2026-12-14.jsonl").write_bytes(ev1 + b"\n\x80\x81linea_rota\n" + ev2 + b"\n")

            mensajes = [
                _msg("m_alta", "alta: intent/demo/intent.md",
                     f"proyecto: {base}/demo · rama: feat/demo · run: run_demo · perfil: claude-personal",
                     from_handle="term_orq", created_at="2026-12-14T10:00:00Z"),
            ]
            res = medidas.medir_run(
                "run_demo", mensajes_globales=mensajes, tasks=[], workers=[],
                otel_dir=otel_dir, root_path=base, registro_path=reg_path,
            )
            self.assertEqual(res["tokens"], {"entrada_nueva": 120, "cache_leida": 0, "salida": 12})
            self.assertEqual(res["cobertura"]["lineas_telemetria_invalidas"], 1)
            self.assertEqual(res["cobertura"]["lineas_registro_invalidas"], 1)

    def test_analizar_preguntas_omite_respuesta_y_prueba_final_ilegible_no_es_vuelta(self):
        mensajes = [
            _msg("m_q1", "pregunta: ¿Ok?", "opciones: a) sí · b) no", created_at="2026-12-14T10:00:00Z"),
            _msg("m_r1", "Re: ¿Ok?", "a) sí", from_handle="run:run_sup",
                 to_handle="run:run_demo", thread_id="m_q1", created_at="2026-12-14T10:01:00Z"),
        ]
        res_q = medidas.analizar_preguntas(mensajes)
        self.assertNotIn("respuesta", res_q["preguntas"][0])
        self.assertEqual(res_q["preguntas"][0]["respuesta_id"], "m_r1")

        # Prueba final completed con result no-JSON ("aprueba · 2c0517d") o sin body -> no verificable, NO vuelta
        estructura = medidas.clasificar_tareas_y_vueltas(
            [
                {"id": "pf_txt", "parent_id": None, "task_title": "prueba final",
                 "status": "completed", "result": "aprueba · 2c0517d", "dispatch_id": "d1"},
                {"id": "pf_nobody", "parent_id": None, "task_title": "prueba final",
                 "status": "completed", "result": json.dumps({"ok": True}), "dispatch_id": "d2"},
                {"id": "pf_fail_status", "parent_id": None, "task_title": "prueba final",
                 "status": "failed", "result": "falló", "dispatch_id": "d3"},
                {"id": "pf_fail_body", "parent_id": None, "task_title": "prueba final",
                 "status": "completed", "result": json.dumps({"body": "prueba final: rechaza · falta test"}),
                 "dispatch_id": "d4"},
            ],
            [
                {"dispatchId": d, "taskId": tid, "runId": "run_demo", "agentTerminalHandle": f"t_{tid}",
                 "dispatchStatus": "completed", "workerState": "succeeded"}
                for tid, d in [("pf_txt", "d1"), ("pf_nobody", "d2"), ("pf_fail_status", "d3"), ("pf_fail_body", "d4")]
            ],
            {},
        )
        vueltas_ids = {v["id"] for v in estructura["vueltas"]["items"]}
        self.assertEqual(vueltas_ids, {"pf_fail_status", "pf_fail_body"})

    def test_spans_supervisar_traza_no_suman_y_supervisor_fuera_de_rango_no_suma(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            otel_dir = base / "otel"
            otel_dir.mkdir()
            (otel_dir / "2026-12-14.jsonl").write_text("\n".join([
                # Supervisor antes de desde (10:00) -> NO suma
                json.dumps({
                    "recibido": "2026-12-14T09:00:00Z", "senal": "logs", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_sup"},
                    "nombre": "claude_code.api_request", "inicio": "2026-12-14T09:00:00Z",
                    "atributos": {"session.id": "s_sup0", "model": "claude-opus-5-5",
                                  "input_tokens": 500, "cache_read_tokens": 0, "output_tokens": 50, "cost_usd": 0.05},
                }),
                # Supervisor dentro de [desde, hasta] -> SÍ suma
                json.dumps({
                    "recibido": "2026-12-14T11:00:00Z", "senal": "logs", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_sup"},
                    "nombre": "claude_code.api_request", "inicio": "2026-12-14T11:00:00Z",
                    "atributos": {"session.id": "s_sup1", "model": "claude-opus-5-5",
                                  "input_tokens": 40, "cache_read_tokens": 10, "output_tokens": 5, "cost_usd": 0.004},
                }),
                # Supervisor después de hasta (12:00) con run abierto -> NO suma
                json.dumps({
                    "recibido": "2026-12-14T13:00:00Z", "senal": "logs", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_sup"},
                    "nombre": "claude_code.api_request", "inicio": "2026-12-14T13:00:00Z",
                    "atributos": {"session.id": "s_sup2", "model": "claude-opus-5-5",
                                  "input_tokens": 600, "cache_read_tokens": 0, "output_tokens": 60, "cost_usd": 0.06},
                }),
                # Spans reexportados por traza (por servicio y por resource.service.name) -> NO suman
                json.dumps({
                    "recibido": "2026-12-14T10:05:00Z", "senal": "traces", "servicio": "supervisar-traza",
                    "recurso": {"service.name": "supervisar-traza", "orca.terminal.handle": "term_orq"},
                    "nombre": "chat", "inicio": "2026-12-14T10:05:00Z",
                    "atributos": {"gen_ai.usage.input_tokens": 999, "gen_ai.usage.output_tokens": 99},
                }),
                json.dumps({
                    "recibido": "2026-12-14T10:06:00Z", "senal": "logs", "servicio": "claude-code",
                    "recurso": {"service.name": "supervisar-traza", "orca.terminal.handle": "term_orq"},
                    "nombre": "claude_code.api_request", "inicio": "2026-12-14T10:06:00Z",
                    "atributos": {"session.id": "s_traza", "model": "claude-opus-5-5",
                                  "input_tokens": 888, "output_tokens": 88, "cost_usd": 0.9},
                }),
                # Evento real del orquestador
                json.dumps({
                    "recibido": "2026-12-14T10:07:00Z", "senal": "logs", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_orq"},
                    "nombre": "claude_code.api_request", "inicio": "2026-12-14T10:07:00Z",
                    "atributos": {"session.id": "s_orq", "model": "claude-opus-5-5",
                                  "input_tokens": 100, "cache_read_tokens": 0, "output_tokens": 10, "cost_usd": 0.01},
                }),
            ]) + "\n", encoding="utf-8")

            mensajes = [
                _msg("m_alta", "alta: intent/demo/intent.md",
                     f"proyecto: {base}/demo · rama: feat/demo · run: run_demo · perfil: claude-personal",
                     from_handle="term_orq", created_at="2026-12-14T10:01:00Z"),
            ]
            res = medidas.medir_rango(
                desde=datetime(2026, 12, 14, 10, 0, 0, tzinfo=timezone.utc),
                hasta=datetime(2026, 12, 14, 12, 0, 0, tzinfo=timezone.utc),
                mensajes_globales=mensajes,
                tasks_por_run={"run_demo": []},
                workers_por_run={"run_demo": []},
                otel_dir=otel_dir,
                repo_worktrees={str(base.resolve())},
                root_path=base,
                sup_terminal="term_sup",
            )
            self.assertEqual(res["runs"][0]["tokens"], {"entrada_nueva": 100, "cache_leida": 0, "salida": 10})
            self.assertEqual(res["supervisor"]["tokens"], {"entrada_nueva": 40, "cache_leida": 10, "salida": 5})

    def test_vueltas_ramas_individuales(self):
        # 1) Paso no aceptado con un solo worker parado -> vuelta
        e1 = medidas.clasificar_tareas_y_vueltas(
            [
                {"id": "p1", "parent_id": None, "task_title": "paso 1: uno", "status": "in_progress"},
                {"id": "t1", "parent_id": "p1", "task_title": "impl paso 1", "status": "failed", "dispatch_id": "d1"},
            ],
            [{"dispatchId": "d1", "taskId": "t1", "workerState": "stopped", "dispatchStatus": "failed"}],
            {},
        )
        self.assertEqual([(v["id"], v["motivo"]) for v in e1["vueltas"]["items"]], [("t1", "worker_parado_o_relanzado")])

        # 2) Prueba final en curso -> NO es vuelta
        e2 = medidas.clasificar_tareas_y_vueltas(
            [{"id": "pf", "parent_id": None, "task_title": "prueba final", "status": "in_progress", "dispatch_id": "d_pf"}],
            [{"dispatchId": "d_pf", "taskId": "pf", "workerState": "working", "dispatchStatus": "dispatched"}],
            {},
        )
        self.assertEqual(e2["vueltas"]["total_vueltas_con_sin_padre"], 0)

        # 3) Paso completed con "rechazado: ..." no está aceptado -> hija relanzada/parada cuenta como vuelta
        e3 = medidas.clasificar_tareas_y_vueltas(
            [
                {"id": "p_rech", "parent_id": None, "task_title": "paso 2: dos",
                 "status": "completed", "result": "rechazado: falta cobertura"},
                {"id": "t_rech", "parent_id": "p_rech", "task_title": "impl paso 2",
                 "status": "completed", "dispatch_id": "d_r2"},
            ],
            [
                {"dispatchId": "d_r1", "taskId": "t_rech", "workerState": "stopped", "dispatchStatus": "failed"},
                {"dispatchId": "d_r2", "taskId": "t_rech", "workerState": "succeeded", "dispatchStatus": "completed"},
            ],
            {},
        )
        self.assertFalse(e3["pasos"][0]["aceptado"])
        self.assertEqual([(v["id"], v["motivo"]) for v in e3["vueltas"]["items"]], [("t_rech", "worker_parado_o_relanzado")])

        # 4) Tarea raíz relanzada o parada (no completada, no cancelada) -> vuelta; si completed -> NO vuelta
        e4 = medidas.clasificar_tareas_y_vueltas(
            [
                {"id": "r_stop", "parent_id": None, "task_title": "tarea raíz parada", "status": "in_progress", "dispatch_id": "dr1"},
                {"id": "r_relanz", "parent_id": None, "task_title": "tarea raíz relanzada", "status": "in_progress", "dispatch_id": "dr3"},
                {"id": "r_ok", "parent_id": None, "task_title": "tarea raíz terminada", "status": "completed", "dispatch_id": "dr5"},
            ],
            [
                {"dispatchId": "dr1", "taskId": "r_stop", "workerState": "stopped", "dispatchStatus": "failed"},
                {"dispatchId": "dr2", "taskId": "r_relanz", "workerState": "stopped", "dispatchStatus": "failed"},
                {"dispatchId": "dr3", "taskId": "r_relanz", "workerState": "working", "dispatchStatus": "dispatched"},
                {"dispatchId": "dr4", "taskId": "r_ok", "workerState": "stopped", "dispatchStatus": "failed"},
                {"dispatchId": "dr5", "taskId": "r_ok", "workerState": "succeeded", "dispatchStatus": "completed"},
            ],
            {},
        )
        self.assertEqual({v["id"] for v in e4["vueltas"]["items"]}, {"r_stop", "r_relanz"})

    def test_preguntas_conflicto_abierto_cerrado_rele_anticipado_y_anulada_tardia(self):
        ahora = datetime(2026, 12, 14, 11, 0, 0, tzinfo=timezone.utc)
        mensajes = [
            # Conflicto abierto -> espera hasta ahora (60 min)
            _msg("q_ca", "pregunta: ¿CA?", "opciones: a) sí · b) no", created_at="2026-12-14T10:00:00Z"),
            _msg("r_ca1", "Re: ¿CA?", "a", from_handle="term_sup", to_handle="run:run_demo",
                 thread_id="q_ca", created_at="2026-12-14T10:05:00Z"),
            _msg("d_ca2", "decisión: q_ca", "b", from_handle="term_orq_1", created_at="2026-12-14T10:10:00Z"),
            # Conflicto cerrado por definitiva: -> espera hasta definitiva: (20 min, no 5 min)
            _msg("q_cc", "pregunta: ¿CC?", "opciones: a) sí · b) no", created_at="2026-12-14T10:00:00Z"),
            _msg("r_cc1", "Re: ¿CC?", "a", from_handle="term_sup", to_handle="run:run_demo",
                 thread_id="q_cc", created_at="2026-12-14T10:05:00Z"),
            _msg("d_cc2", "decisión: q_cc", "b", from_handle="term_orq_1", created_at="2026-12-14T10:10:00Z"),
            _msg("r_cc_def", "Re: ¿CC?", "definitiva: b", from_handle="run:run_sup", to_handle="run:run_demo",
                 thread_id="q_cc", created_at="2026-12-14T10:20:00Z"),
            # decisión: sobre repregunta ANTERIOR a definitiva: NO es relé -> suma pestaña
            _msg("q_orig", "pregunta: ¿Orig?", "opciones: a) sí · b) no", created_at="2026-12-14T10:00:00Z"),
            _msg("q_rep", "pregunta: ¿Rep? (reemplaza a q_orig)", "opciones: a) sí · b) no",
                 created_at="2026-12-14T10:02:00Z"),
            _msg("d_rep_prev", "decisión: q_rep", "a) sí", from_handle="term_orq_1",
                 created_at="2026-12-14T10:08:00Z"),
            _msg("r_orig_def", "Re: ¿Orig?", "definitiva: b) no", from_handle="run:run_sup", to_handle="run:run_demo",
                 thread_id="q_orig", created_at="2026-12-14T10:15:00Z"),
            # Pregunta respondida (1 respuesta válida) y después anulada -> sigue respondida
            _msg("q_resp_anul", "pregunta: ¿RA?", "opciones: a) sí · b) no", created_at="2026-12-14T10:00:00Z"),
            _msg("r_ra_ok", "Re: ¿RA?", "a) sí", from_handle="run:run_sup", to_handle="run:run_demo",
                 thread_id="q_resp_anul", created_at="2026-12-14T10:04:00Z"),
            _msg("d_ra_anul", "decisión: q_resp_anul", "anulada: tarde", from_handle="term_orq_1",
                 created_at="2026-12-14T10:09:00Z"),
        ]
        res = medidas.analizar_preguntas(mensajes, ahora=ahora, orchestrator_handles={"term_orq_1"})
        por_id = {q["id"]: q for q in res["preguntas"]}

        self.assertEqual(por_id["q_ca"]["estado"], "conflicto")
        self.assertEqual(por_id["q_ca"]["espera_s"], 60 * 60)
        self.assertEqual(por_id["q_cc"]["estado"], "respondida")
        self.assertEqual(por_id["q_cc"]["espera_s"], 20 * 60)
        self.assertFalse(por_id["q_rep"]["es_rele_definitiva"])
        self.assertEqual(por_id["q_rep"]["canal"], "pestaña")
        self.assertEqual(por_id["q_resp_anul"]["estado"], "respondida")
        self.assertEqual(por_id["q_resp_anul"]["espera_s"], 4 * 60)
        self.assertEqual(por_id["q_resp_anul"]["respuesta_id"], "r_ra_ok")

    def test_run_abandonado_y_run_reabierto_tras_cierre(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            otel_dir = base / "otel"
            otel_dir.mkdir()
            mensajes = [
                # Run abandonado
                _msg("m_ab_a", "alta: intent/ab/intent.md",
                     f"proyecto: {base}/ab · rama: feat/ab · run: run_ab · perfil: claude-personal",
                     from_handle="term_ab", created_at="2026-12-14T10:00:00Z", run_id="run_ab"),
                _msg("m_ab_c", "cierre: intent/ab/intent.md", "resultado: abandonado · sin salida",
                     from_handle="term_ab", created_at="2026-12-14T10:30:00Z", run_id="run_ab"),
                # Run cerrado y luego reabierto con un nuevo alta posterior al cierre
                _msg("m_re_a1", "alta: intent/re/intent.md",
                     f"proyecto: {base}/re · rama: feat/re · run: run_re · perfil: claude-personal",
                     from_handle="term_re1", created_at="2026-12-14T10:00:00Z", run_id="run_re"),
                _msg("m_re_c1", "cierre: intent/re/intent.md", "resultado: terminado · abc123",
                     from_handle="term_re1", created_at="2026-12-14T11:00:00Z", run_id="run_re"),
                _msg("m_re_a2", "alta: intent/re/intent.md",
                     f"proyecto: {base}/re · rama: feat/re · run: run_re · perfil: claude-personal",
                     from_handle="term_re2", created_at="2026-12-14T12:00:00Z", run_id="run_re"),
            ]
            r_ab = medidas.medir_run("run_ab", mensajes_globales=mensajes, tasks=[], workers=[],
                                     otel_dir=otel_dir, root_path=base)
            self.assertEqual(r_ab["estado"], "abandonado")

            r_re = medidas.medir_run("run_re", mensajes_globales=mensajes, tasks=[], workers=[],
                                     otel_dir=otel_dir, root_path=base)
            self.assertEqual(r_re["estado"], "abierto")
            self.assertIsNone(r_re["cierre_at"])

    def test_consumo_respaldo_dos_altas_y_post_worker_done_en_abierto_y_cierre(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            otel_dir = base / "otel"
            otel_dir.mkdir()

            def _ev(ts, term, wt, inp, out):
                return json.dumps({
                    "recibido": ts, "senal": "logs", "servicio": "claude-code",
                    "recurso": {
                        "service.name": "claude-code",
                        "orca.terminal.handle": term,
                        "orca.worktree.id": f"repo::{wt}",
                    },
                    "nombre": "claude_code.api_request", "inicio": ts,
                    "atributos": {"session.id": f"s_{term}_{ts}", "model": "claude-opus-5-5",
                                  "input_tokens": inp, "cache_read_tokens": 0, "output_tokens": out, "cost_usd": 0.01},
                })

            wt_ab = base / "ab"
            wt_cer = base / "cer"
            (otel_dir / "2026-12-14.jsonl").write_text("\n".join([
                # Run abierto [10:00, ahora]:
                # Antes de primera alta -> sin atribuir
                _ev("2026-12-14T09:50:00Z", "term_orq_1", wt_ab, 900, 90),
                # Primera terminal durante su intervalo
                _ev("2026-12-14T10:05:00Z", "term_orq_1", wt_ab, 100, 10),
                # Segunda terminal ANTES de su alta (pero después de primera alta) -> suma al run
                _ev("2026-12-14T10:30:00Z", "term_orq_2", wt_ab, 200, 20),
                # Primera terminal DESPUÉS de la segunda alta -> suma al run
                _ev("2026-12-14T11:30:00Z", "term_orq_1", wt_ab, 300, 30),
                # Worker durante su tarea y DESPUÉS de worker_done (run abierto) -> suma a su tarea
                _ev("2026-12-14T10:15:00Z", "term_w_ab", wt_ab, 50, 5),
                _ev("2026-12-14T10:25:00Z", "term_w_ab", wt_ab, 70, 7),
                # Run cerrado [13:00, 15:00]:
                _ev("2026-12-14T13:30:00Z", "term_orq_c2", wt_cer, 110, 11),
                _ev("2026-12-14T14:30:00Z", "term_orq_c1", wt_cer, 120, 12),
                _ev("2026-12-14T13:25:00Z", "term_w_cer", wt_cer, 40, 4),
                # Después del cierre (15:00) -> NADA suma al run cerrado
                _ev("2026-12-14T15:10:00Z", "term_orq_c1", wt_cer, 410, 41),
                _ev("2026-12-14T15:15:00Z", "term_orq_c2", wt_cer, 420, 42),
                _ev("2026-12-14T15:20:00Z", "term_w_cer", wt_cer, 430, 43),
            ]) + "\n", encoding="utf-8")

            mensajes = [
                _msg("m_ab_a1", "alta: intent/ab/intent.md",
                     f"proyecto: {wt_ab} · rama: feat/ab · run: run_ab · perfil: claude-personal",
                     from_handle="term_orq_1", created_at="2026-12-14T10:00:00Z", run_id="run_ab"),
                _msg("m_ab_a2", "alta: intent/ab/intent.md",
                     f"proyecto: {wt_ab} · rama: feat/ab · run: run_ab · perfil: claude-personal",
                     from_handle="term_orq_2", created_at="2026-12-14T11:00:00Z", run_id="run_ab"),
                {**_msg("m_ab_wd", "Worker done: t_ab", from_handle="term_w_ab", to_handle="run:run_ab",
                        created_at="2026-12-14T10:20:00Z", run_id="run_ab", msg_type="worker_done"),
                 "payload": json.dumps({"dispatchId": "ctx_w_ab"})},
                _msg("m_cer_a1", "alta: intent/cer/intent.md",
                     f"proyecto: {wt_cer} · rama: feat/cer · run: run_cer · perfil: claude-personal",
                     from_handle="term_orq_c1", created_at="2026-12-14T13:00:00Z", run_id="run_cer"),
                _msg("m_cer_a2", "alta: intent/cer/intent.md",
                     f"proyecto: {wt_cer} · rama: feat/cer · run: run_cer · perfil: claude-personal",
                     from_handle="term_orq_c2", created_at="2026-12-14T14:00:00Z", run_id="run_cer"),
                {**_msg("m_cer_wd", "Worker done: t_cer", from_handle="term_w_cer", to_handle="run:run_cer",
                        created_at="2026-12-14T13:20:00Z", run_id="run_cer", msg_type="worker_done"),
                 "payload": json.dumps({"dispatchId": "ctx_w_cer"})},
                _msg("m_cer_c", "cierre: intent/cer/intent.md", "resultado: terminado · abc123",
                     from_handle="term_orq_c2", created_at="2026-12-14T15:00:00Z", run_id="run_cer"),
            ]
            tasks_por_run = {
                "run_ab": [
                    {"id": "t_ab", "run_id": "run_ab", "parent_id": None, "task_title": "impl ab",
                     "status": "completed", "created_at": "2026-12-14T10:10:00Z",
                     "completed_at": "2026-12-14T10:20:00Z", "dispatch_id": "ctx_w_ab"},
                ],
                "run_cer": [
                    {"id": "t_cer", "run_id": "run_cer", "parent_id": None, "task_title": "impl cer",
                     "status": "completed", "created_at": "2026-12-14T13:10:00Z",
                     "completed_at": "2026-12-14T13:20:00Z", "dispatch_id": "ctx_w_cer"},
                ],
            }
            workers_por_run = {
                "run_ab": [
                    {"dispatchId": "ctx_w_ab", "taskId": "t_ab", "runId": "run_ab",
                     "agentTerminalHandle": "term_w_ab", "dispatchStatus": "completed", "workerState": "succeeded",
                     "resource": {"worktreeId": f"repo::{wt_ab}", "releaseCompletedAt": "2026-12-14T10:20:00Z"}},
                ],
                "run_cer": [
                    {"dispatchId": "ctx_w_cer", "taskId": "t_cer", "runId": "run_cer",
                     "agentTerminalHandle": "term_w_cer", "dispatchStatus": "completed", "workerState": "succeeded",
                     "resource": {"worktreeId": f"repo::{wt_cer}", "releaseCompletedAt": "2026-12-14T13:20:00Z"}},
                ],
            }
            repo_wts = {str(base.resolve()), str(wt_ab.resolve()), str(wt_cer.resolve())}

            slug_ab = medidas.medir_run(
                "run_ab", mensajes_globales=mensajes, tasks=tasks_por_run["run_ab"],
                workers=workers_por_run["run_ab"], tasks_por_run=tasks_por_run,
                workers_por_run=workers_por_run, otel_dir=otel_dir,
                repo_worktrees=repo_wts, root_path=base,
                t_min=datetime(2026, 12, 14, 10, 0, 0, tzinfo=timezone.utc),
                t_max=datetime(2026, 12, 14, 12, 0, 0, tzinfo=timezone.utc),
            )
            slug_cer = medidas.medir_run(
                "run_cer", mensajes_globales=mensajes, tasks=tasks_por_run["run_cer"],
                workers=workers_por_run["run_cer"], tasks_por_run=tasks_por_run,
                workers_por_run=workers_por_run, otel_dir=otel_dir,
                repo_worktrees=repo_wts, root_path=base,
                t_min=datetime(2026, 12, 14, 13, 0, 0, tzinfo=timezone.utc),
                t_max=datetime(2026, 12, 14, 15, 0, 0, tzinfo=timezone.utc),
            )
            rango = medidas.medir_rango(
                desde=datetime(2026, 12, 14, 9, 0, 0, tzinfo=timezone.utc),
                hasta=datetime(2026, 12, 14, 16, 0, 0, tzinfo=timezone.utc),
                mensajes_globales=mensajes, tasks_por_run=tasks_por_run,
                workers_por_run=workers_por_run, otel_dir=otel_dir,
                repo_worktrees=repo_wts, root_path=base,
            )
            rango_por_id = {r["run_id"]: r for r in rango["runs"]}

            self.assertEqual(slug_ab["sin_tarea"]["orquestador"]["tokens"],
                             {"entrada_nueva": 600, "cache_leida": 0, "salida": 60})
            self.assertEqual(slug_ab["tareas"][0]["tokens"],
                             {"entrada_nueva": 120, "cache_leida": 0, "salida": 12})
            self.assertEqual(slug_ab["tokens"], {"entrada_nueva": 720, "cache_leida": 0, "salida": 72})
            self.assertEqual(rango_por_id["run_ab"]["tokens"], slug_ab["tokens"])
            self.assertEqual(rango_por_id["run_ab"]["tareas"][0]["tokens"], slug_ab["tareas"][0]["tokens"])

            self.assertEqual(slug_cer["sin_tarea"]["orquestador"]["tokens"],
                             {"entrada_nueva": 230, "cache_leida": 0, "salida": 23})
            self.assertEqual(slug_cer["tareas"][0]["tokens"],
                             {"entrada_nueva": 40, "cache_leida": 0, "salida": 4})
            self.assertEqual(slug_cer["tokens"], {"entrada_nueva": 270, "cache_leida": 0, "salida": 27})
            self.assertEqual(rango_por_id["run_cer"]["tokens"], slug_cer["tokens"])
            self.assertEqual(rango["sin_atribuir"]["tokens"],
                             {"entrada_nueva": 900 + 410 + 420 + 430, "cache_leida": 0, "salida": 90 + 41 + 42 + 43})

    def test_ruta_con_nul_no_corta_reporte(self):
        self.assertEqual(medidas._normalizar_worktree_ruta("/tmp/wt\x00roto"), "/tmp/wt\x00roto")
        self.assertEqual(medidas._normalizar_worktree_ruta("repo::/tmp/wt\x00roto"), "/tmp/wt\x00roto")
        self.assertEqual(medidas._normalizar_ruta_local("/tmp/ruta\x00rota"), "/tmp/ruta\x00rota")

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            otel_dir = base / "otel"
            otel_dir.mkdir()
            (otel_dir / "2026-12-14.jsonl").write_text("\n".join([
                json.dumps({
                    "recibido": "2026-12-14T10:05:00Z", "senal": "logs", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_nul",
                                "orca.worktree.id": "repo::/tmp/wt\x00roto"},
                    "nombre": "claude_code.api_request", "inicio": "2026-12-14T10:05:00Z",
                    "atributos": {"session.id": "s_nul", "model": "claude-opus-5-5",
                                  "input_tokens": 10, "cache_read_tokens": 0, "output_tokens": 1, "cost_usd": 0.001},
                }),
                json.dumps({
                    "recibido": "2026-12-14T10:06:00Z", "senal": "logs", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_orq",
                                "orca.worktree.id": f"repo::{base}/demo"},
                    "nombre": "claude_code.api_request", "inicio": "2026-12-14T10:06:00Z",
                    "atributos": {"session.id": "s_ok", "model": "claude-opus-5-5",
                                  "input_tokens": 50, "cache_read_tokens": 0, "output_tokens": 5, "cost_usd": 0.005},
                }),
            ]) + "\n", encoding="utf-8")
            mensajes = [
                _msg("m_a", "alta: intent/demo/intent.md",
                     f"proyecto: {base}/demo · rama: feat/demo · run: run_demo · perfil: claude-personal",
                     from_handle="term_orq", created_at="2026-12-14T10:00:00Z"),
            ]
            res = medidas.medir_run(
                "run_demo", mensajes_globales=mensajes, tasks=[], workers=[],
                otel_dir=otel_dir, root_path=base,
            )
            self.assertEqual(res["tokens"], {"entrada_nueva": 50, "cache_leida": 0, "salida": 5})

    def test_vuelta_hija_no_failed_con_un_solo_worker_parado(self):
        estructura = medidas.clasificar_tareas_y_vueltas(
            [
                {"id": "p1", "parent_id": None, "task_title": "paso 1: uno", "status": "in_progress"},
                {"id": "t1", "parent_id": "p1", "task_title": "impl paso 1",
                 "status": "in_progress", "dispatch_id": "d1"},
            ],
            [{"dispatchId": "d1", "taskId": "t1", "workerState": "stopped", "dispatchStatus": "stopped"}],
            {},
        )
        self.assertEqual([(v["id"], v["motivo"]) for v in estructura["vueltas"]["items"]],
                         [("t1", "worker_parado_o_relanzado")])

    def test_decision_repregunta_anterior_a_definitiva_es_pestana_y_no_rele(self):
        ahora = datetime(2026, 12, 14, 11, 0, 0, tzinfo=timezone.utc)
        mensajes = [
            _msg("msg_orig", "pregunta: ¿Orig?", "opciones: a) sí · b) no", created_at="2026-12-14T10:00:00Z"),
            _msg("msg_rep", "pregunta: ¿Rep? (reemplaza a msg_orig)", "opciones: a) sí · b) no",
                 created_at="2026-12-14T10:02:00Z"),
            _msg("msg_dec_rep", "decisión: msg_rep", "a) sí", from_handle="term_orq_1",
                 created_at="2026-12-14T10:08:00Z"),
            _msg("msg_orig_def", "Re: ¿Orig?", "definitiva: b) no", from_handle="run:run_sup",
                 to_handle="run:run_demo", thread_id="msg_orig", created_at="2026-12-14T10:15:00Z"),
        ]
        res = medidas.analizar_preguntas(mensajes, ahora=ahora, orchestrator_handles={"term_orq_1"})
        por_id = {q["id"]: q for q in res["preguntas"]}

        self.assertFalse(por_id["msg_rep"]["es_rele_definitiva"])
        self.assertEqual(por_id["msg_rep"]["canal"], "pestaña")
        self.assertTrue(por_id["msg_rep"]["es_respuesta_denis"])
        self.assertEqual(res["por_canal"]["pestaña"], 1)
        self.assertEqual(res["respuestas_denis"], 2)

    def test_terminal_reutilizada_ordena_por_fin_e_inicio_sin_invertir_rango(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            otel_dir = base / "otel"
            otel_dir.mkdir()
            (otel_dir / "2026-12-14.jsonl").write_text("\n".join([
                json.dumps({
                    "recibido": "2026-12-14T10:10:00Z", "senal": "logs", "servicio": "codex_cli_rs",
                    "recurso": {"service.name": "codex_cli_rs", "orca.terminal.handle": "term_reused"},
                    "nombre": "codex.sse_event", "inicio": "2026-12-14T10:10:00Z",
                    "atributos": {"conversation.id": "c_a", "model": "gpt-6.2-sol",
                                  "input_token_count": 100, "output_token_count": 10},
                }),
                json.dumps({
                    "recibido": "2026-12-14T10:25:00Z", "senal": "logs", "servicio": "codex_cli_rs",
                    "recurso": {"service.name": "codex_cli_rs", "orca.terminal.handle": "term_reused"},
                    "nombre": "codex.sse_event", "inicio": "2026-12-14T10:25:00Z",
                    "atributos": {"conversation.id": "c_b", "model": "gpt-6.2-sol",
                                  "input_token_count": 250, "output_token_count": 25},
                }),
            ]) + "\n", encoding="utf-8")

            mensajes = [
                _msg("m_a", "alta: intent/demo/intent.md",
                     f"proyecto: {base}/demo · rama: feat/demo · run: run_demo · perfil: claude-personal",
                     from_handle="term_orq", created_at="2026-12-14T10:00:00Z"),
                {**_msg("m_wd_a", "Worker done: A", from_handle="term_reused", to_handle="run:run_demo",
                        created_at="2026-12-14T10:15:00Z", msg_type="worker_done"),
                 "payload": json.dumps({"dispatchId": "ctx_A"})},
                {**_msg("m_wd_b", "Worker done: B", from_handle="term_reused", to_handle="run:run_demo",
                        created_at="2026-12-14T10:30:00Z", msg_type="worker_done"),
                 "payload": json.dumps({"dispatchId": "ctx_B"})},
            ]
            # B creada antes (10:00) que A (10:05), pero A termina primero (10:15) y B después (10:30).
            tasks = [
                {"id": "t_B", "run_id": "run_demo", "parent_id": None, "task_title": "paso B",
                 "status": "completed", "created_at": "2026-12-14T10:00:00Z", "completed_at": "2026-12-14T10:30:00Z",
                 "dispatch_id": "ctx_B"},
                {"id": "t_A", "run_id": "run_demo", "parent_id": None, "task_title": "paso A",
                 "status": "completed", "created_at": "2026-12-14T10:05:00Z", "completed_at": "2026-12-14T10:15:00Z",
                 "dispatch_id": "ctx_A"},
            ]
            workers = [
                {"dispatchId": "ctx_B", "taskId": "t_B", "runId": "run_demo",
                 "agentTerminalHandle": "term_reused", "dispatchStatus": "completed", "workerState": "succeeded",
                 "resource": {"releaseCompletedAt": "2026-12-14T10:30:00Z"}},
                {"dispatchId": "ctx_A", "taskId": "t_A", "runId": "run_demo",
                 "agentTerminalHandle": "term_reused", "dispatchStatus": "completed", "workerState": "succeeded",
                 "resource": {"releaseCompletedAt": "2026-12-14T10:15:00Z"}},
            ]
            res = medidas.medir_run(
                "run_demo", mensajes_globales=mensajes, tasks=tasks, workers=workers,
                otel_dir=otel_dir, root_path=base,
            )
            por_id = {t["id"]: t for t in res["tareas"]}
            self.assertEqual(por_id["t_A"]["tokens"], {"entrada_nueva": 100, "cache_leida": 0, "salida": 10})
            self.assertEqual(por_id["t_B"]["tokens"], {"entrada_nueva": 250, "cache_leida": 0, "salida": 25})

    def test_fin_uso_prioriza_worker_done_luego_completed_luego_release_y_sin_fin_no_recorta(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            otel_dir = base / "otel"
            otel_dir.mkdir()
            (otel_dir / "2026-12-14.jsonl").write_text("\n".join([
                # Caso 1: ctx_1 worker_done 10:05 y release 10:30, ctx_2 desde 10:06 -> 10:20 va a ctx_2
                json.dumps({
                    "recibido": "2026-12-14T10:20:00Z", "senal": "logs", "servicio": "codex_cli_rs",
                    "recurso": {"service.name": "codex_cli_rs", "orca.terminal.handle": "term_wd"},
                    "nombre": "codex.sse_event", "inicio": "2026-12-14T10:20:00Z",
                    "atributos": {"conversation.id": "c_wd", "model": "gpt-6.2-sol",
                                  "input_token_count": 120, "output_token_count": 12},
                }),
                # Caso 2: ctx_3 sin worker_done, completed_at 10:05 y release 10:30, ctx_4 desde 10:06 -> 10:20 va a ctx_4
                json.dumps({
                    "recibido": "2026-12-14T10:20:00Z", "senal": "logs", "servicio": "codex_cli_rs",
                    "recurso": {"service.name": "codex_cli_rs", "orca.terminal.handle": "term_comp"},
                    "nombre": "codex.sse_event", "inicio": "2026-12-14T10:20:00Z",
                    "atributos": {"conversation.id": "c_comp", "model": "gpt-6.2-sol",
                                  "input_token_count": 220, "output_token_count": 22},
                }),
                # Caso 3: uso sin fin en run_1 (cerrado 11:00) no recorta al siguiente uso en run_2 (desde 10:20)
                json.dumps({
                    "recibido": "2026-12-14T10:30:00Z", "senal": "logs", "servicio": "codex_cli_rs",
                    "recurso": {"service.name": "codex_cli_rs", "orca.terminal.handle": "term_sin_fin"},
                    "nombre": "codex.sse_event", "inicio": "2026-12-14T10:30:00Z",
                    "atributos": {"conversation.id": "c_sf", "model": "gpt-6.2-sol",
                                  "input_token_count": 330, "output_token_count": 33},
                }),
            ]) + "\n", encoding="utf-8")

            mensajes = [
                _msg("m_a1", "alta: intent/uno/intent.md",
                     f"proyecto: {base}/uno · rama: feat/uno · run: run_1 · perfil: claude-personal",
                     from_handle="term_orq_1", created_at="2026-12-14T10:00:00Z", run_id="run_1"),
                {**_msg("m_wd1", "Worker done: t1", from_handle="term_wd", to_handle="run:run_1",
                        created_at="2026-12-14T10:05:00Z", run_id="run_1", msg_type="worker_done"),
                 "payload": json.dumps({"dispatchId": "ctx_1"})},
                {**_msg("m_wd2", "Worker done: t2", from_handle="term_wd", to_handle="run:run_1",
                        created_at="2026-12-14T10:25:00Z", run_id="run_1", msg_type="worker_done"),
                 "payload": json.dumps({"dispatchId": "ctx_2"})},
                _msg("m_c1", "cierre: intent/uno/intent.md", "resultado: terminado · abc",
                     from_handle="term_orq_1", created_at="2026-12-14T11:00:00Z", run_id="run_1"),
                _msg("m_a2", "alta: intent/dos/intent.md",
                     f"proyecto: {base}/dos · rama: feat/dos · run: run_2 · perfil: claude-personal",
                     from_handle="term_orq_2", created_at="2026-12-14T10:20:00Z", run_id="run_2"),
            ]
            tasks_por_run = {
                "run_1": [
                    {"id": "t_1", "run_id": "run_1", "parent_id": None, "task_title": "t1",
                     "status": "completed", "created_at": "2026-12-14T10:00:00Z",
                     "completed_at": "2026-12-14T10:05:00Z", "dispatch_id": "ctx_1"},
                    {"id": "t_2", "run_id": "run_1", "parent_id": None, "task_title": "t2",
                     "status": "completed", "created_at": "2026-12-14T10:06:00Z",
                     "completed_at": "2026-12-14T10:25:00Z", "dispatch_id": "ctx_2"},
                    {"id": "t_3", "run_id": "run_1", "parent_id": None, "task_title": "t3",
                     "status": "completed", "created_at": "2026-12-14T10:00:00Z",
                     "completed_at": "2026-12-14T10:05:00Z", "dispatch_id": "ctx_3"},
                    {"id": "t_4", "run_id": "run_1", "parent_id": None, "task_title": "t4",
                     "status": "completed", "created_at": "2026-12-14T10:06:00Z",
                     "completed_at": "2026-12-14T10:25:00Z", "dispatch_id": "ctx_4"},
                    {"id": "t_sf1", "run_id": "run_1", "parent_id": None, "task_title": "sf1",
                     "status": "in_progress", "created_at": "2026-12-14T10:05:00Z", "dispatch_id": "ctx_sf1"},
                ],
                "run_2": [
                    {"id": "t_sf2", "run_id": "run_2", "parent_id": None, "task_title": "sf2",
                     "status": "in_progress", "created_at": "2026-12-14T10:25:00Z", "dispatch_id": "ctx_sf2"},
                ],
            }
            workers_por_run = {
                "run_1": [
                    {"dispatchId": "ctx_1", "taskId": "t_1", "runId": "run_1",
                     "agentTerminalHandle": "term_wd", "dispatchStatus": "completed", "workerState": "succeeded",
                     "resource": {"releaseCompletedAt": "2026-12-14T10:30:00Z"}},
                    {"dispatchId": "ctx_2", "taskId": "t_2", "runId": "run_1",
                     "agentTerminalHandle": "term_wd", "dispatchStatus": "completed", "workerState": "succeeded",
                     "resource": {"releaseCompletedAt": "2026-12-14T10:30:00Z"}},
                    {"dispatchId": "ctx_3", "taskId": "t_3", "runId": "run_1",
                     "agentTerminalHandle": "term_comp", "dispatchStatus": "completed", "workerState": "succeeded",
                     "resource": {"releaseCompletedAt": "2026-12-14T10:30:00Z"}},
                    {"dispatchId": "ctx_4", "taskId": "t_4", "runId": "run_1",
                     "agentTerminalHandle": "term_comp", "dispatchStatus": "completed", "workerState": "succeeded",
                     "resource": {"releaseCompletedAt": "2026-12-14T10:30:00Z"}},
                    {"dispatchId": "ctx_sf1", "taskId": "t_sf1", "runId": "run_1",
                     "agentTerminalHandle": "term_sin_fin", "dispatchStatus": "dispatched", "workerState": "working"},
                ],
                "run_2": [
                    {"dispatchId": "ctx_sf2", "taskId": "t_sf2", "runId": "run_2",
                     "agentTerminalHandle": "term_sin_fin", "dispatchStatus": "dispatched", "workerState": "working"},
                ],
            }
            res = medidas.medir_rango(
                desde=datetime(2026, 12, 14, 10, 0, 0, tzinfo=timezone.utc),
                hasta=datetime(2026, 12, 14, 12, 0, 0, tzinfo=timezone.utc),
                mensajes_globales=mensajes, tasks_por_run=tasks_por_run, workers_por_run=workers_por_run,
                otel_dir=otel_dir, root_path=base,
            )
            por_run = {r["run_id"]: {t["id"]: t for t in r["tareas"]} for r in res["runs"]}
            self.assertEqual(por_run["run_1"]["t_2"]["tokens"], {"entrada_nueva": 120, "cache_leida": 0, "salida": 12})
            self.assertIsNone(por_run["run_1"]["t_1"]["tokens"]["entrada_nueva"])
            self.assertEqual(por_run["run_1"]["t_4"]["tokens"], {"entrada_nueva": 220, "cache_leida": 0, "salida": 22})
            self.assertIsNone(por_run["run_1"]["t_3"]["tokens"]["entrada_nueva"])
            self.assertEqual(por_run["run_2"]["t_sf2"]["tokens"], {"entrada_nueva": 330, "cache_leida": 0, "salida": 33})
            self.assertIsNone(por_run["run_1"]["t_sf1"]["tokens"]["entrada_nueva"])

    def test_consulta_a_dos_runs_cerrado_y_abiertos_simultaneos(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            otel_dir = base / "otel"
            otel_dir.mkdir()

            def _ev(ts, term, inp, out):
                return json.dumps({
                    "recibido": ts, "senal": "logs", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": term},
                    "nombre": "claude_code.api_request", "inicio": ts,
                    "atributos": {"session.id": f"s_{term}_{ts}", "model": "claude-opus-5-5",
                                  "input_tokens": inp, "cache_read_tokens": 0, "output_tokens": out, "cost_usd": 0.01},
                })

            (otel_dir / "2026-12-14.jsonl").write_text("\n".join([
                # Caso 1: consulta a run A (cerrado 11:00) y run B (abierto desde 12:00)
                _ev("2026-12-14T10:10:00Z", "term_con", 100, 10),
                _ev("2026-12-14T12:05:00Z", "term_con", 200, 20),
                # Caso 2: run C (desde 09:00 abierto) y run D (desde 10:00 abierto) simultáneos
                _ev("2026-12-14T10:10:00Z", "term_con2", 110, 11),
                _ev("2026-12-14T11:10:00Z", "term_con2", 220, 22),
                _ev("2026-12-14T12:10:00Z", "term_con2", 330, 33),
                # Caso 3: worker de A que escribe a run B sigue sin registrarse como consulta
                _ev("2026-12-14T12:08:00Z", "term_w_a", 500, 50),
            ]) + "\n", encoding="utf-8")

            mensajes = [
                _msg("m_aa", "alta: intent/a/intent.md",
                     f"proyecto: {base}/a · rama: feat/a · run: run_A · perfil: claude-personal",
                     from_handle="term_orq_a", created_at="2026-12-14T10:00:00Z", run_id="run_A"),
                _msg("m_ca1", "8.3: consulta A", "ok", from_handle="term_con", to_handle="run:run_A",
                     created_at="2026-12-14T10:05:00Z", run_id="run_A"),
                _msg("m_ac", "cierre: intent/a/intent.md", "resultado: terminado · abc",
                     from_handle="term_orq_a", created_at="2026-12-14T11:00:00Z", run_id="run_A"),
                _msg("m_ba", "alta: intent/b/intent.md",
                     f"proyecto: {base}/b · rama: feat/b · run: run_B · perfil: claude-personal",
                     from_handle="term_orq_b", created_at="2026-12-14T12:00:00Z", run_id="run_B"),
                _msg("m_cb1", "8.3: consulta B", "ok", from_handle="term_con", to_handle="run:run_B",
                     created_at="2026-12-14T12:02:00Z", run_id="run_B"),
                _msg("m_wa_b", "aviso a B", "hola", from_handle="term_w_a", to_handle="run:run_B",
                     created_at="2026-12-14T12:03:00Z", run_id="run_B"),
                _msg("m_ca", "alta: intent/c/intent.md",
                     f"proyecto: {base}/c · rama: feat/c · run: run_C · perfil: claude-personal",
                     from_handle="term_orq_c", created_at="2026-12-14T09:00:00Z", run_id="run_C"),
                _msg("m_da", "alta: intent/d/intent.md",
                     f"proyecto: {base}/d · rama: feat/d · run: run_D · perfil: claude-personal",
                     from_handle="term_orq_d", created_at="2026-12-14T10:00:00Z", run_id="run_D"),
                _msg("m_c2_d1", "consulta D1", "ok", from_handle="term_con2", to_handle="run:run_D",
                     created_at="2026-12-14T10:05:00Z", run_id="run_D"),
                _msg("m_c2_c1", "consulta C1", "ok", from_handle="term_con2", to_handle="run:run_C",
                     created_at="2026-12-14T11:05:00Z", run_id="run_C"),
                _msg("m_c2_d2", "consulta D2", "ok", from_handle="term_con2", to_handle="run:run_D",
                     created_at="2026-12-14T12:05:00Z", run_id="run_D"),
            ]
            tasks_por_run = {
                "run_A": [{"id": "t_wa", "run_id": "run_A", "parent_id": None, "task_title": "w",
                           "status": "completed", "created_at": "2026-12-14T10:05:00Z", "dispatch_id": "ctx_wa"}],
                "run_B": [], "run_C": [], "run_D": [],
            }
            workers_por_run = {
                "run_A": [{"dispatchId": "ctx_wa", "taskId": "t_wa", "runId": "run_A",
                           "agentTerminalHandle": "term_w_a", "dispatchStatus": "completed", "workerState": "succeeded"}],
                "run_B": [], "run_C": [], "run_D": [],
            }
            res = medidas.medir_rango(
                desde=datetime(2026, 12, 14, 9, 0, 0, tzinfo=timezone.utc),
                hasta=datetime(2026, 12, 14, 13, 0, 0, tzinfo=timezone.utc),
                mensajes_globales=mensajes, tasks_por_run=tasks_por_run, workers_por_run=workers_por_run,
                otel_dir=otel_dir, root_path=base,
            )
            por_run = {r["run_id"]: r for r in res["runs"]}
            self.assertEqual(por_run["run_A"]["sin_tarea"]["consulta"]["tokens"],
                             {"entrada_nueva": 100, "cache_leida": 0, "salida": 10})
            self.assertEqual(por_run["run_B"]["sin_tarea"]["consulta"]["tokens"],
                             {"entrada_nueva": 200, "cache_leida": 0, "salida": 20})
            self.assertEqual(por_run["run_C"]["sin_tarea"]["consulta"]["tokens"],
                             {"entrada_nueva": 220, "cache_leida": 0, "salida": 22})
            self.assertEqual(por_run["run_D"]["sin_tarea"]["consulta"]["tokens"],
                             {"entrada_nueva": 440, "cache_leida": 0, "salida": 44})

    def test_tareas_de_espera_no_cuentan_como_tarea_avance_ni_vuelta(self):
        tareas = [
            {"id": "p1", "parent_id": None, "task_title": "paso 1: hacer", "status": "completed",
             "result": "aceptado: ok", "created_at": "2026-01-02 13:00:00"},
            {"id": "pf", "parent_id": None, "task_title": "prueba final", "status": "completed",
             "result": json.dumps({"body": "prueba final: aprueba · commit abc123\n- tests: OK"}),
             "created_at": "2026-01-02 13:01:00"},
        ]
        esperas = [
            {"id": f"e_{status}", "parent_id": parent, "task_title": "espera: hasta que finalice la revisión",
             "spec": "hasta que finalice la revisión", "status": status, "result": None,
             "created_at": "2026-01-02 13:02:00"}
            for status, parent in (("pending", None), ("completed", "p1"), ("failed", "pf"))
        ]
        self.assertEqual(medidas.clasificar_tareas_y_vueltas(tareas + esperas, [], {}),
                         medidas.clasificar_tareas_y_vueltas(tareas, [], {}))
        cierre = {"body": "resultado: terminado · abc123"}
        self.assertEqual(medidas.estado.task_status(tareas + esperas, cierre, False, False),
                         medidas.estado.task_status(tareas, cierre, False, False))

    def test_tareas_canceladas_sin_dispatch_no_son_vuelta_pero_failed_con_worker_si(self):
        estructura = medidas.clasificar_tareas_y_vueltas(
            [
                {"id": "p_canc", "parent_id": None, "task_title": "paso 1: cancelado",
                 "status": "failed", "result": "cancelado por cambio de alcance"},
                {"id": "h1", "parent_id": "p_canc", "task_title": "hija 1",
                 "status": "failed", "result": "cancelado"},
                {"id": "h2", "parent_id": "p_canc", "task_title": "hija 2",
                 "status": "failed", "result": "cancelado"},
                {"id": "h3", "parent_id": "p_canc", "task_title": "hija 3",
                 "status": "failed", "result": "cancelado"},
                {"id": "p_err", "parent_id": None, "task_title": "paso 2: con fallo",
                 "status": "in_progress"},
                {"id": "h_con_w", "parent_id": "p_err", "task_title": "hija con worker",
                 "status": "failed", "dispatch_id": "d_hw"},
            ],
            [
                {"dispatchId": "d_hw", "taskId": "h_con_w", "workerState": "stopped", "dispatchStatus": "failed"},
            ],
            {},
        )
        self.assertEqual([(v["id"], v["motivo"]) for v in estructura["vueltas"]["items"]],
                         [("h_con_w", "worker_parado_o_relanzado")])
        self.assertEqual(estructura["vueltas"]["cantidad"], 1)

    def test_pregunta_posterior_al_cierre_mide_hasta_ahora(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            otel_dir = base / "otel"
            otel_dir.mkdir()
            ahora = datetime(2026, 12, 14, 12, 0, 0, tzinfo=timezone.utc)
            mensajes = [
                _msg("m_a", "alta: intent/c/intent.md",
                     f"proyecto: {base}/c · rama: feat/c · run: run_c · perfil: claude-personal",
                     from_handle="term_c", created_at="2026-12-14T10:00:00Z", run_id="run_c"),
                _msg("m_q_antes", "pregunta: ¿Antes?", "opciones: a) sí · b) no",
                     from_handle="term_c", created_at="2026-12-14T10:10:00Z", run_id="run_c"),
                _msg("m_cierre", "cierre: intent/c/intent.md", "resultado: terminado · abc",
                     from_handle="term_c", created_at="2026-12-14T10:30:00Z", run_id="run_c"),
                _msg("m_q_despues", "pregunta: ¿Después?", "opciones: a) sí · b) no",
                     from_handle="term_c", created_at="2026-12-14T11:00:00Z", run_id="run_c"),
            ]
            rc = medidas.medir_run(
                "run_c", mensajes_globales=mensajes, tasks=[], workers=[],
                otel_dir=otel_dir, root_path=base, ahora=ahora, supervisor_run="run_sup",
            )
            por_id = {q["id"]: q for q in rc["preguntas"]["preguntas"]}
            self.assertEqual(por_id["m_q_antes"]["espera_s"], 20 * 60)
            self.assertEqual(por_id["m_q_despues"]["espera_s"], 60 * 60)

    def _medir_con_subagentes(self, lineas_extra=()):
        def api(ts, term, attrs):
            return json.dumps({
                "recibido": ts, "senal": "logs", "servicio": "claude-code",
                "recurso": {"service.name": "claude-code", "orca.terminal.handle": term,
                            "orca.worktree.id": f"repo::{self.base}/demo"},
                "nombre": "claude_code.api_request", "inicio": ts, "atributos": attrs,
            })

        def orq(ts, prompt, **kw):
            attrs = {"session.id": "s_orq", "prompt.id": prompt, "model": "claude-opus-5-5",
                     "effort": "high", "output_tokens": 10}
            attrs.update(kw)
            return api(ts, "term_orq_1", attrs)

        lineas = [
            # Turno p1: primer pedido 500 de entrada con 400 de caché (tibio), segundo más chico.
            orq("2026-12-14T10:00:30Z", "p1", input_tokens=100, cache_read_tokens=400),
            orq("2026-12-14T10:01:00Z", "p1", input_tokens=10, cache_read_tokens=600),
            # Turno p2: primer pedido 1000 de entrada con 100 de caché (frío).
            orq("2026-12-14T10:03:00Z", "p2", input_tokens=900, cache_read_tokens=100),
            # Subagente a1: arranca en p1 y sigue en p2 (sin dividirse por turno).
            orq("2026-12-14T10:01:30Z", "p1", input_tokens=20, cache_read_tokens=0, model="claude-haiku-5",
                effort="low", agent_id="a1", query_source="agent:explore", **{"agent.name": "explorador"}),
            orq("2026-12-14T10:03:30Z", "p2", input_tokens=30, cache_read_tokens=0, model="claude-haiku-5",
                effort="low", agent_id="a1", query_source="agent:explore", **{"agent.name": "explorador"}),
            # Subagente de workflow: manda workflow.run_id sobre agent_id.
            orq("2026-12-14T10:04:00Z", "p2", input_tokens=7, cache_read_tokens=0, agent_id="a2",
                query_source="agent:wf", **{"workflow.run_id": "w1"}),
            *lineas_extra,
        ]
        otel_dir = self.base / "otel"
        otel_dir.mkdir(exist_ok=True)
        (otel_dir / "2026-12-14.jsonl").write_text("\n".join(lineas) + "\n", encoding="utf-8")
        mensajes = [
            _msg("msg_alta", "alta: intent/demo/intent.md",
                 f"proyecto: {self.base}/demo · rama: feat/demo · run: run_demo · perfil: claude-personal",
                 from_handle="term_orq_1", created_at="2026-12-14T10:00:00Z"),
            _msg("msg_cierre", "cierre: intent/demo/intent.md", "resultado: terminado · abc123",
                 from_handle="term_orq_1", created_at="2026-12-14T10:10:00Z"),
        ]
        return medidas.medir_run(
            "run_demo", mensajes_globales=mensajes, tasks=[], workers=[], otel_dir=otel_dir,
            repo_worktrees={str(self.base.resolve()), str((self.base / "demo").resolve())},
            root_path=self.base,
        )

    def test_req12_req14_subagentes_fuera_del_orquestador_con_modelo_effort_y_enteros(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.base = Path(tmp)
            res = self._medir_con_subagentes()
        subs = {s["clave"]: s for s in res["subagentes"]}
        self.assertEqual(set(subs), {"agente:a1", "workflow:w1"})
        a1 = subs["agente:a1"]
        # Sus dos pedidos (p1 y p2) quedan juntos en su agente.
        self.assertEqual(a1["tokens"], {"entrada_nueva": 50, "cache_leida": 0, "salida": 20})
        self.assertEqual((a1["dueno"], a1["modelo"], a1["effort"], a1["nombre"]),
                         ("orquestador", "claude-haiku-5", "low", "explorador"))
        self.assertEqual(subs["workflow:w1"]["tokens"]["entrada_nueva"], 7)
        # El orquestador solo conserva su hilo principal: 100+10+900 nuevas, 1100 de caché.
        self.assertEqual(res["sin_tarea"]["orquestador"]["tokens"],
                         {"entrada_nueva": 1010 - 0, "cache_leida": 1100, "salida": 30})
        self.assertEqual(res["modelos_por_agente"]["orquestador"],
                         {"modelos": ["claude-opus-5-5"], "efforts": ["high"]})
        self.assertEqual(res["modelos_por_agente"]["supervisor"], {"modelos": [], "efforts": []})

    def test_req3_req14_particion_con_subagentes_suma_el_total(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.base = Path(tmp)
            res = self._medir_con_subagentes()
        part = res["particion"]
        for campo in ("entrada_nueva", "cache_leida", "salida"):
            partes = sum(part[k][campo] or 0 for k in ("tareas", "sin_tarea", "subagentes", "supervisor", "sin_atribuir", "ajenos"))
            self.assertEqual(partes, part["total"][campo], campo)
        self.assertEqual(part["subagentes"]["entrada_nueva"], 57)
        self.assertEqual(res["tokens"]["entrada_nueva"], part["total"]["entrada_nueva"])

    def test_req12_subagente_de_una_consulta_sale_de_sin_tarea_y_la_particion_suma(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.base = Path(tmp)
            def api(ts, term, **attrs):
                return json.dumps({
                    "recibido": ts, "senal": "logs", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": term,
                                "orca.worktree.id": f"repo::{self.base}/demo"},
                    "nombre": "claude_code.api_request", "inicio": ts,
                    "atributos": {"session.id": f"s_{term}", "model": "claude-fable-5-2", "effort": "max",
                                  "output_tokens": 5, **attrs},
                })

            lineas = [
                api("2026-12-14T10:02:00Z", "term_fable", input_tokens=300, cache_read_tokens=0),
                api("2026-12-14T10:03:00Z", "term_fable", input_tokens=40, cache_read_tokens=0, agent_id="a_con",
                    query_source="agent:explore", **{"agent.name": "explorador"}),
            ]
            otel_dir = self.base / "otel"
            otel_dir.mkdir()
            (otel_dir / "2026-12-14.jsonl").write_text("\n".join(lineas) + "\n", encoding="utf-8")
            mensajes = [
                _msg("msg_alta", "alta: intent/demo/intent.md",
                     f"proyecto: {self.base}/demo · rama: feat/demo · run: run_demo · perfil: claude-personal",
                     from_handle="term_orq_1", created_at="2026-12-14T10:00:00Z"),
                _msg("msg_con", "8.3: consulta", "ok", from_handle="term_fable", to_handle="run:run_demo",
                     created_at="2026-12-14T10:01:00Z"),
                _msg("msg_cierre", "cierre: intent/demo/intent.md", "resultado: terminado · abc123",
                     from_handle="term_orq_1", created_at="2026-12-14T10:10:00Z"),
            ]
            res = medidas.medir_run(
                "run_demo", mensajes_globales=mensajes, tasks=[], workers=[], otel_dir=otel_dir,
                repo_worktrees={str(self.base.resolve()), str((self.base / "demo").resolve())},
                root_path=self.base,
            )
            sub = next(s for s in res["subagentes"] if s["clave"] == "agente:a_con")
            self.assertEqual(sub["dueno"], "consulta")
            self.assertEqual(sub["tokens"]["entrada_nueva"], 40)
            self.assertEqual(res["sin_tarea"]["consulta"]["tokens"]["entrada_nueva"], 300)  # sin el subagente
            part = res["particion"]
            for campo in ("entrada_nueva", "cache_leida", "salida"):
                partes = sum(part[k][campo] or 0 for k in ("tareas", "sin_tarea", "subagentes", "supervisor", "sin_atribuir", "ajenos"))
                self.assertEqual(partes, part["total"][campo], campo)
            self.assertEqual(part["subagentes"]["entrada_nueva"], 40)

    def test_req12_turnos_con_contexto_del_primer_pedido_frio_y_sin_subagentes(self):
        sin_modelo = json.dumps({
            "recibido": "2026-12-14T10:05:00Z", "senal": "logs", "servicio": "claude-code",
            "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_orq_1",
                        "orca.worktree.id": "repo::{base}/demo"},
            "nombre": "claude_code.api_request", "inicio": "2026-12-14T10:05:00Z",
            "atributos": {"session.id": "s_orq", "prompt.id": "p3", "input_tokens": 50, "output_tokens": 5},
        })
        with tempfile.TemporaryDirectory() as tmp:
            self.base = Path(tmp)
            res = self._medir_con_subagentes([sin_modelo.replace("{base}", str(self.base))])
        turnos = {t["prompt_id"]: t for t in res["turnos"]}
        self.assertEqual(list(turnos), ["p1", "p2", "p3"])
        p1, p2, p3 = turnos["p1"], turnos["p2"], turnos["p3"]
        self.assertEqual((p1["rol"], p1["sesion_id"], p1["modelo"], p1["effort"]),
                         ("orquestador", "s_orq", "claude-opus-5-5", "high"))
        self.assertEqual((p1["contexto"], p1["frio"]), (500, False))
        # Solo el hilo principal: sin los 20 y 30 de a1 ni los 7 del workflow.
        self.assertEqual(p1["tokens"], {"entrada_nueva": 110, "cache_leida": 1000, "salida": 20})
        self.assertEqual((p2["contexto"], p2["frio"]), (1000, True))
        self.assertEqual(p2["tokens"]["entrada_nueva"], 900)
        # Sin modelo: "sin datos" con motivo, no cero ni modelo inventado.
        self.assertIsNone(p3["modelo"])
        self.assertEqual(p3["sin_datos_motivo"], "sin datos: sin modelo")
        self.assertIsNone(p1["sin_datos_motivo"])
        # Sin dato de caché en el primer pedido no se infiere frío ni tibio.
        self.assertEqual(p3["contexto"], 50)
        self.assertIsNone(p3["frio"])


def _log_cx(ts, term, entrada, salida):
    return json.dumps({
        "recibido": ts, "senal": "logs", "servicio": "codex_cli_rs",
        "recurso": {"service.name": "codex_cli_rs", "orca.terminal.handle": term},
        "nombre": "codex.sse_event", "inicio": ts,
        "atributos": {"conversation.id": f"c_{term}", "model": "gpt-6.2-sol",
                      "input_token_count": entrada, "output_token_count": salida},
    })


H = {n: f"h_{n * 12}" for n in "abcdef"}
R = {n: f"r_{n * 12}" for n in "abcd"}


def _rev(rid, paso, commit, revisores, *, autor="term_orq_1", run="run_demo"):
    return {"tipo": "revision", "id": rid, "fecha": "2026-12-14T10:20:00Z", "run": run, "paso": paso,
            "sobre": "cierre", "base": "0" * 40, "commit": commit * 40, "autor": autor,
            "revisores": [{"nombre": n, "clave": c, "modelo": None, "effort": None} for n, c in revisores]}


def _hal(hid, rev, sev, des, por):
    return {"tipo": "hallazgo", "id": hid, "revision": rev, "encontrado_por": por, "severidad": sev,
            "desenlace": des, "ubicacion": "x.py:1", "titulo": "t"}


REGISTRO = [
    _rev(R["a"], "concilio", "1", [("a", "dispatch:d_cx1"), ("b", "dispatch:d_cx2")]),
    _hal(H["a"], R["a"], "importante", "aplicado", ["a"]),
    _hal(H["b"], R["a"], "critico", "aplicado", ["a", "b"]),
    _hal(H["c"], R["a"], "menor", "descartado", ["a"]),
    _hal(H["d"], R["a"], "importante", "aplicado", ["b"]),
    _hal(H["e"], R["a"], "menor", "descartado", ["b"]),
    {"tipo": "cambio", "id": "c_" + "a" * 12, "fecha": "2026-12-14T10:21:00Z", "autor": "term_orq_1",
     "hallazgo": H["c"], "desenlace": "riesgo", "tambien": []},
    # Misma clave que la primera revisión del concilio: su costo se suma una sola vez.
    _rev(R["b"], "concilio", "5", [("a", "dispatch:d_cx1")]),
    _rev(R["c"], "revision", "3", [("c", "dispatch:d_cx3")]),
    _rev(R["d"], "prueba-final", "4", [("p", "dispatch:d_pf")]),
    _hal(H["f"], R["d"], "importante", "aplicado", ["p"]),
    {"tipo": "escape", "id": "e_" + "a" * 12, "fecha": "2026-12-15T10:00:00Z", "autor": "term_otro",
     "de": R["a"], "run": None, "paso": None, "donde": "otro-intent", "hallazgo": None, "titulo": "bug"},
    {"tipo": "escape", "id": "e_" + "b" * 12, "fecha": "2026-12-15T10:00:00Z", "autor": "term_otro",
     "de": None, "run": "run_demo", "paso": "adversario", "donde": "manual", "hallazgo": None, "titulo": "bug"},
]


class VerificacionTest(unittest.TestCase):
    def _medir(self, registro=REGISTRO, *, cerrado=True, rango=False, lineas_extra=(), tasks_extra=(), workers_extra=(), mensajes_extra=()):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        otel_dir = base / "otel"
        otel_dir.mkdir()
        # (tarea, dispatch, terminal, entrada, salida, titulo, padre, inicio, fin)
        tareas = [
            ("t_cx1", "d_cx1", "th_cx1", 1_000_000, 100_000, "concilio paso 1: codex", "p1", "10:01", "10:02"),
            ("t_cx2", "d_cx2", "th_cx2", 1_000_000, 0, "concilio paso 1: otro", "p1", "10:03", "10:04"),
            ("t_rev", "d_cx3", "th_cx3", 500_000, 0, "revisión de cierre", None, "10:05", "10:06"),
            ("t_adv", "d_adv", "th_adv", 500_000, 0, "adversario 6.4", None, "10:07", "10:08"),
        ]
        logs = [_log_cx(f"2026-12-14T{ini}:30Z", th, e, s) for _, _, th, e, s, _, _, ini, _ in tareas]
        logs.append(_log_cx("2026-12-14T10:09:30Z", "th_pf", 500_000, 0))
        extra = [l.replace("{base}", str(base)) for l in lineas_extra]
        (otel_dir / "2026-12-14.jsonl").write_text("\n".join([*logs, *extra]) + "\n", encoding="utf-8")
        tasks = [
            {"id": "p1", "parent_id": None, "task_title": "paso 1: uno", "status": "completed",
             "result": "aceptado: t_cx1", "created_at": "2026-12-14T10:00:30Z"},
            {"id": "p2", "parent_id": None, "task_title": "paso 2: dos", "status": "completed",
             "result": "aceptado: t_cx2", "created_at": "2026-12-14T10:00:40Z"},
            {"id": "t_pf", "parent_id": None, "task_title": "prueba final", "status": "completed",
             "result": json.dumps({"body": "prueba final: aprueba · commit abc123\n- ok"}),
             "created_at": "2026-12-14T10:09:00Z", "completed_at": "2026-12-14T10:10:00Z", "dispatch_id": "d_pf"},
        ]
        workers = [{"dispatchId": "d_pf", "taskId": "t_pf", "agentTerminalHandle": "th_pf",
                    "dispatchStatus": "completed", "workerState": "succeeded"}]
        tasks.extend(tasks_extra)
        workers.extend(workers_extra)
        for tid, did, th, _, _, titulo, padre, ini, fin in tareas:
            tasks.append({"id": tid, "parent_id": padre, "task_title": titulo, "status": "completed",
                          "created_at": f"2026-12-14T{ini}:00Z", "completed_at": f"2026-12-14T{fin}:50Z",
                          "dispatch_id": did})
            workers.append({"dispatchId": did, "taskId": tid, "agentTerminalHandle": th,
                            "dispatchStatus": "completed", "workerState": "succeeded"})
        mensajes = [_msg("msg_alta", "alta: intent/demo/intent.md",
                         f"proyecto: {base}/demo · rama: feat/demo · run: run_demo · perfil: claude-personal",
                         created_at="2026-12-14T10:00:00Z")]
        mensajes.extend(mensajes_extra)
        if cerrado:
            mensajes.append(_msg("msg_cierre", "cierre: intent/demo/intent.md", "resultado: terminado · abc",
                                 created_at="2026-12-14T10:30:00Z"))
        ruta = None
        if registro is not None:
            ruta = base / "hallazgos.jsonl"
            ruta.write_text("".join((e if isinstance(e, str) else json.dumps(e)) + "\n" for e in registro),
                            encoding="utf-8")
        comun = dict(mensajes_globales=mensajes, otel_dir=otel_dir, hallazgos_path=ruta,
                     repo_worktrees={str(base.resolve())}, root_path=base)
        if rango:
            return medidas.medir_rango(
                desde=datetime(2026, 12, 14, tzinfo=timezone.utc), hasta=datetime(2026, 12, 15, tzinfo=timezone.utc),
                tasks_por_run={"run_demo": tasks}, workers_por_run={"run_demo": workers}, **comun)
        return medidas.medir_run("run_demo", tasks=tasks, workers=workers, **comun)

    def _pasos(self, res):
        return {p["paso"]: p for p in res["verificacion"]["pasos"]}

    def test_req10_dos_revisores_unicos_confirmados_costo_y_cociente(self):
        c = self._pasos(self._medir())["concilio"]
        self.assertEqual(c["revisiones"], 2)
        # h_c pasó de descartado a riesgo por un `cambio`; h_e sigue descartado.
        self.assertEqual(c["confirmados"], {"critico": 1, "importante": 2, "menor": 1})
        # Dos revisiones con la misma clave (dispatch:d_cx1): 3,00 + 2,00, no 8,00.
        self.assertAlmostEqual(c["costo_usd"], 5.0)
        self.assertEqual(c["tokens"], {"entrada_nueva": 2_000_000, "cache_leida": 0, "salida": 100_000})
        self.assertAlmostEqual(c["cociente"], 4 / 5.0)
        self.assertEqual(c["unicos"], 3)
        por_nombre = {r["nombre"]: r for r in c["revisores"] if r["revision"] == R["a"]}
        self.assertEqual((por_nombre["a"]["confirmados"], por_nombre["a"]["unicos"]), (3, 2))
        self.assertEqual((por_nombre["b"]["confirmados"], por_nombre["b"]["unicos"]), (2, 1))
        self.assertAlmostEqual(por_nombre["a"]["costo_usd"], 3.0)

    def test_req10_revision_sin_hallazgos_y_un_solo_revisor(self):
        pasos = self._pasos(self._medir())
        rev = pasos["revision"]
        self.assertEqual((rev["revisiones"], rev["hallazgos"]), (1, 0))
        self.assertAlmostEqual(rev["costo_usd"], 1.0)
        self.assertIsNone(rev["cociente"])
        pf = pasos["prueba-final"]
        self.assertEqual(pf["confirmados"]["importante"], 1)
        self.assertIsNone(pf["unicos"])
        self.assertEqual(pf["sin_comparacion"], 1)
        self.assertAlmostEqual(pf["cociente"], 1.0)

    def test_req10_autor_que_es_su_propio_revisor_no_confirma(self):
        registro = [
            _rev(R["a"], "concilio", "1", [("a", "terminal:term_orq_1")]),
            _hal(H["a"], R["a"], "importante", "aplicado", ["a"]),
        ]
        c = self._pasos(self._medir(registro))["concilio"]
        self.assertEqual(sum(c["confirmados"].values()), 0)

    def test_req6_req10_paso_sin_registro_por_estructura_incluido_adversario(self):
        res = self._medir(None)
        pasos = self._pasos(res)
        self.assertEqual(set(pasos), {"concilio", "revision", "adversario", "prueba-final"})
        for p in pasos.values():
            self.assertEqual(p["sin_datos_motivo"], "sin datos: sin registro")
            self.assertEqual(p["revisiones"], 0)
        # Registrado el resto, el adversario sigue sin registro pero con su escape.
        adv = self._pasos(self._medir())["adversario"]
        self.assertEqual((adv["sin_datos_motivo"], adv["escapes"]), ("sin datos: sin registro", 1))
        tipos = {t["id"]: t["tipo"] for t in res["tareas"]}
        self.assertEqual(tipos["t_adv"], "adversario")

    def test_req10_escape_cuenta_contra_el_paso_de_su_revision(self):
        self.assertEqual(self._pasos(self._medir())["concilio"]["escapes"], 1)

    def test_req6_tambien_con_revision_o_revisor_desconocido_es_linea_invalida(self):
        def cambio(ref):
            return {"tipo": "cambio", "id": "c_" + "b" * 12, "fecha": "2026-12-14T10:22:00Z", "autor": "term_orq_1",
                    "hallazgo": H["a"], "desenlace": None, "tambien": [ref]}
        for ref in (f"r_{'9' * 12}/b", f"{R['a']}/fantasma"):
            with self.subTest(ref):
                res = self._medir([*REGISTRO, cambio(ref)])
                self.assertEqual(res["cobertura"]["lineas_hallazgos_invalidas"], 1)
        res = self._medir([*REGISTRO, cambio(f"{R['a']}/b")])
        self.assertEqual(res["cobertura"]["lineas_hallazgos_invalidas"], 0)

    def _tarea_con_dos_dispatches(self):
        """Una tarea con dos workers: d_m1 (1M de entrada, $2) y d_m2 (2M, $4)."""
        tasks = [{"id": "t_m", "parent_id": None, "task_title": "adversario multi", "status": "completed",
                  "created_at": "2026-12-14T10:11:00Z", "completed_at": "2026-12-14T10:12:50Z", "dispatch_id": "d_m1"}]
        workers = [{"dispatchId": d, "taskId": "t_m", "agentTerminalHandle": th, "dispatchStatus": "completed",
                    "workerState": "succeeded"} for d, th in (("d_m1", "th_m1"), ("d_m2", "th_m2"))]
        logs = [_log_cx("2026-12-14T10:11:30Z", "th_m1", 1_000_000, 0), _log_cx("2026-12-14T10:11:40Z", "th_m2", 2_000_000, 0)]
        return dict(tasks_extra=tasks, workers_extra=workers, lineas_extra=logs)

    def test_req10_revisor_dispatch_cuesta_lo_de_su_dispatch_y_el_paso_suma_la_tarea_una_vez(self):
        registro = [_rev(R["a"], "adversario", "1", [("a", "dispatch:d_m1"), ("b", "dispatch:d_m2")]),
                    _hal(H["a"], R["a"], "importante", "aplicado", ["a"])]
        fila = self._pasos(self._medir(registro, **self._tarea_con_dos_dispatches()))["adversario"]
        por_nombre = {r["nombre"]: r for r in fila["revisores"]}
        self.assertAlmostEqual(por_nombre["a"]["costo_usd"], 2.0)
        self.assertAlmostEqual(por_nombre["b"]["costo_usd"], 4.0)
        self.assertEqual(por_nombre["a"]["tokens"]["entrada_nueva"], 1_000_000)
        self.assertAlmostEqual(fila["costo_usd"], 6.0)  # la tarea una sola vez, no 2 + 4 + 6
        # REQ-10: cada revisor con su cociente (a confirmó 1 con $2; b, sin hallazgos, no tiene).
        self.assertAlmostEqual(por_nombre["a"]["cociente"], 0.5)
        self.assertIsNone(por_nombre["b"]["cociente"])
        self.assertFalse(por_nombre["a"]["cociente_parcial"])

    def test_req6_cociente_con_costo_parcial_se_marca_parcial(self):
        registro = [_rev(R["a"], "concilio", "1", [("a", "dispatch:d_cx1"), ("b", "dispatch:d_nunca")]),
                    _hal(H["a"], R["a"], "importante", "aplicado", ["a"])]
        res = self._medir(registro)
        fila = self._pasos(res)["concilio"]
        self.assertTrue(fila["costo_parcial"])  # d_nunca no tiene consumo
        self.assertIsNotNone(fila["cociente"])
        self.assertTrue(fila["cociente_parcial"])
        por_nombre = {r["nombre"]: r for r in fila["revisores"]}
        self.assertFalse(por_nombre["a"]["cociente_parcial"])
        self.assertIsNone(por_nombre["b"]["cociente"])
        completo = self._pasos(self._medir())["concilio"]
        self.assertFalse(completo["cociente_parcial"])
        agregado = {p["paso"]: p for p in self._medir(registro, rango=True)["verificacion"]}["concilio"]
        self.assertTrue(agregado["cociente_parcial"])

    def test_req11_costo_por_paso_parcial_si_el_total_del_run_es_parcial(self):
        # Antigravity no emite telemetría: el total del run queda parcial por total_parcial, no por costo_parcial.
        run_total = {"costo_usd": 10.0, "costo_parcial": False, "total_parcial": True}
        estructura = {"pasos": [{"id": "p1", "titulo": "paso 1", "aceptado": True}], "tareas": []}
        r = medidas._costo_por_paso(estructura, run_total, "cerrado")
        self.assertTrue(r["costo_parcial"])
        self.assertAlmostEqual(r["costo_por_paso_aceptado"], 10.0)

    def test_req4_arreglo_con_un_paso_ancestro_es_vuelta_de_ese_paso(self):
        e = medidas.clasificar_tareas_y_vueltas(
            [{"id": "p1", "parent_id": None, "task_title": "paso 1: uno", "status": "completed", "result": "aceptado: x"},
             {"id": "c1", "parent_id": "p1", "task_title": "concilio paso 1", "status": "completed", "dispatch_id": "d1"},
             {"id": "a1", "parent_id": "c1", "task_title": "arreglo paso 1: lint", "status": "completed",
              "dispatch_id": "d2"}],
            [{"dispatchId": "d1", "taskId": "c1"}, {"dispatchId": "d2", "taskId": "a1"}], {})
        tipos = {t["id"]: t["tipo"] for t in e["tareas"]}
        self.assertEqual(tipos["a1"], "arreglo")
        self.assertEqual([v["id"] for v in e["vueltas"]["items"]], ["a1"])
        self.assertEqual(e["vueltas"]["arreglos_sin_padre"], [])
        self.assertEqual(e["vueltas"]["items"][0]["paso_id"], "p1")

    def test_req11_costo_directo_del_paso_incluye_arreglos_de_sus_descendientes(self):
        tareas = [{"id": "c1", "parent_id": "p1", "tipo": "concilio", "costo_usd": 1.0, "tokens": {"entrada_nueva": 1, "cache_leida": 0, "salida": 0},
                   "total_parcial": False, "costo_parcial": False, "tiene_telemetria": True, "sin_tarifa_modelos": []},
                  {"id": "a1", "parent_id": "c1", "tipo": "arreglo", "paso_id": "p1", "costo_usd": 2.0,
                   "tokens": {"entrada_nueva": 2, "cache_leida": 0, "salida": 0},
                   "total_parcial": False, "costo_parcial": False, "tiene_telemetria": True, "sin_tarifa_modelos": []}]
        estructura = {"pasos": [{"id": "p1", "titulo": "paso 1", "aceptado": True}], "tareas": tareas}
        r = medidas._costo_por_paso(estructura, {"costo_usd": 3.0, "costo_parcial": False, "total_parcial": False}, "cerrado")
        self.assertAlmostEqual(r["pasos"][0]["costo_usd"], 3.0)

    def test_req10_revisores_agente_workflow_y_terminal_encuentran_su_consumo(self):
        def api(ts, term, attrs):
            return json.dumps({
                "recibido": ts, "senal": "logs", "servicio": "claude-code",
                "recurso": {"service.name": "claude-code", "orca.terminal.handle": term, "orca.worktree.id": "repo::x"},
                "nombre": "claude_code.api_request", "inicio": ts, "atributos": attrs})
        base = {"session.id": "s_orq", "prompt.id": "p1", "model": "claude-opus-5-5", "effort": "high", "output_tokens": 10}
        extra = [
            api("2026-12-14T10:12:00Z", "term_orq_1", {**base, "input_tokens": 100, "agent_id": "a9",
                                                       "query_source": "agent:explore"}),
            api("2026-12-14T10:12:10Z", "term_orq_1", {**base, "input_tokens": 200, "agent_id": "a8",
                                                       "query_source": "agent:wf", "workflow.run_id": "w7"}),
        ]
        registro = [_rev(R["a"], "concilio", "1", [("sub", "agente:a9"), ("wf", "workflow:w7"), ("fx", "terminal:term_zz")])]
        res = self._medir(registro, lineas_extra=extra)
        filas = {r["nombre"]: r for r in self._pasos(res)["concilio"]["revisores"]}
        self.assertEqual(filas["sub"]["tokens"]["entrada_nueva"], 100)
        self.assertEqual(filas["wf"]["tokens"]["entrada_nueva"], 200)
        self.assertEqual(self._pasos(res)["concilio"]["claves_sin_consumo"], ["terminal:term_zz"])

    def test_req10_fila_fable_desde_una_consulta_encuentra_su_consumo(self):
        fable = json.dumps({
            "recibido": "2026-12-14T10:02:00Z", "senal": "logs", "servicio": "claude-code",
            "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_fable",
                        "orca.worktree.id": "repo::{base}"},
            "nombre": "claude_code.api_request", "inicio": "2026-12-14T10:02:00Z",
            "atributos": {"session.id": "s_f", "prompt.id": "p1", "model": "claude-fable-5-2", "effort": "max",
                          "input_tokens": 300, "cache_read_tokens": 0, "output_tokens": 5}})
        consulta = _msg("msg_con", "8.3: consulta", "ok", from_handle="term_fable", to_handle="run:run_demo",
                        created_at="2026-12-14T10:01:00Z")
        registro = [_rev(R["a"], "fable", "1", [("f", "terminal:term_fable")])]
        res = self._medir(registro, lineas_extra=[fable], mensajes_extra=[consulta])
        fila = self._pasos(res)["fable"]
        self.assertEqual(fila["claves_sin_consumo"], [])
        self.assertEqual(fila["revisores"][0]["tokens"]["entrada_nueva"], 300)

    def test_req10_el_formato_de_clave_del_resolver_es_el_del_registro(self):
        # Un cambio de formato (p. ej. `agente:` sin dos puntos) deja la clave sin consumo y rompe el test anterior.
        self.assertEqual(medidas._clave_agente({"agente_id": "a9"}), "agente:a9")
        self.assertEqual(medidas._clave_agente({"workflow_id": "w7"}), "workflow:w7")

    def test_req6_linea_corrupta_del_registro_se_salta_y_se_cuenta(self):
        res = self._medir(["{no es json", *REGISTRO, '{"tipo": "revision"}'])
        self.assertEqual(res["cobertura"]["lineas_hallazgos_invalidas"], 2)
        self.assertEqual(self._pasos(res)["concilio"]["revisiones"], 2)

    def test_req11_costo_por_paso_aceptado_y_run_abierto(self):
        res = self._medir()
        cpp = res["costo_por_paso"]
        self.assertEqual(cpp["aceptados"], 2)
        self.assertAlmostEqual(cpp["costo_por_paso_aceptado"], res["costo_usd"] / 2)
        self.assertIn("orquestador", cpp["nota"])
        directos = {p["id"]: p for p in cpp["pasos"]}
        self.assertAlmostEqual(directos["p1"]["costo_usd"], 5.0)
        abierto = self._medir(cerrado=False)["costo_por_paso"]
        self.assertIsNone(abierto["costo_por_paso_aceptado"])
        self.assertEqual(abierto["sin_datos_motivo"], "sin datos: intent sin cerrar")

    def test_req10_req11_resumen_por_rango_con_escape_de_otro_worktree(self):
        res = self._medir(rango=True)
        # Un escape anotado desde otro worktree llega por el registro común.
        agregado = {p["paso"]: p for p in res["verificacion"]}
        self.assertEqual(agregado["concilio"]["escapes"], 1)
        self.assertEqual(agregado["concilio"]["revisiones"], 2)
        self.assertAlmostEqual(agregado["concilio"]["costo_usd"], 5.0)
        self.assertEqual(agregado["adversario"]["sin_datos_motivo"], "sin datos: sin registro")
        intents = res["intents"]
        self.assertEqual(len(intents), 1)
        self.assertEqual((intents[0]["runs"], intents[0]["pasos_aceptados"]), (1, 2))
        self.assertAlmostEqual(intents[0]["costo_usd"], res["runs"][0]["costo_usd"])
        abierto = self._medir(rango=True, cerrado=False)["intents"][0]
        self.assertIsNone(abierto["costo_por_paso"])
        self.assertEqual(abierto["sin_datos_motivo"], "sin datos: intent sin cerrar")

    def test_req4_arreglo_con_padre_que_no_es_paso_cuenta_como_vuelta(self):
        e = medidas.clasificar_tareas_y_vueltas(
            [{"id": "t1", "parent_id": None, "task_title": "implementar x", "status": "completed", "dispatch_id": "d1"},
             {"id": "t2", "parent_id": "t1", "task_title": "arreglo: lint", "status": "completed", "dispatch_id": "d2"}],
            [{"dispatchId": "d1", "taskId": "t1"}, {"dispatchId": "d2", "taskId": "t2"}], {})
        self.assertEqual(e["vueltas"]["total_vueltas_con_sin_padre"], 1)
        self.assertEqual(e["vueltas"]["arreglos_sin_padre"][0]["id"], "t2")

    def test_req4_arreglo_enlazado_es_fruto_de_la_revision_e_id_desconocido_se_avisa(self):
        tareas = [
            {"id": "p2", "parent_id": None, "task_title": "paso 2: dos", "status": "completed", "result": "aceptado: x"},
            {"id": "a1", "parent_id": "p2", "task_title": f"arreglo paso 2: {H['a']} lint", "status": "completed",
             "dispatch_id": "d1"},
            {"id": "a2", "parent_id": "p2", "task_title": f"arreglo paso 2: {R['b']} tests", "status": "completed",
             "dispatch_id": "d2"},
            {"id": "a3", "parent_id": "p2", "task_title": "arreglo paso 2: sin enlace", "status": "completed",
             "dispatch_id": "d3"},
        ]
        workers = [{"dispatchId": f"d{i}", "taskId": f"a{i}"} for i in (1, 2, 3)]
        e = medidas.clasificar_tareas_y_vueltas(tareas, workers, {}, ids_conocidos={H["a"]})
        v = e["vueltas"]
        self.assertEqual([x["id"] for x in v["frutos"]], ["a1"])
        self.assertEqual({x["id"] for x in v["items"]}, {"a2", "a3"})
        self.assertEqual(v["cantidad"], 2)
        self.assertEqual(v["ids_desconocidos"], [{"tarea": "a2", "id": R["b"]}])


class AntigravityTest(unittest.TestCase):
    AGY = "ctx_aaaaaaaaaaaa"
    AGY2 = "ctx_bbbbbbbbbbbb"

    def _medir(self, bases, *, workers_agy=(AGY,), modelo_wd="gemini-4-hydrogen-high", subagentes=False):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        agy_dir = base / "agy"
        agy_dir.mkdir()
        for nombre, preambulos, pedidos in bases:
            fx.base(agy_dir, nombre, preambulos, pedidos)
        otel_dir = base / "otel"
        otel_dir.mkdir()
        lineas = [_log_cx("2026-12-14T10:01:30Z", "th_cx", 100, 10)]
        if subagentes:
            lineas.append(json.dumps({
                "recibido": "2026-12-14T10:00:30Z", "senal": "logs", "servicio": "claude-code",
                "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_orq_1",
                            "orca.worktree.id": f"repo::{base}/demo"},
                "nombre": "claude_code.api_request", "inicio": "2026-12-14T10:00:30Z",
                "atributos": {"session.id": "s", "prompt.id": "p1", "model": "claude-opus-5-5",
                              "input_tokens": 50, "output_tokens": 5, "agent_id": "a1",
                              "query_source": "agent:explore"}}))
        (otel_dir / "2026-12-14.jsonl").write_text("\n".join(lineas) + "\n", encoding="utf-8")
        tasks = [{"id": "p1", "parent_id": None, "task_title": "paso 1: uno", "status": "completed",
                  "result": "aceptado: x"},
                 {"id": "t_cx", "parent_id": "p1", "task_title": "implementar", "status": "completed",
                  "dispatch_id": "d_cx", "created_at": "2026-12-14T10:01:00Z", "completed_at": "2026-12-14T10:02:00Z"}]
        workers = [{"dispatchId": "d_cx", "taskId": "t_cx", "agentTerminalHandle": "th_cx",
                    "dispatchStatus": "completed", "workerState": "succeeded"}]
        mensajes = [_msg("msg_alta", "alta: intent/demo/intent.md",
                         f"proyecto: {base}/demo · rama: feat/demo · run: run_demo · perfil: claude-personal",
                         created_at="2026-12-14T10:00:00Z")]
        for i, did in enumerate(workers_agy):
            tasks.append({"id": f"t_agy{i}", "parent_id": "p1", "task_title": "concilio paso 1", "status": "completed",
                          "dispatch_id": did})
            workers.append({"dispatchId": did, "taskId": f"t_agy{i}", "agentTerminalHandle": f"th_agy{i}",
                            "dispatchStatus": "completed", "workerState": "succeeded",
                            "projection": {"provider": {"id": "antigravity"}}})
            if modelo_wd:
                mensajes.append({**_msg(f"done{i}", "Worker done", from_handle=f"th_agy{i}", to_handle="run:run_demo",
                                        msg_type="worker_done"),
                                 "payload": json.dumps({"dispatchId": did,
                                                        "workerSettings": {"configured": {"model": modelo_wd}}})})
        return medidas.medir_run(
            "run_demo", mensajes_globales=mensajes, tasks=tasks, workers=workers, otel_dir=otel_dir, agy_dir=agy_dir,
            repo_worktrees={str(base.resolve())}, root_path=base)

    def test_req14_consumo_de_antigravity_suma_al_total_con_modelo_effort_y_costo(self):
        bases = [("a.db", [(0, self.AGY)], [fx.pedido(900_000, 0, 100_000, modelo="gemini-4-hydrogen-tiered-xhigh"),
                                              fx.pedido(100_000, 400_000, 0, pasos=(1,))])]
        res = self._medir(bases, subagentes=True)
        agy = next(t for t in res["tareas"] if t["id"] == "t_agy0")
        # La caché sale de la entrada total, como con el resto de los agentes.
        self.assertEqual(agy["tokens"], {"entrada_nueva": 1_000_000, "cache_leida": 400_000, "salida": 100_000})
        self.assertIsNone(agy["sin_datos_motivo"])
        # 1 M nuevos x 1,50 + 0,4 M de caché x 0,075 + 0,1 M de salida x 7,50
        self.assertAlmostEqual(agy["costo_usd"], 1.5 + 0.03 + 0.75)
        info = res["agy"]["dispatches"][self.AGY]
        self.assertEqual((info["modelo"], info["effort"], info["pedidos"]), ("gemini-4-hydrogen", "high", 2))
        self.assertEqual((res["agy"]["workers"], res["agy"]["unidos"], res["agy"]["avisos"]), (1, 1, []))
        # Partición con subagentes y Antigravity: la suma da el total.
        part = res["particion"]
        for campo in ("entrada_nueva", "cache_leida", "salida"):
            suma = sum(part[k][campo] or 0 for k in ("tareas", "sin_tarea", "subagentes", "supervisor", "sin_atribuir", "ajenos"))
            self.assertEqual(suma, part["total"][campo], campo)
        self.assertEqual(part["subagentes"]["entrada_nueva"], 50)
        self.assertEqual(part["tareas"]["entrada_nueva"], 1_000_000 + 100)
        self.assertEqual(res["tokens"]["entrada_nueva"], part["total"]["entrada_nueva"])

    def test_req14_sin_effort_en_worker_done_queda_sin_datos_y_modelo_sin_tarifa_deja_costo_parcial(self):
        bases = [("a.db", [(0, self.AGY)], [fx.pedido(10, 0, 4, modelo="gemini-4-carbon-medium")])]
        res = self._medir(bases, modelo_wd=None)
        self.assertIsNone(res["agy"]["dispatches"][self.AGY]["effort"])
        agy = next(t for t in res["tareas"] if t["id"] == "t_agy0")
        self.assertIsNone(agy["costo_usd"])
        self.assertEqual(agy["sin_tarifa_modelos"], ["gemini-4-carbon"])

    def test_req14_req6_formato_desconocido_es_sin_datos_con_motivo_y_ninguno_unido_avisa(self):
        malo = fx._ld(1, fx._ld(4, fx._v(2, 1) + fx._v(3, 10) + fx._v(9, 3) + fx._v(10, 3))) + fx._v(2, 1)
        bases = [("a.db", [(0, self.AGY)], [malo])]
        res = self._medir(bases)
        agy = next(t for t in res["tareas"] if t["id"] == "t_agy0")
        self.assertIsNone(agy["tokens"]["entrada_nueva"])
        self.assertEqual(agy["sin_datos_motivo"], "formato de agy desconocido")
        self.assertIn("formato de agy desconocido", res["cobertura"]["motivos"])
        self.assertTrue(any("no se unió ninguno" in a for a in res["agy"]["avisos"]))

    def test_req14_un_dispatch_ilegible_no_cambia_el_otro(self):
        bases = [("a.db", [(0, self.AGY)], [fx.pedido(10, 0, 4)])]
        res = self._medir(bases, workers_agy=(self.AGY, self.AGY2))
        tareas = {t["id"]: t for t in res["tareas"]}
        self.assertEqual(tareas["t_agy0"]["tokens"]["entrada_nueva"], 10)
        self.assertIsNone(tareas["t_agy1"]["tokens"]["entrada_nueva"])
        self.assertEqual((res["agy"]["workers"], res["agy"]["unidos"]), (2, 1))
        self.assertEqual(res["agy"]["dispatches"][self.AGY2]["motivo"], "sin datos: no encontrado en agy")


class RepoPrincipal:
    """Repo descartable cuyo reflog de `main` lo escribe git, con fechas fijas."""

    def __init__(self, caso, raiz):
        self.caso = caso
        self.raiz = raiz
        self.hora = 0
        raiz.mkdir()
        self.git("init", "-q", "-b", "main")
        self.principal("main")

    def principal(self, rama):
        self.git("symbolic-ref", "refs/remotes/origin/HEAD", f"refs/remotes/origin/{rama}")

    def git(self, *args, cwd=None, ok=True):
        fecha = f"2026-12-10T{self.hora:02d}:00:00+00:00"
        res = subprocess.run(
            ["/usr/bin/git", *args], cwd=cwd or self.raiz, capture_output=True, text=True,
            env=dict(os.environ, GIT_AUTHOR_DATE=fecha, GIT_COMMITTER_DATE=fecha),
        )
        if ok:
            self.caso.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout.strip()

    def commit(self, asunto, *trailers, archivo=None):
        self.hora += 1
        nombre = archivo or f"f{self.hora}"
        (self.raiz / nombre).write_text(f"{asunto} {self.hora}\n", encoding="utf-8")
        self.git("add", nombre)
        self.git("commit", "-qm", asunto, *(["-m", "\n".join(trailers)] if trailers else []))
        return self.git("rev-parse", "HEAD")

    def rama(self, nombre):
        self.git("switch", "-q", "-c", nombre)

    def volver(self):
        self.git("switch", "-q", "main")

    def merge(self, *ramas, ff=False, mensaje=()):
        self.hora += 1
        self.git("merge", "-q", "--ff-only" if ff else "--no-ff", *ramas,
                 *(arg for parte in mensaje for arg in ("-m", parte)))
        return self.git("rev-parse", "HEAD")

    def en_rama(self, nombre, asunto, *trailers):
        """Un commit en una rama nueva, integrada a `main` con un merge."""
        self.rama(nombre)
        sha = self.commit(asunto, *trailers)
        self.volver()
        self.merge(nombre)
        return sha


def _alta(msg_id, slug, rama, created_at="2026-12-10T00:00:00Z"):
    return _msg(msg_id, f"alta: intent/{slug}/intent.md",
                f"proyecto: /tmp/proyecto · rama: {rama} · run: run_{slug}",
                from_handle=f"term_{slug}", created_at=created_at)


class RegresionesTest(unittest.TestCase):
    def setUp(self):
        entorno = mock.patch.dict(os.environ, {
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_AUTHOR_NAME": "Fixture", "GIT_AUTHOR_EMAIL": "fixture@example.test",
            "GIT_COMMITTER_NAME": "Fixture", "GIT_COMMITTER_EMAIL": "fixture@example.test",
        })
        entorno.start()
        self.addCleanup(entorno.stop)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.repo = RepoPrincipal(self, self.base / "repo")
        self.repo.commit("base")

    def contar(self, altas=(), firmadas=(), **kwargs):
        return medidas.contar_regresiones(self.repo.raiz, list(altas), set(firmadas), **kwargs)

    def causas(self, items):
        return sorted(item["causa"] for item in items)

    def test_req1_dos_arreglos_cuentan_uno_merge_no_repite_y_misma_integracion_se_omite(self):
        causa = self.repo.en_rama("feat/a", "causa")
        self.repo.rama("fix/a")
        uno = self.repo.commit("arreglo uno", f"Fixes: {causa}")
        dos = self.repo.commit("arreglo dos", f"Fixes: {causa[:8]} (\"causa\")")
        nueva = self.repo.commit("causa propia")
        self.repo.commit("arreglo de la propia", f"Fixes: {nueva}")
        self.repo.commit("arreglo de la nada", "Fixes: 0123456789abcdef")
        self.repo.volver()
        self.repo.merge("fix/a", mensaje=("Merge fix/a", f"Fixes: {causa}"))

        res = self.contar([_alta("m1", "a", "feat/a")], ["intent/a/intent.md"])

        self.assertEqual(self.causas(res["regresiones"]), [causa])
        [regresion] = res["regresiones"]
        self.assertTrue({uno, dos} <= set(regresion["arreglos"]))
        self.assertEqual(regresion["feature"], "intent/a/intent.md")
        self.assertTrue(regresion["delegada"])
        self.assertEqual((res["total"], res["delegadas"]), (1, 1))
        self.assertEqual(res["por_feature"], {"intent/a/intent.md": 1})
        [pendiente] = res["sin_resolver"]
        self.assertEqual(pendiente["causa"], "0123456789abcdef")
        self.assertIn("no existe", pendiente["motivo"])

    def test_req1_merge_que_repite_un_arreglo_ya_integrado_no_suma(self):
        causa = self.repo.en_rama("feat/a", "causa")
        self.repo.rama("fix/a")
        self.repo.commit("arreglo", f"Fixes: {causa}")
        self.repo.volver()
        self.repo.merge("fix/a", ff=True)
        self.repo.rama("fix/b")
        self.repo.commit("otra cosa")
        self.repo.rama("fix/c")
        self.repo.commit("arreglo repetido", f"Fixes: {causa}")
        self.repo.git("switch", "-q", "fix/b")
        self.repo.merge("fix/c", mensaje=("Merge fix/c", f"Fixes: {causa}"))
        self.repo.volver()
        self.repo.merge("fix/b")

        # El arreglo de fix/c es otra integración de la misma causa; el merge que lo repite no suma otra.
        res = self.contar([_alta("m1", "a", "feat/a")])
        self.assertEqual(self.causas(res["regresiones"]), [causa, causa])
        self.assertEqual(sorted(len(r["arreglos"]) for r in res["regresiones"]), [1, 2])

    def test_req1_commit_y_cherry_pick_directos_integran_y_cada_integracion_cuenta(self):
        causa = self.repo.commit("causa directa")
        self.repo.commit("arreglo directo", f"Fixes: {causa}")
        self.repo.rama("fix/x")
        elegido = self.repo.commit("arreglo elegido", f"Fixes: {causa}")
        self.repo.volver()
        self.repo.hora += 1
        self.repo.git("cherry-pick", elegido)

        res = self.contar()
        self.assertEqual(self.causas(res["regresiones"]), [causa, causa])
        self.assertEqual(res["sin_resolver"], [])
        self.assertEqual([r["feature"] for r in res["regresiones"]], [None, None])
        self.assertIn("commit directo", res["regresiones"][0]["origen"])
        self.assertEqual(res["delegadas"], 0)

    def test_req1_feature_delegada_solo_si_esta_firmada_y_el_alta_es_anterior(self):
        firmada = self.repo.en_rama("feat/a", "causa de a")
        sin_firma = self.repo.en_rama("feat/b", "causa de b")
        sin_alta = self.repo.en_rama("feat/c", "causa de c")
        for causa in (firmada, sin_firma, sin_alta):
            self.repo.commit("arreglo", f"Fixes: {causa}")

        altas = [
            _alta("m1", "a", "feat/a"), _alta("m2", "b", "feat/b"),
            # Un uso posterior de la misma rama no se queda con lo que ya se había integrado.
            _alta("m3", "z", "feat/a", created_at="2026-12-30T00:00:00Z"),
        ]
        res = self.contar(altas, ["intent/a/intent.md", "intent/z/intent.md"])
        por_causa = {r["causa"]: r for r in res["regresiones"]}
        self.assertEqual((por_causa[firmada]["feature"], por_causa[firmada]["delegada"]),
                         ("intent/a/intent.md", True))
        self.assertEqual((por_causa[sin_firma]["feature"], por_causa[sin_firma]["delegada"]),
                         ("intent/b/intent.md", False))
        [pendiente] = res["sin_resolver"]
        self.assertEqual(pendiente["causa"], sin_alta)
        self.assertIn("`feat/c` no tiene un alta", pendiente["motivo"])
        self.assertEqual((res["total"], res["delegadas"]), (2, 1))

    def test_req1_merge_con_conflicto_conserva_la_rama(self):
        self.repo.commit("antes", archivo="comun")
        self.repo.rama("feat/a")
        causa = self.repo.commit("causa", archivo="comun")
        self.repo.volver()
        self.repo.commit("en main", archivo="comun")
        self.repo.git("merge", "-q", "feat/a", ok=False)
        (self.repo.raiz / "comun").write_text("resuelto\n", encoding="utf-8")
        self.repo.git("add", "comun")
        self.repo.git("commit", "-q", "--no-edit")
        self.repo.commit("arreglo", f"Fixes: {causa}")

        [regresion] = self.contar([_alta("m1", "a", "feat/a")], ["intent/a/intent.md"])["regresiones"]
        self.assertTrue(regresion["delegada"])

    def test_req2_feature_indeterminable_queda_sin_resolver(self):
        self.repo.rama("feat/a")
        por_sha = self.repo.commit("causa por sha")
        self.repo.volver()
        self.repo.merge(por_sha)
        con_rama = self.repo.en_rama("feat/b", "causa con rama")
        self.repo.commit("arreglo", f"Fixes: {por_sha}")
        self.repo.commit("arreglo", f"Fixes: {con_rama}")

        res = self.contar([_alta("m1", "b", "feat/b")])
        self.assertEqual(self.causas(res["regresiones"]), [con_rama])
        [pendiente] = res["sin_resolver"]
        self.assertEqual(pendiente["causa"], por_sha)
        self.assertIn("rama", pendiente["motivo"])

        sin_buzon = medidas.contar_regresiones(self.repo.raiz, None, set())
        self.assertEqual(sin_buzon["total"], 0)
        self.assertEqual(self.causas(sin_buzon["sin_resolver"]), sorted([por_sha, con_rama]))

        sin_firmas = medidas.contar_regresiones(self.repo.raiz, [_alta("m1", "b", "feat/b")], None)
        self.assertEqual(sin_firmas["total"], 0)

    def test_req2_reset_pull_amend_y_merge_remoto_quedan_sin_resolver(self):
        causa = self.repo.commit("causa")
        remoto = self.base / "remoto.git"
        otro = self.base / "otro"
        self.repo.git("init", "-q", "--bare", "-b", "main", str(remoto))
        self.repo.git("remote", "add", "origin", str(remoto))
        self.repo.git("push", "-q", "origin", "main")
        self.repo.git("clone", "-q", str(remoto), str(otro))

        def afuera(asunto, *trailers):
            self.repo.hora += 1
            self.repo.git("commit", "-q", "--allow-empty", "-m", asunto, "-m", "\n".join(trailers), cwd=otro)
            sha = self.repo.git("rev-parse", "HEAD", cwd=otro)
            self.repo.git("push", "-q", "origin", "main", cwd=otro)
            return sha

        # Causa y arreglo juntos en un pull: nunca se omiten como «integrado junto con su causa».
        traida = afuera("causa de afuera")
        afuera("arreglo de afuera", f"Fixes: {traida}")
        self.repo.git("pull", "-q", "--ff-only", "origin", "main")
        por_merge = afuera("arreglo por merge remoto", f"Fixes: {causa}")
        self.repo.git("fetch", "-q", "origin")
        self.repo.merge("origin/main", ff=True)

        self.repo.rama("fix/reset")
        por_reset = self.repo.commit("arreglo por reset", f"Fixes: {causa}")
        self.repo.volver()
        self.repo.git("reset", "-q", "--hard", por_reset)

        self.repo.commit("a enmendar")
        self.repo.git("commit", "-q", "--amend", "-m", "enmendado", "-m", f"Fixes: {causa}")
        por_amend = self.repo.git("rev-parse", "HEAD")

        # La causa que entró por un pull tampoco se atribuye cuando el arreglo entra bien.
        self.repo.commit("arreglo tardío", f"Fixes: {traida}")

        res = self.contar()
        self.assertEqual(res["regresiones"], [])
        motivos = {item["arreglos"][0]: item["motivo"] for item in res["sin_resolver"]}
        self.assertIn("pull", next(m for m in motivos.values() if "pull" in m))
        self.assertIn("remota", motivos[por_merge])
        self.assertIn("reset", motivos[por_reset])
        self.assertIn("amend", motivos[por_amend])
        self.assertEqual(len(res["sin_resolver"]), 5)
        self.assertIn("la causa entró por pull", " ".join(motivos.values()))

    def test_req2_hueco_del_reflog_y_entradas_anteriores_no_se_atribuyen(self):
        vieja = self.repo.commit("causa vieja")
        borrada = self.repo.en_rama("feat/a", "causa de la entrada borrada")
        self.repo.commit("sigue")
        self.repo.git("reflog", "delete", "main@{1}")
        self.repo.commit("arreglo", f"Fixes: {borrada}")
        res = self.contar([_alta("m1", "a", "feat/a")], ["intent/a/intent.md"])
        self.assertEqual(res["total"], 0)
        self.assertIn("hueco del reflog", res["sin_resolver"][0]["motivo"])

        self.repo.git("reflog", "expire", "--expire=now", "main")
        self.repo.commit("arreglo de la vieja", f"Fixes: {vieja}")
        res = self.contar()
        self.assertEqual(res["desde_reflog"], datetime(2026, 12, 10, self.repo.hora, tzinfo=timezone.utc))
        self.assertIn("anterior a la primera entrada", res["sin_resolver"][0]["motivo"])

    def test_req2_dice_desde_cuando_ve_y_sin_principal_no_cuenta_cero_callado(self):
        res = self.contar()
        self.assertEqual(res["desde_reflog"], datetime(2026, 12, 10, 1, tzinfo=timezone.utc))
        self.assertIsNone(res["motivo"])

        self.repo.git("symbolic-ref", "--delete", "refs/remotes/origin/HEAD")
        self.assertIn("rama principal", self.contar()["motivo"])
        self.repo.principal("otra")
        self.assertIn("reflog", self.contar()["motivo"])

    def test_req3_un_error_al_contar_queda_como_motivo_con_su_operacion_y_codigo(self):
        causa = self.repo.commit("causa")
        self.repo.commit("arreglo", f"Fixes: {causa}")

        def comprobar(operacion, codigo):
            res = self.contar()
            self.assertEqual(res["error"], {"operation": operacion, "code": codigo})
            self.assertIn(operacion, res["motivo"])
            self.assertEqual((res["total"], res["regresiones"], res["sin_resolver"]), (0, [], []))

        self.assertIsNone(self.contar()["error"])
        with mock.patch.object(medidas.estado.subprocess, "run",
                               side_effect=subprocess.TimeoutExpired("git", 30)):
            comprobar("git config", "TimeoutExpired")

        objeto = self.repo.raiz / ".git" / "objects" / causa[:2] / causa[2:]
        guardado = objeto.read_bytes()
        objeto.unlink()
        comprobar("git log", "git_failed")
        objeto.write_bytes(guardado)

        with (self.repo.raiz / ".git" / "logs" / "refs" / "heads" / "main").open("a") as reflog:
            reflog.write("basura\n")
        comprobar("leer reflog", "reflog_invalido")

    def test_req1_rango_filtra_por_la_fecha_de_integracion_del_arreglo(self):
        causa = self.repo.commit("causa")
        self.repo.commit("arreglo", f"Fixes: {causa}")
        corte = datetime(2026, 12, 10, self.repo.hora, 30, tzinfo=timezone.utc)
        self.repo.commit("otro arreglo", f"Fixes: {causa}")

        self.assertEqual(self.contar(desde=corte)["total"], 1)
        self.assertEqual(self.contar(hasta=corte)["total"], 1)
        self.assertEqual(self.contar()["total"], 2)

    def test_req1_fixes_solo_en_la_primera_columna_sin_distinguir_mayusculas(self):
        causa = self.repo.commit("causa")
        self.repo.commit("sangrado y citado", f"    Fixes: {causa}", f"> Fixes: {causa}", "    Severity: critico")
        res = self.contar()
        self.assertEqual((res["regresiones"], res["sin_resolver"]), ([], []))

        self.repo.commit("arreglo", f"fIXES: {causa}", "SEVERITY: menor")
        [regresion] = self.contar()["regresiones"]
        self.assertEqual((regresion["causa"], regresion["gravedad"]), (causa, "menor"))

    def test_req1_texto_detras_del_sha_no_suma_causas_y_sin_sha_queda_sin_resolver(self):
        causa = self.repo.commit("causa")
        for resto in (" (added face to the decade)", " added a face", ", see the 2024 notes"):
            self.repo.commit("arreglo", f"Fixes: {causa[:8]}{resto}")
        self.repo.commit("repetida", f"Fixes: {causa} {causa[:8]}")
        self.repo.commit("sin sha", "Fixes: #12")
        self.repo.commit("url", "Fixes: https://example.test/issues/1")

        res = self.contar()

        self.assertEqual(self.causas(res["regresiones"]), [causa] * 4)
        self.assertEqual([len(r["arreglos"]) for r in res["regresiones"]], [1] * 4)
        self.assertEqual(self.causas(res["sin_resolver"]), ["#12", "https://example.test/issues/1"])

    def test_req1_ningun_sha_detras_del_primero_desaparece(self):
        uno, dos = self.repo.commit("una causa"), self.repo.commit("otra causa")
        casos = {f" y {dos[:7]}": dos, f"; {dos[:7]}": dos, f" (x), {dos[:7]}": dos,
                 ", ab12": "ab12", " y ab12": "ab12", "; ab12": "ab12"}
        for resto, esperada in casos.items():
            with self.subTest(resto=resto):
                arreglo = self.repo.commit("arreglo", f"Fixes: {uno[:7]}{resto}")
                res = self.contar()
                vistas = [item["causa"] for item in res["regresiones"] + res["sin_resolver"]
                          if arreglo in item["arreglos"]]
                self.assertEqual(sorted(vistas), sorted([uno, esperada]))

    def test_req1_severity_critica_en_femenino_es_critico(self):
        for valor in ("crítica", "Critica"):
            with self.subTest(valor=valor):
                causa = self.repo.commit("causa")
                self.repo.commit("arreglo", f"Fixes: {causa}", f"Severity: {valor}")
                [item] = [r for r in self.contar()["regresiones"] if r["causa"] == causa]
                self.assertEqual((item["gravedad"], item["gravedad_desconocida"]), ("critico", []))

    def test_req1_la_principal_configurada_gana_a_origin_head(self):
        self.repo.rama("trunk")
        self.repo.git("config", "supervisar.principal", "trunk")
        causa = self.repo.commit("causa")
        self.repo.commit("arreglo", f"Fixes: {causa}")
        res = self.contar()
        self.assertEqual((res["rama"], res["total"]), ("trunk", 1))

    def test_req1_un_merge_enmendado_despues_sigue_diciendo_que_feature_trajo_la_causa(self):
        causa = self.repo.en_rama("feat/a", "causa")
        self.repo.hora += 1
        self.repo.git("commit", "-q", "--amend", "-m", "merge enmendado")
        self.repo.commit("arreglo", f"Fixes: {causa}")
        res = self.contar([_alta("m1", "a", "feat/a")])
        self.assertEqual((res["total"], res["sin_resolver"]), (1, []))
        self.assertEqual(res["regresiones"][0]["feature"], "intent/a/intent.md")

    def test_req1_un_arreglo_fuera_de_la_principal_tampoco_queda_sin_resolver(self):
        self.repo.commit("arreglo sin causa conocida", "Fixes: #12")
        self.repo.git("reset", "-q", "--hard", "HEAD~1")
        res = self.contar()
        self.assertEqual((res["total"], res["sin_resolver"]), (0, []))

    def test_req1_un_mensaje_que_no_es_utf8_no_tira_la_cuenta(self):
        causa = self.repo.commit("causa")
        mensaje = self.base / "mensaje"
        mensaje.write_bytes(b"arreglo de la se\xf1al\n\n" + f"Fixes: {causa}\n".encode())
        self.repo.git("commit", "-q", "--allow-empty", "-F", str(mensaje))
        res = self.contar()
        self.assertIsNone(res["error"])
        self.assertEqual(self.causas(res["regresiones"]), [causa])

    def test_req5_gravedad_del_trailer(self):
        casos = {
            "ausente": ((), None, []),
            "desconocida": (("Severity: urgente",), None, ["urgente"]),
            "tildes": (("severity: CRÍTICO",), "critico", []),
            "varias": (("Severity: menor", "Severity: Importante"), "importante", []),
            "mezcla": (("Severity: rara", "Severity: menor"), "menor", []),
        }
        causas = {nombre: self.repo.commit(f"causa {nombre}") for nombre in casos}
        for nombre, (trailers, _, _) in casos.items():
            self.repo.commit(f"arreglo {nombre}", f"Fixes: {causas[nombre]}", *trailers)

        por_causa = {r["causa"]: r for r in self.contar()["regresiones"]}
        for nombre, (_, gravedad, desconocidas) in casos.items():
            with self.subTest(nombre):
                self.assertEqual(por_causa[causas[nombre]]["gravedad"], gravedad)
                self.assertEqual(por_causa[causas[nombre]]["gravedad_desconocida"], desconocidas)

    def test_req5_la_gravedad_vale_para_todos_los_fixes_y_gana_la_mas_alta(self):
        uno = self.repo.commit("uno")
        dos = self.repo.commit("dos")
        self.repo.rama("fix/x")
        self.repo.commit("arreglo", f"Fixes: {uno}", f"Fixes: {dos}", "Severity: menor")
        self.repo.commit("otro", f"Fixes: {uno}", "Severity: critico")
        self.repo.volver()
        self.repo.merge("fix/x")

        por_causa = {r["causa"]: r for r in self.contar()["regresiones"]}
        self.assertEqual(por_causa[uno]["gravedad"], "critico")
        self.assertEqual(por_causa[dos]["gravedad"], "menor")


class AsuntoRegresionTest(unittest.TestCase):
    def test_req3_req4_distingue_critica_importante_y_nada_con_y_sin_tildes(self):
        casos = {
            "pregunta: regresión crítica: export · pérdida": "critica",
            "pregunta: Regresion  Critica - export": "critica",
            "pregunta: regresión importante: export · roto": "importante",
            "pregunta: REGRESION IMPORTANTE": "importante",
            "pregunta: regresión menor: export": None,
            "pregunta: regresión críticamente grave": None,
            "pregunta: ¿Hay regresión crítica?": None,
            "regresión crítica: export": None,
            "pregunta:regresión crítica: export": None,
        }
        for asunto, clase in casos.items():
            with self.subTest(asunto):
                self.assertEqual(medidas.clase_de_regresion(asunto), clase)

    def test_req3_una_importante_reemplazada_por_critica_cuenta_una(self):
        mensajes = [
            _msg("msg_1", "pregunta: regresión importante: export · roto", created_at="2026-12-10T01:00:00Z"),
            _msg("msg_2", "pregunta: regresión crítica: export · pierde datos · reemplaza a msg_1",
                 created_at="2026-12-10T02:00:00Z"),
            _msg("msg_3", "pregunta: regresión importante: panel · no abre", created_at="2026-12-10T03:00:00Z"),
            _msg("msg_4", "pregunta: ¿otra cosa?", created_at="2026-12-10T04:00:00Z"),
        ]
        self.assertEqual(medidas.preguntas_de_regresion(mensajes), [
            {"slug": "export", "critica": 1, "importante": 0},
            {"slug": "panel", "critica": 0, "importante": 1},
        ])


if __name__ == "__main__":
    unittest.main()
