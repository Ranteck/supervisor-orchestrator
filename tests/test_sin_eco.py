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
PROPIO = {"id": "msg_mio", "from_handle": "term_mio"}
AJENO = {"id": "msg_otro", "type": "status", "from_handle": "term_sup",
         "thread_id": "hilo_3", "subject": "Asunto privado", "body": "Primera\n" + "ñ" * 11000 + "\nÚltima"}
ENVIO = '{"reply_id":"msg_mio"}'
ARGS = ["send", "a 'b' $HOME\n`id`", "--", "--body"]
OTRO = dict(AJENO, id="msg_tres", body="Segundo ajeno")

ORCA = """
import json, os, signal, sys, time
from pathlib import Path

args = sys.argv[1:]
with open("calls", "a") as f:
    print(json.dumps(args), file=f)

def receptores():
    return sum("--wait" in json.loads(linea) for linea in Path("calls").read_text().splitlines())

def enviando():
    try:
        os.kill(int(Path("enviado").read_text()), 0)
    except ProcessLookupError:
        return False
    return True

if args[0] == "send":
    Path("tmp").write_text(str(os.getpid()))
    os.replace("tmp", "enviado")
    limite = time.monotonic() + 10
    while receptores() < int(os.environ.get("ESPERAR_RECEPTORES", "0")):
        if time.monotonic() > limite:
            sys.exit(99)
        time.sleep(.01)
    time.sleep(float(os.environ.get("DEMORA_ENVIO", "0")))
    if os.environ.get("RESTAURAR"):
        os.chmod(sys.argv[0], 0o755)
    if os.environ.get("DORMIR_ENVIO"):
        Path("dormido").touch()
        time.sleep(20)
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
    with open("pids", "a") as f:
        print(os.getpid(), file=f)
    # Cada receptor puede tener su guion; sin él, los reabiertos vuelven vacíos.
    turnos = json.loads(os.environ.get("RECEPTORES", "[]"))
    numero = receptores()
    if numero <= len(turnos):
        os.environ.update(turnos[numero - 1])
    elif numero > 1:
        os.environ["RECEPTOR"] = json.dumps({"result": {"messages": []}})
    if os.environ.get("IGNORAR_TERM"):
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    if os.environ.get("NO_ARRANCA"):
        sys.exit(1)
    if not os.environ.get("INMEDIATO"):
        while not Path("enviado").exists() or enviando() or os.environ["COLGAR"]:
            time.sleep(.01)
    if os.environ.get("ROMPER"):
        while not Path("enviado").exists():
            time.sleep(.01)
        os.chmod(sys.argv[0], 0o644)
    print(os.environ["RECEPTOR"], end=os.environ.get("FIN", "\\n"), flush=True)
    if os.environ.get("CERRAR_SALIDA"):
        os.close(1)
        Path("cortar").touch()
        time.sleep(2)
    Path("entregado").touch()
    sys.exit(int(os.environ["FALLA"]))
else:
    assert args[4:] == ["--full", "--json"]
    time.sleep(float(os.environ.get("DEMORA_SEGUNDO", "0")))
    respuesta = {"result": {"messages": json.loads(os.environ["SEGUNDO"])}}
    print(os.environ.get("SEGUNDO_CRUDO") or json.dumps(respuesta), flush=True)
    if os.environ.get("CORTE_SEGUNDO"):
        Path("cortar").touch()
        time.sleep(2)
"""

# Corre sin-eco y dispara algo en un punto exacto: acertarle a la ventana no es repetible.
INYECTOR = """
import importlib.machinery, importlib.util, os, signal, subprocess, sys, time
punto, script = sys.argv[1], sys.argv.pop(2)
del sys.argv[1]
loader = importlib.machinery.SourceFileLoader("sineco", script)
mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("sineco", loader))
loader.exec_module(mod)
iniciar, comunicar = subprocess.Popen.__init__, subprocess.Popen.communicate
abiertos, comandos, hecho = [], [], []

def clase(args):
    if "check" not in args:
        return None if "run-current" in args else "comando"
    return None if "--peek" in args else "receptor" if "--wait" in args else "segunda"

def matar():
    if not hecho:
        hecho.append(True)
        os.kill(os.getpid(), signal.SIGTERM)

def abrir(self, args, *a, **k):
    iniciar(self, args, *a, **k)
    que = clase(args)
    if que == "comando":
        comandos.append(self)
    abiertos.append(que)
    if punto == f"abrir_{que}_{abiertos.count(que)}":
        time.sleep(.3)
        matar()

def leer(self, *a, **k):
    resultado = comunicar(self, *a, **k)
    if punto == f"leer_{clase(self.args)}":
        matar()
    if punto == "comando_terminado" and clase(self.args) == "receptor":
        comandos[0].wait()
    return resultado

def imprimir(*a, **k):
    print(*a, **k)
    if punto == "mostrar" and str(a[0]).startswith("id: "):
        matar()

subprocess.Popen.__init__, subprocess.Popen.communicate, mod.print = abrir, leer, imprimir
sys.exit(mod.main(sys.argv[1:]))
"""


class SinEcoTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        orca = self.root / "orca"
        orca.write_text(f"#!{sys.executable}\n" + ORCA)
        orca.chmod(0o755)

    def lanzar(self, *, espera=(PROPIO,), segundo=(), previo=(), codigo=0, salida=ENVIO, separador=("--",), inyectar=None, **extra):
        env = dict(os.environ, PATH=str(self.root), RUN="run_sup", ERROR="0", FALLA="0", COLGAR="",
                   RECEPTOR=json.dumps({"result": {"messages": espera}}), SEGUNDO=json.dumps(segundo),
                   PREVIO=json.dumps(previo), CODIGO=str(codigo), SALIDA=salida,
                   ORCA_TERMINAL_HANDLE="term_mio")
        env.update(extra)
        programa = ["-c", INYECTOR, inyectar, SCRIPT] if inyectar else [SCRIPT]
        return subprocess.Popen([sys.executable, *programa, *separador, "orca", *ARGS], cwd=self.root, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def correr(self, pasos, *, codigo=0, salida=ENVIO, avisos=0, **opciones):
        with self.lanzar(codigo=codigo, salida=salida, **opciones) as proc:
            out, err = proc.communicate(timeout=12)
        self.assertEqual(proc.returncode, codigo, err)
        calls = [json.loads(line) for line in (self.root / "calls").read_text().splitlines()]
        self.assertEqual([c if c[0] == "send" else c[1] if c[1] == "run-current" else c[4] for c in calls],
                         ["run-current", *pasos])
        self.assertTrue(out.startswith(salida))
        *lineas, evento = err.splitlines()
        self.assertEqual(len(lineas), avisos, err)
        for linea in lineas:
            self.assertIn("lectura del correo falló", linea)
        log = json.loads(evento)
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
        self.assertEqual(log["reaperturas"], 0)

    def test_ajeno_primero_y_propio_en_segundo_check(self):
        resto, log = self.correr(["--peek", "--wait", ARGS, "--full"], espera=[AJENO], segundo=[PROPIO])
        for valor in AJENO.values():
            self.assertIn(valor, resto)
        self.assertIn("ya quedó leído", resto)
        self.assertIn("ahora", resto)
        self.assertNotIn("msg_mio", resto)
        self.assertEqual((log["ajenos"], log["propio"]), (1, True))
        self.assertEqual(log["code"], "segundo_check")

    def test_juntos_y_ajeno_sin_id(self):
        resto, log = self.correr(["--peek", "--wait", ARGS], espera=[PROPIO, AJENO, {"body": "dudoso"}],
                                 salida="messageId=msg_mio\n")
        self.assertIn(AJENO["body"], resto)
        self.assertIn("dudoso", resto)
        self.assertEqual(log["ajenos"], 2)

    def test_vence_y_aparece_ajeno_en_segundo_check(self):
        resto, log = self.correr(["--peek", "--wait", ARGS, "--full"], espera=[], segundo=[AJENO])
        self.assertIn(AJENO["body"], resto)
        self.assertFalse(log["propio"])

    def test_correo_previo(self):
        resto, log = self.correr(["--peek", ARGS], previo=[AJENO], separador=())
        self.assertEqual(resto, "")
        self.assertEqual(log["code"], "correo_previo")

    def test_sin_run(self):
        _, log = self.correr([ARGS], RUN="")
        self.assertEqual(log["code"], "sin_run")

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

    def test_propio_solo_por_campo_id(self):
        salida = json.dumps({"ok": True, "result": {
            "messageId": "msg_mio",
            "message": {"id": "msg_mio", "subject": "re: msg_otro"},
        }})
        resto, log = self.correr(["--peek", "--wait", ARGS, "--full"], espera=[AJENO],
                                 segundo=[PROPIO], salida=salida)
        self.assertIn(AJENO["body"], resto)
        self.assertEqual((log["ajenos"], log["propio"]), (1, True))

        salida_kv = "messageId=msg_mio\n"
        (self.root / "calls").unlink()
        (self.root / "enviado").unlink()
        resto, log = self.correr(["--peek", "--wait", ARGS], espera=[PROPIO, AJENO], salida=salida_kv)
        self.assertIn(AJENO["body"], resto)
        self.assertNotIn("msg_mio", resto)
        self.assertEqual((log["ajenos"], log["propio"]), (1, True))

        salida_nospace = '{"results":[{"msg_id":"msg_otro","reply_id":"msg_mio"}]}'
        (self.root / "calls").unlink()
        (self.root / "enviado").unlink()
        resto, log = self.correr(["--peek", "--wait", ARGS], espera=[PROPIO, AJENO], salida=salida_nospace)
        self.assertIn(AJENO["body"], resto)
        self.assertEqual((log["ajenos"], log["propio"]), (1, True))

    def test_mensaje_entero_con_campos_extra(self):
        msg = {
            "id": "msg_wd", "type": "worker_done", "from_handle": "term_w1", "thread_id": None,
            "subject": "Listo", "body": "Primera\nÚltima", "priority": "urgent",
            "payload": '{"taskId":"task_1","outcome":"failed"}',
        }
        resto, log = self.correr(["--peek", "--wait", ARGS, "--full"], espera=[msg], segundo=[PROPIO])
        for esperado in ("Primera\nÚltima", "urgent", "task_1", "failed"):
            self.assertIn(esperado, resto)
        self.assertNotIn("thread_id", resto)
        self.assertEqual(log["ajenos"], 1)

    def test_drenar_si_comando_no_existe_y_en_sigterm(self):
        env = dict(os.environ, PATH=str(self.root), RUN="run_sup", ERROR="0", FALLA="0", COLGAR="",
                   INMEDIATO="1", RECEPTOR=json.dumps({"result": {"messages": [AJENO]}}),
                   SEGUNDO="[]", PREVIO="[]", CODIGO="0", SALIDA="", ORCA_TERMINAL_HANDLE="term_mio")
        res = subprocess.run([sys.executable, SCRIPT, "comando_que_no_existe_xyz"], cwd=self.root,
                             env=env, capture_output=True, text=True, timeout=6)
        self.assertEqual(res.returncode, 127)
        self.assertIn(AJENO["body"], res.stdout)

        (self.root / "pid").unlink()
        (self.root / "calls").unlink()
        with subprocess.Popen([sys.executable, SCRIPT, sys.executable, "-c", "import time; time.sleep(5)"],
                              cwd=self.root, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True) as proc:
            limite = time.monotonic() + 4
            while not (self.root / "pid").exists() and time.monotonic() < limite:
                time.sleep(.01)
            time.sleep(.2)
            proc.send_signal(signal.SIGTERM)
            out, err = proc.communicate(timeout=4)
            self.assertEqual(proc.returncode, 128 + signal.SIGTERM, err)
            self.assertIn(AJENO["body"], out)

    def test_sighup_y_receptor_terco(self):
        with self.lanzar(COLGAR="1") as proc:
            pid = self.root / "pid"
            limite = time.monotonic() + 4
            while not (self.root / "enviado").exists() and proc.poll() is None and time.monotonic() < limite:
                time.sleep(.01)
            proc.send_signal(signal.SIGHUP)
            _, err = proc.communicate(timeout=4)
            self.assertEqual(proc.returncode, 128 + signal.SIGHUP, err)
            self.assertEqual(json.loads(err)["code"], "SIGHUP")
            with self.assertRaises(ProcessLookupError):
                os.kill(int(pid.read_text()), 0)

        (self.root / "enviado").unlink()
        (self.root / "pid").unlink()
        with self.lanzar(COLGAR="1", IGNORAR_TERM="1") as proc:
            pid = self.root / "pid"
            limite = time.monotonic() + 4
            while not (self.root / "enviado").exists() and proc.poll() is None and time.monotonic() < limite:
                time.sleep(.01)
            proc.send_signal(signal.SIGTERM)
            time.sleep(.3)
            proc.send_signal(signal.SIGTERM)
            _, err = proc.communicate(timeout=5)
            self.assertEqual(proc.returncode, 128 + signal.SIGTERM, err)
            with self.assertRaises(ProcessLookupError):
                os.kill(int(pid.read_text()), 0)

    def test_segunda_lectura_espera_mas_de_5s(self):
        with self.lanzar(espera=[], segundo=[AJENO], DEMORA_SEGUNDO="6") as proc:
            out, err = proc.communicate(timeout=12)
        self.assertEqual(proc.returncode, 0, err)
        self.assertIn(AJENO["body"], out)
        self.assertNotEqual(json.loads(err)["code"], "check_error")

    def cortar(self, **opciones):
        with self.lanzar(**opciones) as proc:
            limite = time.monotonic() + 4
            while not (self.root / "cortar").exists() and proc.poll() is None and time.monotonic() < limite:
                time.sleep(.01)
            time.sleep(.2)
            proc.send_signal(signal.SIGTERM)
            out, err = proc.communicate(timeout=5)
        self.assertEqual(proc.returncode, 128 + signal.SIGTERM, err)
        self.assertIn(AJENO["body"], out)

    def test_sigterm_en_segunda_lectura_muestra_lo_leido(self):
        self.cortar(espera=[], segundo=[AJENO], CORTE_SEGUNDO="1")

    def test_sigterm_con_salida_del_receptor_cerrada(self):
        self.cortar(espera=[AJENO], CERRAR_SALIDA="1")

    def test_id_citado_en_un_cuerpo_no_es_propio(self):
        salida = json.dumps({"result": {"messageId": "msg_mio",
                                        "message": {"body": "rastro messageId=msg_otro"}}})
        resto, _ = self.correr(["--peek", "--wait", ARGS], espera=[PROPIO, AJENO], salida=salida)
        self.assertIn(AJENO["body"], resto)

    def test_error_de_orca_no_es_correo(self):
        error = json.dumps({"ok": False, "error": {"code": "runtime_error"}})
        casos = (("receptor_error", ["--peek", "--wait", ARGS, "--full"],
                  dict(RECEPTOR=error, FALLA="1", segundo=[PROPIO])),
                 ("lectura_error", ["--peek", "--wait", ARGS, "--full"],
                  dict(RECEPTOR=error, segundo=[PROPIO])),
                 ("lectura_error", ["--peek", "--wait", ARGS, "--full"],
                  dict(espera=[], SEGUNDO_CRUDO=error)))
        for code, pasos, opciones in casos:
            with self.subTest(code=code, opciones=opciones):
                for nombre in ("calls", "enviado"):
                    (self.root / nombre).unlink(missing_ok=True)
                resto, log = self.correr(pasos, avisos=1, **opciones)
                self.assertEqual(resto, "")
                self.assertEqual((log["code"], log["ajenos"], log["outcome"]), (code, 0, "degraded"))

    def test_crudo_termina_en_salto_de_linea(self):
        resto, _ = self.correr(["--peek", "--wait", ARGS, "--full"], RECEPTOR='{"Primera":', FIN="",
                               segundo=[PROPIO])
        self.assertTrue(resto.endswith('{"Primera":\n'), resto)

    def test_varios_envios_propios(self):
        resto, log = self.correr(["--peek", "--wait", ARGS, "--full"], segundo=[{"id": "msg_dos"}],
                                 salida="messageId=msg_mio\nmessageId=msg_dos\n")
        self.assertEqual(resto, "")
        self.assertEqual(log["ajenos"], 0)

    def test_evento_lleva_returncode(self):
        _, log = self.correr(["--peek", "--wait", ARGS], codigo=23)
        self.assertEqual(log.get("returncode"), 23)

    def test_envio_fallido_muestra_lo_propio(self):
        resto, _ = self.correr(["--peek", "--wait", ARGS], codigo=23, espera=[PROPIO])
        self.assertIn("msg_mio", resto)

    @staticmethod
    def turno(*mensajes, **extra):
        return {"RECEPTOR": json.dumps({"result": {"messages": mensajes}}), "INMEDIATO": "1", **extra}

    def test_reabre_y_recibe_el_propio(self):
        resto, log = self.correr(["--peek", "--wait", ARGS, "--wait"], ESPERAR_RECEPTORES="2",
                                 RECEPTORES=json.dumps([self.turno(AJENO), self.turno(PROPIO, INMEDIATO="")]))
        for valor in AJENO.values():
            self.assertIn(valor, resto)
        self.assertNotIn("msg_mio", resto)
        self.assertEqual((log["code"], log["ajenos"], log["propio"]), ("ok", 1, True))
        self.assertEqual(log["reaperturas"], 1)

    def test_reabre_tras_cada_ajeno(self):
        turnos = [self.turno(AJENO), self.turno(OTRO), self.turno(PROPIO, INMEDIATO="")]
        resto, log = self.correr(["--peek", "--wait", ARGS, "--wait", "--wait"], ESPERAR_RECEPTORES="3",
                                 RECEPTORES=json.dumps(turnos))
        self.assertEqual((resto.count("id: msg_otro"), resto.count("id: msg_tres")), (1, 1))
        self.assertLess(resto.index("id: msg_otro"), resto.index("id: msg_tres"))
        self.assertEqual((log["ajenos"], log["propio"]), (2, True))
        self.assertEqual(log["reaperturas"], 2)

    def test_mensaje_de_la_misma_terminal_se_muestra_y_no_reabre(self):
        guardia = dict(AJENO, from_handle="term_mio")
        resto, log = self.correr(["--peek", "--wait", ARGS, "--full"], DEMORA_ENVIO=".5",
                                 RECEPTORES=json.dumps([self.turno(guardia)]), segundo=[PROPIO])
        self.assertIn(AJENO["body"], resto)
        self.assertEqual((log["code"], log["ajenos"]), ("segundo_check", 1))

    def test_sigterm_despues_de_reabrir(self):
        turnos = [self.turno(AJENO), self.turno(COLGAR="1", INMEDIATO="")]
        with self.lanzar(RECEPTORES=json.dumps(turnos), ESPERAR_RECEPTORES="2", DORMIR_ENVIO="1") as proc:
            limite = time.monotonic() + 4
            while not (self.root / "dormido").exists() and proc.poll() is None and time.monotonic() < limite:
                time.sleep(.01)
            proc.send_signal(signal.SIGTERM)
            out, err = proc.communicate(timeout=12)
        self.assertEqual(proc.returncode, 128 + signal.SIGTERM, err)
        self.assertEqual(out.count("id: msg_otro"), 1, out)
        pids = (self.root / "pids").read_text().split()
        self.assertEqual(len(pids), 2)
        for pid in [*pids, (self.root / "enviado").read_text()]:
            with self.assertRaises(ProcessLookupError):
                os.kill(int(pid), 0)

    def test_receptor_reabierto_falla(self):
        turnos = [self.turno(AJENO), self.turno(FALLA="1")]
        resto, log = self.correr(["--peek", "--wait", ARGS, "--wait"], codigo=23,
                                 ESPERAR_RECEPTORES="2", RECEPTORES=json.dumps(turnos))
        self.assertIn(AJENO["body"], resto)
        self.assertEqual(log["returncode"], 23)

        for nombre in ("calls", "enviado"):
            (self.root / nombre).unlink()
        resto, log = self.correr(["--peek", "--wait", ARGS, "--wait", "--full"], segundo=[PROPIO],
                                 ESPERAR_RECEPTORES="2", RECEPTORES=json.dumps(turnos))
        self.assertIn(AJENO["body"], resto)
        self.assertEqual((log["code"], log["outcome"]), ("receptor_error", "degraded"))

    def test_receptor_reabierto_no_arranca(self):
        resto, log = self.correr(["--peek", "--wait", ARGS, "--full"], segundo=[PROPIO],
                                 RECEPTORES=json.dumps([self.turno(AJENO, ROMPER="1")]),
                                 DEMORA_ENVIO="1", RESTAURAR="1")
        self.assertIn(AJENO["body"], resto)
        self.assertEqual((log["code"], log["returncode"], log["propio"]), ("receptor_error", 0, True))

    def test_reabre_con_un_ajeno_mayor_que_el_pipe(self):
        grande = dict(AJENO, body="Primera" + "x" * 70000 + "Última")
        resto, log = self.correr(["--peek", "--wait", ARGS, "--wait", "--full"], segundo=[PROPIO],
                                 ESPERAR_RECEPTORES="2", RECEPTORES=json.dumps([self.turno(grande)]))
        self.assertIn(grande["body"], resto)
        self.assertEqual(log["ajenos"], 1)

    def cortar_en(self, punto, **opciones):
        for nombre in ("calls", "enviado", "pid", "pids"):
            (self.root / nombre).unlink(missing_ok=True)
        with self.lanzar(inyectar=punto, **opciones) as proc:
            out, err = proc.communicate(timeout=12)
        self.assertEqual(proc.returncode, 128 + signal.SIGTERM, err)
        log = json.loads(err.splitlines()[-1])
        self.assertEqual(log["code"], "SIGTERM")
        pids = self.root / "pids"
        for pid in pids.read_text().split() if pids.exists() else []:
            with self.assertRaises(ProcessLookupError):
                os.kill(int(pid), 0)
        self.assertEqual((out.count("id: msg_otro"), out.count(AJENO["body"])), (1, 1), out[:300])
        return log

    def test_senal_entre_abrir_y_anotar(self):
        casos = (("abrir_receptor_1", dict(RECEPTORES=json.dumps([self.turno(AJENO)]))),
                 ("abrir_segunda_1", dict(espera=[], segundo=[AJENO])))
        for punto, opciones in casos:
            with self.subTest(punto=punto):
                self.cortar_en(punto, **opciones)

    def test_senal_entre_reabrir_y_anotar(self):
        turnos = [self.turno(OTRO), self.turno(AJENO)]
        log = self.cortar_en("abrir_receptor_2", RECEPTORES=json.dumps(turnos), DORMIR_ENVIO="1")
        self.assertEqual(log["reaperturas"], 1)

    def test_senal_entre_leer_y_guardar(self):
        casos = (("leer_receptor", dict(RECEPTORES=json.dumps([self.turno(AJENO)]), DORMIR_ENVIO="1")),
                 ("leer_segunda", dict(espera=[], segundo=[AJENO])))
        for punto, opciones in casos:
            with self.subTest(punto=punto):
                self.cortar_en(punto, **opciones)

    def test_senal_mientras_muestra(self):
        for opciones in (dict(espera=[AJENO]), dict(espera=[], segundo=[AJENO])):
            with self.subTest(opciones=list(opciones)):
                self.cortar_en("mostrar", **opciones)

    def no_reabre(self, turno, **opciones):
        for nombre in ("calls", "enviado"):
            (self.root / nombre).unlink(missing_ok=True)
        opciones.setdefault("DEMORA_ENVIO", ".5")
        resto, log = self.correr(["--peek", "--wait", ARGS, "--full"], RECEPTORES=json.dumps([turno]),
                                 segundo=[PROPIO], **opciones)
        self.assertEqual(log["reaperturas"], 0)
        return resto

    def test_sin_identidad_de_pestana_no_reabre(self):
        self.no_reabre(self.turno(AJENO), ORCA_TERMINAL_HANDLE="")

    def test_receptor_con_error_no_reabre(self):
        self.no_reabre(self.turno(AJENO, FALLA="1"))

    def test_lote_ilegible_no_reabre(self):
        self.assertIn("{roto", self.no_reabre(self.turno(RECEPTOR="{roto")))

    def test_lote_vacio_no_reabre(self):
        self.no_reabre(self.turno())

    def test_lote_mixto_no_reabre(self):
        guardia = dict(OTRO, from_handle="term_mio")
        for lote in ([AJENO, guardia], [guardia, AJENO]):
            with self.subTest(primero=lote[0]["id"]):
                self.no_reabre(self.turno(*lote))

    def test_comando_terminado_no_reabre(self):
        self.no_reabre(self.turno(AJENO), inyectar="comando_terminado", DEMORA_ENVIO=".3")

    def test_propios_repartidos_entre_receptores_sin_segunda_lectura(self):
        turnos = [self.turno(dict(PROPIO, from_handle="term_sup")),
                  self.turno({"id": "msg_dos", "from_handle": "term_mio"}, INMEDIATO="")]
        _, log = self.correr(["--peek", "--wait", ARGS, "--wait"], salida="messageId=msg_mio\nmessageId=msg_dos\n",
                             ESPERAR_RECEPTORES="2", RECEPTORES=json.dumps(turnos))
        self.assertEqual((log["code"], log["ajenos"], log["reaperturas"]), ("ok", 0, 1))
