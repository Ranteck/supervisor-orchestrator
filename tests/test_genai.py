import importlib.util
from pathlib import Path
import sys
import unittest

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "skills" / "supervisar" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import genai  # noqa: E402


class GenAITest(unittest.TestCase):
    def test_permitir_conserva_telemetria_claude_y_descarta_sensibles(self):
        crudos = {
            "service.name": "claude-code",
            "service.version": "2.1.346",
            "session.id": "sess_123",
            "prompt.id": "prompt_uuid_1",
            "event.name": "api_request",
            "model": "claude-sonnet-5",
            "input_tokens": 120,
            "output_tokens": 45,
            "cache_read_tokens": 800,
            "cache_creation_tokens": 200,
            "cost_usd": 0.0123,
            "duration_ms": 640,
            "ttft_ms": 180,
            "attempt": 1,
            "orca.terminal.handle": "term_abc",
            "orca.worktree.id": "wt_xyz",
            # Campos que deben descartarse siempre
            "user.email": "denis@example.test",
            "user.account_uuid": "acc-uuid-secret",
            "user.account_id": "user_01BWBeN28",
            "user.id": "anon-user-id",
            "organization.id": "org-uuid-secret",
            "prompt": "texto secreto del usuario",
            "prompt_text": "texto secreto del usuario",
            "user_prompt": "texto secreto",
            "response": "respuesta completa del modelo",
            "response.model_output": "respuesta en span",
            "tool_input": '{"command":"cat .env"}',
            "tool_parameters": '{"full_command":"cat .env"}',
            "full_command": "cat .env",
            "bash_command": "cat .env",
            "file_path": "/home/denis/.env",
            "content": "SECRET=123",
            "output": "salida de herramienta",
            "diff": "+SECRET=123",
            "body": '{"messages":[]}',
            "body_ref": "/tmp/req.json",
            "error": "mensaje de error crudo",
            "host.name": "workstation-denis",
            "host.id": "machine-id-123",
            "workspace.host_paths": ["/home/denis/proyecto"],
            "campo_desconocido": "no-permitido",
        }
        filtrado = genai.permitir("logs", "claude_code.api_request", crudos)
        self.assertEqual(
            filtrado,
            {
                "service.name": "claude-code",
                "service.version": "2.1.346",
                "session.id": "sess_123",
                "prompt.id": "prompt_uuid_1",
                "event.name": "api_request",
                "model": "claude-sonnet-5",
                "input_tokens": 120,
                "output_tokens": 45,
                "cache_read_tokens": 800,
                "cache_creation_tokens": 200,
                "cost_usd": 0.0123,
                "duration_ms": 640,
                "ttft_ms": 180,
                "attempt": 1,
                "orca.terminal.handle": "term_abc",
                "orca.worktree.id": "wt_xyz",
            },
        )

    def test_permitir_conserva_telemetria_codex_y_descarta_sensibles(self):
        crudos = {
            "event.name": "codex.sse_event",
            "event.kind": "response.completed",
            "conversation.id": "conv_codex_1",
            "model": "gpt-6.2-sol",
            "input_token_count": 500,
            "output_token_count": 90,
            "cached_token_count": 200,
            "reasoning_token_count": 30,
            "tool_token_count": 590,
            "ttft_ms": 110,
            "duration_ms": 920,
            "attempt": 2,
            "http.response.status_code": 200,
            "tool_name": "exec_command",
            "tool_namespace": "default",
            "usage.estimated_usd": 0.0042,
            "orca.terminal.handle": "term_codex",
            # Sensibles o no listados
            "user.email": "denis@example.test",
            "user.account_id": "acct_123",
            "auth.request_id": "auth_secret",
            "auth.cf_ray": "ray_123",
            "arguments": '{"cmd":"ls -la"}',
            "output": "archivo.txt",
            "prompt": "prompt codex",
            "response": "respuesta codex",
            "error.message": "detalle interno",
        }
        filtrado = genai.permitir("logs", "codex.sse_event", crudos)
        self.assertEqual(
            filtrado,
            {
                "event.name": "codex.sse_event",
                "event.kind": "response.completed",
                "conversation.id": "conv_codex_1",
                "model": "gpt-6.2-sol",
                "input_token_count": 500,
                "output_token_count": 90,
                "cached_token_count": 200,
                "reasoning_token_count": 30,
                "tool_token_count": 590,
                "ttft_ms": 110,
                "duration_ms": 920,
                "attempt": 2,
                "http.response.status_code": 200,
                "tool_name": "exec_command",
                "tool_namespace": "default",
                "usage.estimated_usd": 0.0042,
                "orca.terminal.handle": "term_codex",
            },
        )

    def test_permitir_recurso_y_rechaza_valores_no_seguros(self):
        recurso = genai.permitir(
            "recurso",
            None,
            {
                "service.name": "codex_cli_rs",
                "service.version": "0.177.4",
                "orca.terminal.handle": "term_1",
                "orca.worktree.id": "wt_1",
                "orca.anidado": {"secreto": 1},
                "host.name": "laptop-personal",
                "host.id": "abc",
                "user.email": "x@y.com",
            },
        )
        self.assertEqual(
            recurso,
            {
                "service.name": "codex_cli_rs",
                "service.version": "0.177.4",
                "orca.terminal.handle": "term_1",
                "orca.worktree.id": "wt_1",
            },
        )
        with self.assertRaises(ValueError):
            genai.permitir("desconocida", None, {})

    def test_uso_claude_code_api_request_error_y_metricas(self):
        linea_api = {
            "senal": "logs",
            "servicio": "claude-code",
            "recurso": {"orca.terminal.handle": "term_1", "orca.worktree.id": "wt_1"},
            "nombre": "claude_code.api_request",
            "atributos": {
                "session.id": "s1",
                "model": "claude-opus-5-5",
                "input_tokens": 10,
                "cache_read_tokens": 1000,
                "cache_creation_tokens": 200,
                "output_tokens": 55,
                "cost_usd": 0.045,
                "duration_ms": 800,
            },
            "valor": None,
        }
        self.assertEqual(
            genai.uso(linea_api),
            {
                "agente": genai.PROVEEDOR_CLAUDE_CODE,
                "sesion": "s1",
                "terminal": "term_1",
                "worktree": "wt_1",
                "modelo": "claude-opus-5-5",
                "tokens_entrada": 1210,
                # Paso 1 (F2): genai.uso ahora informa cache_read_tokens de Claude (antes devolvía None).
                "tokens_cache": 1000,
                "tokens_salida": 55,
                "costo_usd": 0.045,
                "latencia_ms": 800.0,
                "reintento": None,
            },
        )

        linea_error = {
            "senal": "logs",
            "servicio": "claude-code",
            "recurso": {"orca.terminal.handle": "term_1"},
            "nombre": "claude_code.api_error",
            "atributos": {
                "session.id": "s1",
                "model": "claude-opus-5-5",
                "duration_ms": 310,
                "attempt": 2,
            },
            "valor": None,
        }
        uso_err = genai.uso(linea_error)
        self.assertIsNotNone(uso_err)
        self.assertIsNone(uso_err["tokens_entrada"])
        self.assertIsNone(uso_err["tokens_salida"])
        self.assertIsNone(uso_err["costo_usd"])
        self.assertEqual(uso_err["latencia_ms"], 310.0)
        self.assertIs(uso_err["reintento"], True)

        metrica_tok = {
            "senal": "metrics",
            "servicio": "claude-code",
            "recurso": {},
            "nombre": "claude_code.token.usage",
            "atributos": {"session.id": "s1", "model": "claude-sonnet-5", "type": "output"},
            "valor": 77,
        }
        uso_met = genai.uso(metrica_tok)
        self.assertIsNone(uso_met["tokens_entrada"])
        self.assertEqual(uso_met["tokens_salida"], 77)
        self.assertIsNone(uso_met["costo_usd"])

        metrica_cache = {
            "senal": "metrics",
            "servicio": "claude-code",
            "recurso": {},
            "nombre": "claude_code.token.usage",
            "atributos": {"session.id": "s1", "model": "claude-sonnet-5", "type": "cacheRead"},
            "valor": 600,
        }
        uso_cache = genai.uso(metrica_cache)
        self.assertEqual(uso_cache["tokens_entrada"], 600)
        self.assertEqual(uso_cache["tokens_cache"], 600)

        sin_cache = {
            "senal": "logs",
            "servicio": "claude-code",
            "recurso": {},
            "nombre": "claude_code.api_request",
            "atributos": {"session.id": "s1", "model": "claude-sonnet-5", "input_tokens": 50, "output_tokens": 10},
            "valor": None,
        }
        self.assertIsNone(genai.uso(sin_cache)["tokens_cache"])

        semconv_cache = {
            "senal": "traces",
            "servicio": "custom",
            "recurso": {},
            "nombre": "chat",
            "atributos": {
                genai.GEN_AI_PROVIDER_NAME: genai.PROVEEDOR_ANTHROPIC,
                genai.GEN_AI_USAGE_INPUT_TOKENS: 500,
                genai.GEN_AI_USAGE_CACHE_READ_INPUT_TOKENS: 350,
                genai.GEN_AI_USAGE_OUTPUT_TOKENS: 40,
            },
            "valor": None,
        }
        self.assertEqual(genai.uso(semconv_cache)["tokens_cache"], 350)

    def test_uso_codex_y_faltantes_none_nunca_cero(self):
        sse = {
            "senal": "logs",
            "servicio": "codex_cli_rs",
            "recurso": {"orca.terminal.handle": "term_cx", "orca.worktree.id": "wt_cx"},
            "nombre": "codex.sse_event",
            "atributos": {
                "event.kind": "response.completed",
                "conversation.id": "conv_1",
                "model": "gpt-6.2-sol",
                "input_token_count": 400,
                "output_token_count": 80,
                "cached_token_count": 100,
            },
            "valor": None,
        }
        uso_sse = genai.uso(sse)
        self.assertEqual(
            uso_sse,
            {
                "agente": genai.PROVEEDOR_CODEX,
                "sesion": "conv_1",
                "terminal": "term_cx",
                "worktree": "wt_cx",
                "modelo": "gpt-6.2-sol",
                "tokens_entrada": 400,
                "tokens_cache": 100,
                "tokens_salida": 80,
                "costo_usd": None,
                "latencia_ms": None,
                "reintento": None,
            },
        )

        api_req = {
            "senal": "logs",
            "servicio": "codex_cli_rs",
            "recurso": {},
            "nombre": "codex.api_request",
            "atributos": {"conversation.id": "conv_1", "model": "gpt-6.2-sol", "duration_ms": 420, "attempt": 1},
            "valor": None,
        }
        uso_req = genai.uso(api_req)
        self.assertIs(uso_req["reintento"], False)
        self.assertIsNone(uso_req["tokens_entrada"])
        self.assertIsNone(uso_req["tokens_cache"])
        self.assertIsNone(uso_req["costo_usd"])

        costo_met = {
            "senal": "metrics",
            "servicio": "codex_cli_rs",
            "recurso": {},
            "nombre": "codex.turn.cost_microusd",
            "atributos": {"conversation.id": "conv_1", "model": "gpt-6.2-sol"},
            "valor": 2500,
        }
        self.assertAlmostEqual(genai.uso(costo_met)["costo_usd"], 0.0025)

        herramienta = {
            "senal": "logs",
            "servicio": "claude-code",
            "recurso": {},
            "nombre": "claude_code.tool_result",
            "atributos": {"session.id": "s1", "tool_name": "Bash", "duration_ms": 5000},
            "valor": None,
        }
        self.assertIsNone(genai.uso(herramienta))

    def test_req8_nombres_gen_ai_y_proveedor_viven_solo_en_genai(self):
        prohibidos = (
            "gen_ai.",
            "claude_code.",
            "codex.",
            '"anthropic"',
            "'anthropic'",
            '"openai"',
            "'openai'",
            '"claude-code"',
            "'claude-code'",
            '"codex"',
            "'codex'",
        )
        for path in sorted(SCRIPTS_DIR.iterdir()):
            if path.name == "genai.py" or not path.is_file():
                continue
            contenido = path.read_text(encoding="utf-8")
            for literal in prohibidos:
                self.assertNotIn(literal, contenido, f"{path.name} contiene {literal}")

    def test_req7_atributos_orca_traza_tarea_y_vuelta_permitidos_en_traces(self):
        esperados = {"orca.task.id", "orca.task.tipo", "orca.vuelta", "orca.vuelta.motivo"}
        self.assertTrue(esperados.issubset(genai.ATRIBUTOS_ORCA_TRAZA))

        crudos = {
            genai.GEN_AI_OPERATION_NAME: genai.GEN_AI_OPERACION_CHAT,
            genai.GEN_AI_USAGE_INPUT_TOKENS: 400,
            genai.GEN_AI_USAGE_OUTPUT_TOKENS: 80,
            "orca.task.id": "task_p2_arr1",
            "orca.task.tipo": "arreglo",
            "orca.vuelta": True,
            "orca.vuelta.motivo": "arreglo",
            # Sensibles siguen descartándose
            "prompt": "secreto",
            "user.email": "denis@example.test",
        }
        filtrado = genai.permitir("traces", "chat", crudos)
        self.assertEqual(
            filtrado,
            {
                genai.GEN_AI_OPERATION_NAME: genai.GEN_AI_OPERACION_CHAT,
                genai.GEN_AI_USAGE_INPUT_TOKENS: 400,
                genai.GEN_AI_USAGE_OUTPUT_TOKENS: 80,
                "orca.task.id": "task_p2_arr1",
                "orca.task.tipo": "arreglo",
                "orca.vuelta": True,
                "orca.vuelta.motivo": "arreglo",
            },
        )

    def test_req14_uso_devuelve_agente_origen_workflow_turno_y_effort(self):
        linea = {
            "senal": "logs",
            "servicio": "claude-code",
            "nombre": "claude_code.api_request",
            "atributos": {
                "session.id": "s1", "prompt.id": "p1", "model": "claude-opus-5-5",
                "input_tokens": 10, "output_tokens": 5,
                "agent_id": "a1", "query_source": "agent:explore", "workflow.run_id": "w1",
                "agent.name": "explorador", "reasoning_effort": "high",
            },
        }
        u = genai.uso(linea)
        self.assertEqual(
            {k: u[k] for k in ("agente_id", "origen", "workflow_id", "sesion_id", "prompt_id", "nombre_agente", "effort", "modelo")},
            {"agente_id": "a1", "origen": "agent:explore", "workflow_id": "w1", "sesion_id": "s1",
             "prompt_id": "p1", "nombre_agente": "explorador", "effort": "high", "modelo": "claude-opus-5-5"},
        )
        # El primero de effort, reasoning_effort y model_reasoning_effort gana.
        linea["atributos"]["effort"] = "low"
        self.assertEqual(genai.uso(linea)["effort"], "low")
        # Atributos ausentes: las claves no aparecen.
        sin = genai.uso({"senal": "logs", "servicio": "claude-code", "nombre": "claude_code.api_request",
                         "atributos": {"input_tokens": 1, "output_tokens": 1}})
        for clave in ("agente_id", "origen", "workflow_id", "sesion_id", "prompt_id", "effort"):
            self.assertNotIn(clave, sin)

    def test_req14_atributos_de_subagente_pasan_el_filtro(self):
        crudos = {"agent_id": "a1", "query_source": "agent:x", "workflow.run_id": "w1", "prompt.id": "p",
                  "session.id": "s", "agent.name": "n", "effort": "low", "reasoning_effort": "low",
                  "model_reasoning_effort": "low"}
        self.assertEqual(genai.permitir("logs", "claude_code.api_request", crudos), crudos)

    def test_req14_tarifa_gemini_con_cache_y_modelo_sin_tarifa_none(self):
        # (400 * 1.5 + 600 * 0.075 + 200 * 7.5) / 1e6
        self.assertAlmostEqual(genai.estimar_costo("gemini-4-hydrogen", 1000, 200, 600), 0.002145)
        self.assertIsNone(genai.estimar_costo("gemini-4-hydrogen-high", 1000, 200, 600))

    def test_tarifa_gemini_helium(self):
        # (400 * 1.5 + 600 * 0.075 + 200 * 7.5) / 1e6
        self.assertAlmostEqual(genai.estimar_costo("gemini-helium", 1000, 200, 600), 0.002145)
        self.assertIsNone(genai.estimar_costo("gemini-helium-high", 1000, 200, 600))


    def test_metricas_codex_que_se_guardan(self):
        self.assertEqual(genai.METRICAS_CODEX, frozenset({
            "codex.turn.token_usage", "codex.turn.e2e_duration_ms", "codex.turn.cost_microusd",
        }))


if __name__ == "__main__":
    unittest.main()
