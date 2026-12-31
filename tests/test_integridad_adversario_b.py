"""Pruebas adversarias de enganche en freno, servicio y medición (pasos 4 y 5)."""
import contextlib
from datetime import datetime, timedelta, timezone
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "supervisar" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import genai  # noqa: E402
import integridad  # noqa: E402
import integridad_medir as medir  # noqa: E402
import medidas  # noqa: E402
import test_freno  # noqa: E402
import test_integridad_medir as tim  # noqa: E402

FALLAS = medir.FALLAS


def hace(dias):
    return (datetime.now(timezone.utc) - timedelta(days=dias)).isoformat()


def modo(valor, fecha):
    return {"evento": "modo", "fecha": fecha, "modo": valor, "sueltos": True, "referencia": "msg_a"}


class FrenoYServicio(unittest.TestCase):
    def setUp(self):
        self.c = test_freno.FrenoTests("run")
        self.c.setUp()
        self.addCleanup(self.c.doCleanups)
        self.c.freno(self.c.repo, "instalar")
        self.registro = self.c.control / "integridad.jsonl"
        self.base = self.c.git(self.c.repo, "rev-parse", "main").stdout.strip()
        self.head = self.c.commit(self.c.wt, "skills/demo", "cambio")

    def test_gh_wrapper_con_registro_corrupto_devuelve_reporte_sin_traceback(self):
        """En scripts/gh, Failed de supervisar_freno escapa gh_main y tira traceback."""
        self.registro.write_text("linea corrupta\n", encoding="utf-8")
        self.c.env["FAKE_PR"] = json.dumps({
            "number": 42, "baseRefOid": self.base, "headRefOid": self.head,
            "baseRefName": "main", "headRefName": "remota",
        })
        gh_scripts = self.c.fake_gh()
        res = subprocess.run(
            [sys.executable, str(gh_scripts / "gh"), "pr", "merge", "42", "--merge"],
            cwd=self.c.repo, env=dict(os.environ, **self.c.env),
            capture_output=True, text=True, stdin=subprocess.DEVNULL,
        )
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertNotIn(
            "Traceback",
            res.stderr,
            "Se esperaba un reporte estructurado de freno (registro_ilegible), no un traceback sin atrapar.",
        )
        evento = json.loads(res.stderr.strip().splitlines()[-1])
        self.assertEqual(evento["code"], "registro_ilegible")

    def test_integrar_en_ensayo_no_duplica_sin_revision(self):
        """freno integrar llama check_integrity antes del merge y otra vez en reference-transaction."""
        self.registro.write_text(json.dumps(modo("ensayo", hace(1))) + "\n", encoding="utf-8")
        self.c.approve(self.c.wt)
        res, _ = self.c.servir("integrar", "feature")
        self.assertEqual(res.returncode, 0, res.stderr)
        eventos = [json.loads(linea) for linea in self.registro.read_text().splitlines() if linea.strip()]
        sin_revision = [e for e in eventos if e["evento"] == "sin_revision"]
        self.assertEqual(
            len(sin_revision),
            1,
            f"Se esperaba 1 evento sin_revision por integración en ensayo; se anotaron {len(sin_revision)}.",
        )


class UnidadYEstado(tim.Arnes):
    def setUp(self):
        super().setUp()
        self._cambio()
        self._codex()
        self.estado_file = self.root / "estado"
        self.orden_file = self.root / "orden"
        (self.bin_dir / "systemctl").write_text(
            f'#!/bin/sh\ncat "{self.estado_file}" 2>/dev/null || echo inactive\n', encoding="utf-8")
        (self.bin_dir / "systemctl").chmod(0o755)
        (self.bin_dir / "systemd-run").write_text(
            f'#!/bin/sh\nprintf "%s\\n" "$@" > "{self.orden_file}"\necho active > "{self.estado_file}"\n',
            encoding="utf-8")
        (self.bin_dir / "systemd-run").chmod(0o755)
        self.enterContext(contextlib.chdir(self.repo))

    def test_estado_compara_fechas_como_instantes_no_como_texto(self):
        """Un offset negativo posterior al inicio se lee como anterior con comparación lexicográfica."""
        commit = self.git("rev-parse", "rama")
        unidad = integridad._unidad("rama")
        marca = self.control / (unidad + ".inicio")
        marca.parent.mkdir(parents=True, exist_ok=True)
        marca.write_text(f"{commit} 2026-12-31T00:00:00+00:00", encoding="utf-8")
        self.integridad.anotar({
            "evento": "revision",
            "fecha": "2026-12-30T23:59:00-03:00",  # 2026-12-31T02:59:00+00:00, casi 3 h después
            "id": "i_tztest1",
            "intent": None,
            "base": self.git("rev-parse", "main"),
            "commit": commit,
            "lista": [["src/a.py", None, self.git("rev-parse", f"{commit}:src/a.py")]],
            "requisitos": "0" * 64,
            "pasada": 1,
            "partes": 1,
            "resultado": "completa",
            "motivo": "ok",
            "consumo": None,
        })
        salida = integridad._estado("rama")
        self.assertIn(
            "Terminó i_tztest1",
            salida,
            f"Se esperaba reconocer i_tztest1 como posterior al inicio (UTC); salida: {salida!r}",
        )

    def test_estado_no_reporta_sin_resultado_cuando_ya_estaba_revisada(self):
        """Si la unidad sale 0 por ya_revisado, estado dice falsamente 'terminó sin resultado nuevo'."""
        self.assertEqual(self._correr(), 0)
        rev_id = self._revisiones()[-1]["id"]
        integridad.servir(json.dumps({"accion": "correr", "rama": "rama"}))
        args = self.orden_file.read_text().splitlines()
        proc = subprocess.run(args[args.index("--") + 1:], capture_output=True, text=True, cwd=self.repo)
        self.estado_file.unlink()
        self.assertEqual(proc.returncode, 0, proc.stderr)
        salida = integridad.servir(json.dumps({"accion": "estado", "rama": "rama"}))
        self.assertNotIn(
            "sin resultado nuevo",
            salida,
            f"La unidad salió 0 porque ya estaba revisada en {rev_id}, pero estado dijo: {salida!r}",
        )


class ResumenYConsumo(unittest.TestCase):
    def test_resumen_ensayo_no_cruza_detectadas_entre_casos(self):
        """detectadas se filtra contra sembradas global y no contra esperadas de cada caso."""
        evs = [
            {"evento": "ensayo", "fecha": "2026-12-30T10:00:00+00:00", "caso": "c1",
             "esperadas": [FALLAS[0]], "detectadas": [FALLAS[1]], "criticos_falsos": [], "consumo": None},
            {"evento": "ensayo", "fecha": "2026-12-30T10:00:00+00:00", "caso": "c2",
             "esperadas": [FALLAS[1]], "detectadas": [FALLAS[2]], "criticos_falsos": [], "consumo": None},
            {"evento": "ensayo", "fecha": "2026-12-30T10:00:00+00:00", "caso": "c3",
             "esperadas": [FALLAS[2]], "detectadas": [FALLAS[0]], "criticos_falsos": [], "consumo": None},
            {"evento": "ensayo", "fecha": "2026-12-30T10:00:00+00:00", "caso": "c4",
             "esperadas": [FALLAS[3]], "detectadas": [], "criticos_falsos": [], "consumo": None},
            {"evento": "ensayo", "fecha": "2026-12-30T10:00:00+00:00", "caso": "c5",
             "esperadas": [], "detectadas": [], "criticos_falsos": [], "consumo": None},
            {"evento": "ensayo", "fecha": "2026-12-30T10:00:00+00:00", "caso": "c6",
             "esperadas": [], "detectadas": [], "criticos_falsos": [], "consumo": None},
        ]
        resumen = medir.resumen_ensayo(evs)
        self.assertEqual(
            resumen["detectadas"],
            0,
            f"Ningún caso detectó su propia falla esperada; se esperaba detectadas=0 y aprobado=False, dio {resumen}.",
        )
        self.assertFalse(resumen["aprobado"])

    def test_fecha_solo_dia_no_rompe_aviso_ni_resumen(self):
        """integridad._evento_valido acepta fechas YYYY-MM-DD, pero medir falla al restar/comparar con UTC."""
        ev_modo = modo("freno", "2026-01-01")
        ev_ensayo = {"evento": "ensayo", "fecha": "2026-12-30", "caso": "c1",
                     "esperadas": [], "detectadas": [], "criticos_falsos": [], "consumo": None}
        # Confirma que el esquema de integridad las acepta.
        self.assertTrue(integridad._evento_valido(ev_modo))
        self.assertTrue(integridad._evento_valido(ev_ensayo))
        resumen = medir.resumen_ensayo([ev_ensayo], desde="2026-12-29T00:00:00+00:00")
        self.assertEqual(resumen["corridas"], 1)
        texto = medir.aviso([ev_modo], "HEAD")
        self.assertIsNotNone(texto)
        self.assertIn("evaluar", texto)

    def test_consumo_medio_descarta_corridas_cortadas_o_con_otra_sesion(self):
        """consumo_medio promedia corridas marcadas con otra_sesion=True o cortada=True."""
        def item(antes, despues, *, cortada=False, otra_sesion=False):
            return {"evento": "ensayo", "consumo": {
                "entrada": 100, "cache": 0, "salida": 10,
                "antes": {"5h": antes[0], "semana": antes[1]},
                "despues": {"5h": despues[0], "semana": despues[1]},
                "cortada": cortada, "otra_sesion": otra_sesion,
            }}

        evs = [
            item((80, 60), (70, 58)),
            item((80, 60), (30, 40), otra_sesion=True),
            item((80, 60), (78, 59), cortada=True),
        ]
        resultado = medir.consumo_medio(evs)
        self.assertEqual(
            resultado,
            {"corridas": 1, "5h": 10.0, "semana": 2.0},
            f"Se esperaba excluir corridas con otra_sesion o cortada; dio {resultado}.",
        )


class CuentaYMedidas(tim.Base):
    def setUp(self):
        super().setUp()
        self.base = self.commit({"a.py": "x = 1\n"})
        self.control = self.control_de(self.repo / ".git")
        self.control.mkdir(parents=True)

    def _integridad(self, eventos):
        with contextlib.chdir(self.repo):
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

    def test_unicos_no_cuenta_segunda_pasada_de_integridad_como_otro_revisor(self):
        """Dos revisiones de integridad sobre el mismo commit se cuentan como comparación válida."""
        self._integridad([modo("freno", hace(5))])
        r1, r2 = "r_" + "1" * 12, "r_" + "2" * 12
        self._hallazgos([
            tim.revision_h(r1, "a", "integridad:i_1", hace(2), paso="integridad"),
            tim.revision_h(r2, "a", "integridad:i_2", hace(1), paso="integridad"),
            tim.hallazgo_h("h_" + "a" * 12, r1, "importante", "aplicado", "a.py:1"),
            tim.hallazgo_h("h_" + "b" * 12, r1, "importante", "aplicado", "a.py:2"),
            tim.hallazgo_h("h_" + "c" * 12, r1, "importante", "aplicado", "a.py:3"),
            tim.hallazgo_h("h_" + "d" * 12, r1, "importante", "aplicado", "a.py:4"),
        ])
        rc, salida = self._correr(medir.cuenta)
        self.assertEqual(rc, 0)
        self.assertNotIn(
            "4 importantes que nadie más vio: cumple",
            salida,
            f"Sin ningún otro revisor distinto de integridad no debe cumplir el umbral de únicos:\n{salida}",
        )

    def test_unicos_sin_ninguna_comparacion_reporta_sin_datos(self):
        """Si todos los hallazgos graves carecen de otro revisor, el umbral debe ser sin datos, no no cumple (0)."""
        self._integridad([modo("freno", hace(5))])
        r1 = "r_" + "1" * 12
        self._hallazgos([
            tim.revision_h(r1, "a", "integridad:i_1", hace(2), paso="integridad"),
            tim.hallazgo_h("h_" + "a" * 12, r1, "critico", "aplicado", "a.py:1"),
        ])
        rc, salida = self._correr(medir.cuenta)
        self.assertEqual(rc, 0)
        self.assertIn(
            "4 importantes que nadie más vio: sin datos",
            salida,
            f"Con todos los hallazgos sin otra revisión con qué comparar no debe dar no cumple (0):\n{salida}",
        )

    def test_escapo_no_culpa_critico_por_otra_linea_ni_subcadena_de_id(self):
        """escapo() culpa cualquier refutado en la misma ruta o cuyo id sea subcadena del título."""
        self._integridad([
            modo("freno", hace(5)),
            {"evento": "critico", "id": "k_1", "revision": "i_1", "intent": "intent/x",
             "ruta": "src/a.py", "linea": 10, "titulo": "t", "estado": "refutado", "referencia": "i_2"},
            {"evento": "critico", "id": "k_2", "revision": "i_1", "intent": "intent/x",
             "ruta": "src/b.py", "linea": 5, "titulo": "t", "estado": "refutado", "referencia": "i_2"},
        ])
        r1 = "r_" + "1" * 12
        self._hallazgos([
            tim.revision_h(r1, "a", "integridad:i_1", hace(2), paso="integridad"),
            tim.hallazgo_h("h_" + "a" * 12, r1, "importante", "aplicado", "src/a.py:999"),
            {"tipo": "escape", "id": "e_" + "a" * 12, "fecha": hace(1), "autor": "term_o", "de": r1,
             "run": None, "paso": None, "donde": "manual", "hallazgo": "h_" + "a" * 12,
             "titulo": "bug en otra funcion"},
            {"tipo": "escape", "id": "e_" + "b" * 12, "fecha": hace(1), "autor": "term_o", "de": r1,
             "run": None, "paso": None, "donde": "manual", "hallazgo": None, "titulo": "falla k_200"},
        ])
        rc, salida = self._correr(medir.cuenta)
        self.assertEqual(rc, 0)
        self.assertIn(
            "Refutados que después fueron escape: ninguno",
            salida,
            f"No debe atribuir escapes de otra línea o de k_200 a k_1/k_2:\n{salida}",
        )

    def test_cuenta_avisa_si_hallazgos_tiene_lineas_invalidas(self):
        """cuenta() descarta silenciosamente registro['invalidas'] de hallazgos.jsonl."""
        self._integridad([modo("freno", hace(5))])
        carpeta = self.repo / ".git/supervisar"
        carpeta.mkdir(exist_ok=True)
        r1 = "r_" + "1" * 12
        (carpeta / "hallazgos.jsonl").write_text(
            json.dumps(tim.revision_h(r1, "a", "integridad:i_1", hace(2), paso="integridad")) + "\n"
            + "no es json\n",
            encoding="utf-8",
        )
        rc, salida = self._correr(medir.cuenta)
        self.assertEqual(rc, 0)
        self.assertIn(
            "inválida",
            salida.lower(),
            f"Se esperaba avisar de líneas inválidas en hallazgos.jsonl; salida:\n{salida}",
        )

    def test_medidas_cache_nulo_no_descarta_consumo(self):
        """integridad._consumo_valido permite cache=None; _recurso_integridad no debe tirar entrada/salida."""
        con_nulo = medidas._recurso_integridad(
            {"entrada": 1000, "cache": None, "salida": 50}, "integridad:i_1")
        self.assertIsNotNone(
            con_nulo,
            "integridad._consumo_valido permite cache=None; _recurso_integridad no debe descartar entrada/salida.",
        )

    def test_medidas_cache_mayor_a_entrada_es_consistente_con_costo(self):
        """Con cache > entrada, _recurso_integridad reporta cache_leida=entrada pero genai ignora la caché."""
        inconsistente = medidas._recurso_integridad(
            {"entrada": 100, "cache": 200, "salida": 10}, "integridad:i_2")
        toks = inconsistente["consumo"]["tokens"]
        costo_esperado = genai.estimar_costo(
            medidas.MODELO_INTEGRIDAD, toks["entrada_nueva"] + toks["cache_leida"],
            toks["salida"], toks["cache_leida"])
        self.assertEqual(
            inconsistente["consumo"]["costo_usd"],
            costo_esperado,
            f"Tokens reportados ({toks}) no coinciden con el costo ({inconsistente['consumo']['costo_usd']}).",
        )


if __name__ == "__main__":
    unittest.main()
