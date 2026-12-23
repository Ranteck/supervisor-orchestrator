import ast
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
NIVEL = TESTS.parent / "skills" / "supervisar" / "scripts" / "nivel"


class NivelTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.repo = base / "repo"
        self.repo.mkdir()
        self._git(self.repo, "init", "-q", "-b", "main")
        self._git(self.repo, "config", "user.name", "Fixture")
        self._git(self.repo, "config", "user.email", "fixture@example.test")
        self._git(self.repo, "commit", "-q", "--allow-empty", "-m", "uno")
        self.wt = base / "wt"
        self._git(self.repo, "worktree", "add", "-q", "-b", "feat/x", str(self.wt))
        self.supervisar_dir = self.repo / ".git" / "supervisar"
        self.home = base / "home"
        self.control = self.home / ".local/state/supervisar-control/repos" / hashlib.sha256(
            os.fsencode((self.repo / ".git").resolve())).hexdigest()
        self.control.mkdir(parents=True)
        self.nivel_file = self.control / "nivel"
        self.historial_file = self.control / "niveles.jsonl"
        self.pausas_file = self.supervisar_dir / "pausas"
        self.terminal_file = self.supervisar_dir / "terminal"

    def _git(self, cwd, *args):
        return subprocess.run(
            ["git", "-C", str(cwd), *args],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def _run(self, *args, cwd=None, handle=None):
        env = {k: v for k, v in os.environ.items() if k != "ORCA_TERMINAL_HANDLE"}
        env["HOME"] = str(self.home)
        if handle is not None:
            env["ORCA_TERMINAL_HANDLE"] = handle
        return subprocess.run(
            [sys.executable, str(NIVEL), *args],
            cwd=cwd or self.repo,
            env=env,
            capture_output=True,
            text=True,
        )

    def _registrar_terminal(self, handle="term_sup"):
        self.supervisar_dir.mkdir(parents=True, exist_ok=True)
        self.terminal_file.write_text(f"{handle}\n", encoding="utf-8")

    @staticmethod
    def _evento(stderr):
        lineas = [line for line in stderr.splitlines() if line.strip()]
        assert len(lineas) == 1, f"se esperaba un solo evento JSON en stderr, llegó: {stderr!r}"
        return json.loads(lineas[0])

    def test_dos_worktrees_leen_igual_y_sin_archivo_rige_foco_con_aviso(self):
        for cwd, args in ((self.repo, ()), (self.wt, ()), (self.repo.parent, ("--proyecto", str(self.wt)))):
            with self.subTest(cwd=str(cwd), args=args):
                proc = self._run(*args, cwd=cwd)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(proc.stdout, "foco\n")
                evento = self._evento(proc.stderr)
                self.assertEqual(evento["event"], "nivel")
                self.assertEqual(evento["level"], "WARNING")
                self.assertEqual(evento["outcome"], "degraded")
                self.assertEqual(evento["code"], "missing_nivel")
                self.assertEqual(evento["nivel"], "foco")
                self.assertFalse(self.nivel_file.exists())
                self.assertFalse(self.historial_file.exists())

    def test_contenido_invalido_o_ilegible_rige_foco_con_aviso_sin_pisar(self):
        self.supervisar_dir.mkdir(parents=True, exist_ok=True)
        for nombre, crudo in (
            ("vacio", b""),
            ("basura", b"basura\n"),
            ("mayusculas", b"FOCO\n"),
            ("dos_lineas", b"foco\notra\n"),
            ("utf8_roto", b"\xff\xfe\n"),
            ("muy_largo", b"foco" + b" " * 100),
        ):
            with self.subTest(caso=nombre):
                self.nivel_file.write_bytes(crudo)
                proc = self._run()
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(proc.stdout, "foco\n")
                evento = self._evento(proc.stderr)
                self.assertEqual(evento["level"], "WARNING")
                self.assertEqual(evento["outcome"], "degraded")
                self.assertEqual(evento["code"], "invalid_nivel")
                self.assertEqual(self.nivel_file.read_bytes(), crudo)

        self.nivel_file.unlink()
        self.nivel_file.mkdir()
        proc_dir = self._run()
        self.assertEqual(proc_dir.returncode, 0, proc_dir.stderr)
        self.assertEqual(proc_dir.stdout, "foco\n")
        evento_dir = self._evento(proc_dir.stderr)
        self.assertEqual(evento_dir["level"], "WARNING")
        self.assertEqual(evento_dir["outcome"], "degraded")
        self.assertEqual(evento_dir["code"], "IsADirectoryError")

    def test_fijar_desde_otra_pestana_o_sin_supervisor_sale_4_sin_escribir(self):
        casos = [
            ("sin_terminal_registrada", False, "term_sup", "missing_supervisor_terminal"),
            ("sin_handle_en_entorno", True, None, "missing_terminal_handle"),
            ("otra_pestana", True, "term_otro", "not_supervisor_tab"),
        ]
        for nombre, registrar, handle, code_esperado in casos:
            with self.subTest(caso=nombre):
                self.terminal_file.unlink(missing_ok=True)
                self.nivel_file.unlink(missing_ok=True)
                self.historial_file.unlink(missing_ok=True)
                if registrar:
                    self._registrar_terminal("term_sup")
                proc = self._run("fijar", "segundo-plano", handle=handle)
                self.assertEqual(proc.returncode, 4, proc.stderr)
                self.assertEqual(proc.stdout, "")
                evento = self._evento(proc.stderr)
                self.assertEqual(evento["outcome"], "rejected")
                self.assertEqual(evento["code"], code_esperado)
                self.assertTrue(evento.get("detail"))
                self.assertFalse(self.nivel_file.exists())
                self.assertFalse(self.historial_file.exists())

    def test_fijar_desde_pestana_supervisor_escribe_y_registra_cada_cambio(self):
        self._registrar_terminal("term_sup")
        res1 = self._run("fijar", "segundo-plano", handle="term_sup")
        self.assertEqual(res1.returncode, 0, res1.stderr)
        self.assertEqual(res1.stdout, "segundo-plano\n")
        ev1 = self._evento(res1.stderr)
        self.assertEqual((ev1["level"], ev1["outcome"]), ("INFO", "success"))
        self.assertEqual(self.nivel_file.read_text(encoding="utf-8"), "segundo-plano\n")

        # Ambos worktrees leen segundo-plano sin aviso.
        for cwd in (self.repo, self.wt):
            res_read = self._run(cwd=cwd)
            self.assertEqual(res_read.returncode, 0, res_read.stderr)
            self.assertEqual(res_read.stdout, "segundo-plano\n")
            ev_read = self._evento(res_read.stderr)
            self.assertEqual((ev_read["level"], ev_read["outcome"]), ("INFO", "success"))

        # Repetir el mismo nivel es idempotente y no duplica el historial.
        res_dup = self._run("fijar", "segundo-plano", cwd=self.wt, handle="term_sup")
        self.assertEqual(res_dup.returncode, 0, res_dup.stderr)
        self.assertEqual(res_dup.stdout, "segundo-plano\n")

        # Volver a foco con --proyecto después del subcomando.
        res2 = self._run("fijar", "foco", "--proyecto", str(self.wt), handle="term_sup")
        self.assertEqual(res2.returncode, 0, res2.stderr)
        self.assertEqual(res2.stdout, "foco\n")
        self.assertEqual(self.nivel_file.read_text(encoding="utf-8"), "foco\n")

        entradas = [json.loads(l) for l in self.historial_file.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(entradas), 2)
        for entrada in entradas:
            self.assertEqual(set(entrada), {"fecha", "anterior", "nuevo", "pestaña"})
            self.assertRegex(entrada["fecha"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$")
            self.assertEqual(entrada["pestaña"], "term_sup")
        self.assertEqual((entradas[0]["anterior"], entradas[0]["nuevo"]), ("foco", "segundo-plano"))
        self.assertEqual((entradas[1]["anterior"], entradas[1]["nuevo"]), ("segundo-plano", "foco"))
        # Sin archivos temporales residuales.
        self.assertEqual([p.name for p in self.supervisar_dir.iterdir() if p.name.startswith(".")], [])

    def test_fijar_foco_desde_ausencia_crea_archivo_y_registra(self):
        self._registrar_terminal("term_sup")
        res = self._run("fijar", "foco", handle="term_sup")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self.nivel_file.read_text(encoding="utf-8"), "foco\n")
        entradas = [json.loads(l) for l in self.historial_file.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(entradas), 1)
        self.assertEqual((entradas[0]["anterior"], entradas[0]["nuevo"]), ("foco", "foco"))

    def test_fijar_si_falla_historial_no_cambia_nivel_y_reintento_registra(self):
        self._registrar_terminal("term_sup")
        self.historial_file.mkdir()

        res_fallo = self._run("fijar", "segundo-plano", handle="term_sup")
        self.assertEqual(res_fallo.returncode, 1, res_fallo.stderr)
        self.assertEqual(self._evento(res_fallo.stderr)["outcome"], "error")
        self.assertFalse(self.nivel_file.exists())
        self.assertEqual(self._run().stdout, "foco\n")

        self.historial_file.rmdir()
        res_reintento = self._run("fijar", "segundo-plano", handle="term_sup")
        self.assertEqual(res_reintento.returncode, 0, res_reintento.stderr)
        self.assertEqual(res_reintento.stdout, "segundo-plano\n")
        self.assertEqual(self.nivel_file.read_text(encoding="utf-8"), "segundo-plano\n")
        entradas = [json.loads(l) for l in self.historial_file.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(len(entradas), 1)
        self.assertEqual(
            (entradas[0]["anterior"], entradas[0]["nuevo"], entradas[0]["pestaña"]),
            ("foco", "segundo-plano", "term_sup"),
        )

    def test_pausar_y_reanudar_en_pausas_compartido_entre_worktrees(self):
        res1 = self._run("pausar", "export", cwd=self.wt)
        self.assertEqual(res1.returncode, 0, res1.stderr)
        self.assertEqual(self._evento(res1.stderr)["outcome"], "success")
        self.assertEqual(self.pausas_file.read_text(encoding="utf-8").splitlines(), ["export"])

        res2 = self._run("--proyecto", str(self.repo), "pausar", "legacy")
        self.assertEqual(res2.returncode, 0, res2.stderr)
        # Repetir pausar no duplica.
        res2_dup = self._run("pausar", "export", cwd=self.repo)
        self.assertEqual(res2_dup.returncode, 0, res2_dup.stderr)
        self.assertEqual(self.pausas_file.read_text(encoding="utf-8").splitlines(), ["export", "legacy"])

        res3 = self._run("reanudar", "export", cwd=self.repo)
        self.assertEqual(res3.returncode, 0, res3.stderr)
        self.assertEqual(self.pausas_file.read_text(encoding="utf-8").splitlines(), ["legacy"])

        res4 = self._run("reanudar", "legacy", cwd=self.wt)
        self.assertEqual(res4.returncode, 0, res4.stderr)
        self.assertEqual(self.pausas_file.read_text(encoding="utf-8"), "")

        # Reanudar algo no pausado es idempotente y sale 0.
        res5 = self._run("reanudar", "inexistente")
        self.assertEqual(res5.returncode, 0, res5.stderr)

    def test_pausar_con_slug_invalido_sale_1_sin_escribir(self):
        for slug in ("", "   ", "a b", "../escape", "a\nb", "/leading", "trailing/"):
            with self.subTest(slug=slug):
                proc = self._run("pausar", slug)
                self.assertEqual(proc.returncode, 1)
                evento = self._evento(proc.stderr)
                self.assertEqual(evento["outcome"], "error")
                self.assertEqual(evento["code"], "invalid_slug")
                self.assertFalse(self.pausas_file.exists())

    def test_pausas_corrupto_no_se_sobrescribe_en_pausar(self):
        self.supervisar_dir.mkdir(parents=True, exist_ok=True)
        crudo = b"\xff\xfe\n"
        self.pausas_file.write_bytes(crudo)
        proc = self._run("pausar", "export")
        self.assertEqual(proc.returncode, 1)
        self.assertEqual(self._evento(proc.stderr)["outcome"], "error")
        self.assertEqual(self.pausas_file.read_bytes(), crudo)

    def test_carpeta_no_git_sale_1(self):
        with tempfile.TemporaryDirectory() as fuera:
            proc = self._run("--proyecto", fuera)
            self.assertEqual(proc.returncode, 1)
            evento = self._evento(proc.stderr)
            self.assertEqual(evento["outcome"], "error")
            self.assertEqual(evento["code"], "not_a_git_repo")

    def test_fijar_concurrente_no_pierde_lineas_ni_rompe_archivo(self):
        self._registrar_terminal("term_sup")
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(
                lambda n: self._run("fijar", n, handle="term_sup"),
                ["segundo-plano", "foco"],
            ))
        self.assertEqual([r.returncode for r in results], [0, 0])
        self.assertIn(self.nivel_file.read_text(encoding="utf-8").strip(), ("foco", "segundo-plano"))
        entradas = [json.loads(l) for l in self.historial_file.read_text(encoding="utf-8").splitlines()]
        self.assertGreaterEqual(len(entradas), 1)
        self.assertEqual(entradas[-1]["nuevo"], self.nivel_file.read_text(encoding="utf-8").strip())

    def test_en_segundo_plano_el_evento_lleva_la_ruta_a_leer_y_en_foco_no(self):
        self._registrar_terminal("term_sup")
        ruta = NIVEL.resolve().parents[1] / "assets" / "segundo-plano.md"
        self.assertTrue(ruta.is_file())
        for nombre, args in (("fijar", ("fijar", "segundo-plano")), ("leer", ())):
            with self.subTest(caso=nombre):
                proc = self._run(*args, handle="term_sup")
                self.assertEqual(proc.stdout, "segundo-plano\n")
                self.assertEqual(self._evento(proc.stderr)["detail"], str(ruta))
        for nombre, args in (("fijar", ("fijar", "foco")), ("leer", ())):
            with self.subTest(caso=f"{nombre}-foco"):
                proc = self._run(*args, handle="term_sup")
                self.assertEqual(proc.stdout, "foco\n")
                self.assertNotIn("segundo-plano.md", proc.stderr)

    def test_docstring_documenta_formatos_de_estado(self):
        tree = ast.parse(NIVEL.read_text(encoding="utf-8"))
        doc = ast.get_docstring(tree) or ""
        for nombre in ("nivel", "niveles.jsonl", "pausas", "anterior", "nuevo", "pestaña"):
            self.assertIn(nombre, doc)


if __name__ == "__main__":
    unittest.main()
