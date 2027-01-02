from datetime import datetime, timezone
import http.client
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import urllib.request
import zlib

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "skills" / "supervisar" / "scripts"
COLECTOR_PATH = SCRIPTS_DIR / "colector"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import genai  # noqa: E402


def _cargar_colector():
    loader = importlib.machinery.SourceFileLoader("colector_mod", str(COLECTOR_PATH))
    spec = importlib.util.spec_from_loader("colector_mod", loader)
    modulo = importlib.util.module_from_spec(spec)
    loader.exec_module(modulo)
    return modulo


def _hoy_utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


class ColectorTest(unittest.TestCase):
    def _leer_dias(self, otel_dir):
        """Lo escrito hoy; son dos archivos si la prueba cruza la medianoche UTC."""
        archivos = sorted(otel_dir.glob("*.jsonl"))
        self.assertTrue(archivos)
        self.assertLessEqual({archivo.stem for archivo in archivos}, {self.desde, _hoy_utc()})
        return "".join(archivo.read_text(encoding="utf-8") for archivo in archivos)

    def _iniciar_colector(self, otel_dir, port="0", extra_env=None):
        self.desde = _hoy_utc()
        env = dict(
            os.environ,
            SUPERVISAR_OTEL_PORT=str(port),
            SUPERVISAR_OTEL_DIR=str(otel_dir),
            PYTHONUNBUFFERED="1",
        )
        if extra_env:
            env.update(extra_env)
        proc = subprocess.Popen(
            [sys.executable, str(COLECTOR_PATH)],
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        puerto_real = None
        arranque = None
        for linea in proc.stderr:
            dato = json.loads(linea)
            if dato.get("event") == "colector.start":
                arranque = dato
                puerto_real = dato.get("port")
                break
        self.assertIsNotNone(arranque, "colector no emitió evento de arranque en stderr")
        self.assertEqual(arranque["outcome"], "success")
        return proc, puerto_real, arranque

    def _detener_colector(self, proc):
        if proc.poll() is None:
            proc.send_signal(signal.SIGTERM)
        stdout, stderr_rest = proc.communicate(timeout=5)
        self.assertEqual(stdout, "")
        return stderr_rest

    def _post(self, port, path, body, content_type="application/json", extra_headers=None):
        url = f"http://127.0.0.1:{port}{path}"
        headers = {}
        if content_type is not None:
            headers["Content-Type"] = content_type
        if extra_headers:
            headers.update(extra_headers)
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            with err:
                return err.code, json.loads(err.read().decode("utf-8"))

    def test_ingesta_otlp_logs_metrics_traces_filtra_y_escribe_interfaz(self):
        with tempfile.TemporaryDirectory() as tmp:
            otel_dir = Path(tmp) / "otel"
            proc, port, arranque = self._iniciar_colector(otel_dir)
            logs_stderr = [arranque]
            try:
                logs_payload = {
                    "resourceLogs": [
                        {
                            "resource": {
                                "attributes": [
                                    {"key": "service.name", "value": {"stringValue": "claude-code"}},
                                    {"key": "service.version", "value": {"stringValue": "2.1.346"}},
                                    {"key": "orca.terminal.handle", "value": {"stringValue": "term_1"}},
                                    {"key": "orca.worktree.id", "value": {"stringValue": "wt_1"}},
                                    {"key": "host.name", "value": {"stringValue": "secret-host"}},
                                ]
                            },
                            "scopeLogs": [
                                {
                                    "logRecords": [
                                        {
                                            "timeUnixNano": "1797216000123456000",
                                            "traceId": "0123456789abcdef0123456789abcdef",
                                            "spanId": "0123456789abcdef",
                                            "body": {"stringValue": "claude_code.api_request"},
                                            "attributes": [
                                                {"key": "event.name", "value": {"stringValue": "api_request"}},
                                                {"key": "session.id", "value": {"stringValue": "sess_cc_1"}},
                                                {"key": "model", "value": {"stringValue": "claude-sonnet-5"}},
                                                {"key": "input_tokens", "value": {"intValue": "100"}},
                                                {"key": "output_tokens", "value": {"intValue": 25}},
                                                {"key": "cache_read_tokens", "value": {"intValue": "400"}},
                                                {"key": "cost_usd", "value": {"doubleValue": 0.015}},
                                                {"key": "duration_ms", "value": {"intValue": "350"}},
                                                {"key": "user.email", "value": {"stringValue": "privado@correo.test"}},
                                                {"key": "user.account_uuid", "value": {"stringValue": "cuenta-privada"}},
                                                {"key": "organization.id", "value": {"stringValue": "org-privada"}},
                                                {"key": "prompt", "value": {"stringValue": "PROMPT_SECRETO"}},
                                                {"key": "response", "value": {"stringValue": "RESPUESTA_SECRETA"}},
                                                {"key": "tool_input", "value": {"stringValue": "ARG_SECRETO"}},
                                                {"key": "output", "value": {"stringValue": "SALIDA_SECRETA"}},
                                            ],
                                        }
                                    ]
                                }
                            ],
                        }
                    ]
                }
                status, resp = self._post(port, "/v1/logs", json.dumps(logs_payload).encode("utf-8"))
                self.assertEqual(status, 200)
                self.assertEqual(resp, {"partialSuccess": {}})

                metrics_payload = {
                    "resourceMetrics": [
                        {
                            "resource": {
                                "attributes": [
                                    {"key": "service.name", "value": {"stringValue": "codex_cli_rs"}},
                                    {"key": "orca.terminal.handle", "value": {"stringValue": "term_cx"}},
                                ]
                            },
                            "scopeMetrics": [
                                {
                                    "metrics": [
                                        {
                                            "name": "codex.turn.e2e_duration_ms",
                                            "sum": {
                                                "dataPoints": [
                                                    {
                                                        "startTimeUnixNano": "1797216000000000000",
                                                        "timeUnixNano": "1797216001000000000",
                                                        "asInt": "3200",
                                                        "attributes": [
                                                            {"key": "conversation.id", "value": {"stringValue": "conv_9"}},
                                                            {"key": "model", "value": {"stringValue": "gpt-6.2-sol"}},
                                                            {"key": "user.email", "value": {"stringValue": "otro@correo.test"}},
                                                        ],
                                                    }
                                                ]
                                            },
                                        }
                                    ]
                                }
                            ],
                        }
                    ]
                }
                status, resp = self._post(port, "/v1/metrics", json.dumps(metrics_payload).encode("utf-8"))
                self.assertEqual(status, 200)

                traces_payload = {
                    "resourceSpans": [
                        {
                            "resource": {
                                "attributes": [
                                    {"key": "service.name", "value": {"stringValue": "supervisar-traza"}},
                                ]
                            },
                            "scopeSpans": [
                                {
                                    "spans": [
                                        {
                                            "traceId": "abcdef0123456789abcdef0123456789",
                                            "spanId": "fedcba9876543210",
                                            "name": genai.GEN_AI_OPERACION_CHAT,
                                            "startTimeUnixNano": "1797216000000000000",
                                            "endTimeUnixNano": "1797216000500000000",
                                            "attributes": [
                                                {"key": genai.GEN_AI_PROVIDER_NAME, "value": {"stringValue": genai.PROVEEDOR_OPENAI}},
                                                {"key": genai.GEN_AI_REQUEST_MODEL, "value": {"stringValue": "gpt-6.2-sol"}},
                                                {"key": genai.GEN_AI_USAGE_INPUT_TOKENS, "value": {"intValue": "200"}},
                                                {"key": genai.GEN_AI_USAGE_OUTPUT_TOKENS, "value": {"intValue": "50"}},
                                                {"key": "arguments", "value": {"stringValue": "NO_GUARDAR"}},
                                            ],
                                        }
                                    ]
                                }
                            ],
                        }
                    ]
                }
                status, resp = self._post(port, "/v1/traces", json.dumps(traces_payload).encode("utf-8"))
                self.assertEqual(status, 200)
            finally:
                stderr_rest = self._detener_colector(proc)

            for linea in stderr_rest.splitlines():
                logs_stderr.append(json.loads(linea))
            self.assertEqual(proc.returncode, 0)

            crudo_archivo = self._leer_dias(otel_dir)

            for prohibido in (
                "privado@correo.test",
                "otro@correo.test",
                "cuenta-privada",
                "org-privada",
                "PROMPT_SECRETO",
                "RESPUESTA_SECRETA",
                "ARG_SECRETO",
                "SALIDA_SECRETA",
                "NO_GUARDAR",
                "secret-host",
            ):
                self.assertNotIn(prohibido, crudo_archivo)

            lineas = [json.loads(line) for line in crudo_archivo.splitlines()]
            self.assertEqual(len(lineas), 3)
            claves_esperadas = {
                "recibido",
                "senal",
                "servicio",
                "recurso",
                "nombre",
                "inicio",
                "fin",
                "atributos",
                "valor",
                "trace_id",
                "span_id",
            }
            for item in lineas:
                self.assertEqual(set(item.keys()), claves_esperadas)
                self.assertTrue(item["recibido"].endswith("Z"))

            log_item, met_item, traza_item = lineas
            self.assertEqual(log_item["senal"], "logs")
            self.assertEqual(log_item["servicio"], "claude-code")
            self.assertEqual(log_item["nombre"], "claude_code.api_request")
            self.assertEqual(log_item["trace_id"], "0123456789abcdef0123456789abcdef")
            self.assertEqual(log_item["span_id"], "0123456789abcdef")
            self.assertEqual(genai.uso(log_item)["tokens_entrada"], 500)
            self.assertEqual(genai.uso(log_item)["terminal"], "term_1")

            self.assertEqual(met_item["senal"], "metrics")
            self.assertEqual(met_item["valor"], 3200)
            self.assertAlmostEqual(genai.uso(met_item)["latencia_ms"], 3200.0)

            self.assertEqual(traza_item["senal"], "traces")
            uso_traza = genai.uso(traza_item)
            self.assertEqual(uso_traza["agente"], genai.PROVEEDOR_CODEX)
            self.assertEqual(uso_traza["tokens_entrada"], 200)
            self.assertEqual(uso_traza["tokens_salida"], 50)
            self.assertAlmostEqual(uso_traza["latencia_ms"], 500.0)

            for evento in logs_stderr:
                self.assertIn("trace_id", evento)
                self.assertIn("outcome", evento)
                self.assertIn("code", evento)

    def test_rechazos_415_400_413_y_limite_exacto_4mib(self):
        with tempfile.TemporaryDirectory() as tmp:
            otel_dir = Path(tmp) / "otel"
            proc, port, arranque = self._iniciar_colector(otel_dir)
            logs_stderr = [arranque]
            try:
                # 415 protobuf
                status, body = self._post(port, "/v1/logs", b"\x0a\x02\x08\x01", "application/x-protobuf")
                self.assertEqual(status, 415)
                self.assertEqual(body["error"]["code"], "unsupported_media_type")

                status, _ = self._post(port, "/v1/metrics", b"abc", "application/protobuf")
                self.assertEqual(status, 415)

                status, _ = self._post(port, "/v1/traces", b"texto", "text/plain")
                self.assertEqual(status, 415)

                # 400 cuerpo inválido
                for bad in (b"{rototo", b"[]", b'{"sin_clave":1}', b'{"resourceLogs":"no-lista"}'):
                    status, _ = self._post(port, "/v1/logs", bad)
                    self.assertEqual(status, 400)

                # 413 > 4 MiB
                demasiado = b'{"resourceLogs":[]}' + b" " * (4 * 1024 * 1024 + 1 - len(b'{"resourceLogs":[]}'))
                self.assertEqual(len(demasiado), 4 * 1024 * 1024 + 1)
                status, body = self._post(port, "/v1/logs", demasiado)
                self.assertEqual(status, 413)
                self.assertEqual(body["error"]["code"], "payload_too_large")

                # Exactamente 4 MiB -> 200
                justo = b'{"resourceLogs":[]}' + b" " * (4 * 1024 * 1024 - len(b'{"resourceLogs":[]}'))
                self.assertEqual(len(justo), 4 * 1024 * 1024)
                status, _ = self._post(port, "/v1/logs", justo)
                self.assertEqual(status, 200)

                # gzip válido -> 200, gzip inválido -> 400, gzip bomba (>4 MiB) -> 413
                comprimido = zlib.compress(b'{"resourceLogs":[]}', wbits=16 + zlib.MAX_WBITS)
                status, _ = self._post(port, "/v1/logs", comprimido, extra_headers={"Content-Encoding": "gzip"})
                self.assertEqual(status, 200)

                status, _ = self._post(port, "/v1/logs", b"no-es-gzip", extra_headers={"Content-Encoding": "gzip"})
                self.assertEqual(status, 400)

                bomba = zlib.compress(demasiado, wbits=16 + zlib.MAX_WBITS)
                status, _ = self._post(port, "/v1/logs", bomba, extra_headers={"Content-Encoding": "gzip"})
                self.assertEqual(status, 413)

                # 404 y 405
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                conn.request("GET", "/v1/logs")
                self.assertEqual(conn.getresponse().status, 405)
                conn.close()

                status, _ = self._post(port, "/v1/otra", b"{}")
                self.assertEqual(status, 404)
            finally:
                stderr_rest = self._detener_colector(proc)

            for linea in stderr_rest.splitlines():
                logs_stderr.append(json.loads(linea))
            for evento in logs_stderr:
                self.assertIn("trace_id", evento)
                self.assertIn("outcome", evento)
                self.assertIn("code", evento)
            self.assertEqual(list(otel_dir.glob("*.jsonl")), [])

    def test_atributo_numerico_nulo_no_descarta_el_lote(self):
        atributos = [
            {"key": "input_tokens", "value": {"intValue": None}},
            {"key": "cost_usd", "value": {"doubleValue": None}},
            {"key": "output_tokens", "value": {"intValue": 25}},
        ]
        payload = {
            "resourceLogs": [{"scopeLogs": [{"logRecords": [
                {"eventName": "claude_code.api_request", "attributes": atributos},
                {"eventName": "claude_code.api_request", "attributes": [
                    {"key": "input_tokens", "value": {"intValue": 100}},
                ]},
            ]}]}],
        }
        with tempfile.TemporaryDirectory() as tmp:
            otel_dir = Path(tmp) / "otel"
            proc, port, _ = self._iniciar_colector(otel_dir)
            try:
                status, body = self._post(port, "/v1/logs", json.dumps(payload).encode())
            finally:
                stderr = self._detener_colector(proc)
            self.assertEqual(status, 200, body)
            archivo, = otel_dir.glob("*.jsonl")
            registros = [json.loads(linea) for linea in archivo.read_text(encoding="utf-8").splitlines()]
            self.assertEqual([r["atributos"] for r in registros], [{"output_tokens": 25}, {"input_tokens": 100}])
            evento, = [e for e in map(json.loads, stderr.splitlines()) if e["event"] == "colector.ingest"]
            self.assertRegex(evento["trace_id"], r"^[a-f0-9]{32}$")
            self.assertEqual(evento["outcome"], "success")
            self.assertEqual(evento["code"], "ok")
            self.assertEqual(evento["registros"], 2)

    def test_error_de_escritura_responde_500_y_registra_causa(self):
        with tempfile.TemporaryDirectory() as tmp:
            otel_dir = Path(tmp) / "otel"
            proc, port, _ = self._iniciar_colector(otel_dir)
            try:
                otel_dir.rmdir()
                otel_dir.touch()
                status, body = self._post(
                    port, "/v1/logs", b'{"resourceLogs":[{"scopeLogs":[{"logRecords":[{}]}]}]}',
                )
            finally:
                stderr = self._detener_colector(proc)
            self.assertEqual(status, 500)
            self.assertEqual(body["error"]["code"], "write_failed")
            evento, = [e for e in map(json.loads, stderr.splitlines()) if e["event"] == "colector.ingest"]
            self.assertRegex(evento["trace_id"], r"^[a-f0-9]{32}$")
            self.assertEqual(evento["outcome"], "error")
            self.assertEqual(evento["code"], "write_failed")
            self.assertEqual(evento["status"], 500)
            self.assertEqual(evento["error_type"], "FileExistsError")

    def test_arranque_falla_con_puerto_invalido_y_solo_loopback(self):
        colector = _cargar_colector()
        self.assertEqual(colector.HOST_LOOPBACK, "127.0.0.1")

        with tempfile.TemporaryDirectory() as tmp:
            res = subprocess.run(
                [sys.executable, str(COLECTOR_PATH)],
                env=dict(os.environ, SUPERVISAR_OTEL_PORT="no-es-puerto", SUPERVISAR_OTEL_DIR=tmp),
                capture_output=True,
                text=True,
                timeout=5,
            )
            self.assertNotEqual(res.returncode, 0)
            self.assertEqual(res.stdout, "")
            evento = json.loads(res.stderr.strip().splitlines()[-1])
            self.assertEqual(evento["outcome"], "error")
            self.assertEqual(evento["code"], "invalid_port")
            self.assertIn("trace_id", evento)

    def test_log_codex_prioriza_event_name_sobre_ubicacion_en_eventName(self):
        with tempfile.TemporaryDirectory() as tmp:
            otel_dir = Path(tmp) / "otel"
            proc, port, _ = self._iniciar_colector(otel_dir)
            try:
                codex_payload = {
                    "resourceLogs": [
                        {
                            "resource": {
                                "attributes": [
                                    {"key": "service.name", "value": {"stringValue": "codex_cli_rs"}},
                                    {"key": "service.version", "value": {"stringValue": "0.177.4"}},
                                    {"key": "orca.terminal.handle", "value": {"stringValue": "term_cx"}},
                                ]
                            },
                            "scopeLogs": [
                                {
                                    "logRecords": [
                                        {
                                            "timeUnixNano": "1797216000123456000",
                                            "eventName": "event otel/src/events/session_telemetry.rs:1200",
                                            "attributes": [
                                                {"key": "event.name", "value": {"stringValue": "codex.api_request"}},
                                                {"key": "conversation.id", "value": {"stringValue": "conv_cx_1"}},
                                                {"key": "model", "value": {"stringValue": "gpt-6.2-sol"}},
                                                {"key": "input_token_count", "value": {"intValue": "150"}},
                                                {"key": "output_token_count", "value": {"intValue": "40"}},
                                                {"key": "duration_ms", "value": {"intValue": "420"}},
                                                {"key": "attempt", "value": {"intValue": 1}},
                                            ],
                                        },
                                        {
                                            "timeUnixNano": "1797216000223456000",
                                            "eventName": "event otel/src/events/session_telemetry.rs:950",
                                            "body": {"stringValue": "codex.user_prompt"},
                                            "attributes": [
                                                {"key": "conversation.id", "value": {"stringValue": "conv_cx_1"}},
                                            ],
                                        },
                                        {
                                            "timeUnixNano": "1797216000323456000",
                                            "eventName": "codex.sse_event",
                                            "body": {"stringValue": "codex.user_prompt"},
                                        },
                                        {
                                            "timeUnixNano": "1797216000423456000",
                                            "eventName": "event otel/src/events/session_telemetry.rs:42",
                                            "body": {"stringValue": "texto libre sin identificador"},
                                        },
                                    ]
                                }
                            ],
                        }
                    ]
                }
                status, resp = self._post(port, "/v1/logs", json.dumps(codex_payload).encode("utf-8"))
                self.assertEqual(status, 200)
                self.assertEqual(resp, {"partialSuccess": {}})
            finally:
                self._detener_colector(proc)

            lineas = [json.loads(line) for line in self._leer_dias(otel_dir).splitlines()]
            self.assertEqual(len(lineas), 4)

            api_req, user_prompt, sse_ev, sin_nombre = lineas
            self.assertEqual(api_req["nombre"], "codex.api_request")
            uso = genai.uso(api_req)
            self.assertIsNotNone(uso)
            self.assertEqual(uso["agente"], genai.PROVEEDOR_CODEX)
            self.assertEqual(uso["tokens_entrada"], 150)
            self.assertEqual(uso["tokens_salida"], 40)

            self.assertEqual(user_prompt["nombre"], "codex.user_prompt")
            self.assertIsNone(genai.uso(user_prompt))

            self.assertEqual(sse_ev["nombre"], "codex.sse_event")
            self.assertIsNone(sin_nombre["nombre"])

    def test_cuerpo_otlp_vacio_responde_200_sin_escribir_lineas(self):
        with tempfile.TemporaryDirectory() as tmp:
            otel_dir = Path(tmp) / "otel"
            proc, port, _ = self._iniciar_colector(otel_dir)
            try:
                for path, payload in (
                    ("/v1/logs", b"{}"),
                    ("/v1/metrics", b"{}"),
                    ("/v1/traces", b"{}"),
                    ("/v1/logs", b'{"resourceLogs":[]}'),
                    ("/v1/metrics", b'{"resourceMetrics":[]}'),
                    ("/v1/traces", b'{"resourceSpans":[]}'),
                ):
                    status, resp = self._post(port, path, payload)
                    self.assertEqual(status, 200, f"falló {path} con {payload!r}: {resp}")
                    self.assertEqual(resp, {"partialSuccess": {}})
            finally:
                self._detener_colector(proc)

            self.assertEqual(list(otel_dir.glob("*.jsonl")), [])


    def test_metricas_codex_junta_tokens_por_modelo_y_descarta_el_resto(self):
        def attrs(pares):
            return [{"key": k, "value": {"stringValue": v}} for k, v in pares.items()]

        def histograma(nombre, puntos):
            return {"name": nombre, "histogram": {"dataPoints": [
                {"attributes": attrs(a), "sum": v, "count": "1", "timeUnixNano": "1797000000000000000"}
                for a, v in puntos
            ]}}

        def tokens(origen, modelo, cifras):
            return [({"token_type": t, "model": modelo, "session_source": origen}, v) for t, v in cifras.items()]

        cifras = {"input": 200, "cached_input": 20, "cache_write_input": 5, "output": 40,
                  "reasoning_output": 7, "total": 240, "desconocido": 999}
        puntos = tokens("exec", "gpt-6.2-sol", cifras) + tokens(
            "subagent_guardian", "codex-auto-review", {"input": 400, "output": 80})
        payload = {"resourceMetrics": [{
            "resource": {"attributes": attrs({"service.name": "codex_exec", "orca.terminal.handle": "term_cx"})},
            "scopeMetrics": [{"metrics": [
                histograma("codex.turn.token_usage", puntos),
                histograma("codex.turn.v2.token_usage", puntos),
                histograma("codex.sqlite.init.count", [({}, 1)]),
                histograma("codex.turn.e2e_duration_ms", [({"model": "gpt-6.2-sol"}, 900)]),
                histograma("codex.turn.cost_microusd", [({"model": "gpt-6.2-sol"}, 5)]),
                histograma("claude_code.token.usage", [({"type": "input"}, 3), ({"type": "output"}, 4)]),
            ]}],
        }]}

        lineas, _ = _cargar_colector().parsear_otlp("metrics", payload)

        por_nombre = {}
        for linea in lineas:
            por_nombre.setdefault(linea["nombre"], []).append(linea)
        self.assertEqual(
            {n: len(v) for n, v in por_nombre.items()},
            {"codex.turn.token_usage": 2, "codex.turn.e2e_duration_ms": 1,
             "claude_code.token.usage": 2},
        )
        principal, revision = por_nombre["codex.turn.token_usage"]
        self.assertIsNone(principal["valor"])
        self.assertEqual(principal["atributos"], {
            "model": "gpt-6.2-sol", "session_source": "exec",
            "input_token_count": 200, "cached_token_count": 20, "cache_write_token_count": 5,
            "output_token_count": 40, "reasoning_token_count": 7, "total_tokens": 240,
        })
        self.assertEqual(revision["atributos"], {
            "model": "codex-auto-review", "session_source": "subagent_guardian",
            "input_token_count": 400, "output_token_count": 80,
        })
        self.assertEqual([l["valor"] for l in por_nombre["claude_code.token.usage"]], [3, 4])
        uso = genai.uso(principal)
        self.assertEqual(
            (uso["tokens_entrada"], uso["tokens_cache"], uso["tokens_salida"], uso["modelo"], uso["terminal"]),
            (200, 20, 40, "gpt-6.2-sol", "term_cx"),
        )


if __name__ == "__main__":
    unittest.main()
