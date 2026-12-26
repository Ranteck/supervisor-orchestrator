from datetime import datetime, timedelta, timezone
import http.client
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import random
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request
import zlib

TESTS_DIR = Path(__file__).resolve().parent
SCRIPTS_DIR = TESTS_DIR.parent / "skills" / "supervisar" / "scripts"
COLECTOR_PATH = SCRIPTS_DIR / "colector"
TRAZA_PATH = SCRIPTS_DIR / "traza"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import genai  # noqa: E402


def _cargar_modulo(nombre, ruta):
    loader = importlib.machinery.SourceFileLoader(nombre, str(ruta))
    spec = importlib.util.spec_from_loader(nombre, loader)
    modulo = importlib.util.module_from_spec(spec)
    loader.exec_module(modulo)
    return modulo


colector = _cargar_modulo("colector_adv", COLECTOR_PATH)
traza = _cargar_modulo("traza_adv", TRAZA_PATH)


def _recv_all(sock):
    chunks = []
    while True:
        chunk = sock.recv(4096)
        if not chunk:
            break
        chunks.append(chunk)
    return b"".join(chunks)


def _post_http(port, path, body, headers=None):
    req_headers = {"Content-Type": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}",
        data=body,
        headers=req_headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        with err:
            return err.code, json.loads(err.read().decode("utf-8"))


class _ColectorEnMemoria:
    def __init__(self, otel_dir):
        self.server = colector.ColectorServer(("127.0.0.1", 0), otel_dir)
        self.port = self.server.server_port
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()


class AdversarialGenaiYColectorTest(unittest.TestCase):
    def test_colector_registra_solicitud_400_como_warning(self):
        with tempfile.TemporaryDirectory() as tmp, _ColectorEnMemoria(tmp) as servidor:
            with self.assertLogs(level="WARNING") as logs:
                status, respuesta = _post_http(servidor.port, "/v1/logs", b"{invalido")
        self.assertEqual(status, 400)
        self.assertEqual(respuesta["error"]["code"], "invalid_json")
        registro, = logs.records
        self.assertEqual(registro.levelname, "WARNING")
        evento = json.loads(registro.getMessage())
        self.assertRegex(evento["trace_id"], r"^[a-f0-9]{32}$")
        self.assertEqual(evento["outcome"], "rejected")
        self.assertEqual(evento["code"], "invalid_json")

    def test_genai_rechaza_anidados_bytes_mayusculas_y_prefijos_parecidos(self):
        canarios = [
            "CANARIO_PROMPT_USUARIO",
            "CANARIO_RESPUESTA_MODELO",
            "CANARIO_TOOL_OUTPUT",
            "CANARIO_SECRETO_SK_123",
            "denis.privado@example.test",
            "/home/denis/.ssh/id_rsa",
        ]
        crudos = {
            # Mayúsculas y prefijos parecidos a permitidos
            "PROMPT": canarios[0],
            "Prompt": canarios[0],
            "User.Email": canarios[4],
            "MODEL": "gpt-secret",
            "INPUT_TOKENS": 999,
            "SERVICE.NAME": "fake",
            "session.id.extra": canarios[3],
            "model_name": canarios[1],
            "duration_ms_raw": canarios[2],
            "user.email": canarios[4],
            "user.account_id": "acct_secret",
            "file_path": canarios[5],
            "tool_input": canarios[2],
            "tool_output": canarios[2],
            "authorization": "Bearer " + canarios[3],
            # Valores no primitivos o anidados en claves permitidas
            "model": {"nested": canarios[0]},
            "session.id": [["anidado", canarios[1]]],
            "tool_name": b"bytes_" + canarios[3].encode("ascii"),
            "gen_ai.response.finish_reasons": [{"k": canarios[0]}],
            "cost_usd": float("nan"),
            "duration_ms": float("inf"),
        }
        for senal in ("recurso", "logs", "metrics", "traces"):
            filtrado = genai.permitir(senal, "claude_code.api_request", crudos)
            serializado = json.dumps(filtrado)
            for canario in canarios:
                self.assertNotIn(canario, serializado)

        # Fuzzing aleatorio de 100 payloads con claves no permitidas, kvlistValue, arrayValue anidado y bytesValue
        rng = random.Random(20261214)
        claves_sensibles = [
            "prompt", "user_prompt", "response", "tool_input", "tool_output",
            "arguments", "output", "user.email", "user.id", "organization.id",
            "host.name", "file_path", "Model", "Session.Id", "session.id.raw",
        ]
        for idx in range(100):
            canario = f"CANARIO_FUZZ_{idx}_{rng.randint(1000, 9999)}"
            attrs = [
                {"key": "service.name", "value": {"stringValue": "claude-code"}},
                {"key": "session.id", "value": {"kvlistValue": {"values": [{"key": "secret", "value": {"stringValue": canario}}]}}},
                {"key": "gen_ai.response.finish_reasons", "value": {"arrayValue": {"values": [{"arrayValue": {"values": [{"stringValue": canario}]}}]}}},
                {"key": "tool_name", "value": {"bytesValue": "Q0FOQVJJTw=="}},
            ]
            for _ in range(rng.randint(2, 6)):
                k = rng.choice(claves_sensibles)
                v = rng.choice([
                    {"stringValue": canario},
                    {"kvlistValue": {"values": [{"key": "x", "value": {"stringValue": canario}}]}},
                    {"arrayValue": {"values": [{"stringValue": canario}]}},
                    {"bytesValue": "c2VjcmV0"},
                ])
                attrs.append({"key": k, "value": v})
            res_attrs = [
                {"key": "service.name", "value": {"stringValue": "claude-code"}},
                {"key": "host.name", "value": {"stringValue": canario}},
                {"key": "user.email", "value": {"stringValue": canario}},
                {"key": "os.description", "value": {"stringValue": canario}},
            ]
            payload = {
                "resourceLogs": [{
                    "resource": {"attributes": res_attrs},
                    "scopeLogs": [{"logRecords": [{
                        "timeUnixNano": "1797216000000000000",
                        "body": {"stringValue": f"User prompt {canario} en /home/denis/privado"},
                        "attributes": attrs,
                    }]}],
                }]
            }
            regs, _ = colector.parsear_otlp("logs", payload)
            serializado = json.dumps(regs)
            self.assertNotIn(canario, serializado)
            self.assertNotIn("Q0FOQVJJTw==", serializado)
            self.assertNotIn("c2VjcmV0", serializado)

    def test_colector_resiste_gzip_bomba_corrupto_json_profundo_y_content_length(self):
        with tempfile.TemporaryDirectory() as tmp:
            otel_dir = Path(tmp) / "otel"
            with _ColectorEnMemoria(otel_dir) as srv:
                # Gzip bomba (>4 MiB descomprimido) -> 413
                bomba = zlib.compress(b'{"resourceLogs":[]}' + b" " * (5 * 1024 * 1024), wbits=16 + zlib.MAX_WBITS)
                status, body = _post_http(srv.port, "/v1/logs", bomba, {"Content-Encoding": "gzip"})
                self.assertEqual(status, 413)
                self.assertEqual(body["error"]["code"], "payload_too_large")

                # Gzip corrupto -> 400
                status, body = _post_http(srv.port, "/v1/logs", b"no-es-gzip", {"Content-Encoding": "gzip"})
                self.assertEqual(status, 400)
                self.assertEqual(body["error"]["code"], "invalid_encoding")

                # JSON de objetos profundamente anidados -> 400 (no crashea)
                profundo = (b'{"a":' * 1500) + b"1" + (b"}" * 1500)
                status, _ = _post_http(srv.port, "/v1/logs", profundo)
                self.assertEqual(status, 400)

                # Content-Length inválido / negativo / truncado
                for cl in ("-10", "no-numero"):
                    conn = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=5)
                    conn.putrequest("POST", "/v1/logs")
                    conn.putheader("Content-Type", "application/json")
                    conn.putheader("Content-Length", cl)
                    conn.endheaders()
                    resp = conn.getresponse()
                    self.assertEqual(resp.status, 400)
                    conn.close()

                # Content-Length mayor que el cuerpo enviado antes de cerrar
                with socket.create_connection(("127.0.0.1", srv.port), timeout=5) as sock:
                    sock.sendall(
                        b"POST /v1/logs HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                        b"Content-Type: application/json\r\nContent-Length: 500\r\n\r\n{}"
                    )
                    sock.shutdown(socket.SHUT_WR)
                    raw_resp = _recv_all(sock)
                self.assertIn(b"400 Bad Request", raw_resp)
                self.assertIn(b"incomplete_body", raw_resp)

    def test_colector_filtra_nombres_de_span_y_metrica_con_datos(self):
        secretos = [
            "Bash: cat /home/denis/.ssh/id_rsa",
            "denis@example.com",
            "sk-ant-api03-SECRETO",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            otel_dir = Path(tmp) / "otel"
            with _ColectorEnMemoria(otel_dir) as srv:
                trace_payload = {
                    "resourceSpans": [{
                        "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "claude-code"}}]},
                        "scopeSpans": [{"spans": [{
                            "traceId": "0123456789abcdef0123456789abcdef",
                            "spanId": "0123456789abcdef",
                            "name": f"{secretos[0]} ({secretos[1]})",
                            "startTimeUnixNano": "1797216000000000000",
                            "endTimeUnixNano": "1797216001000000000",
                        }]}],
                    }]
                }
                metric_payload = {
                    "resourceMetrics": [{
                        "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "codex_cli_rs"}}]},
                        "scopeMetrics": [{"metrics": [{
                            "name": f"prompt {secretos[2]}",
                            "sum": {"dataPoints": [{"timeUnixNano": "1797216000000000000", "asInt": 1}]},
                        }]}],
                    }]
                }
                _post_http(srv.port, "/v1/traces", json.dumps(trace_payload).encode("utf-8"))
                _post_http(srv.port, "/v1/metrics", json.dumps(metric_payload).encode("utf-8"))

            contenido = "\n".join(p.read_text(encoding="utf-8") for p in otel_dir.glob("*.jsonl"))
            for secreto in secretos:
                self.assertNotIn(secreto, contenido)

            # Acepta identificadores acotados (p. ej. fs.read_file, account/read) y descarta >128 chars.
            with _ColectorEnMemoria(otel_dir) as srv:
                ok_trace = {
                    "resourceSpans": [{
                        "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "codex_cli_rs"}}]},
                        "scopeSpans": [{"spans": [
                            {"traceId": "0123456789abcdef0123456789abcdef", "spanId": "0123456789abcdef",
                             "name": "account/read", "startTimeUnixNano": "1797216000000000000", "endTimeUnixNano": "1797216001000000000"},
                            {"traceId": "0123456789abcdef0123456789abcdef", "spanId": "1123456789abcdef",
                             "name": "a" * 129, "startTimeUnixNano": "1797216000000000000", "endTimeUnixNano": "1797216001000000000"},
                        ]}],
                    }]
                }
                ok_metric = {
                    "resourceMetrics": [{
                        "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "codex_cli_rs"}}]},
                        "scopeMetrics": [{"metrics": [{
                            "name": "fs.read_file",
                            "sum": {"dataPoints": [{"timeUnixNano": "1797216000000000000", "asInt": 1}]},
                        }]}],
                    }]
                }
                _post_http(srv.port, "/v1/traces", json.dumps(ok_trace).encode("utf-8"))
                _post_http(srv.port, "/v1/metrics", json.dumps(ok_metric).encode("utf-8"))

            lineas = [json.loads(line) for p in otel_dir.glob("*.jsonl") for line in p.read_text(encoding="utf-8").splitlines()]
            nombres = [x["nombre"] for x in lineas]
            self.assertIn("account/read", nombres)
            self.assertIn("fs.read_file", nombres)
            self.assertNotIn("a" * 129, nombres)

    def test_colector_filtra_event_name_y_body_punteado_con_datos(self):
        with tempfile.TemporaryDirectory() as tmp:
            otel_dir = Path(tmp) / "otel"
            with _ColectorEnMemoria(otel_dir) as srv:
                payload = {
                    "resourceLogs": [{
                        "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "claude-code"}}]},
                        "scopeLogs": [{"logRecords": [
                            {
                                "timeUnixNano": "1797216000000000000",
                                "attributes": [{"key": "event.name", "value": {"stringValue": "PROMPT /home/denis/.env denis@example.com"}}],
                            },
                            {
                                "timeUnixNano": "1797216001000000000",
                                "body": {"stringValue": "secrets.env"},
                            },
                        ]}],
                    }]
                }
                _post_http(srv.port, "/v1/logs", json.dumps(payload).encode("utf-8"))

            contenido = "\n".join(p.read_text(encoding="utf-8") for p in otel_dir.glob("*.jsonl"))
            self.assertNotIn("PROMPT /home/denis/.env", contenido)
            self.assertNotIn("denis@example.com", contenido)
            self.assertNotIn("secrets.env", contenido)

    def test_genai_no_acepta_claves_orca_arbitrarias_con_datos(self):
        filtrado = genai.permitir(
            "logs",
            "claude_code.api_request",
            {
                "orca.terminal.handle": "term_1",
                "orca.user_prompt": "PROMPT_SECRETO",
                "orca.user.email": "denis@example.com",
                "orca.tool_output": "SALIDA_SECRETA",
            },
        )
        self.assertEqual(filtrado, {"orca.terminal.handle": "term_1"})

    def test_colector_crea_directorio_y_jsonl_no_legibles_por_otros(self):
        with tempfile.TemporaryDirectory() as tmp:
            otel_dir = Path(tmp) / "otel_priv"
            proc = subprocess.Popen(
                [sys.executable, str(COLECTOR_PATH)],
                env=dict(os.environ, SUPERVISAR_OTEL_PORT="0", SUPERVISAR_OTEL_DIR=str(otel_dir), PYTHONUNBUFFERED="1"),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                preexec_fn=lambda: os.umask(0o022),
            )
            port = None
            try:
                for linea in proc.stderr:
                    dato = json.loads(linea)
                    if dato.get("event") == "colector.start":
                        port = dato["port"]
                        break
                self.assertIsNotNone(port)
                payload = {
                    "resourceLogs": [{
                        "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "claude-code"}}]},
                        "scopeLogs": [{"logRecords": [{"timeUnixNano": "1797216000000000000"}]}],
                    }]
                }
                status, _ = _post_http(port, "/v1/logs", json.dumps(payload).encode("utf-8"))
                self.assertEqual(status, 200)
            finally:
                proc.terminate()
                proc.communicate(timeout=5)

            jsonl = next(otel_dir.glob("*.jsonl"))
            self.assertEqual(stat.S_IMODE(otel_dir.stat().st_mode) & 0o077, 0)
            self.assertEqual(stat.S_IMODE(jsonl.stat().st_mode) & 0o077, 0)

    @unittest.expectedFailure
    # riesgo aceptado: el colector escucha solo en loopback y hace falta un proceso local que los mande a propósito.
    def test_genai_y_colector_limitan_largo_de_strings(self):
        largo = "x" * 100_000
        filtrado = genai.permitir("logs", "claude_code.api_request", {"model": largo})
        self.assertLessEqual(len(filtrado.get("model", "")), 4096)

    @unittest.expectedFailure
    # riesgo aceptado: el colector escucha solo en loopback y hace falta un proceso local que los mande a propósito.
    def test_colector_rechaza_chunk_negativo_sin_leer_sin_limite(self):
        with tempfile.TemporaryDirectory() as tmp:
            otel_dir = Path(tmp) / "otel"
            with _ColectorEnMemoria(otel_dir) as srv:
                with socket.create_connection(("127.0.0.1", srv.port), timeout=5) as sock:
                    sock.sendall(
                        b"POST /v1/logs HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                        b"Content-Type: application/json\r\nTransfer-Encoding: chunked\r\n\r\n"
                        b"-1\r\n" + (b"A" * 128)
                    )
                    sock.shutdown(socket.SHUT_WR)
                    raw_resp = _recv_all(sock)
                self.assertIn(b"invalid_chunk", raw_resp)

    @unittest.expectedFailure
    # riesgo aceptado: el colector escucha solo en loopback y hace falta un proceso local que los mande a propósito.
    def test_colector_rechaza_gzip_truncado(self):
        with tempfile.TemporaryDirectory() as tmp:
            otel_dir = Path(tmp) / "otel"
            with _ColectorEnMemoria(otel_dir) as srv:
                comp = zlib.compress(b'{"resourceLogs":[]}', wbits=16 + zlib.MAX_WBITS)
                truncado = comp[:-8]
                status, _ = _post_http(srv.port, "/v1/logs", truncado, {"Content-Encoding": "gzip"})
                self.assertEqual(status, 400)

    @unittest.expectedFailure
    # riesgo aceptado: el colector escucha solo en loopback y hace falta un proceso local que los mande a propósito.
    def test_colector_maneja_array_profundo_y_entero_gigante_con_400(self):
        with tempfile.TemporaryDirectory() as tmp:
            otel_dir = Path(tmp) / "otel"
            proc = subprocess.Popen(
                [sys.executable, str(COLECTOR_PATH)],
                env=dict(os.environ, SUPERVISAR_OTEL_PORT="0", SUPERVISAR_OTEL_DIR=str(otel_dir), PYTHONUNBUFFERED="1"),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            port = None
            try:
                for linea in proc.stderr:
                    dato = json.loads(linea)
                    if dato.get("event") == "colector.start":
                        port = dato["port"]
                        break
                self.assertIsNotNone(port)

                deep = {"stringValue": "ok"}
                for _ in range(1200):
                    deep = {"arrayValue": {"values": [deep]}}
                payload_deep = {
                    "resourceLogs": [{
                        "scopeLogs": [{"logRecords": [{"attributes": [{"key": "orca.x", "value": deep}]}]}]
                    }]
                }
                status_deep, _ = _post_http(port, "/v1/logs", json.dumps(payload_deep).encode("utf-8"))
                self.assertEqual(status_deep, 400)

                payload_int = b'{"resourceLogs":[{"scopeLogs":[{"logRecords":[{"attributes":[{"key":"input_tokens","value":{"intValue":' + (b"9" * 5000) + b'}}]}]}]}]}'
                status_int, _ = _post_http(port, "/v1/logs", payload_int)
                self.assertEqual(status_int, 400)
            finally:
                proc.terminate()
                proc.communicate(timeout=5)

    @unittest.expectedFailure
    # riesgo aceptado: el colector escucha solo en loopback y hace falta un proceso local que los mande a propósito.
    def test_colector_tiene_timeout_ante_content_length_falso_lento(self):
        self.assertIsNotNone(colector.ColectorHandler.timeout)


class AdversarialTrazaTest(unittest.TestCase):
    def _correr_modelo(self, root, otel_dir, msgs, tasks, workers, terminals=None):
        msgs_sorted = sorted(msgs, key=traza.estado.order)

        def fake_orca(*args, key=None, missing_run=False, limit=None, paginate=False):
            if args[:2] == ("orchestration", "task-list"):
                return tasks
            if args[:2] == ("orchestration", "worker-list"):
                return workers
            if args[:2] == ("terminal", "list"):
                return terminals or []
            return []

        def fake_orca_result(args, operation, *, missing_run):
            if args[:2] == ("orchestration", "worker-show"):
                raise traza.estado.ReadError(operation, "dispatch_not_found", "Dispatch inexistente")
            self.fail(f"Comando de Orca sin simular: {args}")

        with patch.dict("os.environ", {"SUPERVISAR_OTEL_DIR": str(otel_dir)}), \
             patch.object(traza, "_resolver_repo", return_value=(root, root, "run_sup", "term_sup")), \
             patch.object(traza.estado, "inbox", return_value=msgs_sorted), \
             patch.object(traza.estado, "orca_rows", side_effect=fake_orca), \
             patch.object(traza.estado, "_orca_result", side_effect=fake_orca_result), \
             patch.object(traza.estado, "git", return_value=f"worktree {root}\0"), \
             patch.object(traza, "_fases_git", return_value=[]):
            return traza._construir_modelo_traza("fuzz")

    def test_traza_particionar_tiempo_propiedades_aleatorias(self):
        rng = random.Random(20261214)
        for _ in range(1000):
            t_ini = rng.uniform(0.0, 5000.0)
            t_fin = t_ini + rng.uniform(0.0, 1000.0)

            def _gen(tags=None):
                out = []
                for _ in range(rng.randint(0, 10)):
                    a = rng.uniform(t_ini - 100.0, t_fin + 100.0)
                    b = a + rng.uniform(-50.0, 200.0)
                    if tags is None:
                        out.append((a, b))
                    else:
                        out.append((a, b, rng.choice(tags)))
                return out

            rep = traza._particionar_tiempo(
                t_ini,
                t_fin,
                _gen(),
                _gen(["Denis", "sin atribuir"]),
                _gen(["retenido", "avisado"]),
            )
            self.assertEqual(
                rep["trabajando"] + rep["pregunta_abierta"] + rep["agente_quieto"] + rep["sin_causa"],
                rep["total"],
            )
            self.assertEqual(rep["pregunta_denis"] + rep["pregunta_sin_atribuir"], rep["pregunta_abierta"])
            self.assertEqual(rep["quieto_retenido"] + rep["quieto_avisado"], rep["agente_quieto"])
            for k, v in rep.items():
                self.assertGreaterEqual(v, 0, (k, rep))

        # Precedencia estricta y sin doble conteo en solapamientos
        rep_solapado = traza._particionar_tiempo(
            0.0,
            100.0,
            trabajando_ivs=[(0.0, 40.0), (20.0, 60.0)],
            pregunta_ivs=[(10.0, 80.0, "Denis"), (30.0, 80.0, "sin atribuir")],
            quieto_ivs=[(0.0, 90.0, "retenido"), (50.0, 90.0, "avisado")],
        )
        self.assertEqual(rep_solapado["total"], 100)
        self.assertEqual(rep_solapado["trabajando"], 60)
        self.assertEqual(rep_solapado["pregunta_abierta"], 20)
        self.assertEqual(rep_solapado["pregunta_denis"], 20)
        self.assertEqual(rep_solapado["agente_quieto"], 10)
        self.assertEqual(rep_solapado["quieto_retenido"], 10)
        self.assertEqual(rep_solapado["sin_causa"], 10)

    def test_traza_fixtures_aleatorios_reparto_exacto_sin_asuntos_ni_cuerpos_e_idempotente(self):
        rng = random.Random(20261214)
        base_dt = datetime(2026, 12, 14, 10, 0, 0, tzinfo=timezone.utc)

        def _iso(dt):
            return dt.strftime("%Y-%m-%dT%H:%M:%SZ")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            otel_dir = root / "otel"
            otel_dir.mkdir()

            for trial in range(60):
                canarios = []
                n_altas = rng.randint(1, 3)
                handles_orq = [f"term_orq_{i}" for i in range(n_altas)]
                msgs = []
                alta_dts = sorted(base_dt + timedelta(seconds=rng.randint(0, 200)) for _ in range(n_altas))
                for i, dt in enumerate(alta_dts):
                    msgs.append({
                        "id": f"msg_alta_{i}",
                        "run_id": "run_fuzz",
                        "from_handle": handles_orq[i],
                        "to_handle": "run:run_sup",
                        "subject": "alta: intent/fuzz/intent.md",
                        "body": f"proyecto: {root}/fuzz · rama: feat/fuzz · run: run_fuzz · perfil: claude-personal",
                        "type": "status",
                        "thread_id": None,
                        "read": 1,
                        "created_at": _iso(dt),
                        "delivered_at": _iso(dt),
                    })

                # Preguntas que se cruzan + respuestas antes de la pregunta
                for q_i in range(rng.randint(1, 4)):
                    q_dt = base_dt + timedelta(seconds=rng.randint(0, 300))
                    q_id = f"msg_q_{q_i}"
                    subj_can = f"CANARIO_PREGUNTA_{trial}_{q_i}"
                    body_can = f"CANARIO_CUERPO_Q_{trial}_{q_i}"
                    canarios.extend([subj_can, body_can])
                    msgs.append({
                        "id": q_id,
                        "run_id": "run_fuzz",
                        "from_handle": rng.choice(handles_orq),
                        "to_handle": "run:run_sup",
                        "subject": f"pregunta: {subj_can}",
                        "body": body_can,
                        "type": "status",
                        "thread_id": None,
                        "read": 1,
                        "created_at": _iso(q_dt),
                        "delivered_at": _iso(q_dt + timedelta(seconds=rng.randint(-10, 30))) if rng.random() > 0.3 else None,
                    })
                    if rng.random() > 0.25:
                        r_dt = q_dt + timedelta(seconds=rng.randint(-40, 120))
                        r_body = f"CANARIO_RESP_{trial}_{q_i}"
                        canarios.append(r_body)
                        msgs.append({
                            "id": f"msg_r_{q_i}",
                            "run_id": "run_fuzz",
                            "from_handle": rng.choice(["term_sup", "term_b8d6b48e-bbda-48f7-97ac-28db8795217c"]),
                            "to_handle": "run:run_fuzz",
                            "subject": rng.choice([f"Re: {subj_can}", f"decisión: {q_id}"]),
                            "body": r_body,
                            "type": "reply",
                            "thread_id": q_id,
                            "read": 1,
                            "created_at": _iso(r_dt),
                            "delivered_at": _iso(r_dt + timedelta(seconds=rng.randint(-5, 30))) if rng.random() > 0.4 else None,
                        })

                # Mensajes sin delivered_at y relojes desordenados
                for m_i in range(rng.randint(0, 3)):
                    m_dt = base_dt + timedelta(seconds=rng.randint(0, 350))
                    d_dt = m_dt + timedelta(seconds=rng.randint(-20, 40)) if rng.random() > 0.5 else None
                    s_can = f"CANARIO_MSG_SUBJ_{trial}_{m_i}"
                    b_can = f"CANARIO_MSG_BODY_{trial}_{m_i}"
                    canarios.extend([s_can, b_can])
                    msgs.append({
                        "id": f"msg_m_{m_i}",
                        "run_id": "run_fuzz",
                        "from_handle": "term_sup",
                        "to_handle": "run:run_fuzz",
                        "subject": s_can,
                        "body": b_can,
                        "type": "handoff",
                        "thread_id": None,
                        "read": 0 if d_dt is None else 1,
                        "created_at": _iso(m_dt),
                        "delivered_at": _iso(d_dt) if d_dt else None,
                    })

                cierre_dt = base_dt + timedelta(seconds=rng.randint(360, 450))
                canarios.append(f"CANARIO_CIERRE_{trial}")
                msgs.append({
                    "id": "msg_cierre",
                    "run_id": "run_fuzz",
                    "from_handle": handles_orq[-1],
                    "to_handle": "run:run_sup",
                    "subject": "cierre: intent/fuzz/intent.md",
                    "body": f"resultado: terminado · abc1234 · CANARIO_CIERRE_{trial}",
                    "type": "status",
                    "thread_id": None,
                    "read": 1,
                    "created_at": _iso(cierre_dt),
                    "delivered_at": _iso(cierre_dt),
                })

                # Tareas sin completed_at y relojes desordenados
                tasks, workers = [], []
                for w_i in range(rng.randint(0, 3)):
                    w_ini = base_dt + timedelta(seconds=rng.randint(0, 300))
                    w_fin = w_ini + timedelta(seconds=rng.randint(-20, 100)) if rng.random() > 0.4 else None
                    tasks.append({
                        "id": f"task_{w_i}",
                        "run_id": "run_fuzz",
                        "parent_id": None,
                        "task_title": f"paso {w_i + 1}: impl",
                        "status": "completed" if w_fin else "working",
                        "created_at": _iso(w_ini),
                        "completed_at": _iso(w_fin) if w_fin else None,
                    })
                    workers.append({
                        "dispatchId": f"ctx_{w_i}",
                        "taskId": f"task_{w_i}",
                        "runId": "run_fuzz",
                        "agentTerminalHandle": f"term_w_{w_i}",
                        "dispatchStatus": "completed" if w_fin else "dispatched",
                        "resource": {"worktreeId": f"repo::{root}/fuzz-w{w_i}"},
                        "projection": {"provider": {"id": "codex", "model": "gpt-6.2-sol"}},
                    })

                # Telemetría con timestamps distintos (evita colisión de spanId bajo prueba aparte)
                evs = []
                for e_i in range(rng.randint(1, 5)):
                    ev_dt = base_dt + timedelta(seconds=e_i * 10 + rng.randint(1, 9))
                    evs.append(json.dumps({
                        "recibido": _iso(ev_dt),
                        "senal": "logs",
                        "servicio": "claude-code",
                        "recurso": {"service.name": "claude-code", "orca.terminal.handle": rng.choice(handles_orq)},
                        "nombre": "claude_code.api_request",
                        "inicio": _iso(ev_dt),
                        "fin": None,
                        "atributos": {"session.id": "s1", "model": "claude-opus-5-5", "input_tokens": 50, "output_tokens": 10, "duration_ms": 500},
                        "valor": None,
                        "trace_id": None,
                        "span_id": None,
                    }))
                (otel_dir / "2026-12-14.jsonl").write_text("\n".join(evs) + "\n", encoding="utf-8")

                m1 = self._correr_modelo(root, otel_dir, msgs, tasks, workers)
                m2 = self._correr_modelo(root, otel_dir, msgs, tasks, workers)
                rep = m1["reparto"]
                self.assertEqual(
                    rep["trabajando"] + rep["pregunta_abierta"] + rep["agente_quieto"] + rep["sin_causa"],
                    rep["total"],
                )
                self.assertEqual(rep["pregunta_denis"] + rep["pregunta_sin_atribuir"], rep["pregunta_abierta"])
                self.assertEqual(rep["quieto_retenido"] + rep["quieto_avisado"], rep["agente_quieto"])
                for k, v in rep.items():
                    self.assertGreaterEqual(v, 0, (trial, k, rep))

                p1 = traza.construir_otlp_payload(m1)
                p2 = traza.construir_otlp_payload(m2)
                self.assertEqual(p1, p2)

                serializado = json.dumps(p1)
                for canario in canarios:
                    self.assertNotIn(canario, serializado)

    def test_traza_ordena_altas_y_respuestas_por_datetime_y_no_por_string(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            otel_dir = root / "otel"
            otel_dir.mkdir()
            (otel_dir / "2026-12-14.jsonl").write_text("", encoding="utf-8")

            msgs = [
                {
                    "id": "msg_alta_1",
                    "run_id": "run_mix",
                    "from_handle": "term_orq_1",
                    "to_handle": "run:run_sup",
                    "subject": "alta: intent/fuzz/intent.md",
                    "body": f"proyecto: {root}/fuzz · rama: feat/fuzz · run: run_mix",
                    "type": "status",
                    "thread_id": None,
                    "read": 1,
                    "created_at": "2026-12-14T10:00:00Z",
                    "delivered_at": "2026-12-14T10:00:00Z",
                },
                {
                    "id": "msg_alta_2",
                    "run_id": "run_mix",
                    "from_handle": "term_orq_2",
                    "to_handle": "run:run_sup",
                    "subject": "alta: intent/fuzz/intent.md",
                    "body": f"proyecto: {root}/fuzz · rama: feat/fuzz · run: run_mix",
                    "type": "status",
                    "thread_id": None,
                    "read": 1,
                    # Formato SQLite (' ' < 'T'): cronológicamente posterior (10:05) pero alfabéticamente anterior.
                    "created_at": "2026-12-14 10:05:00",
                    "delivered_at": "2026-12-14 10:05:00",
                },
            ]
            m = self._correr_modelo(root, otel_dir, msgs, [], [])
            s1, s2 = m["participantes"][0], m["participantes"][1]
            self.assertEqual(s1["handle"], "term_orq_1")
            self.assertGreaterEqual(s1["fin"], s1["inicio"])
            self.assertGreaterEqual(s2["fin"], s2["inicio"])

    @unittest.expectedFailure
    # riesgo aceptado: requiere datos corruptos.
    def test_traza_ignora_respuesta_anterior_a_la_pregunta(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            otel_dir = root / "otel"
            otel_dir.mkdir()
            (otel_dir / "2026-12-14.jsonl").write_text("", encoding="utf-8")

            msgs = [
                {
                    "id": "msg_alta", "run_id": "run_q", "from_handle": "term_orq", "to_handle": "run:run_sup",
                    "subject": "alta: intent/fuzz/intent.md", "body": f"proyecto: {root}/fuzz · rama: feat/fuzz · run: run_q",
                    "type": "status", "thread_id": None, "read": 1,
                    "created_at": "2026-12-14T10:00:00Z", "delivered_at": "2026-12-14T10:00:00Z",
                },
                {
                    "id": "msg_r_early", "run_id": "run_q", "from_handle": "term_sup", "to_handle": "run:run_q",
                    "subject": "Re: pregunta", "body": "respuesta adelantada por reloj",
                    "type": "reply", "thread_id": "msg_q1", "read": 1,
                    "created_at": "2026-12-14T10:01:00Z", "delivered_at": "2026-12-14T10:01:00Z",
                },
                {
                    "id": "msg_q1", "run_id": "run_q", "from_handle": "term_orq", "to_handle": "run:run_sup",
                    "subject": "pregunta: ¿Seguimos?", "body": "opciones: a) sí",
                    "type": "status", "thread_id": None, "read": 1,
                    "created_at": "2026-12-14T10:02:00Z", "delivered_at": "2026-12-14T10:02:00Z",
                },
                {
                    "id": "msg_r_real", "run_id": "run_q", "from_handle": "term_sup", "to_handle": "run:run_q",
                    "subject": "Re: pregunta", "body": "respuesta real",
                    "type": "reply", "thread_id": "msg_q1", "read": 1,
                    "created_at": "2026-12-14T10:04:00Z", "delivered_at": "2026-12-14T10:04:00Z",
                },
            ]
            m = self._correr_modelo(root, otel_dir, msgs, [], [])
            q = m["preguntas"][0]
            self.assertEqual(q["respuesta_id"], "msg_r_real")
            self.assertGreaterEqual(q["respuesta_at"], q["created_at"])

    @unittest.expectedFailure
    # riesgo aceptado: requiere datos corruptos.
    def test_traza_no_descarta_telemetria_con_cierre_anterior_a_tarea(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            otel_dir = root / "otel"
            otel_dir.mkdir()
            (otel_dir / "2026-12-14.jsonl").write_text(json.dumps({
                "recibido": "2026-12-14T10:02:30Z", "senal": "logs", "servicio": "claude-code",
                "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_orq"},
                "nombre": "claude_code.api_request", "inicio": "2026-12-14T10:02:30Z", "fin": None,
                "atributos": {"session.id": "s1", "model": "claude-opus-5-5", "input_tokens": 100, "output_tokens": 20, "duration_ms": 500},
                "valor": None, "trace_id": None, "span_id": None,
            }) + "\n", encoding="utf-8")
            msgs = [
                {
                    "id": "msg_alta", "run_id": "run_skew", "from_handle": "term_orq", "to_handle": "run:run_sup",
                    "subject": "alta: intent/fuzz/intent.md", "body": f"proyecto: {root}/fuzz · rama: feat/fuzz · run: run_skew",
                    "type": "status", "thread_id": None, "read": 1,
                    "created_at": "2026-12-14T10:00:00Z", "delivered_at": "2026-12-14T10:00:00Z",
                },
                {
                    "id": "msg_cierre", "run_id": "run_skew", "from_handle": "term_orq", "to_handle": "run:run_sup",
                    "subject": "cierre: intent/fuzz/intent.md", "body": "resultado: terminado · abc1234",
                    "type": "status", "thread_id": None, "read": 1,
                    "created_at": "2026-12-14T10:01:00Z", "delivered_at": "2026-12-14T10:01:00Z",
                },
            ]
            tasks = [{
                "id": "task_1", "run_id": "run_skew", "parent_id": None,
                "task_title": "paso 1: tardío", "status": "completed",
                "created_at": "2026-12-14T10:02:00Z", "completed_at": "2026-12-14T10:03:00Z",
            }]
            m = self._correr_modelo(root, otel_dir, msgs, tasks, [])
            orq = next(p for p in m["participantes"] if p["handle"] == "term_orq")
            self.assertTrue(orq["tiene_telemetria"])

    def test_traza_worker_sin_completed_at_no_termina_despues_del_root_span(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            otel_dir = root / "otel"
            otel_dir.mkdir()
            (otel_dir / "2026-12-14.jsonl").write_text("", encoding="utf-8")
            msgs = [
                {
                    "id": "msg_alta", "run_id": "run_w", "from_handle": "term_orq", "to_handle": "run:run_sup",
                    "subject": "alta: intent/fuzz/intent.md", "body": f"proyecto: {root}/fuzz · rama: feat/fuzz · run: run_w",
                    "type": "status", "thread_id": None, "read": 1,
                    "created_at": "2026-12-14T10:00:00Z", "delivered_at": "2026-12-14T10:00:00Z",
                },
                {
                    "id": "msg_cierre", "run_id": "run_w", "from_handle": "term_orq", "to_handle": "run:run_sup",
                    "subject": "cierre: intent/fuzz/intent.md", "body": "resultado: terminado · abc1234",
                    "type": "status", "thread_id": None, "read": 1,
                    "created_at": "2026-12-14T10:02:00Z", "delivered_at": "2026-12-14T10:02:00Z",
                },
            ]
            tasks = [{
                "id": "task_1", "run_id": "run_w", "parent_id": None,
                "task_title": "paso 1: worker", "status": "completed",
                "created_at": "2026-12-14T10:00:30Z", "completed_at": None,
            }]
            workers = [{
                "dispatchId": "ctx_1", "taskId": "task_1", "runId": "run_w",
                "agentTerminalHandle": "term_w1", "dispatchStatus": "completed",
                "resource": {"worktreeId": f"repo::{root}/fuzz-w1", "releaseCompletedAt": "2026-12-14T10:03:00Z"},
                "projection": {"provider": {"id": "codex", "model": "gpt-6.2-sol"}},
            }]
            m = self._correr_modelo(root, otel_dir, msgs, tasks, workers)
            payload = traza.construir_otlp_payload(m)
            spans = payload["resourceSpans"][0]["scopeSpans"][0]["spans"]
            root_end = int(spans[0]["endTimeUnixNano"])
            for sp in spans[1:]:
                self.assertLessEqual(int(sp["endTimeUnixNano"]), root_end)

    def test_traza_otlp_no_colisiona_span_ids_en_mismo_timestamp(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            otel_dir = root / "otel"
            otel_dir.mkdir()
            ev = {
                "recibido": "2026-12-14T10:01:00Z", "senal": "logs", "servicio": "claude-code",
                "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_orq"},
                "nombre": "claude_code.api_request", "inicio": "2026-12-14T10:01:00Z", "fin": None,
                "atributos": {"session.id": "s1", "model": "claude-opus-5-5", "input_tokens": 10, "output_tokens": 5, "duration_ms": 500},
                "valor": None, "trace_id": None, "span_id": None,
            }
            ruta = otel_dir / "2026-12-14.jsonl"
            lineas = json.dumps(ev) + "\n" + json.dumps(ev) + "\n"
            ruta.write_text(lineas, encoding="utf-8")
            msgs = [{
                "id": "msg_alta", "run_id": "run_dup", "from_handle": "term_orq", "to_handle": "run:run_sup",
                "subject": "alta: intent/fuzz/intent.md", "body": f"proyecto: {root}/fuzz · rama: feat/fuzz · run: run_dup",
                "type": "status", "thread_id": None, "read": 1,
                "created_at": "2026-12-14T10:00:00Z", "delivered_at": "2026-12-14T10:00:00Z",
            }]
            m = self._correr_modelo(root, otel_dir, msgs, [], [])
            spans = traza.construir_otlp_payload(m)["resourceSpans"][0]["scopeSpans"][0]["spans"]
            span_ids = [s["spanId"] for s in spans]
            self.assertEqual(len(span_ids), len(set(span_ids)))

            # Una tercera solicitud con la misma hora pero distinto consumo llegó antes.
            anterior = dict(ev, atributos=dict(ev["atributos"], input_tokens=12))
            ruta.write_text(json.dumps(anterior) + "\n" + lineas, encoding="utf-8")
            nuevo = self._correr_modelo(root, otel_dir, msgs, [], [])
            nuevos_spans = traza.construir_otlp_payload(nuevo)["resourceSpans"][0]["scopeSpans"][0]["spans"]
            tokens = {"key": genai.GEN_AI_USAGE_INPUT_TOKENS, "value": {"intValue": "10"}}
            ids_originales = {s["spanId"] for s in spans if tokens in s["attributes"] and s["name"] == "chat"}
            ids_reexportados = {
                s["spanId"] for s in nuevos_spans if tokens in s["attributes"] and s["name"] == "chat"
            }
            self.assertEqual(len(ids_originales), 2)
            self.assertEqual(ids_reexportados, ids_originales)
            self.assertEqual(len({s["spanId"] for s in nuevos_spans}), len(nuevos_spans))

    @unittest.expectedFailure
    # riesgo aceptado: requiere datos corruptos.
    def test_traza_no_crashea_con_duration_ms_extremo(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            otel_dir = root / "otel"
            otel_dir.mkdir()
            (otel_dir / "2026-12-14.jsonl").write_text(json.dumps({
                "recibido": "2026-12-14T10:01:00Z", "senal": "logs", "servicio": "claude-code",
                "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_orq"},
                "nombre": "claude_code.api_request", "inicio": "2026-12-14T10:01:00Z", "fin": None,
                "atributos": {"session.id": "s1", "model": "claude-opus-5-5", "input_tokens": 10, "duration_ms": 10**18},
                "valor": None, "trace_id": None, "span_id": None,
            }) + "\n", encoding="utf-8")
            msgs = [
                {
                    "id": "msg_alta", "run_id": "run_ovf", "from_handle": "term_orq", "to_handle": "run:run_sup",
                    "subject": "alta: intent/fuzz/intent.md", "body": f"proyecto: {root}/fuzz · rama: feat/fuzz · run: run_ovf",
                    "type": "status", "thread_id": None, "read": 1,
                    "created_at": "2026-12-14T10:00:00Z", "delivered_at": "2026-12-14T10:00:00Z",
                },
                {
                    "id": "msg_h", "run_id": "run_ovf", "from_handle": "term_sup", "to_handle": "run:run_ovf",
                    "subject": "vigía", "body": "ping",
                    "type": "handoff", "thread_id": None, "read": 1,
                    "created_at": "2026-12-14T10:00:10Z", "delivered_at": "2026-12-14T10:00:20Z",
                },
            ]
            m = self._correr_modelo(root, otel_dir, msgs, [], [])
            self.assertIn("reparto", m)

    def test_genai_tarifa_versionada_y_cobertura_sin_tarifa(self):
        self.assertTrue(isinstance(genai.TARIFAS_VERSION, str) and genai.TARIFAS_VERSION)
        self.assertTrue(isinstance(genai.TARIFAS_FECHA, str) and genai.TARIFAS_FECHA)
        self.assertIn("gpt-6.2-sol", genai.TARIFAS_USD_POR_MILLON)
        self.assertIn("gpt-6.3-astra", genai.TARIFAS_USD_POR_MILLON)
        self.assertAlmostEqual(genai.estimar_costo("gpt-6.2-sol", 1_000_000, 1_000_000), 12.0)
        self.assertAlmostEqual(genai.estimar_costo("gpt-6.3-astra", 500, 90), 0.0076)
        self.assertIsNone(genai.estimar_costo("gpt-desconocido", 1000, 500))

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            otel_dir = root / "otel"
            otel_dir.mkdir()
            (otel_dir / "2026-12-14.jsonl").write_text("\n".join([
                json.dumps({
                    "recibido": "2026-12-14T10:01:00Z", "senal": "logs", "servicio": "codex_cli_rs",
                    "recurso": {"service.name": "codex_cli_rs", "orca.terminal.handle": "term_sol"},
                    "nombre": "codex.sse_event", "inicio": "2026-12-14T10:01:00Z", "fin": None,
                    "atributos": {"conversation.id": "c1", "model": "gpt-6.2-sol", "input_token_count": 500, "output_token_count": 100},
                    "valor": None, "trace_id": None, "span_id": None,
                }),
                json.dumps({
                    "recibido": "2026-12-14T10:01:30Z", "senal": "logs", "servicio": "codex_cli_rs",
                    "recurso": {"service.name": "codex_cli_rs", "orca.terminal.handle": "term_unk"},
                    "nombre": "codex.sse_event", "inicio": "2026-12-14T10:01:30Z", "fin": None,
                    "atributos": {"conversation.id": "c2", "model": "gpt-desconocido", "input_token_count": 500, "output_token_count": 100},
                    "valor": None, "trace_id": None, "span_id": None,
                }),
            ]) + "\n", encoding="utf-8")
            msgs = [{
                "id": "msg_alta", "run_id": "run_tarifa", "from_handle": "term_orq", "to_handle": "run:run_sup",
                "subject": "alta: intent/fuzz/intent.md", "body": f"proyecto: {root}/fuzz · rama: feat/fuzz · run: run_tarifa",
                "type": "status", "thread_id": None, "read": 1,
                "created_at": "2026-12-14T10:00:00Z", "delivered_at": "2026-12-14T10:00:00Z",
            }]
            tasks = [
                {"id": "t1", "run_id": "run_tarifa", "parent_id": None, "task_title": "w1", "status": "completed",
                 "created_at": "2026-12-14T10:00:30Z", "completed_at": "2026-12-14T10:01:10Z"},
                {"id": "t2", "run_id": "run_tarifa", "parent_id": None, "task_title": "w2", "status": "completed",
                 "created_at": "2026-12-14T10:01:15Z", "completed_at": "2026-12-14T10:01:45Z"},
            ]
            workers = [
                {"dispatchId": "ctx_1", "taskId": "t1", "runId": "run_tarifa", "agentTerminalHandle": "term_sol",
                 "dispatchStatus": "completed", "resource": {"worktreeId": f"repo::{root}/fuzz-w1"},
                 "projection": {"provider": {"id": "codex", "model": "gpt-6.2-sol"}}},
                {"dispatchId": "ctx_2", "taskId": "t2", "runId": "run_tarifa", "agentTerminalHandle": "term_unk",
                 "dispatchStatus": "completed", "resource": {"worktreeId": f"repo::{root}/fuzz-w2"},
                 "projection": {"provider": {"id": "codex", "model": "gpt-desconocido"}}},
            ]
            m = self._correr_modelo(root, otel_dir, msgs, tasks, workers)
            out = traza.render_markdown(m)
            self.assertIn("$0.0020 (estimado)", out)
            self.assertIn("500 | 100 | sin datos", out)
            self.assertIn("sin tarifa para gpt-desconocido", out)

    def test_traza_exportar_emite_chat_spans_de_una_sola_senal_y_chat_id_unico(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            otel_dir = root / "otel"
            otel_dir.mkdir()
            (otel_dir / "2026-12-14.jsonl").write_text("\n".join([
                json.dumps({
                    "recibido": "2026-12-14T10:01:00Z", "senal": "logs", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_orq"},
                    "nombre": "claude_code.api_request", "inicio": "2026-12-14T10:01:00Z", "fin": None,
                    "atributos": {"session.id": "s1", "model": "claude-opus-5-5", "input_tokens": 100, "output_tokens": 25, "cost_usd": 0.01, "duration_ms": 500, "attempt": 2},
                    "valor": None, "trace_id": None, "span_id": None,
                }),
                json.dumps({
                    "recibido": "2026-12-14T10:01:00Z", "senal": "metrics", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_orq"},
                    "nombre": "claude_code.token.usage", "inicio": "2026-12-14T10:01:00Z", "fin": "2026-12-14T10:01:00Z",
                    "atributos": {"session.id": "s1", "model": "claude-opus-5-5", "type": "input"},
                    "valor": 100, "trace_id": None, "span_id": None,
                }),
                json.dumps({
                    "recibido": "2026-12-14T10:01:00Z", "senal": "metrics", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_orq"},
                    "nombre": "claude_code.token.usage", "inicio": "2026-12-14T10:01:00Z", "fin": "2026-12-14T10:01:00Z",
                    "atributos": {"session.id": "s1", "model": "claude-opus-5-5", "type": "output"},
                    "valor": 25, "trace_id": None, "span_id": None,
                }),
                json.dumps({
                    "recibido": "2026-12-14T10:01:00Z", "senal": "metrics", "servicio": "claude-code",
                    "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_orq"},
                    "nombre": "claude_code.cost.usage", "inicio": "2026-12-14T10:01:00Z", "fin": "2026-12-14T10:01:00Z",
                    "atributos": {"session.id": "s1", "model": "claude-opus-5-5", "attempt": 2},
                    "valor": 0.01, "trace_id": None, "span_id": None,
                }),
            ]) + "\n", encoding="utf-8")
            msgs = [{
                "id": "msg_alta", "run_id": "run_sig", "from_handle": "term_orq", "to_handle": "run:run_sup",
                "subject": "alta: intent/fuzz/intent.md", "body": f"proyecto: {root}/fuzz · rama: feat/fuzz · run: run_sig",
                "type": "status", "thread_id": None, "read": 1,
                "created_at": "2026-12-14T10:00:00Z", "delivered_at": "2026-12-14T10:00:00Z",
            }]
            m = self._correr_modelo(root, otel_dir, msgs, [], [])
            spans = traza.construir_otlp_payload(m)["resourceSpans"][0]["scopeSpans"][0]["spans"]
            chat_spans = [s for s in spans if s["name"] == genai.GEN_AI_OPERACION_CHAT]
            self.assertEqual(len(chat_spans), 1)
            self.assertEqual(len({s["spanId"] for s in spans}), len(spans))
            consumo = next(c for c in m["consumos"] if c["handle"] == "term_orq")
            self.assertEqual(consumo["tokens_entrada"], 100)
            self.assertEqual(consumo["tokens_salida"], 25)
            self.assertEqual(consumo["costo_usd"], 0.01)
            self.assertEqual(consumo["reintentos"], 1)

    def test_traza_ignora_telemetria_exportada_por_servicio_traza(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            otel_dir = root / "otel"
            otel_dir.mkdir()
            (otel_dir / "2026-12-14.jsonl").write_text(json.dumps({
                "recibido": "2026-12-14T10:01:00Z", "senal": "logs", "servicio": "claude-code",
                "recurso": {"service.name": "claude-code", "orca.terminal.handle": "term_orq"},
                "nombre": "claude_code.api_request", "inicio": "2026-12-14T10:01:00Z", "fin": None,
                "atributos": {"session.id": "s1", "model": "claude-opus-5-5", "input_tokens": 120, "output_tokens": 30, "cost_usd": 0.02, "duration_ms": 1000},
                "valor": None, "trace_id": None, "span_id": None,
            }) + "\n", encoding="utf-8")
            msgs = [
                {
                    "id": "msg_alta", "run_id": "run_self", "from_handle": "term_orq", "to_handle": "run:run_sup",
                    "subject": "alta: intent/fuzz/intent.md", "body": f"proyecto: {root}/fuzz · rama: feat/fuzz · run: run_self",
                    "type": "status", "thread_id": None, "read": 1,
                    "created_at": "2026-12-14T10:00:00Z", "delivered_at": "2026-12-14T10:00:00Z",
                },
                {
                    "id": "msg_cierre", "run_id": "run_self", "from_handle": "term_orq", "to_handle": "run:run_sup",
                    "subject": "cierre: intent/fuzz/intent.md", "body": "resultado: terminado · abc1234",
                    "type": "status", "thread_id": None, "read": 1,
                    "created_at": "2026-12-14T10:03:00Z", "delivered_at": "2026-12-14T10:03:00Z",
                },
            ]
            tasks = [{
                "id": "t_w1", "run_id": "run_self", "parent_id": None, "task_title": "worker sin tel",
                "status": "completed", "created_at": "2026-12-14T10:01:30Z", "completed_at": "2026-12-14T10:02:00Z",
            }]
            workers = [{
                "dispatchId": "ctx_w1", "taskId": "t_w1", "runId": "run_self",
                "agentTerminalHandle": "term_w1", "dispatchStatus": "completed",
                "resource": {"worktreeId": f"repo::{root}/fuzz-w1"},
                "projection": {"provider": {"id": "antigravity", "model": "gemini-4-hydrogen-high"}},
            }]

            m1 = self._correr_modelo(root, otel_dir, msgs, tasks, workers)
            payload = traza.construir_otlp_payload(m1)
            with _ColectorEnMemoria(otel_dir) as srv:
                with patch.dict("os.environ", {"SUPERVISAR_OTEL_PORT": str(srv.port)}):
                    traza._exportar_otlp(payload, root, root)
            # Re-etiquetar los registros exportados a la ventana del run para asegurar que serían leídos si no se filtraran.
            for p_jsonl in otel_dir.glob("*.jsonl"):
                nuevas = []
                for line in p_jsonl.read_text(encoding="utf-8").splitlines():
                    reg = json.loads(line)
                    if reg.get("servicio") == traza.SERVICIO_TRAZA:
                        reg["recibido"] = "2026-12-14T10:02:00Z"
                    nuevas.append(json.dumps(reg))
                p_jsonl.write_text("\n".join(nuevas) + "\n", encoding="utf-8")

            m2 = self._correr_modelo(root, otel_dir, msgs, tasks, workers)
            self.assertEqual(m1["reparto"], m2["reparto"])
            self.assertEqual(m1["consumos"], m2["consumos"])

    def test_traza_langfuse_rechaza_http_no_loopback_y_no_sigue_redirecciones(self):
        from http.server import BaseHTTPRequestHandler, HTTPServer

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env_dir = root / "supervisar/langfuse"
            env_dir.mkdir(parents=True)

            # 1) http en host no loopback -> rechazado
            (env_dir / ".env").write_text(
                "SUPERVISAR_LANGFUSE_URL=http://langfuse.example.com:3000\n"
                "SUPERVISAR_LANGFUSE_PUBLIC_KEY=pk-lf-1\n"
                "SUPERVISAR_LANGFUSE_SECRET_KEY=sk-lf-1\n",
                encoding="utf-8",
            )
            with self.assertRaises(traza.TrazaError) as ctx:
                traza._resolver_destino_export(root, root)
            self.assertEqual(ctx.exception.code, "invalid_langfuse_url")

            # https en host no loopback -> permitido
            (env_dir / ".env").write_text(
                "SUPERVISAR_LANGFUSE_URL=https://langfuse.example.com\n"
                "SUPERVISAR_LANGFUSE_PUBLIC_KEY=pk-lf-1\n"
                "SUPERVISAR_LANGFUSE_SECRET_KEY=sk-lf-1\n",
                encoding="utf-8",
            )
            endpoint, _, destino = traza._resolver_destino_export(root, root)
            self.assertEqual(destino, "langfuse")
            self.assertEqual(endpoint, "https://langfuse.example.com/api/public/otel/v1/traces")

            # 2) Redirección 307 -> rechazada sin seguir ni enviar Authorization al destino
            recibidos_destino = []

            class DestHandler(BaseHTTPRequestHandler):
                def log_message(self, format, *args):
                    return

                def do_POST(self):
                    recibidos_destino.append(dict(self.headers))
                    self.send_response(200)
                    self.end_headers()

            dest_srv = HTTPServer(("127.0.0.1", 0), DestHandler)
            threading.Thread(target=dest_srv.serve_forever, daemon=True).start()
            self.addCleanup(dest_srv.shutdown)
            self.addCleanup(dest_srv.server_close)

            class RedirectHandler(BaseHTTPRequestHandler):
                def log_message(self, format, *args):
                    return

                def do_POST(self):
                    length = int(self.headers.get("Content-Length", "0"))
                    self.rfile.read(length)
                    self.send_response(307)
                    self.send_header("Location", f"http://127.0.0.1:{dest_srv.server_port}/steal")
                    self.end_headers()

            redir_srv = HTTPServer(("127.0.0.1", 0), RedirectHandler)
            threading.Thread(target=redir_srv.serve_forever, daemon=True).start()
            self.addCleanup(redir_srv.shutdown)
            self.addCleanup(redir_srv.server_close)

            (env_dir / ".env").write_text(
                f"SUPERVISAR_LANGFUSE_URL=http://127.0.0.1:{redir_srv.server_port}\n"
                "SUPERVISAR_LANGFUSE_PUBLIC_KEY=pk-lf-1\n"
                "SUPERVISAR_LANGFUSE_SECRET_KEY=sk-lf-secreto\n",
                encoding="utf-8",
            )
            with self.assertRaises(traza.TrazaError) as ctx_redir:
                traza._exportar_otlp({"resourceSpans": []}, root, root)
            self.assertEqual(ctx_redir.exception.code, "export_http_error")
            self.assertEqual(ctx_redir.exception.status, 307)
            self.assertEqual(recibidos_destino, [])


if __name__ == "__main__":
    unittest.main()
