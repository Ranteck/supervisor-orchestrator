"""Lector de cuotas (REQ-2, 3 y 4): proveedores falsos en PATH, HOME y control temporales."""

from datetime import datetime
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

SKILL = Path(__file__).resolve().parents[1] / "skills" / "repartir"
LECTOR = SKILL / "scripts" / "leer-cuotas"
BOLSAS = ("codex", "gemini", "agy-claude-gpt", "claude-personal", "claude-principal")

CORREO = "persona@secreta.test"
TOKEN = "sk-ant-oat01-SECRETOabcdef123456"
CUENTA = "acct_9f8e7d6c5b4a"
CUENTA_NUMERICA = 918273645546372
SECRETOS = (CORREO, TOKEN, CUENTA, str(CUENTA_NUMERICA), "secreta", "SECRETO", "9f8e7d6c", "tok-personal", "tok-principal")

CODEX = """#!/usr/bin/env python3
import json, os, sys, time
base = os.environ["FALSOS"]
resp = json.load(open(base + "/codex.json"))
print(resp.get("stderr", ""), file=sys.stderr, flush=True)
pasos = []
if os.path.exists(base + "/codex.colgado"):
    time.sleep(30)
for linea in sys.stdin:
    pedido = json.loads(linea)
    pasos.append(pedido.get("method"))
    if pedido.get("method") == "initialize":
        print(json.dumps({"id": pedido["id"], "result": {"userAgent": "x"}}), flush=True)
    elif pedido.get("method") == "account/rateLimits/read":
        assert pasos == ["initialize", "initialized", "account/rateLimits/read"], pasos
        print(json.dumps({"method": "aviso/cualquiera", "params": {}}), flush=True)
        print(json.dumps({"id": pedido["id"], **resp["cuerpo"]}), flush=True)
        time.sleep(30)  # el app-server real no sale solo
"""

AGY = """#!/bin/sh
[ "$1" = usage ] || exit 9
if [ -f "$FALSOS/agy.lento" ]; then
  date -u +%s > "$FALSOS/agy.llamado"
  sleep 2
fi
cat "$FALSOS/agy.err" >&2 2>/dev/null
if [ -f "$FALSOS/agy.colgado" ]; then
  sleep 30 & echo $! > "$FALSOS/agy.hijo"
  wait
fi
cat "$FALSOS/agy.out"
exit "$(cat "$FALSOS/agy.exit" 2>/dev/null || echo 0)"
"""

CURL = """#!/usr/bin/env python3
import os, sys
cabecera = sys.stdin.read()
perfil = "personal" if "tok-personal" in cabecera else "principal"
base = os.environ["FALSOS"]
print("curl: fallo de persona@secreta.test", file=sys.stderr)
sys.stdout.write(open(base + "/claude-" + perfil + ".json").read())
"""


def ventana(usado, minutos, renueva=1798200000):
    return {"usedPercent": usado, "windowDurationMins": minutos, "resetsAt": renueva}


def claude(cinco, semana):
    return {
        "five_hour": {"utilization": cinco, "resets_at": "2026-12-24T23:00:00+00:00"},
        "seven_day": {"utilization": semana, "resets_at": None},
        "account": {"email": CORREO, "uuid": CUENTA},
        CORREO: TOKEN,
    }


class LeerCuotasTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.falsos = base / "falsos"
        self.bin = base / "bin"
        self.home = base / "home"
        self.control = base / "control"
        for carpeta in (self.falsos, self.bin):
            carpeta.mkdir()
        for nombre, cuerpo in (("codex", CODEX), ("agy", AGY), ("curl", CURL)):
            (self.bin / nombre).write_text(cuerpo)
            (self.bin / nombre).chmod(0o755)
        for perfil, sufijo in ((".claude-personal", "personal"), (".claude", "principal")):
            (self.home / perfil).mkdir(parents=True)
            (self.home / perfil / ".credentials.json").write_text(
                json.dumps({"claudeAiOauth": {"accessToken": "tok-" + sufijo}}))
        # Ventanas al revés a propósito: se reconocen por duración, no por posición.
        self.codex({"result": {
            "accountId": CUENTA,
            "rateLimits": {"primary": ventana(30, 10080), "secondary": ventana(40, 300), "planType": "pro",
                           "limitName": CORREO},
            CORREO: CUENTA_NUMERICA,
        }})
        self.agy(
            "Gemini Models\tFive Hour Limit Remaining\t70%\t2026-12-24T23:00:00Z\n"
            "Gemini Models\tWeekly Limit Remaining\t55%\t\n"
            "Claude and GPT models\tFive Hour Limit Remaining\tdisabled\t\n"
            "Claude and GPT models\tWeekly Limit Remaining\t10%\t2026-12-30T00:00:00Z\n")
        (self.falsos / "agy.err").write_text(f"account {CORREO} {TOKEN}\n")
        self.claude("personal", claude(25, 5))
        self.claude("principal", claude(90, 80))
        self.env = {
            "HOME": str(self.home), "PATH": f"{self.bin}:/usr/bin:/bin", "FALSOS": str(self.falsos),
            "SUPERVISAR_CONTROL_DIR": str(self.control),
        }

    def codex(self, cuerpo):
        (self.falsos / "codex.json").write_text(json.dumps({"cuerpo": cuerpo, "stderr": f"error {CORREO} {TOKEN}"}))

    def agy(self, salida, codigo=0):
        (self.falsos / "agy.out").write_text(salida)
        (self.falsos / "agy.exit").write_text(str(codigo))

    def claude(self, perfil, cuerpo):
        (self.falsos / f"claude-{perfil}.json").write_text(
            cuerpo if isinstance(cuerpo, str) else json.dumps(cuerpo))

    def correr(self, *args):
        return subprocess.run([sys.executable, str(LECTOR), *args], env=self.env, capture_output=True,
                              text=True, timeout=60)

    def cuotas(self):
        return json.loads((self.control / "cuotas.json").read_text())

    def historial(self):
        return [json.loads(linea) for archivo in sorted((self.control / "cuotas").glob("*.jsonl"))
                for linea in archivo.read_text().splitlines()]

    def sin_secretos(self, proc):
        escrito = "".join(p.read_text() for p in self.control.rglob("*") if p.is_file()) if self.control.exists() else ""
        for secreto in SECRETOS:
            self.assertNotIn(secreto, proc.stdout + proc.stderr + escrito, secreto)

    def test_req2_libre_renovacion_y_hora_por_bolsa(self):
        proc = self.correr()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        datos = self.cuotas()
        self.assertEqual(datos["version"], 1)
        self.assertEqual(set(datos["bolsas"]), set(BOLSAS))
        libre = {bolsa: {v: d["libre"] for v, d in b["buena"]["ventanas"].items()}
                 for bolsa, b in datos["bolsas"].items()}
        self.assertEqual(libre, {
            "codex": {"5h": 60, "semana": 70},
            "gemini": {"5h": 70, "semana": 55},
            "agy-claude-gpt": {"semana": 10},
            "claude-personal": {"5h": 75, "semana": 95},
            "claude-principal": {"5h": 10, "semana": 20},
        })
        codex = datos["bolsas"]["codex"]
        self.assertEqual(codex["buena"]["ventanas"]["5h"]["renueva"], "2026-12-25T12:00:00Z")
        self.assertIsNone(datos["bolsas"]["gemini"]["buena"]["ventanas"]["semana"]["renueva"])
        personal = datos["bolsas"]["claude-personal"]["buena"]["ventanas"]
        self.assertEqual(personal["5h"]["renueva"], "2026-12-24T23:00:00Z")
        self.assertRegex(codex["buena"]["hora"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(codex["intento"], {"hora": codex["buena"]["hora"], "codigo": "ok"})
        lineas = self.historial()
        self.assertEqual(sorted(linea["bolsa"] for linea in lineas), sorted(BOLSAS))
        self.assertEqual(set(lineas[0]), {"hora", "bolsa", "codigo", "ventanas"})

    def test_req3_ningun_correo_token_ni_cuenta_sale(self):
        proc = self.correr()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.sin_secretos(proc)
        for linea in proc.stderr.splitlines():
            json.loads(linea)

    def test_req3_ni_con_respuestas_de_error(self):
        self.codex({"error": {"code": -32600, "message": f"authentication required for {CORREO} {TOKEN}"}})
        self.agy(f"Please sign in as {CORREO} {TOKEN}\n", 1)
        self.claude("personal", f"<html>{CORREO} {TOKEN}</html>")
        (self.home / ".claude" / ".credentials.json").unlink()
        proc = self.correr()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        codigos = {bolsa: b["intento"]["codigo"] for bolsa, b in self.cuotas()["bolsas"].items()}
        self.assertEqual(codigos, {"codex": "sin_sesion", "gemini": "sin_sesion", "agy-claude-gpt": "sin_sesion",
                                   "claude-personal": "formato", "claude-principal": "sin_sesion"})
        self.sin_secretos(proc)

    def test_req3_muestra_tacha_y_no_escribe(self):
        self.agy(json.dumps({
            "models": [{"name": "Gemini 3.1 Pro (High)", "remainingFraction": 0.4, "resetTime": "2026-12-24T23:00:00Z"}],
            "email": CORREO, "accountId": CUENTA_NUMERICA, CUENTA: TOKEN, "secreta": "SECRETO",
        }))
        proc = self.correr("--muestra")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse(self.control.exists())
        self.sin_secretos(proc)
        muestra = json.loads(proc.stdout)
        agy = muestra["agy"]["respuesta"]
        self.assertEqual(agy["models"], [{"name": "Gemini 3.1 Pro (High)", "remainingFraction": 0.4,
                                          "resetTime": "2026-12-24T23:00:00Z"}])
        self.assertEqual(muestra["agy"]["codigo"], "formato")
        self.assertEqual(muestra["codex"]["respuesta"]["rateLimits"]["secondary"], ventana(40, 300))
        self.assertEqual(muestra["claude-personal"]["respuesta"]["cinco_horas"]["pct"], 25)

    def test_req3_muestra_de_texto_conserva_la_forma(self):
        self.agy(f"Gemini Models\tFive Hour Limit Remaining\t70%\nAccount:\t{CORREO}\t{TOKEN}\n")
        proc = self.correr("--muestra")
        self.sin_secretos(proc)
        self.assertIn("Gemini Models\tFive Hour Limit Remaining\t70%", json.loads(proc.stdout)["agy"]["respuesta"])

    def test_req2_muestra_real_de_agy(self):
        self.agy("Gemini Models\tWeekly Limit Remaining\t4%\t2026-12-27T13:19:57Z\n"
                 "Gemini Models\tFive Hour Limit Remaining\t96%\t2026-12-25T00:23:17Z\n"
                 "Claude and GPT models\tWeekly Limit Remaining\t0%\t2026-12-26T22:17:16Z\n"
                 "Claude and GPT models\tFive Hour Limit Remaining\tdisabled\t\n")
        self.correr()
        bolsas = self.cuotas()["bolsas"]
        self.assertEqual(bolsas["gemini"]["buena"]["ventanas"], {
            "semana": {"libre": 4, "renueva": "2026-12-27T13:19:57Z"},
            "5h": {"libre": 96, "renueva": "2026-12-25T00:23:17Z"}})
        self.assertEqual(bolsas["agy-claude-gpt"]["buena"]["ventanas"],
                         {"semana": {"libre": 0, "renueva": "2026-12-26T22:17:16Z"}})

    def test_req2_formato_de_agy_estricto(self):
        buena = "Gemini Models\tWeekly Limit Remaining\t4%\t2026-12-27T13:19:57Z\n"
        for nombre, salida in (
            ("grupo", buena.replace("Gemini Models", "Gemini Pro")),
            ("etiqueta sin Remaining", buena.replace(" Remaining", "")),
            ("fuera de rango", buena.replace("4%", "101%")),
            ("repetida", buena + buena),
            ("repetida y disabled", buena + "Gemini Models\tWeekly Limit Remaining\tdisabled\t\n"),
            ("disabled con fecha", buena.replace("4%", "disabled")),
            ("fecha rara", buena.replace("2026-12-27T13:19:57Z", "mañana")),
        ):
            with self.subTest(nombre):
                self.agy(salida)
                self.assertEqual(json.loads(self.correr("--muestra").stdout)["agy"]["codigo"], "formato")

    def test_req4_un_fallo_no_pisa_la_lectura_buena(self):
        self.correr()
        antes = self.cuotas()["bolsas"]
        self.codex({"result": {"rateLimits": {"primary": ventana(1, 60)}}})
        self.agy("otro formato 50%\n")
        proc = self.correr()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        despues = self.cuotas()["bolsas"]
        for bolsa in ("codex", "gemini", "agy-claude-gpt"):
            self.assertEqual(despues[bolsa]["buena"], antes[bolsa]["buena"], bolsa)
            self.assertEqual(despues[bolsa]["intento"]["codigo"], "formato", bolsa)
        fallidas = [linea for linea in self.historial() if linea["codigo"] != "ok"]
        self.assertEqual([linea["ventanas"] for linea in fallidas], [None] * 3)

    def test_req4_sin_comando(self):
        (self.bin / "agy").unlink()
        self.assertEqual(self.correr().returncode, 0)
        gemini = self.cuotas()["bolsas"]["gemini"]
        self.assertEqual((gemini["buena"], gemini["intento"]["codigo"]), (None, "sin_comando"))

    def test_req4_colgado_no_demora_y_muere_su_grupo(self):
        (self.falsos / "agy.colgado").write_text("")
        loader = importlib.machinery.SourceFileLoader("leer_cuotas", str(LECTOR))
        modulo = importlib.util.module_from_spec(importlib.util.spec_from_loader("leer_cuotas", loader))
        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch.object(sys, "dont_write_bytecode", True):
            loader.exec_module(modulo)
            modulo.PLAZOS["agy"] = 1
            inicio = time.monotonic()
            self.assertEqual(modulo.main([]), 0)
        self.assertLess(time.monotonic() - inicio, 10)
        bolsas = self.cuotas()["bolsas"]
        self.assertEqual(bolsas["gemini"]["intento"]["codigo"], "tiempo_agotado")
        self.assertEqual(bolsas["codex"]["intento"]["codigo"], "ok")
        hijo = Path("/proc") / (self.falsos / "agy.hijo").read_text().strip() / "stat"
        for _ in range(50):
            if not hijo.exists() or hijo.read_text().rsplit(") ", 1)[1].startswith("Z"):
                break
            time.sleep(0.05)
        else:
            self.fail("el hijo del proveedor colgado sigue vivo")

    def test_codex_colgado_vence_y_no_frena_a_los_demas(self):
        (self.falsos / "codex.colgado").write_text("")
        loader = importlib.machinery.SourceFileLoader("leer_cuotas", str(LECTOR))
        modulo = importlib.util.module_from_spec(importlib.util.spec_from_loader("leer_cuotas", loader))
        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch.object(sys, "dont_write_bytecode", True):
            loader.exec_module(modulo)
            modulo.PLAZOS["codex"] = 1
            inicio = time.monotonic()
            self.assertEqual(modulo.main([]), 0)
        self.assertLess(time.monotonic() - inicio, 10)
        codigos = {bolsa: b["intento"]["codigo"] for bolsa, b in self.cuotas()["bolsas"].items()}
        self.assertEqual(codigos, {**dict.fromkeys(BOLSAS, "ok"), "codex": "tiempo_agotado"})

    def test_req2_la_hora_es_de_antes_de_consultar(self):
        (self.falsos / "agy.lento").write_text("")
        self.correr()
        llamado = int((self.falsos / "agy.llamado").read_text())
        hora = self.cuotas()["bolsas"]["gemini"]["buena"]["hora"]
        self.assertLessEqual(datetime.fromisoformat(hora).timestamp(), llamado)

    def test_no_poder_escribir_sale_con_error(self):
        self.control.write_text("no es una carpeta")
        proc = self.correr()
        self.assertNotEqual(proc.returncode, 0)

    def test_unidades_systemd(self):
        servicio = (SKILL / "assets" / "supervisar-cuotas.service").read_text()
        timer = (SKILL / "assets" / "supervisar-cuotas.timer").read_text()
        self.assertIn("ExecStart=/usr/bin/env python3 <RUTA_LEER_CUOTAS>", servicio)
        self.assertIn("Environment=PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin", servicio)
        self.assertIn("OnUnitActiveSec=5min", timer)
        plazo = int(servicio.split("TimeoutStartSec=")[1].split()[0])
        self.assertGreater(plazo, 45)
        self.assertTrue(os.access(LECTOR, os.X_OK))


    def test_solo_codex_imprime_sus_ventanas_sin_escribir(self):
        resultado = self.correr("--solo", "codex")
        self.assertEqual(resultado.returncode, 0, resultado.stderr)
        salida = json.loads(resultado.stdout)
        self.assertEqual(salida["codigo"], "ok")
        self.assertEqual({k: v["libre"] for k, v in salida["ventanas"].items()}, {"5h": 60, "semana": 70})
        self.assertEqual(set(salida["ventanas"]["5h"]), {"libre", "renueva"})
        self.assertFalse(self.control.exists() and any(self.control.iterdir()))
        for secreto in SECRETOS:
            self.assertNotIn(secreto, resultado.stdout + resultado.stderr)

    def test_solo_codex_con_error_sale_1_sin_escribir(self):
        for cuerpo, codigo in (({"error": {"message": "please log in"}}, "sin_sesion"),
                               ({"result": {"rateLimits": {}}}, "formato")):
            with self.subTest(codigo=codigo):
                self.codex(cuerpo)
                resultado = self.correr("--solo", "codex")
                self.assertEqual(resultado.returncode, 1, resultado.stderr)
                self.assertEqual(json.loads(resultado.stdout), {"codigo": codigo, "ventanas": None})
                self.assertFalse(self.control.exists() and any(self.control.iterdir()))


if __name__ == "__main__":
    unittest.main()
