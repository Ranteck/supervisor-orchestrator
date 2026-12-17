import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
HALLAZGO = TESTS.parent / "skills" / "supervisar" / "scripts" / "hallazgo"


class HallazgoTests(unittest.TestCase):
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
        self.base_sha = self._git(self.repo, "rev-parse", "HEAD")
        self._git(self.repo, "commit", "-q", "--allow-empty", "-m", "dos")
        self.head_sha = self._git(self.repo, "rev-parse", "HEAD")
        self.wt = base / "wt"
        self._git(self.repo, "worktree", "add", "-q", "-b", "feat/x", str(self.wt))
        self.registro = self.repo / ".git" / "supervisar" / "hallazgos.jsonl"

    def _git(self, cwd, *args):
        return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()

    def _run(self, args, stdin="", cwd=None, handle="term_abc", popen=False):
        env = {k: v for k, v in os.environ.items() if k != "ORCA_TERMINAL_HANDLE"}
        if handle:
            env["ORCA_TERMINAL_HANDLE"] = handle
        kw = dict(input=stdin, capture_output=True, text=True, cwd=cwd or self.repo, env=env)
        return subprocess.run([sys.executable, str(HALLAZGO), *args], **kw)

    def _revision_args(self, *extra):
        return ["revision", "--run", "run_abc", "--paso", "concilio", "--sobre", "cierre",
                "--rango", f"{self.base_sha}..HEAD",
                "--revisor", "tests=agente:a0e3", "--revisor", "codex=dispatch:ctx_9,modelo=gpt,effort=high", *extra]

    def _eventos(self):
        return [json.loads(l) for l in self.registro.read_text().splitlines()]

    def test_revision_con_hallazgos_guarda_esquema_exacto(self):
        stdin = ("importante | aplicado | tests,codex | src/x.ts:20 | cerrar el aviso | borra el borrador\n"
                 "menor | descartado | codex | README.md:12 | nombre confuso\n")
        proc = self._run(self._revision_args(), stdin)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        ids = proc.stdout.split()
        self.assertEqual([i[:2] for i in ids], ["r_", "h_", "h_"])
        rev, h1, h2 = self._eventos()
        self.assertEqual(set(rev), {"tipo", "id", "fecha", "run", "paso", "sobre", "base", "commit", "autor", "revisores"})
        self.assertEqual((rev["id"], rev["base"], rev["commit"], rev["autor"]), (ids[0], self.base_sha, self.head_sha, "term_abc"))
        self.assertEqual(rev["revisores"], [
            {"nombre": "tests", "clave": "agente:a0e3", "modelo": None, "effort": None},
            {"nombre": "codex", "clave": "dispatch:ctx_9", "modelo": "gpt", "effort": "high"}])
        self.assertEqual(h1, {"tipo": "hallazgo", "id": ids[1], "revision": ids[0], "encontrado_por": ["tests", "codex"],
                              "severidad": "importante", "desenlace": "aplicado", "ubicacion": "src/x.ts:20",
                              "titulo": "cerrar el aviso | borra el borrador"})
        self.assertEqual(h2["encontrado_por"], ["codex"])

    def test_revision_sin_hallazgos_se_registra(self):
        proc = self._run(self._revision_args())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual([e["tipo"] for e in self._eventos()], ["revision"])
        self.assertEqual(len(proc.stdout.split()), 1)

    def test_linea_invalida_rechaza_todo(self):
        casos = {
            "severidad": "grave | aplicado | tests | a:1 | t",
            "revisores": "menor | aplicado | fantasma | a:1 | t",
            "columnas": "menor | aplicado | tests",
        }
        for campo, mala in casos.items():
            with self.subTest(campo):
                proc = self._run(self._revision_args(), "menor | aplicado | tests | a:1 | bien\n" + mala + "\n")
                self.assertEqual(proc.returncode, 1)
                self.assertIn("línea 2", proc.stderr)
                self.assertIn(campo, proc.stderr)
                self.assertNotIn(mala, proc.stderr)
                self.assertFalse(self.registro.exists())

    def test_clave_con_prefijo_invalido(self):
        args = self._revision_args()
        args[args.index("tests=agente:a0e3")] = "tests=otro:a0e3"
        proc = self._run(args)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("invalid_key", proc.stderr)
        self.assertFalse(self.registro.exists())

    def test_base_o_commit_que_no_resuelven(self):
        for rango in ("nada..HEAD", f"{self.base_sha}..nada"):
            with self.subTest(rango):
                args = self._revision_args()
                args[args.index(f"{self.base_sha}..HEAD")] = rango
                proc = self._run(args)
                self.assertEqual(proc.returncode, 1)
                self.assertIn("unresolved_ref", proc.stderr)
                self.assertFalse(self.registro.exists())

    def test_sin_handle_falla(self):
        proc = self._run(self._revision_args(), handle=None)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("missing_author", proc.stderr)
        self.assertFalse(self.registro.exists())

    def test_cambio_y_escape_desde_otro_worktree_van_al_mismo_archivo(self):
        r = self._run(self._revision_args(), "menor | riesgo | tests | a:1 | t\n").stdout.split()
        c = self._run(["cambio", "--id", r[1], "--desenlace", "aplicado", "--tambien", f"{r[0]}/codex"], cwd=self.wt)
        e = self._run(["escape", "--de", r[0], "--donde", "otro-intent", "--hallazgo", r[1], "bug", "en", "X"], cwd=self.wt)
        self.assertEqual((c.returncode, e.returncode), (0, 0), c.stderr + e.stderr)
        self.assertFalse((self.wt / ".git").is_dir())
        _, _, cambio, escape = self._eventos()
        self.assertEqual(cambio, {"tipo": "cambio", "id": c.stdout.strip(), "fecha": cambio["fecha"], "autor": "term_abc",
                                  "hallazgo": r[1], "desenlace": "aplicado", "tambien": [f"{r[0]}/codex"]})
        self.assertEqual(escape, {"tipo": "escape", "id": e.stdout.strip(), "fecha": escape["fecha"], "autor": "term_abc",
                                  "de": r[0], "run": None, "paso": None, "donde": "otro-intent", "hallazgo": r[1],
                                  "titulo": "bug en X"})
        e2 = self._run(["escape", "--run", "run_abc", "--paso", "revision", "--donde", "manual", "t"])
        self.assertEqual(e2.returncode, 0, e2.stderr)
        self.assertEqual(self._eventos()[-1]["paso"], "revision")

    def test_cambio_con_tambien_desconocido_rechaza_todo(self):
        r = self._run(self._revision_args(), "menor | riesgo | tests | a:1 | t\n").stdout.split()
        antes = self.registro.read_text()
        for ref in (f"r_{'0' * 12}/codex", f"{r[0]}/fantasma"):
            with self.subTest(ref):
                proc = self._run(["cambio", "--id", r[1], "--desenlace", "aplicado", "--tambien", ref])
                self.assertEqual(proc.returncode, 1)
                self.assertIn("unknown_tambien", proc.stderr)
                self.assertEqual(self.registro.read_text(), antes)

    def test_dos_procesos_simultaneos_dejan_lineas_enteras(self):
        stdin = "".join(f"menor | riesgo | tests | a:{i} | titulo largo {'x' * 2000}\n" for i in range(20))
        env = {**os.environ, "ORCA_TERMINAL_HANDLE": "term_abc"}
        procs = [subprocess.Popen([sys.executable, str(HALLAZGO), *self._revision_args()], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, cwd=self.repo, env=env)
                 for _ in range(2)]
        for p in procs:
            p.communicate(stdin)
            self.assertEqual(p.returncode, 0)
        eventos = self._eventos()
        self.assertEqual(len(eventos), 42)
        self.assertEqual([e["tipo"] for e in eventos].count("revision"), 2)


if __name__ == "__main__":
    unittest.main()
