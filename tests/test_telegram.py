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
import time
import unittest
import uuid
from unittest.mock import Mock, patch


TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent / "skills/supervisar/scripts"
SCRIPT = SCRIPTS / "telegram"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
import medidas  # noqa: E402
import canales  # noqa: E402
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
                if method == "getMe":
                    result = {"id": 12, "is_bot": True}
                else:
                    result = {"message_id": sum(called == "sendMessage" for called, _ in calls)}
                response = self.api_response or (200, {"ok": True, "result": result})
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

        self.enterContext(patch.object(Path, "home", return_value=self.tmp))
        self.canal_path = self.tmp / ".local/state/supervisar/canal"
        self.latido_path = self.tmp / ".local/state/supervisar/telegram/latido"
        self.escribir_canal("telegram\n")

        scripts = self.tmp / "scripts"
        scripts.mkdir()
        shutil.copy2(SCRIPT, scripts / "telegram")
        shutil.copy2(SCRIPTS / "canales.py", scripts / "canales.py")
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
        self.canal_script = scripts / "canal"
        self.canal_script.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys\n"
            "from pathlib import Path\n"
            "log = Path(os.environ['FIXTURE_REPO']) / 'canal.log'\n"
            "with log.open('a', encoding='utf-8') as f:\n"
            "    f.write(json.dumps(sys.argv[1:]) + '\\n')\n"
            "mode = os.environ.get('CANAL_FIXTURE_MODE', '')\n"
            "event = json.dumps({'event': 'canal', 'operation': 'leer canal', 'code': 'invalid_canal'})\n"
            "if mode == 'error_con_evento':\n"
            "    sys.stderr.write(event + '\\nNo se pudo leer el canal.\\n')\n"
            "    sys.exit(1)\n"
            "if mode == 'traceback':\n"
            "    sys.stderr.write('Traceback (most recent call last):\\n  File \"canal\", line 1\\nBoom: SECRET\\n')\n"
            "    sys.exit(1)\n"
            "if mode == 'exit3':\n"
            "    sys.stderr.write(event + '\\nalgo interno\\n')\n"
            "    sys.exit(3)\n"
            "if mode == 'ok_con_evento':\n"
            "    sys.stderr.write(event + '\\n')\n"
            "    sys.stdout.write('Canal: panel (entrega)\\n')\n"
            "    sys.exit(0)\n"
            "if mode == 'error':\n"
            "    sys.stderr.write('No se pudo leer el canal.\\n')\n"
            "    sys.exit(1)\n"
            "args = sys.argv[1:-2]\n"
            "if not args:\n"
            "    sys.stdout.write('Canal: panel (entrega)\\n')\n"
            "    sys.exit(0)\n"
            "if args == ['invalido'] or len(args) > 1 or args[0] not in ('panel', 'bot', 'telegram'):\n"
            "    sys.stderr.write('Uso: canal [--json] [panel|bot|telegram]\\n')\n"
            "    sys.exit(2)\n"
            "sys.stdout.write(f'panel -> {args[0]}\\n')\n"
        )
        self.canal_script.chmod(0o755)
        self.enterContext(patch.object(bot, "CANAL", self.canal_script))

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
            msg_id="msg_farol", created_at="2026-12-14T10:00:00Z", orchestrator="orq-exportar", question="¿Exportar *hoy* <archivo>?",
            options=["a) Listar", "b) Exportar"], recommended=1, summary="Datos <listos> *hoy*", options_text="",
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

    def escribir_canal(self, content):
        self.canal_path.parent.mkdir(parents=True, exist_ok=True)
        self.canal_path.write_text(content, encoding="utf-8")

    def leer(self):
        return bot.leer_proyectos(str(self.orca))

    def proyectar(self):
        self.mapa = bot.proyectar(self.leer(), self.mapa, self.api)

    def test_publica_texto_plano_y_botones_y_conserva_run(self):
        otra = dict(self.question, msg_id="msg_sin_resumen", recommended=None, summary="")
        self.escribir_estado(questions=[self.question, otra])
        lecturas = self.leer()
        self.assertEqual(lecturas[str(self.repo / ".git")].run, "run_farol")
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
        self.assertIsNotNone(self.leer()[str(self.repo / ".git")].error)

    def test_repo_sin_supervisor_se_omite_y_fallo_global_se_propaga(self):
        sin_supervisor = self.crear_repo("sin-supervisor", None)
        self.escribir_repos(self.repo, sin_supervisor)
        self.escribir_estado()
        self.assertEqual(set(self.leer()), {str(self.repo / ".git")})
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
        self.assertEqual(bot.mostrar_chat_id(self.api), 1)
        event = json.loads(self.stderr.getvalue())
        self.assertEqual(event["operation"], "getUpdates")
        self.assertEqual(event["code"], 401)
        self.assertNotIn(TOKEN, self.stderr.getvalue())

    def test_chat_id_hace_una_consulta_sin_getme_y_admite_el_placeholder(self):
        self.api_response = 200, {"ok": True, "result": [
            {"update_id": 1, "message": {"chat": {"type": "private"},
                                         "from": {"id": CHAT, "first_name": "Ana", "username": "ana"}}},
            {"update_id": 2, "callback_query": {"from": {"id": 333}}},
        ]}
        config_path = self.tmp / ".config/supervisar/telegram.toml"
        config_path.parent.mkdir(mode=0o700, parents=True)
        config_path.touch(mode=0o600)
        config_path.write_text(f'token = "{TOKEN}"\nchat_id = 0\n')
        stdout = io.StringIO()
        with patch.object(Path, "home", return_value=self.tmp), \
                patch.object(bot, "Telegram", return_value=self.api), \
                patch.object(sys, "argv", ["telegram", "--chat-id"]), contextlib.redirect_stdout(stdout):
            self.assertEqual(bot.main(), 0)
        self.assertEqual(stdout.getvalue(), f'{CHAT}\t"Ana"\t"ana"\n')
        self.assertEqual([method for method, _ in self.calls], ["getUpdates"])

    def callback(self, data="r:1", *, update_id=10, message_id=1, chat=CHAT, sender=CHAT):
        return {"update_id": update_id, "callback_query": {
            "id": str(update_id), "data": data, "from": {"id": sender},
            "message": {"message_id": message_id, "chat": {"id": chat}},
        }}

    def mensaje(self, text, reply_to=None, update_id=10, *, chat=CHAT, sender=CHAT):
        message = {"from": {"id": sender}, "chat": {"id": chat}, "text": text}
        if reply_to is not None:
            message["reply_to_message"] = {"message_id": reply_to}
        return {"update_id": update_id, "message": message}

    def atender(self, update, lecturas):
        self.mapa = bot.atender(update, self.mapa, lecturas, self.api, str(self.orca))

    def preparar_reply(self):
        fixture = self.tmp / "orchestration-reply.json"
        fixture.write_text('{"ok": true, "result": {"messageId": "msg_reply"}}')
        # El ejecutable real recibe el cuerpo por stdin. El fixture lo registra antes de contestar.
        script = self.orca.read_text()
        self.orca.write_text(script.replace('base = Path(', '''
if command == "orchestration reply":
    Path(os.environ["FIXTURE_REPO"], "reply.txt").write_bytes(sys.stdin.buffer.read())
base = Path(''', 1))

    def replies(self):
        return [args for line in (self.tmp / "orca.log").read_text().splitlines()
                if (args := json.loads(line))[:2] == ["orchestration", "reply"]]

    def test_toque_responde_solo_en_el_proyecto_y_deduplica_update(self):
        other = self.crear_repo("estacion", "run_estacion")
        self.escribir_repos(self.repo, other)
        self.escribir_estado(questions=[self.question])
        self.escribir_estado(other, questions=[self.question])
        self.preparar_reply()
        lecturas = self.leer()
        self.mapa = bot.proyectar(lecturas, self.mapa, self.api)
        messages = self.mapa["messages"]
        message_id = next(int(key.split(":")[1]) for key, entry in messages.items()
                          if entry["project"] == str(other / ".git"))
        update = self.callback(message_id=message_id)
        self.atender(update, lecturas)
        self.atender(update, lecturas)
        self.assertEqual(self.replies(), [[
            "orchestration", "reply", "--id", "msg_farol", "--from", "run:run_estacion", "--body-file", "-", "--json",
        ]])
        self.assertEqual((self.tmp / "reply.txt").read_text(), "b) Exportar")
        events = [json.loads(line) for line in self.stderr.getvalue().splitlines()]
        self.assertEqual([e["code"] for e in events if e["operation"] == "orca orchestration reply"], ["ok"])
        self.assertNotIn("b) Exportar", self.stderr.getvalue())

    def test_rechaza_cerrada_cambiada_y_copia_vieja_con_lectura_fresca(self):
        self.escribir_estado(questions=[self.question])
        self.proyectar()
        lecturas = self.leer()
        for i, (changes, message_id, reason) in enumerate((
            ({"closed_questions": {"msg_farol": {"reason": "answered"}}}, 1, "respondida"),
            ({"questions": [dict(self.question, options=["a) Exportar", "b) Listar"])]}, 1, "cambió"),
            ({"questions": [dict(self.question, question="¿Otra pregunta?")]}, 1, "cambió"),
            ({"questions": [self.question]}, 90, "disponible"),
        )):
            with self.subTest(reason=reason):
                self.escribir_estado(**changes)
                self.atender(self.callback(update_id=10+i, message_id=message_id), lecturas)
                self.assertEqual(self.calls[-1][0], "answerCallbackQuery")
                self.assertIn(reason, self.calls[-1][1]["text"])
        self.assertEqual(self.replies(), [])

    def test_ignora_otro_chat_y_otro_remitente(self):
        self.escribir_estado(questions=[self.question])
        self.proyectar()
        lecturas = self.leer()
        self.atender(self.callback(chat=7), lecturas)
        self.atender(self.callback(sender=7, update_id=11), lecturas)
        self.assertEqual([method for method, _ in self.calls], ["sendMessage"])
        self.assertEqual(self.replies(), [])

    def test_mas_edita_y_conserva_botones_en_la_siguiente_proyeccion(self):
        self.escribir_estado(questions=[self.question])
        self.proyectar()
        self.atender(self.callback("m"), self.leer())
        self.proyectar()
        self.assertEqual([method for method, _ in self.calls],
                         ["sendMessage", "editMessageText", "answerCallbackQuery"])
        self.assertIn(self.question["summary"], self.calls[1][1]["text"])
        self.assertEqual(self.calls[0][1]["reply_markup"], self.calls[1][1]["reply_markup"])
        self.assertNotIn("parse_mode", self.calls[1][1])
        self.assertEqual(self.replies(), [])

    def test_mas_reserva_espacio_para_el_resumen_con_pregunta_larga(self):
        larga = dict(self.question, question="💡" * 2100)
        self.escribir_estado(questions=[larga])
        self.proyectar()
        self.atender(self.callback("m"), self.leer())
        display = self.calls[1][1]["text"]
        self.assertTrue(display.endswith(larga["summary"]))
        self.assertLessEqual(len(display.encode("utf-16-le")) // 2, 4096)

    def test_texto_libre_exacto_y_rechazo_para_texto_suelto_o_con_opciones(self):
        libre = dict(self.question, msg_id="msg_libre", options=[], recommended=None)
        self.escribir_estado(questions=[self.question, libre])
        self.preparar_reply()
        self.proyectar()
        lecturas = self.leer()
        for i, target in enumerate((None, 1)):
            self.atender(self.mensaje("acción", reply_to=target, update_id=10+i), lecturas)
            self.assertEqual(self.calls[-1][0], "sendMessage")
            self.assertIn("Respondé al mensaje", self.calls[-1][1]["text"])
        self.assertEqual(self.replies(), [])
        text = "  usá la rama vieja\n\n"
        self.atender(self.mensaje(text, reply_to=2, update_id=12), lecturas)
        self.assertEqual(len(self.replies()), 1)
        self.assertEqual(self.replies()[0][3], "msg_libre")
        self.assertEqual((self.tmp / "reply.txt").read_text(), text)

    def test_proyeccion_recupera_mensaje_borrado_sin_trabar_otro_proyecto(self):
        other = self.crear_repo("estacion", "run_estacion")
        self.escribir_repos(self.repo, other)
        self.escribir_estado(questions=[self.question])
        self.escribir_estado(other)
        self.proyectar()
        self.escribir_estado(other, questions=[self.question])
        real = self.api.llamar

        def llamar(method, **params):
            if method == "editMessageText":
                self.api_response = 400, {"ok": False, "description": "Bad Request: message to edit not found"}
            try:
                return real(method, **params)
            finally:
                self.api_response = None

        self.escribir_estado(questions=[dict(self.question, recommended=0)])
        with patch.object(self.api, "llamar", side_effect=llamar):
            self.proyectar()
        self.assertEqual([method for method, _ in self.calls],
                         ["sendMessage", "editMessageText", "sendMessage", "sendMessage"])
        self.assertEqual({entry["project"] for entry in self.mapa["messages"].values()},
                         {str(self.repo / ".git"), str(other / ".git")})
        self.assertNotIn(f"{CHAT}:1", self.mapa["messages"])

    def test_mismo_git_common_dir_publica_una_vez(self):
        linked = self.tmp / "faro-compartido"
        subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
                        "commit", "-q", "--allow-empty", "-m", "Fixture"], cwd=self.repo, check=True)
        subprocess.run(["git", "worktree", "add", "-q", "--detach", str(linked)],
                       cwd=self.repo, check=True)
        self.escribir_repos(linked, self.repo)
        self.escribir_estado(questions=[self.question])
        self.escribir_estado(linked, questions=[self.question])
        self.proyectar()
        self.escribir_repos(self.repo, linked)
        self.proyectar()
        self.assertEqual([method for method, _ in self.calls], ["sendMessage"])
        self.assertEqual(len(self.mapa["messages"]), 1)

    def correr_main(self, llamar, *, monotonic=None):
        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.object(bot, "cargar_config", return_value=bot.Config(TOKEN, CHAT)))
            stack.enter_context(patch.object(bot, "Telegram", return_value=self.api))
            stack.enter_context(patch.object(self.api, "llamar", side_effect=llamar))
            stack.enter_context(patch.object(Path, "home", return_value=self.tmp))
            stack.enter_context(patch.dict(os.environ, {"PATH": f"{self.tmp}:{os.environ['PATH']}"}))
            stack.enter_context(patch.object(sys, "argv", ["telegram"]))
            if monotonic:
                stack.enter_context(patch.object(bot, "time", Mock(wraps=time, monotonic=Mock(side_effect=monotonic))))
            return bot.main()

    def test_main_persiste_con_replace_y_relee_periodicamente_y_despues_del_reply(self):
        self.escribir_estado(questions=[self.question])
        self.preparar_reply()
        update = self.callback()
        original = bot.leer_proyecto
        history = []
        current_time = 0
        polls = 0
        real_api = self.api.llamar
        state = self.tmp / ".local/state/supervisar/telegram/mensajes.json"

        def leer(*args, **kwargs):
            history.append((current_time, len(self.replies())))
            if self.replies():
                self.escribir_estado(closed_questions={"msg_farol": {"reason": "answered"}})
            return original(*args, **kwargs)

        def llamar(method, **params):
            nonlocal polls, current_time
            if method != "getUpdates":
                return real_api(method, **params)
            polls += 1
            if polls == 1:
                self.assertEqual(params["timeout"], 30)
                current_time = 30
                return {"result": []}
            if polls == 2:
                return {"result": [update]}
            self.assertEqual(params["offset"], 11)
            raise KeyboardInterrupt

        with patch.object(bot, "leer_proyecto", side_effect=leer), \
                patch.object(os, "replace", wraps=os.replace) as replace:
            try:
                self.correr_main(llamar, monotonic=lambda: current_time)
            except KeyboardInterrupt:
                pass
            self.assertTrue(any(Path(call.args[1]) == state and Path(call.args[0]) != state
                                for call in replace.call_args_list))
        self.assertEqual(history, [(0, 0), (30, 0), (30, 0), (30, 1)])
        persisted = json.loads(state.read_text())
        self.assertEqual(state.stat().st_mode & 0o777, 0o600)
        self.assertEqual(persisted["offset"], 11)
        self.assertEqual(persisted["messages"][f"{CHAT}:1"]["state"], "closed")

        def repetir(method, **params):
            nonlocal polls
            if method != "getUpdates":
                return real_api(method, **params)
            self.assertEqual(params["offset"], 11)
            polls += 1
            if polls == 1:
                return {"result": [update]}
            raise KeyboardInterrupt

        polls = 0
        try:
            self.correr_main(repetir, monotonic=lambda: current_time)
        except KeyboardInterrupt:
            pass
        self.assertEqual(len(self.replies()), 1)

    def test_main_avisa_una_vez_si_orca_no_responde_y_rechaza_el_toque(self):
        self.escribir_estado(questions=[self.question])
        self.proyectar()
        real_api = self.api.llamar
        current_time = 0
        polls = 0

        def llamar(method, **params):
            nonlocal polls, current_time
            if method != "getUpdates":
                return real_api(method, **params)
            polls += 1
            if polls <= 2:
                current_time += 30
                return {"result": [self.callback(update_id=10+polls)]}
            raise KeyboardInterrupt

        with patch.dict(os.environ, {"FIXTURE_FAIL": "repo list"}):
            try:
                self.correr_main(llamar, monotonic=lambda: current_time)
            except KeyboardInterrupt:
                pass
        notices = [params["text"] for method, params in self.calls if method == "sendMessage"]
        self.assertEqual(len(notices), 2)  # La pregunta inicial y un solo aviso del corte.
        self.assertIn("Orca", notices[-1])
        rejects = [params["text"] for method, params in self.calls if method == "answerCallbackQuery"]
        self.assertEqual(len(rejects), 2)
        self.assertTrue(all("Orca" in text for text in rejects))
        self.assertEqual(self.replies(), [])

    def test_config_rechaza_chat_no_positivo(self):
        config = self.tmp / "telegram.toml"
        config.touch(mode=0o600)
        for chat_id in (0, -1):
            with self.subTest(chat_id=chat_id):
                config.write_text(f'token = "{TOKEN}"\nchat_id = {chat_id}\n')
                with self.assertRaises(SystemExit):
                    bot.cargar_config(config)

    def test_arranque_valida_token_antes_de_leer_proyectos(self):
        self.api_response = 401, {"ok": False, "description": "Unauthorized"}
        def llamar(method, **params):
            self.assertEqual(method, "getMe")
            return real(method, **params)

        real = self.api.llamar
        with patch.object(bot, "leer_proyectos", return_value={}) as leer:
            self.assertEqual(self.correr_main(llamar), 1)
        leer.assert_not_called()
        self.assertEqual([method for method, _ in self.calls], ["getMe"])

    def test_polling_termina_ante_401_o_404(self):
        self.escribir_estado()
        for code in (401, 404):
            sleep = Mock(side_effect=KeyboardInterrupt)
            with self.subTest(code=code), patch.object(bot, "time", Mock(wraps=time, sleep=sleep)):
                def llamar(method, **params):
                    if method == "getUpdates":
                        raise bot.TelegramError(method, code)
                    return {"result": {}}

                self.assertEqual(self.correr_main(llamar), 1)
                sleep.assert_not_called()

    def test_polling_backoff_acotado_y_reinicio_tras_exito(self):
        self.escribir_estado()
        respuestas = iter([500] * 8 + [200, 500])
        real = self.api.llamar

        def llamar(method, **params):
            if method != "getUpdates":
                return real(method, **params)
            code = next(respuestas, None)
            if code is None:
                raise KeyboardInterrupt
            self.api_response = ((200, {"ok": True, "result": []}) if code == 200
                                 else (500, {"ok": False, "description": "Internal Server Error"}))
            try:
                return real(method, **params)
            finally:
                self.api_response = None

        sleep = Mock()
        with self.assertLogs(bot.LOGGER, "INFO") as logs, patch.object(bot, "time", Mock(wraps=time, sleep=sleep)):
            self.correr_main(llamar)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [1, 2, 4, 8, 16, 32, 60, 60, 1])
        niveles = [record.levelname for record in logs.records
                   if json.loads(record.getMessage())["code"] == 500]
        self.assertEqual(niveles, ["WARNING"] * 2 + ["ERROR"] * 6 + ["WARNING"])

    def test_mapa_de_otro_chat_empieza_vacio(self):
        path = self.tmp / "mensajes.json"
        bot.guardar_mapa(path, {"chat_id": CHAT + 1, "messages": {"otro": {}}, "offset": 57})
        with self.assertLogs(bot.LOGGER, "WARNING") as logs:
            mapa = bot.cargar_mapa(path, CHAT)
        self.assertEqual((mapa["chat_id"], mapa["messages"], mapa["offset"]), (CHAT, {}, 0))
        self.assertEqual(logs.records[0].levelname, "WARNING")

    def test_chat_id_lista_remitentes_distintos_solo_de_chats_privados(self):
        def mensaje(id_, nombre, username, tipo):
            return {"message": {"chat": {"type": tipo},
                                "from": {"id": id_, "first_name": nombre, "username": username}}}

        self.api_response = 200, {"ok": True, "result": [
            mensaje(21, "Ana", "ana", "private"),
            mensaje(22, "Grupo", "grupo", "supergroup"),
            mensaje(21, "Ana", "ana", "private"),
            mensaje(23, "Beto", None, "private"),
        ]}
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            self.assertEqual(bot.mostrar_chat_id(self.api), 0)
        lines = stdout.getvalue().splitlines()
        self.assertCountEqual([line.split()[0] for line in lines], ["21", "23"])
        self.assertIn("Ana", stdout.getvalue())
        self.assertIn("ana", stdout.getvalue())
        self.assertIn("Beto", stdout.getvalue())
        self.assertNotIn("Grupo", stdout.getvalue())
        self.assertEqual([method for method, _ in self.calls], ["getUpdates"])

    def test_inactividad_omite_offset_y_acepta_un_update_menor(self):
        self.escribir_estado()
        path = self.tmp / ".local/state/supervisar/telegram/mensajes.json"
        now = 10 * 86400
        bot.guardar_mapa(path, {"chat_id": CHAT, "messages": {}, "offset": 700,
                               "last_update_at": now - 6 * 86400 - 1})
        respuestas = iter([[], [self.mensaje("hola", update_id=7)]])
        offsets = []

        def llamar(method, **params):
            if method == "getUpdates":
                offsets.append(params.get("offset"))
                result = next(respuestas, None)
                if result is None:
                    raise KeyboardInterrupt
                return {"result": result}
            return {"result": {"message_id": 1}}

        with patch.object(bot, "time", Mock(wraps=time, time=Mock(return_value=now))):
            self.correr_main(llamar)
        self.assertEqual(offsets, [None, None, 8])
        persisted = json.loads(path.read_text())
        self.assertEqual((persisted["offset"], persisted["last_update_at"]), (8, now))

    def test_reply_incierto_no_se_repite_hasta_dos_lecturas_completas(self):
        self.escribir_estado(questions=[self.question])
        self.preparar_reply()
        self.proyectar()
        lecturas = self.leer()
        with patch.dict(os.environ, {"FIXTURE_FAIL": "orchestration reply"}):
            self.atender(self.callback(), lecturas)
        path = self.tmp / "mensajes.json"
        bot.guardar_mapa(path, self.mapa)
        self.mapa = bot.cargar_mapa(path, CHAT)
        entry = self.mapa["messages"][f"{CHAT}:1"]
        self.assertEqual(entry["state"], "sent")
        self.proyectar()
        self.atender(self.callback(update_id=11), lecturas)
        self.assertEqual(len(self.replies()), 1)
        self.assertEqual(self.calls[-1][1]["text"], "Ya se envió una respuesta")
        self.assertEqual(entry["state"], "sent")
        self.proyectar()
        self.assertEqual(entry["state"], "open")
        self.atender(self.callback(update_id=12), lecturas)
        self.atender(self.callback(update_id=13), lecturas)
        self.assertEqual(len(self.replies()), 2)
        self.assertEqual(self.calls[-1][1]["text"], "Ya se envió una respuesta")

    def test_proyeccion_aisla_edicion_y_envio_y_respeta_retry_after(self):
        self.escribir_estado(questions=[self.question])
        self.proyectar()
        otra = dict(self.question, msg_id="msg_otra", question="¿Otro?")
        nueva = dict(self.question, msg_id="msg_nueva", question="¿Nueva?")
        self.escribir_estado(questions=[otra, nueva],
                             closed_questions={"msg_farol": {"reason": "answered"}})
        real = self.api.llamar
        sleeps = []

        def llamar(method, **params):
            if method == "editMessageText":
                self.api_response = 429, {"ok": False, "description": f"Too Many Requests {TOKEN}",
                                          "parameters": {"retry_after": 14}}
            if params["text"].endswith("¿Otro?"):
                self.api_response = 500, {"ok": False, "description": "Internal Server Error"}
            try:
                return real(method, **params)
            finally:
                self.api_response = None

        with patch.object(self.api, "llamar", side_effect=llamar), \
                patch.object(bot, "time", Mock(
                    wraps=time,
                    monotonic=Mock(return_value=100),
                    sleep=Mock(side_effect=lambda seconds: sleeps.append((seconds, len(self.calls)))),
                )):
            self.proyectar()
        self.assertEqual([method for method, _ in self.calls],
                         ["sendMessage", "editMessageText", "sendMessage", "sendMessage"])
        self.assertEqual(sleeps, [(14, 2)])
        self.assertIn("Too Many Requests", self.stderr.getvalue())
        self.assertIn("Internal Server Error", self.stderr.getvalue())
        self.assertNotIn(TOKEN, self.stderr.getvalue())
        self.assertEqual({e["msg_id"] for e in self.mapa["messages"].values()}, {"msg_farol", "msg_nueva"})

    def test_avisar_antes_de_reproyectar_aunque_falle_la_edicion(self):
        self.escribir_estado(questions=[self.question])
        self.preparar_reply()
        self.proyectar()
        lecturas = self.leer()
        real = self.api.llamar

        def llamar(method, **params):
            if method == "answerCallbackQuery":
                self.escribir_estado(closed_questions={"msg_farol": {"reason": "answered"}})
            if method == "editMessageText":
                raise bot.TelegramError(method, 500)
            return real(method, **params)

        with patch.object(self.api, "llamar", side_effect=llamar) as api:
            self.atender(self.callback(), lecturas)
        self.assertEqual([call.args[0] for call in api.call_args_list],
                         ["answerCallbackQuery", "editMessageText"])
        self.assertEqual(len(self.replies()), 1)

    def test_git_common_dir_estable_si_solo_queda_el_worktree(self):
        linked = self.tmp / "faro-compartido"
        subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
                        "commit", "-q", "--allow-empty", "-m", "Fixture"], cwd=self.repo, check=True)
        subprocess.run(["git", "worktree", "add", "-q", "--detach", str(linked)],
                       cwd=self.repo, check=True)
        self.escribir_estado(questions=[self.question])
        self.escribir_estado(linked, questions=[self.question])
        self.preparar_reply()
        self.proyectar()
        self.escribir_repos(linked)
        self.proyectar()
        clave = str(self.repo / ".git")
        self.assertEqual(set(self.leer()), {clave})
        self.assertEqual(self.mapa["messages"][f"{CHAT}:1"]["project"], clave)
        self.assertEqual([method for method, _ in self.calls].count("sendMessage"), 1)
        self.atender(self.callback(), self.leer())
        self.assertEqual(len(self.replies()), 1)
        self.assertIn("run:run_farol", self.replies()[0])

    def test_proyecto_ausente_pierde_botones_tras_listado_completo(self):
        self.escribir_estado(questions=[self.question])
        self.proyectar()
        self.escribir_repos()
        self.proyectar()
        method, params = self.calls[-1]
        self.assertEqual(method, "editMessageText")
        self.assertIn("no disponible", params["text"])
        self.assertEqual(params["reply_markup"], {"inline_keyboard": []})

    def test_muestra_options_text_sin_inventar_botones(self):
        pregunta = dict(self.question, options=[], recommended=None, summary="", options_text="CSV o JSON")
        self.escribir_estado(questions=[pregunta])
        self.proyectar()
        params = self.calls[0][1]
        self.assertIn("opciones: CSV o JSON", params["text"])
        self.assertEqual(params["reply_markup"], {"inline_keyboard": []})

    def test_request_id_por_ciclo_y_por_update_y_diagnostico_reply(self):
        self.escribir_estado(questions=[self.question])
        self.preparar_reply()
        real = self.api.llamar
        updates = iter([self.callback(), self.callback(update_id=11)])

        def llamar(method, **params):
            if method != "getUpdates":
                return real(method, **params)
            update = next(updates, None)
            if update is None:
                raise KeyboardInterrupt
            return {"result": [update]}

        with patch.dict(os.environ, {"FIXTURE_FAIL": "orchestration reply"}):
            self.correr_main(llamar)
        events = [json.loads(line) for line in self.stderr.getvalue().splitlines()]
        ciclo = [e for e in events if e["operation"] in ("orca repo list", "sendMessage")]
        self.assertEqual(len({e["request_id"] for e in ciclo}), 1)
        callbacks = [e for e in events if e["operation"] == "answerCallbackQuery"]
        reply, = [e for e in events if e["operation"] == "orca orchestration reply"]
        self.assertEqual(reply["returncode"], 1)
        self.assertEqual(reply["orca_code"], "fixture_error")
        self.assertEqual(reply["request_id"], callbacks[0]["request_id"])
        self.assertEqual(len({ciclo[0]["request_id"], *(e["request_id"] for e in callbacks)}), 3)

    def test_cerrada_es_final_tras_rotar_el_buzon_o_quitar_proyecto(self):
        self.escribir_estado(questions=[self.question])
        self.proyectar()
        self.escribir_estado(closed_questions={"msg_farol": {"reason": "answered"}})
        self.proyectar()
        self.escribir_estado()
        self.proyectar()
        self.escribir_repos()
        self.proyectar()
        self.assertEqual([method for method, _ in self.calls], ["sendMessage", "editMessageText"])
        self.assertEqual(self.mapa["messages"][f"{CHAT}:1"]["state"], "closed")

    def test_fallo_de_persistencia_conserva_el_request_id_del_ciclo(self):
        self.escribir_estado(questions=[self.question])
        with patch.object(os, "replace", side_effect=PermissionError):
            self.assertEqual(self.correr_main(self.api.llamar), 1)
        events = [json.loads(line) for line in self.stderr.getvalue().splitlines()]
        enviados, = [e for e in events if e["operation"] == "sendMessage"]
        fallo, = [e for e in events if e["operation"] == "guardar mensajes.json"]
        self.assertEqual(fallo["request_id"], enviados["request_id"])

    def activar_telegram(self, por="menu", desde_ms=1765706400000):
        self.escribir_canal("panel\n")
        act = {"id": uuid.uuid4().hex, "desde_ms": desde_ms, "anteriores": "pendiente", "por": por}
        self.canal_path.with_name("canales.json").write_text(json.dumps(
            {"version": 2, "activos": {"telegram": act}}
        ))
        return act["id"]

    def test_publica_solo_con_telegram_prendido(self):
        self.escribir_estado(questions=[self.question])
        self.activar_telegram(desde_ms=0)
        self.proyectar()
        self.assertEqual(len(self.mapa["messages"]), 1)
        canales.cambiar("apagar", "telegram", por="menu", home=self.tmp)
        self.escribir_canal("telegram\n")
        self.escribir_estado(questions=[dict(self.question, msg_id="msg_nueva")])
        self.proyectar()
        self.assertEqual([m for m, _ in self.calls].count("sendMessage"), 1)
        self.canal_path.with_name("canales.json").write_text("{")
        self.proyectar()
        self.assertEqual([m for m, _ in self.calls].count("sendMessage"), 1)

    def test_corte_por_created_at_empate_es_nueva(self):
        self.activar_telegram(desde_ms=1765706400000)
        self.escribir_estado(questions=[
            dict(self.question, created_at="2025-12-14T09:59:59.999Z"),
            dict(self.question, msg_id="msg_empate", created_at="2025-12-14T10:00:00Z"),
        ])
        self.proyectar()
        self.assertEqual([e["msg_id"] for e in self.mapa["messages"].values()], ["msg_empate"])

    def test_pregunta_del_mismo_segundo_de_activacion_se_publica(self):
        canales.cambiar("usar", "panel", por="menu", home=self.tmp)
        with patch.object(canales.time, "time_ns", return_value=1797555480400000000):
            activacion = canales.cambiar("prender", "telegram", por="menu", home=self.tmp).activos["telegram"]
        canales.cambiar("anteriores", "telegram", por="menu", id=activacion.id, respuesta="no", home=self.tmp)
        self.escribir_estado(questions=[dict(self.question, created_at="2026-12-18T00:58:00Z")])
        self.proyectar()
        self.assertEqual([m for m, _ in self.calls], ["sendMessage"])

    def test_publicada_actualizada_tras_reactivar_sin_anteriores(self):
        for anteriores in ("no", "pendiente"):
            with self.subTest(anteriores=anteriores):
                self.mapa["messages"].clear()
                self.calls.clear()
                self.activar_telegram(desde_ms=0)
                self.escribir_estado(questions=[self.question])
                self.proyectar()
                canales.cambiar("apagar", "telegram", por="menu", home=self.tmp)
                self.activar_telegram(desde_ms=2_000_000_000_000)
                if anteriores == "no":
                    activacion = canales.leer(self.tmp).activos["telegram"]
                    canales.cambiar("anteriores", "telegram", por="menu", id=activacion.id, respuesta="no", home=self.tmp)
                self.escribir_estado(questions=[dict(self.question, orchestrator="orq-otro")])
                self.proyectar()
                self.proyectar()
                self.assertEqual([m for m, _ in self.calls], ["sendMessage", "editMessageText", "sendMessage"])
                self.assertEqual(self.calls[1][1]["reply_markup"], {"inline_keyboard": []})
                self.assertEqual(list(self.mapa["messages"]), [f"{CHAT}:2"])

    def test_actualizada_con_telegram_apagado_no_publica_reemplazo(self):
        self.escribir_estado(questions=[self.question])
        self.proyectar()
        canales.cambiar("apagar", "telegram", por="menu", home=self.tmp)
        self.escribir_estado(questions=[dict(self.question, orchestrator="orq-otro")])
        self.proyectar()
        self.assertEqual([m for m, _ in self.calls], ["sendMessage", "editMessageText"])
        self.assertFalse(self.mapa["messages"])
        self.activar_telegram(desde_ms=2_000_000_000_000)
        self.proyectar()
        self.assertEqual([m for m, _ in self.calls], ["sendMessage", "editMessageText"])

    def test_reintenta_reemplazo_actualizado_tras_fallo_y_reinicio(self):
        self.escribir_estado(questions=[self.question])
        self.proyectar()
        self.activar_telegram(desde_ms=2_000_000_000_000)
        self.escribir_estado(questions=[dict(self.question, orchestrator="orq-otro")])
        real = self.api.llamar

        def llamar(method, **params):
            if method == "sendMessage":
                self.api_response = (500, {"ok": False, "description": "Internal Server Error"})
            try:
                return real(method, **params)
            finally:
                self.api_response = None

        with patch.object(self.api, "llamar", side_effect=llamar):
            self.proyectar()
        ruta = self.tmp / "mensajes.json"
        bot.guardar_mapa(ruta, self.mapa)
        self.mapa = bot.cargar_mapa(ruta, CHAT)
        self.proyectar()
        self.proyectar()
        self.assertEqual([m for m, _ in self.calls], ["sendMessage", "editMessageText", "sendMessage", "sendMessage"])
        self.assertEqual(list(self.mapa["messages"]), [f"{CHAT}:3"])

    def test_anteriores_si_publica_una_vez(self):
        id_ = self.activar_telegram(desde_ms=2_000_000_000_000)
        self.escribir_estado(questions=[self.question])
        self.proyectar()
        self.assertEqual(self.calls, [])
        canales.cambiar("anteriores", "telegram", por="menu", id=id_, respuesta="si", home=self.tmp)
        self.proyectar()
        self.proyectar()
        self.assertEqual([m for m, _ in self.calls], ["sendMessage"])

    def test_pregunta_anteriores_solo_si_por_telegram_y_una_vez_tras_reiniciar(self):
        path = self.tmp / "mensajes.json"
        self.escribir_estado(questions=[self.question])
        for por in ("menu", "chat"):
            self.activar_telegram(por, desde_ms=2_000_000_000_000)
            self.proyectar()
            self.assertEqual(self.calls, [])
        id_ = self.activar_telegram("telegram", desde_ms=2_000_000_000_000)
        self.proyectar()
        self.assertEqual(len(self.calls), 1)
        buttons = self.calls[0][1]["reply_markup"]["inline_keyboard"]
        self.assertEqual({b["callback_data"] for row in buttons for b in row},
                         {f"a:{id_}:telegram:si", f"a:{id_}:telegram:no"})
        bot.guardar_mapa(path, self.mapa)
        self.mapa = bot.cargar_mapa(path, CHAT)
        self.proyectar()
        self.assertEqual(len(self.calls), 1)

    def test_telegram_pregunta_por_cada_externo_activado_desde_telegram(self):
        self.escribir_estado(questions=[self.question])
        telegram_id = self.activar_telegram("telegram", desde_ms=2_000_000_000_000)
        bot_id = canales.cambiar("prender", "bot", por="telegram", home=self.tmp).activos["bot"].id
        self.proyectar()
        self.proyectar()
        datos = {b["callback_data"] for m, params in self.calls if m == "sendMessage"
                 for row in params["reply_markup"]["inline_keyboard"] for b in row}
        self.assertEqual(datos, {f"a:{id_}:{canal}:{r}" for canal, id_ in
                                 (("telegram", telegram_id), ("bot", bot_id)) for r in ("si", "no")})
        self.assertEqual(len(self.calls), 2)
        # El `canal` real consulta el bot con el `orca` del PATH.
        with patch.object(bot, "CANAL", SCRIPTS / "canal"), patch.dict(os.environ, {
                "HOME": str(self.tmp), "PATH": f"{self.tmp}:{os.environ['PATH']}"}):
            self.atender(self.callback(f"a:{bot_id}:bot:si"), self.leer())
        self.assertEqual(canales.leer(self.tmp).activos["bot"].anteriores, "si")
        self.assertEqual(canales.leer(self.tmp).activos["telegram"].anteriores, "pendiente")

    def test_publica_con_bot_y_telegram_prendidos(self):
        self.activar_telegram(desde_ms=0)
        canales.cambiar("prender", "bot", por="menu", home=self.tmp)
        self.escribir_estado(questions=[self.question])
        self.proyectar()
        self.assertEqual([e["msg_id"] for e in self.mapa["messages"].values()], [self.question["msg_id"]])

    def test_botones_anteriores_vigentes_guardan_si_y_no(self):
        self.escribir_estado(questions=[self.question])
        for n, respuesta in enumerate(("no", "si")):
            with self.subTest(respuesta=respuesta):
                id_ = self.activar_telegram("telegram", desde_ms=2_000_000_000_000)
                self.proyectar()
                with patch.object(bot, "CANAL", SCRIPTS / "canal"), patch.dict(os.environ, {"HOME": str(self.tmp)}):
                    self.atender(self.callback(f"a:{id_}:{respuesta}", update_id=10+n), self.leer())
                self.assertEqual(self.calls[-1][1]["text"], "Respuesta guardada.")
                self.assertEqual(canales.leer(self.tmp).activos["telegram"].anteriores, respuesta)
                self.proyectar()
                self.proyectar()
                self.assertEqual(len(self.mapa["messages"]), int(respuesta == "si"))

    def test_boton_anteriores_vencido_responde_vencio(self):
        id_ = self.activar_telegram("telegram", desde_ms=2_000_000_000_000)
        self.escribir_estado(questions=[self.question])
        self.proyectar()
        canales.cambiar("apagar", "telegram", por="menu", home=self.tmp)
        canales.cambiar("prender", "telegram", por="menu", home=self.tmp)
        with patch.object(bot, "CANAL", SCRIPTS / "canal"), patch.dict(os.environ, {"HOME": str(self.tmp)}):
            self.atender(self.callback(f"a:{id_}:si"), self.leer())
        self.assertIn("venció", self.calls[-1][1]["text"])
        self.assertEqual(canales.leer(self.tmp).activos["telegram"].anteriores, "pendiente")
        self.assertEqual(self.mapa["messages"], {})

    def test_canal_prender_y_apagar_desde_telegram(self):
        self.escribir_canal("panel\n")
        with patch.object(bot, "CANAL", SCRIPTS / "canal"), patch.dict(os.environ, {"HOME": str(self.tmp)}):
            self.atender(self.mensaje("/canal prender telegram"), {})
            estado = canales.leer(self.tmp)
            self.assertEqual(set(estado.activos), {"panel", "telegram"})
            self.assertEqual(estado.activos["telegram"].por, "telegram")
            self.atender(self.mensaje("/canal apagar telegram", update_id=11), {})
        self.assertEqual(set(canales.leer(self.tmp).activos), {"panel"})

    def test_apagado_igual_edita_respondida_sin_notificar(self):
        self.activar_telegram(desde_ms=0)
        self.escribir_estado(questions=[self.question])
        self.proyectar()
        canales.cambiar("apagar", "telegram", por="menu", home=self.tmp)
        self.escribir_estado(questions=[dict(self.question, msg_id="msg_nueva")],
                             closed_questions={"msg_farol": {"reason": "answered"}})
        self.proyectar()
        self.assertEqual([m for m, _ in self.calls], ["sendMessage", "editMessageText"])
        self.assertIn("respondida", self.calls[-1][1]["text"])

    def test_latido_lleva_contrato_2(self):
        bot.guardar_latido(self.latido_path)
        self.assertEqual(self.latido_path.read_text().splitlines()[1:], ["contrato 2"])

    def test_otro_chat_ignorado_y_token_fuera_del_log(self):
        id_ = self.activar_telegram("telegram")
        with patch.object(bot, "CANAL", SCRIPTS / "canal"), patch.dict(os.environ, {"HOME": str(self.tmp)}):
            self.atender(self.callback(f"a:{id_}:si", chat=CHAT+1, sender=CHAT+1), {})
            self.atender(self.mensaje("/canal apagar telegram", update_id=11, chat=CHAT+1, sender=CHAT+1), {})
        self.assertEqual(canales.leer(self.tmp).activos["telegram"].anteriores, "pendiente")
        self.assertEqual(self.calls, [])
        self.assertNotIn(TOKEN, self.stderr.getvalue())

    def test_publica_solo_con_canal_telegram(self):
        self.escribir_estado(questions=[self.question])
        for caso, valor in (
            ("panel", "panel\n"),
            ("bot", "bot\n"),
            ("sin archivo", None),
            ("sin_lf", "telegram"),
            ("crlf", "telegram\r\n"),
            ("desconocido", "otro\n"),
            ("vacio", ""),
            ("solo_lf", "\n"),
        ):
            with self.subTest(caso=caso):
                if valor is None:
                    self.canal_path.unlink(missing_ok=True)
                else:
                    self.escribir_canal(valor)
                self.proyectar()
                self.assertEqual(self.calls, [])
                self.assertEqual(self.mapa["messages"], {})

        self.canal_path.unlink(missing_ok=True)
        self.canal_path.mkdir()
        self.proyectar()
        self.assertEqual(self.calls, [])
        # Solo la lectura del ciclo (registrar=True) registra el fallo; proyectar ya no.
        self.assertIsNone(bot.leer_canal(self.tmp, registrar=True))
        events = [json.loads(line) for line in self.stderr.getvalue().splitlines()]
        self.assertTrue(any(e["operation"] == "leer canal" for e in events))
        self.canal_path.rmdir()

        self.escribir_canal("telegram\n")
        self.proyectar()
        self.assertEqual([method for method, _ in self.calls], ["sendMessage"])
        self.assertEqual(len(self.mapa["messages"]), 1)

    def test_cambio_a_telegram_publica_abiertas_en_proximo_ciclo_sin_duplicar(self):
        otra = dict(self.question, msg_id="msg_otra", question="¿Otra?")
        self.escribir_estado(questions=[self.question])
        self.proyectar()
        self.escribir_canal("bot\n")
        self.escribir_estado(questions=[self.question, otra])
        self.proyectar()
        self.assertEqual([method for method, _ in self.calls], ["sendMessage"])
        self.escribir_canal("telegram\n")
        self.proyectar()
        self.assertEqual([method for method, _ in self.calls], ["sendMessage", "sendMessage"])
        self.assertEqual({e["msg_id"] for e in self.mapa["messages"].values()}, {"msg_farol", "msg_otra"})

    def test_cambio_de_canal_durante_lote_corta_lo_no_empezado(self):
        q2 = dict(self.question, msg_id="msg_2", question="¿Segunda?")
        q3 = dict(self.question, msg_id="msg_3", question="¿Tercera?")
        self.escribir_estado(questions=[self.question, q2, q3])
        real = self.api.llamar

        def llamar(method, **params):
            res = real(method, **params)
            if method == "sendMessage":
                self.escribir_canal("bot\n")
            return res

        with patch.object(self.api, "llamar", side_effect=llamar):
            self.proyectar()
        self.assertEqual([method for method, _ in self.calls], ["sendMessage"])
        self.assertEqual({e["msg_id"] for e in self.mapa["messages"].values()}, {"msg_farol"})

    def test_cambio_durante_retry_after_corta_envio_y_aviso_sin_marcar(self):
        self.escribir_estado(questions=[self.question])
        self.proyectar()
        nueva = dict(self.question, msg_id="msg_nueva", question="¿Nueva?")
        self.escribir_estado(questions=[nueva], closed_questions={"msg_farol": {"reason": "answered"}})
        real = self.api.llamar

        def llamar(method, **params):
            if method == "editMessageText":
                self.api_response = 429, {"ok": False, "description": "Too Many Requests",
                                          "parameters": {"retry_after": 10}}
            try:
                return real(method, **params)
            finally:
                self.api_response = None

        with patch.object(self.api, "llamar", side_effect=llamar), \
                patch.object(bot, "time", Mock(
                    wraps=time,
                    monotonic=Mock(return_value=100),
                    sleep=Mock(side_effect=lambda _: self.escribir_canal("panel\n")),
                )):
            self.proyectar()
        self.assertEqual([method for method, _ in self.calls], ["sendMessage", "editMessageText"])
        self.assertEqual({e["msg_id"] for e in self.mapa["messages"].values()}, {"msg_farol"})

        self.calls.clear()
        self.mapa["messages"].clear()
        self.escribir_canal("telegram\n")
        q2 = dict(self.question, msg_id="msg_q2", question="¿Q2?")
        self.escribir_estado(questions=[nueva, q2])
        self.api._esperar_hasta = 0

        def llamar_429(method, **params):
            if method == "sendMessage" and params["text"].endswith("¿Nueva?"):
                self.api_response = 429, {"ok": False, "description": "Too Many Requests",
                                          "parameters": {"retry_after": 5}}
            try:
                return real(method, **params)
            finally:
                self.api_response = None

        with patch.object(self.api, "llamar", side_effect=llamar_429), \
                patch.object(bot, "time", Mock(
                    wraps=time,
                    monotonic=Mock(return_value=100),
                    sleep=Mock(side_effect=lambda _: self.escribir_canal("bot\n")),
                )):
            self.proyectar()
        self.assertEqual([method for method, _ in self.calls], ["sendMessage"])
        self.assertNotIn("msg_q2", {e["msg_id"] for e in self.mapa["messages"].values()})

    def test_aviso_error_lectura_respeta_canal_y_retry_after_sin_marcar_avisado(self):
        self.escribir_canal("panel\n")
        current_time = 0
        polls = 0
        avisos_tras_poll = []
        real = self.api.llamar

        def llamar(method, **params):
            nonlocal polls, current_time
            if method == "sendMessage":
                avisos_tras_poll.append(polls)
            if method != "getUpdates":
                return real(method, **params)
            polls += 1
            if polls == 1:
                current_time = 30
                self.escribir_canal("telegram\n")
                self.api._esperar_hasta = current_time + 8
                return {"result": []}
            if polls == 2:
                current_time = 60
                self.escribir_canal("telegram\n")
                return {"result": []}
            raise KeyboardInterrupt

        sleeps = []

        def on_sleep(seconds):
            sleeps.append(seconds)
            if polls == 1:
                self.escribir_canal("bot\n")

        with patch.dict(os.environ, {"FIXTURE_FAIL": "repo list"}), \
                patch.object(bot, "time", Mock(
                    wraps=time,
                    monotonic=Mock(side_effect=lambda: current_time),
                    sleep=Mock(side_effect=on_sleep),
                )):
            try:
                self.correr_main(llamar)
            except KeyboardInterrupt:
                pass
        self.assertEqual(sleeps, [8])
        notices = [params["text"] for method, params in self.calls if method == "sendMessage"]
        self.assertEqual(notices, [bot.ORCA_NO_DISPONIBLE])
        # Sale en el ciclo posterior al segundo poll, no en el que esperó el retry_after con canal bot.
        self.assertEqual(avisos_tras_poll, [2])

    def test_con_otro_canal_lo_publicado_responde_mas_toques_ediciones_y_cierres(self):
        libre = dict(self.question, msg_id="msg_libre", options=[], recommended=None, summary="")
        self.escribir_estado(questions=[self.question, libre])
        self.preparar_reply()
        self.proyectar()
        self.escribir_canal("bot\n")
        nueva = dict(self.question, msg_id="msg_nueva", question="¿No publicar?")
        self.escribir_estado(questions=[self.question, libre, nueva])
        self.proyectar()
        self.assertEqual([method for method, _ in self.calls], ["sendMessage", "sendMessage"])

        self.atender(self.callback("m", update_id=10, message_id=1), self.leer())
        self.assertEqual(self.calls[-2][0], "editMessageText")
        self.assertIn(self.question["summary"], self.calls[-2][1]["text"])
        self.assertEqual(self.calls[-1][0], "answerCallbackQuery")

        self.escribir_estado(conflicts=[self.question], questions=[libre, nueva])
        self.proyectar()
        self.assertEqual(self.calls[-1][0], "editMessageText")
        self.assertIn("conflicto", self.calls[-1][1]["text"])

        self.escribir_estado(questions=[self.question, libre, nueva])
        self.proyectar()
        self.assertEqual(self.calls[-1][0], "editMessageText")
        self.assertEqual(self.calls[-1][1]["reply_markup"]["inline_keyboard"][0][0]["text"], "a) Listar")

        def responder_cerrando():
            self.atender(self.callback("r:1", update_id=11, message_id=1), self.leer())

        real_ejecutar = bot.ejecutar

        def ejecutar_y_cerrar(*args, **kwargs):
            res = real_ejecutar(*args, **kwargs)
            if len(args[0]) >= 2 and args[0][:2] == [str(self.orca), "orchestration"]:
                self.escribir_estado(questions=[libre, nueva],
                                     closed_questions={"msg_farol": {"reason": "answered"}})
            return res

        with patch.object(bot, "ejecutar", side_effect=ejecutar_y_cerrar):
            responder_cerrando()
        self.assertEqual(self.calls[-1][0], "editMessageText")
        self.assertIn("respondida", self.calls[-1][1]["text"])
        self.assertEqual([m for m, _ in self.calls].count("sendMessage"), 2)

        self.escribir_estado(questions=[dict(libre, question="¿Cambiada?"), nueva])
        self.proyectar()
        self.assertEqual(self.calls[-1][0], "editMessageText")
        self.assertIn("actualizada", self.calls[-1][1]["text"])
        self.assertEqual([m for m, _ in self.calls].count("sendMessage"), 2)

        libre_nuevo = dict(libre, msg_id="msg_libre_2", question="¿Libre 2?")
        self.escribir_canal("telegram\n")
        self.escribir_estado(questions=[libre_nuevo])
        self.proyectar()
        self.escribir_canal("bot\n")
        self.escribir_estado(questions=[libre_nuevo, nueva])
        self.atender(self.mensaje("respuesta libre", reply_to=3, update_id=12), self.leer())
        self.assertEqual(len(self.replies()), 2)
        self.assertEqual([m for m, _ in self.calls].count("sendMessage"), 3)

    def test_reproyeccion_mas_sin_mensaje_no_republica_en_otro_canal(self):
        self.escribir_estado(questions=[self.question])
        self.proyectar()
        self.escribir_canal("panel\n")
        real = self.api.llamar

        def llamar(method, **params):
            if method == "editMessageText":
                self.api_response = 400, {"ok": False, "description": "Bad Request: message to edit not found"}
            try:
                return real(method, **params)
            finally:
                self.api_response = None

        with patch.object(self.api, "llamar", side_effect=llamar):
            self.atender(self.callback("m", update_id=10, message_id=1), self.leer())
        self.assertEqual([m for m, _ in self.calls], ["sendMessage", "editMessageText", "answerCallbackQuery"])
        self.assertNotIn(f"{CHAT}:1", self.mapa["messages"])

    def test_latido_se_reescribe_solo_tras_ciclo_sin_errores_de_telegram(self):
        self.escribir_canal("panel\n")
        current_time = 0
        polls = 0
        real = self.api.llamar
        mtimes = []

        def llamar(method, **params):
            nonlocal polls, current_time
            if method != "getUpdates":
                return real(method, **params)
            polls += 1
            if polls == 1:
                mtimes.append(self.latido_path.stat().st_mtime_ns)
                current_time = 30
                self.escribir_canal("telegram\n")
                self.escribir_estado(questions=[self.question])
                self.api_response = 500, {"ok": False, "description": "Internal Server Error"}
                try:
                    return real(method, **params)
                finally:
                    self.api_response = None
            if polls == 2:
                # El ciclo t=30 corrió con fallos_polling > 0 (y sendMessage 500 si intentó): no actualiza latido.
                mtimes.append(self.latido_path.stat().st_mtime_ns)
                return {"result": []}
            if polls == 3:
                time.sleep(0.01)
                current_time = 60
                return {"result": []}
            if polls == 4:
                mtimes.append(self.latido_path.stat().st_mtime_ns)
                raise KeyboardInterrupt
            raise KeyboardInterrupt

        def on_llamar(method, **params):
            if method == "sendMessage" and polls < 2:
                self.api_response = 500, {"ok": False, "description": "Internal Server Error"}
                try:
                    return real(method, **params)
                finally:
                    self.api_response = None
            return llamar(method, **params)

        with patch.object(os, "replace", wraps=os.replace) as replace, \
                patch.object(bot, "time", Mock(
                    wraps=time,
                    monotonic=Mock(side_effect=lambda: current_time),
                    sleep=Mock(),
                )):
            try:
                self.correr_main(on_llamar)
            except KeyboardInterrupt:
                pass
            latido_replaces = [call for call in replace.call_args_list
                               if Path(call.args[1]) == self.latido_path and Path(call.args[0]) != self.latido_path]
            self.assertEqual(len(latido_replaces), 2)
        self.assertEqual(mtimes[0], mtimes[1])
        self.assertGreater(mtimes[2], mtimes[1])

    def test_latido_omite_si_atender_tuvo_error_telegram(self):
        self.escribir_estado(questions=[self.question])
        self.proyectar()
        self.escribir_canal("panel\n")
        current_time = 0
        polls = 0
        mtimes = []
        real = self.api.llamar

        def llamar(method, **params):
            nonlocal polls, current_time
            if method == "getUpdates":
                polls += 1
                if polls == 1:
                    mtimes.append(self.latido_path.stat().st_mtime_ns)
                    return {"result": [self.mensaje("hola", update_id=10)]}
                if polls == 2:
                    current_time = 30
                    return {"result": []}
                if polls == 3:
                    mtimes.append(self.latido_path.stat().st_mtime_ns)
                    time.sleep(0.01)
                    current_time = 60
                    return {"result": []}
                if polls == 4:
                    mtimes.append(self.latido_path.stat().st_mtime_ns)
                    raise KeyboardInterrupt
            if method == "sendMessage" and polls == 1:
                self.api_response = 500, {"ok": False, "description": "Internal Server Error"}
                try:
                    return real(method, **params)
                finally:
                    self.api_response = None
            return real(method, **params)

        with patch.object(bot, "time", Mock(wraps=time, monotonic=Mock(side_effect=lambda: current_time))):
            try:
                self.correr_main(llamar)
            except KeyboardInterrupt:
                pass
        self.assertEqual(mtimes[0], mtimes[1])
        self.assertGreater(mtimes[2], mtimes[1])

    def test_comando_canal_autorizado_y_rechazo_de_otro_chat(self):
        self.escribir_canal("panel\n")
        canal_log = self.tmp / "canal.log"
        # Funciona con otro canal elegido e incluso sin lecturas de Orca.
        self.atender(self.mensaje("/canal", update_id=10), {})
        self.atender(self.mensaje("/canal bot", update_id=11), None)
        self.atender(self.mensaje("/canal@MiBot telegram", update_id=12), {})
        self.atender(self.mensaje("/canal invalido", update_id=13), {})
        with patch.dict(os.environ, {"CANAL_FIXTURE_MODE": "error"}):
            self.atender(self.mensaje("/canal", update_id=14), {})

        # Otros chats y remitentes no cambian nada ni responden, y registran rechazo sin texto.
        self.atender(self.mensaje("/canal bot secreto_chat", update_id=15, chat=999, sender=999), {})
        self.atender(self.mensaje("/canal panel secreto_rem", update_id=16, chat=CHAT, sender=999), {})
        self.atender(self.mensaje("/canal telegram secreto_grp", update_id=17, chat=-100, sender=CHAT), {})

        sent = [params["text"] for method, params in self.calls if method == "sendMessage"]
        self.assertEqual(sent, [
            "Canal: panel (entrega)",
            "panel -> bot",
            "panel -> telegram",
            "Uso: canal [--json] [panel|bot|telegram]",
            "No se pudo leer el canal.",
        ])
        logged_calls = [json.loads(line) for line in canal_log.read_text().splitlines()]
        self.assertEqual(logged_calls, [args + ["--por", "telegram"] for args in
                                        ([], ["bot"], ["telegram"], ["invalido"], [])])
        events = [json.loads(line) for line in self.stderr.getvalue().splitlines()]
        rechazos = [e for e in events if e["operation"] == "comando /canal" and e["code"] == "unauthorized_chat"]
        self.assertEqual(len(rechazos), 3)
        for secreto in ("secreto_chat", "secreto_rem", "secreto_grp"):
            self.assertNotIn(secreto, self.stderr.getvalue())

    def test_comando_canal_manda_al_chat_solo_lineas_de_usuario_y_loguea_el_resto(self):
        casos = (
            ("error_con_evento", "No se pudo leer el canal.", 1),
            ("traceback", "No se pudo consultar o cambiar el canal.", 1),
            ("exit3", "No se pudo consultar o cambiar el canal.", 3),
            ("ok_con_evento", "Canal: panel (entrega)", 0),
        )
        for n, (modo, esperado, rc) in enumerate(casos):
            with self.subTest(modo=modo), patch.dict(os.environ, {"CANAL_FIXTURE_MODE": modo}):
                self.calls.clear()
                self.stderr.truncate(0)
                self.stderr.seek(0)
                self.atender(self.mensaje("/canal", update_id=10 + n), {})
                sent = [params["text"] for method, params in self.calls if method == "sendMessage"]
                self.assertEqual(sent, [esperado])
                events = [json.loads(line) for line in self.stderr.getvalue().splitlines()
                          if line.startswith("{")]
                if modo != "traceback":
                    self.assertIn("canal", [e.get("event") for e in events])
                comando, = [e for e in events if e["operation"] == "comando /canal"]
                self.assertEqual(comando.get("returncode"), rc)
                self.assertNotIn("SECRET", self.stderr.getvalue())

    def test_comando_canal_con_el_script_real_y_home_temporal(self):
        real = TESTS.parent / "skills/supervisar/scripts/canal"
        with patch.object(bot, "CANAL", real), patch.dict(os.environ, {"HOME": str(self.tmp)}):
            self.atender(self.mensaje("/canal panel", update_id=10), {})
            archivo = self.canal_path.with_name("canales.json")
            guardado = archivo.read_bytes()
            self.assertEqual(json.loads(guardado)["version"], 2)
            self.assertEqual(self.canal_path.read_text(), "panel\n")
            self.canal_path.write_text("whatsapp\n", encoding="utf-8")
            self.atender(self.mensaje("/canal", update_id=11), {})
        enviados = [params["text"] for method, params in self.calls if method == "sendMessage"]
        self.assertIn("telegram → panel", enviados[0])
        self.assertIn("Canales: panel", enviados[1])
        self.assertIn("Aviso: una skill vieja modificó el archivo canal.", enviados[1])
        estado = canales.leer(self.tmp)
        self.assertEqual(set(estado.activos), {"panel"})
        self.assertTrue(estado.canal_viejo)
        self.assertEqual(estado.origen, "json")
        self.assertEqual(archivo.read_bytes(), guardado)
        self.assertEqual(self.canal_path.read_text(encoding="utf-8"), "whatsapp\n")

    def test_latido_se_escribe_aunque_un_mensaje_falle_con_4xx_persistente(self):
        self.escribir_estado(questions=[self.question])
        existe_en_el_poll = []
        real = self.api.llamar

        def llamar(method, **params):
            if method == "getUpdates":
                existe_en_el_poll.append(self.latido_path.exists())
                raise KeyboardInterrupt
            if method == "sendMessage":
                self.api_response = (400, {"ok": False, "description": "Bad Request: chat not found"})
            try:
                return real(method, **params)
            finally:
                self.api_response = None

        try:
            self.correr_main(llamar)
        except KeyboardInterrupt:
            pass
        self.assertIn("sendMessage", [m for m, _ in self.calls])
        self.assertEqual(existe_en_el_poll, [True])

    def test_latido_no_se_escribe_si_el_envio_falla_con_5xx(self):
        self.escribir_estado(questions=[self.question])
        existe_en_el_poll = []
        real = self.api.llamar

        def llamar(method, **params):
            if method == "getUpdates":
                existe_en_el_poll.append(self.latido_path.exists())
                raise KeyboardInterrupt
            if method == "sendMessage":
                self.api_response = (500, {"ok": False, "description": "Internal Server Error"})
            try:
                return real(method, **params)
            finally:
                self.api_response = None

        try:
            self.correr_main(llamar)
        except KeyboardInterrupt:
            pass
        self.assertEqual(existe_en_el_poll, [False])

    def test_latido_no_se_escribe_si_el_envio_falla_con_403(self):
        self.escribir_estado(questions=[self.question])
        existe_en_el_poll = []
        real = self.api.llamar

        def llamar(method, **params):
            if method == "getUpdates":
                existe_en_el_poll.append(self.latido_path.exists())
                raise KeyboardInterrupt
            if method == "sendMessage":
                self.api_response = (403, {"ok": False, "description": "Forbidden: bot was blocked by the user"})
            try:
                return real(method, **params)
            finally:
                self.api_response = None

        try:
            self.correr_main(llamar)
        except KeyboardInterrupt:
            pass
        self.assertEqual(existe_en_el_poll, [False])

    def test_canal_invalido_se_registra_una_vez_por_ciclo(self):
        otro = self.crear_repo("estacion", "run_estacion")
        self.escribir_repos(self.repo, otro)
        self.escribir_estado(questions=[self.question])
        self.escribir_estado(otro, questions=[self.question])
        self.escribir_canal("whatsapp\n")

        def llamar(method, **params):
            if method == "getUpdates":
                raise KeyboardInterrupt
            return {"result": {"is_bot": True, "id": 12}}

        try:
            self.correr_main(llamar)
        except KeyboardInterrupt:
            pass
        invalidos = [line for line in self.stderr.getvalue().splitlines() if '"invalid_canal"' in line]
        self.assertEqual(len(invalidos), 1)

    def test_leer_canal_no_bloquea_con_un_fifo_ni_acepta_no_regulares(self):
        self.canal_path.unlink()
        for archivo in (self.canal_path, self.canal_path.with_name("canales.json")):
            with self.subTest(archivo=archivo.name):
                os.mkfifo(archivo)
                self.assertIsNone(bot.leer_canal(self.tmp, registrar=True))
                self.assertIn('"not_regular_file"', self.stderr.getvalue())
                archivo.unlink()
                archivo.mkdir()
                self.assertIsNone(bot.leer_canal(self.tmp))
                archivo.rmdir()

    def test_from_run_es_la_marca_del_canal_telegram(self):
        self.escribir_estado(questions=[self.question])
        self.preparar_reply()
        lecturas = self.leer()
        self.proyectar()
        self.atender(self.callback(), lecturas)

        replies = self.replies()
        self.assertEqual(len(replies), 1)
        reply_args = replies[0]
        self.assertEqual(reply_args[reply_args.index("--from") + 1], "run:run_farol")
        self.assertFalse((self.repo / ".git/supervisar/respuestas.jsonl").exists())

        mensajes = [
            {
                "id": "msg_farol",
                "subject": "pregunta: ¿Exportar?",
                "body": "opciones: a) Listar · b) Exportar",
                "from_handle": "term_orq",
                "to_handle": "run:run_farol",
                "created_at": "2026-12-14T10:00:00Z",
            },
            {
                "id": "msg_reply",
                "subject": "Re: pregunta: ¿Exportar?",
                "body": (self.tmp / "reply.txt").read_text(),
                "from_handle": reply_args[reply_args.index("--from") + 1],
                "to_handle": "run:run_orq",
                "thread_id": "msg_farol",
                "created_at": "2026-12-14T10:01:00Z",
            },
        ]
        analisis = medidas.analizar_preguntas(mensajes)
        self.assertEqual(analisis["por_canal"]["telegram"], 1)
        self.assertEqual(analisis["respuestas_denis"], 1)
