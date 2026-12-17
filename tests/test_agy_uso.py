from pathlib import Path
import json
import sqlite3
import sys
import tempfile
import unittest

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "skills" / "supervisar" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import agy_uso  # noqa: E402

SECRETO = "SECRETO-DE-PRUEBA-no-debe-salir"
A, B, C = "ctx_aaaaaaaaaaaa", "ctx_bbbbbbbbbbbb", "ctx_cccccccccccc"


def _vi(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def _v(num, valor):
    return _vi(num << 3) + _vi(valor)


def _ld(num, datos):
    return _vi(num << 3 | 2) + _vi(len(datos)) + datos


def pedido(nueva, leida, salida, *, pasos=(0,), escrita=0, razon=None, modelo="gemini-x", relleno=0,
           empaquetado=False):
    """Blob de gen_metadata: 1.4.{2,5,4,3,9,10}, 1.19 modelo y campo 2 con los pasos (empaquetado: el formato real)."""
    razon = salida // 2 if razon is None else razon
    tokens = (_v(2, nueva) + _v(5, leida) + _v(4, escrita) + _v(3, salida)
              + _v(9, razon) + _v(10, salida - razon))
    nivel1 = _ld(4, tokens) + _ld(19, modelo.encode())
    if relleno:
        nivel1 += _ld(30, b"x" * relleno)  # bloque grande, de más de 4.000 bytes
    blob = _ld(1, nivel1)
    if empaquetado and pasos:
        return blob + _ld(2, b"".join(_vi(p) for p in pasos))
    for p in pasos:
        blob += _v(2, p)
    return blob


def sin_campo_2(blob_pedido):
    return blob_pedido[: blob_pedido.rindex(_vi(2 << 3))]


def base(dir_, nombre, preambulos, pedidos):
    """preambulos: [(idx, ctx_id)]; pedidos: [blob]."""
    con = sqlite3.connect(Path(dir_) / nombre)
    con.execute("CREATE TABLE steps (idx integer PRIMARY KEY, step_type integer, step_payload blob)")
    con.execute("CREATE TABLE gen_metadata (idx integer PRIMARY KEY, data blob, size integer)")
    for idx, ctx in preambulos:
        con.execute("INSERT INTO steps VALUES (?, 14, ?)",
                    (idx, f"hola {SECRETO} --dispatch-id {ctx} --otra cosa {SECRETO}".encode()))
    con.execute("INSERT INTO steps VALUES (99, 5, ?)", (f"--dispatch-id {C} {SECRETO}".encode(),))
    for i, blob in enumerate(pedidos):
        con.execute("INSERT INTO gen_metadata VALUES (?, ?, ?)", (i, blob, len(blob)))
    con.commit()
    con.close()


class AgyUsoTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        self.addCleanup(self._tmp.cleanup)

    def test_tokens_de_un_dispatch(self):
        base(self.dir, "a.db", [(0, A)], [pedido(10, 100, 7, escrita=3), pedido(5, 200, 4, pasos=(1,))])
        r = agy_uso.uso_por_dispatch([A], self.dir)
        self.assertEqual(r["avisos"], [])
        self.assertEqual(r["por_dispatch"][A], {
            "modelo": "gemini-x", "pedidos": 2, "entrada_total": 318, "entrada_nueva": 15,
            "cache_leida": 300, "cache_escrita": 3, "salida": 11, "motivo": None})

    def test_dos_dispatches_se_reparten_por_paso(self):
        base(self.dir, "a.db", [(0, A), (10, B)], [
            pedido(1, 10, 2, pasos=(0, 1)), pedido(1, 10, 2, pasos=(9,)),
            pedido(4, 40, 6, pasos=(10,)), pedido(4, 40, 6, pasos=(12, 13))])
        r = agy_uso.uso_por_dispatch([A, B], self.dir)["por_dispatch"]
        self.assertEqual((r[A]["pedidos"], r[A]["entrada_nueva"], r[A]["salida"]), (2, 2, 4))
        self.assertEqual((r[B]["pedidos"], r[B]["entrada_nueva"], r[B]["salida"]), (2, 8, 12))

    def test_dos_dispatches_se_reparten_por_paso_con_el_campo_2_empaquetado(self):
        base(self.dir, "a.db", [(0, A), (10, B)], [
            pedido(1, 10, 2, pasos=(0, 1), empaquetado=True), pedido(1, 10, 2, pasos=(9,), empaquetado=True),
            pedido(4, 40, 6, pasos=(10,), empaquetado=True), pedido(4, 40, 6, pasos=(12, 13), empaquetado=True)])
        r = agy_uso.uso_por_dispatch([A, B], self.dir)["por_dispatch"]
        self.assertEqual((r[A]["pedidos"], r[A]["entrada_nueva"], r[A]["salida"]), (2, 2, 4))
        self.assertEqual((r[B]["pedidos"], r[B]["entrada_nueva"], r[B]["salida"]), (2, 8, 12))

    def test_dispatch_con_preambulo_y_sin_pedidos_es_sin_datos_no_ceros(self):
        base(self.dir, "a.db", [(0, A), (10, B)], [pedido(1, 10, 2, pasos=(0,))])
        r = agy_uso.uso_por_dispatch([A, B], self.dir)["por_dispatch"][B]
        self.assertEqual(r["motivo"], "sin datos: sin pedidos en agy")
        self.assertIsNone(r["entrada_nueva"])
        self.assertIsNone(r["salida"])

    def test_base_ilegible_con_el_dispatch_gana_sin_importar_el_orden(self):
        for buena, mala in (("a.db", "b.db"), ("b.db", "a.db")):
            with self.subTest(buena=buena), tempfile.TemporaryDirectory() as d:
                base(d, buena, [(0, A)], [pedido(1, 1, 2)])
                base(d, mala, [(0, A)], [b"\xff\xff\xff"])
                r = agy_uso.uso_por_dispatch([A], d)
                self.assertEqual(r["por_dispatch"][A]["motivo"], "sin datos: base de agy ilegible")
                self.assertIn("1 bases de agy ilegibles", r["avisos"])

    def test_pedido_sin_campo_2_va_con_la_fila_anterior_o_el_primer_dispatch(self):
        base(self.dir, "a.db", [(0, A), (10, B)], [
            sin_campo_2(pedido(1, 0, 2)), pedido(2, 0, 2, pasos=(10,)), sin_campo_2(pedido(4, 0, 2))])
        r = agy_uso.uso_por_dispatch([A, B], self.dir)["por_dispatch"]
        self.assertEqual((r[A]["pedidos"], r[A]["entrada_nueva"]), (1, 1))
        self.assertEqual((r[B]["pedidos"], r[B]["entrada_nueva"]), (2, 6))

    def test_bloque_de_mas_de_4000_bytes(self):
        base(self.dir, "a.db", [(0, A)], [pedido(10, 20, 4, relleno=6000)])
        r = agy_uso.uso_por_dispatch([A], self.dir)["por_dispatch"][A]
        self.assertEqual((r["entrada_nueva"], r["cache_leida"], r["salida"]), (10, 20, 4))

    def test_formato_que_no_cierra(self):
        malo = _ld(1, _ld(4, _v(2, 1) + _v(3, 10) + _v(9, 3) + _v(10, 3))) + _v(2, 1)
        base(self.dir, "a.db", [(0, A)], [pedido(1, 1, 10), malo])
        r = agy_uso.uso_por_dispatch([A], self.dir)
        v = r["por_dispatch"][A]
        self.assertEqual(v["motivo"], "sin datos: formato de agy desconocido")
        self.assertIsNone(v["salida"])
        self.assertTrue(r["avisos"])

    def test_base_ilegible_solo_afecta_a_su_dispatch(self):
        base(self.dir, "a.db", [(0, A)], [pedido(1, 1, 2)])
        base(self.dir, "b.db", [(0, B)], [b"\xff\xff\xff"])
        (Path(self.dir) / "c.db").write_bytes(b"esto no es sqlite" * 50)
        r = agy_uso.uso_por_dispatch([A, B], self.dir)
        self.assertIsNone(r["por_dispatch"][A]["motivo"])
        self.assertEqual(r["por_dispatch"][B]["motivo"], "sin datos: base de agy ilegible")
        self.assertIsNone(r["por_dispatch"][B]["entrada_total"])
        self.assertIn("2 bases de agy ilegibles", r["avisos"])

    def test_id_no_encontrado(self):
        base(self.dir, "a.db", [(0, A)], [pedido(1, 1, 2)])
        r = agy_uso.uso_por_dispatch([B], self.dir)["por_dispatch"][B]
        self.assertEqual(r["motivo"], "sin datos: no encontrado en agy")
        self.assertEqual(r["pedidos"], 0)
        self.assertIsNone(r["entrada_total"])

    def test_directorio_inexistente(self):
        r = agy_uso.uso_por_dispatch([A], Path(self.dir) / "nada")
        self.assertEqual(r["por_dispatch"][A]["motivo"], "sin datos: no encontrado en agy")

    def test_ningun_texto_de_payload_en_la_salida(self):
        base(self.dir, "a.db", [(0, A)], [pedido(1, 1, 2)])
        r = agy_uso.uso_por_dispatch([A, B, C], self.dir)
        self.assertNotIn(SECRETO, json.dumps(r))
        self.assertNotIn(SECRETO, repr(r))


if __name__ == "__main__":
    unittest.main()
