"""Tests de supervisar/skills/supervisar/scripts/reconocer.py (decisión 1 de preguntas-al-panel)."""
from pathlib import Path
import sys
import unicodedata
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "supervisar" / "scripts"))

import reconocer  # noqa: E402


def textos(texto: str) -> list[str]:
    return [frase.texto for frase in reconocer.frases(texto)]


class PreguntasTest(unittest.TestCase):
    def test_una_pregunta_con_o_sin_signo_de_apertura_cuenta(self) -> None:
        self.assertEqual(textos("¿Lo borro?"), ["¿Lo borro?"])
        self.assertEqual(textos("Lo borro?"), ["Lo borro?"])

    def test_una_retorica_cuenta(self) -> None:
        self.assertEqual(textos("Falló otra vez. ¿Y quién lo hubiera dicho?"), ["¿Y quién lo hubiera dicho?"])

    def test_cada_frase_sale_por_separado(self) -> None:
        self.assertEqual(
            textos("El árbol está limpio. ¿Lo borro? ¿O lo dejo?"),
            ["¿Lo borro?", "¿O lo dejo?"],
        )

    def test_items_de_lista_titulos_y_tablas(self) -> None:
        self.assertEqual(
            textos("## ¿Uno?\n- ¿Dos?\n2. ¿Tres?\n| ¿Cuatro? | sí |"),
            ["¿Uno?", "¿Dos?", "¿Tres?", "¿Cuatro?"],
        )

    def test_una_abreviatura_no_parte_la_frase(self) -> None:
        self.assertEqual(textos("¿Borro, p. ej. el worktree?"), ["¿Borro, p. ej. el worktree?"])


class CitasTest(unittest.TestCase):
    def test_pregunta_citada_no_es_del_agente(self) -> None:
        for texto in (
            "Denis preguntó «¿lo borro?» ayer.",
            'Denis preguntó "¿lo borro?" ayer.',
            "Denis preguntó “¿lo borro?” ayer.",
            "Denis preguntó '¿lo borro?' ayer.",
            "> ¿Lo borro?",
            "  > ¿Lo borro?",
            "El texto es `¿lo borro?` tal cual.",
            "```\n¿Lo borro?\ndecime\n```",
            "~~~text\n¿Lo borro?\n~~~",
            "- ```sh\n  echo ¿Lo borro?\n  ```",
            "Cité «una línea\n¿lo borro?» entera.",
            "Denis preguntó ‘¿lo borro?’ ayer.",
        ):
            with self.subTest(texto=texto):
                self.assertEqual(textos(texto), [])

    def test_despues_de_un_bloque_de_codigo_vuelve_a_contar(self) -> None:
        self.assertEqual(textos("````\n```\n¿No?\n````\n¿Sí?"), ["¿Sí?"])

    def test_el_signo_dentro_de_una_url_no_es_pregunta(self) -> None:
        for texto in (
            "Mirá el panel en https://example.test/a?b=1 cuando quieras.",
            "Quedó en https://example.test/(q?)/x y en www.example.test/a?.json sin más.",
            "La ruta es example.test/a?b=1 sin más.",
        ):
            with self.subTest(texto=texto):
                self.assertEqual(textos(texto), [])

    def test_una_pregunta_que_termina_en_url_cuenta(self) -> None:
        self.assertEqual(
            textos("¿Viste https://example.test/a?b=1?"),
            ["¿Viste https://example.test/a?b=1?"],
        )

    def test_dos_preguntas_que_solo_difieren_en_lo_citado_son_distintas(self) -> None:
        for a, b in (("«x»", "«y»"), ("`a.py`", "`b.py`"), ('"x"', '"y"')):
            with self.subTest(a=a, b=b):
                uno = reconocer.frases(f"¿Aprobás {a}?")[0]
                otro = reconocer.frases(f"¿Aprobás {b}?")[0]
                self.assertNotEqual(uno.clave, otro.clave)


class BordesTest(unittest.TestCase):
    def test_una_cerca_con_texto_detras_no_cierra_el_bloque(self) -> None:
        self.assertEqual(textos("```\ncódigo\n``` texto\n¿No?\n```\n¿Sí?"), ["¿Sí?"])

    def test_la_barra_solo_corta_en_una_tabla(self) -> None:
        self.assertEqual(textos("¿Borro a|b?"), ["¿Borro a|b?"])

    def test_la_expresion_no_es_pregunta(self) -> None:
        for texto in ("Usá a?b acá.", "Quedó x?=1 en la línea.", "Sumé ?q=1 al final."):
            with self.subTest(texto=texto):
                self.assertEqual(textos(texto), [])

    def test_una_pregunta_seguida_de_un_signo_cualquiera_cuenta(self) -> None:
        for texto in ("¿Sigo?—", "¿Sigo?[1]", "¿Sigo?<br>", "¿Sigo?→", "_¿Sigo?_", "__¿Sigo?__", "¿_Sigo?_ dale", "¿Sigo?_Sí o no_"):
            with self.subTest(texto=texto):
                self.assertTrue(textos(texto), texto)

    def test_una_ruta_con_signo_no_es_pregunta(self) -> None:
        for texto in ("Abierto x?/y acá.", "Abierto x?&y acá.", "La ruta es e.test/a?$select=n sin más."):
            with self.subTest(texto=texto):
                self.assertEqual(textos(texto), [])

    def test_un_id_pegado_a_otra_palabra_no_es_id(self) -> None:
        self.assertEqual(reconocer.frases("¿Lo borro? xmsg_ab12")[0].ids, ())

    def test_una_palabra_que_empieza_como_una_orden_no_cuenta(self) -> None:
        self.assertEqual(textos("Corréte un poco."), [])

    def test_la_clave_une_tildes_descompuestas_y_la_eszett(self) -> None:
        self.assertEqual(reconocer.clave(unicodedata.normalize("NFD", "¿Acción?")), reconocer.clave("¿Acción?"))
        self.assertEqual(reconocer.clave("¿Straße?"), reconocer.clave("¿STRASSE?"))


class PedidosTest(unittest.TestCase):
    def test_cada_pedido_de_la_lista_cuenta_sin_signo(self) -> None:
        for pedido in (
            "decime", "avisame", "confirmame", "contestame", "respondeme", "necesito tu",
            "necesito que", "falta tu", "espero tu", "esperando tu",
        ):
            for texto in (f"Cuando puedas {pedido} eso.", f"{pedido.capitalize()} eso."):
                with self.subTest(texto=texto):
                    self.assertEqual(textos(texto), [texto])

    def test_un_pedido_negado_no_cuenta(self) -> None:
        for texto in ("No necesito que decidas nada.", "Ya no falta tu OK.", "no espero tu respuesta",
                      "No   necesito **tu OK**."):
            with self.subTest(texto):
                self.assertEqual(textos(texto), [])

    def test_un_no_que_no_niega_el_pedido_no_lo_descarta(self) -> None:
        for texto in ("No, necesito tu OK.", "Si no, avisame.", "Si no avisame.", "¿No necesito que apruebes?",
                      "No necesito tu OK, pero decime la rama.", "Te lo mandé en vano necesito tu OK."):
            with self.subTest(texto):
                self.assertEqual(textos(texto), [texto])

    def test_un_pedido_dentro_de_otra_palabra_no_cuenta(self) -> None:
        for texto in ("El script reavisame no existe.", "El campo avisameya quedó.", "Hace falta tubería."):
            with self.subTest(texto=texto):
                self.assertEqual(textos(texto), [])

    def test_ordenes_al_empezar_una_frase_item_o_tras_coma_dos_puntos_o_y(self) -> None:
        for texto in (
            "1. Corré esto",
            "- corrélo en la otra terminal",
            "Corrélos cuando puedas",
            "Falta un paso: ejecutá el script",
            "Si te sirve, abrí el enlace",
            "entrá a la pestaña y tocá Enviar",
            "entrá en la sesión",
            "entrá al repo",
            "Copiá el texto y pegá la salida",
            "**Hacé clic** en Aceptar",
            "Ya está. abrí el panel",
        ):
            with self.subTest(texto=texto):
                self.assertEqual(len(textos(texto)), 1)

    def test_lo_que_no_es_una_orden_no_cuenta(self) -> None:
        for texto in (
            "el test corre solo",
            "ayer abrí la pestaña",
            "Abri la pestaña",
            "hoy abrí el panel",
            "El paso `corré` del plan quedó.",
            "`make` corré después",
        ):
            with self.subTest(texto=texto):
                self.assertEqual(textos(texto), [])

    def test_una_tilde_descompuesta_es_la_misma_orden(self) -> None:
        self.assertEqual(len(textos(unicodedata.normalize("NFD", "Corré esto"))), 1)


class IdsYClaveTest(unittest.TestCase):
    def test_ids_de_la_misma_linea_tambien_en_codigo(self) -> None:
        frases = reconocer.frases("¿Lo borro? (`msg_ab12`, msg_cd34)\n¿Y esto?")
        self.assertEqual(frases[0].ids, ("msg_ab12", "msg_cd34"))
        self.assertEqual(frases[1].ids, ())

    def test_clave_ignora_mayusculas_marcas_y_espacios(self) -> None:
        self.assertEqual(
            reconocer.clave("  - **¿Lo   BORRO** en `main`?  "),
            reconocer.clave("¿lo borro en main?"),
        )

    def test_clave_conserva_lo_citado_y_los_guiones_bajos(self) -> None:
        self.assertIn("«x»", reconocer.clave("¿Aprobás «X»?"))
        self.assertIn("run_current", reconocer.clave("¿Cambio `run_current`?"))

    def test_codigos_sin_tocar_marcas_ni_mayusculas(self) -> None:
        self.assertEqual(reconocer.codigos("¿Borro `_Cache` y `` dist/* ``?"), ("_Cache", "dist/*"))
        self.assertEqual(reconocer.codigos("¿Borro cache? (`msg_ab12`)"), ())

    def test_la_frase_trae_su_clave(self) -> None:
        frase = reconocer.frases("¿Lo **borro**?")[0]
        self.assertEqual(frase.clave, reconocer.clave(frase.texto))


if __name__ == "__main__":
    unittest.main()
