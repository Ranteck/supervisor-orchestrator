"""Adversario 6.4 sobre REQ-9 a REQ-14: agy_uso, hallazgo, verificación, partición y turnos.

Cada `expectedFailure` es una falla real de hoy; los demás son ataques que el código resiste.
"""
from importlib import machinery, util
import json
import os
from pathlib import Path
import random
import sqlite3
import subprocess
import sys
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
SCRIPTS_DIR = TESTS.parent / "skills" / "supervisar" / "scripts"
for ruta in (SCRIPTS_DIR, TESTS):
    if str(ruta) not in sys.path:
        sys.path.insert(0, str(ruta))

import agy_uso  # noqa: E402
import medidas  # noqa: E402
import test_agy_uso as fx  # noqa: E402
import test_medidas as tm  # noqa: E402

SECRETO = "SECRETO-ADVERSARIO-no-debe-salir"
A, B, C = "ctx_aaaaaaaaaaaa", "ctx_bbbbbbbbbbbb", "ctx_cccccccccccc"
HALLAZGO = SCRIPTS_DIR / "hallazgo"


def _cargar_metricas():
    loader = machinery.SourceFileLoader("metricas_adversario", str(SCRIPTS_DIR / "metricas"))
    spec = util.spec_from_loader("metricas_adversario", loader)
    modulo = util.module_from_spec(spec)
    loader.exec_module(modulo)
    return modulo


def _base_cruda(dir_, nombre, steps, pedidos):
    """steps: [(idx, step_type, payload bytes)]; pedidos: [blob]."""
    con = sqlite3.connect(Path(dir_) / nombre)
    con.execute("CREATE TABLE steps (idx integer PRIMARY KEY, step_type integer, step_payload blob)")
    con.execute("CREATE TABLE gen_metadata (idx integer PRIMARY KEY, data blob, size integer)")
    for idx, tipo, payload in steps:
        con.execute("INSERT INTO steps VALUES (?, ?, ?)", (idx, tipo, payload))
    for i, blob in enumerate(pedidos):
        con.execute("INSERT INTO gen_metadata VALUES (?, ?, ?)", (i, blob, len(blob or b"")))
    con.commit()
    con.close()


class AgyUsoAdversarioTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def _uso(self, ids):
        return agy_uso.uso_por_dispatch(ids, self.dir)

    # --- privacidad ---
    def test_payload_hostil_solo_deja_pasar_ids_validos_y_nunca_texto(self):
        marca = b"--dispatch-id "
        steps = [
            # UTF-8 multibyte antes del id: los offsets deben contar bytes.
            (0, 14, f"{SECRETO} ñandú 日本語 😀 ".encode() + marca + A.encode() + f" {SECRETO}".encode()),
            # Dos marcas: solo cuenta la primera.
            (1, 14, marca + B.encode() + b" " + marca + C.encode()),
            # Id truncado al final del payload, id con mayúsculas y marca en otro tipo de paso.
            (2, 14, f"{SECRETO} ".encode() + marca + b"ctx_dddd"),
            (3, 14, marca + b"ctx_EEEEEEEEEEEE " + SECRETO.encode()),
            (4, 5, marca + b"ctx_ffffffffffff " + SECRETO.encode()),
        ]
        _base_cruda(self.dir, "a.db", steps, [fx.pedido(3, 0, 1, pasos=(0,)), fx.pedido(5, 0, 1, pasos=(1,))])
        ids = [A, B, C, "ctx_dddddddddddd", "ctx_ffffffffffff", "ctx_EEEEEEEEEEEE"]
        res = self._uso(ids)["por_dispatch"]
        self.assertEqual(res[A]["entrada_nueva"], 3)
        self.assertEqual(res[B]["entrada_nueva"], 5)
        for no_unido in (C, "ctx_dddddddddddd", "ctx_ffffffffffff", "ctx_EEEEEEEEEEEE"):
            self.assertEqual(res[no_unido]["motivo"], agy_uso.MOTIVO_NO_ENCONTRADO, no_unido)
        self.assertNotIn(SECRETO, json.dumps(self._uso(ids)))

    def test_otras_columnas_y_tablas_de_agy_nunca_llegan_a_la_salida(self):
        _base_cruda(self.dir, "a.db", [(0, 14, f"--dispatch-id {A}".encode())],
                    [fx.pedido(1, 0, 1) + fx._ld(77, SECRETO.encode())])
        con = sqlite3.connect(Path(self.dir) / "a.db")
        con.execute("CREATE TABLE messages (idx integer, body text)")
        con.execute("INSERT INTO messages VALUES (0, ?)", (SECRETO,))
        con.commit()
        con.close()
        self.assertNotIn(SECRETO, json.dumps(self._uso([A])))

    def test_el_campo_modelo_no_deja_pasar_texto_arbitrario(self):
        _base_cruda(self.dir, "a.db", [(0, 14, f"--dispatch-id {A}".encode())],
                    [fx.pedido(1, 0, 1, modelo=f"{SECRETO}\n# inyectado")])
        self.assertNotIn(SECRETO, json.dumps(self._uso([A])))

    # --- bases y blobs hostiles ---
    def test_tipos_de_campo_3_y_4_dan_base_ilegible_solo_para_esa_base(self):
        for malo in (b"\x0b", b"\x0c", fx.pedido(1, 0, 1) + b"\x13"):  # campo 1 con wire type 3 y 4; campo 2 con 3
            with tempfile.TemporaryDirectory() as d:
                _base_cruda(d, "a.db", [(0, 14, f"--dispatch-id {A}".encode())], [malo])
                fx.base(d, "b.db", [(0, B)], [fx.pedido(7, 0, 2)])
                res = agy_uso.uso_por_dispatch([A, B], d)
                self.assertEqual(res["por_dispatch"][A]["motivo"], agy_uso.MOTIVO_ILEGIBLE, malo)
                self.assertEqual(res["por_dispatch"][B]["entrada_nueva"], 7)

    def test_varint_largo_y_bloques_truncados_son_valueerror(self):
        for blob in (b"\x08" + b"\xff" * 12, b"\x0a\x05abc", b"\x0d\x01", b"\x0a"):
            with self.assertRaises(ValueError, msg=blob):
                agy_uso._campos(blob)

    def test_decodificador_con_bytes_al_azar_solo_levanta_valueerror(self):
        rnd = random.Random(20261217)
        for _ in range(500):
            blob = bytes(rnd.randrange(256) for _ in range(rnd.randrange(0, 40)))
            try:
                agy_uso._campos(blob)
            except ValueError:
                pass

    def test_pedido_con_tipo_de_campo_cambiado_es_sin_datos_no_una_excepcion(self):
        for blob in (fx._v(1, 5), fx._ld(1, fx._v(4, 7)), None, "texto"):
            with tempfile.TemporaryDirectory() as d:
                fx.base(d, "a.db", [(0, A)], [fx.pedido(1, 2, 3)])
                con = sqlite3.connect(Path(d) / "a.db")
                con.execute("UPDATE gen_metadata SET data = ?", (blob,))
                con.commit()
                con.close()
                res = agy_uso.uso_por_dispatch([A], d)
                self.assertEqual(res["por_dispatch"][A]["motivo"], agy_uso.MOTIVO_ILEGIBLE)

    def test_pedido_con_bytes_mutados_solo_levanta_valueerror(self):
        rnd = random.Random(7)
        valido = fx.pedido(10, 100, 7, escrita=3, pasos=(0, 1))
        for _ in range(600):
            blob = bytearray(valido)
            for _ in range(rnd.randrange(1, 4)):
                blob[rnd.randrange(len(blob))] = rnd.randrange(256)
            try:
                agy_uso._pedido(bytes(blob))
            except ValueError:
                pass

    def test_pedido_sin_campos_de_tokens_no_cuenta_como_cero_medido(self):
        _base_cruda(self.dir, "a.db", [(0, 14, f"--dispatch-id {A}".encode())], [fx._ld(7, b"zzz")])
        r = self._uso([A])["por_dispatch"][A]
        self.assertIsNotNone(r["motivo"], r)

    def test_campo_de_tokens_omitido_por_ser_cero_cuenta_como_cero(self):
        # protobuf no escribe los campos en 0: un bloque 1.4 sin 1.4.2 es entrada nueva 0, no formato desconocido
        tokens = fx._v(5, 40) + fx._v(3, 7) + fx._v(9, 3) + fx._v(10, 4)
        _base_cruda(self.dir, "a.db", [(0, 14, f"--dispatch-id {A}".encode())], [fx._ld(1, fx._ld(4, tokens))])
        r = self._uso([A])["por_dispatch"][A]
        self.assertIsNone(r["motivo"], r)
        self.assertEqual((r["entrada_nueva"], r["cache_leida"], r["salida"]), (0, 40, 7))

    def test_base_en_wal_sin_volcar_se_lee(self):
        path = Path(self.dir) / "a.db"
        con = sqlite3.connect(path)
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA wal_autocheckpoint=0")
        con.execute("CREATE TABLE steps (idx integer PRIMARY KEY, step_type integer, step_payload blob)")
        con.execute("CREATE TABLE gen_metadata (idx integer PRIMARY KEY, data blob, size integer)")
        con.execute("INSERT INTO steps VALUES (0, 14, ?)", (f"--dispatch-id {A}".encode(),))
        con.execute("INSERT INTO gen_metadata VALUES (0, ?, 0)", (fx.pedido(5, 6, 7),))
        con.commit()
        try:
            self.assertEqual(self._uso([A])["por_dispatch"][A]["entrada_nueva"], 5)
        finally:
            con.close()

    def test_reparto_aleatorio_conserva_pedidos_y_tokens(self):
        rnd = random.Random(1217)
        ids = [A, B, C]
        for caso in range(150):
            with tempfile.TemporaryDirectory() as d:
                idxs = sorted(rnd.sample(range(0, 40), rnd.randrange(1, 6)))
                pre = [(i, rnd.choice(ids)) for i in idxs]
                blobs, esperado = [], {}
                anterior = pre[0][1]
                for _ in range(rnd.randrange(0, 12)):
                    pasos = tuple(rnd.sample(range(0, 45), rnd.randrange(0, 4)))
                    nueva, leida, salida = rnd.randrange(50), rnd.randrange(50), rnd.randrange(50)
                    blobs.append(fx.pedido(nueva, leida, salida, pasos=pasos, empaquetado=rnd.random() < 0.5))
                    if pasos:
                        anterior = next((i for idx, i in reversed(pre) if idx <= min(pasos)), pre[0][1])
                    e = esperado.setdefault(anterior, [0, 0, 0, 0])
                    e[0] += 1
                    e[1] += nueva
                    e[2] += leida
                    e[3] += salida
                fx.base(d, "a.db", pre, blobs)
                res = agy_uso.uso_por_dispatch(ids, d)["por_dispatch"]
                visto = {i for _, i in pre}
                for i in ids:
                    if i not in visto:
                        self.assertEqual(res[i]["motivo"], agy_uso.MOTIVO_NO_ENCONTRADO)
                        continue
                    if i not in esperado:
                        self.assertEqual(res[i]["motivo"], "sin datos: sin pedidos en agy", f"caso {caso} {i}")
                        continue
                    pedidos, nueva, leida, salida = esperado[i]
                    got = res[i]
                    self.assertEqual((got["pedidos"], got["entrada_nueva"], got["cache_leida"], got["salida"]),
                                     (pedidos, nueva, leida, salida), f"caso {caso} {i}")
                self.assertEqual(sum(res[i]["pedidos"] for i in visto), len(blobs))

    def test_misma_conversacion_en_dos_bases_suma_y_un_formato_malo_en_una_marca_el_dispatch(self):
        fx.base(self.dir, "a.db", [(0, A)], [fx.pedido(10, 0, 4)])
        fx.base(self.dir, "b.db", [(0, A)], [fx.pedido(5, 0, 2)])
        r = self._uso([A])["por_dispatch"][A]
        self.assertEqual((r["pedidos"], r["entrada_nueva"], r["salida"]), (2, 15, 6))
        malo = fx._ld(1, fx._ld(4, fx._v(2, 1) + fx._v(3, 10) + fx._v(9, 3) + fx._v(10, 3))) + fx._v(2, 1)
        fx.base(self.dir, "c.db", [(0, A)], [malo])
        self.assertEqual(self._uso([A])["por_dispatch"][A]["motivo"], agy_uso.MOTIVO_FORMATO)

    def test_base_ilegible_deja_ilegible_al_dispatch_aunque_otra_base_lo_lea(self):
        fx.base(self.dir, "a.db", [(0, A)], [fx.pedido(10, 0, 4)])
        _base_cruda(self.dir, "b.db", [(0, 14, f"--dispatch-id {A}".encode())], [b"\x0b"])
        res = self._uso([A])
        self.assertEqual(res["por_dispatch"][A]["motivo"], agy_uso.MOTIVO_ILEGIBLE)
        self.assertIsNone(res["por_dispatch"][A]["entrada_nueva"])


class HallazgoAdversarioTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "repo"
        self.repo.mkdir()
        self._git("init", "-q", "-b", "main")
        self._git("config", "user.name", "F")
        self._git("config", "user.email", "f@example.test")
        self._git("commit", "-q", "--allow-empty", "-m", "uno")
        self._git("commit", "-q", "--allow-empty", "-m", "dos")
        self.registro = self.repo / ".git" / "supervisar" / "hallazgos.jsonl"

    def _git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True, text=True).stdout.strip()

    def _run(self, args, stdin="", handle="term_abc"):
        env = {k: v for k, v in os.environ.items() if k != "ORCA_TERMINAL_HANDLE"}
        if handle is not None:
            env["ORCA_TERMINAL_HANDLE"] = handle
        return subprocess.run([sys.executable, str(HALLAZGO), *args], input=stdin, capture_output=True,
                              text=True, cwd=self.repo, env=env, timeout=60)

    def _revision(self, stdin, handle="term_abc"):
        return self._run(["revision", "--run", "run_abc", "--paso", "concilio", "--sobre", "x", "--rango", "HEAD~1..HEAD",
                          "--revisor", "a=dispatch:ctx_1", "--revisor", "b=dispatch:ctx_2"], stdin, handle)

    def test_autor_raro_se_rechaza_sin_escribir(self):
        for handle in ("term_a\n", "term_a b", "", "x_term_a", "term_a;rm", None, "term_é"):
            proc = self._revision("menor | aplicado | a | x:1 | t\n", handle)
            self.assertEqual(proc.returncode, 1, repr(handle))
            self.assertFalse(self.registro.exists(), repr(handle))

    def test_titulo_con_pipes_y_controles_comunes_queda_en_una_linea_de_json(self):
        titulo = "con | pipes | y\ttab \x01 \x1b[31m rojo \\ \"comillas\" ñ"
        proc = self._revision(f"menor | descartado | a,b | src/x.py:1 | {titulo}\n")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        lineas = self.registro.read_text(encoding="utf-8").split("\n")
        self.assertEqual(len(lineas), 3)  # revisión, hallazgo y el vacío final
        self.assertEqual(json.loads(lineas[1])["titulo"], titulo)
        self.assertEqual(medidas.leer_hallazgos(self.registro)["invalidas"], 0)

    def test_un_titulo_con_separador_de_linea_no_fabrica_hallazgos(self):
        stdin = "menor | descartado | a | x:1 | t\x0bcritico | aplicado | a | y:2 | falso\n"
        proc = self._revision(stdin)
        n = len([e for e in map(json.loads, self.registro.read_text(encoding="utf-8").splitlines())
                 if e["tipo"] == "hallazgo"]) if self.registro.exists() else 0
        self.assertLessEqual(n, 1, proc.stderr)

    def test_stdin_enorme_se_escribe_entero_en_una_sola_vez(self):
        stdin = "".join(f"menor | descartado | a | f{i}:1 | titulo {i}\n" for i in range(4000))
        proc = self._revision(stdin)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(len(self.registro.read_text(encoding="utf-8").splitlines()), 4001)
        self.assertEqual(medidas.leer_hallazgos(self.registro)["invalidas"], 0)

    def test_linea_invalida_en_el_medio_no_deja_nada_escrito(self):
        proc = self._revision("menor | descartado | a | x:1 | ok\nmuy-grave | aplicado | a | x:1 | mal\n")
        self.assertEqual(proc.returncode, 1)
        self.assertFalse(self.registro.exists())


def _evento_cambio(hallazgo, desenlace, tambien, autor="term_orq_1"):
    return {"tipo": "cambio", "id": "c_" + "a" * 12, "fecha": "x", "autor": autor, "hallazgo": hallazgo,
            "desenlace": desenlace, "tambien": tambien}


H, R = tm.H, tm.R
_rev, _hal = tm._rev, tm._hal


class VerificacionAdversarioTest(unittest.TestCase):
    _medir = tm.VerificacionTest._medir
    _pasos = tm.VerificacionTest._pasos

    def _concilio(self, registro):
        return self._pasos(self._medir(registro))["concilio"]

    def test_tambien_repetido_y_cambio_aplicado_dos_veces_no_cambian_los_conteos(self):
        base = [_rev(R["a"], "concilio", "1", [("a", "dispatch:d_cx1"), ("b", "dispatch:d_cx2")]),
                _hal(H["a"], R["a"], "importante", "descartado", ["a"])]
        una = self._concilio([*base, _evento_cambio(H["a"], "aplicado", [R["a"] + "/b"])])
        dos = self._concilio([*base, *[_evento_cambio(H["a"], "aplicado", [R["a"] + "/b"] * 3)] * 2])
        for campo in ("confirmados", "unicos", "hallazgos", "sin_comparacion"):
            self.assertEqual(una[campo], dos[campo], campo)
        self.assertEqual((una["unicos"], una["total_confirmados"]), (0, 1))

    def test_ultimo_cambio_manda_y_ids_de_otro_registro_no_rompen(self):
        reg = [_rev(R["a"], "concilio", "1", [("a", "dispatch:d_cx1")]),
               _hal(H["a"], R["a"], "importante", "aplicado", ["a"]),
               _evento_cambio(H["a"], "descartado", []),
               _evento_cambio(H["b"], "aplicado", [R["d"] + "/zzz", "r_000000000000/a"])]
        res = self._medir(reg)
        self.assertEqual(self._pasos(res)["concilio"]["total_confirmados"], 0)
        self.assertEqual(res["cobertura"]["lineas_hallazgos_invalidas"], 1)

    def test_lineas_con_tipos_raros_se_cuentan_como_invalidas_sin_romper(self):
        reg = [_rev(R["a"], "concilio", "1", [("a", "dispatch:d_cx1")]),
               {"tipo": "hallazgo", "id": H["a"], "revision": R["a"], "encontrado_por": "a",
                "severidad": "menor", "desenlace": "aplicado"},
               {"tipo": "hallazgo", "id": H["b"], "revision": [R["a"]], "encontrado_por": ["a"],
                "severidad": "menor", "desenlace": "aplicado"},
               {"tipo": "cambio", "hallazgo": H["a"], "desenlace": None, "tambien": None},
               {"tipo": "escape", "de": 5, "run": None, "paso": None},
               [1, 2], 7, "texto", None,
               {"tipo": "revision", "id": ["x"], "run": "run_demo", "commit": "a", "autor": "t",
                "paso": "concilio", "revisores": []}]
        res = self._medir(reg)
        self.assertEqual(res["cobertura"]["lineas_hallazgos_invalidas"], 9)
        self.assertEqual(self._pasos(res)["concilio"]["revisiones"], 1)

    def test_revision_de_otro_run_no_entra_en_este_run(self):
        reg = [_rev(R["a"], "concilio", "1", [("a", "dispatch:d_cx1")], run="run_otro"),
               _hal(H["a"], R["a"], "critico", "aplicado", ["a"])]
        pasos = self._pasos(self._medir(reg))
        self.assertEqual(pasos["concilio"]["sin_datos_motivo"], "sin datos: sin registro")

    def test_sin_hallazgos_hay_costo_pero_no_cociente(self):
        c = self._concilio([_rev(R["a"], "concilio", "1", [("a", "dispatch:d_cx1")])])
        self.assertEqual((c["hallazgos"], c["revisiones"]), (0, 1))
        self.assertIsNone(c["cociente"])
        self.assertAlmostEqual(c["costo_usd"], 3.0)

    def test_un_revisor_sin_consumo_deja_el_costo_parcial(self):
        c = self._concilio([_rev(R["a"], "concilio", "1", [("a", "dispatch:d_cx1"), ("b", "dispatch:d_nadie")]),
                            _hal(H["a"], R["a"], "menor", "aplicado", ["a"])])
        self.assertTrue(c["costo_parcial"])
        self.assertEqual(c["claves_sin_consumo"], ["dispatch:d_nadie"])
        b = next(r for r in c["revisores"] if r["nombre"] == "b")
        self.assertIsNone(b["costo_usd"])

    def test_un_cambio_del_propio_revisor_no_confirma(self):
        reg = [_rev(R["a"], "concilio", "1", [("a", "terminal:term_rev"), ("b", "dispatch:d_cx2")]),
               _hal(H["a"], R["a"], "importante", "descartado", ["a"]),
               _evento_cambio(H["a"], "aplicado", [], autor="term_rev")]
        self.assertEqual(self._concilio(reg)["total_confirmados"], 0)

    def test_tambien_hacia_otro_commit_no_quita_lo_unico(self):
        reg = [_rev(R["a"], "concilio", "1", [("a", "dispatch:d_cx1"), ("b", "dispatch:d_cx2")]),
               _rev(R["b"], "revision", "2", [("z", "dispatch:d_cx3")]),
               _hal(H["a"], R["a"], "importante", "aplicado", ["a"]),
               _evento_cambio(H["a"], None, [R["b"] + "/z"])]
        self.assertEqual(self._concilio(reg)["unicos"], 1)

    @unittest.expectedFailure  # dos nombres con la misma clave suman 2 únicos por revisor contra 1 en el paso
    def test_unicos_por_revisor_no_superan_los_del_paso(self):
        reg = [_rev(R["a"], "concilio", "1", [("a", "dispatch:d_cx1"), ("b", "dispatch:d_cx1")]),
               _rev(R["b"], "concilio", "1", [("c", "dispatch:d_cx2")]),
               _hal(H["a"], R["a"], "importante", "aplicado", ["a"])]
        c = self._concilio(reg)
        self.assertLessEqual(sum(r["unicos"] or 0 for r in c["revisores"]), c["unicos"])

    @unittest.expectedFailure  # el nombre del revisor del registro entra sin filtrar al markdown (inyecta títulos)
    def test_nombre_de_revisor_con_saltos_de_linea_no_inyecta_markdown(self):
        metricas = _cargar_metricas()
        reg = [_rev(R["a"], "concilio", "1", [("a\n# INYECTADO", "dispatch:d_cx1")])]
        texto = metricas._render_run_markdown(self._medir(reg))
        self.assertNotIn("\n# INYECTADO", texto)

    def test_tambien_a_una_revision_desconocida_no_cuenta_como_otro_revisor(self):
        reg = [_rev(R["a"], "concilio", "1", [("a", "dispatch:d_cx1"), ("b", "dispatch:d_cx2")]),
               _hal(H["a"], R["a"], "importante", "aplicado", ["a"]),
               _evento_cambio(H["a"], None, ["r_999999999999/x", R["a"] + "/nadie"])]
        self.assertEqual(self._concilio(reg)["unicos"], 1)

    def test_cambios_sucesivos_acumulan_tambien_y_unicos_de_una_revision_sin_comparacion_no_es_cero(self):
        reg = [_rev(R["a"], "concilio", "1", [("a", "dispatch:d_cx1"), ("b", "dispatch:d_cx2"), ("c", "terminal:t_x")]),
               _rev(R["b"], "concilio", "9", [("z", "dispatch:d_cx3")]),
               _hal(H["a"], R["a"], "importante", "aplicado", ["a"]),
               _evento_cambio(H["a"], None, [R["a"] + "/b"]), _evento_cambio(H["a"], None, [R["a"] + "/c"]),
               _hal(H["b"], R["b"], "menor", "aplicado", ["z"])]
        c = self._concilio(reg)
        filas = {r["nombre"]: r for r in c["revisores"]}
        self.assertEqual((filas["b"]["hallazgos"], filas["c"]["hallazgos"]), (1, 1))
        self.assertIsNone(filas["z"]["unicos"])  # su commit tiene un solo revisor
        self.assertEqual((filas["a"]["unicos"], c["unicos"], c["sin_comparacion"]), (0, 0, 1))

    def test_escape_con_revision_desconocida_se_avisa_y_el_de_otro_run_no_cuenta(self):
        reg = [_rev(R["a"], "concilio", "1", [("a", "dispatch:d_cx1")], run="run_otro"),
               _rev(R["b"], "concilio", "2", [("a", "dispatch:d_cx1")]),
               {"tipo": "escape", "de": R["a"], "run": None, "paso": None, "donde": "manual", "titulo": "x"},
               {"tipo": "escape", "de": "r_999999999999", "run": "run_demo", "paso": "concilio", "donde": "manual",
                "titulo": "y"}]
        res = self._medir(reg)
        self.assertEqual(self._pasos(res)["concilio"]["escapes"], 0)
        self.assertEqual(res["verificacion"]["avisos"], ["1 escapes apuntan a una revisión desconocida"])


def _linea(ts, term, attrs, wt):
    return json.dumps({
        "recibido": ts, "senal": "logs", "servicio": "claude-code",
        "recurso": {"service.name": "claude-code", "orca.terminal.handle": term, "orca.worktree.id": wt},
        "nombre": "claude_code.api_request", "inicio": ts, "atributos": attrs})


class MedirAdversarioTest(unittest.TestCase):
    def _medir(self, lineas, *, bases=(), agy_en_otel=False, ghost=False):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        otel, agy = base / "otel", base / "agy"
        otel.mkdir()
        agy.mkdir()
        wt = f"repo::{base}/demo"
        lineas = [ln.replace("$WT", wt) for ln in lineas]
        if agy_en_otel:
            lineas.append(_linea("2026-12-14T10:05:00Z", "th_agy",
                                 {"session.id": "sa", "prompt.id": "pa", "model": "gemini-4-hydrogen-high",
                                  "input_tokens": 1000, "output_tokens": 10}, wt))
        (otel / "2026-12-14.jsonl").write_text("\n".join(lineas) + "\n", encoding="utf-8")
        for nombre, preambulos, pedidos in bases:
            fx.base(agy, nombre, preambulos, pedidos)
        tasks = [{"id": "p1", "parent_id": None, "task_title": "paso 1: u", "status": "completed", "result": "aceptado: x"},
                 {"id": "t1", "parent_id": "p1", "task_title": "implementar", "status": "completed", "dispatch_id": "d_cx"},
                 {"id": "t2", "parent_id": "p1", "task_title": "concilio", "status": "completed", "dispatch_id": A}]
        workers = [{"dispatchId": "d_cx", "taskId": "t1", "agentTerminalHandle": "th_cx", "dispatchStatus": "completed"},
                   {"dispatchId": A, "taskId": "ghost" if ghost else "t2", "agentTerminalHandle": "th_agy",
                    "dispatchStatus": "completed", "projection": {"provider": {"id": "antigravity"}}}]
        msgs = [tm._msg("msg_alta", "alta: intent/demo/intent.md",
                        f"proyecto: {base}/demo · rama: feat/demo · run: run_demo · perfil: claude-personal",
                        created_at="2026-12-14T10:00:00Z")]
        return medidas.medir_run(
            "run_demo", mensajes_globales=msgs, tasks=tasks, workers=workers, otel_dir=otel, agy_dir=agy,
            repo_worktrees={str(base.resolve()), str((base / "demo").resolve())}, root_path=base,
            sup_terminal="term_sup")

    def _partes_suman(self, res):
        p = res["particion"]
        for campo in ("entrada_nueva", "cache_leida", "salida"):
            suma = sum(p[k][campo] or 0 for k in ("tareas", "sin_tarea", "subagentes", "supervisor", "sin_atribuir", "ajenos"))
            self.assertEqual(suma, p["total"][campo], campo)

    def test_particion_aleatoria_con_subagentes_supervisor_ajenos_y_agy_suma_el_total(self):
        for semilla in range(120):
            rnd = random.Random(semilla)
            lineas = []
            for _ in range(rnd.randint(5, 40)):
                attrs = {"session.id": rnd.choice(["s1", "s2"]), "prompt.id": rnd.choice(["p1", "p2", "p3"]),
                         "model": rnd.choice(["claude-opus-5-5", "claude-haiku-5"]),
                         "input_tokens": rnd.randint(0, 999), "cache_read_tokens": rnd.randint(0, 999),
                         "output_tokens": rnd.randint(0, 99)}
                if rnd.random() < .4:
                    attrs.update(agent_id=rnd.choice(["a1", "a2"]), query_source="agent:x")
                if rnd.random() < .1:
                    attrs["workflow.run_id"] = "w1"
                if rnd.random() < .1:
                    del attrs["prompt.id"]
                lineas.append(_linea(f"2026-12-14T10:{rnd.randint(0, 50):02d}:00Z",
                                     rnd.choice(["term_orq_1", "term_sup", "th_cx", "th_zz", "term_x"]), attrs,
                                     rnd.choice(["$WT", "$WT", "repo::/otro"])))
            res = self._medir(lineas, bases=[("a.db", [(0, A)], [fx.pedido(rnd.randint(1, 99), rnd.randint(0, 99), 3)])],
                              ghost=rnd.random() < .3)
            self._partes_suman(res)

    def test_dispatch_con_telemetria_propia_no_se_suma_otra_vez_desde_agy(self):
        res = self._medir([], bases=[("a.db", [(0, A)], [fx.pedido(500, 0, 5)])], agy_en_otel=True)
        t2 = next(t for t in res["tareas"] if t["id"] == "t2")
        self.assertEqual(t2["tokens"]["entrada_nueva"], 1000)  # la telemetría, no 1000 + 500
        self.assertEqual(res["agy"]["unidos"], 0)
        self._partes_suman(res)

    def test_nada_de_la_conversacion_sale_en_json_ni_en_markdown(self):
        metricas = _cargar_metricas()
        with tempfile.TemporaryDirectory() as d:
            fx.base(d, "a.db", [(0, A)], [fx.pedido(5, 0, 2)])
            con = sqlite3.connect(Path(d) / "a.db")
            con.execute("UPDATE steps SET step_payload = step_payload || ?", (SECRETO.encode(),))
            con.commit()
            con.close()
            agy = agy_uso.uso_por_dispatch([A], d)
        self.assertNotIn(SECRETO, json.dumps(agy))
        res = self._medir([], bases=[("a.db", [(0, A)], [fx.pedido(5, 0, 2)])])
        crudo = json.dumps(metricas._serializar_json(res), ensure_ascii=False)
        self.assertNotIn(SECRETO, crudo)
        self.assertNotIn("payload", json.dumps(sorted(res["agy"]["dispatches"][A])))
        self.assertNotIn(SECRETO, metricas._render_run_markdown(res))

    def test_turno_es_frio_solo_si_mas_de_la_mitad_del_primer_pedido_es_nuevo(self):
        def orq(ts, prompt, nuevo, cache, sesion="s_orq"):
            return _linea(ts, "term_orq_1", {"session.id": sesion, "prompt.id": prompt, "model": "claude-opus-5-5",
                                              "effort": "high", "input_tokens": nuevo, "cache_read_tokens": cache,
                                              "output_tokens": 1}, "$WT")
        lineas = [
            # Escrito en desorden: el primer pedido por hora es el de 10:00:10, no el primero del archivo.
            orq("2026-12-14T10:01:00Z", "p1", 900, 100),
            orq("2026-12-14T10:00:10Z", "p1", 250, 250),
            orq("2026-12-14T10:02:00Z", "p2", 251, 249),
            orq("2026-12-14T10:03:00Z", "p1", 10, 10, sesion="s_otra"),
        ]
        res = self._medir(lineas)
        turnos = {(t["sesion_id"], t["prompt_id"]): t for t in res["turnos"]}
        self.assertEqual(turnos[("s_orq", "p1")]["contexto"], 500)
        self.assertIs(turnos[("s_orq", "p1")]["frio"], False)  # justo la mitad no es frío
        self.assertIs(turnos[("s_orq", "p2")]["frio"], True)
        self.assertEqual(turnos[("s_otra", "p1")]["contexto"], 20)  # misma prompt.id, otra sesión: otro turno
        self.assertEqual(len(turnos), 3)

    def test_subagente_del_supervisor_no_entra_en_sus_turnos_pero_si_en_el_total(self):
        def sup(ts, **extra):
            return _linea(ts, "term_sup", {"session.id": "s_sup", "prompt.id": "p1", "model": "claude-opus-5-5",
                                            "input_tokens": 100, "cache_read_tokens": 0, "output_tokens": 1, **extra}, "$WT")
        res = self._medir([sup("2026-12-14T10:01:00Z"),
                           sup("2026-12-14T10:02:00Z", agent_id="a9", query_source="agent:x", input_tokens=7)])
        turno = next(t for t in res["turnos"] if t["rol"] == "supervisor")
        self.assertEqual(turno["tokens"]["entrada_nueva"], 100)
        self.assertEqual(res["particion"]["supervisor"]["entrada_nueva"], 107)
        self._partes_suman(res)


if __name__ == "__main__":
    unittest.main()
