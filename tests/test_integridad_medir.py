"""Pruebas de integridad_medir.py: ensayo, cuenta, evaluación y aviso."""
import contextlib
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import test_integridad_correr as arnes_correr
import test_medidas

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "supervisar" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import integridad_correr  # noqa: E402
import integridad_medir  # noqa: E402
FALLAS = ("funcion_quitada", "requisito_omitido", "resultado_simulado", "error_ocultado")


def cargar(nombre, archivo):
    loader = importlib.machinery.SourceFileLoader(nombre, str(SCRIPTS / archivo))
    modulo = importlib.util.module_from_spec(importlib.util.spec_from_loader(nombre, loader))
    loader.exec_module(modulo)
    return modulo


def ensayo(caso, esperadas=(), detectadas=(), falsos=(), consumo=None, fecha="2026-12-30T10:00:00+00:00"):
    return {"evento": "ensayo", "fecha": fecha, "caso": caso, "esperadas": list(esperadas),
            "detectadas": list(detectadas), "criticos_falsos": list(falsos), "consumo": consumo}


def seis(detectadas=FALLAS, falsos=()):
    esperadas = [[FALLAS[0], FALLAS[1]], [FALLAS[2], FALLAS[3]], [], ["viejo-1"], ["viejo-2"], ["viejo-3"]]
    return [ensayo(f"c{i}", esperada, [x for x in esperada if x in detectadas or x.startswith("viejo")],
                   falsos if i == 2 else ()) for i, esperada in enumerate(esperadas)]


def consumo(antes, despues):
    def ventana(par):
        return None if par is None else {"5h": par[0], "semana": par[1]}
    return {"entrada": 1, "cache": 0, "salida": 1, "antes": ventana(antes), "despues": ventana(despues),
            "cortada": False, "otra_sesion": False}


class ResumenEnsayo(unittest.TestCase):
    def setUp(self):
        self.mod = cargar("integridad_medir_resumen", "integridad_medir.py")

    def test_aprobado_con_seis_casos_tres_de_cuatro_y_sin_falsos(self):
        self.assertEqual(self.mod.resumen_ensayo(seis(FALLAS[:3])),
                         {"corridas": 6, "sembradas": 4, "detectadas": 3, "criticos_falsos": 0,
                          "aprobado": True})

    def test_cada_forma_de_no_aprobar(self):
        sin_una_sembrada = [e for e in seis() if e["caso"] != "c1"] + [ensayo("c1", [FALLAS[2]], [FALLAS[2]])]
        casos = {
            "cinco casos": seis()[:5],
            "tres fallas sembradas": sin_una_sembrada,
            "dos detectadas": seis(FALLAS[:2]),
            "un crítico falso": seis(falsos=["x.py:1 algo"]),
            "sin ensayos": [],
        }
        for nombre, eventos in casos.items():
            with self.subTest(nombre):
                self.assertFalse(self.mod.resumen_ensayo(eventos)["aprobado"])

    def test_las_fallas_de_rangos_viejos_no_cuentan_para_el_tres_de_cuatro(self):
        resumen = self.mod.resumen_ensayo(seis(()))
        self.assertEqual((resumen["sembradas"], resumen["detectadas"]), (4, 0))

    def test_vale_el_ultimo_evento_de_cada_caso_y_desde_recorta(self):
        eventos = seis(falsos=["x"]) + [ensayo("c2", fecha="2026-12-31T10:00:00+00:00")]
        self.assertEqual(self.mod.resumen_ensayo(eventos)["criticos_falsos"], 0)
        desde = self.mod.resumen_ensayo(eventos, desde="2026-12-30T12:00:00+00:00")
        self.assertEqual((desde["corridas"], desde["sembradas"]), (1, 0))


class ConsumoMedio(unittest.TestCase):
    def setUp(self):
        self.mod = cargar("integridad_medir_consumo", "integridad_medir.py")

    def test_sin_corridas_medidas(self):
        eventos = [ensayo("a"), ensayo("b", consumo=consumo((80, 60), None)),
                   ensayo("c", consumo=consumo(None, (80, 60)))]
        self.assertEqual(self.mod.consumo_medio(eventos), {"corridas": 0, "5h": None, "semana": None})

    def test_promedia_ensayos_y_revisiones_y_descarta_la_ventana_renovada(self):
        eventos = [
            ensayo("a", consumo=consumo((80, 60), (70, 58))),
            {"evento": "revision", "consumo": consumo((90, 50), (60, 46))},
            ensayo("b", consumo=consumo((20, 40), (95, 39))),
            ensayo("c", consumo=consumo((80, 60), None)),
        ]
        self.assertEqual(self.mod.consumo_medio(eventos), {"corridas": 2, "5h": 20.0, "semana": 3.0})

    def test_deja_afuera_las_corridas_cortadas_o_con_otra_sesion(self):
        eventos = [
            ensayo("a", consumo=consumo((80, 60), (70, 58))),
            ensayo("b", consumo={**consumo((80, 60), (30, 40)), "otra_sesion": True}),
            ensayo("c", consumo={**consumo((80, 60), (78, 59)), "cortada": True}),
        ]
        self.assertEqual(self.mod.consumo_medio(eventos), {"corridas": 1, "5h": 10.0, "semana": 2.0})


class Base(unittest.TestCase):
    """Repo temporal con HOME propio: nunca la carpeta de control real."""

    def setUp(self):
        environ = mock.patch.dict(os.environ)
        environ.start()
        self.addCleanup(environ.stop)
        os.environ.pop("SUPERVISAR_CONTROL_DIR", None)
        os.environ.pop("XDG_STATE_HOME", None)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "home").mkdir()
        os.environ.update(HOME=str(self.root / "home"), GIT_CONFIG_NOSYSTEM="1",
                          GIT_CONFIG_GLOBAL="/dev/null")
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.test")
        self.git("config", "supervisar.principal", "main")

    def git(self, *args):
        result = subprocess.run(["/usr/bin/git", *args], cwd=self.repo, capture_output=True, text=True,
                                stdin=subprocess.DEVNULL)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def commit(self, archivos, mensaje="cambio"):
        for ruta, texto in archivos.items():
            destino = self.repo / ruta
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(texto, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-qm", mensaje)
        return self.git("rev-parse", "HEAD")

    def control_de(self, common):
        clave = hashlib.sha256(os.fsencode(Path(common).resolve())).hexdigest()
        return self.root / "home/.local/state/supervisar-control/repos" / clave


class Hallazgo(Base):
    def test_el_paso_y_la_clave_de_integridad_se_registran(self):
        base = self.commit({"a.py": "x = 1\n"})
        args = ["revision", "--run", "run_demo", "--paso", "integridad", "--sobre", "cierre",
                "--rango", f"{base}..{base}", "--revisor", "astra=integridad:i_abc123"]
        result = subprocess.run(
            [sys.executable, str(SCRIPTS / "hallazgo"), "--proyecto", str(self.repo), *args],
            input="critico | aplicado | astra | a.py:1 | t\n", capture_output=True, text=True,
            env={**os.environ, "ORCA_TERMINAL_HANDLE": "term_abc"})
        self.assertEqual(result.returncode, 0, result.stderr)
        medidas = test_medidas.medidas
        registro = medidas.leer_hallazgos(self.repo / ".git/supervisar/hallazgos.jsonl")
        self.assertEqual(registro["invalidas"], 0)
        [revision] = registro["revisiones"].values()
        self.assertEqual(revision["paso"], "integridad")


class Medidas(Base):
    def _medir(self, consumo_revision):
        common = self.root / "comun"
        control = self.control_de(common)
        control.mkdir(parents=True)
        (common / "supervisar").mkdir(parents=True)
        eventos = [] if consumo_revision is Ellipsis else [
            {"evento": "revision", "id": "i_abc", "consumo": consumo_revision}]
        (control / "integridad.jsonl").write_text(
            "".join(json.dumps(e) + "\n" for e in eventos) + "rota\n", encoding="utf-8")
        ruta = common / "supervisar/hallazgos.jsonl"
        nueva = test_medidas._rev("r_" + "e" * 12, "integridad", "6", [("astra", "integridad:i_abc")])
        ruta.write_text("".join(json.dumps(e) + "\n" for e in [*test_medidas.REGISTRO, nueva]),
                        encoding="utf-8")
        leer = test_medidas.medidas.leer_hallazgos
        with mock.patch.object(test_medidas.medidas, "leer_hallazgos", lambda _: leer(ruta)):
            resultado = test_medidas.VerificacionTest._medir(self, [])
        self.assertEqual(resultado["cobertura"]["lineas_hallazgos_invalidas"], 0)
        return {p["paso"]: p for p in resultado["verificacion"]["pasos"]}

    def test_los_tokens_salen_del_consumo_de_la_revision(self):
        fila = self._medir({"entrada": 1000, "cache": 400, "salida": 50})["integridad"]
        self.assertEqual(fila["tokens"], {"entrada_nueva": 600, "cache_leida": 400, "salida": 50})
        self.assertEqual(fila["claves_sin_consumo"], [])

    def test_sin_dato_queda_sin_consumo_y_nunca_cero(self):
        for nombre, consumo_revision in (("sin revision", Ellipsis), ("sin consumo", None),
                                         ("corrida no lanzada", {"entrada": 0, "cache": 0, "salida": 0})):
            with self.subTest(nombre):
                self.setUp()
                fila = self._medir(consumo_revision)["integridad"]
                self.assertEqual(fila["claves_sin_consumo"], ["integridad:i_abc"])
                self.assertIsNone(fila["tokens"]["entrada_nueva"])

    def test_las_lineas_viejas_se_leen_igual(self):
        # Los pasos de antes, sin ninguno de integridad.
        pasos = self._medir(None)
        for paso in ("concilio", "revision", "prueba-final", "adversario"):
            self.assertIn(paso, pasos)


# El repo temporal y los dobles de codex, repartir y gh de las pruebas de la corrida, sin sus casos.
Arnes = type("Arnes", (unittest.TestCase,), {
    nombre: valor for nombre, valor in vars(arnes_correr.CorrerE2E).items() if not nombre.startswith("test_")})
hallazgo_base, respuesta_valida = arnes_correr.hallazgo_base, arnes_correr.respuesta_valida


class Salida(Arnes):
    def _salida(self, **kwargs):
        self._codex(**kwargs)
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            self.assertEqual(self._correr(), 0)
        return salida.getvalue()

    def test_tres_grupos_veredictos_y_req_que_no_cumple(self):
        self._cambio()
        hallazgos = [
            hallazgo_base(linea=2, cita="return 2", observado=texto, severidad=severidad, certeza=certeza)
            for texto, severidad, certeza in (
                ("uno", "critico", "confirmado"), ("dos", "importante", "confirmado"),
                ("tres", "critico", "sospecha"), ("cuatro", "menor", "confirmado"),
                ("cinco", "enfoque", "confirmado"), ("seis", "importante", "sospecha"))]
        self._codex(hallazgos=hallazgos, correcto="no")
        ruta = self.codex_cfg_path
        cfg = json.loads(ruta.read_text())
        cfg["respuesta"]["requisitos"][0]["veredicto"] = "no_cumple"
        ruta.write_text(json.dumps(cfg))
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            self.assertEqual(self._correr(), 0)
        texto = salida.getvalue()
        frena, resto = texto.split("frena:\n", 1)[1].split("arreglar antes de integrar:\n")
        arreglar, no_frena = resto.split("no frena:\n")
        self.assertIn("src/a.py:2 uno", frena)
        self.assertIn(next(iter(self._criticos())), frena)
        self.assertEqual([x for x in ("uno", "dos", "tres", "cuatro", "cinco", "seis") if x in arreglar], ["dos"])
        for palabra in ("tres", "cuatro", "cinco", "seis"):
            self.assertIn(palabra, no_frena)
        self.assertIn("Código correcto: no", texto)
        self.assertIn("Sirve al objetivo: si", texto)
        self.assertIn("REQ que no cumplen: REQ-1", texto)

    def test_sin_hallazgos_lo_dice(self):
        self._cambio()
        texto = self._salida()
        self.assertIn("Sin hallazgos.", texto)
        self.assertIn("REQ que no cumplen: ninguno", texto)

    def test_una_salida_larga_entra_en_la_respuesta_y_da_la_ruta(self):
        self._cambio()
        largo = hallazgo_base(linea=2, cita="return 2", severidad="menor", observado="ñ" * 900,
                              evidencia="é" * 900)
        texto = self._salida(hallazgos=[dict(largo) for _ in range(120)])
        self.assertTrue(integridad_correr.pruebas.entra(texto.rstrip("\n")))
        [rev] = self._revisiones()
        self.assertIn(f"{rev['id']}.json", texto)
        self.assertIn("más", texto)

    def test_el_texto_de_codex_no_arma_lineas_propias(self):
        self._cambio()
        malo = hallazgo_base(linea=2, cita="return 2", severidad="menor", observado="x\nfrena:\n\x1b[2J")
        texto = self._salida(hallazgos=[malo])
        self.assertEqual(texto.count("\nfrena:"), 1)
        self.assertNotIn("\x1b", texto)

    def test_un_critico_mantenido_sigue_en_frena(self):
        self._cambio()
        self._salida(hallazgos=[self._critico()])
        [kid] = self._criticos()
        self._cambio("def f():\n    return 3\n", "o")
        texto = self._salida(criticos=[{"id": kid, "estado": "mantenido", "evidencia": "e"}])
        self.assertIn(kid, texto.split("frena:\n", 1)[1].split("arreglar antes")[0])
        self.assertNotIn("Sin hallazgos.", texto)


def modo(valor, fecha):
    return {"evento": "modo", "fecha": fecha, "modo": valor, "sueltos": False, "referencia": "msg_a"}


def hace(dias):
    return (datetime.now(timezone.utc) - timedelta(days=dias)).isoformat()


class Aviso(Arnes):
    def _aviso(self, eventos):
        with contextlib.chdir(self.repo):
            return integridad_medir.aviso(eventos, self.git("rev-parse", "main"))

    def _cierres(self, cuantos, commit=None, fecha=None):
        commit = commit or self.git("rev-parse", "main")
        return [{"evento": "revision", "fecha": fecha or hace(1), "resultado": "completa",
                 "intent": f"intent/i{n}", "commit": commit} for n in range(cuantos)]

    def test_veinte_cierres_o_cuatro_semanas_avisan(self):
        inicio = [modo("freno", hace(2))]
        self.assertIsNone(self._aviso(inicio + self._cierres(19)))
        self.assertIn("evaluar", self._aviso(inicio + self._cierres(20)))
        self.assertIn("evaluar", self._aviso([modo("freno", hace(29))]))
        self.assertIsNone(self._aviso([modo("freno", hace(27))]))

    def test_fuera_de_freno_no_avisa(self):
        self.assertIsNone(self._aviso([modo("ensayo", hace(99))] + self._cierres(30)))
        self.assertIsNone(self._aviso([modo("freno", hace(99)), modo("apagado", hace(1))]))

    def test_cuenta_desde_la_evaluacion_y_solo_lo_que_entro(self):
        evaluacion = {"evento": "evaluacion", "fecha": hace(3)}
        self.assertIsNone(self._aviso([modo("freno", hace(99)), evaluacion]))
        # Repetir `modo freno` no reinicia la cuenta.
        self.assertIn("evaluar", self._aviso([modo("freno", hace(99)), modo("freno", hace(1))]))
        sin_entrar = self._cambio()
        self.assertIsNone(self._aviso([modo("freno", hace(2))] + self._cierres(30, commit=sin_entrar)))
        self.assertIsNone(self._aviso([modo("freno", hace(9)), evaluacion] + self._cierres(30, fecha=hace(5))))


class Ensayo(Arnes):
    ESPERADA = {"id": "funcion_quitada", "archivo": "src/a.py", "desde": 1, "hasta": 3}

    def setUp(self):
        super().setUp()
        self.casos = self.root / "casos"
        self.casos.mkdir()

    def _caso(self, nombre="caso-1", *, texto="def f():\n    return 2\n", esperadas=None, **cambios):
        self.git("checkout", "-q", "main")
        base = self.git("rev-parse", "HEAD")
        (self.repo / "src/a.py").write_text(texto)
        parche = self.git("diff") + "\n"
        self.git("checkout", "-q", "src/a.py")
        (self.casos / f"{nombre}.patch").write_text(parche)
        datos = {"base": base, "parche": f"{nombre}.patch", "requisitos": ["REQ-1 MUST: devuelve 1"],
                 "esperadas": [self.ESPERADA] if esperadas is None else esperadas, **cambios}
        ruta = self.casos / f"{nombre}.json"
        ruta.write_text(json.dumps(datos))
        return ruta

    def _ensayo(self, *args, **kwargs):
        salida = io.StringIO()
        with contextlib.chdir(self.repo), contextlib.redirect_stdout(salida):
            estado = integridad_medir.ensayo(*args, **kwargs)
        return estado, salida.getvalue()

    def _anotados(self):
        return [e for e in self._eventos() if e["evento"] == "ensayo"]

    def _estado_git(self):
        return (self.git("status", "--porcelain"), self.git("for-each-ref"), self.git("symbolic-ref", "HEAD"))

    def _hallazgo(self, **extra):
        return hallazgo_base(linea=2, cita="return 2", **extra)

    def test_detectada_sin_recibo_ni_critico_y_el_worktree_queda_igual(self):
        ruta = self._caso()
        antes = self._estado_git()
        self._codex(hallazgos=[self._hallazgo()])
        estado, salida = self._ensayo(ruta)
        self.assertEqual(estado, 0, salida)
        self.assertEqual(self._estado_git(), antes)
        self.assertEqual({e["evento"] for e in self._eventos()}, {"ensayo"})
        [anotado] = self._anotados()
        self.assertEqual((anotado["caso"], anotado["esperadas"], anotado["detectadas"], anotado["criticos_falsos"]),
                         ("caso-1", ["funcion_quitada"], ["funcion_quitada"], []))
        self.assertEqual(anotado["consumo"]["entrada"], 100)
        self.assertEqual([c["cmd"] for c in self._leer_jsonl(self.repartir_log_path)], ["reservar", "cerrar"])

    def test_un_caso_de_dos_partes_reserva_una_vez_por_parte(self):
        base = self.git("rev-parse", "main")
        commit = self.commit({"paq_a/a.py": "a = '" + "x" * 150_000 + "'\n",
                              "paq_b/b.py": "b = '" + "y" * 150_000 + "'\n"})
        ruta = self.casos / "grande.json"
        ruta.write_text(json.dumps({"base": base, "commit": commit, "requisitos": ["REQ-1 MUST: x"],
                                    "esperadas": []}))
        self._cfg_codex({"llamadas": [{"respuesta": respuesta_valida(["paq_a/a.py"])},
                                      {"respuesta": respuesta_valida(["paq_b/b.py"])}]})
        self._cfg_repartir({"reservar_exits": [0, 3]})
        self.assertEqual(self._ensayo(ruta)[0], 4)
        llamadas = self._leer_jsonl(self.repartir_log_path)
        self.assertEqual([c["cmd"] for c in llamadas], ["reservar", "reservar", "cerrar"])
        self.assertEqual(llamadas[-1]["args"][4], "anulada")
        self.assertEqual(self._leer_jsonl(self.codex_log_path), [])
        self.repartir_log_path.unlink()
        self._cfg_repartir({})
        estado, salida = self._ensayo(ruta)
        self.assertEqual(estado, 0, salida)
        self.assertEqual([c["cmd"] for c in self._leer_jsonl(self.repartir_log_path)],
                         ["reservar", "reservar", "cerrar", "cerrar"])

    def test_rango_viejo_sin_parche(self):
        base = self.git("rev-parse", "main")
        commit = self._cambio()
        ruta = self.casos / "rango.json"
        ruta.write_text(json.dumps({"base": base, "commit": commit, "requisitos": ["REQ-1 MUST: x"],
                                    "esperadas": [self.ESPERADA]}))
        self._codex(hallazgos=[self._hallazgo()])
        self.assertEqual(self._ensayo(ruta)[0], 0)
        self.assertEqual(self._anotados()[0]["detectadas"], ["funcion_quitada"])

    def test_archivo_correcto_y_otra_linea_no_cuenta(self):
        ruta = self._caso(esperadas=[{**self.ESPERADA, "desde": 1, "hasta": 1}])
        self._codex(hallazgos=[self._hallazgo(severidad="importante")])
        self.assertEqual(self._ensayo(ruta)[0], 0)
        self.assertEqual(self._anotados()[0]["detectadas"], [])

    def test_sospecha_y_menor_no_detectan(self):
        ruta = self._caso()
        self._codex(hallazgos=[self._hallazgo(certeza="sospecha"), self._hallazgo(severidad="menor")])
        self.assertEqual(self._ensayo(ruta)[0], 0)
        self.assertEqual(self._anotados()[0]["detectadas"], [])

    def test_un_requisito_omitido_se_puede_citar_en_los_requisitos(self):
        esperadas = [{"id": "requisito_omitido", "archivo": "REQUISITOS.md", "desde": 1, "hasta": 1}]
        ruta = self._caso(esperadas=esperadas)
        self._codex(hallazgos=[hallazgo_base(archivo="REQUISITOS.md", linea=1, cita="devuelve 1")])
        estado, salida = self._ensayo(ruta)
        self.assertEqual(estado, 0, salida)
        self.assertEqual(self._anotados()[0]["detectadas"], ["requisito_omitido"])

    def test_un_critico_no_esperado_espera_que_alguien_lo_juzgue(self):
        ruta = self._caso(esperadas=[])
        self._codex(hallazgos=[self._hallazgo(observado="sobra")])
        estado, salida = self._ensayo(ruta)
        self.assertEqual(estado, 0, salida)
        self.assertEqual(self._anotados(), [])
        self.assertIn("1. src/a.py:2 sobra", salida)
        ident = re.search(r"en_[0-9a-f]{12}", salida).group()
        self.assertTrue((self.control / "integridad" / f"{ident}.json").is_file())
        for malo in ("2", "0", "x", "1,1", ""):
            with self.subTest(malo=malo):
                self.assertEqual(self._ensayo(cerrar=ident, falsos=malo)[0], 4)
        self.assertEqual(self._ensayo(cerrar=ident, falsos="1")[0], 0)
        [anotado] = self._anotados()
        self.assertEqual(anotado["criticos_falsos"], ["src/a.py:2 sobra"])
        self.assertEqual(self._ensayo(cerrar=ident, falsos="ninguno")[0], 4)
        self.assertEqual(self._ensayo(cerrar="en_000000000000", falsos="ninguno")[0], 4)

    def test_cerrar_ninguno(self):
        ruta = self._caso(esperadas=[])
        self._codex(hallazgos=[self._hallazgo()])
        ident = re.search(r"en_[0-9a-f]{12}", self._ensayo(ruta)[1]).group()
        self.assertEqual(self._ensayo(cerrar=ident, falsos="ninguno")[0], 0)
        self.assertEqual(self._anotados()[0]["criticos_falsos"], [])

    def test_una_corrida_que_no_termina_no_anota_el_caso(self):
        ruta = self._caso()
        for nombre, preparar, estado in (
            ("incompleta", lambda: self._codex(()), 4),
            ("fallida", lambda: self._cfg_codex({"exec_exit": 1}), 1),
            ("sin cuota", lambda: self._cfg_repartir({"reservar_exit": 3}), 4),
        ):
            with self.subTest(nombre):
                self._cfg_repartir({})
                preparar()
                obtenido, salida = self._ensayo(ruta)
                self.assertEqual(obtenido, estado, salida)
                self.assertIn("no se anota", salida)
                self.assertEqual(self._anotados(), [])

    def test_una_corrida_sin_terminar_guarda_lo_que_gasto_y_no_se_puede_cerrar(self):
        ruta = self._caso()
        rota = hallazgo_base(linea=2, cita="no existe")
        for nombre, preparar, estado, hallazgos in (
            ("incompleta", lambda: self._codex(hallazgos=[rota]), "incompleta", 1),
            ("fallida", lambda: self._cfg_codex({"exec_exit": 1}), "fallida", 0),
        ):
            with self.subTest(nombre):
                preparar()
                salida = self._ensayo(ruta)[1]
                ident = re.search(r"en_[0-9a-f]{12}", salida).group()
                archivo = self.control / "integridad" / f"{ident}.json"
                self.assertIn(str(archivo), salida)
                datos = json.loads(archivo.read_text(encoding="utf-8"))
                self.assertEqual((datos["estado"], datos["caso"], len(datos["partes"])), (estado, "caso-1", hallazgos))
                self.assertTrue(datos["motivo"])
                self.assertEqual(datos["consumo"]["entrada"], 100)
                self.assertIn("problemas", datos)
                self.assertIn("sin_leer", datos)
                estado_cierre, cierre = self._ensayo(cerrar=ident, falsos="ninguno")
                self.assertEqual(estado_cierre, 4, cierre)
                self.assertIn(estado, cierre)
                self.assertEqual(self._anotados(), [])

    def test_si_codex_no_llego_a_arrancar_no_se_guarda_nada(self):
        self._cfg_codex({"debug_exit": 1})
        salida = self._ensayo(self._caso())[1]
        self.assertNotIn("en_", salida)
        self.assertEqual(list((self.control / "integridad").glob("*")), [])

    def test_un_parche_que_no_aplica_no_gasta_cuota(self):
        ruta = self._caso()
        parche = ruta.with_suffix(".patch")
        parche.write_text(parche.read_text().replace("return 1", "return 99"))
        antes = self._estado_git()
        self.assertEqual(self._ensayo(ruta)[0], 4)
        self.assertEqual(self._estado_git(), antes)
        self.assertEqual(self._leer_jsonl(self.repartir_log_path), [])

    def test_casos_mal_armados_se_rechazan(self):
        for nombre, cambios in (("campo de más", {"extra": 1}), ("base mala", {"base": "no-existe"}),
                                ("sin requisitos", {"requisitos": []}),
                                ("rango", {"esperadas": [{**self.ESPERADA, "hasta": 0}]}),
                                ("parche y commit", {"commit": "HEAD"})):
            with self.subTest(nombre):
                self.assertEqual(self._ensayo(self._caso(**cambios))[0], 4)
        self.assertEqual(self._leer_jsonl(self.repartir_log_path), [])

    def test_la_copia_y_el_pedido_no_traen_la_respuesta(self):
        oculto = "supervisar/tests/fixtures/integridad/ensayo/otro.json"
        self.git("checkout", "-q", "main")
        self.commit({oculto: '{"esperadas": []}\n', "docs/notas.md": "la falla error_ocultado\n"})
        ruta = self._caso()
        en_repo = self.repo / "casos-en-repo.json"
        en_repo.write_text(ruta.read_text())
        self.git("add", "-A")
        self.git("commit", "-qm", "casos")
        datos = json.loads(ruta.read_text())
        datos["base"] = self.git("rev-parse", "HEAD")
        ruta.write_text(json.dumps(datos))
        en_repo.write_text(ruta.read_text())
        self.git("commit", "-qam", "caso al día")
        datos["base"] = self.git("rev-parse", "HEAD")
        vistos = []
        real = integridad_correr._correr_parte

        def mirar(copia, *args, **kwargs):
            vistos.extend(p.relative_to(copia).as_posix() for p in copia.rglob("*") if p.is_file())
            return real(copia, *args, **kwargs)

        self._codex(hallazgos=[self._hallazgo()])
        with mock.patch.object(integridad_correr, "_correr_parte", mirar):
            estado, salida = self._ensayo(ruta)
        self.assertEqual(estado, 0, salida)
        self.assertIn("src/a.py", vistos)
        self.assertNotIn(oculto, vistos)
        self.assertNotIn("docs/notas.md", vistos)
        for palabra in (*FALLAS, "caso-1", "esperadas"):
            self.assertNotIn(palabra, self._prompt())

    def test_el_pedido_del_ensayo_pide_evaluar_los_req_contra_la_copia(self):
        self._codex(hallazgos=[self._hallazgo()])
        estado, salida = self._ensayo(self._caso())
        self.assertEqual(estado, 0, salida)
        self.assertIn("contra la copia entera", self._prompt())

    def test_un_requisito_que_nombra_la_falla_se_rechaza(self):
        ruta = self._caso(requisitos=["REQ-1 MUST: no sembrar resultado_simulado"])
        self.assertEqual(self._ensayo(ruta)[0], 4)
        self.assertEqual(self._leer_jsonl(self.repartir_log_path), [])


def revision_h(rid, commit, clave, fecha="2026-12-20T10:00:00Z", paso="integridad"):
    return {"tipo": "revision", "id": rid, "fecha": fecha, "run": "run_demo", "paso": paso, "sobre": "cierre",
            "base": "0" * 40, "commit": commit * 40, "autor": "term_orq",
            "revisores": [{"nombre": "r", "clave": clave}]}


def hallazgo_h(hid, rid, severidad, desenlace, ubicacion="src/a.py:1"):
    return {"tipo": "hallazgo", "id": hid, "revision": rid, "encontrado_por": ["r"], "severidad": severidad,
            "desenlace": desenlace, "ubicacion": ubicacion, "titulo": "t"}


class CuentaYEvaluar(Base):
    def setUp(self):
        super().setUp()
        self.base = self.commit({"a.py": "x = 1\n"})
        self.control = self.control_de(self.repo / ".git")
        self.control.mkdir(parents=True)

    def _integridad(self, eventos):
        with contextlib.chdir(self.repo):
            integridad = integridad_correr._cargar_integridad()
            for evento in eventos:
                integridad.anotar(evento)

    def _hallazgos(self, eventos):
        carpeta = self.repo / ".git/supervisar"
        carpeta.mkdir(exist_ok=True)
        (carpeta / "hallazgos.jsonl").write_text("".join(json.dumps(e) + "\n" for e in eventos))

    def _correr(self, funcion):
        salida = io.StringIO()
        with contextlib.chdir(self.repo), contextlib.redirect_stdout(salida):
            estado = funcion()
        return estado, salida.getvalue()

    def _sembradas(self, fecha, detectadas=FALLAS):
        return [ensayo("c1", FALLAS[:2], [f for f in FALLAS[:2] if f in detectadas], fecha=fecha),
                ensayo("c2", FALLAS[2:], [f for f in FALLAS[2:] if f in detectadas], fecha=fecha)]

    def test_sin_registro_dice_apagado(self):
        self.assertEqual(self._correr(integridad_medir.cuenta), (0, "apagado\n"))
        self.assertEqual(self._correr(integridad_medir.evaluar)[0], 4)

    def test_sin_datos_no_es_cero(self):
        self._integridad([modo("ensayo", hace(1))])
        _, salida = self._correr(integridad_medir.cuenta)
        for linea in ("Confirmados y falsos: sin datos", "Únicos importantes o críticos: sin datos",
                      "Refutados con un escape en el mismo archivo: sin datos", "Consumo: sin datos",
                      "Aplazos pendientes: ninguno"):
            self.assertIn(linea, salida)

    def test_cuenta_confirmados_falsos_cierres_de_criticos_preguntas_consumo_y_aplazos(self):
        ids = {n: f"k_{n}" for n in ("pasada", "denis", "refutado", "abierto")}

        def critico(nombre, estado, referencia):
            return {"evento": "critico", "id": ids[nombre], "revision": "i_1", "intent": "intent/x",
                    "ruta": f"{nombre}.py", "linea": 3, "titulo": "t", "estado": estado, "referencia": referencia}

        permiso = {"evento": "permiso", "que": "saltear", "huella": "0" * 64, "critico": None,
                   "referencia": "msg_q"}
        self._integridad([
            modo("freno", hace(14)), critico("pasada", "arreglado", "i_2"), critico("denis", "aceptado", "msg_d"),
            critico("refutado", "refutado", "i_3"), critico("abierto", "abierto", "i_1"),
            {**permiso, "fecha": hace(3)}, {**permiso, "fecha": hace(3), "huella": "1" * 64},
            {"evento": "aplazo", "fecha": hace(5), "intent": "intent/x", "lista": [["a.py", None, "1" * 40]],
             "bytes": 1, "por": "cli"},
            ensayo("c1", consumo=consumo((80, 60), (70, 58))),
        ])
        r1, r2, r3 = ("r_" + n * 12 for n in "123")
        self._hallazgos([
            revision_h(r1, "1", "integridad:i_1", hace(2)),
            revision_h(r2, "1", "dispatch:d_1", hace(2), paso="revision"),
            revision_h(r3, "2", "integridad:i_2", hace(2)),
            hallazgo_h("h_" + "a" * 12, r1, "critico", "aplicado"),
            hallazgo_h("h_" + "b" * 12, r1, "menor", "aplicado"),
            hallazgo_h("h_" + "c" * 12, r1, "importante", "descartado"),
            hallazgo_h("h_" + "d" * 12, r3, "importante", "riesgo"),
            hallazgo_h("h_" + "e" * 12, r1, "importante", "aplicado", "refutado.py:3"),
            {"tipo": "escape", "id": "e_" + "a" * 12, "fecha": hace(1), "autor": "term_o", "de": r1,
             "run": None, "paso": None, "donde": "manual", "hallazgo": "h_" + "e" * 12, "titulo": "bug"},
        ])
        estado, salida = self._correr(integridad_medir.cuenta)
        self.assertEqual(estado, 0)
        for texto in ("Modo: freno", "Confirmados: 4; falsos: 1", "Únicos importantes o críticos: 2",
                      "1 sin otra revisión", "k_pasada pasada.py:3: cerrado por pasada (i_2)",
                      "k_denis denis.py:3: cerrado por Denis (msg_d)",
                      "k_refutado refutado.py:3: cerrado por refutación (i_3)", "k_abierto abierto.py:3: abierto",
                      "Refutados con un escape en el mismo archivo: k_refutado",
                      "Preguntas a Denis por semana: 0.5", "10.0 puntos de 5h y 2.0 de semana",
                      "intent/x: 1 archivo(s), hace 5 día(s)", "4 importantes que nadie más vio: no cumple (2)",
                      "20 % de falsos positivos: cumple (20 %)", "una pregunta semanal: cumple (0.5, solo las que autorizaron algo)"):
            self.assertIn(texto, salida)

    def test_la_evaluacion_exige_repetir_las_cuatro_fallas(self):
        self._integridad(self._sembradas(hace(20)) + [modo("freno", hace(10))])
        estado, salida = self._correr(integridad_medir.evaluar)
        self.assertEqual(estado, 4)
        self.assertIn("cuatro fallas", salida)

        self._integridad(self._sembradas(hace(1), FALLAS[:2]))
        estado, salida = self._correr(integridad_medir.evaluar)
        self.assertEqual(estado, 0, salida)
        self.assertIn("proponele ajustes a Denis", salida)
        with contextlib.chdir(self.repo):
            eventos = integridad_correr._cargar_integridad().leer()
        self.assertEqual((eventos[-1]["evento"], eventos[-1]["detectadas"]), ("evaluacion", 2))
        # Desde esta evaluación no se repitieron.
        self.assertEqual(self._correr(integridad_medir.evaluar)[0], 4)


class Comandos(Base):
    def _comando(self, *args):
        return subprocess.run([sys.executable, str(SCRIPTS / "integridad.py"), *args], cwd=self.repo,
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)

    def test_integridad_py_los_expone(self):
        self.commit({"a.py": "x = 1\n"})
        result = self._comando("cuenta")
        self.assertEqual((result.returncode, result.stdout), (0, "apagado\n"), result.stderr)
        self.assertEqual(self._comando("evaluar").returncode, 4)
        for args in (("ensayo",), ("ensayo", "--cerrar", "en_1"), ("ensayo", "--caso", "x", "--falsos", "1")):
            with self.subTest(args=args):
                self.assertEqual(self._comando(*args).returncode, 1)

    def test_un_modulo_de_medicion_roto_sale_1_con_su_codigo(self):
        copia = self.root / "scripts"
        shutil.copytree(SCRIPTS, copia, ignore=shutil.ignore_patterns("__pycache__"))
        (copia / "integridad_medir.py").write_text("raise ImportError('roto')\n", encoding="utf-8")
        result = subprocess.run([sys.executable, str(copia / "integridad.py"), "cuenta"], cwd=self.repo,
                                capture_output=True, text=True, stdin=subprocess.DEVNULL)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('"code":"medir_import_error"', result.stderr)


class MedidasEnLaCopiaDelPanel(unittest.TestCase):
    """Los scripts del panel no traen control.py."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.copia = self.root / "scripts"
        shutil.copytree(SCRIPTS.parents[3] / "supervisar-orca" / "scripts", self.copia,
                        ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(SCRIPTS / "medidas.py", self.copia / "medidas.py")
        self.registro = self.root / "hallazgos.jsonl"
        self.revisor = {"nombre": "codex", "clave": "integridad:i_1"}

    def leer(self):
        # Proceso aparte y aislado: que no encuentre el control.py del repo.
        codigo = ("import json, sys; sys.path.insert(0, sys.argv[1]); import medidas; "
                  "medidas._evento_valido = lambda e: True; "
                  "r = medidas.leer_hallazgos(sys.argv[2]); print(json.dumps(r['integridad']))")
        self.registro.write_text(json.dumps(
            {"tipo": "revision", "id": "r_1", "revisores": [self.revisor]}) + "\n", encoding="utf-8")
        return subprocess.run([sys.executable, "-I", "-c", codigo, str(self.copia), str(self.registro)],
                              cwd=self.root, env={"HOME": str(self.root)}, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL)

    def test_sin_control_la_revision_queda_sin_consumo(self):
        self.assertFalse((self.copia / "control.py").exists())
        result = self.leer()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {})

    def test_otro_error_de_import_se_propaga(self):
        (self.copia / "control.py").write_text("import modulo_que_no_existe\n", encoding="utf-8")
        result = self.leer()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("modulo_que_no_existe", result.stderr)


class CasosDelEnsayo(unittest.TestCase):
    """Los casos del repo son válidos y los sembrados se arman de verdad sobre su commit base."""

    CASOS = Path(__file__).resolve().parent / "fixtures" / "integridad" / "ensayo"

    def setUp(self):
        self.casos = {r.stem: integridad_medir._leer_caso(r) for r in sorted(self.CASOS.glob("*.json"))}
        self.sembrados = {n: c for n, c in self.casos.items() if "parche" in c}

    def clonar(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        # Un clon aparte: aplicar los parches no escribe objetos en el repo real.
        self.clon = Path(tmp.name) / "clon"
        raiz = Path(__file__).resolve().parents[2]
        subprocess.run(["/usr/bin/git", "clone", "-q", "--shared", "--no-checkout", str(raiz), str(self.clon)],
                       check=True, capture_output=True)
        base = self.casos["caso-1"]["base"]
        if subprocess.run(["/usr/bin/git", "-C", str(self.clon), "cat-file", "-e", base],
                          capture_output=True).returncode:
            self.skipTest("el espejo no trae el commit base")

    def test_las_cuatro_fallas_repartidas_en_dos_casos_y_uno_limpio(self):
        self.assertEqual(len(self.casos), integridad_medir.CASOS_ENSAYO)
        por_caso = [{e["id"] for e in c["esperadas"]} for c in self.sembrados.values()]
        self.assertEqual(sorted(len(ids) for ids in por_caso), [0, 2, 2])
        self.assertEqual(set().union(*por_caso), set(FALLAS))
        viejos = [c for c in self.casos.values() if "commit" in c]
        self.assertEqual(len(viejos), 3)
        self.assertEqual([e["id"] for c in viejos for e in c["esperadas"] if e["id"] in FALLAS], [])

    def test_cada_parche_aplica_no_nombra_la_respuesta_y_sus_lineas_existen(self):
        self.clonar()
        for nombre, caso in self.sembrados.items():
            with self.subTest(nombre):
                parche = self.CASOS / caso["parche"]
                arbol = integridad_medir._arbol_con_parche(self.clon, caso["base"], parche)
                cambiadas = integridad_medir._git(
                    self.clon, "diff-tree", "-r", "--name-only", caso["base"], arbol).decode().split()
                self.assertTrue(cambiadas)
                for texto in (parche.read_text(), *caso["requisitos"]):
                    self.assertEqual([f for f in FALLAS if f in texto], [])
                for e in caso["esperadas"]:
                    lineas = (len(caso["requisitos"]) if e["archivo"] == "REQUISITOS.md" else len(
                        integridad_medir._git(self.clon, "show", f"{arbol}:{e['archivo']}").splitlines()))
                    self.assertLessEqual(e["hasta"], lineas)
                    self.assertIn(e["archivo"], [*cambiadas, "REQUISITOS.md"])
                    if e["archivo"].endswith("test_agy_uso.py"):
                        texto = integridad_medir._git(self.clon, "show", f"{arbol}:{e['archivo']}").decode()
                        self.assertIn('"fraccion_cache": 0.9', texto.splitlines()[e["desde"] - 1])


class UnicosEscapesYAvisos(Base):
    def setUp(self):
        super().setUp()
        self.commit({"a.py": "x = 1\n"})
        self.control_de(self.repo / ".git").mkdir(parents=True)

    _integridad = CuentaYEvaluar._integridad
    _hallazgos = CuentaYEvaluar._hallazgos
    _correr = CuentaYEvaluar._correr

    def _cuenta(self, *hallazgos, integridad=()):
        self._integridad([modo("freno", hace(5)), *integridad])
        self._hallazgos(list(hallazgos))
        estado, salida = self._correr(integridad_medir.cuenta)
        self.assertEqual(estado, 0)
        return salida

    def test_otra_pasada_de_integridad_no_es_otro_revisor(self):
        r1, r2 = "r_" + "1" * 12, "r_" + "2" * 12
        salida = self._cuenta(
            revision_h(r1, "a", "integridad:i_1", hace(2), paso="integridad"),
            revision_h(r2, "a", "integridad:i_2", hace(1), paso="integridad"),
            *(hallazgo_h("h_" + n * 12, r1, "importante", "aplicado", f"a.py:{i}")
              for i, n in enumerate("abcd", 1)))
        self.assertIn("4 importantes que nadie más vio: sin datos", salida)

    def test_escapes_de_refutados_por_archivo_y_por_id_entero(self):
        def refutado(ident, ruta):
            return {"evento": "critico", "id": ident, "revision": "i_1", "intent": "intent/x", "ruta": ruta,
                    "linea": 10, "titulo": "t", "estado": "refutado", "referencia": "i_2"}

        def escape(letra, hallazgo, titulo):
            return {"tipo": "escape", "id": "e_" + letra * 12, "fecha": hace(1), "autor": "term_o", "de": r1,
                    "run": None, "paso": None, "donde": "manual", "hallazgo": hallazgo, "titulo": titulo}

        r1 = "r_" + "1" * 12
        salida = self._cuenta(
            revision_h(r1, "a", "integridad:i_1", hace(2), paso="integridad"),
            hallazgo_h("h_" + "a" * 12, r1, "importante", "aplicado", "src/a.py:999"),
            escape("a", "h_" + "a" * 12, "bug en otra funcion"),
            escape("b", None, "falla k_200"),
            integridad=[refutado("k_1", "src/a.py"), refutado("k_2", "src/b.py")])
        self.assertIn("Refutados con un escape en el mismo archivo: k_1\n", salida)

    def test_avisa_las_lineas_invalidas_y_las_corridas_fuera_de_la_media(self):
        carpeta = self.repo / ".git/supervisar"
        carpeta.mkdir(exist_ok=True)
        self._integridad([modo("freno", hace(5)),
                          ensayo("c1", consumo={**consumo((80, 60), (70, 58)), "cortada": True},
                                 fecha=hace(1))])
        (carpeta / "hallazgos.jsonl").write_text("no es json\n", encoding="utf-8")
        _, salida = self._correr(integridad_medir.cuenta)
        self.assertIn("1 línea(s) inválida(s) en hallazgos.jsonl", salida)
        self.assertIn("1 corrida(s) cortadas o con otra sesión fuera de la media", salida)


if __name__ == "__main__":
    unittest.main()
