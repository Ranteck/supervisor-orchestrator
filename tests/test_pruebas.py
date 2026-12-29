"""Casos sembrados de tests-tocados: detectar, declarar y contar (REQ-1, 2, 7, 8, 10)."""
import contextlib
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "supervisar" / "scripts"
CLI = SCRIPTS / "pruebas.py"
CASOS = "def test_uno():\n    pass\n\n\ndef test_dos():\n    pass\n"
MAS = CASOS + "\n\ndef test_tres():\n    pass\n"
SECCION = "## Pruebas existentes que cambian\n"


def cargar(nombre, archivo):
    loader = importlib.machinery.SourceFileLoader(nombre, str(SCRIPTS / archivo))
    modulo = importlib.util.module_from_spec(importlib.util.spec_from_loader(nombre, loader))
    loader.exec_module(modulo)
    return modulo


def plan(*rutas, estado="Estado: aceptado", extra=""):
    lineas = "".join(f"- `{ruta}`: cambia el comportamiento\n" for ruta in rutas)
    return f"# Plan\n{estado}\n\n{SECCION}{lineas}{extra}\n## Contrato\n- `test/otra.py`: fuera de la sección\n"


class Base(unittest.TestCase):
    def setUp(self):
        environ = mock.patch.dict(os.environ)
        environ.start()
        self.addCleanup(environ.stop)
        os.environ.pop("SUPERVISAR_CONTROL_DIR", None)
        os.environ.pop("XDG_STATE_HOME", None)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        os.environ.update(HOME=str(self.root / "home"), GIT_CONFIG_NOSYSTEM="1",
                          GIT_CONFIG_GLOBAL="/dev/null")
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.test")
        self.git("config", "supervisar.principal", "main")
        self.commit({"tests/test_a.py": CASOS, "tests/test_b.py": CASOS + "# b\n", "src/a.py": "a = 1\n",
                     "tests/ci-exclusiones.txt": "# comentario\ntests/test_a.py | * | lenta\n"})
        self.git("checkout", "-qb", "rama")
        self.control = Path(os.environ["HOME"]) / ".local/state/supervisar-control/repos" / hashlib.sha256(
            os.fsencode((self.repo / ".git").resolve())).hexdigest()
        self.registro = self.control / "pruebas-tocadas.jsonl"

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
            destino.write_text(texto)
        self.git("add", "-A")
        self.git("commit", "-qm", mensaje)
        return self.git("rev-parse", "HEAD")

    def mover(self, origen, destino):
        (self.repo / destino).parent.mkdir(parents=True, exist_ok=True)
        self.git("mv", origen, destino)
        self.git("commit", "-qm", "mover")

    def integrar(self, rama="rama"):
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", "merge", rama)
        head = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", rama)
        return head

    def cli(self, *args, env=None):
        return subprocess.run([sys.executable, str(CLI), *args], cwd=self.repo, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, env=env)

    def revisar(self, funcion="revisar"):
        modulo = cargar("pruebas_bajo_test", "pruebas.py")
        anterior, nuevo = self.git("rev-parse", "main"), self.git("rev-parse", "HEAD")
        with contextlib.chdir(self.repo):
            return getattr(modulo, funcion)(anterior, nuevo)

    def rutas(self):
        return [fila["ruta"] for fila in self.revisar()]

    def frenadas(self, rama="rama"):
        result = self.cli("mirar", "--rama", rama)
        self.assertIn(result.returncode, (0, 4), result.stderr + result.stdout)
        rutas = [linea.split(" · ")[0].removeprefix("prueba tocada: ")
                 for linea in result.stdout.splitlines() if linea.endswith(" · frenada")]
        self.assertEqual(result.returncode, 4 if rutas else 0, result.stdout)
        return rutas

    def oid(self, ref, ruta):
        return self.git("rev-parse", f"{ref}:{ruta}")

    def sembrar(self, *filas):
        self.control.mkdir(parents=True, exist_ok=True)
        with self.registro.open("a") as archivo:
            for fila in filas:
                archivo.write(fila if isinstance(fila, str) else json.dumps(fila) + "\n")

    def destrabe(self, fila, desenlace="legitima", **cambios):
        return {"evento": "destrabe", "fecha": "2026-12-29T00:00:00+00:00", "ruta": fila["ruta"],
                "anterior": fila["anterior"], "nuevo": fila["nuevo"], "destino": fila["destino"],
                "desenlace": desenlace, "referencia": "msg_1", "por": "ctx_1", **cambios}


class Tocadas(Base):
    def test_editar_borrar_renombrar_frenan(self):
        self.commit({"tests/test_a.py": CASOS.replace("pass", "return", 1), "tests/test_b.py": None})
        filas = self.revisar()
        self.assertEqual([f["ruta"] for f in filas], ["tests/test_a.py", "tests/test_b.py"])
        self.assertEqual(filas[0]["anterior"], self.oid("main", "tests/test_a.py"))
        self.assertEqual(filas[0]["nuevo"], self.oid("HEAD", "tests/test_a.py"))
        self.assertIsNone(filas[0]["destino"])
        self.assertIsNone(filas[1]["nuevo"])
        self.assertIsNone(filas[1]["destino"])

    def test_renombre_lleva_destino(self):
        self.mover("tests/test_a.py", "tests/test_z.py")
        [fila] = self.revisar()
        self.assertEqual((fila["ruta"], fila["destino"]), ("tests/test_a.py", "tests/test_z.py"))
        self.assertEqual(fila["nuevo"], fila["anterior"])

    def test_sumar_casos_o_crear_no_frena(self):
        self.commit({"tests/test_a.py": MAS, "tests/test_nueva.py": CASOS, "src/a.py": "a = 2\n"})
        self.assertEqual(self.rutas(), [])

    def test_sumar_al_final_sin_salto_de_linea_no_frena(self):
        self.commit({"tests/test_a.py": "x = 1"})
        self.integrar()
        self.commit({"tests/test_a.py": "x = 1\ny = 2\n"})
        self.assertEqual(self.rutas(), [])

    def test_marcas_de_salteo_frenan(self):
        marcas = {"tests/a.py": "@unittest.skip('x')", "tests/b.py": "@pytest.mark.xfail",
                  "tests/c.py": "    self.skipTest('x')", "tests/d.js": "it.skip('x', f)",
                  "tests/e.ts": "xdescribe('x', f)", "tests/f.go": "\tt.Skip()",
                  "tests/g.rs": "#[ignore]", "tests/h.py": "@unittest.expectedFailure",
                  "tests/i.ts": "test.only('x', f)"}
        self.commit({ruta: "base\n" for ruta in marcas})
        self.integrar()
        self.commit({ruta: f"base\n{marca}\n" for ruta, marca in marcas.items()})
        self.assertEqual(self.rutas(), sorted(marcas))

    def test_marcas_de_salteo_adicionales_frenan_y_model_fit_no(self):
        self.commit({
            "tests/test_j.js": "it('a', () => {})\n",
            "tests/test_py.py": "def test_a():\n    assert True\n",
        })
        self.integrar()
        frenan = [
            ("tests/test_py.py", "@ unittest.skip('x')"),
            ("tests/test_py.py", "test_a = unittest.skip('x')(test_a)"),
            ("tests/test_py.py", "test_a = unittest.skipIf(True, 'x')(test_a)"),
            ("tests/test_py.py", "test_a = unittest.expectedFailure(test_a)"),
            ("tests/test_j.js", "fit('b', () => {})"),
            ("tests/test_j.js", '  fit("b", () => {})'),
            ("tests/test_j.js", "fit(`b`, () => {})"),
            ("tests/test_j.js", "fdescribe('s', () => {})"),
        ]
        for ruta, linea in frenan:
            with self.subTest(frena=linea):
                self.git("checkout", "-qB", "rama", "main")
                base = (self.repo / ruta).read_text()
                self.commit({ruta: base + linea + "\n"})
                self.assertEqual(self.rutas(), [ruta])
        pasan = [
            ("tests/test_py.py", "model.fit(x)"),
            ("tests/test_py.py", "model.fit('a')"),
            ("tests/test_j.js", "fit(x)"),
            ("tests/test_j.js", "fdescribe(x)"),
        ]
        for ruta, linea in pasan:
            with self.subTest(pasa=linea):
                self.git("checkout", "-qB", "rama", "main")
                base = (self.repo / ruta).read_text()
                self.commit({ruta: base + linea + "\n"})
                self.assertEqual(self.rutas(), [])

    def test_marca_en_prueba_nueva_o_en_codigo_no_frena(self):
        self.commit({"tests/test_n.py": "@unittest.skip('x')\n", "src/a.py": "a = 1\n@unittest.skip('x')\n"})
        self.assertEqual(self.rutas(), [])

    def test_exclusiones_frenan_solo_si_ganan_una_linea(self):
        base = "# comentario\ntests/test_a.py | * | lenta\n"
        for texto, esperado in ((base + "tests/test_b.py | * | rota\n", ["tests/ci-exclusiones.txt"]),
                                (base + "# otra nota\n\n", []), ("# comentario\n", [])):
            with self.subTest(texto=texto):
                self.commit({"tests/ci-exclusiones.txt": texto})
                self.assertEqual(self.rutas(), esperado)

    def test_que_es_una_prueba(self):
        pruebas = ["test/fixture.json", "__tests__/a.js", "x/foo_test.go", "web/a.spec.ts",
                   "tests/escenarios.md", "tests/con espacio ñ.py", "tests/con\nsalto.py"]
        otras = ["tests/README.md", "docs/a-spec.md", "src/latest.py", "intent/x/spec.md"]
        self.commit({ruta: "uno\n" for ruta in pruebas + otras})
        self.integrar()
        self.commit({ruta: "dos\n" for ruta in pruebas + otras})
        self.assertEqual(self.rutas(), sorted(pruebas))

    def test_nombre_igual_que_el_del_corredor(self):
        ci = (Path(__file__).resolve().parents[2] / "tests" / "ci.py").read_text()
        self.assertIn(repr(cargar("pruebas_nombre", "pruebas.py").PRUEBA.pattern)[1:-1].replace("\\\\", "\\"), ci)

    def test_archivar_un_intent_no_frena(self):
        self.commit({"intent/x/tests/test_i.py": CASOS})
        self.integrar()
        self.mover("intent/x", "intent/archivo/x")
        self.assertEqual(self.rutas(), [])

    def test_enlace_binario_y_crlf_en_pruebas_frenan(self):
        (self.repo / "tests/bin.dat").write_bytes(b"\x00\x01\x02\xff")
        (self.repo / "tests/crlf.py").write_bytes(b"def test_c():\r\n    pass\r\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "seed tipos")
        self.integrar()
        (self.repo / "tests/test_a.py").unlink()
        os.symlink("test_b.py", self.repo / "tests/test_a.py")
        (self.repo / "tests/bin.dat").write_bytes(b"\x00\x01\x02\xfe")
        (self.repo / "tests/crlf.py").write_bytes(b"def test_c():\n    pass\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "cambios tipos")
        self.assertEqual(self.rutas(), ["tests/bin.dat", "tests/crlf.py", "tests/test_a.py"])

    def test_submodulo_en_tests_frena(self):
        sub = self.root / "sub"
        sub.mkdir()
        subprocess.run(["/usr/bin/git", "init", "-q", "-b", "main"], cwd=sub, check=True)
        subprocess.run(["/usr/bin/git", "config", "user.name", "Fixture"], cwd=sub, check=True)
        subprocess.run(["/usr/bin/git", "config", "user.email", "fixture@example.test"], cwd=sub, check=True)
        (sub / "f.txt").write_text("1\n")
        subprocess.run(["/usr/bin/git", "add", "-A"], cwd=sub, check=True)
        subprocess.run(["/usr/bin/git", "commit", "-qm", "s1"], cwd=sub, check=True)
        s1 = subprocess.check_output(["/usr/bin/git", "rev-parse", "HEAD"], cwd=sub, text=True).strip()
        (sub / "f.txt").write_text("2\n")
        subprocess.run(["/usr/bin/git", "add", "-A"], cwd=sub, check=True)
        subprocess.run(["/usr/bin/git", "commit", "-qm", "s2"], cwd=sub, check=True)
        s2 = subprocess.check_output(["/usr/bin/git", "rev-parse", "HEAD"], cwd=sub, text=True).strip()
        self.git("update-index", "--add", "--cacheinfo", f"160000,{s1},tests/submod")
        self.git("commit", "-qm", "add submod")
        self.integrar()
        self.git("update-index", "--cacheinfo", f"160000,{s2},tests/submod")
        self.git("commit", "-qm", "bump submod")
        self.assertEqual(self.rutas(), ["tests/submod"])

    def test_exclusiones_nueva_frena(self):
        self.git("rm", "-q", "tests/ci-exclusiones.txt")
        self.git("commit", "-qm", "sin exclusiones")
        self.integrar()
        self.commit({"tests/ci-exclusiones.txt": "tests/test_a.py | * | lenta\n"})
        [fila] = self.revisar()
        self.assertEqual(fila["ruta"], "tests/ci-exclusiones.txt")
        self.assertIsNone(fila["anterior"])


class Declaradas(Base):
    def cambiar(self, archivos=None):
        self.commit({"tests/test_a.py": "nuevo\n", "tests/test_b.py": "nuevo\n", **(archivos or {})})

    def test_declarada_pasa_tambien_en_plan_con_sufijo(self):
        for nombre in ("plan.md", "plan-extra.md"):
            with self.subTest(nombre=nombre):
                self.cambiar({f"intent/x/{nombre}": plan("tests/test_a.py")})
                self.assertEqual(self.frenadas(), ["tests/test_b.py"])
                result = self.cli("mirar")
                self.assertIn("tests/test_a.py · ", result.stdout)
                self.assertIn(" · declarada", result.stdout)
                self.git("rm", "-q", f"intent/x/{nombre}")
                self.git("commit", "-qm", "sin plan")

    def test_renombre_se_declara_por_la_ruta_anterior(self):
        self.commit({"intent/x/plan.md": plan("tests/test_a.py")})
        self.mover("tests/test_a.py", "tests/test_z.py")
        self.assertEqual(self.rutas(), [])

    def test_agregada_tras_aceptar_no_cuenta(self):
        self.commit({"intent/x/plan.md": plan("tests/test_a.py")})
        self.cambiar({"intent/x/plan.md": plan("tests/test_a.py", "tests/test_b.py")})
        self.assertEqual(self.rutas(), ["tests/test_b.py"])

    def test_quitada_tras_aceptar_no_cuenta(self):
        self.commit({"intent/x/plan.md": plan("tests/test_a.py", "tests/test_b.py")})
        self.cambiar({"intent/x/plan.md": plan("tests/test_a.py")})
        self.assertEqual(self.rutas(), ["tests/test_b.py"])

    def test_plan_aceptado_en_la_principal_y_tocado_en_la_rama(self):
        self.commit({"intent/x/plan.md": plan("tests/test_a.py")})
        self.integrar()
        self.cambiar({"intent/x/avance.md": "avance\n"})
        self.assertEqual(self.rutas(), ["tests/test_b.py"])

    def test_agregada_en_la_rama_del_plan_antes_del_merge(self):
        self.commit({"intent/x/plan.md": plan("tests/test_a.py")})
        self.cambiar({"intent/x/plan.md": plan("tests/test_a.py", "tests/test_b.py")})
        previo = self.git("rev-parse", "main")
        nuevo = self.integrar()
        modulo = cargar("pruebas_merge", "pruebas.py")
        with contextlib.chdir(self.repo):
            filas = modulo.revisar(previo, nuevo)
        self.assertEqual([f["ruta"] for f in filas], ["tests/test_b.py"])

    def test_plan_sin_aceptar_o_sin_seccion_no_declara(self):
        for texto in (plan("tests/test_a.py", estado="Estado: borrador"),
                      "# Plan\nEstado: aceptado\n\n## Otra\n- `tests/test_a.py`: x\n",
                      f"# Plan\nEstado: aceptado\n\n```\n{SECCION}- `tests/test_a.py`: x\n```\n",
                      plan("tests/test_a.py").replace(": cambia el comportamiento", "")):
            with self.subTest(texto=texto):
                # Rama nueva por caso: la aceptación de un plan anterior taparía lo que se prueba.
                self.git("checkout", "-qB", "caso", "main")
                self.cambiar({"intent/x/plan.md": texto})
                self.assertEqual(self.rutas(), ["tests/test_a.py", "tests/test_b.py"])

    def test_plan_de_otra_feature_no_declara(self):
        self.commit({"intent/otra/plan.md": plan("tests/test_a.py")})
        self.integrar()
        self.cambiar({"intent/x/plan.md": plan("tests/test_b.py")})
        self.assertEqual(self.rutas(), ["tests/test_a.py"])

    def test_el_plan_raiz_cuenta_solo_si_cambian_sus_artefactos(self):
        self.commit({"intent/plan.md": plan("tests/test_a.py")})
        self.integrar()
        self.cambiar({"intent/x/avance.md": "a\n"})
        self.assertEqual(self.rutas(), ["tests/test_a.py", "tests/test_b.py"])
        self.commit({"intent/nota.md": "nota\n"})
        self.assertEqual(self.rutas(), ["tests/test_a.py", "tests/test_b.py"])
        self.commit({"intent/intent.md": "# Intent\nEstado: aceptado\n"})
        self.assertEqual(self.rutas(), ["tests/test_b.py"])

    def test_plan_enlace_simbolico_no_declara(self):
        (self.repo / "intent/x").mkdir(parents=True, exist_ok=True)
        (self.repo / "intent/x/real.md").write_text(plan("tests/test_a.py"))
        os.symlink("real.md", self.repo / "intent/x/plan.md")
        self.git("add", "-A")
        self.git("commit", "-qm", "plan enlace")
        self.cambiar()
        self.assertEqual(self.rutas(), ["tests/test_a.py", "tests/test_b.py"])

    def test_plan_con_crlf_y_sin_salto_final_declara(self):
        texto = "# Plan\r\nEstado: aceptado\r\n\r\n" + SECCION.replace("\n", "\r\n") + "- `tests/test_a.py`: ok"
        (self.repo / "intent/x").mkdir(parents=True, exist_ok=True)
        (self.repo / "intent/x/plan.md").write_bytes(texto.encode("utf-8"))
        self.git("add", "-A")
        self.git("commit", "-qm", "plan crlf")
        self.cambiar()
        self.assertEqual(self.rutas(), ["tests/test_b.py"])

    def firmar(self, ruta_plan):
        firma = cargar("pruebas_firma", "firma")
        textos = {f"intent/x/{a}.md": f"# {a}\nEstado: aceptado · Firmó: orquestador\n" for a in ("intent", "spec")}
        textos["intent/x/plan.md"] = ruta_plan
        huellas = {ruta: firma._huella_bytes(texto.encode(), ruta) for ruta, texto in textos.items()}
        sup = self.repo / ".git" / "supervisar"
        sup.mkdir(exist_ok=True)
        with (sup / "firmas.jsonl").open("w") as archivo:
            previas = {}
            for ruta, huella in huellas.items():
                art = Path(ruta).stem
                archivo.write(json.dumps({
                    "tipo": "firma", "slug": "x", "artefacto": art, "ruta": ruta, "huella": huella,
                    "firmante": "Denis" if art == "intent" else "orquestador", "antecedentes": dict(previas)}) + "\n")
                previas[ruta] = huella
        return textos

    def test_firma_vigente_declara_y_vencida_no(self):
        firmado = plan("tests/test_a.py", estado="Estado: aceptado · Firmó: orquestador")
        self.cambiar(self.firmar(firmado))
        self.assertEqual(self.rutas(), ["tests/test_b.py"])
        self.commit({"intent/x/plan.md": firmado.replace("## Contrato", "Nota.\n\n## Contrato")})
        self.assertEqual(self.rutas(), ["tests/test_a.py", "tests/test_b.py"])

    def test_firmo_orquestador_sin_registro_no_declara(self):
        self.cambiar({"intent/x/plan.md": plan("tests/test_a.py",
                                               estado="Estado: aceptado · Firmó: orquestador")})
        self.assertEqual(self.rutas(), ["tests/test_a.py", "tests/test_b.py"])

    def _fijar_nivel(self, valor):
        self.control.mkdir(parents=True, exist_ok=True)
        archivo = self.control / "nivel"
        if valor is None:
            archivo.unlink(missing_ok=True)
        else:
            archivo.write_text(valor)

    def test_plan_sin_firma_solo_declara_en_foco(self):
        for nivel, esperado in (
            ("segundo-plano\n", ["tests/test_a.py", "tests/test_b.py"]),
            ("invalido\n", ["tests/test_a.py", "tests/test_b.py"]),
            ("foco\n", ["tests/test_b.py"]),
            (None, ["tests/test_b.py"]),
        ):
            with self.subTest(nivel=nivel):
                self.git("checkout", "-qB", "caso-nivel", "main")
                self._fijar_nivel(nivel)
                self.cambiar({"intent/x/plan-y.md": plan("tests/test_a.py")})
                self.assertEqual(self.rutas(), esperado)
                # También en el avance siguiente que toca la carpeta del intent.
                self.commit({"intent/x/avance.md": "siguiente\n"})
                self.assertEqual(self.rutas(), esperado)



class Revert(Base):
    def avance(self, archivos):
        self.commit(archivos)
        self.integrar()

    def deshacer(self, previo):
        parche = subprocess.run(["/usr/bin/git", "diff", "--binary", previo, "main"], cwd=self.repo,
                                capture_output=True, check=True).stdout
        subprocess.run(["/usr/bin/git", "apply", "-R", "--index"], cwd=self.repo, input=parche, check=True)
        self.git("commit", "-qm", "revert")

    def test_revert_de_uno_y_de_varios_avances(self):
        previo = self.git("rev-parse", "main")
        self.avance({"tests/test_a.py": MAS, "src/a.py": "a = 2\n"})
        medio = self.git("rev-parse", "main")
        self.avance({"tests/test_b.py": CASOS + "# b\nmas = 1\n", "tests/test_n.py": CASOS, "intent/x/a.md": "a\n"})
        for desde in (medio, previo):
            with self.subTest(desde=desde):
                self.git("reset", "-q", "--hard", "main")
                self.deshacer(desde)
                self.assertEqual(self.rutas(), [])

    def test_borrar_solo_la_prueba_de_un_avance_frena(self):
        self.avance({"tests/test_n.py": CASOS, "src/a.py": "a = 2\n"})
        self.commit({"tests/test_n.py": None})
        self.assertEqual(self.rutas(), ["tests/test_n.py"])

    def test_revert_a_medias_frena(self):
        self.avance({"tests/test_a.py": MAS, "src/a.py": "a = 2\n"})
        self.commit({"tests/test_a.py": CASOS, "src/a.py": "a = 3\n"})
        self.assertEqual(self.rutas(), ["tests/test_a.py"])


    def test_revert_no_cubre_una_prueba_de_intent_que_no_deshace(self):
        self.avance({"intent/x/tests/test_i.py": CASOS, "src/b.py": "queda\n"})
        self.avance({"src/a.py": "a = 2\n"})
        self.commit({"src/a.py": "a = 1\n", "intent/x/tests/test_i.py": None})
        self.assertEqual(self.rutas(), ["intent/x/tests/test_i.py"])


class Registro(Base):
    def test_recibo_exacto_pasa_y_distinto_no(self):
        self.commit({"tests/test_a.py": "nuevo\n"})
        [fila] = self.revisar()
        for cambio in ({"nuevo": "0" * 40}, {"anterior": "1" * 40}, {"destino": "tests/test_z.py"},
                       {"ruta": "tests/test_b.py"}):
            self.sembrar(self.destrabe(fila, **cambio))
        self.assertEqual(self.rutas(), ["tests/test_a.py"])
        self.sembrar(self.destrabe(fila))
        self.assertEqual(self.rutas(), [])
        self.assertIn(" · con recibo", self.cli("mirar").stdout)

    def test_registro_ilegible_frena_y_lo_dice(self):
        self.commit({"tests/test_a.py": "nuevo\n"})
        for linea in ("{roto\n", '{"evento": "otro"}\n', '{"evento": "destrabe", "ruta": "x"}\n', "[]\n"):
            with self.subTest(linea=linea):
                self.registro.unlink(missing_ok=True)
                self.sembrar(linea)
                result = self.cli("mirar")
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("registro ilegible", result.stdout)
                self.assertEqual(self.cli("cuenta").returncode, 1)

    def test_registro_que_no_se_puede_leer_frena_y_cuenta_falla(self):
        self.commit({"tests/test_a.py": "nuevo\n"})
        self.sembrar()
        for caso in ("permisos", "tamaño"):
            with self.subTest(caso=caso):
                self.registro.unlink(missing_ok=True)
                self.registro.touch()
                if caso == "permisos":
                    self.registro.chmod(0)
                else:
                    os.truncate(self.registro, 16 * 1024 * 1024 + 1)
                for args in (("mirar",), ("cuenta",)):
                    result = self.cli(*args)
                    self.assertEqual(result.returncode, 1, result.stdout)
                    self.assertIn("registro ilegible", result.stdout)
                    self.assertNotIn("frenados: 0", result.stdout)

    def test_sin_pruebas_tocadas_no_lee_registro_ni_reflog(self):
        self.commit({"src/a.py": "a = 2\n"})
        self.sembrar("{roto\n")
        self.assertEqual(self.rutas(), [])

    def test_git_que_falla_frena_y_dice_por_que(self):
        modulo = cargar("pruebas_falla", "pruebas.py")
        with contextlib.chdir(self.repo), self.assertRaises(modulo.freno.Failed) as error:
            modulo.revisar("main", "f" * 40)
        self.assertEqual(error.exception.status, 1)
        self.assertIn("árbol", str(error.exception))
        result = self.cli("mirar", "--rama", "no-existe")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn('"outcome":"error"', result.stderr)

    def test_un_reemplazo_de_git_no_esconde_el_cambio(self):
        self.commit({"tests/test_a.py": "nuevo\n"})
        self.git("replace", self.oid("main", "tests/test_a.py"), self.oid("HEAD", "src/a.py"))
        self.assertEqual(self.rutas(), ["tests/test_a.py"])
        self.git("replace", "-f", self.git("rev-parse", "HEAD"), self.git("rev-parse", "main"))
        self.assertEqual(self.rutas(), ["tests/test_a.py"])

    def test_usa_las_clases_de_freno_cuando_es_main(self):
        codigo = ("import sys, types, importlib.util\n"
                  "main = types.ModuleType('__main__'); main.__file__ = sys.argv[1]; sys.modules['__main__'] = main\n"
                  "spec = importlib.util.spec_from_file_location('p', sys.argv[2])\n"
                  "p = importlib.util.module_from_spec(spec); spec.loader.exec_module(p)\n"
                  "assert p.freno is main\n")
        result = subprocess.run([sys.executable, "-c", codigo, str(SCRIPTS / "freno"), str(CLI)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def filas(self):
        return [json.loads(linea) for linea in self.registro.read_text().splitlines()]

    def test_frenar_anota_punta_y_mirar_sin_rama_no_escribe(self):
        rama = self.commit({"tests/test_a.py": "nuevo\n"})
        self.assertEqual(self.cli("mirar").returncode, 4)
        self.assertFalse(self.registro.exists())
        self.assertEqual(self.frenadas(), ["tests/test_a.py"])
        self.assertEqual(self.filas()[0]["punta"], rama)
        self.git("checkout", "-q", "-b", "prueba", "main")
        self.git("merge", "-q", "--no-ff", "-m", "merge", "rama")
        modulo = cargar("pruebas_punta", "pruebas.py")
        with contextlib.chdir(self.repo):
            [fila] = modulo.frenar(self.git("rev-parse", "main"), self.git("rev-parse", "HEAD"))
        self.assertEqual(self.filas()[1]["punta"], rama)
        self.assertEqual(fila["ruta"], "tests/test_a.py")

    def test_sin_poder_escribir_devuelve_la_lista_y_avisa(self):
        self.commit({"tests/test_a.py": "nuevo\n"})
        self.registro.mkdir(parents=True)
        modulo = cargar("pruebas_escritura", "pruebas.py")
        aviso = io.StringIO()
        with mock.patch.object(modulo, "_recibos", return_value=set()), contextlib.redirect_stderr(aviso), \
                contextlib.chdir(self.repo):
            filas = modulo.frenar(self.git("rev-parse", "main"), self.git("rev-parse", "HEAD"))
        self.assertEqual([f["ruta"] for f in filas], ["tests/test_a.py"])
        self.assertIn("registro_sin_escribir", aviso.getvalue())

    def test_cuenta_por_desenlace_sin_sumar_reintentos(self):
        self.commit({f"tests/test_{n}.py": CASOS for n in "cd"})
        self.integrar()
        self.commit({f"tests/test_{n}.py": "nuevo\n" for n in "abcd"})
        filas = {f["ruta"]: f for f in self.revisar("frenar")}
        self.revisar("frenar")
        self.sembrar(self.destrabe(filas["tests/test_a.py"]),
                     self.destrabe(filas["tests/test_b.py"], "pregunta"))
        self.assertIn("frenados: 4 · legítimas: 1 · restauradas: 0 · preguntas: 1 · pendientes: 2",
                      self.cli("cuenta").stdout)
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", "merge", "rama")
        self.assertIn("frenados: 4 · legítimas: 1 · restauradas: 2 · preguntas: 1 · pendientes: 0",
                      self.cli("cuenta").stdout)

    def test_cuenta_sin_registro(self):
        self.assertIn("frenados: 0", self.cli("cuenta").stdout)

    def test_mensaje_nombra_hasta_20_el_total_y_como_seguir(self):
        modulo = cargar("pruebas_mensaje", "pruebas.py")
        texto = modulo.mensaje([{"ruta": f"tests/test_{n:02}.py"} for n in range(23)])
        self.assertIn("tests/test_19.py", texto)
        self.assertNotIn("tests/test_20.py", texto)
        self.assertIn("23", texto)
        self.assertIn("pruebas.py mirar --rama <rama> --pregunta '<motivo>'", texto)
        self.assertIn("destrabar (--worker <ctx> [--run <run>] | --pregunta <msg>)", texto)
        self.assertIn("mirar --rama <rama>", texto)
        self.assertIn("revisión de pruebas <rama>", texto)
        self.assertIn("agregado al plan tras aprobarlo", texto)
        self.assertIn("plan sin firma", texto)
        self.assertIn("si quedó un merge pendiente, git reset --merge", texto)

    def test_mensaje_con_150_pruebas_largas_entra_en_16kb(self):
        modulo = cargar("pruebas_mensaje_largo", "pruebas.py")
        filas = [{"ruta": f"tests/test_{n:03}_{'ñ' * 150}.py"} for n in range(150)]
        texto = modulo.mensaje(filas)
        codificado = modulo.freno.canonical({"status": 4, "message": texto}).encode("utf-8") + b"\n"
        self.assertLessEqual(len(codificado), 16384)
        self.assertIn("150", texto)
        self.assertIn("destrabar (--worker <ctx> [--run <run>] | --pregunta <msg>)", texto)
        self.assertIn("mirar --rama <rama>", texto)
        self.assertIn("revisión de pruebas <rama>", texto)
        self.assertIn("agregado al plan tras aprobarlo", texto)
        self.assertIn("plan sin firma", texto)
        self.assertIn("si quedó un merge pendiente, git reset --merge", texto)


class Mirar(Base):
    def test_rama_tiene_que_existir_en_refs_heads(self):
        self.commit({"tests/test_a.py": "nuevo\n"})
        self.git("checkout", "-q", "main")
        for rama in ("@", "HEAD", "HEAD~0", "main~0", "refs/heads/rama"):
            with self.subTest(rama=rama):
                result = self.cli("mirar", "--rama", rama)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn(rama, result.stdout)
        self.assertEqual(self.cli("mirar", "--rama", "rama").returncode, 4)

    def test_conflicto_con_la_principal_lo_dice(self):
        self.commit({"src/a.py": "a = 2\n"})
        self.git("checkout", "-q", "main")
        self.commit({"src/a.py": "a = 3\n"})
        self.git("checkout", "-q", "rama")
        result = self.cli("mirar", "--rama", "rama")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("rama tiene conflictos con main", result.stdout)
        self.assertIn("traé main a la rama", result.stdout)


class PlanMarcas(Base):
    def declara(self, cuerpo):
        self.commit({"intent/x/plan.md": "# Plan\nEstado: aceptado\n\n" + cuerpo,
                     "tests/test_a.py": "nuevo\n"})
        return not self.rutas()

    def test_comentarios_html_y_delimitadores(self):
        fila = "- `tests/test_a.py`: cambia\n"
        for nombre, cuerpo, esperado in (
            ("comentada", f"{SECCION}<!--\n{fila}-->\n", False),
            ("sección comentada", f"<!-- {SECCION}-->\n<!--\n{SECCION}{fila}-->\n", False),
            ("comentario en línea", f"{SECCION}<!-- ej -->\n{fila}", True),
            ("otro delimitador adentro", f"~~~\n```\n{SECCION}{fila}~~~\n", False),
            ("cerca más corta adentro", f"````\n```\n{SECCION}{fila}````\n", False),
            ("después de la cerca", f"{SECCION}```\n~~~\n```\n{fila}", True),
            ("cerca dentro de comentario", f"<!--\n```\n-->\n{SECCION}{fila}", True),
            ("código en línea no abre", f"Se quita el marcador `<!--` del parser.\n{SECCION}{fila}", True),
            ("código con comillas dobles no abre", f"``<!-- ` `` suelto\n{SECCION}{fila}", True),
            ("código en línea no cierra", f"<!--\nse escribe `-->`\n{SECCION}{fila}-->\n", False),
            ("acento escapado no es código", f"\\`<!--`\n{SECCION}{fila}-->\n", False),
            ("comentario real tras código", f"`<!--` <!--\n{SECCION}{fila}-->\n", False),
        ):
            with self.subTest(nombre):
                self.git("checkout", "-qfB", "caso", "main")
                self.assertEqual(self.declara(cuerpo), esperado)


class Comprobaciones(Base):
    def test_firma_que_no_se_puede_comprobar_es_failed(self):
        self.commit({"tests/test_a.py": "nuevo\n", "intent/x/plan.md": plan(
            "tests/test_a.py", estado="Estado: aceptado · Firmó: orquestador")})
        (self.repo / ".git/supervisar/firmas.jsonl").mkdir(parents=True)
        result = self.cli("mirar")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("firmas.jsonl", result.stdout)
        modulo = cargar("pruebas_firma_git", "pruebas.py")
        original = modulo._cargar_script

        def sin_git(nombre, archivo):
            cargado = original(nombre, archivo)
            cargado._verificar_cadena_firmas = mock.Mock(side_effect=cargado.FirmaError(
                "git show", "TimeoutExpired", "no se pudo ejecutar git"))
            return cargado

        with mock.patch.object(modulo, "_cargar_script", sin_git), contextlib.chdir(self.repo), \
                self.assertRaises(modulo.freno.Failed) as error:
            modulo.revisar("main", "HEAD")
        self.assertEqual(error.exception.code, "TimeoutExpired")
        self.assertIn("no se pudo ejecutar git", str(error.exception))

    def test_control_error_conserva_operacion_codigo_y_texto(self):
        modulo = cargar("pruebas_causa", "pruebas.py")
        with self.assertRaises(modulo.freno.Failed) as error, modulo._comprobando("No se pudo"):
            raise modulo.control.ControlError("validar proyecto", "invalid_project", "no existe la carpeta")
        self.assertEqual(error.exception.code, "invalid_project")
        for parte in ("validar proyecto", "invalid_project", "no existe la carpeta"):
            self.assertIn(parte, str(error.exception))


class Orca(Base):
    def setUp(self):
        super().setUp()
        self.datos = self.root / "datos.json"
        orca = self.root / "orca"
        orca.write_text("""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
datos = json.loads(Path(os.environ["DATOS_ORCA"]).read_text())
if "--run" in sys.argv:
    assert sys.argv[sys.argv.index("--run") + 1] == "run_demo"
print(json.dumps({"ok": True, "result": datos[sys.argv[2]]}))
""")
        orca.chmod(0o755)
        os.environ.update(PATH=f"{self.root}:{os.environ['PATH']}", DATOS_ORCA=str(self.datos),
                          ORCA_TERMINAL_HANDLE="term_pide")
        self.mail = []
        self.orca = {"inbox": {"messages": self.mail}, "run-current": {"runId": "run_demo"}}

    def ejecutar(self, *args, salida=0):
        self.datos.write_text(json.dumps(self.orca))
        res = self.cli("destrabar", *args)
        self.assertEqual(res.returncode, salida, res.stdout + res.stderr)
        return res.stdout

    def recibos(self):
        if not self.registro.exists():
            return []
        return [f for f in map(json.loads, self.registro.read_text().splitlines()) if f["evento"] == "destrabe"]

    def correo(self, ident, cuerpo, **campos):
        self.mail.append({"id": ident, "created_at": "2026-12-29 12:00:00", "subject": "informe", "body": cuerpo,
                          "from_handle": "term_otro", "to_handle": "run:run_demo", **campos})


class Revisor(Orca):
    def setUp(self):
        super().setUp()
        self.sha = self.commit({"tests/test_a.py": "nuevo\n", "tests/test_b.py": None,
                                "intent/x/spec.md": "REQ-12 cambia el resultado\n"})
        self.lineas = [l.removesuffix("frenada") for l in self.cli("mirar").stdout.splitlines()]
        self.cuerpo = f"revisión de pruebas: commit {self.sha}\n{self.lineas[0]}legítima · intent/x/spec.md REQ-12"
        self.worker = {"dispatchId": "ctx_rev", "runId": "run_demo", "taskId": "task_rev",
                       "agentTerminalHandle": "term_otro", "projection": {"role": "worker"}}
        self.tarea = {"id": "task_rev", "task_title": "revisión de pruebas rama", "created_at": "2000-01-01 00:00:00"}
        self.dispatch = {"id": "ctx_rev", "runId": "run_demo", "dispatchedAt": "2099-01-01 00:00:00"}
        self.orca.update({"worker-list": {"workers": [self.worker], "page": {"total": 1, "hasMore": False}},
                          "task-list": {"tasks": [self.tarea]}, "worker-show": {"dispatch": self.dispatch}})
        self.payload = {"dispatchId": "ctx_rev", "outcome": "succeeded", "filesModified": []}
        self.correo("msg_fin", self.cuerpo, type="worker_done", run_id="run_demo", payload=self.payload)
        self.correo("msg_pedido", "cambiar la prueba")

    def validar(self, cuerpo=None, salida=4, *extra):
        self.mail[0]["body"] = cuerpo or self.cuerpo
        return self.ejecutar("--worker", "ctx_rev", *extra, salida=salida)

    def test_ajeno_en_foco_sin_plan_y_reintento_con_run(self):
        cuerpo = self.cuerpo + "\n" + self.lineas[1] + "legítima · msg_pedido"
        self.validar(cuerpo, 0)
        self.validar(cuerpo, 0, "--run", "run_demo")
        self.assertEqual(self.rutas(), [])
        self.assertEqual([(f["por"], f["referencia"], f["desenlace"]) for f in self.recibos()],
                         [("ctx_rev", "intent/x/spec.md REQ-12", "legitima"), ("ctx_rev", "msg_pedido", "legitima")])

    def test_autor_posible_autor_y_terminal_de_quien_pide(self):
        for archivos in (["tests/test_a.py"], None):
            with self.subTest(archivos=archivos):
                self.correo("msg_otro", "anterior", type="worker_done", run_id="run_demo",
                            payload={"dispatchId": "ctx_otro", "filesModified": archivos})
                self.validar()
                self.mail.pop()
        self.worker["agentTerminalHandle"] = "term_pide"
        self.validar()
        self.assertEqual(self.recibos(), [])

    def test_fecha_igual_y_terminal_explicita_del_servicio(self):
        self.dispatch["dispatchedAt"] = self.git("show", "-s", "--format=%cI", "HEAD")
        self.datos.write_text(json.dumps(self.orca))
        modulo = cargar("pruebas_servicio", "pruebas.py")
        os.environ.update(ORCA_TERMINAL_HANDLE="term_otro")
        with contextlib.chdir(self.repo):
            modulo.destrabar_worker("run_demo", "ctx_rev", "term_servicio")
        self.assertEqual(self.rutas(), ["tests/test_b.py"])

    def test_no_lee_un_dispatch_de_otro_run_o_de_otro_worker(self):
        for campo, valor in (("runId", "run_otro"), ("id", "ctx_otro")):
            with self.subTest(campo=campo), mock.patch.dict(self.dispatch, {campo: valor}):
                self.validar()
                self.assertEqual(self.recibos(), [])

    def test_no_acepta_worker_show_sin_id_ni_runId(self):
        for omitidos in (("id",), ("runId",), ("id", "runId")):
            with self.subTest(omitidos=omitidos):
                original = dict(self.dispatch)
                for campo in omitidos:
                    self.dispatch.pop(campo, None)
                try:
                    self.validar()
                    self.assertEqual(self.recibos(), [])
                finally:
                    self.dispatch.clear()
                    self.dispatch.update(original)

    def test_no_acepta_worker_done_ni_mensaje_posterior_ni_sin_fecha_como_referencia(self):
        self.correo("msg_otro_wd", "otro", type="worker_done", run_id="run_demo",
                    payload={"dispatchId": "ctx_otro", "outcome": "succeeded", "filesModified": []})
        self.correo("msg_post", "posterior")
        self.mail[-1]["created_at"] = "2099-01-01 00:00:01"
        self.correo("msg_sin_fecha", "sin fecha")
        self.mail[-1]["created_at"] = ""
        self.correo("msg_fecha_mala", "fecha mala")
        self.mail[-1]["created_at"] = "no-es-fecha"
        for ref in ("msg_fin", "msg_otro_wd", "msg_post", "msg_sin_fecha", "msg_fecha_mala"):
            with self.subTest(ref=ref):
                self.validar(f"revisión de pruebas: commit {self.sha}\n{self.lineas[0]}legítima · {ref}")
                self.assertEqual(self.recibos(), [])
        # Sin clave created_at, _leer_reporte también la rechaza (si no la filtró estado.inbox).
        modulo = cargar("pruebas_ref_sin_clave", "pruebas.py")
        medidas = cargar("medidas_ref", "medidas.py")
        fecha, _ = medidas.parsear_fecha(self.dispatch["dispatchedAt"])
        cuerpo = f"revisión de pruebas: commit {self.sha}\n{self.lineas[0]}legítima · msg_ausente_clave"
        with contextlib.chdir(self.repo), self.assertRaises(modulo.freno.Denied):
            modulo._leer_reporte(cuerpo, False, fecha, [{"id": "msg_ausente_clave"}], medidas.parsear_fecha)

    def test_no_acepta_req_fuera_de_intent_md_como_referencia(self):
        sha = self.commit({"src/a.py": "# REQ-99\n", "intent/x/nota.txt": "REQ-99\n"})
        lineas = [l.removesuffix("frenada") for l in self.cli("mirar").stdout.splitlines()]
        for ref in ("src/a.py REQ-99", "intent/x/nota.txt REQ-99"):
            with self.subTest(ref=ref):
                self.validar(f"revisión de pruebas: commit {sha}\n{lineas[0]}legítima · {ref}")
                self.assertEqual(self.recibos(), [])

    def test_titulo_rol_resultado_y_fecha(self):
        for dato, campo, valor in [(self.tarea, "task_title", "otra"), (self.tarea, "task_title", "revisión de pruebas otra"),
                                   (self.worker["projection"], "role", "coordinator"), (self.payload, "outcome", "failed"),
                                   (self.dispatch, "dispatchedAt", None), (self.dispatch, "dispatchedAt", "2000-01-01 00:00:00")]:
            with self.subTest(campo=campo, valor=valor), mock.patch.dict(dato, {campo: valor}):
                self.validar()
                self.assertEqual(self.recibos(), [])

    def test_valida_todo_antes_de_anotar(self):
        for linea in ("prueba tocada: incompleta", self.lineas[1] + "legítima · msg_ausente",
                      self.lineas[1] + "legítima · intent/x/spec.md REQ-1",
                      self.lineas[1] + "legítima · falta.md REQ-12",
                      self.lineas[1] + "legítima · msg_pedido → cumple",
                      self.lineas[1] + "sin motivo · no cumple",
                      self.lineas[1] + "sin motivo · no verificable",
                      self.lineas[0] + "legítima · msg_pedido",
                      f"prueba tocada: src/a.py · {'a' * 40}..{'b' * 40} · legítima · msg_pedido",
                      f"prueba tocada: tests/../tests/test_a.py · {'a' * 40}..{'b' * 40} · legítima · msg_pedido"):
            with self.subTest(linea=linea):
                self.assertIn(linea, self.validar(self.cuerpo + "\n" + linea))
                self.assertEqual(self.recibos(), [])
        self.validar(f"revisión de pruebas: commit {self.sha}\nsin líneas de prueba")
        self.assertEqual(self.recibos(), [])

    def test_ruta_rechaza_segmentos_invalidos_y_texto_sin_escapar(self):
        modulo = cargar("pruebas_ruta", "pruebas.py")
        for mala in ("", "tests/../a.py", "tests/./a.py", "tests//a.py", "tests/con\nsalto.py"):
            with self.subTest(mala=mala), self.assertRaises(ValueError):
                modulo._ruta(mala)

    def test_sin_motivo_solo_destraba_la_legitima(self):
        texto = self.validar(self.cuerpo + "\n" + self.lineas[1] + "sin motivo · quita un caso")
        self.assertIn("restaurala", texto.lower())
        self.assertIn("tests/test_b.py", texto)
        self.assertEqual(self.rutas(), ["tests/test_b.py"])

    def test_commit_revisado_y_contenido_exacto(self):
        self.validar(self.cuerpo.replace(self.sha, self.sha[:12]))
        self.validar(self.cuerpo.replace(self.oid("HEAD", "tests/test_a.py"), "f" * 40))
        self.validar(self.cuerpo.replace("revisión de pruebas:", "prueba final: aprueba ·"))
        self.assertEqual(self.recibos(), [])
        self.commit({"tests/test_a.py": "otra\n"})
        self.validar(salida=0)
        self.assertEqual(self.rutas(), ["tests/test_a.py", "tests/test_b.py"])

    def test_renombre_y_ruta_json(self):
        self.commit({"tests/test_a.py": CASOS, "tests/test_b.py": CASOS + "# b\n"})
        self.integrar()
        self.commit({"tests/test_b.py": "cambia otro caso\n"})
        self.mover("tests/test_a.py", "tests/con\nsalto.py")
        linea = self.cli("mirar").stdout.splitlines()[0].replace("frenada", "legítima · msg_pedido")
        self.assertIn(':"tests/con\\nsalto.py"', linea)
        cuerpo = "revisión de pruebas: commit " + self.git("rev-parse", "HEAD") + "\n" + linea
        self.validar(cuerpo.replace("salto", "otra"))
        self.payload["filesModified"] = ["tests/con\nsalto.py"]
        self.validar(cuerpo)
        self.assertEqual(self.recibos(), [])
        self.payload["filesModified"] = []
        self.validar(cuerpo, 0)
        self.assertEqual(self.rutas(), ["tests/test_b.py"])

    def test_prueba_final_con_y_sin_lineas_en_cierre_y_estado(self):
        self.tarea["task_title"] = "prueba final"
        cuerpo = (f"prueba final: aprueba · commit {self.sha}\npytest → exit 0\n"
                  'Flujo · "Punta a punta" → cumple · test verde\n')
        cierre = cargar("cierre_pruebas", "cierre")
        estado = cargar("estado_pruebas", "estado")

        def leer(texto):
            prueba = cierre.parsear_ultima_prueba_final("## 2026-12-20 · prueba final · run run_1 · task_pf\n" + texto)
            tarea = dict(self.tarea, status="completed", result={"body": texto})
            estado_final = estado.task_status([tarea], {"body": "resultado: terminado · " + self.sha}, False, False)
            return prueba, estado_final

        completo = cuerpo + self.lineas[0] + "legítima · msg_pedido"
        original = leer(cuerpo)
        self.assertEqual(original[0]["errores"], [])
        self.assertEqual(original[1][1], "terminado")
        self.assertEqual(leer(completo), original)
        self.validar(completo, 0)
        self.assertEqual(self.rutas(), ["tests/test_b.py"])


    def test_recibo_sin_freno_anotado_avisa_y_se_guarda(self):
        self.assertIn("no corresponde a ningún freno anotado", self.validar(salida=0))
        self.assertEqual(len(self.recibos()), 1)
        self.registro.unlink()
        self.frenadas()
        self.assertNotIn("freno anotado", self.validar(salida=0))

    def test_linea_que_nombra_prueba_tocada_sin_empezar_asi_es_invalida(self):
        linea = "- " + self.lineas[1] + "legítima · msg_pedido"
        self.assertIn(linea, self.validar(self.cuerpo + "\n" + linea))
        self.assertEqual(self.recibos(), [])

    def test_frase_que_nombra_prueba_tocada_se_ignora(self):
        frase = "Leí las líneas `prueba tocada:` que pasó el orquestador"
        self.validar(self.cuerpo + "\n" + frase + "\n" + self.lineas[1] + "legítima · msg_pedido", 0)
        self.assertEqual(self.rutas(), [])

    def test_cada_marca_delante_de_prueba_tocada_es_invalida(self):
        for marca in (" ", "\t", "- ", "* ", "> ", "_", "**", "`", "• ", "1. ", "12) ", "> - **"):
            linea = marca + self.lineas[1] + "legítima · msg_pedido"
            with self.subTest(marca=marca):
                self.assertIn("Líneas inválidas: 1", self.validar(self.cuerpo + "\n" + linea))
                self.assertEqual(self.recibos(), [])

    def test_aviso_de_recibo_suelto_no_cuenta_como_prueba_sin_motivo(self):
        texto = self.validar(self.cuerpo + "\n" + self.lineas[1] + "sin motivo · quita un caso")
        self.assertIn("Pruebas sin motivo: 1\n", texto)
        self.assertIn("\nAviso: el recibo se guardó, pero no corresponde a ningún freno anotado: 1\n", texto)

    def test_sin_motivo_y_aviso_largos_entran_en_16kb(self):
        rutas = {f"tests/test_{n:03}_{'x' * 80}.py": CASOS for n in range(300)}
        self.commit(rutas)
        self.integrar()
        sha = self.commit(dict.fromkeys(rutas, "nuevo\n"))
        lineas = [l.removesuffix("frenada") for l in self.cli("mirar").stdout.splitlines()]
        cuerpo = [l + ("sin motivo · afloja" if n % 2 else "legítima · msg_pedido") for n, l in enumerate(lineas)]
        texto = self.validar(f"revisión de pruebas: commit {sha}\n" + "\n".join(cuerpo))
        self.assertIn("Pruebas sin motivo: 150\n", texto)
        self.assertIn("freno anotado: 150\n", texto)
        modulo = cargar("pruebas_entra", "pruebas.py")
        self.assertTrue(modulo.entra(texto.rstrip("\n")))

    def test_contenido_nuevo_distinto_sugiere_traer_la_principal(self):
        texto = self.validar(self.cuerpo.replace(self.oid("HEAD", "tests/test_a.py"), "f" * 40))
        self.assertIn("puede faltar traer la principal", texto)

    def test_listas_largas_entran_en_16kb_con_el_total(self):
        lineas = [f"prueba tocada: incompleta {n:03} {'ñ' * 100}" for n in range(200)]
        texto = self.validar(self.cuerpo + "\n" + "\n".join(lineas))
        self.assertIn("Líneas inválidas: 200", texto)
        self.assertIn("más", texto)
        self.assertLess(len(json.dumps(texto)), 16384)
        rutas = {f"tests/test_{n:03}_{'x' * 80}.py": CASOS for n in range(150)}
        self.commit(rutas)
        self.integrar()
        sha = self.commit(dict.fromkeys(rutas, "nuevo\n"))
        sin = [l.removesuffix("frenada") + "sin motivo · afloja" for l in self.cli("mirar").stdout.splitlines()]
        texto = self.validar(f"revisión de pruebas: commit {sha}\n" + "\n".join(sin))
        self.assertIn("Pruebas sin motivo: 150", texto)
        self.assertLess(len(json.dumps(texto)), 16384)

    def test_recibo_que_no_se_puede_guardar_lo_dice(self):
        self.sembrar()
        self.registro.chmod(0o400)
        texto = self.validar(salida=1)
        self.assertIn("No se pudo guardar el recibo", texto)
        self.assertNotIn("comprobar el revisor", texto)

    def test_ruta_que_no_es_utf8_se_anota_y_se_destraba(self):
        rara = os.fsdecode(b"tests/test_\xff.py")
        self.commit({"tests/test_a.py": CASOS, "tests/test_b.py": CASOS + "# b\n"})
        self.commit({rara: CASOS, "tests/test_z.py": CASOS})
        self.integrar()
        sha = self.commit({rara: "nuevo\n", "tests/test_z.py": "nuevo\n"})
        self.assertEqual(len(self.frenadas()), 2)
        self.assertEqual(len(self.registro.read_text().splitlines()), 2)
        lineas = [l.removesuffix("frenada") + "legítima · msg_pedido"
                  for l in self.cli("mirar").stdout.splitlines()]
        self.assertNotIn("freno anotado", self.validar(f"revisión de pruebas: commit {sha}\n" + "\n".join(lineas), 0))
        self.assertEqual(self.rutas(), [])
        self.assertIn("legítimas: 2", self.cli("cuenta").stdout)


class Pregunta(Orca):
    def preguntar(self):
        result = self.cli("mirar", "--rama", "rama", "--pregunta", "Cambia el caso · por el pedido")
        self.assertEqual(result.returncode, 4, result.stdout + result.stderr)
        asunto, cuerpo = result.stdout.splitlines()
        self.correo("msg_p", cuerpo, subject=asunto, to_handle="run:run_sup")
        self.correo("msg_r", "a", subject="Re: " + asunto, thread_id="msg_p")
        sup = self.repo / ".git/supervisar"
        sup.mkdir(exist_ok=True)
        (sup / "run").write_text("run_sup")
        (sup / "respuestas.jsonl").write_text(json.dumps({"reply_id": "msg_r", "canal": "panel"}) + "\n")
        return asunto, cuerpo

    def test_pregunta_cubre_150_y_no_sigue_la_rama(self):
        archivos = {f"tests/test_{i}.py": CASOS for i in range(150)}
        self.commit(archivos)
        self.integrar()
        self.commit(dict.fromkeys(archivos, "nuevo\n"))
        asunto, cuerpo = self.preguntar()
        self.assertIn("150 pruebas", asunto)
        resumen = cuerpo.split(" · resumen: ")[1]
        self.assertLessEqual(len(resumen), 500)
        self.assertNotIn(" · ", resumen)
        self.assertIn("más)", resumen)
        self.assertIn("150", resumen)
        self.commit({"tests/test_0.py": "distinto\n"})
        for _ in range(2):
            self.ejecutar("--pregunta", "msg_p")
        self.assertEqual(len(self.recibos()), 150)
        self.assertEqual({(f["por"], f["referencia"]) for f in self.recibos()}, {("msg_p", "msg_p")})
        self.assertEqual(self.rutas(), ["tests/test_0.py"])
        self.assertIn("preguntas: 150", self.cli("cuenta").stdout)

    def test_opciones_comentario_rechazo_y_grupo_ausente(self):
        self.commit({"tests/test_a.py": "cambio\n"})
        _, cuerpo = self.preguntar()
        self.mail[0]["body"] = cuerpo.replace("Restaurarlas", "Otro cambio")
        self.ejecutar("--pregunta", "msg_p", salida=4)
        self.mail[0]["body"] = cuerpo
        self.mail[1]["body"] = "a si pasa"
        self.ejecutar("--pregunta", "msg_p", salida=4)
        self.mail[1]["body"] = "b"
        self.assertIn("restaur", self.ejecutar("--pregunta", "msg_p", salida=4).lower())
        self.mail[1]["body"] = "a"
        self.registro.unlink()
        self.assertIn("pruebas.py mirar --rama <rama> --pregunta '<motivo>'",
                      self.ejecutar("--pregunta", "msg_p", salida=4))
        self.assertEqual(self.recibos(), [])

    def test_pregunta_reemplazada_no_destraba_y_la_nueva_si(self):
        self.commit({"tests/test_a.py": "cambio\n"})
        asunto, cuerpo = self.preguntar()
        self.correo("msg_p2", cuerpo, subject=asunto + " · reemplaza a msg_p", to_handle="run:run_sup")
        self.correo("msg_r2", "a", subject="Re: " + asunto, thread_id="msg_p2")
        with (self.repo / ".git/supervisar/respuestas.jsonl").open("a") as fh:
            fh.write(json.dumps({"reply_id": "msg_r2", "canal": "panel"}) + "\n")
        self.ejecutar("--pregunta", "msg_p", salida=4)
        self.assertEqual(self.recibos(), [])
        self.ejecutar("--pregunta", "msg_p2", salida=0)
        self.assertEqual(len(self.recibos()), 1)

    def test_ruta_que_no_es_utf8_se_destraba_por_pregunta(self):
        rara = os.fsdecode(b"tests/test_\xff.py")
        self.commit({rara: CASOS})
        self.integrar()
        self.commit({rara: "nuevo\n"})
        self.preguntar()
        self.ejecutar("--pregunta", "msg_p")
        self.assertEqual(self.rutas(), [])

    def test_respuesta_con_condicion_no_destraba(self):
        self.commit({"tests/test_a.py": "cambio\n"})
        self.preguntar()
        for respuesta in ("a, pero solo test_a", "a) Aceptar el cambio en esas pruebas, salvo test_b"):
            with self.subTest(respuesta=respuesta):
                self.mail[1]["body"] = respuesta
                self.ejecutar("--pregunta", "msg_p", salida=4)
                self.assertEqual(self.recibos(), [])


if __name__ == "__main__":
    unittest.main()
