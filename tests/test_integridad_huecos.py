"""Casos de borde de la revisión de integridad que no tenían prueba."""
import contextlib
import io
import json
import subprocess
import sys
import unittest
from unittest import mock

import test_integridad_correr as correr
import test_integridad_medir as medir
import test_integridad_permisos as permisos

# Las bases sin sus casos: importar la clase entera los correría de nuevo.
Permisos = permisos.BasePermisos
Base = correr.Base
respuesta_valida, hallazgo_base = correr.respuesta_valida, correr.hallazgo_base


class Corrida(Base):
    def test_el_critico_de_otro_intent_no_se_pide_ni_se_cierra(self):
        with contextlib.chdir(self.repo):
            self.integridad.anotar({
                "evento": "critico", "id": "k_ajeno", "revision": "i_0", "intent": "intent/b", "ruta": "src/b.py",
                "linea": 1, "titulo": "de otro intent", "estado": "abierto", "referencia": None})
        self._cambio()
        self._codex(criticos=[{"id": "k_ajeno", "estado": "arreglado", "evidencia": "e"}])
        self._correr(intent="intent/x")
        self.assertNotIn("k_ajeno", self._prompt())
        self.assertEqual(self._criticos()["k_ajeno"]["estado"], "abierto")

    def test_sin_veredicto_del_objetivo_en_ninguna_parte_queda_incompleta(self):
        self._cambio()
        self._codex(sirve="fuera_de_esta_parte")
        self.assertEqual(self._correr(), 4)
        self.assertEqual(self._revisiones()[-1]["resultado"], "incompleta")

    def test_un_aplazo_posterior_con_otro_contenido_obliga_a_revisar_de_nuevo(self):
        self._cambio()
        self._codex()
        self.assertEqual(self._correr(), 0)
        self.git("checkout", "-q", "-b", "otra", "main")
        self._cambio("def f():\n    return 3\n", "otra")
        aplazo = subprocess.run(
            [sys.executable, str(correr.SCRIPTS / "integridad.py"), "aplazar", "--rama", "otra", "--intent", "x"],
            cwd=self.repo, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertEqual(aplazo.returncode, 0, aplazo.stdout + aplazo.stderr)
        self.git("checkout", "-q", "rama")

        self._codex(())
        status, salida = self._correr_con_salida()
        self.assertEqual(status, 0, salida)
        self.assertNotIn("Ya está revisado", salida)
        self.assertEqual(len(self._revisiones()), 2)

        self._freno()
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--ff-only", "rama")
        self.git("checkout", "-q", "-b", "archivar")
        (self.repo / "intent/archivo").mkdir()
        self.git("mv", "intent/x", "intent/archivo/x")
        self.git("commit", "-qm", "archivar")
        self.assertEqual(self._motivos("main", "archivar"), [])

    def test_la_parte_2_puede_citar_un_archivo_borrado_de_la_parte_1(self):
        self._en_main({"paq_a/borrada.py": "def g():\n    return 42\n"})
        self.commit({"paq_a/borrada.py": None,
                     "paq_a/a.py": "a = '" + "x" * 250_000 + "'\n",
                     "paq_b/b.py": "b = '" + "y" * 250_000 + "'\n",
                     "intent/x/avance.md": "# Avance\ndos partes\n"})
        cita = hallazgo_base("paq_a/borrada.py", 2, "return 42", severidad="menor")
        self._cfg_codex({"llamadas": [
            {"respuesta": respuesta_valida(["paq_a/a.py", "paq_a/borrada.py"])},
            {"respuesta": respuesta_valida(["paq_b/b.py"], hallazgos=[cita])}]})
        status, salida = self._correr_con_salida()
        self.assertEqual(status, 0, salida)
        [rev] = self._revisiones()
        self.assertEqual((rev["partes"], rev["resultado"]), (2, "completa"))

    def test_una_corrida_que_excede_el_tiempo_queda_cortada_y_fuera_de_la_media(self):
        self._cambio()
        self._codex()
        real = subprocess.run

        def correr_o_vencer(cmd, *args, **kwargs):
            if cmd[0] == "codex" and "exec" in cmd:
                raise subprocess.TimeoutExpired(cmd, kwargs["timeout"])
            return real(cmd, *args, **kwargs)

        with mock.patch.object(self.mod.subprocess, "run", correr_o_vencer):
            self.assertEqual(self._correr(), 1)
        [rev] = self._revisiones()
        self.assertIs(rev["consumo"]["cortada"], True)
        # Con la cuota medida antes y después, lo único que la deja afuera es el corte.
        medida = {**rev, "consumo": {**rev["consumo"], "antes": {"5h": 80, "semana": 90},
                                     "despues": {"5h": 70, "semana": 88}}}
        self.assertEqual(medir.integridad_medir.consumo_medio([medida])["corridas"], 0)
        entera = {**medida, "consumo": {**medida["consumo"], "cortada": False}}
        self.assertEqual(medir.integridad_medir.consumo_medio([entera])["corridas"], 1)


class Refutar(Permisos):
    def test_no_refuta_un_worker_de_la_terminal_que_lo_pide(self):
        self.commit({"intent/x/intent.md": permisos.intent_md()})
        base = self.integrar()
        head = self.commit({"intent/x/avance.md": "1\n", "src/a.py": "a = 2\n"})
        self.poner_modo()
        self.sembrar_revision_y_critico(
            base, head, [["src/a.py", self.oid(base, "src/a.py"), self.oid(head, "src/a.py")]])
        self.preparar_worker(handle="term_pide")
        res = self.cli("refutar", "--critico", "k_1", "--worker", "ctx_rev")
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
        self.assertEqual([e for e in self.eventos() if e["evento"] == "replica"], [])


class AsuntoCambiado(Permisos):
    def setUp(self):
        super().setUp()
        self.commit({"intent/x/intent.md": permisos.intent_md()})
        base = self.integrar()
        head = self.commit({"intent/x/avance.md": "1\n", "src/a.py": "a = 2\n"})
        self.poner_modo()
        self.sembrar_revision_y_critico(
            base, head, [["src/a.py", self.oid(base, "src/a.py"), self.oid(head, "src/a.py")]])

    def test_con_otro_asunto_y_el_mismo_cuerpo_no_habilita(self):
        for n, pedido in enumerate((("aceptar", "k_1"), ("saltear", "--rama", "rama"), ("modo", "ensayo"))):
            with self.subTest(pedido=pedido[0]):
                res = self.cli("pedir", *pedido)
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                asunto, cuerpo = res.stdout.splitlines()
                antes = self.eventos()
                self.mail.clear()
                self.responder_denis(f"msg_p{n}", asunto + " (otro asunto)", cuerpo, reply_id=f"msg_r{n}")
                res = self.cli("habilitar", "--pregunta", f"msg_p{n}")
                self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
                self.assertIn('"code":"pregunta_alterada"', res.stderr)
                self.assertEqual(self.eventos(), antes)


class Umbrales(unittest.TestCase):
    def _cumple(self, *, detectadas=3, unicos=4, confirmados=8, falsos=2, por_semana=1.0):
        return [ok for _, ok, _ in medir.integridad_medir._umbrales({
            "ensayo": {"sembradas": 4, "detectadas": detectadas, "criticos_falsos": 0},
            "unicos": unicos, "confirmados": confirmados, "falsos": falsos, "por_semana": por_semana})]

    def test_bordes(self):
        for umbral, dentro, fuera in (
            (0, {"detectadas": 3}, {"detectadas": 2}),
            (1, {"unicos": 4}, {"unicos": 3}),
            (2, {"confirmados": 80, "falsos": 20}, {"confirmados": 79, "falsos": 21}),
            (3, {"por_semana": 1.0}, {"por_semana": 1.1}),
        ):
            with self.subTest(umbral=umbral):
                self.assertIs(self._cumple(**dentro)[umbral], True)
                self.assertIs(self._cumple(**fuera)[umbral], False)


class CambioConLaRespuesta(medir.Arnes):
    def test_un_rango_que_toca_un_archivo_con_la_respuesta_se_rechaza(self):
        base = self.git("rev-parse", "main")
        commit = self.commit({"supervisar/tests/fixtures/integridad/ensayo/otro.json": "{}\n",
                              "src/a.py": "def f():\n    return 2\n"})
        ruta = self.root / "rango.json"
        ruta.write_text(json.dumps({"base": base, "commit": commit, "requisitos": ["REQ-1 MUST: x"],
                                    "esperadas": []}))
        self._codex()
        salida = io.StringIO()
        with contextlib.chdir(self.repo), contextlib.redirect_stdout(salida):
            estado = medir.integridad_medir.ensayo(ruta)
        self.assertEqual(estado, 4, salida.getvalue())
        self.assertIn("toca un archivo que hay que ocultar", salida.getvalue())
        self.assertEqual(self._leer_jsonl(self.repartir_log_path), [])


if __name__ == "__main__":
    unittest.main()
