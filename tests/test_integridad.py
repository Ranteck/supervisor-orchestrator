"""Pruebas de la puerta y registro de revisión de integridad (Decisiones 2 y 3)."""
import contextlib
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "supervisar" / "scripts"
CLI = SCRIPTS / "integridad.py"


def cargar(nombre="integridad_bajo_test", archivo="integridad.py"):
    loader = importlib.machinery.SourceFileLoader(nombre, str(SCRIPTS / archivo))
    spec = importlib.util.spec_from_loader(nombre, loader)
    modulo = importlib.util.module_from_spec(spec)
    loader.exec_module(modulo)
    return modulo


def intent_md(estado="aceptado"):
    return f"# Intent\nEstado: {estado} · Fecha: 2026-12-30\n\n## Problema\nPrueba.\n"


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
        self.commit({
            "src/a.py": "a = 1\n",
            "src/b.py": "b = 1\n",
            "docs/guia.md": "# Guía\n",
            "skills/demo/SKILL.md": "# Skill\n",
            "graphify-out/graph.json": "{}\n",
        })
        self.git("checkout", "-qb", "rama")
        self.control = Path(os.environ["HOME"]) / ".local/state/supervisar-control/repos" / hashlib.sha256(
            os.fsencode((self.repo / ".git").resolve())).hexdigest()
        self.registro = self.control / "integridad.jsonl"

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

    def integrar(self, rama="rama"):
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", "merge", rama)
        head = self.git("rev-parse", "HEAD")
        self.git("checkout", "-q", rama)
        return head

    def oid(self, ref, ruta):
        return self.git("rev-parse", f"{ref}:{ruta}")

    def sembrar(self, *filas):
        self.control.mkdir(parents=True, exist_ok=True)
        with self.registro.open("a", encoding="utf-8") as archivo:
            for fila in filas:
                archivo.write(fila if isinstance(fila, str) else json.dumps(fila) + "\n")

    def consumo(self, entrada=100):
        return {
            "entrada": entrada,
            "cache": 0,
            "salida": 10,
            "antes": {"5h": 80, "semana": 90},
            "despues": {"5h": 75, "semana": 88},
            "cortada": False,
            "otra_sesion": False,
        }


class InterfazCompartida(Base):
    def test_tope_bytes(self):
        mod = cargar()
        self.assertEqual(mod.TOPE_BYTES, 240_000)

    def test_leer_y_anotar_eventos_validos(self):
        mod = cargar()
        with contextlib.chdir(self.repo):
            self.assertEqual(mod.leer(), [])
            mod.anotar({"evento": "modo", "modo": "ensayo", "sueltos": False, "referencia": "msg_1"})
            lista = [["src/a.py", self.oid("main", "src/a.py"), self.oid("HEAD", "src/a.py")]]
            mod.anotar({"evento": "aplazo", "intent": "intent/x", "lista": lista, "bytes": 42, "por": "cli"})
            mod.anotar({
                "evento": "revision",
                "id": "i_1",
                "intent": "intent/x",
                "base": self.git("rev-parse", "main"),
                "commit": self.git("rev-parse", "HEAD"),
                "lista": lista,
                "requisitos": mod.huella([]),
                "pasada": 1,
                "partes": 1,
                "resultado": "completa",
                "motivo": "",
                "consumo": self.consumo(),
            })
            mod.anotar({
                "evento": "critico",
                "id": "k_1",
                "revision": "i_1",
                "intent": "intent/x",
                "ruta": "src/a.py",
                "linea": 1,
                "titulo": "falla",
                "estado": "abierto",
                "referencia": None,
            })
            mod.anotar({"evento": "replica", "critico": "k_1", "worker": "ctx_1", "evidencia": "test falla"})
            mod.anotar({
                "evento": "permiso",
                "que": "saltear",
                "huella": mod.huella(lista),
                "critico": None,
                "referencia": "msg_2",
            })
            mod.anotar({"evento": "sin_revision", "lista": lista, "motivo": "sin recibo"})
            mod.anotar({
                "evento": "ensayo",
                "caso": "caso_1",
                "esperadas": 4,
                "detectadas": 3,
                "criticos_falsos": 0,
                "consumo": self.consumo(),
            })
            mod.anotar({
                "evento": "evaluacion",
                "desde": "2026-12-30",
                "cierres": 20,
                "detectadas": 3,
                "unicos": 4,
                "falsos": 1,
                "preguntas": 2,
                "consumo": self.consumo(),
            })
            eventos = mod.leer()
        self.assertEqual([e["evento"] for e in eventos], [
            "modo", "aplazo", "revision", "critico", "replica",
            "permiso", "sin_revision", "ensayo", "evaluacion",
        ])
        for ev in eventos:
            self.assertIn("fecha", ev)

    def test_anotar_no_muta_y_rechaza_evento_invalido(self):
        mod = cargar()
        original = {"evento": "modo", "modo": "freno", "sueltos": True, "referencia": "msg_1"}
        with contextlib.chdir(self.repo):
            mod.anotar(original)
            self.assertNotIn("fecha", original)
            with self.assertRaises(ValueError):
                mod.anotar({"evento": "modo", "modo": "raro", "sueltos": False, "referencia": "msg_1"})
            with self.assertRaises(ValueError):
                mod.anotar({"evento": "modo", "modo": "freno", "sueltos": 1, "referencia": "msg_1"})
            with self.assertRaises(ValueError):
                mod.anotar({"evento": "desconocido"})
            with self.assertRaises(ValueError):
                mod.anotar({"evento": "permiso", "que": "saltear", "huella": "no-hex",
                            "critico": None, "referencia": "msg_1"})

    def test_leer_linea_invalida_lanza_failed(self):
        mod = cargar()
        for linea in ("{roto\n", '{"evento": "otro", "fecha": "2026-12-30"}\n', "[]\n"):
            with self.subTest(linea=linea):
                self.registro.unlink(missing_ok=True)
                self.sembrar(linea)
                with contextlib.chdir(self.repo), self.assertRaises(mod.freno.Failed):
                    mod.leer()

    def test_huella_es_canonica_y_ordenada(self):
        mod = cargar()
        a = [["src/b.py", None, "1" * 40], ["src/a.py", "0" * 40, "2" * 40]]
        b = [["src/a.py", "0" * 40, "2" * 40], ["src/b.py", None, "1" * 40]]
        self.assertEqual(mod.huella(a), mod.huella(b))
        self.assertEqual(len(mod.huella(a)), 64)

    def test_alcance_protegidos_documentos_y_skill_md(self):
        mod = cargar()
        base = self.git("rev-parse", "main")
        head = self.commit({
            "src/a.py": "a = 2\n",
            "docs/guia.md": "# Guía 2\n",
            "graphify-out/graph.json": "{\"n\":1}\n",
            "skills/demo/SKILL.md": "# Skill 2\n",
        })
        with contextlib.chdir(self.repo):
            alc = mod.alcance(base, head)
        self.assertTrue(alc["suelto"])
        self.assertEqual(alc["intents"], [])
        self.assertEqual(alc["lista"], [
            ["skills/demo/SKILL.md", self.oid(base, "skills/demo/SKILL.md"),
             self.oid(head, "skills/demo/SKILL.md")]
        ])

    def test_alcance_intent_activo_vs_borrador_y_exclusions(self):
        mod = cargar()
        self.commit({
            "intent/activo/intent.md": intent_md("aceptado"),
            "intent/borrador/intent.md": intent_md("borrador"),
        })
        base = self.integrar()
        head_borrador = self.commit({
            "intent/borrador/avance.md": "avance\n",
            "src/a.py": "a = 2\n",
        })
        with contextlib.chdir(self.repo):
            alc = mod.alcance(base, head_borrador)
        self.assertTrue(alc["suelto"])
        self.assertEqual(alc["intents"], [])
        self.assertEqual(alc["lista"], [])

        head_activo = self.commit({
            "intent/activo/intent.md": intent_md("aceptado") + "\nNota.\n",
            "intent/activo/avance.md": "avance\n",
            "src/a.py": "a = 3\n",
            "docs/guia.md": "# Guía 3\n",
        })
        with contextlib.chdir(self.repo):
            alc = mod.alcance(base, head_activo)
        self.assertFalse(alc["suelto"])
        self.assertEqual(alc["intents"], ["intent/activo"])
        self.assertEqual(alc["lista"], [
            ["src/a.py", self.oid(base, "src/a.py"), self.oid(head_activo, "src/a.py")]
        ])

    def test_alcance_dos_intents_y_archivo_borrado_y_renombrado(self):
        mod = cargar()
        self.commit({
            "intent/uno/intent.md": intent_md("aceptado"),
            "intent/dos/intent.md": intent_md("aceptado"),
        })
        base = self.integrar()
        self.git("mv", "src/b.py", "src/c.py")
        head = self.commit({
            "intent/uno/avance.md": "1\n",
            "intent/dos/avance.md": "2\n",
            "src/a.py": None,
        })
        with contextlib.chdir(self.repo):
            alc = mod.alcance(base, head)
        self.assertFalse(alc["suelto"])
        self.assertEqual(alc["intents"], ["intent/dos", "intent/uno"])
        oid_b = self.oid(base, "src/b.py")
        self.assertEqual(alc["lista"], [
            ["src/a.py", self.oid(base, "src/a.py"), None],
            ["src/b.py", oid_b, None],
            ["src/c.py", None, oid_b],
        ])

    def test_a_revisar_fusiona_aplazos_y_descarta_iguales(self):
        mod = cargar()
        self.commit({"intent/x/intent.md": intent_md("aceptado")})
        c0 = self.integrar()
        c1 = self.commit({"src/a.py": "a = 2\n", "src/b.py": "b = 2\n", "intent/x/avance.md": "1\n"})
        self.integrar()
        c2 = self.commit({"src/a.py": "a = 3\n", "src/b.py": "b = 1\n", "intent/x/avance.md": "2\n"})
        eventos = [
            {
                "evento": "aplazo",
                "fecha": "2026-12-30T00:00:00+00:00",
                "intent": "intent/x",
                "lista": [
                    ["src/a.py", self.oid(c0, "src/a.py"), self.oid(c1, "src/a.py")],
                    ["src/b.py", self.oid(c0, "src/b.py"), self.oid(c1, "src/b.py")],
                ],
                "bytes": 100,
                "por": "cli",
            }
        ]
        with contextlib.chdir(self.repo):
            fusion = mod.a_revisar(c1, c2, intent="intent/x", eventos=eventos)
        self.assertEqual(fusion, [
            ["src/a.py", self.oid(c0, "src/a.py"), self.oid(c2, "src/a.py")],
        ])

        eventos.append({
            "evento": "revision",
            "fecha": "2026-12-30T00:01:00+00:00",
            "id": "i_1",
            "intent": "intent/x",
            "base": c0,
            "commit": c1,
            "lista": [["src/a.py", self.oid(c0, "src/a.py"), self.oid(c1, "src/a.py")]],
            "requisitos": mod.huella([]),
            "pasada": 1,
            "partes": 1,
            "resultado": "completa",
            "motivo": "",
            "consumo": self.consumo(),
        })
        with contextlib.chdir(self.repo):
            fusion_post = mod.a_revisar(c1, c2, intent="intent/x", eventos=eventos)
        self.assertEqual(fusion_post, [
            ["src/a.py", self.oid(c1, "src/a.py"), self.oid(c2, "src/a.py")],
        ])

        eventos_d = eventos + [
            {
                "evento": "aplazo",
                "fecha": "2026-12-30T00:00:30+00:00",
                "intent": "intent/x",
                "lista": [["src/d.py", None, self.oid(c1, "src/a.py")]],
                "bytes": 50,
                "por": "cli",
            },
        ]
        with contextlib.chdir(self.repo):
            fusion_d = mod.a_revisar(c1, c2, intent="intent/x", eventos=eventos_d)
        self.assertEqual(fusion_d, [
            ["src/a.py", self.oid(c1, "src/a.py"), self.oid(c2, "src/a.py")],
            ["src/d.py", None, self.oid(c1, "src/a.py")],
        ])

    def test_requisitos_cubre_artefactos_e_ignora_otros(self):
        mod = cargar()
        c0 = self.commit({
            "intent/x/intent.md": intent_md("aceptado"),
            "intent/x/spec.md": "# Spec\n",
            "intent/x/plan.md": "# Plan\n",
            "intent/x/decisiones/1.md": "# D1\n",
            "intent/x/avance.md": "1\n",
            "intent/y/intent.md": intent_md("aceptado"),
        })
        c1 = self.commit({"intent/x/avance.md": "2\n"})
        c2 = self.commit({"intent/x/spec.md": "# Spec modificado\n"})
        c3 = self.commit({"intent/x/plan-extra.md": "# Plan extra\n"})
        c4 = self.commit({"intent/x/decisiones/sub/2.md": "# D2\n"})
        with contextlib.chdir(self.repo):
            r0 = mod.requisitos(c0, ["intent/x"])
            r1 = mod.requisitos(c1, ["intent/x"])
            r2 = mod.requisitos(c2, ["intent/x"])
            r3 = mod.requisitos(c3, ["intent/x"])
            r4 = mod.requisitos(c4, ["intent/x"])
            ry = mod.requisitos(c0, ["intent/x", "intent/y"])
            r_vacio = mod.requisitos(c0, [])
        self.assertEqual(r0, r1)
        self.assertNotEqual(r0, r2)
        self.assertNotEqual(r2, r3)
        self.assertNotEqual(r3, r4)
        self.assertNotEqual(r0, ry)
        self.assertEqual(len(r_vacio), 64)

    def test_diff_y_tamano_cuenta_blob_repetido_una_vez(self):
        mod = cargar()
        base = self.git("rev-parse", "main")
        contenido = "linea = 1\n" * 5
        head = self.commit({
            "src/a.py": contenido,
            "src/dup1.py": contenido,
            "src/dup2.py": contenido,
            "src/b.py": None,
        })
        fila_mod = ["src/a.py", self.oid(base, "src/a.py"), self.oid(head, "src/a.py")]
        fila_dup1 = ["src/dup1.py", None, self.oid(head, "src/dup1.py")]
        fila_dup2 = ["src/dup2.py", None, self.oid(head, "src/dup2.py")]
        fila_del = ["src/b.py", self.oid(base, "src/b.py"), None]
        with contextlib.chdir(self.repo):
            d_mod = mod.diff(fila_mod)
            d_add = mod.diff(fila_dup1)
            d_del = mod.diff(fila_del)
            total = mod.tamano([fila_mod, fila_dup1, fila_dup2, fila_del])
            cero = mod.tamano([["src/a.py", self.oid(base, "src/a.py"), self.oid(base, "src/a.py")]])
        self.assertIn(b"-a = 1", d_mod)
        self.assertIn(b"+linea = 1", d_mod)
        self.assertIn(b"--- /dev/null", d_add)
        self.assertIn(b"+++ b/src/dup1.py", d_add)
        self.assertIn(b"--- a/src/b.py", d_del)
        self.assertIn(b"+++ /dev/null", d_del)
        self.assertEqual(total, len(d_mod) + len(d_del))
        self.assertEqual(cero, 0)

    def test_tamano_cuenta_cada_origen_de_un_mismo_contenido_nuevo(self):
        mod = cargar()
        base = self.git("rev-parse", "main")
        head = self.commit({"src/a.py": "igual = 1\n", "src/b.py": "igual = 1\n"})
        filas = [[r, self.oid(base, r), self.oid(head, r)] for r in ("src/a.py", "src/b.py")]
        self.assertNotEqual(filas[0][1], filas[1][1])
        with contextlib.chdir(self.repo):
            self.assertEqual(mod.tamano(filas), sum(len(mod.diff(f)) for f in filas))

    def test_tamano_no_suma_un_alta_igual_a_un_modificado(self):
        mod = cargar()
        base = self.git("rev-parse", "main")
        # "src/0.py" ordena antes que el modificado y "src/z.py" después.
        head = self.commit({"src/0.py": "igual = 1\n", "src/a.py": "igual = 1\n", "src/z.py": "igual = 1\n"})
        tocada = ["src/a.py", self.oid(base, "src/a.py"), self.oid(head, "src/a.py")]
        altas = [[r, None, self.oid(head, r)] for r in ("src/0.py", "src/z.py")]
        with contextlib.chdir(self.repo):
            for orden in ([altas[0], tocada, altas[1]], [altas[1], altas[0], tocada]):
                self.assertEqual(mod.tamano(orden), len(mod.diff(tocada)))

    def test_criticos_devuelve_ultimo_por_id(self):
        mod = cargar()
        eventos = [
            {"evento": "critico", "id": "k_1", "estado": "abierto"},
            {"evento": "critico", "id": "k_2", "estado": "abierto"},
            {"evento": "critico", "id": "k_1", "estado": "arreglado"},
            {"evento": "modo", "modo": "freno"},
        ]
        res = mod.criticos(eventos)
        self.assertEqual(set(res), {"k_1", "k_2"})
        self.assertEqual(res["k_1"]["estado"], "arreglado")
        self.assertEqual(res["k_2"]["estado"], "abierto")


class PuertaYModos(Base):
    def cli(self, *args, env=None):
        return subprocess.run(
            [sys.executable, str(CLI), *args],
            cwd=self.repo,
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            env=env,
        )

    def eventos(self):
        if not self.registro.exists():
            return []
        return [json.loads(linea) for linea in self.registro.read_text(encoding="utf-8").splitlines() if linea]

    def poner_modo(self, modo="freno", sueltos=True, referencia="msg_modo"):
        self.sembrar({
            "evento": "modo",
            "fecha": "2026-12-30T00:00:00+00:00",
            "modo": modo,
            "sueltos": sueltos,
            "referencia": referencia,
        })

    def revision(self, mod, base, commit, lista, *, intent=None, reqs=None, resultado="completa",
                 rev_id="i_1", pasada=1):
        return {
            "evento": "revision",
            "fecha": "2026-12-30T00:01:00+00:00",
            "id": rev_id,
            "intent": intent,
            "base": base,
            "commit": commit,
            "lista": lista,
            "requisitos": reqs if reqs is not None else mod.requisitos(commit, [intent] if intent else []),
            "pasada": pasada,
            "partes": 1,
            "resultado": resultado,
            "motivo": "",
            "consumo": self.consumo(),
        }

    def test_apagado_sin_archivo_y_explicito_no_toca_git_de_arbol(self):
        mod = cargar()
        with contextlib.chdir(self.repo), \
                mock.patch.object(mod.freno, "tree", side_effect=AssertionError("no debe leer árbol")), \
                mock.patch.object(mod.freno, "principal", side_effect=AssertionError("no debe leer principal")):
            self.assertEqual(mod.revisar("main", "HEAD"), [])
            self.assertEqual(mod.frenar("main", "HEAD"), [])
            self.poner_modo("apagado", sueltos=False)
            self.assertEqual(mod.revisar("main", "HEAD"), [])
            self.assertEqual(mod.frenar("main", "HEAD"), [])

    def test_ensayo_anota_sin_revision_y_no_frena_mirar_no_anota(self):
        mod = cargar()
        self.poner_modo("ensayo", sueltos=True)
        base = self.git("rev-parse", "main")
        head = self.commit({"skills/demo/SKILL.md": "# Skill cambiada\n"})
        res_mirar = self.cli("mirar", "--rama", "rama")
        self.assertEqual(res_mirar.returncode, 4, res_mirar.stdout + res_mirar.stderr)
        self.assertIn("skills/demo/SKILL.md", res_mirar.stdout)
        self.assertEqual([e["evento"] for e in self.eventos()], ["modo"])
        with contextlib.chdir(self.repo):
            self.assertEqual(mod.frenar(base, head), [])
        self.assertEqual([e["evento"] for e in self.eventos()], ["modo", "sin_revision"])
        self.assertEqual(self.eventos()[-1]["lista"], [
            ["skills/demo/SKILL.md", self.oid(base, "skills/demo/SKILL.md"),
             self.oid(head, "skills/demo/SKILL.md")]
        ])

    def test_sueltos_en_falso_anota_y_no_frena(self):
        mod = cargar()
        self.poner_modo("freno", sueltos=False)
        base = self.git("rev-parse", "main")
        head = self.commit({"skills/demo/SKILL.md": "# Skill cambiada\n"})
        with contextlib.chdir(self.repo):
            self.assertEqual(mod.frenar(base, head), [])
        self.assertEqual([e["evento"] for e in self.eventos()], ["modo", "sin_revision"])

    def test_linea_invalida_en_cada_modo(self):
        mod = cargar()
        for modo, debe_fallar in (("freno", True), ("ensayo", False), ("apagado", False), (None, False)):
            with self.subTest(modo=modo):
                self.registro.unlink(missing_ok=True)
                if modo is not None:
                    self.poner_modo(modo, sueltos=True)
                self.sembrar("{roto\n")
                aviso = io.StringIO()
                with contextlib.chdir(self.repo), contextlib.redirect_stderr(aviso):
                    if debe_fallar:
                        with self.assertRaises(mod.freno.Failed):
                            mod.frenar("main", "HEAD")
                    else:
                        self.assertEqual(mod.frenar("main", "HEAD"), [])
                        self.assertTrue(aviso.getvalue().strip())

    def test_req1_intent_activo_protegido_docs_y_revert(self):
        mod = cargar()
        self.poner_modo("freno", sueltos=True)
        self.commit({"intent/x/intent.md": intent_md("aceptado")})
        base = self.integrar()

        # Solo documentos pasan.
        docs = self.commit({"docs/guia.md": "# Docs\n", "graphify-out/graph.json": "{\"a\":1}\n",
                            "intent/x/avance.md": "1\n"})
        with contextlib.chdir(self.repo):
            self.assertEqual(mod.frenar(base, docs), [])

        # Código de intent activo sin recibo frena.
        head = self.commit({"src/a.py": "a = 2\n"})
        with contextlib.chdir(self.repo):
            faltas = mod.frenar(base, head)
        self.assertEqual([f["ruta"] for f in faltas], ["src/a.py"])

        # Recibo incompleto no alcanza.
        lista = [["src/a.py", self.oid(base, "src/a.py"), self.oid(head, "src/a.py")]]
        with contextlib.chdir(self.repo):
            self.sembrar(self.revision(mod, base, head, lista, intent="intent/x", resultado="incompleta"))
            self.assertEqual([f["ruta"] for f in mod.revisar(base, head)], ["src/a.py"])
            self.sembrar(self.revision(mod, base, head, lista, intent="intent/x", resultado="completa",
                                       rev_id="i_2"))
            self.assertEqual(mod.revisar(base, head), [])

        # Un revert pasa sin recibo.
        nuevo_main = self.integrar()
        parche = subprocess.run(["/usr/bin/git", "diff", "--binary", base, nuevo_main], cwd=self.repo,
                                capture_output=True, check=True).stdout
        subprocess.run(["/usr/bin/git", "apply", "-R", "--index"], cwd=self.repo, input=parche, check=True)
        self.git("commit", "-qm", "revert")
        rev = self.git("rev-parse", "HEAD")
        with contextlib.chdir(self.repo):
            self.assertEqual(mod.revisar(nuevo_main, rev), [])

    def test_req1_salir_de_lista_y_main_avanza_pide_solo_ese_archivo(self):
        mod = cargar()
        self.poner_modo("freno", sueltos=True)
        self.commit({"intent/x/intent.md": intent_md("aceptado")})
        c0 = self.integrar()
        head = self.commit({"intent/x/avance.md": "1\n", "src/a.py": "a = 2\n", "src/b.py": "b = 2\n"})
        lista = [
            ["src/a.py", self.oid(c0, "src/a.py"), self.oid(head, "src/a.py")],
            ["src/b.py", self.oid(c0, "src/b.py"), self.oid(head, "src/b.py")],
        ]
        with contextlib.chdir(self.repo):
            self.sembrar(self.revision(mod, c0, head, lista, intent="intent/x"))
            self.assertEqual(mod.revisar(c0, head), [])

        # Sacar src/b.py de la rama frena nombrando src/b.py.
        self.git("checkout", "-qB", "menos", c0)
        head_menos = self.commit({"intent/x/avance.md": "1\n", "src/a.py": "a = 2\n"})
        with contextlib.chdir(self.repo):
            faltas = mod.revisar(c0, head_menos)
        self.assertEqual([f["ruta"] for f in faltas], ["src/b.py"])
        self.assertEqual(faltas[0]["motivo"], "salio_de_lista")

        # main avanza y toca src/a.py: vuelve a pedir pasada solo por src/a.py.
        self.git("checkout", "-q", "main")
        c1 = self.commit({"src/a.py": "a = 99\n"})
        self.git("checkout", "-qB", "rebased", c1)
        head2 = self.commit({"intent/x/avance.md": "1\n", "src/a.py": "a = 2\n", "src/b.py": "b = 2\n"})
        with contextlib.chdir(self.repo):
            faltas_main = mod.revisar(c1, head2)
        self.assertEqual([f["ruta"] for f in faltas_main], ["src/a.py"])
        self.assertEqual(faltas_main[0]["motivo"], "cambio_contenido")

        # Si cambian los requisitos, el recibo vence para todos los archivos.
        self.git("checkout", "-qB", "spec_cambio", c0)
        head_spec = self.commit({
            "intent/x/spec.md": "# Spec nuevo\n",
            "intent/x/avance.md": "1\n",
            "src/a.py": "a = 2\n",
            "src/b.py": "b = 2\n",
        })
        with contextlib.chdir(self.repo):
            faltas_req = mod.revisar(c0, head_spec)
        self.assertEqual([(f["ruta"], f["motivo"]) for f in faltas_req], [
            ("src/a.py", "requisitos_cambiaron"),
            ("src/b.py", "requisitos_cambiaron"),
        ])

    def test_permiso_saltear_con_huella_exacta(self):
        mod = cargar()
        self.poner_modo("freno", sueltos=True)
        base = self.git("rev-parse", "main")
        head = self.commit({"skills/demo/SKILL.md": "# Skill 2\n"})
        lista = [["skills/demo/SKILL.md", self.oid(base, "skills/demo/SKILL.md"),
                  self.oid(head, "skills/demo/SKILL.md")]]
        self.sembrar({
            "evento": "permiso",
            "fecha": "2026-12-30T00:02:00+00:00",
            "que": "saltear",
            "huella": mod.huella([]),
            "critico": None,
            "referencia": "msg_mal",
        })
        with contextlib.chdir(self.repo):
            self.assertEqual([f["ruta"] for f in mod.revisar(base, head)], ["skills/demo/SKILL.md"])
        self.sembrar({
            "evento": "permiso",
            "fecha": "2026-12-30T00:03:00+00:00",
            "que": "saltear",
            "huella": mod.huella(lista),
            "critico": None,
            "referencia": "msg_ok",
        })
        with contextlib.chdir(self.repo):
            self.assertEqual(mod.revisar(base, head), [])

    def test_req8_critico_abierto_intent_y_suelto(self):
        mod = cargar()
        self.poner_modo("freno", sueltos=True)
        self.commit({"intent/x/intent.md": intent_md("aceptado")})
        base = self.integrar()
        head_docs = self.commit({"intent/x/avance.md": "1\n"})
        crit = {
            "evento": "critico",
            "fecha": "2026-12-30T00:01:00+00:00",
            "id": "k_1",
            "revision": "i_1",
            "intent": "intent/x",
            "ruta": "src/a.py",
            "linea": 1,
            "titulo": "falla grave",
            "estado": "abierto",
            "referencia": None,
        }
        self.sembrar(crit)
        # Un avance de solo documentos no queda frenado por un crítico abierto.
        with contextlib.chdir(self.repo):
            self.assertEqual(mod.revisar(base, head_docs), [])

        # Si entra código, el crítico abierto frena aunque tenga recibo completo.
        head_codigo = self.commit({"intent/x/avance.md": "2\n", "src/a.py": "a = 2\n"})
        lista_codigo = [["src/a.py", self.oid(base, "src/a.py"), self.oid(head_codigo, "src/a.py")]]
        with contextlib.chdir(self.repo):
            self.sembrar(self.revision(mod, base, head_codigo, lista_codigo, intent="intent/x"))
            faltas = mod.revisar(base, head_codigo)
        self.assertEqual([(f["motivo"], f["critico"]) for f in faltas], [("critico_abierto", "k_1")])

        for estado in ("arreglado", "aceptado", "refutado"):
            with self.subTest(estado=estado):
                self.sembrar({**crit, "estado": estado, "referencia": "msg_cierre"})
                with contextlib.chdir(self.repo):
                    self.assertEqual(mod.revisar(base, head_codigo), [])

        # Crítico en suelto frena solo entregas que traen su ruta.
        self.git("checkout", "-qB", "suelto_a", base)
        head_a = self.commit({"skills/demo/SKILL.md": "# Skill a\n"})
        lista_a = [["skills/demo/SKILL.md", self.oid(base, "skills/demo/SKILL.md"),
                    self.oid(head_a, "skills/demo/SKILL.md")]]
        with contextlib.chdir(self.repo):
            self.sembrar(self.revision(mod, base, head_a, lista_a, intent=None, rev_id="i_s"))
        crit_s = {
            **crit,
            "id": "k_2",
            "revision": "i_s",
            "intent": None,
            "ruta": "skills/demo/SKILL.md",
        }
        self.sembrar(crit_s)
        with contextlib.chdir(self.repo):
            faltas_s = mod.revisar(base, head_a)
        self.assertEqual([(f["motivo"], f["critico"]) for f in faltas_s], [("critico_abierto", "k_2")])

        self.git("checkout", "-qB", "suelto_b", base)
        head_b = self.commit({"skills/otra/SKILL.md": "# Otra\n"})
        lista_b = [["skills/otra/SKILL.md", None, self.oid(head_b, "skills/otra/SKILL.md")]]
        with contextlib.chdir(self.repo):
            self.sembrar(self.revision(mod, base, head_b, lista_b, intent=None, rev_id="i_s2"))
            self.assertEqual(mod.revisar(base, head_b), [])

    def test_req2_aplazar_continuar_cambiando_y_cerrar_con_una_revision(self):
        mod = cargar()
        self.poner_modo("freno", sueltos=True)
        self.commit({"intent/x/intent.md": intent_md("aceptado")})
        c0 = self.integrar()
        c1 = self.commit({"intent/x/avance.md": "1\n", "src/a.py": "a = 2\n"})
        res = self.cli("aplazar", "--rama", "rama", "--intent", "x")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        with contextlib.chdir(self.repo):
            self.assertEqual(mod.frenar(c0, c1), [])
        self.integrar()

        # Seguir cambiando el mismo archivo y cerrar con una revisión que cubre b0 -> b2.
        c2 = self.commit({"intent/x/avance.md": "2\n", "src/a.py": "a = 3\n"})
        with contextlib.chdir(self.repo):
            faltas = mod.revisar(c1, c2)
        self.assertEqual([f["ruta"] for f in faltas], ["src/a.py"])
        lista_fusion = [["src/a.py", self.oid(c0, "src/a.py"), self.oid(c2, "src/a.py")]]
        with contextlib.chdir(self.repo):
            self.sembrar(self.revision(mod, c1, c2, lista_fusion, intent="intent/x"))
            self.assertEqual(mod.revisar(c1, c2), [])

    def test_req2_aplazar_tope_intent_inactivo_y_archivar(self):
        mod = cargar()
        self.poner_modo("freno", sueltos=True)
        self.commit({"intent/activo/intent.md": intent_md("aceptado"),
                     "intent/borrador/intent.md": intent_md("borrador")})
        base = self.integrar()

        # Intent no activo rechazado.
        self.commit({"intent/borrador/avance.md": "1\n", "src/a.py": "a = 2\n"})
        res_b = self.cli("aplazar", "--rama", "rama", "--intent", "borrador")
        self.assertEqual(res_b.returncode, 4, res_b.stdout + res_b.stderr)

        # Supera TOPE_BYTES rechazado (entrega sola y acumulado entre dos aplazos).
        self.git("checkout", "-qB", "grande", base)
        self.commit({"intent/activo/avance.md": "1\n", "src/grande.py": "x = '" + ("a" * (mod.TOPE_BYTES + 1000)) + "'\n"})
        res_g = self.cli("aplazar", "--rama", "grande", "--intent", "intent/activo")
        self.assertEqual(res_g.returncode, 4, res_g.stdout + res_g.stderr)

        self.git("checkout", "-qB", "mitad1", base)
        m1 = self.commit({"intent/activo/avance.md": "1\n", "src/m1.py": "x = '" + ("b" * (mod.TOPE_BYTES // 2 + 2000)) + "'\n"})
        self.assertEqual(self.cli("aplazar", "--rama", "mitad1", "--intent", "intent/activo").returncode, 0)
        self.integrar("mitad1")
        self.git("checkout", "-qB", "mitad2", m1)
        self.commit({"intent/activo/avance.md": "2\n", "src/m2.py": "x = '" + ("c" * (mod.TOPE_BYTES // 2 + 2000)) + "'\n"})
        res_acum = self.cli("aplazar", "--rama", "mitad2", "--intent", "intent/activo")
        self.assertEqual(res_acum.returncode, 4, res_acum.stdout + res_acum.stderr)
        # Limpiamos el registro de mitades para probar archivar con un solo aplazo limpio.
        self.registro.unlink()
        self.poner_modo("freno", sueltos=True)
        self.git("checkout", "-qB", "base_arch", base)
        self.git("branch", "-f", "main", base)

        # Archivar con aplazo pendiente o crítico abierto frena aunque no entre código.
        self.git("checkout", "-qB", "chica", base)
        c1 = self.commit({"intent/activo/avance.md": "1\n", "src/a.py": "a = 2\n"})
        res_ok = self.cli("aplazar", "--rama", "chica", "--intent", "intent/activo")
        self.assertEqual(res_ok.returncode, 0, res_ok.stdout + res_ok.stderr)
        self.integrar("chica")

        self.git("checkout", "-qB", "archivar", "main")
        (self.repo / "intent/archivo").mkdir(parents=True, exist_ok=True)
        self.git("mv", "intent/activo", "intent/archivo/activo")
        self.git("commit", "-qm", "archivar")
        c_arch = self.git("rev-parse", "HEAD")
        with contextlib.chdir(self.repo):
            faltas = mod.revisar(c1, c_arch)
        self.assertTrue(any(f["motivo"] == "aplazo_pendiente" and f["intent"] == "intent/activo" for f in faltas))

        # Crítico abierto también frena el archivo.
        self.sembrar({
            "evento": "critico",
            "fecha": "2026-12-30T00:02:00+00:00",
            "id": "k_arch",
            "revision": "i_1",
            "intent": "intent/activo",
            "ruta": "src/a.py",
            "linea": 1,
            "titulo": "sin cerrar",
            "estado": "abierto",
            "referencia": None,
        })
        with contextlib.chdir(self.repo):
            faltas2 = mod.revisar(c1, c_arch)
        self.assertTrue(any(f["motivo"] == "critico_abierto" and f["critico"] == "k_arch" for f in faltas2))

    def test_dos_intents_tocados_y_recibo_con_uno(self):
        mod = cargar()
        self.poner_modo("freno", sueltos=True)
        self.commit({"intent/uno/intent.md": intent_md("aceptado"),
                     "intent/dos/intent.md": intent_md("aceptado")})
        base = self.integrar()
        head = self.commit({"intent/uno/avance.md": "1\n", "intent/dos/avance.md": "2\n", "src/a.py": "a = 2\n"})
        lista = [["src/a.py", self.oid(base, "src/a.py"), self.oid(head, "src/a.py")]]
        with contextlib.chdir(self.repo):
            reqs_ambos = mod.requisitos(head, ["intent/dos", "intent/uno"])
            self.sembrar(self.revision(mod, base, head, lista, intent="intent/uno", reqs=reqs_ambos))
            self.assertEqual(mod.revisar(base, head), [])

    def test_mensaje_y_cli_alcance_y_correr_perezoso(self):
        mod = cargar()
        texto = mod.mensaje([{"ruta": f"src/f{n:02}.py", "motivo": "sin_revision"} for n in range(25)], rama="feat")
        self.assertIn("25", texto)
        self.assertIn(f"python3 {CLI.resolve()} correr --rama feat", texto)
        self.assertLessEqual(len(mod.freno.canonical({"status": 4, "message": texto}).encode("utf-8")) + 1, 16384)

        self.commit({"skills/demo/SKILL.md": "# Skill cli\n"})
        res_alc = self.cli("alcance")
        self.assertEqual(res_alc.returncode, 0, res_alc.stderr)
        datos = json.loads(res_alc.stdout)
        self.assertTrue(datos["suelto"])
        self.assertEqual([f[0] for f in datos["lista"]], ["skills/demo/SKILL.md"])

        # correr importa integridad_correr recién ahí.
        # Python busca primero al lado del script: el doble va en una copia de la carpeta.
        copia = self.root / "scripts"
        shutil.copytree(SCRIPTS, copia, ignore=shutil.ignore_patterns("__pycache__"))
        (copia / "integridad_correr.py").write_text(
            "def correr(rama, intent=None, pedido=None):\n"
            "    print(f'correr:{rama}:{intent}:{pedido}')\n"
            "    return 0\n"
        )
        res_correr = subprocess.run(
            [sys.executable, str(copia / "integridad.py"), "correr", "--rama", "rama",
             "--intent", "intent/x", "--pedido", "msg_9"],
            cwd=self.repo, capture_output=True, text=True)
        self.assertEqual(res_correr.returncode, 0, res_correr.stderr + res_correr.stdout)
        self.assertIn("correr:rama:intent/x:msg_9", res_correr.stdout)

    def test_una_sola_clase_denied(self):
        mod = cargar()
        self.assertIs(mod.freno, mod.pruebas.freno)
        self.assertIs(mod._causa, mod.pruebas._causa)
        self.assertIs(mod._comprobando, mod.pruebas._comprobando)
        self.assertFalse(hasattr(mod, "_cargar_script"))
        self.assertFalse(hasattr(mod, "_cargar_freno"))

        # Cuando freno es __main__, integridad y pruebas comparten ese mismo módulo y Denied.
        codigo = (
            "import importlib.util, sys, types\n"
            "main = types.ModuleType('__main__')\n"
            "main.__file__ = sys.argv[1]\n"
            "main.Denied = type('Denied', (Exception,), {})\n"
            "main.Failed = type('Failed', (main.Denied,), {})\n"
            "sys.modules['__main__'] = main\n"
            "spec = importlib.util.spec_from_file_location('i', sys.argv[2])\n"
            "i = importlib.util.module_from_spec(spec); spec.loader.exec_module(i)\n"
            "assert i.freno is main\n"
            "assert i.pruebas.freno is main\n"
        )
        res = subprocess.run([sys.executable, "-c", codigo, str(SCRIPTS / "freno"), str(CLI)],
                             capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)

        # Un Denied lanzado por pruebas._es_revert se captura como freno.Failed, no escapa.
        self.poner_modo("freno", sueltos=True)
        self.commit({"intent/x/intent.md": intent_md("aceptado")})
        base = self.integrar()
        head = self.commit({"intent/x/avance.md": "1\n", "src/a.py": "a = 2\n"})
        with contextlib.chdir(self.repo), \
                mock.patch.object(mod.pruebas, "_es_revert",
                                  side_effect=mod.pruebas.freno.Denied("fallo reflog", "git_log")):
            with self.assertRaises(mod.freno.Failed) as err:
                mod.revisar(base, head)
        self.assertEqual(err.exception.code, "git_log")

    def test_saltear_no_tapa_criticos(self):
        mod = cargar()
        self.poner_modo("freno", sueltos=True)
        self.commit({"intent/x/intent.md": intent_md("aceptado")})
        c0 = self.integrar()
        c1 = self.commit({"intent/x/avance.md": "1\n", "src/a.py": "a = 2\n"})
        lista = [["src/a.py", self.oid(c0, "src/a.py"), self.oid(c1, "src/a.py")]]

        # Saltear suple la revisión que falta cuando no hay críticos abiertos.
        self.sembrar({
            "evento": "permiso",
            "fecha": "2026-12-30T00:02:00+00:00",
            "que": "saltear",
            "huella": mod.huella(lista),
            "critico": None,
            "referencia": "msg_saltear",
        })
        with contextlib.chdir(self.repo):
            self.assertEqual(mod.revisar(c0, c1), [])

        # Con crítico abierto en el intent, saltear no lo tapa (tampoco agrega sin_revision).
        crit = {
            "evento": "critico",
            "fecha": "2026-12-30T00:03:00+00:00",
            "id": "k_salt",
            "revision": "i_1",
            "intent": "intent/x",
            "ruta": "src/a.py",
            "linea": 1,
            "titulo": "falla abierta",
            "estado": "abierto",
            "referencia": None,
        }
        self.sembrar(crit)
        with contextlib.chdir(self.repo):
            faltas = mod.revisar(c0, c1)
        self.assertEqual([(f["motivo"], f.get("critico")) for f in faltas], [("critico_abierto", "k_salt")])

        # También suple aplazos pendientes al archivar, pero no el crítico abierto.
        self.registro.unlink()
        self.poner_modo("freno", sueltos=True)
        self.git("checkout", "-qB", "salt_apl", c0)
        c_apl = self.commit({"intent/x/avance.md": "1\n", "src/a.py": "a = 2\n"})
        lista_apl = [["src/a.py", self.oid(c0, "src/a.py"), self.oid(c_apl, "src/a.py")]]
        self.assertEqual(self.cli("aplazar", "--rama", "salt_apl", "--intent", "x").returncode, 0)
        self.integrar("salt_apl")
        self.git("checkout", "-qB", "salt_arch", "main")
        (self.repo / "intent/archivo").mkdir(parents=True, exist_ok=True)
        self.git("mv", "intent/x", "intent/archivo/x")
        self.git("commit", "-qm", "archivar")
        c_arch = self.git("rev-parse", "HEAD")
        with contextlib.chdir(self.repo):
            self.assertTrue(any(f["motivo"] == "aplazo_pendiente" for f in mod.revisar(c_apl, c_arch)))
        self.sembrar({
            "evento": "permiso",
            "fecha": "2026-12-30T00:04:00+00:00",
            "que": "saltear",
            "huella": mod.huella(lista_apl),
            "critico": None,
            "referencia": "msg_saltear_arch",
        })
        with contextlib.chdir(self.repo):
            self.assertEqual(mod.revisar(c_apl, c_arch), [])
        self.sembrar(crit)
        with contextlib.chdir(self.repo):
            faltas_arch = mod.revisar(c_apl, c_arch)
        self.assertEqual([(f["motivo"], f.get("critico")) for f in faltas_arch], [("critico_abierto", "k_salt")])

    def test_archivar_con_edicion_o_borrado_frena(self):
        mod = cargar()
        self.poner_modo("freno", sueltos=True)
        self.commit({"intent/x/intent.md": intent_md("aceptado")})
        c0 = self.integrar()
        c1 = self.commit({"intent/x/avance.md": "1\n", "src/a.py": "a = 2\n"})
        self.assertEqual(self.cli("aplazar", "--rama", "rama", "--intent", "x").returncode, 0)
        self.integrar()
        self.sembrar({
            "evento": "critico",
            "fecha": "2026-12-30T00:02:00+00:00",
            "id": "k_arch_mod",
            "revision": "i_1",
            "intent": "intent/x",
            "ruta": "src/a.py",
            "linea": 1,
            "titulo": "sin cerrar",
            "estado": "abierto",
            "referencia": None,
        })

        # Mover a intent/archivo/x y a la vez editar intent.md.
        self.git("checkout", "-qB", "arch_edit", c1)
        (self.repo / "intent/archivo").mkdir(parents=True, exist_ok=True)
        self.git("mv", "intent/x", "intent/archivo/x")
        c_edit = self.commit({"intent/archivo/x/intent.md": intent_md("archivado") + "\nCerrado.\n"})

        # Borrar intent/x/intent.md sin moverlo a archivo/.
        self.git("checkout", "-qB", "arch_del", c1)
        c_del = self.commit({"intent/x/intent.md": None})

        for nombre, head in (("movido_y_editado", c_edit), ("borrado", c_del)):
            with self.subTest(caso=nombre):
                with contextlib.chdir(self.repo):
                    faltas = mod.revisar(c1, head)
                motivos = {(f["motivo"], f.get("critico"), f["intent"]) for f in faltas}
                self.assertIn(("aplazo_pendiente", None, "intent/x"), motivos)
                self.assertIn(("critico_abierto", "k_arch_mod", "intent/x"), motivos)
                res_apl = self.cli("aplazar", "--rama", "arch_edit" if nombre == "movido_y_editado" else "arch_del",
                                   "--intent", "x")
                self.assertEqual(res_apl.returncode, 4, res_apl.stdout + res_apl.stderr)

    def test_aplazar_intent_no_tocado_rechaza(self):
        self.poner_modo("freno", sueltos=True)
        self.commit({"intent/x/intent.md": intent_md("aceptado")})
        self.integrar()
        self.commit({"skills/demo/SKILL.md": "# Skill cambiada\n"})
        res = self.cli("aplazar", "--rama", "rama", "--intent", "x")
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
        self.assertIn("tocar la carpeta", res.stdout)
        self.assertEqual([e["evento"] for e in self.eventos()], ["modo"])

    def test_intent_acepta_la_ruta_de_su_intent_md(self):
        mod = cargar()
        self.poner_modo("freno", sueltos=True)
        self.commit({"intent/x/intent.md": intent_md("aceptado")})
        self.integrar()
        self.commit({"intent/x/avance.md": "1\n", "src/a.py": "a = 2\n"})
        for malo in ("", "archivo", "intent/archivo/intent.md", "intent/../intent.md", "intent/./intent.md",
                     "intent//intent.md", "x/intent.md", "intent/x/spec.md", "intent/x/y/intent.md",
                     "intent/archivo/x/intent.md"):
            with self.subTest(malo=malo):
                res = self.cli("aplazar", "--rama", "rama", "--intent", malo)
                self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
                self.assertIn("intent_invalido", res.stdout + res.stderr)
        pedido = {"accion": "aplazar", "rama": "rama", "intent": "intent/-x/intent.md"}
        with contextlib.chdir(self.repo), self.assertRaises(mod.freno.Denied):
            mod._validar_pedido(json.dumps(pedido))
        res = self.cli("aplazar", "--rama", "rama", "--intent", "intent/x/intent.md")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.eventos()[-1]["intent"], "intent/x")

    def test_requisitos_al_archivar_normaliza_rutas(self):
        mod = cargar()
        self.poner_modo("freno", sueltos=True)
        c0 = self.commit({
            "intent/x/intent.md": intent_md("aceptado"),
            "intent/x/spec.md": "# Spec\n",
            "intent/x/plan.md": "# Plan\n",
            "intent/x/decisiones/1.md": "# D1\n",
            "intent/x/avance.md": "1\n",
        })
        self.integrar()
        self.git("checkout", "-qB", "arch_codigo", c0)
        (self.repo / "intent/archivo").mkdir(parents=True, exist_ok=True)
        self.git("mv", "intent/x", "intent/archivo/x")
        c_arch = self.commit({"src/a.py": "a = 2\n"}, mensaje="código y archivo")
        c_arch_spec = self.commit({"intent/archivo/x/spec.md": "# Spec cambiado\n"})

        with contextlib.chdir(self.repo):
            r_antes = mod.requisitos(c0, ["intent/x"])
            r_arch = mod.requisitos(c_arch, ["intent/x"])
            r_arch_spec = mod.requisitos(c_arch_spec, ["intent/x"])
        self.assertEqual(r_antes, r_arch)
        self.assertNotEqual(r_arch, r_arch_spec)

        # Con código y archivo en el mismo avance, el recibo con requisitos previos vale.
        lista = [["src/a.py", self.oid(c0, "src/a.py"), self.oid(c_arch, "src/a.py")]]
        with contextlib.chdir(self.repo):
            self.sembrar(self.revision(mod, c0, c_arch, lista, intent="intent/x", reqs=r_antes))
            self.assertEqual(mod.revisar(c0, c_arch), [])

    def test_aplazos_pendientes_con_saltear_y_nuevo_aplazo(self):
        mod = cargar()
        lista1 = [["src/a.py", self.oid("main", "src/a.py"), "1" * 40]]
        lista2 = [["src/b.py", self.oid("main", "src/b.py"), "2" * 40]]
        eventos = [
            {
                "evento": "aplazo",
                "fecha": "2026-12-30T00:00:00+00:00",
                "intent": "intent/x",
                "lista": lista1,
                "bytes": 10,
                "por": "cli",
            },
            # Un saltear con otra huella no limpia el aplazo pendiente.
            {
                "evento": "permiso",
                "fecha": "2026-12-30T00:01:00+00:00",
                "que": "saltear",
                "huella": mod.huella(lista2),
                "critico": None,
                "referencia": "msg_otro",
            },
        ]
        self.assertEqual(mod._aplazos_pendientes("intent/x", eventos), lista1)
        # Un saltear con la huella de todos los pendientes hasta ahí los limpia.
        eventos.append({
            "evento": "permiso",
            "fecha": "2026-12-30T00:02:00+00:00",
            "que": "saltear",
            "huella": mod.huella(lista1),
            "critico": None,
            "referencia": "msg_salto",
        })
        self.assertEqual(mod._aplazos_pendientes("intent/x", eventos), [])
        # Un aplazo nuevo posterior vuelve a estar pendiente.
        eventos.append({
            "evento": "aplazo",
            "fecha": "2026-12-30T00:03:00+00:00",
            "intent": "intent/x",
            "lista": lista2,
            "bytes": 10,
            "por": "cli",
        })
        self.assertEqual(mod._aplazos_pendientes("intent/x", eventos), lista2)

    def test_mensaje_con_critico_abierto_y_sin_cuota_entra_en_16kb(self):
        mod = cargar()
        faltas = [
            {"ruta": f"src/f{n:02}_{'x' * 120}.py", "motivo": "critico_abierto", "critico": f"k_{n}", "intent": "intent/x"}
            for n in range(25)
        ]
        texto = mod.mensaje(faltas, rama="feat")
        self.assertIn("correr --rama feat", texto)
        self.assertIn("refutar", texto)
        self.assertIn("pedir aceptar", texto)
        self.assertIn("pedir saltear --rama feat", texto)
        self.assertLessEqual(len(mod.freno.canonical({"status": 4, "message": texto}).encode("utf-8")) + 1, 16384)

        sin_crit = mod.mensaje([{"ruta": "src/a.py", "motivo": "sin_revision"}], rama="feat")
        self.assertIn("correr --rama feat", sin_crit)
        self.assertIn("pedir saltear --rama feat", sin_crit)


class SaltearYAplazos(Base):
    def test_un_saltear_previo_no_deja_archivar_con_un_aplazo_posterior(self):
        mod = cargar()
        with contextlib.chdir(self.repo):
            mod.anotar({"evento": "modo", "modo": "freno", "sueltos": True, "referencia": "msg_modo"})
        self.commit({"intent/x/intent.md": intent_md("aceptado")})
        base = self.integrar()
        self.git("checkout", "-qB", "cierre", base)
        (self.repo / "intent/archivo").mkdir(parents=True)
        self.git("mv", "intent/x", "intent/archivo/x")
        cierre = self.commit({"src/b.py": "b = 9\n"})
        fila = ["src/b.py", self.oid(base, "src/b.py"), self.oid(cierre, "src/b.py")]
        self.sembrar(
            {"evento": "permiso", "fecha": "2026-12-30T00:01:00+00:00", "que": "saltear",
             "huella": mod.huella([fila]), "critico": None, "referencia": "msg_saltear"},
            {"evento": "aplazo", "fecha": "2026-12-30T00:02:00+00:00", "intent": "intent/x",
             "lista": [["src/a.py", self.oid(base, "src/a.py"), "1" * 40]], "bytes": 1, "por": "rama"})
        with contextlib.chdir(self.repo):
            faltas = mod.revisar(base, cierre)
        self.assertEqual([(f["ruta"], f["motivo"]) for f in faltas], [("src/a.py", "aplazo_pendiente")])


class AplazoImposibleDeCubrir(Base):
    """Un archivo aplazado que después vuelve atrás no sale en ninguna lista: no puede quedar pendiente."""

    def _aplazar(self, mod, base, commit, rutas):
        def oid(ref, ruta):
            return self.git("ls-tree", ref, "--", ruta).split()[2] if self.git("ls-tree", ref, "--", ruta) else None

        filas = [[r, oid(base, r), oid(commit, r)] for r in rutas]
        with contextlib.chdir(self.repo):
            mod.anotar({"evento": "aplazo", "intent": "intent/x", "lista": filas, "bytes": 1,
                        "por": "term_x"})
        return filas

    def _revision(self, mod, base, commit):
        with contextlib.chdir(self.repo):
            mod.anotar({"evento": "revision", "id": "i_abc", "intent": "intent/x", "base": base, "commit": commit,
                        "lista": mod.a_revisar(base, commit, intent="intent/x"),
                        "requisitos": mod.requisitos(commit, ["intent/x"]), "pasada": 1, "partes": 1,
                        "resultado": "completa", "motivo": "ok", "consumo": None})

    def _pendientes(self, mod):
        with contextlib.chdir(self.repo):
            return mod._aplazos_pendientes("intent/x", mod.leer())

    def _modo(self):
        self.sembrar({"evento": "modo", "fecha": "2026-12-30T00:00:00+00:00", "modo": "freno",
                      "sueltos": True, "referencia": "msg_modo"})

    def _base(self):
        mod = cargar()
        self._modo()
        self.commit({"intent/x/intent.md": intent_md("aceptado"), "src/b.py": "b = 1\n"})
        return mod, self.integrar()

    def test_ida_y_vuelta_entre_los_aplazos(self):
        mod, c0 = self._base()
        c1 = self.commit({"intent/x/avance.md": "1\n", "src/b.py": "b = 2\n"})
        self._aplazar(mod, c0, c1, ["src/b.py"])
        c2 = self.commit({"intent/x/avance.md": "2\n", "src/b.py": "b = 1\n"})
        vuelta = self._aplazar(mod, c1, c2, ["src/b.py"])
        self.assertEqual(self._pendientes(mod), [])
        # La puerta sigue aceptando la entrega de la vuelta que se aplazó.
        with contextlib.chdir(self.repo):
            self.assertEqual(mod.frenar(c1, c2), [])
        self.assertEqual(vuelta[0][0], "src/b.py")

    def _ida_y_vuelta(self, mod, c0):
        c1 = self.commit({"intent/x/avance.md": "1\n", "src/b.py": "b = 2\n"})
        self._aplazar(mod, c0, c1, ["src/b.py"])
        c2 = self.commit({"intent/x/avance.md": "2\n", "src/b.py": "b = 1\n"})
        self._aplazar(mod, c1, c2, ["src/b.py"])
        return c2

    def _frenadas(self, mod, base, commit):
        with contextlib.chdir(self.repo):
            return [(f["ruta"], f["motivo"]) for f in mod.frenar(base, commit)]

    def test_reaplicado_sin_aplazo_nuevo_frena(self):
        mod, c0 = self._base()
        c2 = self._ida_y_vuelta(mod, c0)
        c3 = self.commit({"intent/x/avance.md": "3\n", "src/b.py": "b = 2\n"})
        self.assertEqual(self._frenadas(mod, c2, c3), [("src/b.py", "sin_revision")])

    def test_reaplicado_con_aplazo_nuevo_entra_y_queda_pendiente(self):
        mod, c0 = self._base()
        c2 = self._ida_y_vuelta(mod, c0)
        c3 = self.commit({"intent/x/avance.md": "3\n", "src/b.py": "b = 2\n"})
        nueva = self._aplazar(mod, c2, c3, ["src/b.py"])
        self.assertEqual(self._frenadas(mod, c2, c3), [])
        self.assertEqual(self._pendientes(mod)[-1:], nueva)

    def test_ida_y_vuelta_junto_a_otra_pendiente(self):
        mod, c0 = self._base()
        c2 = self._ida_y_vuelta(mod, c0)
        c3 = self.commit({"intent/x/avance.md": "3\n", "src/a.py": "a = 2\n"})
        otra = self._aplazar(mod, c2, c3, ["src/a.py"])
        self.assertEqual(self._frenadas(mod, c2, c3), [])
        c4 = self.commit({"intent/x/avance.md": "4\n", "src/b.py": "b = 2\n"})
        self.assertIn(("src/b.py", "sin_revision"), self._frenadas(mod, c3, c4))
        self.assertEqual(self._pendientes(mod), otra)

    def test_borrado_o_revertido_con_una_completa_posterior(self):
        for nombre, despues in (("borrado", {"src/nuevo.py": None}), ("revertido", {"src/b.py": "b = 1\n"})):
            with self.subTest(nombre):
                self.setUp()
                mod, c0 = self._base()
                ruta = next(iter(despues))
                c1 = self.commit({"intent/x/avance.md": "1\n", ruta: "x = 2\n"})
                self._aplazar(mod, c0, c1, [ruta])
                self.integrar()
                c2 = self.commit({"intent/x/avance.md": "2\n", "src/otro.py": "o = 1\n", **despues})
                self.assertEqual([f[0] for f in self._pendientes(mod)], [ruta])
                self._revision(mod, c1, c2)
                self.assertEqual(self._pendientes(mod), [])
                with contextlib.chdir(self.repo):
                    self.assertEqual(mod.frenar(c1, c2), [])
                    eventos = mod.leer()
                    reqs = mod.requisitos(c2, ["intent/x"])
                    alc = mod.alcance(c1, c2)
                    self.assertEqual(mod._faltas_de_revision(alc, reqs, eventos), [])
                    import integridad_correr
                    self.assertIsNotNone(integridad_correr._recibo_vigente(
                        eventos, mod, c1, c2, "intent/x", reqs))

    def test_sin_ese_commit_sigue_pendiente(self):
        mod, c0 = self._base()
        c1 = self.commit({"intent/x/avance.md": "1\n", "src/nuevo.py": "x = 2\n"})
        filas = self._aplazar(mod, c0, c1, ["src/nuevo.py"])
        with contextlib.chdir(self.repo):
            mod.anotar({"evento": "revision", "id": "i_abc", "intent": "intent/x", "base": c0, "commit": "a" * 40,
                        "lista": [], "requisitos": "a" * 64, "pasada": 1, "partes": 1,
                        "resultado": "completa", "motivo": "ok", "consumo": None})
        self.assertEqual(self._pendientes(mod), filas)

    def test_saltear_calcula_la_misma_huella(self):
        mod, c0 = self._base()
        c1 = self.commit({"intent/x/avance.md": "1\n", "src/b.py": "b = 2\n", "src/a.py": "a = 2\n"})
        self._aplazar(mod, c0, c1, ["src/a.py", "src/b.py"])
        c2 = self.commit({"intent/x/avance.md": "2\n", "src/b.py": "b = 1\n"})
        self._aplazar(mod, c1, c2, ["src/b.py"])
        quedan = self._pendientes(mod)
        self.assertEqual([f[0] for f in quedan], ["src/a.py"])
        with contextlib.chdir(self.repo):
            mod.anotar({"evento": "permiso", "que": "saltear", "huella": mod.huella(quedan), "critico": None,
                        "referencia": "msg_a"})
        self.assertEqual(self._pendientes(mod), [])


class RegistroIlegible(Base):
    def test_el_mensaje_dice_la_ruta_completa(self):
        mod = cargar()
        self.sembrar({"evento": "modo", "fecha": "2026-12-30T00:00:00+00:00", "modo": "freno",
                      "sueltos": True, "referencia": "msg_modo"})
        with contextlib.chdir(self.repo):
            ruta = mod._carpeta_control() / mod.REGISTRO
            with ruta.open("a") as archivo:
                archivo.write("rota\n")
            for leer in (mod.leer, mod._modo_o_salir):
                with self.subTest(leer.__name__), self.assertRaises(mod.freno.Failed) as cm:
                    leer()
                self.assertIn(str(ruta), str(cm.exception))
            ruta.unlink()
            ruta.mkdir()
            for leer in (mod.leer, mod._leer_con_tolerancia):
                with self.subTest(leer.__name__ + " archivo"), self.assertRaises(mod.freno.Failed) as cm:
                    leer()
                self.assertIn(str(ruta), str(cm.exception))


class LineaInvalidaYCierres(Base):
    def poner_modo(self, modo, sueltos=False):
        with contextlib.chdir(self.repo):
            cargar().anotar({"evento": "modo", "modo": modo, "sueltos": sueltos, "referencia": "msg_1"})

    def motivos(self, anterior="main", nuevo="rama"):
        with contextlib.chdir(self.repo):
            return [f["motivo"] for f in cargar().revisar(anterior, nuevo, puerta=True)]

    def test_sin_modo_legible_pasa_salvo_que_la_linea_rota_pueda_ser_un_modo(self):
        otra = '{"evento": "de_otra_version"}\n'
        for lineas, frena in (([otra], False), (['{"modo": "fre\n'], True), (['{"evento": "modo"}\n'], True),
                              ([otra, '{"modo": \n'], True)):
            with self.subTest(lineas=lineas):
                self.registro.unlink(missing_ok=True)
                self.sembrar(*lineas)
                mod = cargar()
                with contextlib.chdir(self.repo), contextlib.redirect_stderr(io.StringIO()):
                    if frena:
                        with self.assertRaises(mod.freno.Failed):
                            mod.frenar("main", "rama")
                    else:
                        self.assertEqual(mod.frenar("main", "rama"), [])

    def test_intent_creado_y_archivado_en_la_misma_rama_es_un_cierre(self):
        self.poner_modo("freno")
        self.commit({"src/nuevo.py": "x = 1\n", "intent/y/intent.md": intent_md()})
        (self.repo / "intent/archivo").mkdir(parents=True)
        self.git("mv", "intent/y", "intent/archivo/y")
        self.git("commit", "-qm", "archivar y")
        # Con sueltos en falso, un cierre igual frena.
        self.assertEqual(self.motivos(), ["sin_revision"])
        mod = cargar()
        with contextlib.chdir(self.repo):
            fila = ["src/nuevo.py", None, self.oid("rama", "src/nuevo.py")]
            mod.anotar({"evento": "aplazo", "intent": "intent/y", "lista": [fila], "bytes": 1, "por": "cli"})
        self.assertIn("aplazo_pendiente", self.motivos())

    def test_mover_o_corregir_algo_ya_archivado_no_es_un_cierre(self):
        self.poner_modo("freno", sueltos=True)
        self.commit({"intent/archivo/v/intent.md": intent_md()})
        base = self.integrar()
        corregido = self.commit({"src/a.py": "a = 2\n",
                                 "intent/archivo/v/intent.md": intent_md() + "Corregido.\n"})
        self.git("checkout", "-q", "-B", "rama", base)
        self.git("mv", "intent/archivo/v", "intent/archivo/w")
        movido = self.commit({"src/a.py": "a = 3\n"})
        mod = cargar()
        with contextlib.chdir(self.repo):
            for nuevo in (corregido, movido):
                self.assertEqual(mod.alcance(base, nuevo)["intents"], [])

    def test_un_aplazo_solo_lo_cubre_una_completa_de_su_intent(self):
        mod = cargar()
        fila = ["src/a.py", "1" * 40, "2" * 40]
        aplazo = {"evento": "aplazo", "intent": "intent/x", "lista": [fila]}

        def revision(intent, resultado):
            return {"evento": "revision", "intent": intent, "resultado": resultado, "lista": [fila]}

        for posterior in (revision("intent/x", "incompleta"), revision("intent/z", "completa")):
            with self.subTest(posterior=posterior):
                self.assertEqual(mod._aplazos_pendientes("intent/x", [aplazo, posterior]), [fila])
        self.assertEqual(mod._aplazos_pendientes("intent/x", [aplazo, revision("intent/x", "completa")]), [])

    def test_una_entrega_pasa_solo_si_todas_sus_filas_estan_aplazadas(self):
        self.commit({"intent/x/intent.md": intent_md()})
        base = self.integrar()
        self.poner_modo("freno")
        head = self.commit({"src/a.py": "a = 2\n", "src/b.py": "b = 2\n", "intent/x/avance.md": "1\n"})
        fila = ["src/a.py", self.oid(base, "src/a.py"), self.oid(head, "src/a.py")]
        with contextlib.chdir(self.repo):
            cargar().anotar({"evento": "aplazo", "intent": "intent/x", "lista": [fila], "bytes": 1, "por": "cli"})
        self.assertTrue(self.motivos(base, head))


if __name__ == "__main__":
    unittest.main()
