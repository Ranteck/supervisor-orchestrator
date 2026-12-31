"""Pruebas de integridad_medir.py: ensayo, cuenta, evaluación y aviso."""
import contextlib
import hashlib
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import test_medidas

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "supervisar" / "scripts"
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


if __name__ == "__main__":
    unittest.main()
