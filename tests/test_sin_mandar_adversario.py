"""Fallas del control `sin-mandar` y de `reconocer.py` frente al spec de preguntas-al-panel."""
import unittest

from test_reconocer import textos
from test_sin_mandar import PREGUNTA, SinMandarBase, mensaje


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

    def test_mandada_con_el_mismo_texto_cuenta(self) -> None:
        for asunto, texto in (
            ("Necesito que elijas — reemplaza a msg_vieja", "Necesito que elijas"),
            ("Necesito que elijas - reemplaza a msg_vieja", "Necesito que elijas"),
            ("Necesito que elijas – reemplaza a msg_vieja", "Necesito que elijas"),
            ("Necesito que elijas (reemplaza a msg_vieja)", "Necesito que elijas"),
            ("Necesito que elijas · (reemplaza a msg_vieja)", "Necesito que elijas"),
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
