"""Puerta, servicio y cliente de la revisión de integridad."""
import contextlib
import io
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

import test_aislado
import test_freno
import test_integridad
from test_integridad_medir import Arnes

SCRIPTS = test_freno.SCRIPTS


class Puerta(unittest.TestCase):
    def setUp(self):
        self.c = test_freno.FrenoTests("run")
        self.c.setUp()
        self.addCleanup(self.c.doCleanups)
        c = self.c
        c.freno(c.repo, "instalar")
        for comando in ("systemd-run", "systemctl"):
            (c.root / "bin" / comando).symlink_to("/usr/bin/false")
        self.registro = c.control / "integridad.jsonl"
        self.base = c.git(c.repo, "rev-parse", "main").stdout.strip()
        self.head = c.commit(c.wt, "skills/demo", "cambio")

    def modo(self, modo="freno"):
        with self.registro.open("a") as salida:
            print(json.dumps({"evento": "modo", "fecha": "2026-12-30", "modo": modo,
                              "sueltos": True, "referencia": "msg_modo"}), file=salida)

    def hook(self, push=False):
        c = self.c
        if push:
            return c.freno(c.wt, "pre-push", "origin", "local", ok=False,
                           input=f"refs/heads/feature {self.head} refs/heads/main {self.base}\n")
        return c.freno(c.repo, "reference-transaction", "prepared", ok=False,
                       input=f"{self.base} {self.head} refs/heads/main\n")

    def pr(self):
        c = self.c
        if c.scripts == SCRIPTS:
            c.fake_gh()
        c.env["FAKE_PR"] = json.dumps({"number": 42, "baseRefOid": self.base, "headRefOid": self.head,
                                       "baseRefName": "main", "headRefName": "remota"})
        return c.freno(c.repo, "pedir", "--operacion", "publicar", "--destino", "github.com/owner/repo#42",
                       "--", "gh", "pr", "merge", "42", "--merge", ok=False)

    def integrar(self):
        return self.c.servir("integrar", "feature")[0]

    def test_req1_cuatro_puertas_sin_recibo(self):
        self.modo()
        for puerta, rama in ((self.hook, "feature"), (lambda: self.hook(True), "feature"),
                             (self.integrar, "feature"), (self.pr, "remota")):
            with self.subTest(puerta=puerta):
                res = puerta()
                self.assertEqual(res.returncode, 4, res)
                self.assertIn("sin_revision", res.stderr)
                self.assertIn("--rama " + rama, res.stdout)
                self.assertIn("skills/demo", res.stdout)

    def apagado(self, puerta):
        antes = puerta()
        self.modo("apagado")
        despues = puerta()
        self.assertEqual((despues.returncode, despues.stdout), (antes.returncode, antes.stdout))
        self.assertNotIn("integridad", despues.stderr)

    def test_apagado_referencia(self):
        self.apagado(self.hook)

    def test_apagado_push(self):
        self.apagado(lambda: self.hook(True))

    def test_apagado_pr(self):
        self.apagado(self.pr)

    def test_apagado_integrar(self):
        self.apagado(self.integrar)

    def test_ensayo_anota_salvo_pr(self):
        self.modo("ensayo")
        antes = self.registro.read_bytes()
        res = self.pr()
        self.assertEqual(res.returncode, 0, res)
        self.assertEqual(self.registro.read_bytes(), antes)
        self.hook()
        self.assertEqual(json.loads(self.registro.read_text().splitlines()[-1])["evento"], "sin_revision")

    def test_permiso_se_conserva(self):
        c = self.c
        c.approve(c.wt)
        self.modo()
        self.assertEqual(self.integrar().returncode, 4)
        self.modo("apagado")
        self.assertEqual(self.integrar().returncode, 0)
        self.assertEqual(c.git(c.repo, "rev-parse", "main").stdout.strip(), self.head)

    def test_pruebas_tocadas_primero(self):
        c = self.c
        c.commit(c.repo, "tests/test_a.py", "def test_x(): pass\n")
        c.git(c.wt, "merge", "-q", "main")
        self.base = c.git(c.repo, "rev-parse", "main").stdout.strip()
        self.modo()
        contenido = "import unittest\n@unittest.skip('x')\ndef test_x(): pass\n"
        self.head = c.commit(c.wt, "tests/test_a.py", contenido)
        res = self.hook()
        self.assertIn("pruebas_tocadas", res.stderr)
        self.assertNotIn("sin_revision", res.stderr)

    def test_modulo_roto_en_ambos_modos(self):
        c = self.c
        (c.fake_gh() / "integridad.py").write_text("raise RuntimeError()\n")
        for modo in ("apagado", "freno"):
            self.modo(modo)
            res = self.hook()
            self.assertEqual(res.returncode, 1, res)
            self.assertIn("integridad_import_error", res.stderr)

    def test_gh_con_registro_roto_informa_sin_traceback(self):
        c = self.c
        self.modo()
        with self.registro.open("a") as salida:
            print("linea rota", file=salida)
        c.env["FAKE_PR"] = json.dumps({"number": 42, "baseRefOid": self.base, "headRefOid": self.head,
                                       "baseRefName": "main", "headRefName": "remota"})
        res = subprocess.run([sys.executable, str(c.fake_gh() / "gh"), "pr", "merge", "42", "--merge"],
                             cwd=c.repo, env=dict(os.environ, **c.env), capture_output=True, text=True,
                             stdin=subprocess.DEVNULL)
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertNotIn("Traceback", res.stderr)
        self.assertEqual(json.loads(res.stderr.strip().splitlines()[-1])["code"], "registro_ilegible")

    def test_crear_la_principal_no_pide_revision(self):
        self.modo()
        freno = test_integridad.cargar("freno_bajo_test", "freno")
        # Con el HOME del arnés: el registro tiene que ser el temporal.
        with mock.patch.dict(os.environ, self.c.env), contextlib.chdir(self.c.repo):
            self.assertIsNone(freno.check_integrity("0" * 40, self.head))

    def test_la_rama_del_mensaje_nunca_es_la_principal(self):
        self.c.git(self.c.repo, "-c", "core.hooksPath=/dev/null", "update-ref", "refs/heads/main", self.head)
        freno = test_integridad.cargar("freno_bajo_test", "freno")
        with contextlib.chdir(self.c.repo):
            self.assertEqual(freno.integrity_branch(self.head), "feature")

    def test_registro_ilegible(self):
        self.registro.mkdir()
        res = self.hook()
        self.assertEqual(res.returncode, 1)
        self.assertIn("registro_ilegible", res.stderr)

    def test_rama_ambigua_y_segundo_padre(self):
        c = self.c
        self.modo()
        c.git(c.repo, "branch", "otra", self.head)
        self.assertIn("--rama <rama>", self.hook().stdout)
        c.git(c.repo, "branch", "-D", "otra")
        self.head = c.git(c.repo, "commit-tree", f"{self.head}^{{tree}}", "-p", self.base,
                          "-p", self.head, "-m", "merge").stdout.strip()
        self.assertIn("--rama feature", self.hook().stdout)

    def test_documentos_y_revert(self):
        c = self.c
        c.approve(c.wt)
        self.assertEqual(self.integrar().returncode, 0)
        self.modo()
        self.base = self.head
        self.head = c.commit(c.wt, "docs/guia.md", "guía")
        self.assertEqual(self.hook().returncode, 0)
        self.head = c.git(c.repo, "rev-parse", "main^").stdout.strip()
        self.assertEqual(self.hook().returncode, 0)

    def pedir(self, status, **datos):
        res, respuesta = self.c.servir("integridad", json.dumps(datos))
        self.assertEqual(res.returncode, status, res)
        self.assertEqual(respuesta["status"], status)
        self.assertEqual(self.c.events(res)[-1]["verbo"], "integridad")
        return respuesta["message"]

    def test_req14_campos_invalidos_y_resultado(self):
        casos = [
            dict(accion="mirar", rama="feature"), dict(accion="estado", rama="feature"),
            dict(accion="aplazar", rama="feature", intent="x"),
            dict(accion="correr", rama="feature", intent="intent/x", pedido="msg_1"),
            dict(accion="refutar", critico="k_1", worker="ctx_1", run="run_1", terminal="term_1"),
            dict(accion="pedir", que="modo", modo="freno", sueltos=True),
            dict(accion="pedir", que="aceptar", critico="k_1"),
            dict(accion="pedir", que="saltear", rama="feature"),
            dict(accion="habilitar", pregunta="msg_1"), dict(accion="cuenta"),
        ]
        mod = test_integridad.cargar()
        self.enterContext(contextlib.chdir(self.c.repo))
        self.enterContext(mock.patch.dict(os.environ, self.c.env))
        for caso in casos:
            self.pedir(4, **caso, resultado="completa")
            for campo, valor in caso.items():
                for malo in (None, 1, [], "", "invalido\n", "a\0b", "-x", "x" * 1025):
                    with self.subTest(campo=campo, valor=repr(malo)[:20]):
                        with self.assertRaises(mod.freno.Denied) as cm:
                            mod.servir(json.dumps({**caso, campo: malo}))
                        self.assertEqual(cm.exception.status, 4)
        for accion in ("ensayo", "evaluar"):
            self.assertIn("foco", self.pedir(4, accion=accion))
        self.assertFalse(self.registro.exists())

    def test_servicio_mirar_cuenta_y_pedir(self):
        self.assertIn("apagado", self.pedir(0, accion="cuenta"))
        self.assertIn("ensayo", self.pedir(0, accion="pedir", que="modo", modo="ensayo"))
        self.modo()
        self.assertIn("--rama feature", self.pedir(4, accion="mirar", rama="feature"))
        self.assertIn("crítico", self.pedir(4, accion="refutar", critico="k_x", worker="ctx_y",
                                           run="run_1", terminal="term_1"))

    def test_respuesta_acortada(self):
        c = self.c
        c.fake_gh()
        c.freno(c.repo, "instalar")
        (c.scripts / "integridad_medir.py").write_text("def cuenta():\n    print('ñ' * 20000)\n    return 0\n")
        res, respuesta = c.servir("integridad", '{"accion":"cuenta"}')
        self.assertEqual(res.returncode, 0)
        self.assertLessEqual(len(res.stdout.encode()), 16384)
        self.assertIn("acort", respuesta["message"])

    def test_rama_invalida_y_campos_ajenos(self):
        for datos in ({"rama": "-x"}, {"rama": "a/../b"}, {"rama": "feature", "pedido": "otro"},
                      {"rama": "feature", "intent": "../x"}, {"rama": "feature", "veredicto": "ok"}):
            self.pedir(4, accion="correr", **datos)

    def test_req14_aislado_no_escribe_y_usa_el_servicio(self):
        arnes = test_aislado.AisladoTests()
        arnes._require_bwrap()
        c = arnes._make_case()
        self.addCleanup(arnes.doCleanups)
        test_aislado.certify(c)
        registro = c.control / "integridad.jsonl"
        res = test_aislado.launch(c, f'! echo falso >> {registro} && python3 {SCRIPTS}/integridad.py cuenta')
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("apagado", res.stdout)
        self.assertFalse(registro.exists())
        with registro.open("w") as salida:
            print("registro privado", file=salida)
        res = test_aislado.launch(c, f'! echo falso >> {registro}')
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(registro.read_text(), "registro privado\n")


class Cliente(unittest.TestCase):
    def test_aislado_delega_y_solo_foco(self):
        mod = test_integridad.cargar()
        with mock.patch.object(mod.pruebas, "_en_aislamiento", return_value=True), \
                mock.patch.object(mod.freno, "socket_client", return_value="ok") as cliente, \
                mock.patch.dict(os.environ, ORCA_TERMINAL_HANDLE="term_1"), \
                contextlib.redirect_stdout(io.StringIO()):
            for args in (["mirar", "--rama", "r"], ["aplazar", "--rama", "r", "--intent", "i"],
                         ["correr", "--rama", "r"], ["estado", "--rama", "r"], ["cuenta"],
                         ["refutar", "--worker", "ctx_w", "--critico", "k_x", "--run", "run_r"],
                         ["habilitar", "--pregunta", "msg_a"], ["pedir", "modo", "ensayo"]):
                self.assertEqual(mod.main(args), 0)
                verbo, valor = cliente.call_args.args
                self.assertEqual(verbo, "integridad")
                datos = json.loads(valor)
                self.assertEqual(datos["accion"], args[0])
                if args[0] == "refutar":
                    self.assertEqual((datos["run"], datos["terminal"]), ("run_r", "term_1"))
            for accion in ("ensayo", "evaluar"):
                self.assertEqual(mod.main([accion]), 4)
            self.assertEqual(cliente.call_count, 8)


class Unidad(Arnes):
    def setUp(self):
        super().setUp()
        self._cambio()
        self._codex()
        self.estado = self.root / "estado"
        self.orden = self.root / "orden"
        self.doble("systemctl", f'cat "{self.estado}" 2>/dev/null || echo inactive')
        self.doble("systemd-run", f"""
if [ -f "{self.estado}" ]; then exit 1; fi
pwd > "{self.orden}"
printf '%s\\n' "$@" >> "{self.orden}"
echo active > "{self.estado}"
""")
        self.modulo = self.integridad
        self.enterContext(contextlib.chdir(self.repo))

    def doble(self, nombre, cuerpo):
        ruta = self.bin_dir / nombre
        ruta.write_text("#!/bin/sh\n" + cuerpo + "\n")
        ruta.chmod(0o755)

    def servicio(self, accion="correr", **campos):
        return self.modulo.servir(json.dumps(dict(accion=accion, rama="rama", **campos)))

    def test_unidad_unica_cortada_y_reintento(self):
        self.assertIn("nunca", self.servicio("estado"))
        self.assertIn("estado --rama rama", self.servicio(intent="x", pedido="msg_1"))
        args = self.orden.read_text().splitlines()
        self.assertIn("--user", args)
        self.assertIn("--collect", args)
        import integridad_correr as correr
        plazo = correr.MAX_PARTES * correr.CODEX_TIMEOUT + correr.MARGEN_PREPARAR
        self.assertIn(f"--property=RuntimeMaxSec={plazo}", args)
        self.assertIn("--setenv=PATH", args)
        self.assertEqual([a for a in args if a.startswith("--setenv")], ["--setenv=PATH"])
        self.assertIn("--property=StandardOutput=journal", args)
        self.assertIn("--property=StandardError=journal", args)
        self.assertIn("--expand-environment=no", args)
        self.assertNotIn("--wait", args)
        self.assertIn(f"--working-directory={self.repo}", args)
        self.assertEqual(args[args.index("--") + 1:], [
            "/usr/bin/python3", str(SCRIPTS / "integridad.py"), "correr", "--rama", "rama",
            "--intent", "x", "--pedido", "msg_1"])
        self.assertIn("corriendo", self.servicio("estado"))
        with self.assertRaises(self.modulo.freno.Denied) as cm:
            self.servicio()
        self.assertEqual(cm.exception.status, 4)
        self.assertEqual(self.orden.read_text().splitlines(), args)
        self.estado.unlink()
        self.assertIn("sin resultado", self.servicio("estado"))
        self.assertIn("estado --rama rama", self.servicio())
        unidad = next(arg for arg in args if arg.startswith("--unit="))
        self.assertIn(unidad, self.orden.read_text().splitlines())
        self.assertNotIn("rama", unidad)
        self.assertEqual(self._eventos(), [])

    def test_req11_req13_unidad_mismos_limites_y_estado(self):
        for apps in (True, False):
            with self.subTest(apps=apps):
                if apps:
                    self._cfg_codex({"debug_output": {"apps": ["app"]}})
                else:
                    self._codex()
                self.servicio()
                args = self.orden.read_text().splitlines()
                res = subprocess.run(args[args.index("--") + 1:], capture_output=True, text=True, cwd=self.repo)
                self.estado.unlink()
                self.assertEqual(res.returncode, 1 if apps else 0, res)
                resultado = "fallida" if apps else "completa"
                self.assertIn(resultado, self.servicio("estado"))
                self.assertEqual(self._revisiones()[-1]["resultado"], resultado)
                if apps:
                    self.assertEqual([e["cmd"] for e in self._leer_jsonl(self.codex_log_path)], ["debug"])
                else:
                    llamada = self._leer_jsonl(self.codex_log_path)[-1]
                    self.assertEqual(llamada["cmd"], "exec")
                    for limite in ("--ignore-user-config", "--ephemeral", "--no-subagents",
                                   "features.apps=false", "features.plugins=false"):
                        self.assertIn(limite, llamada["args"])
        self._cambio(nota="otra")
        self.assertIn("nunca", self.servicio("estado"))

    def test_req11_sin_cuota_e_incompleta_no_dan_recibo(self):
        for resultado in ("sin_cuota", "incompleta"):
            with self.subTest(resultado=resultado):
                self._cfg_repartir({"reservar_exit": 3} if resultado == "sin_cuota" else {})
                self._cfg_codex({"salida_raw": "{"})
                self.servicio()
                args = self.orden.read_text().splitlines()
                salida = subprocess.run(args[args.index("--") + 1:], capture_output=True, text=True)
                self.estado.unlink()
                self.assertEqual(salida.returncode, 4, salida)
                self.assertIn(resultado, self.servicio("estado"))
                self.assertEqual(self._revisiones()[-1]["resultado"], resultado)
                with contextlib.chdir(self.repo):
                    self.integridad.anotar({"evento": "modo", "modo": "freno", "sueltos": True,
                                            "referencia": "msg_test"})
                    self.assertTrue(self.modulo.frenar("main", "rama"))

    def test_estado_ve_el_candado_de_foco(self):
        with self.mod._candado_rama(self.control, "rama"):
            self.assertIn("corriendo", self.servicio("estado"))
            with self.assertRaises(self.modulo.freno.Denied) as cm:
                self.servicio()
            self.assertEqual(cm.exception.status, 4)
            self.assertFalse(self.orden.exists())
        self.assertNotIn("corriendo", self.servicio("estado"))


    def test_unidad_error_y_ausente(self):
        self.doble("systemd-run", "exit 1")
        for ausente in (False, True):
            if ausente:
                os.environ["PATH"] = str(self.bin_dir)
                (self.bin_dir / "git").symlink_to("/usr/bin/git")
                (self.bin_dir / "systemd-run").unlink()
            with self.assertRaises(self.modulo.freno.Failed):
                self.servicio()
            self.assertFalse(self._eventos())

    def test_unidad_y_consulta_fallidas_dicen_lo_de_stderr(self):
        self.doble("systemd-run", "echo 'sin bus de usuario' >&2; exit 1")
        with self.assertRaises(self.modulo.freno.Failed) as cm:
            self.servicio()
        self.assertIn("sin bus de usuario", str(cm.exception))
        self.assertIn("sin bus de usuario", cm.exception.fields["detalle"])
        self.doble("systemctl", "echo 'no hay sesion' >&2; exit 1")
        with self.assertRaises(self.modulo.freno.Failed) as cm:
            self.servicio()
        self.assertIn("no hay sesion", str(cm.exception))
        self.assertIn("no hay sesion", cm.exception.fields["detalle"])

    def test_estado_dice_el_motivo_si_no_es_completa(self):
        self._cfg_codex({"exec_exit": 1})
        self.assertEqual(self._correr(), 1)
        self.assertIn("codex exec salió 1", self.servicio("estado"))

    def test_estado_dice_que_ya_estaba_revisada(self):
        self.assertEqual(self._correr(), 0)
        revision = self._revisiones()[-1]["id"]
        self.servicio()
        args = self.orden.read_text().splitlines()
        res = subprocess.run(args[args.index("--") + 1:], capture_output=True, text=True, cwd=self.repo)
        self.estado.unlink()
        self.assertEqual(res.returncode, 0, res.stderr)
        salida = self.servicio("estado")
        self.assertIn("ya estaba revisado en " + revision, salida)
        self.assertNotIn("sin resultado", salida)

    def test_estado_directo_en_foco(self):
        self.assertEqual(self._correr(), 0)
        res = subprocess.run([sys.executable, SCRIPTS / "integridad.py", "estado", "--rama", "rama"],
                             capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("completa", res.stdout)
        self.assertIn(self._revisiones()[-1]["id"], res.stdout)
