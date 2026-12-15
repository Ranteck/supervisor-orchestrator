import contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Thread
import unittest
from unittest.mock import patch


TESTS = Path(__file__).resolve().parent
SCRIPT = TESTS.parent / "skills/supervisar/scripts/telegram"
SPEC = importlib.util.spec_from_loader(
    "telegram_bot", importlib.machinery.SourceFileLoader("telegram_bot", str(SCRIPT))
)
bot = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = bot
SPEC.loader.exec_module(bot)
TOKEN = "123456:fixture-token"
CHAT = 123456


class TelegramTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.stderr = io.StringIO()
        logger = bot.logging.Logger("test.telegram")
        logger.addHandler(bot.logging.StreamHandler(self.stderr))
        self.enterContext(patch.object(bot, "LOGGER", logger))
        self.calls = []
        self.api_response = None
        calls = self.calls

        class Handler(BaseHTTPRequestHandler):
            def do_POST(handler):
                params = json.load(io.BytesIO(handler.rfile.read(int(handler.headers["Content-Length"]))))
                method = handler.path.rsplit("/", 1)[-1]
                calls.append((method, params))
                response = self.api_response or (
                    200, {"ok": True, "result": {"message_id": len(calls)}}
                )
                handler.send_response(response[0])
                handler.end_headers()
                handler.wfile.write(json.dumps(response[1]).encode())

            def log_message(self, *_):
                pass  # The fake captures requests in memory without emitting URLs.

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"
        self.api = bot.Telegram(TOKEN, self.url)

        scripts = self.tmp / "scripts"
        scripts.mkdir()
        shutil.copy2(SCRIPT, scripts / "telegram")
        self.script = scripts / "telegram"
        estado = scripts / "estado"
        estado.write_text(
            "#!/usr/bin/env python3\n"
            "from pathlib import Path\n"
            "import sys\n"
            "assert sys.argv[1:] == ['--json']\n"
            "sys.stdout.write(Path('estado.json').read_text())\n"
        )
        estado.chmod(0o755)
        self.enterContext(patch.object(bot, "ESTADO", estado))

        self.orca = self.tmp / "orca"
        shutil.copy2(TESTS / "orca/orca", self.orca)
        self.enterContext(patch.dict(os.environ, {
            "FIXTURE_LOG": str(self.tmp / "orca.log"),
            "FIXTURE_REPO": str(self.tmp),
            "FIXTURE_FAIL": "",
        }))
        self.repo = self.crear_repo("farol", "run_farol")
        self.escribir_repos(self.repo)
        self.mapa = {"chat_id": CHAT, "messages": {}}
        self.question = dict(
            msg_id="msg_farol", orchestrator="orq-exportar", question="¿Exportar *hoy* <archivo>?",
            options=["a) Listar", "b) Exportar"], recommended=1, summary="Datos <listos> *hoy*",
        )

    def crear_repo(self, nombre, run):
        root = self.tmp / nombre
        subprocess.run(["git", "init", "-q", str(root)], check=True)
        if run:
            run_file = root / ".git/supervisar/run"
            run_file.parent.mkdir()
            run_file.write_text(run + "\n")
        return root

    def escribir_repos(self, *roots):
        fixture = {"ok": True, "result": {"repos": [
            {"path": str(root), "kind": "git", "displayName": root.name} for root in roots
        ]}}
        (self.tmp / "repo-list.json").write_text(json.dumps(fixture))

    def escribir_estado(self, repo=None, **changes):
        data = dict(questions=[], conflicts=[], caidos=[], closed_questions={})
        data.update(changes)
        ((repo or self.repo) / "estado.json").write_text(json.dumps(data))

    def leer(self):
        return bot.leer_proyectos(str(self.orca))

    def proyectar(self):
        self.mapa = bot.proyectar(self.leer(), self.mapa, self.api)

    def test_publica_texto_plano_y_botones_y_conserva_run(self):
        otra = dict(self.question, msg_id="msg_sin_resumen", recommended=None, summary="")
        self.escribir_estado(questions=[self.question, otra])
        lecturas = self.leer()
        self.assertEqual(lecturas[str(self.repo)].run, "run_farol")
        self.proyectar()
        self.proyectar()
        self.assertEqual([method for method, _ in self.calls], ["sendMessage", "sendMessage"])
        first, second = [params for _, params in self.calls]
        self.assertEqual(first["chat_id"], CHAT)
        self.assertIn('"operation": "sendMessage", "code": 200', self.stderr.getvalue())
        self.assertNotIn(TOKEN, self.stderr.getvalue())
        self.assertIn("farol", first["text"])
        self.assertIn("orq-exportar", first["text"])
        self.assertIn(self.question["question"], first["text"])
        self.assertNotIn(self.question["summary"], first["text"])
        self.assertNotIn("parse_mode", first)
        self.assertEqual(first["reply_markup"]["inline_keyboard"], [
            [{"text": "a) Listar", "callback_data": "r:0"}],
            [{"text": "b) Exportar ★", "callback_data": "r:1"}],
            [{"text": "Más", "callback_data": "m"}],
        ])
        self.assertEqual(second["reply_markup"]["inline_keyboard"], [
            [{"text": "a) Listar", "callback_data": "r:0"}],
            [{"text": "b) Exportar", "callback_data": "r:1"}],
        ])
        self.mapa["messages"].clear()
        self.proyectar()
        self.assertEqual([method for method, _ in self.calls[2:]], ["sendMessage", "sendMessage"])

    def test_edita_cierre_y_conserva_mensajes_de_proyecto_con_error(self):
        other = self.crear_repo("estacion", "run_estacion")
        self.escribir_repos(self.repo, other)
        self.escribir_estado(questions=[self.question])
        self.escribir_estado(other, questions=[self.question])
        self.proyectar()
        self.assertEqual(len(self.calls), 2)
        (other / "estado.json").unlink()
        self.escribir_estado(closed_questions={"msg_farol": {"reason": "answered", "answers": ["b) Exportar"]}})
        self.proyectar()
        self.proyectar()
        self.assertEqual(len(self.calls), 3)
        method, edit = self.calls[-1]
        self.assertEqual(method, "editMessageText")
        self.assertEqual(edit["message_id"], 1)
        self.assertIn("respondida", edit["text"])
        self.assertEqual(edit["reply_markup"], {"inline_keyboard": []})
        self.assertNotIn("parse_mode", edit)

    def test_desactiva_conflicto_y_caida_y_reactiva_al_volver(self):
        self.escribir_estado(questions=[self.question])
        self.proyectar()
        for changes, label in (
            ({"conflicts": [self.question]}, "conflicto"),
            ({"caidos": [{"questions": [self.question]}]}, "caído"),
            ({"questions": [self.question]}, None),
        ):
            self.escribir_estado(**changes)
            self.proyectar()
            method, edit = self.calls[-1]
            self.assertEqual(method, "editMessageText")
            self.assertEqual(edit["message_id"], 1)
            if label is None:
                self.assertEqual(edit["reply_markup"], self.calls[0][1]["reply_markup"])
            else:
                self.assertIn(label, edit["text"])
                self.assertEqual(edit["reply_markup"], {"inline_keyboard": []})

    def test_opciones_cambiadas_invalidan_el_mensaje_anterior(self):
        self.escribir_estado(questions=[self.question])
        self.proyectar()
        self.escribir_estado(questions=[dict(self.question, options=["b) Exportar", "a) Listar"])])
        self.proyectar()
        self.assertEqual([method for method, _ in self.calls],
                         ["sendMessage", "editMessageText", "sendMessage"])
        self.assertEqual(self.calls[1][1]["reply_markup"], {"inline_keyboard": []})
        self.assertNotIn(f"{CHAT}:1", self.mapa["messages"])

    def test_lectura_invalida_no_se_trata_como_lista_vacia(self):
        self.escribir_estado(questions=[self.question])
        self.proyectar()
        self.escribir_estado(questions=[dict(self.question, recommended=True)])
        self.proyectar()
        self.assertEqual(len(self.calls), 1)
        self.assertIsNotNone(self.leer()[str(self.repo)].error)

    def test_repo_sin_supervisor_se_omite_y_fallo_global_se_propaga(self):
        sin_supervisor = self.crear_repo("sin-supervisor", None)
        self.escribir_repos(self.repo, sin_supervisor)
        self.escribir_estado()
        self.assertEqual(set(self.leer()), {str(self.repo)})
        with patch.dict(os.environ, {"FIXTURE_FAIL": "repo list"}):
            with self.assertRaises(bot.ErrorLectura) as caught:
                self.leer()
        self.assertEqual(caught.exception.operation, "orca repo list")

    def test_config_rechaza_archivo_inseguro_y_chat_no_entero(self):
        config = self.tmp / "telegram.toml"
        config.write_text(f'token = "{TOKEN}"\nchat_id = {CHAT}\n')
        config.chmod(0o644)
        config_dir = self.tmp / ".config/supervisar"
        config_dir.mkdir(mode=0o700, parents=True)
        shutil.copy2(config, config_dir)
        result = subprocess.run(
            [str(self.script), "--chat-id"], env=dict(os.environ, HOME=str(self.tmp)),
            capture_output=True, text=True, timeout=5,
        )
        self.assertEqual(result.returncode, 1)
        self.assertNotIn(TOKEN, result.stderr)
        self.assertEqual(json.loads(result.stderr)["code"], "unsafe_permissions")
        config.chmod(0o600)
        self.assertEqual(bot.cargar_config(config), bot.Config(TOKEN, CHAT))
        for invalid in ('chat_id = true', 'chat_id = "123"', 'chat_id = ['):
            config.write_text(f'token = "{TOKEN}"\n{invalid}\n')
            with self.subTest(invalid=invalid), self.assertRaises(SystemExit):
                bot.cargar_config(config)
        with self.assertRaises(SystemExit):
            bot.cargar_config(self.tmp / "ausente.toml")

    def test_http_registra_metodo_y_codigo_sin_token(self):
        self.api_response = 401, {"ok": False, "description": f"rechazado {TOKEN}"}
        with self.assertRaises(bot.TelegramError):
            self.api.llamar("getUpdates")
        event = json.loads(self.stderr.getvalue())
        self.assertEqual(event["operation"], "getUpdates")
        self.assertEqual(event["code"], 401)
        self.assertNotIn(TOKEN, self.stderr.getvalue())

    def test_chat_id_hace_una_consulta_y_muestra_el_ultimo_remitente(self):
        self.api_response = 200, {"ok": True, "result": [
            {"update_id": 1, "message": {"from": {"id": 111}}},
            {"update_id": 2, "message": {"from": {"id": CHAT}}},
            {"update_id": 3, "callback_query": {"from": {"id": 333}}},
        ]}
        stdout = io.StringIO()
        with patch.object(bot, "cargar_config", return_value=bot.Config(TOKEN, 0)), \
                patch.object(bot, "Telegram", return_value=self.api), \
                patch.object(sys, "argv", ["telegram", "--chat-id"]), contextlib.redirect_stdout(stdout):
            self.assertEqual(bot.main(), 0)
        self.assertEqual(stdout.getvalue(), f"{CHAT}\n")
        self.assertEqual([method for method, _ in self.calls], ["getUpdates"])
