"""El Orca falso registra el orden y entrega correo solo después del envío."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "skills/supervisar/scripts/sin-eco"
PROPIO = {"id": "msg_mio"}
AJENO = {"id": "msg_otro", "type": "status", "from_handle": "term_sup",
         "thread_id": "hilo_3", "subject": "Asunto privado", "body": "Primera\n" + "ñ" * 11000 + "\nÚltima"}
ENVIO = '{"reply_id":"msg_mio"}'
ARGS = ["send", "a 'b' $HOME\n`id`", "--", "--body"]

ORCA = """
import json, os, sys, time
from pathlib import Path

args = sys.argv[1:]
with open("calls", "a") as f:
    print(json.dumps(args), file=f)
if args[0] == "send":
    Path("enviado").touch()
    print(os.environ["SALIDA"], end="")
    sys.exit(int(os.environ["CODIGO"]))
assert args[0] == "orchestration" and args[-1] == "--json"
if args[1] == "run-current":
    print(json.dumps({"result": {"runId": os.environ["RUN"]}}))
    sys.exit(int(os.environ["ERROR"]))
assert args[1:4] == ["check", "--run", "run_sup"]
if "--peek" in args:
    assert args[4:] == ["--peek", "--json"]
    print(json.dumps({"result": {"messages": json.loads(os.environ["PREVIO"])}}))
elif "--wait" in args:
    assert args[4:] == ["--wait", "--timeout-ms", "10000", "--full", "--json"]
    Path("pid").write_text(str(os.getpid()))
    if os.environ.get("NO_ARRANCA"):
        sys.exit(1)
    while not Path("enviado").exists() or os.environ["COLGAR"]:
        time.sleep(.01)
    print(os.environ["RECEPTOR"])
    sys.exit(int(os.environ["FALLA"]))
else:
    assert args[4:] == ["--full", "--json"]
    print(json.dumps({"result": {"messages": json.loads(os.environ["SEGUNDO"])}}))
"""


class SinEcoTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        orca = self.root / "orca"
        orca.write_text(f"#!{sys.executable}\n" + ORCA)
        orca.chmod(0o755)

    def lanzar(self, *, espera=(PROPIO,), segundo=(), previo=(), codigo=0, salida=ENVIO, separador=("--",), **extra):
        env = dict(os.environ, PATH=str(self.root), RUN="run_sup", ERROR="0", FALLA="0", COLGAR="",
                   RECEPTOR=json.dumps({"result": {"messages": espera}}), SEGUNDO=json.dumps(segundo),
                   PREVIO=json.dumps(previo), CODIGO=str(codigo), SALIDA=salida)
        env.update(extra)
        return subprocess.Popen([sys.executable, SCRIPT, *separador, "orca", *ARGS], cwd=self.root, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def correr(self, pasos, *, codigo=0, salida=ENVIO, **opciones):
        with self.lanzar(codigo=codigo, salida=salida, **opciones) as proc:
            out, err = proc.communicate(timeout=6)
        self.assertEqual(proc.returncode, codigo, err)
        calls = [json.loads(line) for line in (self.root / "calls").read_text().splitlines()]
        self.assertEqual([c if c[0] == "send" else c[1] if c[1] == "run-current" else c[4] for c in calls],
                         ["run-current", *pasos])
        self.assertTrue(out.startswith(salida))
        log = json.loads(err)
        self.assertEqual(log["event"], "sin-eco")
        for campo in ("unit_id", "outcome", "code", "run", "ajenos", "propio"):
            self.assertIn(campo, log)
        for privado in (AJENO["subject"], "Primera", "Última"):
            self.assertNotIn(privado, err)
        return out[len(salida):], log

    def test_propio_una_sola_vez_sin_eco(self):
        resto, log = self.correr(["--peek", "--wait", ARGS])
        self.assertEqual(resto, "")
        self.assertEqual((log["run"], log["ajenos"], log["propio"]), ("run_sup", 0, True))

    def test_ajeno_primero_y_propio_en_segundo_check(self):
        resto, log = self.correr(["--peek", "--wait", ARGS, "--full"], espera=[AJENO], segundo=[PROPIO])
        for valor in AJENO.values():
            self.assertIn(valor, resto)
        self.assertIn("ya quedó leído", resto)
        self.assertIn("ahora", resto)
        self.assertNotIn("msg_mio", resto)
        self.assertEqual((log["ajenos"], log["propio"]), (1, True))

    def test_juntos_y_ajeno_sin_id(self):
        resto, log = self.correr(["--peek", "--wait", ARGS], espera=[PROPIO, AJENO, {"body": "dudoso"}],
                                 salida="Enviado msg_mio\n")
        self.assertIn(AJENO["body"], resto)
        self.assertIn("dudoso", resto)
        self.assertEqual(log["ajenos"], 2)

    def test_vence_y_aparece_ajeno_en_segundo_check(self):
        resto, log = self.correr(["--peek", "--wait", ARGS, "--full"], espera=[], segundo=[AJENO])
        self.assertIn(AJENO["body"], resto)
        self.assertFalse(log["propio"])

    def test_correo_previo(self):
        resto, _ = self.correr(["--peek", ARGS], previo=[AJENO], separador=())
        self.assertEqual(resto, "")

    def test_sin_run(self):
        self.correr([ARGS], RUN="", codigo=7)

    def test_orca_caido(self):
        _, log = self.correr([ARGS], ERROR="1", codigo=9)
        self.assertNotEqual(log["code"], "ok")

    def test_receptor_falla(self):
        resto, log = self.correr(["--peek", "--wait", ARGS, "--full"], FALLA="1", espera=[AJENO], segundo=[PROPIO])
        self.assertIn(AJENO["body"], resto)
        self.assertNotEqual(log["code"], "ok")

    def test_receptor_no_arranca(self):
        resto, log = self.correr(["--peek", "--wait", ARGS, "--full"], NO_ARRANCA="1", segundo=[PROPIO])
        self.assertEqual(resto, "")
        self.assertEqual(log["code"], "receptor_error")

    def test_json_roto_sale_crudo(self):
        resto, log = self.correr(["--peek", "--wait", ARGS, "--full"], RECEPTOR='{"Primera":', segundo=[PROPIO])
        self.assertIn('{"Primera":', resto)
        self.assertNotEqual(log["code"], "ok")

    def test_envio_fallido_con_ajeno(self):
        resto, _ = self.correr(["--peek", "--wait", ARGS], codigo=23, espera=[AJENO])
        self.assertIn(AJENO["body"], resto)

    def test_sigterm_cierra_receptor(self):
        with self.lanzar(COLGAR="1") as proc:
            pid = self.root / "pid"
            limite = time.monotonic() + 4
            while not (self.root / "enviado").exists() and proc.poll() is None and time.monotonic() < limite:
                time.sleep(.01)
            proc.send_signal(signal.SIGTERM)
            _, err = proc.communicate(timeout=3)
            self.assertEqual(proc.returncode, 128 + signal.SIGTERM, err)
            self.assertEqual(json.loads(err)["code"], "SIGTERM")
            with self.assertRaises(ProcessLookupError):
                os.kill(int(pid.read_text()), 0)
