import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime

ROOT = Path(__file__).resolve().parents[2]
GRAFOS = ROOT / "supervisar/skills/supervisar/scripts/grafos"
PLUGIN = ROOT / ".claude-plugin/plugin.json"


class GrafosTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.main = self.root / "principal"
        self.tree = self.root / "rama"
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.calls = self.root / "calls"
        self.env = dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}",
                        CODEGRAPH_TELEMETRY="0", CLAUDE_PLUGIN_ROOT=str(ROOT),
                        GRAFOS_CALLS=str(self.calls))
        home = self.root / "home"
        home.mkdir()
        for key in ("HOME", "XDG_CONFIG_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME",
                    "CLAUDE_CONFIG_DIR"):
            self.env[key] = str(home)
        self.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null")
        self.main.mkdir()
        self.git(self.main, "init", "-q")
        (self.main / "base.py").write_text("def baseline():\n    return 1\n")
        (self.main / "notes.md").write_text("# Original Heading\n\noriginal\n")
        self.git(self.main, "add", ".")
        self.git(self.main, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "base")
        self.git(self.main, "worktree", "add", "-qb", "branch", str(self.tree))

    def run_command(self, folder, *args, **kwargs):
        return subprocess.run(args, cwd=folder, env=self.env, text=True,
                              capture_output=True, check=True, timeout=30, **kwargs)

    def git(self, folder, *args):
        return self.run_command(folder, "git", *args).stdout

    def fake_indices(self):
        graph = self.main / "graphify-out"
        graph.mkdir()
        (graph / "graph.json").write_text("{}")
        (graph / ".graphify_root").write_text(str(self.main))
        (graph / "2026-12-18").mkdir()
        (graph / "cache").mkdir()
        (graph / "cache" / "preservado").write_text("cache")
        (self.main / ".codegraph").mkdir()

    def fake(self, name, extra=""):
        target = self.bin / name
        target.write_text(f"#!{sys.executable}\n"
                          "import os, sys, pathlib, time, subprocess\n"
                          "with open(os.environ['GRAFOS_CALLS'], 'a') as f:\n"
                          f"    f.write({name!r} + ' ' + ' '.join(sys.argv[1:]) + '\\n')\n"
                          + extra)
        target.chmod(0o755)
        return target

    def fake_commands(self):
        self.fake("graphify", "assert pathlib.Path('graphify-out/graph.json').is_file()\n")
        self.fake("codegraph", "pathlib.Path('.codegraph').mkdir(exist_ok=True)\n"
                  "pathlib.Path('.codegraph/.gitignore').write_text('*\\n')\n"
                  "pathlib.Path('.codegraph/codegraph.db').touch()\n")

    def call(self, folder=None, short_timeout=False, argument=None):
        self.assertTrue(GRAFOS.is_file(), "falta el comando grafos")
        cmd = [str(GRAFOS)]
        if short_timeout:
            cmd = [sys.executable, "-c",
                   "import runpy; m=runpy.run_path(" + repr(str(GRAFOS)) +
                   "); assert m['TIMEOUT'] == 120; "
                   "m['main'].__globals__['TIMEOUT']=0.25; m['main']()"]
        if argument is not None:
            cmd.append(str(argument))
        result = self.run_command(folder or self.tree, *cmd)
        self.assertEqual(result.stdout, "")
        events = result.stderr.splitlines()
        self.assertEqual(len(events), 1, result.stderr)
        event = self.event = json.loads(events[0])
        self.assertIn("outcome", event)
        return event["code"]

    def assert_calls(self, *expected):
        self.assertCountEqual(self.calls.read_text().splitlines(), expected)

    def test_worktree_nuevo_queda_con_los_dos(self):
        self.fake_indices()
        self.fake_commands()
        self.assertEqual(self.call(self.root, argument=self.tree), "creado")
        graph = self.tree / "graphify-out"
        self.assertTrue((graph / "graph.json").is_file())
        self.assertTrue((graph / "cache/preservado").is_file())
        self.assertFalse((graph / ".graphify_root").exists())
        self.assertFalse((graph / "2026-12-18").exists())
        self.assertTrue((self.tree / ".codegraph").is_dir())
        self.assert_calls("graphify update .", "codegraph init -y --local-only")

    def test_encuentra_codigo_solo_de_la_rama(self):
        self.run_command(self.main, "codegraph", "init", "-y", "--local-only")
        (self.tree / "branch.py").write_text("def branch_exclusive_symbol():\n    return 2\n")
        self.git(self.tree, "add", "branch.py")
        self.git(self.tree, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "branch symbol")
        self.assertEqual(self.call(), "creado")
        result = self.run_command(self.tree, "codegraph", "query", "branch_exclusive_symbol")
        self.assertIn("branch.py", result.stdout)
        result = self.run_command(self.main, "codegraph", "query", "branch_exclusive_symbol")
        self.assertNotIn("branch.py", result.stdout)

    def test_segunda_vez_solo_actualiza(self):
        self.fake_indices()
        self.fake_commands()
        self.assertEqual(self.call(), "creado")
        (self.tree / "graphify-out/graph.json").write_text("rama")
        self.assertEqual(self.call(), "al_dia")
        self.assertEqual((self.tree / "graphify-out/graph.json").read_text(), "rama")
        self.assert_calls("graphify update .", "codegraph init -y --local-only",
                          "graphify update .", "codegraph sync")

    def test_si_graphify_falla_no_queda_el_indice_copiado(self):
        self.fake_indices()
        self.fake_commands()
        graph = self.tree / "graphify-out/graph.json"
        # Sin otro PATH: si el intérprete falta, el sistema seguiría hasta el graphify real.
        (self.bin / "git").symlink_to(shutil.which("git"))
        (self.bin / "python3").symlink_to(sys.executable)
        self.env["PATH"] = str(self.bin)
        # Sale con error, o el sistema no puede lanzarlo.
        for name, roto in (("exit", "sys.exit(1)\n"), ("no ejecutable", None)):
            with self.subTest(name):
                target = self.fake("graphify", roto or "")
                if roto is None:
                    target.write_text("#!/no/existe\n")
                self.assertEqual(self.call(), "fallo")
                self.assertFalse(graph.exists())

    def test_si_graphify_falla_un_indice_previo_se_conserva(self):
        self.fake_indices()
        self.fake_commands()
        self.assertEqual(self.call(), "creado")
        graph = self.tree / "graphify-out/graph.json"
        graph.write_text("rama")
        self.fake("graphify", "sys.exit(1)\n")
        self.assertEqual(self.call(), "fallo")
        self.assertEqual(graph.read_text(), "rama")

    def test_sin_indices_en_la_principal_no_crea(self):
        self.fake_commands()
        self.assertEqual(self.call(), "sin_indice")
        self.assertFalse((self.tree / "graphify-out").exists())
        self.assertFalse((self.tree / ".codegraph").exists())
        self.assertFalse(self.calls.exists())

    def test_en_la_principal_no_hace_nada(self):
        self.fake_indices()
        self.fake_commands()
        self.assertEqual(self.call(self.main), "es_principal")
        self.assertFalse(self.calls.exists())
        self.assertTrue((self.main / "graphify-out/.graphify_root").exists())

    def test_comando_ausente_o_colgado_sale_0(self):
        self.fake_indices()
        self.fake_commands()
        (self.bin / "graphify").unlink()
        (self.bin / "git").symlink_to(shutil.which("git"))
        (self.bin / "python3").symlink_to(sys.executable)
        self.env["PATH"] = str(self.bin)
        self.assertEqual(self.call(), "falta_comando")
        self.fake("graphify", "time.sleep(60)\n")
        self.assertEqual(self.call(short_timeout=True), "fallo")

    def test_dos_a_la_vez_un_solo_armado(self):
        self.fake_indices()
        self.fake_commands()
        self.fake("codegraph", "time.sleep(0.3)\n"
                  "pathlib.Path('.codegraph').mkdir(exist_ok=True)\n"
                  "pathlib.Path('.codegraph/codegraph.db').touch()\n")
        self.assertTrue(GRAFOS.is_file(), "falta el comando grafos")
        p = subprocess.Popen([str(GRAFOS)], cwd=self.tree, env=self.env,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            code = self.call()
            _, stderr = p.communicate(timeout=10)
            self.assertEqual(p.returncode, 0, stderr)
            self.assertCountEqual([code, json.loads(stderr)["code"]], ["creado", "al_dia"])
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
        calls = self.calls.read_text().splitlines()
        self.assertEqual(calls.count("codegraph init -y --local-only"), 1)
        self.assertIn("graphify update .", calls)

    def test_git_status_queda_limpio(self):
        self.fake_indices()
        self.fake_commands()
        self.assertEqual(self.call(), "creado")
        self.assertEqual(self.git(self.tree, "status", "--porcelain"), "")
        self.assertEqual(self.git(self.tree, "check-ignore", "graphify-out/graph.json"),
                         "graphify-out/graph.json\n")

    def test_indice_versionado_no_se_toca(self):
        self.fake_indices()
        self.fake_commands()
        graph = self.tree / "graphify-out"
        graph.mkdir()
        (graph / "graph.json").write_text("versionado")
        self.git(self.tree, "add", "graphify-out/graph.json")
        self.git(self.tree, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "index")
        # Solo graphify; CodeGraph se comprueba de forma independiente.
        (self.main / ".codegraph").rmdir()
        self.assertEqual(self.call(), "versionado")
        self.assertEqual((graph / "graph.json").read_text(), "versionado")
        self.assertFalse(self.calls.exists())
        self.assertEqual(self.git(self.tree, "status", "--porcelain"), "")

    def test_documento_nuevo_cambiado_y_borrado(self):
        (self.main / "deleted.md").write_text("# Removed Heading\n\nremove me\n")
        self.git(self.main, "add", "deleted.md")
        self.git(self.main, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                 "commit", "-qm", "add doc")
        self.run_command(self.main, "graphify", "update", ".")
        self.assertIn("remove me", self.run_command(
            self.main, "graphify", "section", "Removed Heading").stdout)
        self.assertIn("original", self.run_command(
            self.main, "graphify", "section", "Original Heading").stdout)
        (self.tree / "notes.md").write_text("# Changed Heading\n\nchanged\n")
        (self.tree / "new.md").write_text("# New Heading\n\nnew text\n")
        self.assertEqual(self.call(), "creado")
        for heading, content in [("Changed Heading", "changed"), ("New Heading", "new text")]:
            self.assertIn(content, self.run_command(self.tree, "graphify", "section", heading).stdout)
        graph = json.loads((self.tree / "graphify-out/graph.json").read_text())
        labels = [node["label"] for node in graph["nodes"]]
        self.assertNotIn("Removed Heading", labels)
        self.assertNotIn("Original Heading", labels)
        (self.tree / "new.md").unlink()
        self.assertEqual(self.call(), "al_dia")
        graph = json.loads((self.tree / "graphify-out/graph.json").read_text())
        self.assertNotIn("New Heading", [node["label"] for node in graph["nodes"]])

    def test_el_hook_no_demora_con_un_comando_colgado(self):
        self.fake_indices()
        self.fake_commands()
        self.fake("graphify", "pathlib.Path(os.environ['GRAFOS_CALLS'] + '.pid').write_text(str(os.getpid()))\n"
                  "time.sleep(60)\n")
        entries = json.loads(PLUGIN.read_text())["hooks"]["SessionStart"]
        hooks = [hook for entry in entries if entry["matcher"] == "startup|resume"
                 for hook in entry["hooks"] if "grafos" in hook["command"]]
        self.assertEqual(len(hooks), 1, "falta el hook de grafos")
        # La compuerta retiene a grafos hasta que el hook vuelva: si el hook lo
        # esperara, no volvería, sin depender de cuánto tarde la máquina.
        gate = self.root / "compuerta"
        # Acortamos el plazo sin cambiar el comando del hook ni su aislamiento. También
        # limita a git, así que no puede ser tan corto que una máquina cargada lo agote.
        wrapper = self.bin / "python3"
        wrapper.write_text(f"#!{sys.executable}\n"
                           "import os, pathlib, runpy, sys, time\n"
                           # Dentro de aislado git también es un script de python3.
                           "if not sys.argv[1].endswith('/grafos'):\n"
                           "    os.execv(sys.executable, [sys.executable, *sys.argv[1:]])\n"
                           "end = time.monotonic() + 60\n"
                           f"while not pathlib.Path({str(gate)!r}).exists():\n"
                           "    assert time.monotonic() < end\n"
                           "    time.sleep(0.02)\n"
                           "m=runpy.run_path(sys.argv[1]); sys.argv=sys.argv[1:]\n"
                           "assert m['TIMEOUT']==120\n"
                           "m['main'].__globals__['TIMEOUT']=10; m['main']()\n")
        wrapper.chmod(0o755)
        self.run_command(self.tree, "sh", "-c", hooks[0]["command"])
        gate.touch()
        pidfile = Path(str(self.calls) + ".pid")
        deadline = time.monotonic() + 60
        while not (pidfile.exists() and pidfile.read_text()) and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertTrue(pidfile.exists(), "el hook no inició graphify")
        pid = int(pidfile.read_text())
        while Path(f"/proc/{pid}").exists() and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertFalse(Path(f"/proc/{pid}").exists(), "graphify quedó colgado")
        # grafos sigue después de matar a graphify: hay que dejarlo terminar antes
        # de que la limpieza borre su carpeta.
        log = Path(self.env["HOME"]) / ".local/state/supervisar/grafos.log"
        while not log.read_text().endswith("\n") and time.monotonic() < deadline:
            time.sleep(0.05)

    def hook(self):
        entries = json.loads(PLUGIN.read_text())["hooks"]["SessionStart"]
        return next(hook["command"] for entry in entries if entry["matcher"] == "startup|resume"
                    for hook in entry["hooks"] if "grafos" in hook["command"])

    def test_hook_deja_el_evento_en_el_log(self):
        self.fake_indices()
        self.fake_commands()
        log = Path(self.env["HOME"]) / ".local/state/supervisar/grafos.log"
        self.run_command(self.tree, "sh", "-c", self.hook())
        deadline = time.monotonic() + 10
        while not (log.is_file() and log.read_text().endswith("\n")) and time.monotonic() < deadline:
            time.sleep(0.05)
        event = json.loads(log.read_text().splitlines()[0])
        self.assertEqual((event["code"], event["carpeta"]), ("creado", str(self.tree.resolve())))
        self.assertIsNotNone(datetime.fromisoformat(event["ts"]).utcoffset())

    def test_hook_sale_bien_si_no_puede_escribir_el_log(self):
        (Path(self.env["HOME"]) / ".local").write_text("archivo, no carpeta")
        result = self.run_command(self.tree, "sh", "-c", self.hook())
        self.assertEqual((result.stdout, result.stderr), ("", ""))

    def test_completa_graphify_out_sin_graph_json(self):
        self.fake_indices()
        self.fake_commands()
        (self.main / "graphify-out/GRAPH_REPORT.md").write_text("reporte")
        graph = self.tree / "graphify-out"
        (graph / "cache").mkdir(parents=True)
        (graph / "cache/propio").write_text("mio")
        (graph / "manifest.json").write_text("de otra generación")
        self.assertEqual(self.call(), "creado")
        self.assertFalse((graph / "manifest.json").exists())
        self.assertEqual((graph / "graph.json").read_text(), "{}")
        self.assertEqual((graph / "cache/propio").read_text(), "mio")
        self.assertEqual((graph / "GRAPH_REPORT.md").read_text(), "reporte")
        self.assertFalse((graph / ".graphify_root").exists())
        self.assertFalse((self.tree / ".grafos-copy").exists())

    def test_graph_json_se_publica_ultimo_con_rename(self):
        self.fake_indices()
        self.fake_commands()
        (self.main / "graphify-out/GRAPH_REPORT.md").write_text("reporte")
        (self.tree / "graphify-out").mkdir()
        order = self.root / "orden"
        program = """
import pathlib, runpy
m = runpy.run_path(%r)
original = pathlib.Path.rename
def spy(self, target):
    with open(%r, 'a') as f:
        f.write(self.name + '\\n')
    return original(self, target)
pathlib.Path.rename = spy
m['main']()
        """ % (str(GRAFOS), str(order))
        self.run_command(self.tree, sys.executable, '-c', program)
        self.assertEqual(order.read_text().splitlines()[-1], "graph.json")
        self.assertIn("GRAPH_REPORT.md", order.read_text())

    def test_graphify_que_sale_1_degrada_con_exit_no_cero(self):
        self.fake_indices()
        self.fake_commands()
        self.fake("graphify", "sys.exit(1)\n")
        self.assertEqual(self.call(), "fallo")
        self.assertEqual(self.event["outcome"], "degradado")
        self.assertEqual(self.event["graphify"], {"code": "fallo", "motivo": "exit_no_cero"})

    def test_temporal_ajeno_sin_marcador_no_se_borra(self):
        self.fake_indices()
        self.fake_commands()
        stage = self.tree / ".grafos-copy"
        stage.mkdir()
        (stage / "ajeno").write_text("no es mio")
        self.assertEqual(self.call(), "fallo")
        self.assertEqual(self.event["graphify"], {"code": "fallo", "motivo": "temporal_ocupado"})
        self.assertEqual((stage / "ajeno").read_text(), "no es mio")

    def test_error_de_sistema_deja_tipo_y_errno_sin_mensaje(self):
        self.fake_indices()
        self.fake_commands()
        (self.tree / "graphify-out").write_text("archivo, no carpeta")
        self.assertEqual(self.call(), "fallo")
        self.assertEqual(self.event["graphify"], {
            "code": "fallo", "motivo": "operacion",
            "tipo": "NotADirectoryError", "errno": 20})

    def test_reintento_init_codegraph_interrumpido(self):
        self.fake_indices()
        self.fake_commands()
        real = shutil.which('codegraph', path=os.environ['PATH'])
        if not real:
            self.skipTest('CodeGraph real requerido')
        (self.main / '.codegraph').rmdir()
        self.run_command(self.main, real, 'init', '-y', '--local-only')
        # Reproduce la ventana entre crear el directorio y crear su base de datos.
        self.fake('codegraph', "pathlib.Path('.codegraph').mkdir()\n"
                     "pathlib.Path('.codegraph/.gitignore').write_text('*\\n')\n"
                     "time.sleep(60)\n")
        self.assertEqual(self.call(short_timeout=True), 'fallo')
        (self.bin / 'codegraph').unlink()
        # La siguiente ejecución usa el CodeGraph real, no un sync simulado.
        self.assertIn(self.call(), ('creado', 'al_dia'))
        self.assertTrue((self.tree / '.codegraph/codegraph.db').is_file())

    def test_copia_interrumpida_no_ensucia_git(self):
        self.fake_indices()
        self.fake_commands()
        # Inyecta un corte en el momento exacto en que copytree ya escribió un archivo.
        program = """
import os, pathlib, runpy, shutil, signal, subprocess
m = runpy.run_path(%r)
def interrupted(source, target, *args, **kwargs):
    target.mkdir()
    (target / 'graph.json').write_text('parcial')
    status = subprocess.check_output(['git', 'status', '--porcelain'], text=True)
    pathlib.Path(os.environ['GRAFOS_CALLS']).write_text(status)
    pathlib.Path(os.environ['GRAFOS_CALLS'] + '.stage').write_text(str(target.parent))
    os.kill(os.getpid(), signal.SIGKILL)
shutil.copytree = interrupted
m['main']()
    """ % str(GRAFOS)
        result = subprocess.run([sys.executable, '-c', program], cwd=self.tree,
                                env=self.env, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, -9)
        during = self.calls.read_text()
        self.assertFalse((self.tree / 'graphify-out').exists())
        self.assertEqual(self.call(), 'creado')
        after = self.git(self.tree, 'status', '--porcelain')
        self.assertEqual((during, after), ('', ''))
        stage = Path(str(self.calls) + '.stage').read_text()
        self.assertFalse(Path(stage).exists())

    def test_copia_mientras_principal_reescribe_indice(self):
        self.fake_indices()
        self.fake_commands()
        (self.bin / 'graphify').unlink()
        if not shutil.which('graphify'):
            self.skipTest('Graphify real requerido')
        shutil.rmtree(self.main / 'graphify-out')
        self.run_command(self.main, 'graphify', 'update', '.')
        self.assertIn('original', self.run_command(
            self.main, 'graphify', 'section', 'Original Heading').stdout)
        for tree in (self.main, self.tree):
            (tree / 'notes.md').write_text('# New Heading\n\nnew content\n')
        # Copia graph.json de una generación y el manifest de la siguiente,
        # como puede suceder si update corre concurrentemente en la principal.
        program = """
import pathlib, runpy, shutil, subprocess
m = runpy.run_path(%r)
original = shutil.copytree
def race(source, target, *args, **kwargs):
    if pathlib.Path(source).name != 'graphify-out':
        return original(source, target, *args, **kwargs)
    old = (source / 'graph.json').read_bytes()
    subprocess.run(['graphify', 'update', '.'], cwd=source.parent, check=True, capture_output=True)
    result = original(source, target, *args, **kwargs)
    (target / 'graph.json').write_bytes(old)
    return result
shutil.copytree = race
m['main']()
    """ % str(GRAFOS)
        self.run_command(self.tree, sys.executable, '-c', program)
        self.assertIn('new content', self.run_command(
            self.main, 'graphify', 'section', 'New Heading').stdout)
        self.call()
        graph = json.loads((self.tree / 'graphify-out/graph.json').read_text())
        self.assertIn('New Heading', [node['label'] for node in graph['nodes']])
