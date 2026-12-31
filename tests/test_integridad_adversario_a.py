"""Adversario de la revisión de integridad (puerta, corrida y permisos).

Cada prueba dice qué promete el spec y falla mientras el código no lo cumpla.
"""
import contextlib
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import unittest
from unittest import mock

import test_integridad_correr as e2e
from test_integridad_correr import SCRIPTS, hallazgo_base, respuesta_valida


class Base(unittest.TestCase):
    # Se toman los ayudantes sin heredar la clase, para no volver a correr sus pruebas.
    setUp = e2e.CorrerE2E.setUp
    git = e2e.CorrerE2E.git
    commit = e2e.CorrerE2E.commit
    _cfg_codex = e2e.CorrerE2E._cfg_codex
    _cfg_repartir = e2e.CorrerE2E._cfg_repartir
    _cfg_gh = e2e.CorrerE2E._cfg_gh
    _leer_jsonl = e2e.CorrerE2E._leer_jsonl
    _correr = e2e.CorrerE2E._correr
    _eventos = e2e.CorrerE2E._eventos
    _criticos = e2e.CorrerE2E._criticos
    _cambio = e2e.CorrerE2E._cambio
    _codex = e2e.CorrerE2E._codex
    _revisiones = e2e.CorrerE2E._revisiones

    def _en_main(self, archivos):
        self.git("checkout", "-q", "main")
        self.commit(archivos, "en main")
        self.git("checkout", "-q", "-B", "rama", "main")

    def _freno(self, sueltos=False):
        with contextlib.chdir(self.repo):
            self.integridad.anotar({"evento": "modo", "modo": "freno", "sueltos": sueltos,
                                    "referencia": "msg_modo"})

    def _faltas(self, anterior="main", nuevo="rama"):
        with contextlib.chdir(self.repo):
            return self.integridad.revisar(anterior, nuevo, puerta=True)

    def _correr_con_salida(self, rama="rama"):
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            status = self._correr(rama)
        return status, salida.getvalue()


class Puerta(Base):
    def test_critico_de_un_suelto_en_archivo_sin_cambios_frena(self):
        """REQ-8: el pedido invita a citar a quien llama; ese crítico también tiene que frenar."""
        self._en_main({"hooks/h.py": "def f():\n    return 1\n", "hooks/llama.py": "f()\n"})
        self._freno(sueltos=True)
        self.commit({"hooks/h.py": "def g():\n    return 1\n"})
        self._cfg_codex({"respuesta": respuesta_valida(
            ["hooks/h.py"], (), hallazgos=[hallazgo_base("hooks/llama.py", 1, "f()")])})
        self.assertEqual(self._correr(), 0)
        self.assertEqual(len(self._criticos()), 1)
        self.assertIn("critico_abierto", [f["motivo"] for f in self._faltas()],
                      "entra a main con un crítico confirmado abierto")

    def test_intent_creado_y_archivado_en_la_misma_rama_exige_revision(self):
        """REQ-1 y REQ-2: el código de un intent no entra ni se archiva sin revisión."""
        self._freno()
        self.commit({"src/nuevo.py": "x = 1\n", "intent/y/intent.md": "# Intent\nEstado: aceptado\n"})
        (self.repo / "intent/archivo").mkdir(parents=True)
        self.git("mv", "intent/y", "intent/archivo/y")
        self.git("commit", "-qm", "archivar y")
        self.assertTrue(self._faltas(), "el código entra sin revisión ni aviso")

    def test_quitar_el_permiso_de_ejecucion_a_un_hook_exige_revision(self):
        """REQ-1: un cambio de modo apaga el hook y es un cambio en una ruta protegida."""
        self.git("checkout", "-q", "main")
        self.commit({"hooks/pre.sh": "#!/bin/sh\nexit 1\n"})
        os.chmod(self.repo / "hooks/pre.sh", 0o755)
        self.git("commit", "-qam", "ejecutable")
        self.git("checkout", "-q", "-B", "rama", "main")
        self._freno(sueltos=True)
        os.chmod(self.repo / "hooks/pre.sh", 0o644)
        self.git("commit", "-qam", "modo")
        self.assertTrue(self._faltas(), "el hook deja de ejecutarse y entra sin revisión")

    def test_modo_apagado_por_defecto_con_linea_rota_deja_pasar(self):
        """Decisión 2: apagado avisa y deja pasar; sin evento `modo` el modo es apagado."""
        self.control.mkdir(parents=True)
        (self.control / "integridad.jsonl").write_text(
            json.dumps({"evento": "sin_revision", "fecha": "f", "lista": [], "motivo": "m"})
            + '\n{"evento": "de_otra_version"}\n')
        self._cambio()
        with contextlib.chdir(self.repo):
            try:
                faltas = self.integridad.frenar("main", "rama")
            except self.integridad.freno.Failed as error:
                self.fail(f"con el modo apagado se frena el merge: {error}")
        self.assertEqual(faltas, [])


class Aplazos(Base):
    def test_aplazo_hecho_durante_una_corrida_sigue_pendiente(self):
        """REQ-2: una revisión de otro contenido no cubre un aplazo hecho mientras corría."""
        self.git("checkout", "-q", "-b", "otra", "main")
        self.commit({"src/a.py": "def f():\n    return 'sin revisar'\n", "intent/x/avance.md": "otra\n"})
        self.git("checkout", "-q", "rama")
        self._cambio()
        self._codex()
        original = self.mod.ejecutar

        def con_entrega_en_el_medio(*args, **kwargs):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(self.integridad.main(["aplazar", "--rama", "otra", "--intent", "x"]), 0)
            self.git("checkout", "-q", "main")
            self.git("merge", "-q", "--no-ff", "-m", "entrega", "otra")
            return original(*args, **kwargs)

        with mock.patch.object(self.mod, "ejecutar", con_entrega_en_el_medio):
            self.assertEqual(self._correr(), 0)
        self._freno()
        self.git("checkout", "-q", "-b", "cierre", "main")
        (self.repo / "intent/archivo").mkdir(parents=True)
        self.git("mv", "intent/x", "intent/archivo/x")
        self.git("commit", "-qm", "archivar x")
        self.assertIn("aplazo_pendiente", [f["motivo"] for f in self._faltas("main", "cierre")],
                      "el intent se archiva con código en main que Codex nunca vio")


class Corrida(Base):
    def test_entregas_integradas_con_squash_no_agotan_las_pasadas(self):
        """REQ-7: el tope es de pasadas de un cambio, no de entregas de un intent."""
        for entrega in range(1, 5):
            self.git("checkout", "-q", "-B", "rama", "main")
            self._cambio(f"def f():\n    return {entrega + 1}\n", str(entrega))
            self._codex()
            status, salida = self._correr_con_salida()
            self.assertEqual(status, 0, f"entrega {entrega}, primera revisión de su cambio: {salida}")
            self.git("checkout", "-q", "main")
            self.git("merge", "-q", "--squash", "rama")
            self.git("commit", "-qm", f"entrega {entrega} (squash)")

    def test_un_aviso_de_reconexion_no_tira_una_revision_completa(self):
        """REQ-11: `exec --json` emite `error` en cada reintento y el turno sigue hasta completarse."""
        self._cambio()
        self._cfg_codex({"respuesta": respuesta_valida(["src/a.py"]), "eventos": [
            {"type": "error", "message": "Reconnecting... 1/5 (stream disconnected before completion)"},
            {"type": "turn.completed", "usage": {"input_tokens": 1, "output_tokens": 1}},
        ]})
        self.assertEqual(self._correr(), 0, "salió 0, con turn.completed y respuesta válida")

    def test_un_enlace_absoluto_en_el_repo_no_impide_revisar(self):
        """REQ-1: con un enlace así en el árbol, ninguna rama del repo consigue recibo."""
        self.git("checkout", "-q", "main")
        os.symlink("/usr/share/dict", self.repo / "enlace")
        self.git("add", "-A")
        self.git("commit", "-qm", "enlace")
        self.git("checkout", "-q", "-B", "rama", "main")
        self._cambio()
        self._codex()
        status, salida = self._correr_con_salida()
        self.assertEqual(status, 0, salida)

    def test_la_copia_revisada_trae_los_archivos_con_export_ignore(self):
        """REQ-3 y REQ-13: Codex lee la copia del commit, no la de una distribución."""
        self._en_main({".gitattributes": "src/b.py export-ignore\n"})
        self._cambio()
        self._codex()
        visto = []
        original = self.mod._correr_parte

        def mirar(copia, *args, **kwargs):
            visto.append((copia / "src/b.py").exists())
            return original(copia, *args, **kwargs)

        with mock.patch.object(self.mod, "_correr_parte", mirar):
            self.assertEqual(self._correr(), 0)
        self.assertEqual(visto, [True], "Codex recibe una copia sin un archivo del commit")

    def test_una_entrega_que_mueve_un_submodulo_se_puede_revisar(self):
        """La puerta pide revisarlo, así que `correr` tiene que poder."""
        (self.repo / "vendor/lib").mkdir(parents=True)
        self.git("update-index", "--add", "--cacheinfo", "160000," + "1" * 40 + ",vendor/lib")
        (self.repo / "intent/x/avance.md").write_text("submódulo\n")
        self.git("add", "intent")
        self.git("commit", "-qm", "submódulo")
        self._cfg_codex({"respuesta": respuesta_valida(["vendor/lib"])})
        status, salida = self._correr_con_salida()
        self.assertEqual(status, 0, salida)

    def test_las_pruebas_de_src_quedan_en_la_parte_de_su_codigo(self):
        """REQ-6 y contrato 1: las pruebas van con su código, también con `tests/` en la raíz."""
        cuerpo = "".join(f"v{i} = {i}\n" for i in range(80))
        rutas = ("src/a.py", "src/b.py", "tests/test_a.py")
        self.commit({ruta: f"# {ruta}\n{cuerpo}" for ruta in rutas})
        with contextlib.chdir(self.repo):
            lista = [[r, None, self.git("rev-parse", f"HEAD:{r}")] for r in rutas]
            tope = int(max(len(self.integridad.diff(f)) for f in lista) * 2.5)
            partes = self.mod.partir(lista, tope)
        juntas = [[f[0] for f in parte] for parte in partes]
        self.assertTrue(any({"src/a.py", "tests/test_a.py"} <= set(p) for p in juntas), juntas)

    def test_informa_lo_generado_que_no_se_leyo(self):
        """REQ-6: «lo generado no se lee, y se informa»."""
        self.commit({"src/a.py": "def f():\n    return 2\n", "intent/x/avance.md": "g\n",
                     "graphify-out/graph.json": '{"n": 1}\n'})
        self._codex()
        status, salida = self._correr_con_salida()
        self.assertEqual(status, 0, salida)
        prompt = self._leer_jsonl(self.codex_log_path)[-1]["prompt"]
        self.assertIn("graphify-out/graph.json", salida + prompt, "ni Codex ni quien corre se enteran")

    def test_un_archivo_que_no_entra_dice_como_destrabar(self):
        """Lo que frena sin poder revisarse tiene que nombrar la salida que sí existe."""
        self.commit({"package-lock.json": "x" * 500_000 + "\n", "intent/x/avance.md": "lock\n"})
        self._codex()
        status, salida = self._correr_con_salida()
        self.assertEqual(status, 4, salida)
        self.assertIn("saltear", salida)

    def test_un_critico_mantenido_no_se_cierra_con_una_respuesta_contradictoria(self):
        """REQ-8: «mantenido» y «arreglado» a la vez no confirman el arreglo."""
        self._cambio()
        self._codex(hallazgos=[hallazgo_base(cita="return 2")])
        self.assertEqual(self._correr(), 0)
        [kid] = self._criticos()
        self._cambio("def f():\n    return 3\n", "otra")
        self._codex(criticos=[{"id": kid, "estado": estado, "evidencia": "e"}
                              for estado in ("mantenido", "arreglado")])
        self._correr()
        self.assertEqual(self._criticos()[kid]["estado"], "abierto")

    def test_cerrar_la_terminal_cierra_la_reserva(self):
        """REQ-12: con SIGHUP la reserva queda descontando hasta que renueve la ventana."""
        self._cambio()
        self._cfg_codex({"respuesta": respuesta_valida(["src/a.py"]), "sleep_s": 5})
        proc = subprocess.Popen([sys.executable, str(SCRIPTS / "integridad_correr.py"), "--rama", "rama"],
                                cwd=self.repo, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True,
                                preexec_fn=lambda: signal.signal(signal.SIGHUP, signal.SIG_DFL))
        limite = time.time() + 10
        while time.time() < limite and not any(c["cmd"] == "exec" for c in self._leer_jsonl(self.codex_log_path)):
            time.sleep(0.05)
        # Como al cerrar la terminal: la señal llega a todo el grupo.
        os.killpg(proc.pid, signal.SIGHUP)
        proc.wait(timeout=10)
        self.assertEqual([c["cmd"] for c in self._leer_jsonl(self.repartir_log_path)], ["reservar", "cerrar"])


if __name__ == "__main__":
    unittest.main()
