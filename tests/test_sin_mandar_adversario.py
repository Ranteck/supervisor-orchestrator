"""Fallas del control `sin-mandar` y de `reconocer.py` frente al spec de preguntas-al-panel."""
import json
import os
import subprocess
import sys
import unittest

from test_reconocer import textos
from test_sin_mandar import PREGUNTA, SCRIPT, SinMandarBase, mensaje


class PanelAdversarioTest(SinMandarBase):
    def test_contestada_con_texto_libre_ya_no_esta_en_el_panel(self) -> None:
        # El panel la saca (filterSnapshot esconde `free_text`): repetirla no le llega a Denis.
        self.orca["messages"] = [
            mensaje("msg_libre", f"pregunta: {PREGUNTA}", cuerpo="opciones: a) sí · b) no"),
            mensaje("msg_resp", f"Re: pregunta: {PREGUNTA}", cuerpo="esperá al viernes", minuto=2, hilo="msg_libre"),
        ]
        self.assert_bloquea(self.correr(PREGUNTA))

    def test_orquestador_con_intent_archivado_y_sin_cierre_sigue_en_el_flujo(self) -> None:
        self.como_orquestador()
        self.orca["messages"] = [self.alta_orquestador()]
        (self.repo / "intent/archivo/demo").mkdir(parents=True)
        self.assert_bloquea(self.correr("Archivé el intent. ¿Mergeo a main?", handle="term_orq"))

    def test_el_aviso_de_un_orquestador_sin_alta_llega_al_panel(self) -> None:
        self.como_orquestador()
        self.assert_bloquea(self.correr(PREGUNTA, handle="term_orq"))
        self.correr(PREGUNTA, handle="term_orq", activo=True)
        self.assertIs(self.leer_archivo("term_orq")["aviso"], True)

        env = {**os.environ, "HOME": str(self.home), "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}"}
        env.pop("ORCA_TERMINAL_HANDLE", None)
        res = subprocess.run([sys.executable, "-B", str(SCRIPT.with_name("estado")), "--json"],
                             cwd=self.repo, env=env, capture_output=True, text=True, timeout=25)
        self.assertEqual(res.returncode, 0, res.stderr)
        avisos = json.loads(res.stdout).get("avisos_pestana", [])
        self.assertIn("term_orq", [fila["terminal"] for fila in avisos])

    def test_mandada_con_el_mismo_texto_cuenta(self) -> None:
        for asunto, texto in (
            ("Necesito que elijas — reemplaza a msg_vieja", "Necesito que elijas"),
            ("Necesito que elijas (reemplaza a msg_vieja)", "Necesito que elijas"),
            ("Necesito tu OK para el merge", "Necesito tu OK para el merge."),
        ):
            with self.subTest(asunto=asunto):
                self.orca["messages"] = [mensaje("msg_abierta", f"pregunta: {asunto}")]
                self.assertEqual(self.correr(texto, prompt_id=asunto), {})


class ReconocerAdversarioTest(unittest.TestCase):
    def test_codigo_en_linea_con_tres_comillas_no_abre_un_bloque(self) -> None:
        # CommonMark: una cerca de comillas invertidas no lleva otras en su línea.
        self.assertEqual(textos("```git push``` falló.\n¿Reintento?"), ["¿Reintento?"])

    def test_una_pregunta_seguida_sin_espacio_cuenta(self) -> None:
        for texto in ("¿Lo borro?🙂", "¿Lo borro?(sí/no)", "¿Lo borro?👇"):
            with self.subTest(texto=texto):
                self.assertEqual(len(textos(texto)), 1)


if __name__ == "__main__":
    unittest.main()
