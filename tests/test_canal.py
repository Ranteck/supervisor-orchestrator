from contextlib import redirect_stderr
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch


TESTS = Path(__file__).resolve().parent
SCRIPT = TESTS.parent / "skills/supervisar/scripts/canal"
SPEC = importlib.util.spec_from_loader(
    "canal_cli", importlib.machinery.SourceFileLoader("canal_cli", str(SCRIPT))
)
canal_mod = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = canal_mod
SPEC.loader.exec_module(canal_mod)


class CanalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.bin_dir = self.tmp / "bin"
        self.bin_dir.mkdir()
        self.fake_orca = self.bin_dir / "orca"
        self.orca_response_file = self.tmp / "orca_chats.json"
        self.orca_mode_file = self.tmp / "orca_mode.txt"
        self.orca_mode_file.write_text("ok", encoding="utf-8")
        self._write_fake_orca(chats=[{
            "id": "chat_home_1",
            "title": "Home",
            "lastActivityAt": 1797445161133,
            "home": True,
            "homeOf": "owner",
            "self": False,
            "closed": False,
        }])

    def _write_fake_orca(self, *, chats=None):
        payload = {"id": "req_fake_1", "ok": True, "result": {"bot": "Supervisor", "chats": chats or []}}
        self.orca_response_file.write_text(json.dumps(payload), encoding="utf-8")
        self.fake_orca.write_text(
            "#!/usr/bin/env python3\n"
            "import os, sys\n"
            "from pathlib import Path\n"
            "mode = Path(os.environ['FAKE_ORCA_MODE']).read_text(encoding='utf-8').strip()\n"
            "if sys.argv[1:] != ['bot', 'chats', '--bot', 'Supervisor', '--json']:\n"
            "    sys.stderr.write('unexpected args\\n')\n"
            "    sys.exit(2)\n"
            "if mode == 'fail_secret':\n"
            "    sys.stdout.write('{\"id\":\"req_err_1\",\"ok\":false,\"error\":{\"code\":\"daemon_unreachable\"}}\\n')\n"
            "    sys.stderr.write('SECRET_TOKEN_XYZ\\n')\n"
            "    sys.exit(1)\n"
            "if mode == 'bad_json':\n"
            "    sys.stdout.write('{not-json\\n')\n"
            "    sys.exit(0)\n"
            "if mode == 'malformed_row':\n"
            "    sys.stdout.write('{\"ok\":true,\"result\":{\"chats\":[{\"id\":123}]}}\\n')\n"
            "    sys.exit(0)\n"
            "sys.stdout.write(Path(os.environ['FAKE_ORCA_RESP']).read_text(encoding='utf-8'))\n",
            encoding="utf-8",
        )
        self.fake_orca.chmod(0o755)

    def _run_canal(self, *args):
        env = dict(
            os.environ,
            HOME=str(self.home),
            PATH=f"{self.bin_dir}:{os.environ.get('PATH', '')}",
            FAKE_ORCA_RESP=str(self.orca_response_file),
            FAKE_ORCA_MODE=str(self.orca_mode_file),
        )
        return subprocess.run(
            [str(SCRIPT), *args],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    @staticmethod
    def _eventos(stderr):
        return [json.loads(l) for l in stderr.splitlines() if l.startswith("{")]

    @staticmethod
    def _lineas_usuario(stderr):
        return [l for l in stderr.splitlines() if not l.startswith("{")]

    @property
    def canal_file(self):
        return self.home / ".local/state/supervisar/canal"

    @property
    def latido_file(self):
        return self.home / ".local/state/supervisar/telegram/latido"

    def _escribir_latido(self, edad_segundos):
        self.latido_file.parent.mkdir(parents=True, exist_ok=True)
        self.latido_file.write_text("contrato 2\n", encoding="utf-8")
        instante = time.time() - edad_segundos
        os.utime(self.latido_file, (instante, instante))

    @property
    def canales_file(self):
        return self.canal_file.with_name("canales.json")

    def _estado(self):
        return json.loads(self.canales_file.read_text())

    def _cambio(self, *args):
        res = self._run_canal(*args, "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)

    def test_migra_palabra_a_json_y_deja_canal_en_panel(self):
        self.canal_file.parent.mkdir(parents=True)
        self.canal_file.write_text("bot\n")
        self.assertEqual(self._cambio("prender", "telegram")["activos"], ["bot", "telegram"])
        self.assertEqual(self._estado()["version"], 2)
        self.assertEqual(self._estado()["activos"]["bot"]["anteriores"], "no")
        self.assertEqual(self._estado()["activos"]["bot"]["desde_ms"], 0)
        self.assertEqual(self.canal_file.read_text(), "panel\n")

    def test_migracion_interrumpida_entre_archivos_se_recupera(self):
        import canales
        self.canal_file.parent.mkdir(parents=True)
        for palabra in ("panel", "bot", "telegram", None):
            with self.subTest(palabra=palabra):
                self.canales_file.unlink(missing_ok=True)
                self.canal_file.unlink(missing_ok=True)
                if palabra:
                    self.canal_file.write_text(palabra + "\n")
                real = canales._escribir_atomico

                def interrumpir(objetivo, contenido):
                    if objetivo == self.canal_file:
                        raise OSError(28, "lleno")
                    real(objetivo, contenido)

                with patch.object(canales, "_escribir_atomico", side_effect=interrumpir), self.assertRaises(OSError):
                    canales.cambiar("prender", "telegram", por="menu", home=self.home)
                guardado = canales.leer(self.home)
                self.assertEqual(set(guardado.activos), {palabra or "panel", "telegram"})
                recuperado = canales.cambiar("prender", "telegram", por="menu", home=self.home)
                self.assertEqual(recuperado.activos, guardado.activos)
                self.assertFalse(canales.leer(self.home).canal_viejo)

    def test_prender_y_apagar_solo_ese(self):
        self._cambio("prender", "bot")
        self._cambio("prender", "telegram")
        antes = self._estado()["activos"]
        self._cambio("prender", "bot")
        self.assertEqual(self._estado()["activos"], antes)
        self._cambio("apagar", "bot")
        self.assertEqual(self._estado()["activos"], {c: antes[c] for c in ("panel", "telegram")})

    def test_usa_x_deja_solo_x_y_conserva_su_activacion(self):
        self._cambio("prender", "bot", "--por", "menu")
        antes = self._estado()["activos"]["bot"]
        self._cambio("bot")
        self.assertEqual(self._estado()["activos"], {"bot": antes})

    def test_todo_apagado_es_valido(self):
        self.assertEqual(self._cambio("apagar", "panel")["activos"], [])
        self.assertEqual(self._cambio()["entrega"], {})
        self.assertEqual(self._estado()["activos"], {})

    def test_prender_externo_queda_pendiente_y_panel_no(self):
        self._cambio("apagar", "panel")
        self._cambio("prender", "panel")
        data = self._cambio("prender", "telegram", "--por", "menu")
        act = self._estado()["activos"]
        self.assertEqual(act["panel"]["anteriores"], "no")
        self.assertEqual(act["telegram"]["anteriores"], "pendiente")
        self.assertRegex(act["telegram"]["id"], r"^[0-9a-f]{32}$")
        self.assertGreater(act["telegram"]["desde_ms"], 0)
        self.assertEqual(data["pendientes"], [{"canal": "telegram", "id": act["telegram"]["id"], "por": "menu"}])

    def test_anteriores_vigente_se_guarda_y_no_prende(self):
        self._cambio("prender", "telegram")
        antes = self._estado()["activos"]["telegram"]
        data = self._cambio("anteriores", "telegram", antes["id"], "si")
        self.assertEqual(self._estado()["activos"]["telegram"], dict(antes, anteriores="si"))
        self.assertEqual(data["pendientes"], [])
        self.assertEqual(self._run_canal("anteriores", "telegram", antes["id"], "no").returncode, 3)
        self._cambio("prender", "bot")
        bot = self._estado()["activos"]["bot"]
        self._cambio("anteriores", "bot", bot["id"], "no")
        self.assertEqual(self._estado()["activos"]["bot"], dict(bot, anteriores="no"))
        self.assertEqual(self._cambio()["pendientes"], [])

    def test_anteriores_de_otra_activacion_sale_3_vencida(self):
        self._cambio("prender", "telegram")
        viejo = self._estado()["activos"]["telegram"]["id"]
        self._cambio("apagar", "telegram")
        self.assertEqual(self._run_canal("anteriores", "telegram", viejo, "si").returncode, 3)
        self._cambio("prender", "telegram")
        antes = self.canales_file.read_bytes()
        res = self._run_canal("anteriores", "telegram", viejo, "si")
        self.assertEqual(res.returncode, 3)
        self.assertIn("venció", res.stderr)
        self.assertEqual(self.canales_file.read_bytes(), antes)

    def test_dos_procesos_a_la_vez_no_pierden_cambios(self):
        from concurrent.futures import ThreadPoolExecutor
        for _ in range(4):
            self._cambio("panel")
            with ThreadPoolExecutor(2) as pool:
                results = list(pool.map(lambda c: self._run_canal("prender", c), ["bot", "telegram"]))
            self.assertEqual([r.returncode for r in results], [0, 0])
            self.assertEqual(set(self._estado()["activos"]), {"panel", "bot", "telegram"})

    def test_json_invalido_sale_4_sin_reescribir(self):
        self.canal_file.parent.mkdir(parents=True)
        self.canal_file.write_text("bot\n")
        act = {"id": "a" * 32, "desde_ms": 1, "anteriores": "pendiente", "por": "menu"}
        invalidos = [
            b"{", b'{"version":3,"activos":{}}', b'{"version":2,"activos":{"bot":{}}}', b'{"version":2,"activos":{},"extra":true}',
            *(json.dumps({"version": 2, "activos": {c: a}}).encode()
              for c, a in [
                  ("panel", act), ("whatsapp", act), ("bot", dict(act, desde_ms=True)),
                  ("bot", dict(act, id="no-uuid")), ("bot", dict(act, por="otro")),
                  ("bot", dict(act, extra="ignorar")), ("bot", dict(act, anteriores="yes")),
              ]),
        ]
        for raw in invalidos:
            self.canales_file.write_bytes(raw)
            for args in (("--json",), ("prender", "telegram")):
                self.assertEqual(self._run_canal(*args).returncode, 4)
                self.assertEqual(self.canales_file.read_bytes(), raw)
                self.assertEqual(self.canal_file.read_text(), "bot\n")

    def test_json_grande_invalido(self):
        self.canal_file.parent.mkdir(parents=True)
        raw = b'{"version":2,"activos":{}}' + b" " * 4096
        self.canales_file.write_bytes(raw)
        self.assertNotEqual(self._run_canal().returncode, 0)
        self.assertEqual(self.canales_file.read_bytes(), raw)

    def test_json_invalido_se_recupera_solo_con_usar(self):
        self.canal_file.parent.mkdir(parents=True)
        self.canales_file.write_text("{")
        self.canal_file.write_text("telegram\n")
        for args in ((), ("prender", "bot"), ("apagar", "bot"),
                     ("anteriores", "bot", "a" * 32, "si")):
            self.assertEqual(self._run_canal(*args).returncode, 4)
            self.assertEqual(self.canales_file.read_text(), "{")
        self._cambio("panel")
        self.assertEqual(set(self._estado()["activos"]), {"panel"})
        self.assertEqual(self.canal_file.read_text(), "panel\n")

    def test_legado_ausente_no_es_escritura_vieja(self):
        self._cambio("prender", "telegram")
        self.canal_file.unlink()
        self.assertFalse(self._cambio()["canal_viejo"])

    def test_apagar_corrige_legado_escrito_por_skill_vieja(self):
        self._cambio("prender", "telegram")
        self.canal_file.write_text("telegram\n")
        self._cambio("apagar", "telegram")
        self.assertEqual(self.canal_file.read_text(), "panel\n")

    def test_canal_viejo_reescrito_se_avisa(self):
        self._cambio("prender", "telegram")
        self.canal_file.write_text("bot\n")
        data = self._cambio()
        self.assertTrue(data["canal_viejo"])
        self.assertEqual(set(data["activos"]), {"panel", "telegram"})
        self.assertEqual(self.canal_file.read_text(), "bot\n")
        self.assertIn("skill vieja", self._run_canal().stdout)

    def test_telegram_sin_contrato_2_no_entrega(self):
        self._escribir_latido(0)
        self.latido_file.write_text("2026-12-17T00:00:00+00:00\n")
        data = self._cambio("telegram")
        self.assertEqual(data["entrega"]["telegram"]["estado"], "no")

    def test_sin_archivo_devuelve_panel_por_defecto_sin_crear_archivo(self):
        res = self._run_canal()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self._lineas_usuario(res.stderr), [])
        self.assertEqual([e["event"] for e in self._eventos(res.stderr)], ["canal"])
        self.assertIn("panel", res.stdout)
        self.assertIn("por defecto", res.stdout)
        self.assertIn("sí", res.stdout)
        self.assertFalse(self.canal_file.exists())

        res_json = self._run_canal("--json")
        self.assertEqual(res_json.returncode, 0, res_json.stderr)
        self.assertEqual(self._lineas_usuario(res_json.stderr), [])
        self.assertEqual([e["event"] for e in self._eventos(res_json.stderr)], ["canal"])
        data = json.loads(res_json.stdout)
        self.assertEqual(set(data), {"activos", "origen", "entrega", "pendientes", "canal_viejo"})
        self.assertEqual(data["activos"], ["panel"])
        self.assertEqual(data["origen"], "defecto")
        self.assertEqual(data["entrega"]["panel"]["estado"], "si")
        self.assertTrue(data["entrega"]["panel"]["motivo"])

    def test_guardar_y_releer_desde_otro_proceso(self):
        self._escribir_latido(10)
        res_set = self._run_canal("telegram")
        self.assertEqual(res_set.returncode, 0, res_set.stderr)
        self.assertIn("panel (por defecto) → telegram", res_set.stdout)
        self.assertIn("todos los proyectos y perfiles", res_set.stdout)
        self.assertIn("sí", res_set.stdout)
        self.assertEqual(self.canal_file.read_bytes(), b"panel\n")
        self.assertEqual([p.name for p in self.canal_file.parent.iterdir() if p.name.startswith(".canal")], [])

        res_get = self._run_canal()
        self.assertEqual(res_get.returncode, 0, res_get.stderr)
        self.assertIn("telegram", res_get.stdout)
        self.assertNotIn("por defecto", res_get.stdout)

        res_json = self._run_canal("--json")
        self.assertEqual(res_json.returncode, 0, res_json.stderr)
        data = json.loads(res_json.stdout)
        self.assertEqual(data["activos"], ["telegram"])
        self.assertEqual(data["origen"], "json")
        self.assertEqual(data["entrega"]["telegram"]["estado"], "si")

        res_bot = self._run_canal("bot", "--json")
        self.assertEqual(res_bot.returncode, 0, res_bot.stderr)
        data_bot = json.loads(res_bot.stdout)
        self.assertEqual(data_bot["activos"], ["bot"])
        self.assertEqual(data_bot["origen"], "json")
        self.assertEqual(data_bot["entrega"]["bot"]["estado"], "si")

        res_panel = self._run_canal("panel")
        self.assertEqual(res_panel.returncode, 0, res_panel.stderr)
        self.assertIn("bot → panel", res_panel.stdout)
        self.assertEqual(self.canal_file.read_bytes(), b"panel\n")

    def test_contenido_invalido_informado_sin_reescribir(self):
        self.canal_file.parent.mkdir(parents=True, exist_ok=True)
        for crudo in (
            b"",
            b"telegram",
            b"telegram\n\n",
            b"telegram ",
            b"telegram\r\n",
            b"whatsapp\n",
            b"\xff\xfe\n",
        ):
            with self.subTest(crudo=crudo):
                self.canal_file.write_bytes(crudo)

                res = self._run_canal()
                self.assertEqual(res.returncode, 4)
                self.assertEqual(res.stdout, "")
                self.assertEqual(len(self._lineas_usuario(res.stderr)), 1)
                self.assertIn("inválido", res.stderr)
                evento, = self._eventos(res.stderr)
                self.assertEqual((evento["code"], evento["outcome"]), ("invalid_canal", "error"))
                self.assertEqual(self.canal_file.read_bytes(), crudo)

                res_json = self._run_canal("--json")
                self.assertEqual(res_json.returncode, 4)
                self.assertEqual(len(self._lineas_usuario(res_json.stderr)), 1)
                data = json.loads(res_json.stdout)
                self.assertEqual(data["activos"], [])
                self.assertEqual(data["origen"], "canal")
                self.assertEqual(data["entrega"], {})
                self.assertEqual(self.canal_file.read_bytes(), crudo)

        # Un cambio explícito corrige un archivo inválido.
        res_fix = self._run_canal("panel")
        self.assertEqual(res_fix.returncode, 0, res_fix.stderr)
        self.assertIn("inválido → panel", res_fix.stdout)
        self.assertEqual(self.canal_file.read_bytes(), b"panel\n")

    def test_canal_ilegible_se_distingue_del_contenido_invalido(self):
        self.canal_file.mkdir(parents=True)
        res = self._run_canal()
        self.assertEqual(res.returncode, 4)
        evento, = self._eventos(res.stderr)
        self.assertEqual(evento["code"], "IsADirectoryError")
        self.assertEqual(evento["outcome"], "error")

    def test_argumento_invalido_exit_2_sin_tocar_archivo(self):
        for invalido in ("whatsapp", "", "PANEL"):
            with self.subTest(arg=invalido):
                res = self._run_canal(invalido)
                self.assertEqual(res.returncode, 2)
                self.assertEqual(res.stdout, "")
                self.assertEqual(len(res.stderr.splitlines()), 1)
                self.assertIn("panel, bot o telegram", res.stderr)
                self.assertFalse(self.canal_file.exists())

        self.canal_file.parent.mkdir(parents=True, exist_ok=True)
        self.canal_file.write_bytes(b"bot\n")
        res = self._run_canal("discord")
        self.assertEqual(res.returncode, 2)
        self.assertEqual(len(res.stderr.splitlines()), 1)
        self.assertEqual(self.canal_file.read_bytes(), b"bot\n")

    def test_error_de_escritura_deja_archivo_anterior_intacto(self):
        self.canal_file.parent.mkdir(parents=True, exist_ok=True)
        self.canal_file.write_bytes(b"bot\n")

        stderr = io.StringIO()
        log_out = io.StringIO()
        logger = canal_mod.logging.Logger("test.canal")
        logger.addHandler(canal_mod.logging.StreamHandler(log_out))
        with redirect_stderr(stderr), \
                patch.object(canal_mod, "LOGGER", logger), \
                patch.object(canal_mod.os, "replace", side_effect=PermissionError("denied")):
            rc = canal_mod.main(["telegram"], orca=str(self.fake_orca), home=self.home)

        self.assertEqual(rc, 1)
        self.assertEqual(self.canal_file.read_bytes(), b"bot\n")
        self.assertEqual(set(p.name for p in self.canal_file.parent.iterdir()), {"canal", "canales.lock"})
        self.assertFalse(self.canales_file.exists())
        self.assertEqual(len(stderr.getvalue().splitlines()), 1)
        self.assertIn("No se pudo guardar", stderr.getvalue())
        event = json.loads(log_out.getvalue())
        self.assertEqual(event["outcome"], "error")
        self.assertEqual(event["code"], "PermissionError")

        # Si el destino es un directorio, también falla limpio sin temporales residuales.
        self.canal_file.unlink()
        self.canal_file.mkdir()
        res_dir = self._run_canal("telegram")
        self.assertEqual(res_dir.returncode, 4)
        self.assertEqual(res_dir.stdout, "")
        self.assertEqual(len(self._lineas_usuario(res_dir.stderr)), 1)
        self.assertTrue(self.canal_file.is_dir())
        self.assertEqual(set(p.name for p in self.canal_file.parent.iterdir()), {"canal", "canales.lock"})
        self.assertFalse(self.canales_file.exists())

    def test_telegram_latido_viejo_ausente_y_reciente(self):
        self._run_canal("telegram")

        # Ausente
        res_missing = self._run_canal("--json")
        self.assertEqual(res_missing.returncode, 0, res_missing.stderr)
        self.assertEqual(self._lineas_usuario(res_missing.stderr), [])
        self.assertEqual([e["event"] for e in self._eventos(res_missing.stderr)], ["canal"])
        data = json.loads(res_missing.stdout)
        self.assertEqual(data["entrega"]["telegram"]["estado"], "no")
        self.assertIn("sin latido", data["entrega"]["telegram"]["motivo"])

        # Viejo (> 3 min)
        self._escribir_latido(185)
        res_stale = self._run_canal("--json")
        self.assertEqual(res_stale.returncode, 0, res_stale.stderr)
        self.assertEqual(self._lineas_usuario(res_stale.stderr), [])
        self.assertEqual([e["event"] for e in self._eventos(res_stale.stderr)], ["canal"])
        data_stale = json.loads(res_stale.stdout)
        self.assertEqual(data_stale["entrega"]["telegram"]["estado"], "no")
        self.assertIn("servicio parado o sin latido", data_stale["entrega"]["telegram"]["motivo"])

        # Exacto 3 min (<= 180 s) todavía entrega
        self._escribir_latido(0)
        mtime_exacto = self.latido_file.stat().st_mtime
        entrega_exacto, _, _ = canal_mod.verificar_telegram(self.latido_file, ahora=mtime_exacto + 180)
        self.assertEqual(entrega_exacto, "si")

        # Reciente (< 3 min)
        self._escribir_latido(30)
        res_fresh = self._run_canal("--json")
        self.assertEqual(res_fresh.returncode, 0, res_fresh.stderr)
        self.assertEqual(self._lineas_usuario(res_fresh.stderr), [])
        self.assertEqual([e["event"] for e in self._eventos(res_fresh.stderr)], ["canal"])
        data_fresh = json.loads(res_fresh.stdout)
        self.assertEqual(data_fresh["entrega"]["telegram"]["estado"], "si")

    def test_bot_sin_inicio_o_cerrado_no_entrega(self):
        self._run_canal("bot")
        for chats in (
            [],
            [{
                "id": "chat_other",
                "home": False,
                "closed": False,
            }],
            [{
                "id": "chat_closed",
                "home": True,
                "homeOf": "owner",
                "closed": True,
            }],
        ):
            with self.subTest(chats=chats):
                self._write_fake_orca(chats=chats)
                res = self._run_canal("--json")
                self.assertEqual(res.returncode, 0, res.stderr)
                data = json.loads(res.stdout)
                self.assertEqual(data["activos"], ["bot"])
                self.assertEqual(data["entrega"]["bot"]["estado"], "no")
                self.assertIn("Inicio", data["entrega"]["bot"]["motivo"])

    def test_consulta_bot_fallida_devuelve_sin_verificar_y_sin_secretos(self):
        self._run_canal("bot")
        for mode in ("fail_secret", "bad_json", "malformed_row"):
            with self.subTest(mode=mode):
                self.orca_mode_file.write_text(mode, encoding="utf-8")
                res = self._run_canal("--json")
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(self._lineas_usuario(res.stderr), [])
                self.assertEqual([e["event"] for e in self._eventos(res.stderr)], ["canal"])
                data = json.loads(res.stdout)
                self.assertEqual(data["activos"], ["bot"])
                self.assertEqual(data["entrega"]["bot"]["estado"], "sin verificar")
                self.assertNotIn("SECRET_TOKEN_XYZ", res.stdout)
                self.assertNotIn("SECRET_TOKEN_XYZ", res.stderr)

        # Comando orca inexistente o con timeout también devuelve sin verificar.
        entrega, _, diag = canal_mod.verificar_bot(orca=str(self.tmp / "missing-orca"))
        self.assertEqual(entrega, "sin verificar")
        self.assertEqual(diag["code"], "FileNotFoundError")

        with patch.object(
            canal_mod.subprocess,
            "run",
            side_effect=subprocess.TimeoutExpired(["orca"], 15),
        ):
            entrega_t, _, diag_t = canal_mod.verificar_bot(orca=str(self.fake_orca))
        self.assertEqual(entrega_t, "sin verificar")
        self.assertEqual(diag_t["code"], "TimeoutExpired")


if __name__ == "__main__":
    unittest.main()
