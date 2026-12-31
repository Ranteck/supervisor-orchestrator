"""Pruebas de críticos y permisos de la revisión de integridad (paso 3: REQ-8, 9, 11, 16)."""
import contextlib
import hashlib
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "supervisar" / "scripts"
CLI = SCRIPTS / "integridad.py"


def cargar(nombre="integridad_permisos_test", archivo="integridad.py", carpeta=SCRIPTS):
    loader = importlib.machinery.SourceFileLoader(nombre, str(carpeta / archivo))
    spec = importlib.util.spec_from_loader(nombre, loader)
    modulo = importlib.util.module_from_spec(spec)
    loader.exec_module(modulo)
    return modulo


def intent_md(estado="aceptado"):
    return f"# Intent\nEstado: {estado} · Fecha: 2026-12-30\n\n## Problema\nPrueba.\n"


class BasePermisos(unittest.TestCase):
    def setUp(self):
        environ = mock.patch.dict(os.environ)
        environ.start()
        self.addCleanup(environ.stop)
        os.environ.pop("SUPERVISAR_CONTROL_DIR", None)
        os.environ.pop("XDG_STATE_HOME", None)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        os.environ.update(
            HOME=str(self.home),
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL="/dev/null",
            ORCA_TERMINAL_HANDLE="term_pide",
        )
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.test")
        self.git("config", "supervisar.principal", "main")
        self.commit({
            "src/a.py": "a = 1\n",
            "src/b.py": "b = 1\n",
            "skills/demo/SKILL.md": "# Skill\n",
        })
        self.git("checkout", "-qb", "rama")

        self.control = self.home / ".local/state/supervisar-control/repos" / hashlib.sha256(
            os.fsencode((self.repo / ".git").resolve())).hexdigest()
        self.registro = self.control / "integridad.jsonl"
        self.despachos = self.home / ".local/state/supervisar/despachos.jsonl"

        # Orca falso en PATH
        self.datos_orca = self.root / "orca_datos.json"
        bin_dir = self.root / "bin"
        bin_dir.mkdir()
        orca = bin_dir / "orca"
        orca.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys\n"
            "from pathlib import Path\n"
            "datos = json.loads(Path(os.environ['DATOS_ORCA']).read_text())\n"
            "cmd = sys.argv[2]\n"
            "if cmd in datos and isinstance(datos[cmd], dict) and datos[cmd].get('__fail__'):\n"
            "    print(json.dumps({'ok': False, 'error': datos[cmd]['__fail__']}))\n"
            "    sys.exit(1)\n"
            "print(json.dumps({'ok': True, 'result': datos[cmd]}))\n"
        )
        orca.chmod(0o755)
        os.environ["PATH"] = f"{bin_dir}:{os.environ['PATH']}"
        os.environ["DATOS_ORCA"] = str(self.datos_orca)

        self.sup = self.repo / ".git/supervisar"
        self.sup.mkdir(parents=True, exist_ok=True)
        (self.sup / "run").write_text("run_sup")
        self.mail = []
        self.orca = {
            "inbox": {"messages": self.mail},
            "run-current": {"runId": "run_demo"},
        }
        self.guardar_orca()
        self.scripts_dir = SCRIPTS

    def usar_copia_scripts(self, medir_codigo: str | None = None):
        copia = self.root / "scripts"
        if copia.exists():
            shutil.rmtree(copia)
        shutil.copytree(SCRIPTS, copia, ignore=shutil.ignore_patterns("__pycache__"))
        if medir_codigo is not None:
            (copia / "integridad_medir.py").write_text(medir_codigo, encoding="utf-8")
        self.scripts_dir = copia
        return copia

    def guardar_orca(self):
        self.datos_orca.write_text(json.dumps(self.orca), encoding="utf-8")

    def cli(self, *args):
        self.guardar_orca()
        return subprocess.run(
            [sys.executable, str(self.scripts_dir / "integridad.py"), *args],
            cwd=self.repo,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
        )

    def git(self, *args, ok=True):
        result = subprocess.run(
            ["/usr/bin/git", *args],
            cwd=self.repo,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
        )
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def commit(self, archivos, mensaje="cambio"):
        for ruta, texto in archivos.items():
            destino = self.repo / ruta
            if texto is None:
                destino.unlink()
                continue
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(texto, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-qm", mensaje)
        return self.git("rev-parse", "HEAD")

    def integrar(self, rama="rama"):
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", "merge", rama)
        head = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", rama)
        return head

    def oid(self, ref, ruta):
        return self.git("rev-parse", f"{ref}:{ruta}")

    def sembrar(self, *filas):
        self.control.mkdir(parents=True, exist_ok=True)
        with self.registro.open("a", encoding="utf-8") as archivo:
            for fila in filas:
                archivo.write(fila if isinstance(fila, str) else json.dumps(fila) + "\n")

    def eventos(self):
        if not self.registro.exists():
            return []
        return [json.loads(linea) for linea in self.registro.read_text(encoding="utf-8").splitlines() if linea]

    def poner_modo(self, modo="freno", sueltos=True, referencia="msg_modo0"):
        self.sembrar({
            "evento": "modo",
            "fecha": "2026-12-30T00:00:00+00:00",
            "modo": modo,
            "sueltos": sueltos,
            "referencia": referencia,
        })

    def anotar_despacho(self, ctx="ctx_rev", bolsa="claude_pro", ejecutor="claude", run="run_demo"):
        self.despachos.parent.mkdir(parents=True, exist_ok=True)
        linea = {
            "evento": "despacho",
            "despacho": ctx,
            "run": run,
            "bolsa": bolsa,
            "ejecutor": ejecutor,
            "hora": "2026-12-30T00:00:00+00:00",
        }
        with self.despachos.open("a", encoding="utf-8") as archivo:
            archivo.write(json.dumps(linea) + "\n")

    def correo(self, ident, cuerpo, **campos):
        self.mail.append({
            "id": ident,
            "created_at": "2026-12-30 12:00:00",
            "subject": "informe",
            "body": cuerpo,
            "from_handle": "term_otro",
            "to_handle": "run:run_demo",
            **campos,
        })

    def responder_denis(self, msg_pregunta, asunto, cuerpo, reply_id="msg_r1", respuesta="a",
                        canal="panel", subject_pregunta=None):
        subj = subject_pregunta if subject_pregunta is not None else asunto
        self.correo(msg_pregunta, cuerpo, subject=subj, to_handle="run:run_sup")
        if respuesta is not None:
            self.correo(reply_id, respuesta, subject="Re: " + asunto, thread_id=msg_pregunta,
                        created_at="2026-12-30 12:05:00", to_handle="run:run_sup")
            with (self.sup / "respuestas.jsonl").open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"reply_id": reply_id, "canal": canal}) + "\n")

    def consumo(self):
        return {
            "entrada": 100,
            "cache": 0,
            "salida": 10,
            "antes": {"5h": 80, "semana": 90},
            "despues": {"5h": 75, "semana": 88},
            "cortada": False,
            "otra_sesion": False,
        }

    def sembrar_revision_y_critico(self, base, commit, lista, *, intent="intent/x",
                                   rev_id="i_1", crit_id="k_1", pasada=1, ruta="src/a.py",
                                   estado="abierto"):
        mod = cargar()
        with contextlib.chdir(self.repo):
            reqs = mod.requisitos(commit, [intent] if intent else [])
        self.sembrar({
            "evento": "revision",
            "fecha": "2026-12-30T00:01:00+00:00",
            "id": rev_id,
            "intent": intent,
            "base": base,
            "commit": commit,
            "lista": lista,
            "requisitos": reqs,
            "pasada": pasada,
            "partes": 1,
            "resultado": "completa",
            "motivo": "",
            "consumo": self.consumo(),
        })
        self.sembrar({
            "evento": "critico",
            "fecha": "2026-12-30T00:01:01+00:00",
            "id": crit_id,
            "revision": rev_id,
            "intent": intent,
            "ruta": ruta,
            "linea": 1,
            "titulo": "falla grave en la validación",
            "estado": estado,
            "referencia": None,
        })

    def preparar_worker(self, ctx="ctx_rev", titulo="refutación k_1", body="Prueba repetible: pytest falla",
                        files_modified=None, role="worker", outcome="succeeded", handle="term_otro",
                        run="run_demo", con_despacho=True, bolsa="claude_pro", ejecutor="claude"):
        worker = {
            "dispatchId": ctx,
            "runId": run,
            "taskId": "task_ref",
            "agentTerminalHandle": handle,
            "projection": {"role": role},
        }
        tarea = {"id": "task_ref", "task_title": titulo, "created_at": "2026-12-30 11:00:00"}
        dispatch = {"id": ctx, "runId": run, "dispatchedAt": "2026-12-30 11:30:00"}
        self.orca.update({
            "worker-list": {"workers": [worker], "page": {"total": 1, "hasMore": False}},
            "task-list": {"tasks": [tarea]},
            "worker-show": {"dispatch": dispatch},
        })
        payload = {"dispatchId": ctx, "outcome": outcome,
                   "filesModified": [] if files_modified is None else files_modified}
        self.correo("msg_wd_" + ctx, body, type="worker_done", run_id=run, from_handle=handle, payload=payload)
        if con_despacho:
            self.anotar_despacho(ctx=ctx, bolsa=bolsa, ejecutor=ejecutor, run=run)


class Refutar(BasePermisos):
    def setUp(self):
        super().setUp()
        self.commit({"intent/x/intent.md": intent_md("aceptado")})
        self.base = self.integrar()
        self.head = self.commit({"intent/x/avance.md": "1\n", "src/a.py": "a = 2\n", "src/b.py": "b = 2\n"})
        self.lista = [
            ["src/a.py", self.oid(self.base, "src/a.py"), self.oid(self.head, "src/a.py")],
            ["src/b.py", self.oid(self.base, "src/b.py"), self.oid(self.head, "src/b.py")],
        ]
        self.poner_modo("freno", sueltos=True)
        self.sembrar_revision_y_critico(self.base, self.head, self.lista)

    def test_refutar_valido_sin_run_y_deja_critico_abierto(self):
        marca = self.root / "no_ejecutar"
        evidencia = f"Reproducción:\n$(touch {marca})\nEl test pasa con a = 2."
        self.preparar_worker(body=evidencia)
        res = self.cli("refutar", "--critico", "k_1", "--worker", "ctx_rev")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertFalse(marca.exists())
        replicas = [e for e in self.eventos() if e["evento"] == "replica"]
        self.assertEqual(len(replicas), 1)
        self.assertEqual(replicas[0]["critico"], "k_1")
        self.assertEqual(replicas[0]["worker"], "ctx_rev")
        self.assertEqual(replicas[0]["evidencia"], evidencia)
        mod = cargar()
        self.assertEqual(mod.criticos(self.eventos())["k_1"]["estado"], "abierto")

    def test_segunda_replica_rechazada_y_manda_a_denis(self):
        self.preparar_worker(ctx="ctx_1")
        self.assertEqual(self.cli("refutar", "--critico", "k_1", "--worker", "ctx_1", "--run", "run_demo").returncode, 0)
        self.mail.clear()
        self.preparar_worker(ctx="ctx_2")
        res = self.cli("refutar", "--critico", "k_1", "--worker", "ctx_2", "--run", "run_demo")
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
        self.assertIn("pedir aceptar k_1", res.stdout)
        self.assertEqual(len([e for e in self.eventos() if e["evento"] == "replica"]), 1)

    def test_critico_inexistente_o_cerrado_rechaza(self):
        self.preparar_worker()
        res_no = self.cli("refutar", "--critico", "k_no", "--worker", "ctx_rev")
        self.assertEqual(res_no.returncode, 4, res_no.stdout + res_no.stderr)
        self.sembrar({
            "evento": "critico",
            "fecha": "2026-12-30T00:02:00+00:00",
            "id": "k_1",
            "revision": "i_1",
            "intent": "intent/x",
            "ruta": "src/a.py",
            "linea": 1,
            "titulo": "falla grave en la validación",
            "estado": "arreglado",
            "referencia": "i_2",
        })
        res_cerrado = self.cli("refutar", "--critico", "k_1", "--worker", "ctx_rev")
        self.assertEqual(res_cerrado.returncode, 4, res_cerrado.stdout + res_cerrado.stderr)

    def test_tercera_pasada_ya_hecha_rechaza(self):
        self.sembrar_revision_y_critico(self.base, self.head, self.lista,
                                        rev_id="i_3", crit_id="k_3", pasada=3)
        self.preparar_worker(titulo="refutación k_3")
        res = self.cli("refutar", "--critico", "k_3", "--worker", "ctx_rev")
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
        self.assertIn("pedir aceptar k_3", res.stdout)
        self.assertEqual([e for e in self.eventos() if e["evento"] == "replica"], [])

    def test_las_pasadas_de_otra_rama_no_cuentan_para_un_suelto(self):
        self.sembrar_revision_y_critico(self.base, self.head, self.lista, intent=None,
                                        rev_id="i_4", crit_id="k_4")
        self.git("checkout", "-qB", "ajena", self.base)
        ajena = self.commit({"src/a.py": "a = 3\n"})
        self.sembrar_revision_y_critico(self.base, ajena, self.lista, intent=None,
                                        rev_id="i_5", crit_id="k_5", pasada=3)
        self.preparar_worker(titulo="refutación k_4")
        res = self.cli("refutar", "--critico", "k_4", "--worker", "ctx_rev")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_un_suelto_cuenta_las_pasadas_que_siguieron_a_la_del_critico(self):
        self.sembrar_revision_y_critico(self.base, self.head, self.lista, intent=None,
                                        rev_id="i_4", crit_id="k_4")
        despues = self.commit({"src/a.py": "a = 3\n"})
        self.sembrar_revision_y_critico(self.base, despues, self.lista, intent=None,
                                        rev_id="i_5", crit_id="k_5", pasada=3)
        self.preparar_worker(titulo="refutación k_4")
        res = self.cli("refutar", "--critico", "k_4", "--worker", "ctx_rev")
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
        self.assertIn("pedir aceptar k_4", res.stdout)

    def test_refuto_quien_implemento_rechaza(self):
        # Implementador tocó src/b.py (otro archivo de la lista de la revisión).
        self.correo("msg_autor", "hecho", type="worker_done", run_id="run_demo",
                    from_handle="term_autor", payload={"dispatchId": "ctx_autor", "filesModified": ["src/b.py"]})
        self.preparar_worker(handle="term_autor")
        res = self.cli("refutar", "--critico", "k_1", "--worker", "ctx_rev")
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
        self.assertEqual([e for e in self.eventos() if e["evento"] == "replica"], [])

    def test_titulo_incorrecto_rechaza(self):
        self.preparar_worker(titulo="otra tarea")
        res = self.cli("refutar", "--critico", "k_1", "--worker", "ctx_rev")
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)

    def test_worker_de_codex_rechaza(self):
        for bolsa, ejecutor in (("codex_plus", "codex"), ("codex_plus", "otro"), ("otra", "codex")):
            with self.subTest(bolsa=bolsa, ejecutor=ejecutor):
                self.mail.clear()
                self.despachos.unlink(missing_ok=True)
                self.preparar_worker(bolsa=bolsa, ejecutor=ejecutor)
                res = self.cli("refutar", "--critico", "k_1", "--worker", "ctx_rev")
                self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
                self.assertIn("Codex", res.stdout)
                self.assertEqual([e for e in self.eventos() if e["evento"] == "replica"], [])

    def test_sin_linea_en_despachos_rechaza(self):
        self.preparar_worker(con_despacho=False)
        res = self.cli("refutar", "--critico", "k_1", "--worker", "ctx_rev")
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
        self.assertIn("despachos.jsonl", res.stdout)
        self.assertEqual([e for e in self.eventos() if e["evento"] == "replica"], [])

    def test_evidencia_vacia_o_larga_rechaza_y_tope_exacto_pasa(self):
        for mala in ("", "   \n\t  ", "x" * 8001):
            with self.subTest(largo=len(mala)):
                self.mail.clear()
                self.despachos.unlink(missing_ok=True)
                self.preparar_worker(body=mala)
                res = self.cli("refutar", "--critico", "k_1", "--worker", "ctx_rev")
                self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
                self.assertEqual([e for e in self.eventos() if e["evento"] == "replica"], [])
        self.mail.clear()
        self.despachos.unlink(missing_ok=True)
        exacta = "y" * 8000
        self.preparar_worker(body=exacta)
        res = self.cli("refutar", "--critico", "k_1", "--worker", "ctx_rev")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual([e for e in self.eventos() if e["evento"] == "replica"][0]["evidencia"], exacta)

    def test_error_de_orca_sale_1(self):
        self.preparar_worker()
        self.orca["worker-list"] = {"__fail__": "caido"}
        res = self.cli("refutar", "--critico", "k_1", "--worker", "ctx_rev")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)


class PedirYHabilitarModo(BasePermisos):
    def escribir_medir(self, *, aprobado=True, corridas_ensayo=6, sembradas=4, detectadas=3, falsos=0,
                       corridas_consumo=6, p5h=12.5, semana=3.2):
        codigo = (
            "def resumen_ensayo(eventos, desde=None):\n"
            f"    return {{'corridas': {corridas_ensayo}, 'sembradas': {sembradas}, "
            f"'detectadas': {detectadas}, 'criticos_falsos': {falsos}, 'aprobado': {aprobado!r}}}\n"
            "def consumo_medio(eventos):\n"
            f"    return {{'corridas': {corridas_consumo}, '5h': {p5h!r}, 'semana': {semana!r}}}\n"
        )
        self.usar_copia_scripts(codigo)

    def test_pedir_modo_freno_sin_integridad_medir_rechaza(self):
        (self.usar_copia_scripts(None) / "integridad_medir.py").unlink()
        res = self.cli("pedir", "modo", "freno")
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
        self.assertIn("integridad_medir", res.stdout)
        self.assertIn('"code":"sin_integridad_medir"', res.stderr)

    def test_req16_freno_sin_ensayo_aprobado_rechaza(self):
        self.escribir_medir(aprobado=False, corridas_ensayo=4, detectadas=2, falsos=1)
        res = self.cli("pedir", "modo", "freno")
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
        self.assertIn("ensayo", res.stdout.lower())
        self.assertIn("4/6", res.stdout)
        self.assertIn("1", res.stdout)

    def test_sueltos_solo_con_freno_y_con_consumo_medido(self):
        self.escribir_medir(aprobado=True, corridas_consumo=0, p5h=None, semana=None)
        for modo in ("apagado", "ensayo"):
            with self.subTest(modo=modo):
                res = self.cli("pedir", "modo", modo, "--sueltos")
                self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
        res_sin = self.cli("pedir", "modo", "freno", "--sueltos")
        self.assertEqual(res_sin.returncode, 4, res_sin.stdout + res_sin.stderr)
        self.assertIn("consumo", res_sin.stdout.lower())

        self.escribir_medir(aprobado=True, corridas_consumo=6, p5h=12.5, semana=3.2)
        res_ok = self.cli("pedir", "modo", "freno", "--sueltos")
        self.assertEqual(res_ok.returncode, 0, res_ok.stdout + res_ok.stderr)
        asunto, cuerpo = res_ok.stdout.splitlines()
        self.assertTrue(asunto.startswith("pregunta: "))
        self.assertIn("12.5", cuerpo)
        self.assertIn("3.2", cuerpo)
        resumen = cuerpo.split(" · resumen: ")[1]
        self.assertLessEqual(len(resumen), 500)
        self.assertIn("Elegí la opción sola: con un comentario no autoriza.", resumen)

    def test_req11_habilitar_modo_comentario_alterada_reemplazo_idempotencia_y_vieja(self):
        self.escribir_medir(aprobado=True)
        res = self.cli("pedir", "modo", "ensayo")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        asunto, cuerpo = res.stdout.splitlines()
        self.assertIn("opciones: a)", cuerpo)
        self.assertIn(" · b)", cuerpo)
        self.assertIn(" · versión: ", cuerpo)
        self.assertIn(" · contexto: ", cuerpo)
        resumen = cuerpo.split(" · resumen: ")[1]
        self.assertLessEqual(len(resumen), 500)

        # 'a' con comentario no autoriza.
        self.responder_denis("msg_m1", asunto, cuerpo, reply_id="msg_r1", respuesta="a pero solo hoy")
        self.assertEqual(self.cli("habilitar", "--pregunta", "msg_m1").returncode, 4)
        self.assertEqual([e for e in self.eventos() if e["evento"] == "modo"], [])

        # 'b' no autoriza.
        self.mail.clear()
        self.responder_denis("msg_m2", asunto, cuerpo, reply_id="msg_r2", respuesta="b")
        self.assertEqual(self.cli("habilitar", "--pregunta", "msg_m2").returncode, 4)

        # Pregunta alterada no autoriza.
        self.mail.clear()
        self.responder_denis("msg_m3", asunto, cuerpo.replace("ensayo", "freno"), reply_id="msg_r3", respuesta="a")
        self.assertEqual(self.cli("habilitar", "--pregunta", "msg_m3").returncode, 4)

        # Pregunta con ' · reemplaza a msg_m1' sí habilita y repetirla no duplica.
        self.mail.clear()
        self.responder_denis("msg_m4", asunto, cuerpo, reply_id="msg_r4", respuesta="a",
                             subject_pregunta=asunto + " · reemplaza a msg_m1")
        self.assertEqual(self.cli("habilitar", "--pregunta", "msg_m4").returncode, 0)
        self.assertEqual(self.cli("habilitar", "--pregunta", "msg_m4").returncode, 0)
        modos = [e for e in self.eventos() if e["evento"] == "modo"]
        self.assertEqual(len(modos), 1)
        self.assertEqual((modos[0]["modo"], modos[0]["sueltos"], modos[0]["referencia"]), ("ensayo", False, "msg_m4"))

        # Ahora se pasa a freno; la pregunta vieja msg_m4 ya aplicada no puede volver a cambiar el modo.
        res_f = self.cli("pedir", "modo", "freno")
        self.assertEqual(res_f.returncode, 0, res_f.stdout + res_f.stderr)
        asunto_f, cuerpo_f = res_f.stdout.splitlines()
        self.responder_denis("msg_m5", asunto_f, cuerpo_f, reply_id="msg_r5", respuesta="a")
        self.assertEqual(self.cli("habilitar", "--pregunta", "msg_m5").returncode, 0)
        self.assertEqual(self.events_last_modo(), ("freno", False, "msg_m5"))

        res_vieja = self.cli("habilitar", "--pregunta", "msg_m4")
        self.assertEqual(res_vieja.returncode, 4, res_vieja.stdout + res_vieja.stderr)
        self.assertEqual(self.events_last_modo(), ("freno", False, "msg_m5"))

    def test_req11_una_respuesta_con_comentario_no_habilita(self):
        self.escribir_medir(aprobado=True)
        asunto, cuerpo = self.cli("pedir", "modo", "ensayo").stdout.splitlines()
        for n, respuesta in enumerate(("a) pero solo hoy", "a, pero solo hoy", "a. solo hoy")):
            with self.subTest(respuesta=respuesta):
                self.mail.clear()
                self.responder_denis(f"msg_c{n}", asunto, cuerpo, reply_id=f"msg_s{n}", respuesta=respuesta)
                self.assertEqual(self.cli("habilitar", "--pregunta", f"msg_c{n}").returncode, 4)

    def events_last_modo(self):
        modos = [e for e in self.eventos() if e["evento"] == "modo"]
        return (modos[-1]["modo"], modos[-1]["sueltos"], modos[-1]["referencia"])


class PedirYHabilitarAceptarYSaltear(BasePermisos):
    def setUp(self):
        super().setUp()
        self.commit({"intent/x/intent.md": intent_md("aceptado")})
        self.c0 = self.integrar()
        self.c1 = self.commit({"intent/x/avance.md": "1\n", "src/a.py": "a = 2\n"})
        self.lista1 = [["src/a.py", self.oid(self.c0, "src/a.py"), self.oid(self.c1, "src/a.py")]]
        self.poner_modo("freno", sueltos=True)

    def test_aceptar_critico_idempotencia_y_otra_pasada(self):
        self.sembrar_revision_y_critico(self.c0, self.c1, self.lista1)
        res = self.cli("pedir", "aceptar", "k_1")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        asunto, cuerpo = res.stdout.splitlines()
        self.assertTrue(asunto.startswith("pregunta: "))
        self.assertLessEqual(len(cuerpo.split(" · resumen: ")[1]), 500)
        self.assertIn("Elegí la opción sola: con un comentario no autoriza.", cuerpo)

        # Si hay otra pasada completa antes de habilitar, se rechaza y hay que volver a preguntar.
        self.sembrar_revision_y_critico(self.c0, self.c1, self.lista1, rev_id="i_2", crit_id="k_2", pasada=2)
        self.responder_denis("msg_a1", asunto, cuerpo, reply_id="msg_r1", respuesta="a")
        res_vieja = self.cli("habilitar", "--pregunta", "msg_a1")
        self.assertEqual(res_vieja.returncode, 4, res_vieja.stdout + res_vieja.stderr)
        self.assertEqual([e for e in self.eventos() if e["evento"] == "permiso"], [])

        # Pregunta nueva para la última revisión completa sí habilita; repetir no duplica.
        res2 = self.cli("pedir", "aceptar", "k_1")
        self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)
        asunto2, cuerpo2 = res2.stdout.splitlines()
        self.mail.clear()
        self.responder_denis("msg_a2", asunto2, cuerpo2, reply_id="msg_r2", respuesta="a")
        self.assertEqual(self.cli("habilitar", "--pregunta", "msg_a2").returncode, 0)
        self.assertEqual(self.cli("habilitar", "--pregunta", "msg_a2").returncode, 0)
        permisos = [e for e in self.eventos() if e["evento"] == "permiso" and e["que"] == "aceptar"]
        crits = [e for e in self.eventos() if e["evento"] == "critico" and e["id"] == "k_1" and e["estado"] == "aceptado"]
        self.assertEqual(len(permisos), 1)
        self.assertEqual(len(crits), 1)
        self.assertEqual(permisos[0]["referencia"], "msg_a2")
        self.assertEqual(crits[0]["referencia"], "msg_a2")

        mod = cargar()
        self.assertEqual(mod.criticos(self.eventos())["k_1"]["estado"], "aceptado")

    def pedir_aceptar(self):
        res = self.cli("pedir", "aceptar", "k_1")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res.stdout.splitlines()

    def replicar(self):
        self.sembrar({"evento": "replica", "fecha": "2026-12-30T00:02:00+00:00", "critico": "k_1",
                      "worker": "ctx_rev", "evidencia": "no falla"})

    def test_aceptar_explica_el_error_la_replica_y_que_codex_lo_mantuvo(self):
        self.sembrar_revision_y_critico(self.c0, self.c1, self.lista1)
        base = ("Codex marcó un error crítico en src/a.py:1: «falla grave en la validación».{} "
                "Con «a» el cambio entra sin arreglarlo; con «b» sigue frenado. "
                "Elegí la opción sola: con un comentario no autoriza.")
        asunto, cuerpo = self.pedir_aceptar()
        self.assertNotIn("k_1", asunto)
        self.assertNotIn("crítico", asunto)
        self.assertEqual(cuerpo.split(" · resumen: ")[1], base.format(""))
        self.replicar()
        self.assertEqual(self.pedir_aceptar()[1].split(" · resumen: ")[1],
                         base.format(" Otro agente lo discute."))
        self.sembrar_revision_y_critico(self.c0, self.c1, self.lista1, rev_id="i_2", crit_id="k_2", pasada=2)
        self.assertEqual(self.pedir_aceptar()[1].split(" · resumen: ")[1],
                         base.format(" Otro agente lo discute y Codex ya lo mantuvo."))

    def test_aceptar_recorta_el_titulo_y_nunca_las_consecuencias(self):
        self.sembrar_revision_y_critico(self.c0, self.c1, self.lista1)
        largo = [e for e in self.eventos() if e["evento"] == "critico"][-1]
        self.sembrar({**largo, "titulo": "x" * 900})
        resumen = self.pedir_aceptar()[1].split(" · resumen: ")[1]
        self.assertEqual(len(resumen), 500)
        self.assertIn("…». Con «a» el cambio entra sin arreglarlo; con «b» sigue frenado.", resumen)

    def test_una_replica_entre_pregunta_y_respuesta_rechaza_y_repetir_es_inocuo(self):
        self.sembrar_revision_y_critico(self.c0, self.c1, self.lista1)
        asunto, cuerpo = self.pedir_aceptar()
        self.replicar()
        self.responder_denis("msg_a1", asunto, cuerpo)
        res = self.cli("habilitar", "--pregunta", "msg_a1")
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
        self.assertIn('"code":"pregunta_alterada"', res.stderr)
        asunto, cuerpo = self.pedir_aceptar()
        self.mail.clear()
        self.responder_denis("msg_a2", asunto, cuerpo, reply_id="msg_r2")
        self.assertEqual(self.cli("habilitar", "--pregunta", "msg_a2").returncode, 0)
        antes = self.eventos()
        self.assertEqual(self.cli("habilitar", "--pregunta", "msg_a2").returncode, 0)
        self.assertEqual(self.eventos(), antes)

    def test_un_aceptar_pedido_para_otro_contenido_no_vale(self):
        self.sembrar_revision_y_critico(self.c0, self.c1, self.lista1)
        asunto, cuerpo = self.pedir_aceptar()
        c2 = self.commit({"src/a.py": "a = 3\n"})
        otra = [["src/a.py", self.oid(self.c0, "src/a.py"), self.oid(c2, "src/a.py")]]
        anterior = next(e for e in self.eventos() if e["evento"] == "revision")
        self.sembrar({**anterior, "id": "i_2", "commit": c2, "lista": otra, "pasada": 2})
        self.responder_denis("msg_a1", asunto, cuerpo)
        res = self.cli("habilitar", "--pregunta", "msg_a1")
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
        self.assertEqual([e for e in self.eventos() if e["evento"] == "permiso"], [])

    def test_saltear_dice_que_pasa_con_cada_opcion(self):
        res = self.cli("pedir", "saltear", "--rama", "rama")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(res.stdout.splitlines()[1].split(" · resumen: ")[1],
                         "Con «a» el cambio entra sin que Codex lo revise (1 archivo); con «b» sigue frenado. "
                         "Elegí la opción sola: con un comentario no autoriza.")

    def test_saltear_con_aplazos_archiva_sin_nueva_pregunta_y_nuevo_aplazo_frena(self):
        # Entrega 1 aplazada.
        res_apl = self.cli("aplazar", "--rama", "rama", "--intent", "x")
        self.assertEqual(res_apl.returncode, 0, res_apl.stdout + res_apl.stderr)
        self.integrar()

        # Entrega 2 suma src/b.py sin aplazar; tiene también un crítico abierto para comprobar el aviso.
        c2 = self.commit({"intent/x/avance.md": "2\n", "src/b.py": "b = 2\n"})
        self.sembrar({
            "evento": "critico",
            "fecha": "2026-12-30T00:02:00+00:00",
            "id": "k_ab",
            "revision": "i_0",
            "intent": "intent/x",
            "ruta": "src/a.py",
            "linea": 1,
            "titulo": "abierto",
            "estado": "abierto",
            "referencia": None,
        })
        res = self.cli("pedir", "saltear", "--rama", "rama")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        asunto, cuerpo = res.stdout.splitlines()
        self.assertIn("k_ab", cuerpo)
        self.assertIn("crítico", cuerpo.lower())
        self.assertLessEqual(len(cuerpo.split(" · resumen: ")[1]), 500)

        # Si cambia la rama entre la pregunta y habilitar, se rechaza.
        self.commit({"src/b.py": "b = 3\n"})
        self.responder_denis("msg_s1", asunto, cuerpo, reply_id="msg_r1", respuesta="a")
        self.assertEqual(self.cli("habilitar", "--pregunta", "msg_s1").returncode, 4)

        # Pregunta fresca sobre la rama actual sí habilita; repetir no duplica.
        c2b = self.git("rev-parse", "HEAD")
        res2 = self.cli("pedir", "saltear", "--rama", "rama")
        self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)
        asunto2, cuerpo2 = res2.stdout.splitlines()
        self.mail.clear()
        self.responder_denis("msg_s2", asunto2, cuerpo2, reply_id="msg_r2", respuesta="a")
        self.assertEqual(self.cli("habilitar", "--pregunta", "msg_s2").returncode, 0)
        self.assertEqual(self.cli("habilitar", "--pregunta", "msg_s2").returncode, 0)
        permisos = [e for e in self.eventos() if e["evento"] == "permiso" and e["que"] == "saltear"]
        self.assertEqual(len(permisos), 2)
        self.assertEqual({e["referencia"] for e in permisos}, {"msg_s2"})

        # Cerramos el crítico aparte para comprobar que saltear destraba la revisión y el archivo.
        self.sembrar({
            "evento": "critico",
            "fecha": "2026-12-30T00:03:00+00:00",
            "id": "k_ab",
            "revision": "i_0",
            "intent": "intent/x",
            "ruta": "src/a.py",
            "linea": 1,
            "titulo": "abierto",
            "estado": "arreglado",
            "referencia": "i_1",
        })
        mod = cargar()
        with contextlib.chdir(self.repo):
            self.assertEqual(mod.revisar(self.c1, c2b), [])
        self.integrar()

        # Archivar en un avance posterior pasa SIN nueva pregunta.
        self.git("checkout", "-qB", "archivar", "main")
        (self.repo / "intent/archivo").mkdir(parents=True, exist_ok=True)
        self.git("mv", "intent/x", "intent/archivo/x")
        self.git("commit", "-qm", "archivar")
        c_arch = self.git("rev-parse", "HEAD")
        with contextlib.chdir(self.repo):
            self.assertEqual(mod.revisar(c2b, c_arch), [])

        # Un aplazo nuevo después de saltear vuelve a frenar el archivo.
        self.git("checkout", "-qB", "nuevo_apl", c2b)
        c3 = self.commit({"intent/x/avance.md": "3\n", "src/b.py": "b = 4\n"})
        self.assertEqual(self.cli("aplazar", "--rama", "nuevo_apl", "--intent", "x").returncode, 0)
        with contextlib.chdir(self.repo):
            faltas = mod.revisar(c3, c_arch)
        self.assertTrue(any(f["motivo"] == "aplazo_pendiente" and f["intent"] == "intent/x" for f in faltas))

    def test_saltear_solo_archivo_con_aplazos_sin_codigo(self):
        self.assertEqual(self.cli("aplazar", "--rama", "rama", "--intent", "x").returncode, 0)
        self.integrar()
        self.git("checkout", "-qB", "archivar", "main")
        (self.repo / "intent/archivo").mkdir(parents=True, exist_ok=True)
        self.git("mv", "intent/x", "intent/archivo/x")
        self.git("commit", "-qm", "archivar")
        c_arch = self.git("rev-parse", "HEAD")
        res = self.cli("pedir", "saltear", "--rama", "archivar")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        asunto, cuerpo = res.stdout.splitlines()
        self.responder_denis("msg_sa", asunto, cuerpo, reply_id="msg_ra", respuesta="a")
        self.assertEqual(self.cli("habilitar", "--pregunta", "msg_sa").returncode, 0)
        mod = cargar()
        with contextlib.chdir(self.repo):
            self.assertEqual(mod.revisar(self.c1, c_arch), [])

    def test_saltear_sin_codigo_ni_aplazos_rechaza(self):
        self.git("checkout", "-qB", "limpia", "main")
        res = self.cli("pedir", "saltear", "--rama", "limpia")
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)


class CriticoEnArchivoSinCambios(unittest.TestCase):
    def test_un_suelto_cuenta_si_su_revision_leyo_algo_que_entra(self):
        permisos = cargar("permisos_bajo_test", "integridad_permisos.py")
        fila = ["hooks/h.py", "1" * 40, "2" * 40]
        revision = {"evento": "revision", "id": "i_1", "intent": None, "resultado": "completa", "lista": [fila]}
        critico = {"evento": "critico", "id": "k_1", "revision": "i_1", "intent": None,
                   "ruta": "hooks/llama.py", "estado": "abierto"}
        eventos = [revision, critico]
        alc = {"intents": [], "lista": [fila]}
        self.assertEqual([c["id"] for c in permisos._criticos_abiertos_de_alcance(alc, {}, {}, eventos)], ["k_1"])
        replica = {"evento": "replica", "critico": "k_1"}
        self.assertIn("lo mantuvo", permisos._estado_replica(eventos + [replica, revision], critico))

if __name__ == "__main__":
    unittest.main()
