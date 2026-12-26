"""Adversario de los arreglos a08d2b26 y c51c7f93 (house rules 6.4)."""
from datetime import datetime, timezone
import json
import time
import unittest

from test_sin_mandar import SIN_COMPROBAR, SinMandarBase, mensaje

A, B, C = "¿Borro el worktree?", "¿Mergeo ahora?", "¿Publico el release?"


def iso(momento: float) -> str:
    return datetime.fromtimestamp(momento, timezone.utc).isoformat()


class Base(SinMandarBase):
    def manda(self, msg_id: str, asunto: str, momento: float) -> None:
        self.orca["messages"].append({**mensaje(msg_id, f"pregunta: {asunto}"), "created_at": iso(momento)})

    def sigue(self, texto: str) -> dict:
        return self.correr(texto, activo=True)

    def aviso(self) -> bool:
        return self.leer_archivo()["aviso"]

    def frenar_con_envio_en_el_mismo_segundo(self) -> None:
        """Freno por A con C mandada en el segundo del `Stop`: hay un envío por cada segundo de la ventana,
        así uno cae en el del freno tarde lo que tarde el hook."""
        self.archivo().unlink(missing_ok=True)
        self.orca["messages"] = []
        inicio = int(time.time())
        for delta in range(120):
            self.manda(f"msg_c{delta}", C, inicio + delta)
        self.assert_bloquea(self.correr(A))
        self.assertLess(self.leer_archivo()["freno_at"], inicio + 120)


class MismoSegundoTest(Base):
    """Cierran mutaciones: `antes` tiene que anotarse y sobrevivir a cada reescritura."""

    def test_lo_mandado_antes_del_freno_en_su_segundo_no_cubre(self) -> None:
        for nombre, medio in (("sin_frases", "Listo."), ("en_panel", C), ("otra_nueva", B)):
            with self.subTest(segundo_stop=nombre):
                self.frenar_con_envio_en_el_mismo_segundo()
                for texto in (medio, "Listo."):
                    self.sigue(texto)
                    self.assertIs(self.aviso(), True, texto)

    def test_horas_alrededor_del_freno_con_y_sin_milisegundos(self) -> None:
        for delta, esperado in ((-1.0, True), (-0.001, True), (0, False), (0.999, False), (1, False)):
            with self.subTest(delta=delta):
                self.archivo().unlink(missing_ok=True)
                self.orca["messages"] = []
                self.assert_bloquea(self.correr(A))
                self.manda("msg_a", "¿Otra cosa?", self.leer_archivo()["freno_at"] + delta)
                self.sigue("Listo.")
                self.assertIs(self.aviso(), esperado)


class ComparacionTest(Base):
    def test_la_frase_de_un_asunto_largo_usa_su_propio_codigo(self) -> None:
        self.orca["messages"] = [mensaje("msg_abc", "pregunta: Cambié `x`. ¿Borro `cache`?")]
        self.assertEqual(self.correr("¿Borro `cache`?"), {})

    def test_frenada_sin_comillas_repetida_con_comillas_tras_mandarla(self) -> None:
        self.assert_bloquea(self.correr("¿Borro cache?"))
        self.manda("msg_a", "¿Elimino la cache?", self.leer_archivo()["freno_at"])
        self.sigue("¿Borro `cache`?")
        self.assertIs(self.aviso(), False)

    def test_la_frase_del_freno_mandada_tal_cual_o_sin_comillas_no_vuelve_a_frenar(self) -> None:
        for i, frase in enumerate((
            "¿Borro `_cache` y `dist/*`?", "¿Corro `a  b` en `~/x y`?", "**¿Borro `__init__`?**",
            "¿Uso ``a`b`` o `x|y`?", "¿Borro `Cache`, `HEAD~2` y `*.py`?", "¿Cambio `it's` por `\"q\"`?",
        )):
            for j, asunto in enumerate((frase, frase.replace("`", ""))):
                with self.subTest(frase=frase, asunto=asunto):
                    self.orca["messages"] = [mensaje("msg_abc", f"pregunta: {asunto}")]
                    self.assertEqual(self.correr(frase, prompt_id=f"p{i}-{j}"), {})


class TercerStopTest(Base):
    def test_el_envio_de_la_frenada_no_cubre_una_escrita_despues(self) -> None:
        self.assert_bloquea(self.correr(A))
        self.sigue(B)  # B nunca salió en un freno y nunca se manda.
        self.manda("msg_a", A, time.time() + 30)
        self.sigue("Listo.")
        self.assertIs(self.aviso(), True)

    def test_el_texto_final_trae_una_sin_mandar_que_no_salio_en_el_freno(self) -> None:
        self.assert_bloquea(self.correr(A))
        self.sigue(B)
        self.manda("msg_c", C, time.time() + 30)
        self.sigue(B)
        self.assertIs(self.aviso(), True)


class TandasTest(Base):
    def envia(self, *ids: str, momento: float | None = None) -> None:
        for msg_id in ids:
            self.manda(msg_id, C, momento or time.time() + 30)

    def test_dos_tandas_con_dos_envios_sin_aviso(self) -> None:
        self.assert_bloquea(self.correr(A))
        self.sigue(B)
        self.envia("msg_a", "msg_b")
        self.sigue("Listo.")
        self.assertIs(self.aviso(), False)

    def test_tres_tandas_piden_tres_envios(self) -> None:
        self.assert_bloquea(self.correr(A))
        self.sigue(B)
        self.sigue(C)
        self.envia("msg_a", "msg_b")
        self.sigue("Listo.")
        self.assertIs(self.aviso(), True)
        self.envia("msg_c")
        self.sigue("Listo.")
        self.assertIs(self.aviso(), False)

    def test_la_misma_repetida_cuenta_una_sola_tanda(self) -> None:
        self.assert_bloquea(self.correr(A))
        self.sigue(B)
        self.sigue(B)
        self.assertEqual(self.leer_archivo()["tandas"], 2)

    def test_al_moverse_el_freno_vuelve_a_una(self) -> None:
        self.assert_bloquea(self.correr(A))
        self.sigue(B)
        self.envia("msg_a", "msg_b", momento=self.leer_archivo()["freno_at"])
        self.sigue("¿Archivo el intent?")
        self.assertEqual(self.leer_archivo()["tandas"], 1)
        self.envia("msg_c")
        self.sigue("Listo.")
        self.assertIs(self.aviso(), False)

    def test_sin_tandas_o_con_valor_roto_cuenta_una(self) -> None:
        freno = int(time.time()) - 10
        base = {"version": 1, "sesion": "ses-1", "prompt_id": "p1", "at": freno, "freno_at": freno,
                "aviso": False, "pendiente": True, "frenadas": ["x"]}
        self.envia("msg_a", momento=freno + 1)
        for extra in ({}, *({"tandas": valor} for valor in (None, 0, -1, 2.0, "2", True, []))):
            with self.subTest(extra=extra):
                self.archivo().parent.mkdir(parents=True, exist_ok=True)
                self.archivo().write_text(json.dumps({**base, **extra}), encoding="utf-8")
                self.sigue("Listo.")
                self.assertIs(self.aviso(), False)


class ArchivosTest(Base):
    SECRETO = "zz-secreto-9431"

    def escribir(self, contenido: str) -> None:
        self.archivo().parent.mkdir(parents=True, exist_ok=True)
        self.archivo().write_text(contenido, encoding="utf-8")

    def test_frenadas_rotas_no_dan_por_resuelta_una_nueva(self) -> None:
        freno = int(time.time()) - 10
        self.escribir(json.dumps({"prompt_id": "p1", "freno_at": freno, "pendiente": True, "frenadas": [1]}))
        self.manda("msg_a", A, freno + 1)
        self.sigue(B)
        self.assertIs(self.aviso(), True)

    def test_rotos_no_frenan_dos_veces_ni_filtran_texto(self) -> None:
        base = {"version": 1, "prompt_id": "p1", "pendiente": True, "freno_at": 1, "frenadas": ["x"]}
        rotos = ["", "{", "[]", "null", "\x00"] + [json.dumps({**base, **cambio}) for cambio in (
            {"antes": 5}, {"antes": None}, {"frenadas": "x"}, {"freno_at": "x"}, {"freno_at": float("nan")},
            {"pendiente": "x"}, {"prompt_id": 7},
        )]
        self.manda("msg_a", A, time.time() + 30)
        for i, contenido in enumerate(rotos):
            for texto in (f"¿Borro `{self.SECRETO}`?", "Listo.", A):
                with self.subTest(i=i, texto=texto):
                    self.escribir(contenido)
                    primera = self.sigue(texto)
                    segunda = self.sigue(texto)
                    frenos = [s for s in (primera, segunda) if s.get("decision") == "block"]
                    self.assertLessEqual(len(frenos), 1)
                    self.assertIn(primera.get("systemMessage"), (None, SIN_COMPROBAR))
                    for ruta in (self.archivo(), self.log):
                        if ruta.exists():
                            self.assertNotIn(self.SECRETO, ruta.read_text(encoding="utf-8", errors="replace"))

    def test_archivo_de_la_version_instalada_sin_antes(self) -> None:
        freno = int(time.time()) - 10
        for texto, envio, esperado in (("Listo.", None, True), ("Listo.", freno, False)):
            with self.subTest(envio=envio):
                self.orca["messages"] = []
                if envio:
                    self.manda("msg_a", A, envio)
                self.escribir(json.dumps({"version": 1, "sesion": "ses-1", "prompt_id": "p1", "at": freno,
                                          "freno_at": freno, "aviso": False, "pendiente": True, "frenadas": ["x"]}))
                self.sigue(texto)
                self.assertIs(self.aviso(), esperado)


if __name__ == "__main__":
    unittest.main()
