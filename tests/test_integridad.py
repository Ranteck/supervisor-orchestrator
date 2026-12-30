"""Pruebas de la puerta y registro de revisión de integridad (Decisiones 2 y 3)."""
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
        self.assertEqual(mod.TOPE_BYTES, 400_000)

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


if __name__ == "__main__":
    unittest.main()
