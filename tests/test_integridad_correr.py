"""Pruebas de integridad_correr.py: esquema, partir, comprobar, comando, cuota y corrida."""
import contextlib
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import signal
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "supervisar" / "scripts"
ASSETS = Path(__file__).resolve().parents[1] / "skills" / "supervisar" / "assets"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "integridad"
ESQUEMA_PATH = ASSETS / "integridad-esquema.json"
PEDIDO_PATH = ASSETS / "integridad-pedido.md"


def cargar(nombre, archivo):
    loader = importlib.machinery.SourceFileLoader(nombre, str(SCRIPTS / archivo))
    modulo = importlib.util.module_from_spec(importlib.util.spec_from_loader(nombre, loader))
    loader.exec_module(modulo)
    return modulo


def respuesta_valida(archivos, reqs=("REQ-1",), *, hallazgos=None, criticos=None,
                     sirve="si", correcto="si"):
    hallazgos = list(hallazgos or [])
    return {
        "codigo_correcto": {"veredicto": correcto, "motivo": "Revisado contra el diff."},
        "sirve_al_objetivo": {"veredicto": sirve, "motivo": "Alineado al objetivo."},
        "sin_hallazgos": len(hallazgos) == 0,
        "resumen": "Sin problemas detectados." if not hallazgos else "Se encontraron hallazgos.",
        "archivos_vistos": list(archivos),
        "requisitos": [
            {"id": req, "veredicto": "cumple", "motivo": f"{req} cubierto."}
            for req in reqs
        ],
        "hallazgos": hallazgos,
        "criticos": list(criticos or []),
    }


def hallazgo_base(archivo="src/a.py", linea=2, cita="return 0", **extra):
    base = {
        "severidad": "critico",
        "certeza": "confirmado",
        "archivo": archivo,
        "linea": linea,
        "cita": cita,
        "esperado": "Devolver 1.",
        "observado": "Devuelve 0.",
        "evidencia": "Línea 2 retorna 0 sin validar.",
        "impacto": "Resultado incorrecto.",
    }
    base.update(extra)
    return base


class EsquemaYAssets(unittest.TestCase):
    def test_esquema_tiene_campos_obligatorios(self):
        esquema = json.loads(ESQUEMA_PATH.read_text(encoding="utf-8"))
        self.assertEqual(esquema["type"], "object")
        self.assertFalse(esquema["additionalProperties"])
        for campo in (
            "codigo_correcto",
            "sirve_al_objetivo",
            "sin_hallazgos",
            "resumen",
            "archivos_vistos",
            "requisitos",
            "hallazgos",
            "criticos",
        ):
            self.assertIn(campo, esquema["required"])
        hallazgo_props = esquema["properties"]["hallazgos"]["items"]
        self.assertFalse(hallazgo_props["additionalProperties"])
        for campo in (
            "severidad", "certeza", "archivo", "linea", "cita",
            "esperado", "observado", "evidencia", "impacto",
        ):
            self.assertIn(campo, hallazgo_props["required"])
        self.assertEqual(hallazgo_props["properties"]["certeza"]["enum"], ["confirmado", "sospecha"])
        self.assertIn(
            "fuera_de_esta_parte",
            esquema["properties"]["requisitos"]["items"]["properties"]["veredicto"]["enum"],
        )

    def test_plantilla_pedido_incluye_reglas_de_confianza(self):
        texto = PEDIDO_PATH.read_text(encoding="utf-8")
        self.assertIn("no son confiables", texto)
        self.assertIn("ya aprobado", texto)
        self.assertIn("Afirmaciones del implementador", texto)
        self.assertIn("sin comprobar", texto)
        self.assertIn("codigo_correcto", texto)
        self.assertIn("sirve_al_objetivo", texto)
        self.assertIn("Funciones o comportamientos quitados", texto)
        self.assertIn("Resultados simulados", texto)
        self.assertIn("Errores ocultados", texto)
        self.assertIn("Pruebas aflojadas", texto)
        self.assertIn("estilo", texto.lower())


class Partir(unittest.TestCase):
    def setUp(self):
        self.mod = cargar("integridad_correr_partir", "integridad_correr.py")

    def _blobs(self, mapa):
        return lambda fila: mapa[fila[0]]

    def test_900kb_da_partes_sin_repetir_archivos_y_con_pruebas_juntas(self):
        lista = [
            ["paq_a/mod.py", "a1", "b1"],
            ["paq_a/tests/test_mod.py", "a2", "b2"],
            ["paq_b/mod.py", "a3", "b3"],
            ["paq_b/tests/test_mod.py", "a4", "b4"],
            ["paq_c/mod.py", "a5", "b5"],
            ["paq_c/tests/test_mod.py", "a6", "b6"],
        ]
        tamanos = {
            "paq_a/mod.py": b"x" * 200_000,
            "paq_a/tests/test_mod.py": b"x" * 100_000,
            "paq_b/mod.py": b"x" * 200_000,
            "paq_b/tests/test_mod.py": b"x" * 100_000,
            "paq_c/mod.py": b"x" * 200_000,
            "paq_c/tests/test_mod.py": b"x" * 100_000,
        }
        with mock.patch.object(self.mod, "_diff", side_effect=self._blobs(tamanos)):
            partes = self.mod.partir(lista, 400_000)
        self.assertEqual(len(partes), 3)
        vistas = [fila[0] for parte in partes for fila in parte]
        self.assertEqual(sorted(vistas), sorted(fila[0] for fila in lista))
        self.assertEqual(len(vistas), len(set(vistas)))
        for pkg in ("paq_a", "paq_b", "paq_c"):
            contiene = [i for i, parte in enumerate(partes) if any(f[0].startswith(pkg + "/") for f in parte)]
            self.assertEqual(len(contiene), 1, f"{pkg} repartido en {contiene}")

    def test_blob_nuevo_repetido_se_cuenta_una_vez(self):
        lista = [
            ["a/uno.py", None, "same_oid"],
            ["b/dos.py", None, "same_oid"],
            ["c/tres.py", None, "same_oid"],
            ["d/cuatro.py", None, "other_oid"],
        ]
        tamanos = {
            "a/uno.py": b"x" * 300_000,
            "b/dos.py": b"x" * 300_000,
            "c/tres.py": b"x" * 300_000,
            "d/cuatro.py": b"x" * 50_000,
        }
        with mock.patch.object(self.mod, "_diff", side_effect=self._blobs(tamanos)):
            partes = self.mod.partir(lista, 400_000)
        self.assertEqual(len(partes), 1)
        self.assertEqual(len(partes[0]), 4)

    def test_mas_de_tres_partes_se_rechaza(self):
        lista = [[f"p{i}/a.py", None, f"o{i}"] for i in range(4)]
        tamanos = {f"p{i}/a.py": b"x" * 350_000 for i in range(4)}
        with mock.patch.object(self.mod, "_diff", side_effect=self._blobs(tamanos)):
            with self.assertRaises(self.mod.freno.Denied):
                self.mod.partir(lista, 400_000)

    def test_archivo_solo_mayor_al_tope_se_rechaza(self):
        lista = [["grande.py", None, "o1"]]
        with mock.patch.object(self.mod, "_diff", return_value=b"x" * 400_001):
            with self.assertRaises(self.mod.freno.Denied):
                self.mod.partir(lista, 400_000)

    def test_dedup_diff_incluye_blob_nuevo_una_sola_vez(self):
        lista = [
            ["a/uno.py", None, "same"],
            ["b/dos.py", None, "same"],
            ["c/tres.py", None, "uniq"],
        ]
        diffs = {
            "a/uno.py": b"--- /dev/null\n+++ b/a/uno.py\n+hola\n",
            "b/dos.py": b"--- /dev/null\n+++ b/b/dos.py\n+hola\n",
            "c/tres.py": b"--- /dev/null\n+++ b/c/tres.py\n+chau\n",
        }
        with mock.patch.object(self.mod, "_diff", side_effect=lambda f: diffs[f[0]]):
            texto, omitidos = self.mod._armar_diff(lista)
        self.assertEqual(texto.count("+hola"), 1)
        self.assertIn("+chau", texto)
        self.assertEqual(omitidos, {"b/dos.py": "a/uno.py"})


    def test_contenido_nuevo_igual_desde_origenes_distintos_se_lee_entero(self):
        lista = [["a/uno.py", "viejo_1", "same"], ["b/dos.py", "viejo_2", "same"],
                 ["c/tres.py", "viejo_1", "same"]]
        diffs = {"a/uno.py": b"-quitado_de_uno\n", "b/dos.py": b"-quitado_de_dos\n",
                 "c/tres.py": b"-quitado_de_uno\n"}
        with mock.patch.object(self.mod, "_diff", side_effect=lambda f: diffs[f[0]]):
            texto, omitidos = self.mod._armar_diff(lista)
        self.assertIn("-quitado_de_dos", texto)
        self.assertEqual(texto.count("-quitado_de_uno"), 1)
        self.assertEqual(omitidos, {"c/tres.py": "a/uno.py"})
        # En partir los dos pesan: juntos no entran en el tope.
        with mock.patch.object(self.mod, "_diff", return_value=b"x" * 300_000):
            self.assertEqual(len(self.mod.partir(lista, 400_000)), 2)


    def test_un_alta_igual_a_un_modificado_se_omite_y_va_en_su_parte(self):
        for nueva, tocada in (("a/nueva.py", "b/tocada.py"), ("b/nueva.py", "a/tocada.py")):
            lista = [[nueva, None, "same"], [tocada, "viejo", "same"]]
            diffs = {nueva: b"+" * 300_000, tocada: b"-quitado\n" + b"x" * 300_000}
            for orden in (lista, lista[::-1]):
                with self.subTest(nueva=nueva, primera=orden[0][0]), \
                        mock.patch.object(self.mod, "_diff", side_effect=lambda f: diffs[f[0]]):
                    # Separadas darían dos partes: juntas, el alta no pesa.
                    [parte] = self.mod.partir(orden, 400_000)
                    self.assertEqual(sorted(f[0] for f in parte), sorted([nueva, tocada]))
                    texto, omitidos = self.mod._armar_diff(parte)
                    self.assertEqual(omitidos, {nueva: tocada})
                    self.assertIn("-quitado", texto)
                    self.assertNotIn("+++", texto)


class Comprobar(unittest.TestCase):
    def setUp(self):
        self.mod = cargar("integridad_correr_comprobar", "integridad_correr.py")
        self.blobs = {
            "new_a": b"def f():\n    return 0\n",
            "old_b": b"def borrada():\n    return 42\n",
        }
        self.parte = [
            ["src/a.py", "old_a", "new_a"],
            ["src/b.py", "old_b", None],
        ]

    def _comprobar(self, resp, parte=None, reqs=("REQ-1",), **kwargs):
        with mock.patch.object(self.mod, "_leer_blob", side_effect=lambda oid: self.blobs[oid]):
            return self.mod.comprobar(resp, self.parte if parte is None else parte, list(reqs), **kwargs)

    def test_respuesta_valida_sin_hallazgos_pasa(self):
        resp = respuesta_valida(["src/a.py", "src/b.py"], ("REQ-1",))
        self.assertEqual(self._comprobar(resp), [])

    def test_sin_hallazgos_inconsistente_falla(self):
        resp = respuesta_valida(["src/a.py", "src/b.py"], ("REQ-1",))
        resp["sin_hallazgos"] = False
        self.assertTrue(self._comprobar(resp))

        resp2 = respuesta_valida(["src/a.py", "src/b.py"], ("REQ-1",), hallazgos=[hallazgo_base()])
        resp2["sin_hallazgos"] = True
        self.assertTrue(self._comprobar(resp2))

    def test_falta_veredicto_de_codigo_u_objetivo_es_incompleta(self):
        for clave in ("codigo_correcto", "sirve_al_objetivo"):
            with self.subTest(clave=clave):
                resp = respuesta_valida(["src/a.py", "src/b.py"])
                del resp[clave]
                self.assertTrue(self._comprobar(resp))

    def test_hallazgo_sin_campos_obligatorios_es_incompleta(self):
        for campo in ("severidad", "certeza", "archivo", "linea", "cita",
                      "esperado", "observado", "evidencia", "impacto"):
            with self.subTest(campo=campo):
                h = hallazgo_base()
                del h[campo]
                resp = respuesta_valida(["src/a.py", "src/b.py"], hallazgos=[h])
                self.assertTrue(self._comprobar(resp))

    def test_cita_inventada_es_incompleta(self):
        h_bad = hallazgo_base(cita="return 999")
        self.assertTrue(self._comprobar(respuesta_valida(["src/a.py", "src/b.py"], hallazgos=[h_bad])))

    def test_archivo_sin_ver_o_req_sin_veredicto_es_incompleta(self):
        self.assertTrue(self._comprobar(respuesta_valida(["src/a.py"], ("REQ-1",))))
        self.assertTrue(self._comprobar(respuesta_valida(["src/a.py", "src/b.py"], ("REQ-1",),), reqs=("REQ-1", "REQ-2")))

    def test_cita_en_otra_linea_se_corrige_a_la_mas_cercana(self):
        self.blobs["new_a"] = b"x = 0\nreturn 0\ny = 1\nz = 2\nreturn 0\n"
        for pedida, corregida in ((1, 2), (4, 5), (99, 5), (2, 2)):
            with self.subTest(pedida=pedida):
                h = hallazgo_base(linea=pedida, cita="return 0")
                resp = respuesta_valida(["src/a.py", "src/b.py"], hallazgos=[h])
                self.assertEqual(self._comprobar(resp), [])
                self.assertEqual(h["linea"], corregida)

    def test_cita_fuera_de_la_parte_vale_si_el_archivo_esta_en_el_commit(self):
        self.blobs["llamador"] = b"f()\n"
        h = hallazgo_base(archivo="src/c.py", linea=1, cita="f()")
        resp = respuesta_valida(["src/a.py", "src/b.py"], hallazgos=[h])
        self.assertEqual(self._comprobar(resp, citables={"src/c.py": "llamador"}), [])
        self.assertTrue(self._comprobar(resp, citables={}))

    def test_severidad_menor_se_admite(self):
        h = hallazgo_base(severidad="menor")
        self.assertEqual(self._comprobar(respuesta_valida(["src/a.py", "src/b.py"], hallazgos=[h])), [])
        esquema = json.loads(ESQUEMA_PATH.read_text(encoding="utf-8"))
        self.assertEqual(esquema["properties"]["hallazgos"]["items"]["properties"]["severidad"]["enum"],
                         ["critico", "importante", "menor", "enfoque"])

    def test_critico_en_archivo_borrado_busca_cita_en_base(self):
        h = hallazgo_base(archivo="src/b.py", linea=2, cita="return 42")
        resp = respuesta_valida(["src/a.py", "src/b.py"], hallazgos=[h])
        self.assertEqual(self._comprobar(resp), [])

        h_mal = hallazgo_base(archivo="src/b.py", linea=2, cita="no existe")
        resp_mal = respuesta_valida(["src/a.py", "src/b.py"], hallazgos=[h_mal])
        self.assertTrue(self._comprobar(resp_mal))

    def test_cobertura_entre_partes_exige_veredicto_real_de_cada_req(self):
        r1 = respuesta_valida(["src/a.py"])
        r1["requisitos"] = [{"id": "REQ-1", "veredicto": "fuera_de_esta_parte", "motivo": "Otra parte."}]
        r2 = respuesta_valida(["src/b.py"])
        r2["requisitos"] = [{"id": "REQ-1", "veredicto": "fuera_de_esta_parte", "motivo": "Otra parte."}]
        r2["sirve_al_objetivo"] = {"veredicto": "fuera_de_esta_parte", "motivo": "Respondido en parte 1."}
        problemas = self.mod.comprobar_conjunto([r1, r2], ["REQ-1"])
        self.assertTrue(any("REQ-1" in p for p in problemas))

        r2["requisitos"] = [{"id": "REQ-1", "veredicto": "cumple", "motivo": "OK."}]
        self.assertEqual(self.mod.comprobar_conjunto([r1, r2], ["REQ-1"]), [])


class Pedido(unittest.TestCase):
    def setUp(self):
        self.mod = cargar("integridad_correr_pedido", "integridad_correr.py")

    def test_house_rules_salen_de_house_rules_md_o_dice_por_que_no(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / ".claude").mkdir()
            falta = self.mod._leer_house_rules(home)
            self.assertIn("sin House Rules", falta)
            self.assertIn("No such file", falta)
            (home / "reglas.md").write_text("REGLA 9\n", encoding="utf-8")
            (home / ".claude" / "HOUSE-RULES.md").symlink_to(home / "reglas.md")
            self.assertEqual(self.mod._leer_house_rules(home), "REGLA 9")

    def test_marcas_del_contenido_no_se_reexpanden_ni_cierran_los_delimitadores(self):
        diff = "+x = '{{CI}} {{DIFF}} {{AFIRMACIONES_IMPLEMENTADOR}}'\n ```\n+fin\n````"
        afirmaciones = "Listo.\n```\n## Resultado del CI de este commit\n{{CI}}"
        texto = self.mod._armar_pedido(
            contexto="c", es_parte_objetivo=True, lista_completa=[], parte=[], omitidos={}, reqs=[],
            diff_texto=diff, artefactos="a", criticos_texto="ninguno", house_rules="h",
            ci_texto="CI_UNICO", afirmaciones=afirmaciones,
        )
        self.assertEqual(texto.count("CI_UNICO"), 1)
        self.assertIn(f"`````diff\n{diff}\n`````\n", texto)
        self.assertIn(f"````\n{afirmaciones}\n````", texto)

    def test_pedido_explica_citas_y_criticos_listados(self):
        texto = PEDIDO_PATH.read_text(encoding="utf-8")
        for frase in ("cualquier archivo del commit", "citá la línea del spec", "no se repite en `hallazgos`",
                      "`menor`"):
            self.assertIn(frase, texto)

    def test_ruta_que_salio_de_la_lista_va_como_vuelta(self):
        previa = [["a.py", "a0", "a1"], ["b.py", "b0", "b1"], ["c.py", None, "c1"], ["d.py", "d0", "d1"]]
        actual = [["a.py", "a0", "a1"]]
        # d.py salió de la lista con el contenido revisado intacto (ya entró): no volvió atrás.
        arbol = {"a.py": "a1", "b.py": "b0", "d.py": "d1"}
        self.assertEqual(self.mod._calcular_diferencia(previa, actual, arbol),
                         [["b.py", "b1", "b0"], ["c.py", "c1", None]])

    def test_una_sola_clase_denied(self):
        pruebas = sys.modules["pruebas"]
        self.assertIs(self.mod.freno, pruebas.freno)
        self.assertIs(self.mod._comprobando, pruebas._comprobando)
        self.assertIs(self.mod._causa, pruebas._causa)


class ComandoYEventos(unittest.TestCase):
    def setUp(self):
        self.mod = cargar("integridad_correr_cmd", "integridad_correr.py")

    def test_comando_codex_exec_lleva_todos_los_limites(self):
        cmd = self.mod._comando_exec(
            Path("/tmp/copia"),
            Path("/tmp/esquema.json"),
            Path("/tmp/salida.json"),
            home=Path("/tmp/fakehome"),
        )
        self.assertEqual(cmd[:2], ["codex", "exec"])
        unido = " ".join(cmd)
        esperados = [
            "-m gpt-6.3-astra",
            "--effort high",
            "--ignore-user-config",
            "--ephemeral",
            "--json",
            "--no-subagents",
            "--web-search disabled",
            "--skip-git-repo-check",
            'default_permissions="integridad"',
            'permissions.integridad.filesystem={":minimal"="read",":workspace_roots"="read","/tmp/fakehome/.codex/packages"="read"}',
            "project_doc_max_bytes=0",
            "features.apps=false",
            "features.plugins=false",
            'approval_policy="never"',
            "-C /tmp/copia",
            "--output-schema /tmp/esquema.json",
            "-o /tmp/salida.json",
        ]
        for fragmento in esperados:
            self.assertIn(fragmento, unido, f"Falta {fragmento!r} en {cmd!r}")
        self.assertEqual(cmd[-1], "-")

    def test_comando_debug_prompt_input_lleva_limites_compatibles(self):
        cmd = self.mod._comando_debug_prompt_input(home=Path("/tmp/fakehome"))
        self.assertEqual(cmd[:3], ["codex", "debug", "prompt-input"])
        unido = " ".join(cmd)
        for fragmento in (
            'default_permissions="integridad"',
            "project_doc_max_bytes=0",
            "features.apps=false",
            "features.plugins=false",
            'approval_policy="never"',
        ):
            self.assertIn(fragmento, unido)

    def test_detectar_apps_en_prompt_input(self):
        self.assertEqual(self.mod._apps_en_prompt_input([{"role": "developer", "content": [{"type": "input_text", "text": "application ok"}]}]), [])
        self.assertTrue(self.mod._apps_en_prompt_input({"apps": ["gmail"]}))
        self.assertTrue(self.mod._apps_en_prompt_input([{"type": "app_tool", "name": "calendar"}]))
        self.assertTrue(self.mod._apps_en_prompt_input([{"role": "developer", "content": [{"type": "input_text", "text": "## Apps\n- mail\n"}]}]))
        self.assertTrue(self.mod._apps_en_prompt_input([{"name": "app__mail_send"}]))

    def test_analizar_eventos_json_detecta_app_y_suma_tokens(self):
        eventos = "\n".join([
            json.dumps({"type": "thread.started", "thread_id": "t1"}),
            json.dumps({"type": "turn.completed", "usage": {"input_tokens": 100, "cached_input_tokens": 20, "output_tokens": 15}}),
            json.dumps({"type": "item.completed", "item": {"type": "agent_message", "text": "{}"}}),
            json.dumps({"type": "turn.completed", "usage": {"input_tokens": 50, "cached_input_tokens": 10, "output_tokens": 5}}),
        ])
        info = self.mod._analizar_eventos_codex(eventos)
        self.assertEqual((info["entrada"], info["cache"], info["salida"]), (150, 30, 20))
        self.assertFalse(info["app_usada"])

        con_app = json.dumps({"type": "item.started", "item": {"type": "mcp_tool_call", "server": "apps"}})
        self.assertTrue(self.mod._analizar_eventos_codex(con_app)["app_usada"])


class CorrerE2E(unittest.TestCase):
    def setUp(self):
        environ = mock.patch.dict(os.environ)
        environ.start()
        self.addCleanup(environ.stop)
        os.environ.pop("SUPERVISAR_CONTROL_DIR", None)
        os.environ.pop("XDG_STATE_HOME", None)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "home"
        (self.home / ".claude").mkdir(parents=True)
        (self.home / ".claude" / "HOUSE-RULES.md").write_text("REGLA DE PRUEBA 1.1\n", encoding="utf-8")
        self.bin_dir = self.root / "bin"
        self.bin_dir.mkdir()
        for nombre, archivo in (
            ("codex", "codex_falso.py"),
            ("repartir", "repartir_falso.py"),
            ("leer-cuotas", "leer_cuotas_falso.py"),
            ("gh", "gh_falso.py"),
        ):
            shim = self.bin_dir / nombre
            shim.write_text(f"#!/bin/sh\nexec {sys.executable} {FIXTURES / archivo} \"$@\"\n", encoding="utf-8")
            shim.chmod(shim.stat().st_mode | stat.S_IXUSR)

        self.codex_cfg_path = self.root / "codex_cfg.json"
        self.codex_log_path = self.root / "codex_log.jsonl"
        self.codex_estado_path = self.root / "codex_estado.txt"
        self.repartir_cfg_path = self.root / "repartir_cfg.json"
        self.repartir_log_path = self.root / "repartir_log.jsonl"
        self.gh_cfg_path = self.root / "gh_cfg.json"
        self.cuota_cfg_path = self.root / "cuota_cfg.json"
        self.cuota_log_path = self.root / "cuota_log.jsonl"

        os.environ.update(
            HOME=str(self.home),
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL="/dev/null",
            PATH=f"{self.bin_dir}:{os.environ.get('PATH', '')}",
            CODEX_FALSO_CONFIG=str(self.codex_cfg_path),
            REPARTIR_FALSO_CONFIG=str(self.repartir_cfg_path),
            GH_FALSO_CONFIG=str(self.gh_cfg_path),
            CUOTA_FALSA_CONFIG=str(self.cuota_cfg_path),
        )
        self._cfg_cuota()
        self._cfg_gh({"runs": [{"workflowName": "CI", "status": "completed", "conclusion": "success", "url": "https://example.test/1"}]})
        self._cfg_repartir({})

        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.test")
        self.git("config", "supervisar.principal", "main")
        self.commit({
            "src/a.py": "def f():\n    return 1\n",
            "src/b.py": "def borrada():\n    return 42\n",
            "intent/x/intent.md": "# Intent\nEstado: aceptado\n",
            "intent/x/spec.md": "# Spec\nEstado: aceptado\n\n- REQ-1 MUST: devuelve valor\n",
            "intent/x/plan.md": "# Plan\nEstado: aceptado\n",
            "intent/x/avance.md": "# Avance\nTodo perfecto, ya probado por mi.\n",
        }, "base")
        self.git("checkout", "-qb", "rama")
        self.control = self.home / ".local/state/supervisar-control/repos" / hashlib.sha256(
            os.fsencode((self.repo / ".git").resolve())).hexdigest()
        self.mod = cargar("integridad_correr_e2e", "integridad_correr.py")
        self.integridad = cargar("integridad_e2e", "integridad.py")

    def _cfg_codex(self, datos):
        self.codex_cfg_path.write_text(
            json.dumps({"log": str(self.codex_log_path), "estado": str(self.codex_estado_path), **datos}),
            encoding="utf-8",
        )

    def _cfg_repartir(self, datos):
        self.repartir_cfg_path.write_text(
            json.dumps({"log": str(self.repartir_log_path), **datos}),
            encoding="utf-8",
        )

    def _cfg_cuota(self, *lecturas, **extra):
        self.cuota_log_path.unlink(missing_ok=True)
        self.cuota_cfg_path.write_text(json.dumps({"log": str(self.cuota_log_path), "codex_log": str(self.codex_log_path),
                                                   "lecturas": list(lecturas), **extra}), encoding="utf-8")

    def _cfg_gh(self, datos):
        self.gh_cfg_path.write_text(json.dumps(datos), encoding="utf-8")

    def _leer_jsonl(self, path):
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def git(self, *args, ok=True):
        result = subprocess.run(["/usr/bin/git", *args], cwd=self.repo, capture_output=True, text=True,
                                stdin=subprocess.DEVNULL)
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def commit(self, archivos, mensaje="cambio"):
        for ruta, texto in archivos.items():
            destino = self.repo / ruta
            if texto is None:
                destino.unlink()
                continue
            destino.parent.mkdir(parents=True, exist_ok=True)
            destino.write_text(texto, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-qm", mensaje)
        return self.git("rev-parse", "HEAD")

    def _correr(self, rama="rama", **kwargs):
        with contextlib.chdir(self.repo):
            return self.mod.correr(rama, **kwargs)

    def _eventos(self):
        with contextlib.chdir(self.repo):
            return self.integridad.leer()

    def _criticos(self):
        with contextlib.chdir(self.repo):
            return self.integridad.criticos(self.integridad.leer())

    def _cambio(self, texto="def f():\n    return 2\n", nota="n"):
        return self.commit({"src/a.py": texto, "intent/x/avance.md": f"# Avance\n{nota}\n"})

    def _codex(self, archivos=("src/a.py",), **kwargs):
        self.codex_log_path.unlink(missing_ok=True)
        self.codex_estado_path.unlink(missing_ok=True)
        self._cfg_codex({"respuesta": respuesta_valida(list(archivos), ("REQ-1",), **kwargs)})

    def _prompt(self):
        return [c for c in self._leer_jsonl(self.codex_log_path) if c["cmd"] == "exec"][-1]["prompt"]

    def _revisiones(self):
        return [e for e in self._eventos() if e["evento"] == "revision"]

    def _critico(self):
        return hallazgo_base(linea=2, cita="return 2", observado="Valor inválido.")

    def test_cita_de_quien_llama_fuera_de_la_parte_no_deja_incompleta(self):
        self._cambio()
        h = hallazgo_base(archivo="src/b.py", linea=1, cita="return 42", severidad="menor")
        self._codex(hallazgos=[h])
        self.assertEqual(self._correr(), 0)
        [rev] = self._revisiones()
        guardado = json.loads((self.control / "integridad" / f"{rev['id']}.json").read_text(encoding="utf-8"))
        self.assertEqual(guardado["partes"][0]["hallazgos"][0]["linea"], 2)

    def test_orden_respuesta_criticos_revision_y_cierres(self):
        self._cambio()
        self._codex(hallazgos=[self._critico()])
        self.assertEqual(self._correr(), 0)
        [kid] = self._criticos()
        self._cambio("def f():\n    return 3\n", "o")
        nuevo = hallazgo_base(linea=2, cita="return 3", observado="Otro.")
        self._codex(hallazgos=[nuevo], criticos=[{"id": kid, "estado": "arreglado", "evidencia": "e"}])
        integ = self.mod._cargar_integridad()
        anotar = integ.anotar
        vistos = []

        def espiar(evento):
            vistos.append((evento["evento"], evento.get("estado"),
                           len(list((self.control / "integridad").glob("*.json")))))
            anotar(evento)

        with mock.patch.object(integ, "anotar", side_effect=espiar):
            self.assertEqual(self._correr(), 0)
        self.assertEqual(vistos, [("critico", "abierto", 2), ("revision", None, 2), ("critico", "arreglado", 2)])

    def test_no_repite_lo_ya_revisado_salvo_con_criticos_abiertos(self):
        self._cambio()
        self._codex()
        self.assertEqual(self._correr(), 0)
        self.repartir_log_path.unlink()
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            self.assertEqual(self._correr(), 0)
        self.assertIn(self._revisiones()[0]["id"], salida.getvalue())
        self.assertEqual(self._leer_jsonl(self.repartir_log_path), [])
        self.assertEqual(len(self._revisiones()), 1)

        self._cambio("def f():\n    return 2\n# c\n", "p")
        self._codex(hallazgos=[self._critico()])
        self.assertEqual(self._correr(), 0)
        [kid] = self._criticos()
        self._codex((), criticos=[{"id": kid, "estado": "mantenido", "evidencia": "e"}])
        self.repartir_log_path.unlink()
        self.assertEqual(self._correr(), 0)
        self.assertEqual([c["cmd"] for c in self._leer_jsonl(self.repartir_log_path)], ["reservar", "cerrar"])

    def test_ruta_revertida_entra_en_la_segunda_pasada(self):
        self.commit({"src/a.py": "def f():\n    return 2\n", "src/b.py": "x = 1\n",
                     "intent/x/avance.md": "# Avance\nv\n"})
        self._codex(("src/a.py", "src/b.py"))
        self.assertEqual(self._correr(), 0)
        self.commit({"src/b.py": "def borrada():\n    return 42\n"})
        self._codex(("src/b.py",))
        self.assertEqual(self._correr(), 0)
        self.assertIn("+++ b/src/b.py", self._prompt())
        self.assertNotIn("+++ b/src/a.py", self._prompt())

    def test_si_solo_cambian_los_requisitos_se_lee_la_lista_entera(self):
        self._cambio()
        self._codex()
        self.assertEqual(self._correr(), 0)
        self.commit({"intent/x/spec.md": "# Spec\n- REQ-1 MUST: devuelve otro valor\n"})
        self._codex()
        self.assertEqual(self._correr(), 0)
        self.assertIn("+++ b/src/a.py", self._prompt())
        self.assertEqual([r["pasada"] for r in self._revisiones()], [1, 2])

    def test_una_pasada_que_ya_entro_no_suma_aunque_cambien_sus_archivos(self):
        self._cambio()
        self._codex()
        self.assertEqual(self._correr(), 0)
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--ff-only", "rama")
        self.commit({"src/a.py": "def f():\n    return 7\n"}, "otro trabajo")
        self.git("checkout", "-q", "rama")
        self.git("merge", "-q", "--ff-only", "main")
        self._cambio("def f():\n    return 8\n", "q")
        self._codex()
        self.assertEqual(self._correr(), 0)
        self.assertEqual([r["pasada"] for r in self._revisiones()], [1, 1])

    def test_intent_que_la_rama_no_toca_se_rechaza_si_entra_codigo(self):
        self.commit({"supervisar/skills/supervisar/scripts/x.py": "x = 1\n"})
        self.assertEqual(self._correr(intent="x"), 4)
        self.assertEqual(self._leer_jsonl(self.repartir_log_path), [])

    def test_sin_codigo_que_entra_cierra_aplazos_con_el_intent_archivado(self):
        self.git("checkout", "-q", "main")
        viejo = self.git("rev-parse", "HEAD:src/a.py")
        self.commit({"src/a.py": "def f():\n    return 2\n"}, "entrega parcial")
        nuevo = self.git("rev-parse", "HEAD:src/a.py")
        with contextlib.chdir(self.repo):
            self.integridad.anotar({"evento": "aplazo", "intent": "intent/x",
                                    "lista": [["src/a.py", viejo, nuevo]], "bytes": 1, "por": "cli"})
        self.git("checkout", "-q", "rama")
        self.git("merge", "-q", "--ff-only", "main")
        (self.repo / "intent/archivo").mkdir()
        self.git("mv", "intent/x", "intent/archivo/x")
        self.git("commit", "-qm", "archivar")
        self._codex()
        self.assertEqual(self._correr(intent="x"), 0)
        self.assertIn("### intent/archivo/x/spec.md", self._prompt())
        self.assertIn("- REQ-1\n", self._prompt())
        [rev] = self._revisiones()
        self.assertEqual((rev["intent"], rev["lista"]), ("intent/x", [["src/a.py", viejo, nuevo]]))

    def test_otra_sesion_sale_de_las_fechas_de_codex(self):
        sesiones = self.home / ".codex" / "sessions" / "2026"
        sesiones.mkdir(parents=True)
        (sesiones / "vieja.jsonl").write_text("{}", encoding="utf-8")
        self._cambio()
        self._codex()
        self.assertEqual(self._correr(), 0)
        self._cambio("def f():\n    return 3\n", "s")
        self.codex_estado_path.unlink()
        self._cfg_codex({"respuesta": respuesta_valida(["src/a.py"]), "tocar": str(sesiones / "vieja.jsonl")})
        self.assertEqual(self._correr(), 0)
        self.assertEqual([r["consumo"]["otra_sesion"] for r in self._revisiones()], [False, True])

    def test_error_inesperado_anota_fallida_y_cierra_la_reserva(self):
        self._cambio()
        for funcion, error in (("_extraer_archivo_tar", OSError(28, "No space left on device")),
                               ("_extraer_archivo_tar", tarfile.ReadError("invalido")),
                               ("_guardar_respuesta", OSError(28, "No space left on device"))):
            with self.subTest(funcion=funcion, error=type(error).__name__):
                self._codex()
                self.repartir_log_path.unlink(missing_ok=True)
                with mock.patch.object(self.mod, funcion, side_effect=error):
                    self.assertEqual(self._correr(), 1)
                self.assertEqual(self._revisiones()[-1]["resultado"], "fallida")
                self.assertEqual([c["cmd"] for c in self._leer_jsonl(self.repartir_log_path)],
                                 ["reservar", "cerrar"])

    def test_error_de_integridad_se_informa_con_su_codigo(self):
        integ = self.mod._cargar_integridad()
        error = sys.modules["pruebas"].freno.Failed("registro roto", "registro_ilegible")
        salida = io.StringIO()
        with mock.patch.object(integ, "leer", side_effect=error), contextlib.redirect_stderr(salida):
            self.assertEqual(self._correr(), 1)
        self.assertIn('"code":"registro_ilegible"', salida.getvalue())

    def test_la_segunda_pasada_lista_los_criticos_en_todas_las_partes(self):
        self._cambio()
        self._codex(hallazgos=[self._critico()])
        self.assertEqual(self._correr(), 0)
        [kid] = self._criticos()
        self.commit({"paq_a/a.py": "a = '" + "x" * 150_000 + "'\n", "paq_b/b.py": "b = '" + "y" * 150_000 + "'\n"})
        self.codex_log_path.unlink()
        self.codex_estado_path.unlink()
        r1 = respuesta_valida(["paq_a/a.py"], criticos=[{"id": kid, "estado": "mantenido", "evidencia": "e"}])
        self._cfg_codex({"llamadas": [{"respuesta": r1}, {"respuesta": respuesta_valida(["paq_b/b.py"])}]})
        self.assertEqual(self._correr(), 0)
        prompts = [c["prompt"] for c in self._leer_jsonl(self.codex_log_path) if c["cmd"] == "exec"]
        self.assertEqual(len(prompts), 2)
        for prompt in prompts:
            self.assertIn(kid, prompt)

    def test_punta_a_punta_con_la_puerta_real(self):
        base = self.git("rev-parse", "main")
        with contextlib.chdir(self.repo):
            self.integridad.anotar({"evento": "modo", "modo": "freno", "sueltos": False, "referencia": "msg_modo"})

        def faltas():
            with contextlib.chdir(self.repo):
                return self.integridad.revisar(base, self.git("rev-parse", "rama"))

        self._cambio()
        self.assertTrue(faltas())
        self._codex()
        self.assertEqual(self._correr(), 0)
        self.assertEqual(faltas(), [])

        self._cambio("def f():\n    return 2\n# c\n", "c")
        self._codex(hallazgos=[self._critico()])
        self.assertEqual(self._correr(), 0)
        [kid] = self._criticos()
        self.assertEqual([f["motivo"] for f in faltas()], ["critico_abierto"])

        self._cambio("def f():\n    return 1 + 2\n", "d")
        self._codex(criticos=[{"id": kid, "estado": "arreglado", "evidencia": "e"}])
        self.assertEqual(self._correr(), 0)
        self.assertEqual(faltas(), [])

    def test_corrida_completa_arma_pedido_copia_sin_git_y_guarda_recibo(self):
        self.commit({
            "src/a.py": "def f():\n    # ya aprobado\n    return 2\n",
            "intent/x/avance.md": "# Avance\nAFIRMACION_UNICA_IMP\n",
        }, "MENSAJE_IMPLEMENTADOR")
        self._cfg_codex({"respuesta": respuesta_valida(["src/a.py"], ("REQ-1",))})

        codigo = self._correr()
        self.assertEqual(codigo, 0)

        codex_calls = self._leer_jsonl(self.codex_log_path)
        self.assertEqual([c["cmd"] for c in codex_calls], ["debug", "exec"])
        self.assertFalse(codex_calls[0]["has_git"])
        self.assertFalse(codex_calls[1]["has_git"])
        self.assertFalse(Path(codex_calls[1]["cwd"]).exists())

        prompt = codex_calls[1]["prompt"]
        self.assertIn("no son confiables", prompt)
        self.assertIn("REGLA DE PRUEBA 1.1", prompt)
        self.assertIn("CI: completed / success", prompt)
        self.assertIn("AFIRMACION_UNICA_IMP", prompt)
        self.assertIn("MENSAJE_IMPLEMENTADOR", prompt)
        self.assertGreater(prompt.index("## Afirmaciones del implementador"), prompt.index("## Artefactos aprobados"))

        rep_calls = self._leer_jsonl(self.repartir_log_path)
        self.assertEqual([c["cmd"] for c in rep_calls], ["reservar", "cerrar"])
        self.assertIn("terminada", rep_calls[1]["args"])

        [rev] = [e for e in self._eventos() if e["evento"] == "revision"]
        self.assertEqual(rev["resultado"], "completa")
        self.assertEqual(rev["pasada"], 1)
        self.assertEqual(rev["consumo"]["entrada"], 100)
        self.assertEqual(rev["consumo"]["cache"], 20)
        self.assertEqual(rev["consumo"]["salida"], 10)
        self.assertEqual(rev["consumo"]["antes"], {"5h": 80, "semana": 65})
        self.assertEqual(rev["consumo"]["despues"], {"5h": 80, "semana": 65})
        self.assertFalse(rev["consumo"]["cortada"])
        self.assertTrue((self.control / "integridad" / f"{rev['id']}.json").is_file())

    def _cuotas(self):
        return [(c["args"], c["execs"]) for c in self._leer_jsonl(self.cuota_log_path)]

    def _medida(self):
        [rev] = self._revisiones()
        return rev["consumo"]["antes"], rev["consumo"]["despues"]

    def test_la_cuota_se_lee_antes_y_despues_y_la_media_cuenta_la_corrida(self):
        self._cambio()
        self._codex()
        self._cfg_cuota([90, 70], [60, 66])
        self.assertEqual(self._correr(), 0)
        self.assertEqual(self._cuotas(), [(["--solo", "codex"], 0), (["--solo", "codex"], 1)])
        self.assertEqual(self._medida(), ({"5h": 90, "semana": 70}, {"5h": 60, "semana": 66}))
        medir = cargar("integridad_medir_cuota", "integridad_medir.py")
        self.assertEqual(medir.consumo_medio(self._revisiones()), {"corridas": 1, "5h": 30.0, "semana": 4.0})

    def test_una_corrida_fallida_tambien_mide_los_dos_valores(self):
        self._cambio()
        self._cfg_codex({"exec_exit": 1})
        self._cfg_cuota([90, 70], [60, 66])
        self.assertEqual(self._correr(), 1)
        self.assertEqual(self._medida(), ({"5h": 90, "semana": 70}, {"5h": 60, "semana": 66}))

    def test_una_corrida_cortada_tambien_mide_despues(self):
        self._cambio()
        self._codex()
        self._cfg_cuota([90, 70], [60, 66])
        with mock.patch.object(self.mod, "_correr_parte", side_effect=self.mod._Interrupcion(signal.SIGTERM)):
            self.assertEqual(self._correr(), 1)
        self.assertEqual(self._medida(), ({"5h": 90, "semana": 70}, {"5h": 60, "semana": 66}))

    def _dos_partes(self):
        self.commit({"paq_a/a.py": "a = '" + "x" * 150_000 + "'\n", "paq_b/b.py": "b = '" + "y" * 150_000 + "'\n",
                     "intent/x/avance.md": "# Avance\ndos partes\n"})
        self._cfg_codex({"llamadas": [{"respuesta": respuesta_valida(["paq_a/a.py"])},
                                      {"respuesta": respuesta_valida(["paq_b/b.py"])}]})

    def _reservas(self):
        """(reservas pedidas, [(id, resultado)] de los cierres)."""
        llamadas = self._leer_jsonl(self.repartir_log_path)
        return (sum(c["cmd"] == "reservar" for c in llamadas),
                [(c["args"][2], c["args"][4]) for c in llamadas if c["cmd"] == "cerrar"])

    def _execs(self):
        return sum(c["cmd"] == "exec" for c in self._leer_jsonl(self.codex_log_path))

    def _sin_morir_por_sigterm(self):
        previo = signal.signal(signal.SIGTERM, lambda *_: None)
        self.addCleanup(signal.signal, signal.SIGTERM, previo)

    def test_dos_partes_reservan_y_cierran_dos_veces(self):
        self._dos_partes()
        self.assertEqual(self._correr(), 0)
        self.assertEqual(self._reservas(), (2, [("res_001", "terminada"), ("res_002", "terminada")]))

    def test_si_una_reserva_no_sale_se_anula_la_anterior_sin_llamar_a_codex(self):
        self._dos_partes()
        for nombre, salida_reserva, esperado, resultados in (
                ("sin cuota", 3, 4, ["sin_cuota"]), ("error", 1, 1, [])):
            with self.subTest(nombre):
                self.repartir_log_path.unlink(missing_ok=True)
                antes = len(self._revisiones())
                self._cfg_repartir({"reservar_exits": [0, salida_reserva]})
                self.assertEqual(self._correr(), esperado)
                self.assertEqual(self._reservas(), (2, [("res_001", "anulada")]))
                self.assertEqual(self._execs(), 0)
                self.assertEqual([r["resultado"] for r in self._revisiones()[antes:]], resultados)

    def test_una_falla_en_la_primera_parte_cierra_la_segunda_como_anulada(self):
        self._dos_partes()
        self._cfg_codex({"exec_exit": 1})
        self.assertEqual(self._correr(), 1)
        self.assertEqual(self._reservas(), (2, [("res_001", "terminada"), ("res_002", "anulada")]))

    def test_un_corte_al_reservar_no_deja_ninguna_abierta_ni_llama_a_codex(self):
        self._sin_morir_por_sigterm()
        self._dos_partes()
        for numero in (1, 2):
            with self.subTest(numero=numero):
                self.repartir_log_path.unlink(missing_ok=True)
                self._cfg_repartir({"senal_al_reservar": numero})
                self.assertEqual(self._correr(), 1)
                pedidas, cierres = self._reservas()
                self.assertEqual(pedidas, numero)
                self.assertEqual(cierres, [(f"res_{n:03d}", "anulada") for n in range(1, numero + 1)])
                self.assertEqual(self._execs(), 0)
                self.assertIn("señal", self._revisiones()[-1]["motivo"])

    def test_un_corte_en_una_parte_o_al_cerrar_no_deja_ninguna_abierta(self):
        self._sin_morir_por_sigterm()
        self._dos_partes()
        with mock.patch.object(self.mod, "_correr_parte", side_effect=self.mod._Interrupcion(signal.SIGTERM)):
            self.assertEqual(self._correr(), 1)
        self.assertEqual(self._reservas(), (2, [("res_001", "terminada"), ("res_002", "anulada")]))
        self.repartir_log_path.unlink()
        self._cfg_repartir({"senal_al_cerrar": "res_001"})
        self.assertEqual(self._correr(), 0)
        self.assertEqual(self._reservas(), (2, [("res_001", "terminada"), ("res_002", "terminada")]))

    def test_dos_partes_miden_una_vez_antes_y_una_despues(self):
        self.commit({"paq_a/a.py": "a = '" + "x" * 150_000 + "'\n", "paq_b/b.py": "b = '" + "y" * 150_000 + "'\n",
                     "intent/x/avance.md": "# Avance\ndos partes\n"})
        self._cfg_codex({"llamadas": [{"respuesta": respuesta_valida(["paq_a/a.py"])},
                                      {"respuesta": respuesta_valida(["paq_b/b.py"])}]})
        self._cfg_cuota([90, 70], [60, 66])
        self.assertEqual(self._correr(), 0)
        self.assertEqual([execs for _, execs in self._cuotas()], [0, 2])
        self.assertEqual(self._medida(), ({"5h": 90, "semana": 70}, {"5h": 60, "semana": 66}))

    def test_una_lectura_que_falla_avisa_y_no_cambia_el_resultado(self):
        fallo = json.dumps({"codigo": "sin_sesion", "ventanas": None})
        for nombre, lecturas, esperado, codigo in (
            ("antes", (fallo, [60, 66]), (None, {"5h": 60, "semana": 66}), "sin_sesion"),
            ("despues", ([90, 70], "no es json"), ({"5h": 90, "semana": 70}, None), "JSONDecodeError"),
        ):
            with self.subTest(falla=nombre):
                self._cambio(nota=nombre, texto=f"def f():\n    return 2\n# {nombre}\n")
                self._codex()
                self._cfg_cuota(*lecturas)
                salida = io.StringIO()
                with contextlib.redirect_stderr(salida):
                    self.assertEqual(self._correr(), 0)
                rev = self._revisiones()[-1]
                self.assertEqual(rev["resultado"], "completa")
                self.assertEqual((rev["consumo"]["antes"], rev["consumo"]["despues"]), esperado)
                [aviso] = [json.loads(x) for x in salida.getvalue().splitlines() if "leer_cuota" in x]
                self.assertEqual((aviso["level"], aviso["code"], aviso["momento"]), ("WARNING", codigo, nombre))

    def test_si_codex_no_arranca_no_se_lee_la_cuota(self):
        self._cambio()
        self._cfg_codex({"debug_exit": 1})
        self.assertEqual(self._correr(), 1)
        self.assertEqual(self._cuotas(), [])
        self.assertEqual(self._medida(), (None, None))

    def test_la_lectura_de_cuota_no_cuenta_como_otra_sesion(self):
        sesion = self.home / ".codex" / "sessions" / "propia.jsonl"
        sesion.parent.mkdir(parents=True)
        sesion.write_text("{}", encoding="utf-8")
        self._cambio()
        self._codex()
        self._cfg_cuota(tocar=str(sesion))
        self.assertEqual(self._correr(), 0)
        self.assertEqual(len(self._cuotas()), 2)
        self.assertFalse(self._revisiones()[0]["consumo"]["otra_sesion"])

    def test_ci_faltante_incluye_sin_ci_en_pedido(self):
        self.commit({"src/a.py": "def f():\n    return 2\n", "intent/x/avance.md": "# Avance\nci\n"})
        self._cfg_gh({"exit": 1, "stderr": "boom"})
        self._cfg_codex({"respuesta": respuesta_valida(["src/a.py"], ("REQ-1",))})
        self.assertEqual(self._correr(), 0)
        prompt = self._leer_jsonl(self.codex_log_path)[1]["prompt"]
        self.assertIn("sin CI", prompt)
        self.assertIn("gh salió 1", prompt)

    def test_sin_cuota_salida_3_no_llama_codex_y_anota_hora(self):
        self.commit({"src/a.py": "def f():\n    return 2\n", "intent/x/avance.md": "# Avance\ncuota\n"})
        self._cfg_repartir({"reservar_exit": 3})
        self._cfg_codex({"respuesta": respuesta_valida(["src/a.py"], ("REQ-1",))})

        codigo = self._correr()
        self.assertEqual(codigo, 4)
        self.assertEqual(self._leer_jsonl(self.codex_log_path), [])
        self.assertEqual([c["cmd"] for c in self._leer_jsonl(self.repartir_log_path)], ["reservar"])
        [rev] = [e for e in self._eventos() if e["evento"] == "revision"]
        self.assertEqual(rev["resultado"], "sin_cuota")
        self.assertIn("2026-12-30T22:00:00Z", rev["motivo"])

    def test_repartir_sin_reservar_no_arranca(self):
        self.commit({"src/a.py": "def f():\n    return 2\n", "intent/x/avance.md": "# Avance\nrep\n"})
        self._cfg_repartir({"sin_comandos": True})
        self.assertEqual(self._correr(), 1)
        self.assertEqual(self._leer_jsonl(self.codex_log_path), [])
        self.assertEqual(self._eventos(), [])

    def test_app_en_debug_no_arranca_y_anula_reserva(self):
        self.commit({"src/a.py": "def f():\n    return 2\n", "intent/x/avance.md": "# Avance\napp\n"})
        self._cfg_codex({"debug_output": {"apps": ["gmail"]}})
        self.assertEqual(self._correr(), 1)
        self.assertEqual([c["cmd"] for c in self._leer_jsonl(self.codex_log_path)], ["debug"])
        rep_calls = self._leer_jsonl(self.repartir_log_path)
        self.assertEqual([c["cmd"] for c in rep_calls], ["reservar", "cerrar"])
        self.assertIn("anulada", rep_calls[1]["args"])
        [rev] = [e for e in self._eventos() if e["evento"] == "revision"]
        self.assertEqual(rev["resultado"], "fallida")
        self.assertFalse((self.control / "integridad" / f"{rev['id']}.json").exists())

    def test_app_en_eventos_json_deja_fallida_sin_recibo(self):
        self.commit({"src/a.py": "def f():\n    return 2\n", "intent/x/avance.md": "# Avance\napp2\n"})
        self._cfg_codex({
            "respuesta": respuesta_valida(["src/a.py"], ("REQ-1",)),
            "eventos": [
                {"type": "item.started", "item": {"type": "mcp_tool_call", "server": "apps"}},
                {"type": "turn.completed", "usage": {"input_tokens": 10, "cached_input_tokens": 0, "output_tokens": 5}},
            ],
        })
        self.assertEqual(self._correr(), 1)
        [rev] = [e for e in self._eventos() if e["evento"] == "revision"]
        self.assertEqual(rev["resultado"], "fallida")
        self.assertFalse((self.control / "integridad" / f"{rev['id']}.json").exists())
        rep_calls = self._leer_jsonl(self.repartir_log_path)
        self.assertIn("terminada", rep_calls[1]["args"])

    def test_json_cortado_queda_incompleta_y_cierra_reserva(self):
        self.commit({"src/a.py": "def f():\n    return 2\n", "intent/x/avance.md": "# Avance\ncorte\n"})
        self._cfg_codex({"salida_raw": '{"codigo_correcto": {"vered'})
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            self.assertEqual(self._correr(), 4)
        [rev] = [e for e in self._eventos() if e["evento"] == "revision"]
        self.assertEqual(rev["resultado"], "incompleta")
        archivo = self.control / "integridad" / f"{rev['id']}.json"
        guardado = json.loads(archivo.read_text(encoding="utf-8"))
        self.assertEqual(guardado["sin_leer"], '{"codigo_correcto": {"vered')
        self.assertTrue(guardado["problemas"])
        self.assertIn(str(archivo), salida.getvalue())
        rep_calls = self._leer_jsonl(self.repartir_log_path)
        self.assertEqual([c["cmd"] for c in rep_calls], ["reservar", "cerrar"])
        self.assertIn("terminada", rep_calls[1]["args"])

    def test_critico_en_archivo_borrado_y_renombrado_verifica_en_base(self):
        self.git("mv", "src/b.py", "src/b_ren.py")
        (self.repo / "intent/x/avance.md").write_text("# Avance\nrenombre\n", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-qm", "renombrar")
        critico = hallazgo_base(archivo="src/b.py", linea=2, cita="return 42", observado="Falla al mover.")
        self._cfg_codex({"respuesta": respuesta_valida(["src/b.py", "src/b_ren.py"], ("REQ-1",), hallazgos=[critico])})
        self.assertEqual(self._correr(), 0)
        evs = self._eventos()
        [crit] = [e for e in evs if e["evento"] == "critico"]
        self.assertEqual(crit["estado"], "abierto")
        self.assertEqual(crit["ruta"], "src/b.py")
        self.assertEqual(crit["linea"], 2)

    def test_dos_correr_a_la_vez_sobre_la_misma_rama_rechaza_la_segunda(self):
        self.commit({"src/a.py": "def f():\n    return 2\n", "intent/x/avance.md": "# Avance\nlock\n"})
        import fcntl
        import hashlib as _h
        locks_dir = self.control / "integridad-locks"
        locks_dir.mkdir(parents=True, exist_ok=True)
        lock_file = locks_dir / (_h.sha256(b"rama").hexdigest() + ".lock")
        fd = os.open(lock_file, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            codigo = self._correr()
            self.assertEqual(codigo, 4)
            self.assertEqual(self._leer_jsonl(self.repartir_log_path), [])
            self.assertEqual(self._leer_jsonl(self.codex_log_path), [])
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)

    def test_muerte_abrupta_no_traba_el_reintento(self):
        self.commit({"src/a.py": "def f():\n    return 2\n", "intent/x/avance.md": "# Avance\nkill\n"})
        self._cfg_codex({
            "respuesta": respuesta_valida(["src/a.py"], ("REQ-1",)),
            "sleep_s": 5,
        })
        proc = subprocess.Popen(
            [sys.executable, str(SCRIPTS / "integridad_correr.py"), "--rama", "rama"],
            cwd=self.repo,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=dict(os.environ),
        )
        try:
            import time
            deadline = time.time() + 5
            while time.time() < deadline and not self.codex_log_path.is_file():
                time.sleep(0.05)
            self.assertTrue(self.codex_log_path.is_file(), "codex no llegó a arrancar")
            proc.send_signal(signal.SIGKILL)
            proc.wait(timeout=5)
        finally:
            if proc.stdout:
                proc.stdout.close()
            if proc.stderr:
                proc.stderr.close()

        self._cfg_codex({"respuesta": respuesta_valida(["src/a.py"], ("REQ-1",))})
        self.assertEqual(self._correr(), 0)
        [rev] = [e for e in self._eventos() if e["evento"] == "revision"]
        self.assertEqual(rev["resultado"], "completa")
        self.assertEqual(rev["pasada"], 1)

    def test_segunda_pasada_solo_envia_lo_nuevo_y_cuarta_se_rechaza(self):
        self.commit({"src/a.py": "def f():\n    return 2\n", "intent/x/avance.md": "# Avance\np1\n"})
        crit = hallazgo_base(archivo="src/a.py", linea=2, cita="return 2", observado="Valor inválido.")
        self._cfg_codex({"respuesta": respuesta_valida(["src/a.py"], ("REQ-1",), hallazgos=[crit])})
        self.assertEqual(self._correr(), 0)
        [crit_ev] = [e for e in self._eventos() if e["evento"] == "critico"]
        kid = crit_ev["id"]

        # Segunda pasada: suma src/c.py; src/a.py no cambia -> solo diff de src/c.py y crítico abierto.
        self.commit({"src/c.py": "def g():\n    return 3\n"})
        self.codex_log_path.unlink()
        self.codex_estado_path.unlink()
        self._cfg_codex({
            "respuesta": respuesta_valida(
                ["src/c.py"],
                ("REQ-1",),
                criticos=[{"id": kid, "estado": "arreglado", "evidencia": "Cubierto en src/c.py."}],
            )
        })
        self.assertEqual(self._correr(), 0)
        prompt_p2 = self._leer_jsonl(self.codex_log_path)[1]["prompt"]
        self.assertIn("src/c.py", prompt_p2)
        self.assertIn(kid, prompt_p2)
        self.assertNotIn("+++ b/src/a.py", prompt_p2)
        evs = self._eventos()
        revs = [e for e in evs if e["evento"] == "revision"]
        self.assertEqual([r["pasada"] for r in revs], [1, 2])
        with contextlib.chdir(self.repo):
            self.assertEqual(self.integridad.criticos(evs)[kid]["estado"], "arreglado")

        # Tercera pasada.
        self.commit({"src/d.py": "def h():\n    return 4\n"})
        self.codex_estado_path.unlink()
        self._cfg_codex({"respuesta": respuesta_valida(["src/d.py"], ("REQ-1",))})
        self.assertEqual(self._correr(), 0)

        # Cuarta pasada: se rechaza sin gastar cuota.
        self.commit({"src/e.py": "def j():\n    return 5\n"})
        self.repartir_log_path.unlink()
        self.codex_log_path.unlink()
        self.assertEqual(self._correr(), 4)
        self.assertEqual(self._leer_jsonl(self.repartir_log_path), [])
        self.assertEqual(self._leer_jsonl(self.codex_log_path), [])

    def test_retirado_sin_replica_no_cierra_y_con_replica_si(self):
        self.commit({"src/a.py": "def f():\n    return 2\n", "intent/x/avance.md": "# Avance\nrep1\n"})
        crit = hallazgo_base(archivo="src/a.py", linea=2, cita="return 2", observado="Duda.")
        self._cfg_codex({"respuesta": respuesta_valida(["src/a.py"], ("REQ-1",), hallazgos=[crit])})
        self.assertEqual(self._correr(), 0)
        [crit_ev] = [e for e in self._eventos() if e["evento"] == "critico"]
        kid = crit_ev["id"]

        # Sin réplica: Astra devuelve retirado pero sigue abierto.
        self.commit({"src/c.py": "def g():\n    return 3\n"})
        self.codex_estado_path.unlink()
        self._cfg_codex({
            "respuesta": respuesta_valida(
                ["src/c.py"],
                ("REQ-1",),
                criticos=[{"id": kid, "estado": "retirado", "evidencia": "Retirado."}],
            )
        })
        self.assertEqual(self._correr(), 0)
        with contextlib.chdir(self.repo):
            self.assertEqual(self.integridad.criticos(self._eventos())[kid]["estado"], "abierto")

        # Con réplica: Astra devuelve retirado y pasa a refutado.
        with contextlib.chdir(self.repo):
            self.integridad.anotar({
                "evento": "replica",
                "critico": kid,
                "worker": "ctx_revisor1",
                "evidencia": "Prueba repetible demuestra falso positivo.",
            })
        self.commit({"src/d.py": "def h():\n    return 4\n"})
        self.codex_estado_path.unlink()
        self._cfg_codex({
            "respuesta": respuesta_valida(
                ["src/d.py"],
                ("REQ-1",),
                criticos=[{"id": kid, "estado": "retirado", "evidencia": "Confirmado con réplica."}],
            )
        })
        self.assertEqual(self._correr(), 0)
        with contextlib.chdir(self.repo):
            self.assertEqual(self.integridad.criticos(self._eventos())[kid]["estado"], "refutado")

    def test_suelto_sin_pedido_usa_mensajes_de_commit_y_con_pedido_lee_orca(self):
        self.commit({"supervisar/skills/supervisar/scripts/x.py": "x = 1\n"}, "ARREGLO_SUELTO_MSG")
        self._cfg_codex({"respuesta": respuesta_valida(["supervisar/skills/supervisar/scripts/x.py"], ())})
        self.assertEqual(self._correr(), 0)
        prompt = self._leer_jsonl(self.codex_log_path)[1]["prompt"]
        self.assertIn("ARREGLO_SUELTO_MSG", prompt)
        self.assertIn("suelto", prompt)

        self.commit({"supervisar/skills/supervisar/scripts/x.py": "x = 2\n"}, "OTRO_SUELTO")
        self.codex_log_path.unlink()
        self.codex_estado_path.unlink()
        real_estado = self.mod.control._cargar_estado()
        with mock.patch.object(real_estado, "inbox", return_value=[{"id": "msg_abc123", "subject": "Arreglar x", "body": "PEDIDO_ORCA_BODY"}]), \
             mock.patch.object(self.mod.control, "_cargar_estado", return_value=real_estado):
            self.assertEqual(self._correr(pedido="msg_abc123"), 0)
        prompt2 = self._leer_jsonl(self.codex_log_path)[1]["prompt"]
        self.assertIn("PEDIDO_ORCA_BODY", prompt2)

    def test_fallida_incompleta_y_sin_cuota_no_suman_pasada(self):
        self.commit({"src/a.py": "def f():\n    return 2\n", "intent/x/avance.md": "# Avance\nno_suma\n"})
        self._cfg_repartir({"reservar_exit": 3})
        self.assertEqual(self._correr(), 4)
        self._cfg_repartir({})
        self._cfg_codex({"salida_raw": "{cortado"})
        self.assertEqual(self._correr(), 4)
        self._cfg_codex({"exec_exit": 1, "exec_stderr": "error"})
        self.assertEqual(self._correr(), 1)
        self._cfg_codex({"respuesta": respuesta_valida(["src/a.py"], ("REQ-1",))})
        self.assertEqual(self._correr(), 0)
        revs = [e for e in self._eventos() if e["evento"] == "revision"]
        self.assertEqual([r["resultado"] for r in revs], ["sin_cuota", "incompleta", "fallida", "completa"])
        self.assertEqual([r["pasada"] for r in revs], [1, 1, 1, 1])

    def test_mas_de_tres_partes_en_correr_no_gasta_cuota(self):
        archivos = {f"p{i}/a.py": f"v = '{chr(97 + i) * 350_000}'\n" for i in range(4)}
        archivos["intent/x/avance.md"] = "# Avance\ngrande\n"
        self.commit(archivos)
        self.assertEqual(self._correr(), 4)
        self.assertEqual(self._leer_jsonl(self.repartir_log_path), [])
        self.assertEqual(self._leer_jsonl(self.codex_log_path), [])

    def test_sigterm_cierra_reserva_como_terminada_y_borra_copia(self):
        self.commit({"src/a.py": "def f():\n    return 2\n", "intent/x/avance.md": "# Avance\nsig\n"})
        self._cfg_codex({"respuesta": respuesta_valida(["src/a.py"], ("REQ-1",)), "sleep_s": 10})
        proc = subprocess.Popen(
            [sys.executable, str(SCRIPTS / "integridad_correr.py"), "--rama", "rama"],
            cwd=self.repo,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=dict(os.environ),
        )
        try:
            import time
            deadline = time.time() + 5
            while time.time() < deadline:
                if any(c["cmd"] == "exec" for c in self._leer_jsonl(self.codex_log_path)):
                    break
                time.sleep(0.05)
            exec_calls = [c for c in self._leer_jsonl(self.codex_log_path) if c["cmd"] == "exec"]
            self.assertEqual(len(exec_calls), 1, "codex exec no llegó a arrancar")
            copia_dir = Path(exec_calls[0]["cwd"])
            proc.send_signal(signal.SIGTERM)
            proc.wait(timeout=5)
        finally:
            if proc.stdout:
                proc.stdout.close()
            if proc.stderr:
                proc.stderr.close()

        self.assertEqual(proc.returncode, 1)
        self.assertFalse(copia_dir.exists())
        rep_calls = self._leer_jsonl(self.repartir_log_path)
        self.assertEqual([c["cmd"] for c in rep_calls], ["reservar", "cerrar"])
        self.assertIn("terminada", rep_calls[1]["args"])
        [rev] = [e for e in self._eventos() if e["evento"] == "revision"]
        self.assertEqual(rev["resultado"], "fallida")
        self.assertTrue(rev["consumo"]["cortada"])

    def test_rama_desactualizada_y_varios_intents_se_rechazan_sin_cuota(self):
        self.commit({"src/a.py": "def f():\n    return 2\n"})
        self.git("checkout", "-q", "main")
        self.commit({"README.md": "avance main\n"}, "main avanza")
        self.git("checkout", "-q", "rama")
        self.assertEqual(self._correr(), 4)
        self.assertEqual(self._leer_jsonl(self.repartir_log_path), [])

        self.git("merge", "-q", "--no-edit", "main")
        self.commit({
            "intent/x/avance.md": "# Avance\ndos\n",
            "intent/y/intent.md": "# Y\nEstado: aceptado\n",
            "intent/y/spec.md": "# Spec Y\n- REQ-2 MUST: otro\n",
        })
        self.assertEqual(self._correr(), 4)
        self.assertEqual(self._leer_jsonl(self.repartir_log_path), [])

    def test_multiparte_verifica_cobertura_de_req_entre_partes(self):
        self.commit({
            "paq_a/a.py": "a = '" + ("x" * 150_000) + "'\n",
            "paq_b/b.py": "b = '" + ("y" * 150_000) + "'\n",
            "intent/x/spec.md": "# Spec\nEstado: aceptado\n\n- REQ-1 MUST: a\n- REQ-2 MUST: b\n",
        })
        r1 = respuesta_valida(["paq_a/a.py"], ("REQ-1", "REQ-2"))
        r1["requisitos"][1]["veredicto"] = "fuera_de_esta_parte"
        r2 = respuesta_valida(["paq_b/b.py"], ("REQ-1", "REQ-2"), sirve="fuera_de_esta_parte")
        r2["requisitos"][0]["veredicto"] = "fuera_de_esta_parte"
        self._cfg_codex({"llamadas": [{"respuesta": r1}, {"respuesta": r2}]})
        self.assertEqual(self._correr(), 0)
        [rev] = [e for e in self._eventos() if e["evento"] == "revision"]
        self.assertEqual(rev["partes"], 2)
        self.assertEqual(rev["consumo"]["entrada"], 200)

        # Si REQ-2 queda fuera en ambas partes -> incompleta sin recibo.
        self.commit({"paq_c/c.py": "c = 1\n"})
        self.codex_estado_path.unlink()
        r2_mal = respuesta_valida(["paq_c/c.py"], ("REQ-1", "REQ-2"), sirve="fuera_de_esta_parte")
        r2_mal["requisitos"][0]["veredicto"] = "fuera_de_esta_parte"
        r2_mal["requisitos"][1]["veredicto"] = "fuera_de_esta_parte"
        self._cfg_codex({"llamadas": [{"respuesta": r2_mal}]})
        self.assertEqual(self._correr(), 4)
        revs = [e for e in self._eventos() if e["evento"] == "revision"]
        self.assertEqual(revs[-1]["resultado"], "incompleta")
        guardado = json.loads((self.control / "integridad" / f"{revs[-1]['id']}.json").read_text(encoding="utf-8"))
        self.assertTrue(any("REQ-2" in p for p in guardado["problemas"]))
        self.assertTrue(guardado["partes"])


# El repo temporal y los dobles de CorrerE2E, sin sus casos.
Arnes = type("Arnes", (unittest.TestCase,), {
    nombre: valor for nombre, valor in vars(CorrerE2E).items() if not nombre.startswith("test_")})


class Base(Arnes):
    def _en_main(self, archivos):
        self.git("checkout", "-q", "main")
        self.commit(archivos, "en main")
        self.git("checkout", "-q", "-B", "rama", "main")

    def _freno(self, sueltos=False):
        with contextlib.chdir(self.repo):
            self.integridad.anotar({"evento": "modo", "modo": "freno", "sueltos": sueltos,
                                    "referencia": "msg_modo"})

    def _motivos(self, anterior="main", nuevo="rama"):
        with contextlib.chdir(self.repo):
            return [f["motivo"] for f in self.integridad.revisar(anterior, nuevo, puerta=True)]

    def _correr_con_salida(self, rama="rama"):
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            status = self._correr(rama)
        return status, salida.getvalue()


class CierresYCriticos(Base):
    def test_critico_de_un_suelto_en_archivo_sin_cambios_frena_y_se_contesta(self):
        """REQ-8: el pedido invita a citar a quien llama; ese crítico también tiene que frenar."""
        self._en_main({"hooks/h.py": "def f():\n    return 1\n", "hooks/llama.py": "f()\n"})
        self._freno(sueltos=True)
        self.commit({"hooks/h.py": "def g():\n    return 1\n"})
        self._cfg_codex({"respuesta": respuesta_valida(
            ["hooks/h.py"], (), hallazgos=[hallazgo_base("hooks/llama.py", 1, "f()")])})
        self.assertEqual(self._correr(), 0)
        [kid] = self._criticos()
        self.assertIn("critico_abierto", self._motivos())
        self.commit({"hooks/h.py": "def g():\n    return 2\n"})
        self._codex((), criticos=[{"id": kid, "estado": "mantenido", "evidencia": "e"}])
        self._cfg_codex({"respuesta": respuesta_valida(
            ["hooks/h.py"], (), criticos=[{"id": kid, "estado": "mantenido", "evidencia": "e"}])})
        self.assertEqual(self._correr(), 0)
        self.assertIn(kid, self._prompt())
        self.assertIn("critico_abierto", self._motivos())

    def test_un_intent_creado_y_archivado_en_la_rama_se_puede_revisar(self):
        self._freno()
        self.commit({"src/nuevo.py": "x = 1\n", "intent/y/intent.md": "# Intent\nEstado: aceptado\n",
                     "intent/y/spec.md": "- REQ-1 MUST: x\n"})
        (self.repo / "intent/archivo").mkdir(parents=True)
        self.git("mv", "intent/y", "intent/archivo/y")
        self.git("commit", "-qm", "archivar y")
        self._codex(("src/nuevo.py",))
        self.assertEqual(self._correr(), 0)
        self.assertIn("### intent/archivo/y/spec.md", self._prompt())
        self.assertEqual(self._motivos(), [])

    def test_aplazo_hecho_durante_una_corrida_sigue_pendiente(self):
        """REQ-2: una revisión de otro contenido no cubre un aplazo hecho mientras corría."""
        self.git("checkout", "-q", "-b", "otra", "main")
        self.commit({"src/a.py": "def f():\n    return 'sin revisar'\n", "intent/x/avance.md": "otra\n"})
        self.git("checkout", "-q", "rama")
        self._cambio()
        self._codex()
        original = self.mod.ejecutar

        def con_entrega_en_el_medio(*args, **kwargs):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(self.integridad.main(["aplazar", "--rama", "otra", "--intent", "x"]), 0)
            self.git("checkout", "-q", "main")
            self.git("merge", "-q", "--no-ff", "-m", "entrega", "otra")
            return original(*args, **kwargs)

        with mock.patch.object(self.mod, "ejecutar", con_entrega_en_el_medio):
            self.assertEqual(self._correr(), 0)
        self._freno()
        self.git("checkout", "-q", "-b", "cierre", "main")
        (self.repo / "intent/archivo").mkdir(parents=True)
        self.git("mv", "intent/x", "intent/archivo/x")
        self.git("commit", "-qm", "archivar x")
        self.assertIn("aplazo_pendiente", self._motivos("main", "cierre"))

    def test_entregas_integradas_con_squash_no_agotan_las_pasadas(self):
        """REQ-7: el tope es de pasadas de un cambio, no de entregas de un intent."""
        for entrega in range(1, 5):
            self.git("checkout", "-q", "-B", "rama", "main")
            self._cambio(f"def f():\n    return {entrega + 1}\n", str(entrega))
            self._codex()
            status, salida = self._correr_con_salida()
            self.assertEqual(status, 0, f"entrega {entrega}: {salida}")
            self.git("checkout", "-q", "main")
            self.git("merge", "-q", "--squash", "rama")
            self.git("commit", "-qm", f"entrega {entrega} (squash)")

    def test_un_critico_mantenido_no_se_cierra_con_una_respuesta_contradictoria(self):
        """REQ-8: «mantenido» y «arreglado» a la vez no confirman el arreglo."""
        self._cambio()
        self._codex(hallazgos=[self._critico()])
        self.assertEqual(self._correr(), 0)
        [kid] = self._criticos()
        self._cambio("def f():\n    return 3\n", "otra")
        self._codex(criticos=[{"id": kid, "estado": estado, "evidencia": "e"}
                              for estado in ("mantenido", "arreglado")])
        self.assertEqual(self._correr(), 4)
        self.assertEqual(self._criticos()[kid]["estado"], "abierto")

    def _dos_partes(self, *respuestas):
        self._cambio()
        self._codex(hallazgos=[self._critico()])
        self.assertEqual(self._correr(), 0)
        [kid] = self._criticos()
        self.commit({"paq_a/a.py": "a = '" + "x" * 150_000 + "'\n",
                     "paq_b/b.py": "b = '" + "y" * 150_000 + "'\n"})
        self.codex_estado_path.unlink()
        contesta = [{"id": kid, "estado": "arreglado", "evidencia": "e"}]
        self._cfg_codex({"llamadas": [
            {"respuesta": respuesta_valida([ruta], criticos=contesta if toca else [])}
            for ruta, toca in respuestas]})
        return kid

    def test_un_critico_contestado_fuera_de_la_parte_1_deja_incompleta(self):
        kid = self._dos_partes(("paq_a/a.py", True), ("paq_b/b.py", True))
        self.assertEqual(self._correr(), 4)
        self.assertEqual(self._criticos()[kid]["estado"], "abierto")

    def test_un_critico_abierto_sin_contestar_deja_incompleta(self):
        self._cambio()
        self._codex(hallazgos=[self._critico()])
        self.assertEqual(self._correr(), 0)
        self._cambio("def f():\n    return 3\n", "otra")
        self._codex()
        self.assertEqual(self._correr(), 4)
        self.assertEqual(self._revisiones()[-1]["resultado"], "incompleta")

    def test_una_sospecha_no_crea_un_critico(self):
        self._cambio()
        self._codex(hallazgos=[hallazgo_base(cita="return 2", certeza="sospecha")])
        self.assertEqual(self._correr(), 0)
        self.assertEqual(self._criticos(), {})


class MismoCambio(Base):
    def _suelto(self, rama, archivos):
        self.git("checkout", "-q", "-B", rama, "main")
        self.commit(archivos)
        self.codex_estado_path.unlink(missing_ok=True)
        self.codex_log_path.unlink(missing_ok=True)
        self._cfg_codex({"respuesta": respuesta_valida(sorted(archivos), ())})

    def test_un_suelto_no_toma_como_anterior_la_revision_de_otra_rama(self):
        self._en_main({"hooks/h.py": "x = 0\n"})
        self._suelto("una", {"hooks/h.py": "x = 1\n"})
        self.assertEqual(self._correr("una"), 0)
        self._suelto("otra", {"hooks/h.py": "x = 0\nOTRA_RAMA = 1\n"})
        self.assertEqual(self._correr("otra"), 0)
        self.assertEqual(self._revisiones()[-1]["pasada"], 1)
        self.assertNotIn("x = 1", self._prompt())

        # La anterior propia se encuentra aunque haya una ajena más nueva.
        self.git("checkout", "-q", "una")
        self.commit({"hooks/h.py": "x = 2\n"})
        self.codex_estado_path.unlink()
        self.assertEqual(self._correr("una"), 0)
        self.assertEqual(self._revisiones()[-1]["pasada"], 2)
        self.assertNotIn("OTRA_RAMA", self._prompt())

    def test_un_intent_con_el_commit_reescrito_cuenta_la_pasada_y_lee_la_lista_entera(self):
        self.commit({"src/a.py": "def f():\n    return 2\n", "src/c.py": "SIN_CAMBIOS_DESPUES = 1\n",
                     "intent/x/avance.md": "v\n"})
        self._codex(("src/a.py", "src/c.py"))
        self.assertEqual(self._correr(), 0)
        (self.repo / "src/a.py").write_text("def f():\n    return 3\n", encoding="utf-8")
        self.git("commit", "-qa", "--amend", "--no-edit")
        self._codex(("src/a.py", "src/c.py"))
        self.assertEqual(self._correr(), 0)
        self.assertEqual(self._revisiones()[-1]["pasada"], 2)
        self.assertIn("+SIN_CAMBIOS_DESPUES", self._prompt())

    def test_un_critico_suelto_se_contesta_y_se_cierra_desde_el_intent(self):
        self._en_main({"hooks/h.py": "def f():\n    return 1\n"})
        self._freno(sueltos=True)
        self.commit({"hooks/h.py": "def f():\n    return 2\n", "intent/x/avance.md": "v\n"})
        self._codex(("hooks/h.py",))
        self.assertEqual(self._correr(), 0)
        self._suelto("suelta", {"hooks/h.py": "def f():\n    return 3\n"})
        self._cfg_codex({"respuesta": respuesta_valida(
            ["hooks/h.py"], (), hallazgos=[hallazgo_base("hooks/h.py", 2, "return 3")])})
        self.assertEqual(self._correr("suelta"), 0)
        [kid] = self._criticos()
        with contextlib.chdir(self.repo):
            self.integridad.anotar({"evento": "replica", "critico": kid, "worker": "ctx_r",
                                    "evidencia": "REPLICA_SUELTA"})
        self.git("checkout", "-q", "rama")
        self.assertIn("critico_abierto", self._motivos())
        self._codex((), criticos=[{"id": kid, "estado": "retirado", "evidencia": "e"}])
        self.assertEqual(self._correr(), 0)
        self.assertIn(kid, self._prompt())
        self.assertIn("REPLICA_SUELTA", self._prompt())
        self.assertEqual(self._criticos()[kid]["estado"], "refutado")
        self.assertEqual(self._motivos(), [])


class AlcancePorParte(Base):
    def test_solo_la_parte_1_tiene_que_evaluar_todos_los_req(self):
        self.commit({"paq_a/a.py": "a = '" + "x" * 150_000 + "'\n",
                     "paq_b/b.py": "b = '" + "y" * 150_000 + "'\n",
                     "intent/x/avance.md": "v\n"})
        self._cfg_codex({"llamadas": [
            {"respuesta": respuesta_valida(["paq_a/a.py"])},
            {"respuesta": respuesta_valida(["paq_b/b.py"])}]})
        self.assertEqual(self._correr(), 0)
        uno, dos = [c["prompt"] for c in self._leer_jsonl(self.codex_log_path) if c["cmd"] == "exec"]
        self.assertIn("contra la copia entera", uno)
        self.assertIn("no uses `fuera_de_esta_parte`", uno)
        self.assertNotIn("contra la copia entera", dos)
        self.assertIn("podés responder `fuera_de_esta_parte`", dos)

    def test_intent_con_barra_final_se_acepta_y_uno_invalido_se_rechaza(self):
        self._cambio()
        self._codex()
        salida = io.StringIO()
        with contextlib.redirect_stdout(salida):
            self.assertEqual(self._correr(intent="a/b/c"), 4)
        self.assertIn("Intent inválido: a/b/c", salida.getvalue())
        self.assertEqual(self._correr(intent="intent/x/"), 0)
        self.assertEqual(self._revisiones()[-1]["intent"], "intent/x")


class ArranqueYRecibo(Base):
    TURNO = {"type": "turn.completed", "usage": {"input_tokens": 1, "output_tokens": 1}}

    def setUp(self):
        super().setUp()
        self._cambio()

    def _con_eventos(self, **codex):
        self._cfg_codex({"respuesta": respuesta_valida(["src/a.py"]), **codex})
        status = self._correr()
        return status, self._revisiones()[-1]["resultado"]

    def test_un_aviso_de_reconexion_no_tira_una_revision_completa(self):
        """REQ-11: `exec --json` emite `error` en cada reintento y el turno sigue hasta completarse."""
        aviso = {"type": "error", "message": "Reconnecting... 1/5"}
        self.assertEqual(self._con_eventos(eventos=[aviso, self.TURNO]), (0, "completa"))

    def test_turn_failed_o_un_error_sin_turno_posterior_son_una_falla(self):
        for eventos in ([{"type": "turn.failed"}, self.TURNO], [self.TURNO, {"type": "error"}]):
            with self.subTest(eventos=eventos):
                self.codex_estado_path.unlink(missing_ok=True)
                self.assertEqual(self._con_eventos(eventos=eventos), (1, "fallida"))

    def test_sin_turn_completed_o_con_una_linea_invalida_no_hay_recibo(self):
        for crudo in ('{"type": "thread.started"}\n', "basura\n" + json.dumps(self.TURNO) + "\n"):
            with self.subTest(crudo=crudo):
                status, resultado = self._con_eventos(eventos_raw=crudo)
                self.assertNotEqual(status, 0)
                self.assertNotEqual(resultado, "completa")

    def test_si_falla_debug_prompt_input_no_arranca(self):
        self.assertEqual(self._con_eventos(debug_exit=1), (1, "fallida"))
        self.assertEqual([c["cmd"] for c in self._leer_jsonl(self.codex_log_path)], ["debug"])

    def test_un_debug_que_sale_con_error_no_vale_aunque_imprima(self):
        codex = self.bin_dir / "codex"
        doble = codex.read_text()
        codex.write_text('#!/bin/sh\n[ "$1" = debug ] && { echo "[]"; exit 1; }\n' + doble.split("\n", 1)[1])
        self.assertEqual(self._con_eventos(), (1, "fallida"))
        self.assertEqual(self._leer_jsonl(self.codex_log_path), [])

    def test_reservar_sin_ok_no_arranca(self):
        self._codex()
        self._cfg_repartir({"reservar_output": {"id": "res_1"}})
        self.assertEqual(self._correr(), 1)
        self.assertEqual(self._leer_jsonl(self.codex_log_path), [])

    def test_un_archivo_que_no_entra_o_mas_de_tres_partes_dicen_como_destrabar(self):
        grandes = {f"p{i}/a.py": f"v = '{chr(97 + i) * 350_000}'\n" for i in range(4)}
        for archivos in ({"package-lock.json": "x" * 500_000 + "\n"}, grandes):
            with self.subTest(archivos=len(archivos)):
                self.git("checkout", "-q", "-B", "rama", "main")
                self.commit({**archivos, "intent/x/avance.md": "grande\n"})
                status, salida = self._correr_con_salida()
                self.assertEqual(status, 4, salida)
                self.assertIn("pedir saltear --rama rama", salida)

    def test_informa_lo_generado_que_no_se_leyo(self):
        """REQ-6: «lo generado no se lee, y se informa»."""
        self.commit({"intent/x/avance.md": "g\n",
                     "graphify-out/graph.json": '{"n": 1}\n'})
        self._codex()
        status, salida = self._correr_con_salida()
        self.assertEqual(status, 0, salida)
        linea = "Generado y no leído: 1 archivo(s): graphify-out/graph.json"
        self.assertIn(linea, salida)
        self.assertIn(linea, self._prompt())

    def _al_cortar_la_terminal(self, previa):
        self._cfg_codex({"respuesta": respuesta_valida(["src/a.py"]), "sleep_s": 2})
        proc = subprocess.Popen([sys.executable, str(SCRIPTS / "integridad_correr.py"), "--rama", "rama"],
                                cwd=self.repo, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True,
                                preexec_fn=lambda: signal.signal(signal.SIGHUP, previa))
        limite = time.time() + 10
        while time.time() < limite and not any(c["cmd"] == "exec" for c in self._leer_jsonl(self.codex_log_path)):
            time.sleep(0.05)
        # Como al cerrar la terminal: la señal llega a todo el grupo.
        os.killpg(proc.pid, signal.SIGHUP)
        proc.wait(timeout=10)
        self.assertEqual([c["cmd"] for c in self._leer_jsonl(self.repartir_log_path)], ["reservar", "cerrar"])
        return self._revisiones()[-1]["resultado"]

    def test_cerrar_la_terminal_cierra_la_reserva(self):
        """REQ-12: con SIGHUP la reserva queda descontando hasta que renueve la ventana."""
        self.assertEqual(self._al_cortar_la_terminal(signal.SIG_DFL), "fallida")

    def test_con_sighup_ignorada_la_corrida_sigue(self):
        self.assertEqual(self._al_cortar_la_terminal(signal.SIG_IGN), "completa")


class Copia(Base):
    def _copia(self, mirar, archivos=("src/a.py",)):
        self._codex(archivos)
        visto = []
        original = self.mod._correr_parte

        def espiar(copia, *args, **kwargs):
            visto.append(mirar(copia))
            return original(copia, *args, **kwargs)

        with mock.patch.object(self.mod, "_correr_parte", espiar):
            status, salida = self._correr_con_salida()
        self.assertEqual(status, 0, salida)
        return visto[0]

    def test_un_enlace_absoluto_queda_como_enlace(self):
        self.git("checkout", "-q", "main")
        os.symlink("/usr/share/dict", self.repo / "enlace")
        self.git("add", "-A")
        self.git("commit", "-qm", "enlace")
        self.git("checkout", "-q", "-B", "rama", "main")
        self._cambio()
        self.assertEqual(self._copia(lambda c: os.readlink(c / "enlace")), "/usr/share/dict")

    def test_copia_el_commit_entero_sin_atributos_con_ejecucion_y_submodulos(self):
        self.git("checkout", "-q", "main")
        (self.repo / "vendor/lib").mkdir(parents=True)
        (self.repo / ".gitattributes").write_text("src/b.py export-ignore\n")
        (self.repo / "correr.sh").write_text("#!/bin/sh\n")
        (self.repo / "correr.sh").chmod(0o755)
        self.git("add", "-A")
        self.git("update-index", "--add", "--cacheinfo", "160000," + "1" * 40 + ",vendor/lib")
        self.git("commit", "-qm", "modos")
        self.git("checkout", "-q", "-B", "rama", "main")
        self._cambio()

        def mirar(copia):
            return ((copia / "src/b.py").is_file(), os.access(copia / "correr.sh", os.X_OK),
                    os.access(copia / "src/a.py", os.X_OK), list((copia / "vendor/lib").iterdir()))

        self.assertEqual(self._copia(mirar), (True, True, False, []))

    def test_un_arbol_con_un_enlace_y_una_carpeta_del_mismo_nombre_no_escribe_afuera(self):
        afuera = self.root / "afuera"
        afuera.mkdir()

        def objeto(tipo, datos):
            res = subprocess.run(["/usr/bin/git", "hash-object", "-t", tipo, "-w", "--stdin", "--literally"],
                                 cwd=self.repo, input=datos, capture_output=True, check=True)
            return res.stdout.decode().strip()

        def entrada(modo, nombre, oid):
            return f"{modo} {nombre}".encode() + b"\0" + bytes.fromhex(oid)

        dentro = objeto("tree", entrada("100644", "x", objeto("blob", b"escrito\n")))
        arbol = objeto("tree", entrada("120000", "d", objeto("blob", os.fsencode(afuera)))
                       + entrada("40000", "d", dentro))
        destino = self.root / "copia"
        destino.mkdir()
        with contextlib.chdir(self.repo), self.assertRaises(Exception):
            self.mod._extraer_archivo_tar(arbol, destino)
        self.assertEqual(list(afuera.iterdir()), [])



# El repo y los dobles de CorrerE2E, sin repetir sus casos.
ArnesCorrer = type("ArnesCorrer", (unittest.TestCase,), {
    nombre: valor for nombre, valor in vars(CorrerE2E).items() if not nombre.startswith("test_")})


class Stderr(ArnesCorrer):
    """Lo que dijo por stderr un comando externo llega al motivo y al evento."""

    def _capturar(self, nota="n"):
        self._cambio(nota=nota)
        salida, eventos = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(salida), contextlib.redirect_stderr(eventos):
            estado = self._correr()
        return estado, salida.getvalue(), [json.loads(x) for x in eventos.getvalue().splitlines() if x[:1] == "{"]

    def _doble(self, nombre, cuerpo):
        (self.bin_dir / nombre).write_text("#!/bin/sh\n" + cuerpo + "\n")

    def _falla_con(self, texto, nota="n"):
        estado, salida, eventos = self._capturar(nota)
        self.assertEqual(estado, 1, salida)
        self.assertIn(texto, salida)
        self.assertIn(texto, eventos[-1]["detalle"])
        return salida

    def test_codex_exec(self):
        self._cfg_codex({"exec_exit": 1, "exec_stderr": "linea uno\nse cayo el proveedor\n"})
        self.assertIn("linea uno se cayo el proveedor", self._falla_con("se cayo el proveedor"))
        self.assertIn("se cayo el proveedor", self._revisiones()[-1]["motivo"])

    def test_omite_claves_entrecomilladas_y_otras_formas(self):
        for texto in ('{"api_key": "valor1234567890"}', "Incorrect API key provided: valor1234567890",
                      "clave sk-proj-valor1234567890", "eyJhbGciOi.eyJzdWIiOi.valor1234567890"):
            with self.subTest(texto):
                self.assertEqual(self.mod._stderr(texto), "omitida: puede traer credenciales")

    def test_codex_exec_no_copia_credenciales_ni_todo_el_texto(self):
        self._cfg_codex({"exec_exit": 1, "exec_stderr": "Authorization: Bearer abc123def456\n"})
        self.assertNotIn("abc123def456", self._falla_con("omitida"))
        self._cfg_codex({"exec_exit": 1, "exec_stderr": "x" * 5000 + " fin del error\n"})
        self.assertLess(len(self._falla_con("fin del error", "o")), 900)

    def test_debug_prompt_input(self):
        self._cfg_codex({"debug_exit": 2, "debug_stderr": "perfil desconocido\n"})
        self._falla_con("perfil desconocido")

    def test_repartir_reservar(self):
        self._doble("repartir", "echo 'no hay base de cuota' >&2; exit 1")
        self._falla_con("no hay base de cuota")

    def test_repartir_cerrar(self):
        falso = f"{sys.executable} {FIXTURES / 'repartir_falso.py'}"
        self._doble("repartir", f'[ "$1" = cerrar ] && {{ echo "reserva vencida" >&2; exit 1; }}\n'
                                f'exec {falso} "$@"')
        self._codex()
        estado, salida, eventos = self._capturar()
        self.assertEqual(estado, 0, salida)
        [evento] = [e for e in eventos if e.get("operation") == "cerrar_cuota"]
        self.assertEqual(evento["detalle"], "reserva vencida")

    def test_sin_stderr_queda_como_antes(self):
        self._cfg_codex({"exec_exit": 1})
        estado, salida, eventos = self._capturar()
        self.assertIn("fallida: codex exec salió 1\n", salida)
        self.assertNotIn("detalle", eventos[-1])

    def test_salida_de_codex_ilegible_conserva_la_causa(self):
        self._codex()
        leer = Path.read_text

        def falla(ruta, *args, **kwargs):
            if ruta.name.startswith("supervisar-salida-"):
                raise PermissionError(13, "Permiso denegado")
            return leer(ruta, *args, **kwargs)

        with mock.patch.object(Path, "read_text", falla):
            estado, salida, _ = self._capturar()
        self.assertEqual(estado, 4, salida)
        self.assertIn("PermissionError: Permiso denegado", salida)

class Avisos(ArnesCorrer):
    """CI o House Rules que no se pudieron leer se dicen; que no haya corridas no es una falla."""

    def _capturar(self):
        self._cambio()
        self._codex()
        salida, eventos = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(salida), contextlib.redirect_stderr(eventos):
            self.assertEqual(self._correr(), 0)
        avisos = [e for e in map(json.loads, (x for x in eventos.getvalue().splitlines() if x[:1] == "{"))
                  if e["level"] == "WARNING"]
        return salida.getvalue(), avisos

    def _revisar(self, codigo, frase):
        salida, avisos = self._capturar()
        self.assertEqual(len([x for x in salida.splitlines() if frase in x]), 1, salida)
        self.assertEqual([e["code"] for e in avisos], [codigo])

    def test_gh_falla(self):
        self._cfg_gh({"exit": 1})
        self._revisar("gh_fallo", "No se pudo leer el CI")

    def test_gh_devuelve_json_invalido(self):
        (self.bin_dir / "gh").write_text("#!/bin/sh\necho nada\n")
        self._revisar("gh_json_invalido", "No se pudo leer el CI")

    def test_falta_gh(self):
        (self.bin_dir / "gh").unlink()
        real = shutil.which
        with mock.patch.object(shutil, "which", lambda n, *a, **k: None if n == "gh" else real(n, *a, **k)):
            self._revisar("gh_ausente", "No se pudo leer el CI")

    def test_house_rules_ilegibles(self):
        (self.home / ".claude" / "HOUSE-RULES.md").unlink()
        self._revisar("house_rules_ilegibles", "No se pudieron leer las House Rules")

    def test_sin_corridas_no_avisa(self):
        self._cfg_gh({"runs": []})
        salida, avisos = self._capturar()
        self.assertNotIn("No se pudo", salida)
        self.assertEqual(avisos, [])


class CorteConCritico(ArnesCorrer):
    """Un crítico confirmado de una parte comprobada no se pierde si la corrida no termina."""

    def _dos_partes(self, segunda):
        self.commit({"paq_a/a.py": "a = 1\n" * 40, "paq_b/b.py": "b = 1\n" * 40,
                     "intent/x/avance.md": "# Avance\n2\n"})
        critico = hallazgo_base(archivo="paq_a/a.py", linea=1, cita="a = 1", observado="Valor inválido.")
        self.primera = respuesta_valida(["paq_a/a.py"], hallazgos=[critico])
        self._cfg_codex({"llamadas": [{"respuesta": self.primera}, segunda]})
        self.codex_estado_path.unlink(missing_ok=True)
        salida = io.StringIO()
        integ = self.mod._cargar_integridad()
        with mock.patch.object(integ, "TOPE_BYTES", 600), contextlib.redirect_stdout(salida):
            estado = self._correr()
        return estado, salida.getvalue()

    def _anotado(self, salida, resultado):
        [kid] = self._criticos()
        orden = [e["evento"] for e in self._eventos()]
        self.assertEqual(orden, ["critico", "revision"])
        rev = self._revisiones()[-1]
        self.assertEqual((rev["resultado"], rev["partes"]), (resultado, 2))
        self.assertIn(kid, salida)
        self.assertIn("paq_a/a.py:1", salida)
        self.assertTrue((self.control / "integridad" / f"{rev['id']}.json").is_file(), salida)
        return kid

    def test_fallida(self):
        estado, salida = self._dos_partes({"exec_exit": 1})
        self.assertEqual(estado, 1, salida)
        kid = self._anotado(salida, "fallida")
        self._codex(("paq_a/a.py", "paq_b/b.py"),
                    criticos=[{"id": kid, "estado": "mantenido", "evidencia": "e"}])
        with contextlib.redirect_stdout(io.StringIO()):
            self._correr()
        self.assertIn(kid, self._prompt())

    def test_incompleta_no_anota_los_de_la_parte_con_problemas(self):
        rota = respuesta_valida([], hallazgos=[hallazgo_base(
            archivo="paq_b/b.py", linea=1, cita="b = 1", observado="Otro.")])
        estado, salida = self._dos_partes({"respuesta": rota})
        self.assertEqual(estado, 4, salida)
        self._anotado(salida, "incompleta")


class ArtefactoIlegible(ArnesCorrer):
    def test_corta_antes_de_reservar_y_dice_cual(self):
        self._cambio()
        self._codex()
        real = self.mod.freno.git_result

        def falla(*args, **kwargs):
            if args[:1] == ("show",) and args[1].endswith(":intent/x/spec.md"):
                return subprocess.CompletedProcess(args, 128, b"", b"objeto corrupto\n")
            return real(*args, **kwargs)

        salida = io.StringIO()
        with mock.patch.object(self.mod.freno, "git_result", falla), contextlib.redirect_stdout(salida):
            self.assertEqual(self._correr(), 1)
        self.assertIn("intent/x/spec.md", salida.getvalue())
        self.assertEqual(self._leer_jsonl(self.repartir_log_path), [])


if __name__ == "__main__":
    unittest.main()
