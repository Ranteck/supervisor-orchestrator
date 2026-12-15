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

    def callback(self, data="r:1", *, update_id=10, message_id=1, chat=CHAT, sender=CHAT):
        return {"update_id": update_id, "callback_query": {
            "id": str(update_id), "data": data, "from": {"id": sender},
            "message": {"message_id": message_id, "chat": {"id": chat}},
        }}

    def mensaje(self, text, reply_to=None, update_id=10):
        message = {"from": {"id": CHAT}, "chat": {"id": CHAT}, "text": text}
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
                          if entry["project"] == str(other))
        update = self.callback(message_id=message_id)
        self.atender(update, lecturas)
        self.atender(update, lecturas)
        self.assertEqual(self.replies(), [[
            "orchestration", "reply", "--id", "msg_farol", "--from", "run:run_estacion", "--body-file", "-",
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
                         {str(self.repo), str(other)})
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
                stack.enter_context(patch("time.monotonic", side_effect=monotonic))
            bot.main()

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
