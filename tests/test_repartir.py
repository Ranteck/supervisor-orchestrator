"""Tests de `repartir`: elegir, lanzar y registrar, con Orca y ejecutores falsos."""

from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SUPERVISAR = Path(__file__).resolve().parents[1]
SCRIPTS = SUPERVISAR / "skills" / "supervisar" / "scripts"
REPARTIR = SUPERVISAR / "skills" / "repartir" / "scripts" / "repartir"
PANTALLAS = Path(__file__).resolve().parent / "pantallas"

sys.dont_write_bytecode = True
sys.path.insert(0, str(SCRIPTS))
import control  # noqa: E402

FAKE_ORCA = '''#!/usr/bin/env python3
import json, os, sys, time
from pathlib import Path
base = Path(os.environ["FAKE_ORCA_DIR"])
cfg = json.loads((base / "cfg.json").read_text())
args = sys.argv[1:]
call = {"args": args}
if "--spec-file" in args:
    call["spec"] = Path(args[args.index("--spec-file") + 1]).read_text()
with open(base / "calls", "a") as f:
    f.write(json.dumps(call) + "\\n")
def out(data, rc=0):
    print(data if isinstance(data, str) else json.dumps(data))
    sys.exit(rc)
cmd = " ".join(args[:2])
if cmd == "terminal create":
    with open(base / "calls") as f:
        n = sum('"create"' in line for line in f)
    out({"ok": True, "result": {"terminal": {"handle": f"term_{n}"}}})
if cmd == "terminal wait":
    time.sleep(cfg.get("sleep", 0))
    out({"ok": not cfg.get("wait_fail"), "result": {}})
if cmd == "terminal read":
    out(cfg["screen"])
if cmd == "orchestration run-current":
    out({"ok": True, "result": {"runId": "run_1"}})
if cmd == "orchestration worker-start":
    reply = cfg.get("start")
    if reply is None:
        reply = {"ok": True, "result": {"dispatchId": f"ctx_{os.getpid()}", "taskId": "task_1",
                                        "state": "ready", "terminal": "term_agent"}}
    out(reply, cfg.get("start_rc", 0))
sys.exit(1)
'''


def screen(*tail):
    return {"ok": True, "result": {"terminal": {"source": "screen", "tail": list(tail)}}}


CLAUDE_SCREEN = screen("─" * 20, '❯\u00a0Try "fix lint errors"', "─" * 20, "  auto mode on")
CODEX_SCREEN = screen("› Explain this codebase", "", "  gpt-6.2-sol low · 100% context left")


def iso(**delta):
    return (datetime.now(timezone.utc) + timedelta(**delta)).strftime("%Y-%m-%dT%H:%M:%SZ")


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "home"
        self.control = self.root / "control"
        self.bin = self.root / "bin"
        self.fake = self.root / "fake"
        self.repo = self.root / "repo"
        for folder in (self.home, self.control, self.bin, self.fake, self.repo):
            folder.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.script("orca", FAKE_ORCA)
        for name in ("codex", "claude", "claude-personal", "agy"):
            self.script(name, "#!/bin/sh\necho fake-v1\n")
        self.spec = self.root / "brief.md"
        self.spec.write_text("hacé el paso\n")
        self.env = {
            **os.environ, "HOME": str(self.home), "SUPERVISAR_CONTROL_DIR": str(self.control),
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}", "FAKE_ORCA_DIR": str(self.fake),
            "XDG_RUNTIME_DIR": str(self.root),
        }
        self.orca()
        self.state = self.home / ".local/state/supervisar"

    def script(self, name, text):
        path = self.bin / name
        path.write_text(text)
        path.chmod(0o755)

    def orca(self, **cfg):
        cfg.setdefault("screen", CLAUDE_SCREEN)
        (self.fake / "cfg.json").write_text(json.dumps(cfg))

    def quota(self, **bolsas):
        """bolsa=libre_5h, o bolsa=(libre_5h, libre_semana); con `_` en lugar de `-`."""
        data = {}
        for name, value in bolsas.items():
            if not isinstance(value, dict):
                five, week = value if isinstance(value, tuple) else (value, 90)
                value = {"buena": {"hora": iso(minutes=-1), "ventanas": {
                    "5h": {"libre": five, "renueva": iso(hours=2)},
                    "semana": {"libre": week, "renueva": iso(days=3)}}},
                    "intento": {"hora": iso(minutes=-1), "codigo": "ok"}}
            data[name.replace("_", "-")] = value
        (self.control / "cuotas.json").write_text(json.dumps({"version": 1, "bolsas": data}))

    def full(self, **override):
        self.quota(**{"claude_personal": 60, "codex": 60, "gemini": 60, "agy_claude_gpt": 60,
                      "claude_principal": 99, **override})

    def background(self, *certified):
        with mock.patch.dict(os.environ, {"SUPERVISAR_CONTROL_DIR": str(self.control)}):
            folder = control.carpeta_control(control.carpeta(self.repo).parent)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "nivel").write_text("segundo-plano\n")
        prints = {n: hashlib.sha256((SCRIPTS / n).read_bytes()).hexdigest()
                  for n in ("aislado", "freno", "gh", "git")}
        git_version = subprocess.check_output(["/usr/bin/git", "--version"], text=True).strip()
        (self.control / "ejecutores.json").write_text(json.dumps(
            {name: {"version": "fake-v1", "git": git_version, "huellas": prints} for name in certified}))

    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-B", str(REPARTIR), *args], cwd=self.repo, env=self.env,
                              capture_output=True, text=True, timeout=30)

    def choose(self, tipo, *extra, sonnet=True, rc=0):
        flag = "--sonnet-alcanza" if sonnet else "--sonnet-no-alcanza"
        result = self.run_cli("elegir", "--tipo", tipo, flag, "--json", *extra)
        self.assertEqual(result.returncode, rc, result.stderr + result.stdout)
        return json.loads(result.stdout)

    def bags(self, out):
        return [e["bolsa"] for e in out["elecciones"]]

    def dispatch_args(self, tipo, *extra, sonnet=True, worktrees=1):
        flag = "--sonnet-alcanza" if sonnet else "--sonnet-no-alcanza"
        args = ["despachar", "--tipo", tipo, flag, "--titulo", "paso", "--json", *extra]
        if "--task" not in extra:
            args += ["--spec-file", str(self.spec)]
        for n in range(worktrees):
            args += ["--worktree", f"branch:w{n}"]
        return args

    def dispatch(self, tipo, *extra, rc=0, **kwargs):
        result = self.run_cli(*self.dispatch_args(tipo, *extra, **kwargs))
        self.assertEqual(result.returncode, rc, result.stderr + result.stdout)
        return result

    def lines(self, event=None):
        path = self.state / "despachos.jsonl"
        if not path.exists():
            return []
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        return [r for r in rows if event in (None, r["evento"])]

    def calls(self, command=None):
        path = self.fake / "calls"
        if not path.exists():
            return []
        rows = [json.loads(line) for line in path.read_text().splitlines()]
        return [r for r in rows if command in (None, " ".join(r["args"][:2]))]

    def flag(self, call, name):
        args = call["args"]
        return args[args.index(name) + 1] if name in args else None


class ElegirTests(Base):
    def test_each_type_has_its_level_and_drop(self):
        self.full()
        levels = {"arreglo": "bajo", "mecanico": "bajo", "docs": "bajo", "implementar": "medio",
                  "analisis": "medio", "revision": "medio", "arreglo-sin-causa": "medio",
                  "seguridad": "medio", "adversario": "medio", "prueba-final": "medio", "corto": "alto"}
        for tipo, level in levels.items():
            with self.subTest(tipo=tipo):
                self.assertEqual(self.choose(tipo)["elecciones"][0]["nivel"], level)
        self.full(claude_personal=17, codex=1, gemini=1, agy_claude_gpt=1)
        for tipo in ("implementar", "analisis", "revision"):
            with self.subTest(baja=tipo):
                self.assertEqual(self.choose(tipo)["elecciones"][0]["nivel"], "bajo")
        for tipo in ("arreglo-sin-causa", "seguridad", "adversario", "prueba-final", "corto"):
            with self.subTest(no_baja=tipo):
                self.choose(tipo, rc=3)

    def test_sonnet_does_not_cover_high_level(self):
        self.full()
        self.assertEqual(self.bags(self.choose("corto")), ["codex"])

    def test_order_and_principal_never(self):
        self.full()
        first = self.choose("implementar")["elecciones"][0]
        self.assertEqual((first["bolsa"], first["modelo"], first["esfuerzo"]),
                         ("claude-personal", "claude-sonnet-5-6", "medium"))
        self.assertTrue(first["motivo"])
        self.assertEqual(self.bags(self.choose("implementar", sonnet=False)), ["codex"])
        for low, expected in (({"claude_personal": 10}, "codex"),
                              ({"claude_personal": 10, "codex": 10}, "gemini"),
                              ({"claude_personal": 10, "codex": 10, "gemini": 10}, "agy-claude-gpt")):
            with self.subTest(expected=expected):
                self.full(**low)
                self.assertEqual(self.bags(self.choose("implementar")), [expected])
        self.full(claude_personal=1, codex=1, gemini=1, agy_claude_gpt=1)
        self.choose("implementar", rc=3)

    def test_quotas_shows_free_renewal_and_reading_time(self):
        self.full(codex=(42, 7))
        result = self.run_cli("cuotas", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        codex = json.loads(result.stdout)["bolsas"]["codex"]
        self.assertEqual(codex["ventanas"]["5h"]["libre"], 42)
        self.assertEqual(codex["ventanas"]["semana"]["libre"], 7)
        self.assertTrue(codex["ventanas"]["5h"]["renueva"])
        self.assertTrue(codex["leida"])
        self.assertEqual(codex["estado"]["medio"], "alcanza")
        self.assertIn("codex", self.run_cli("cuotas").stdout)

    def test_unknown_goes_last_and_exhausted_stays_out_until_renewal(self):
        def reading(five, renews, age):
            return {"buena": {"hora": iso(minutes=-age), "ventanas": {"5h": {"libre": five, "renueva": renews}}},
                    "intento": {"hora": iso(), "codigo": "fallo"}}
        self.full(claude_personal=reading(90, iso(hours=1), 60), codex=reading(0, iso(hours=1), 600))
        self.assertEqual(self.bags(self.choose("implementar")), ["gemini"])
        self.full(claude_personal=reading(90, iso(hours=1), 60), codex=1, gemini=1, agy_claude_gpt=1)
        self.assertEqual(self.bags(self.choose("implementar")), ["claude-personal"])
        self.full(claude_personal=1, codex=reading(0, iso(minutes=-5), 600), gemini=1, agy_claude_gpt=1)
        self.assertEqual(self.bags(self.choose("implementar")), ["codex"])
        (self.control / "cuotas.json").write_text("roto")
        self.assertEqual(self.bags(self.choose("implementar")), ["claude-personal"])

    def test_background_offers_only_certified(self):
        self.full()
        self.background("codex", "antigravity")
        self.assertEqual(self.bags(self.choose("implementar")), ["codex"])
        self.full(codex=1)
        result = self.choose("implementar", rc=3)
        self.assertEqual(result["codigo"], "sin_cuota")
        self.background()
        self.assertEqual(self.choose("implementar", rc=3)["codigo"], "sin_certificado")
        self.dispatch("implementar", rc=3)
        self.assertEqual(self.lines(), [])

    def test_drop_scenario_with_17_percent(self):
        self.background("codex")
        self.quota(codex=(17, 50))
        dropped = self.choose("implementar")["elecciones"][0]
        self.assertEqual((dropped["nivel"], dropped["modelo"], dropped["esfuerzo"]),
                         ("bajo", "gpt-6.2-sol", "low"))
        refused = self.choose("prueba-final", rc=3)
        self.assertEqual(refused["renueva"]["bolsa"], "codex")
        self.assertTrue(refused["renueva"]["hora"])
        self.dispatch("prueba-final", rc=3)
        [wait] = self.lines("espera")
        self.assertEqual((wait["tipo"], wait["nivel"], wait["bolsa"], wait["run"]),
                         ("prueba-final", "medio", "codex", "run_1"))

    def test_top_model_scenario_with_20_percent(self):
        self.full(codex=20)
        fixed = ("--modelo", "gpt-6.3-astra", "--esfuerzo", "max", "--fijado-por", "denis")
        refused = self.choose("arquitectura", *fixed, rc=3)
        self.assertEqual(refused["codigo"], "pregunta")
        self.assertTrue(refused["asunto"].startswith("pregunta: "))
        for part in ("opciones: a) ", " · b) ", " · contexto: ", " · resumen: ", "20 %", "28 %"):
            self.assertIn(part, refused["cuerpo"])
        self.quota()
        launched = self.choose("arquitectura", *fixed)["elecciones"][0]
        self.assertEqual((launched["bolsa"], launched["modelo"], launched["nivel"]),
                         ("codex", "gpt-6.3-astra", "tope"))

    def test_fixed_model_is_not_replaced(self):
        self.full(gemini=1)
        refused = self.choose("implementar", "--modelo", "gemini-helium-high", "--fijado-por", "regla", rc=3)
        self.assertEqual(refused["codigo"], "sin_cuota")
        self.full()
        chosen = self.choose("implementar", "--modelo", "gemini-helium-high", "--fijado-por", "regla")
        self.assertEqual(self.bags(chosen), ["gemini"])

    def test_council_replaces_and_warns(self):
        self.full()
        self.assertEqual(self.bags(self.choose("concilio")), ["codex", "gemini"])
        self.full(codex=1)
        self.assertCountEqual(self.bags(self.choose("concilio")), ["gemini", "claude-personal"])
        self.background("claude-personal")
        self.full()
        alone = self.choose("concilio-chico")
        self.assertEqual(self.bags(alone), ["claude-personal"])
        self.assertTrue(alone["avisos"])

    def test_table_comes_from_data(self):
        result = self.run_cli("tabla")
        self.assertEqual(result.returncode, 0, result.stderr)
        for text in ("prueba-final", "gpt-6.2-sol", "gemini-4-carbon-medium", "claude-opus-5-5-high",
                     "claude-fable-5-2", "xhigh"):
            self.assertIn(text, result.stdout)


class DespacharTests(Base):
    def test_foreground_claude_opens_tab_and_records(self):
        self.full()
        self.dispatch("implementar", "--parent", "task_p")
        [create] = self.calls("terminal create")
        command = self.flag(create, "--command")
        self.assertEqual(command, "claude-personal --model claude-sonnet-5-6 --effort medium --permission-mode auto")
        [start] = self.calls("orchestration worker-start")
        self.assertEqual(self.flag(start, "--terminal"), "term_1")
        self.assertEqual(self.flag(start, "--parent"), "task_p")
        self.assertNotIn("--worktree", start["args"])
        order = [" ".join(c["args"][:2]) for c in self.calls()]
        self.assertLess(order.index("terminal read"), order.index("orchestration worker-start"))
        [reserve], [done] = self.lines("reserva"), self.lines("despacho")
        self.assertEqual(done["reserva"], reserve["id"])
        expected = {"run": "run_1", "tarea": "task_1", "terminal": "term_agent", "tipo": "implementar",
                    "nivel": "medio", "sonnet_alcanza": True, "bolsa": "claude-personal",
                    "ejecutor": "claude-personal", "modelo": "claude-sonnet-5-6", "esfuerzo": "medium",
                    "fijado_por": None}
        self.assertEqual({k: done[k] for k in expected}, expected)
        self.assertTrue(done["despacho"].startswith("ctx_"))
        self.assertEqual(done["libre"]["5h"]["libre"], 60)
        self.assertTrue(done["leida"] and done["motivo"] and done["proyecto"] and done["hora"])

    def test_foreground_others_use_agent(self):
        self.full(claude_personal=1, codex=1)
        self.dispatch("implementar", "--retry-of", "ctx_old")
        self.assertEqual(self.calls("terminal create"), [])
        [start] = self.calls("orchestration worker-start")
        self.assertEqual(self.flag(start, "--agent"), "antigravity")
        self.assertEqual(self.flag(start, "--model"), "gemini-helium-high")
        self.assertNotIn("--effort", start["args"])
        self.assertEqual(self.flag(start, "--worktree"), "branch:w0")
        self.assertEqual(self.flag(start, "--retry-of"), "ctx_old")

    def test_background_codex_uses_aislado_and_certification_phrase(self):
        self.full()
        self.background("codex")
        self.orca(screen=CODEX_SCREEN)
        self.dispatch("implementar")
        command = self.flag(self.calls("terminal create")[0], "--command")
        self.assertTrue(command.startswith("sh -c "), command)
        for part in (f"{SCRIPTS / 'aislado'} -- codex --model gpt-6.2-sol", "model_reasoning_effort=medium"):
            self.assertIn(part, command)
        [start] = self.calls("orchestration worker-start")
        phrase = ("si el sandbox de tu herramienta bloquea una operación, pedí la aprobación "
                  "por la vía normal y reintentá")
        self.assertIn("hacé el paso", start["spec"])
        self.assertIn(phrase, start["spec"])
        # Se certifica en probar-frenos, con el texto partido en varios f-strings.
        certified = re.sub(r"'\s*f'", "", (SUPERVISAR / "tests/probar-frenos").read_text())
        self.assertIn(phrase, certified.replace("Si el sandbox", "si el sandbox"))

    def test_dialog_or_unreadable_screen_leaves_tab_untouched(self):
        self.full()
        menu = screen("  Try the new fullscreen renderer?", "❯ 1. Yes, try it", "  2. Not now")
        unreadable = json.loads((PANTALLAS / "screen-unavailable.json").read_text())
        for name, shown in (("menu", menu), ("unreadable", unreadable)):
            with self.subTest(name):
                self.orca(screen=shown)
                result = self.dispatch("implementar", rc=4)
                self.assertIn("term_", result.stdout)
                self.assertIn("persona", result.stdout)
                self.assertNotIn("fullscreen", result.stdout + result.stderr)
        self.assertEqual(self.calls("orchestration worker-start"), [])
        self.assertEqual(self.calls("terminal close"), [])
        self.assertEqual(len(self.lines("anulada")), 2)

    def test_failure_before_start_names_the_open_tab(self):
        self.full()
        self.orca(wait_fail=True)
        result = self.dispatch("implementar", rc=1)
        self.assertIn("term_1", result.stdout)
        self.assertEqual(self.calls("orchestration worker-start"), [])
        self.assertEqual(len(self.lines("anulada")), 1)

    def test_failed_start(self):
        self.full()
        failed = {"ok": False, "result": {"dispatchId": "ctx_dead", "taskId": "task_1", "state": "failed"}}
        cases = (
            (failed, ["reserva", "despacho"]),
            ({"ok": False, "result": {"state": "outcome_unknown"}}, ["reserva"]),
            ("no es json", ["reserva"]),
            ({"ok": False, "error": {"code": "invalid_argument", "message": "x"}}, ["reserva", "anulada"]),
        )
        for reply, events in cases:
            with self.subTest(events=events):
                (self.state / "despachos.jsonl").unlink(missing_ok=True)
                self.orca(start=reply, start_rc=1)
                self.dispatch("implementar", rc=1)
                self.assertEqual([r["evento"] for r in self.lines()], events)

    def test_failed_record_names_dispatch(self):
        self.full()
        self.orca(start={"ok": True, "result": {"dispatchId": "ctx_live", "taskId": "task_1", "state": "ready"}})
        # worker-start convierte el registro en una carpeta: la línea `despacho` no se puede escribir.
        fake = (self.bin / "orca").read_text().replace(
            "    reply = cfg.get", "    p = Path(os.environ['HOME']) / '.local/state/supervisar/despachos.jsonl'\n"
            "    p.unlink(); p.mkdir()\n    reply = cfg.get")
        self.script("orca", fake)
        result = self.dispatch("implementar", rc=5)
        self.assertIn("ctx_live", result.stdout)

    def test_reused_terminal_keeps_model(self):
        self.full()
        self.dispatch("implementar")
        self.full(claude_personal=1)
        self.dispatch("arreglo", "--terminal", "term_agent", worktrees=0, sonnet=False)
        self.assertEqual(len(self.calls("terminal create")), 1)
        first, second = self.lines("despacho")
        for key in ("bolsa", "ejecutor", "modelo", "esfuerzo"):
            self.assertEqual(second[key], first[key])
        self.assertEqual((second["tipo"], second["nivel"]), ("arreglo", "bajo"))
        self.assertEqual(self.lines("reserva")[-1]["nivel"], "bajo")
        result = self.dispatch("arreglo", "--terminal", "term_nueva", worktrees=0, rc=1)
        self.assertIn("term_nueva", result.stdout)

    def test_council_uses_one_worktree_per_member(self):
        self.full()
        self.dispatch("concilio", worktrees=1, rc=1)
        self.assertEqual(self.lines(), [])
        self.dispatch("concilio", worktrees=2)
        starts = self.calls("orchestration worker-start")
        self.assertEqual([self.flag(c, "--worktree") for c in starts], ["branch:w0", "branch:w1"])
        self.assertEqual([r["bolsa"] for r in self.lines("despacho")], ["codex", "gemini"])

    def test_two_concurrent_dispatches_do_not_count_the_same_quota(self):
        self.background("codex")
        self.quota(codex=30)
        self.orca(screen=CODEX_SCREEN, sleep=1)
        command = [sys.executable, "-B", str(REPARTIR), *self.dispatch_args("prueba-final")]
        procs = [subprocess.Popen(command, cwd=self.repo, env=self.env, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL) for _ in range(2)]
        self.assertEqual(sorted(p.wait(30) for p in procs), [0, 3])
        self.assertEqual(len(self.lines("reserva")), 1)
        self.assertEqual(len(self.lines("despacho")), 1)

    def test_cancelled_reservation_returns_quota(self):
        self.background("codex")
        self.quota(codex=30)
        self.orca(screen=CODEX_SCREEN, start={"ok": False, "error": {"code": "invalid_argument"}}, start_rc=1)
        self.dispatch("prueba-final", rc=1)
        self.choose("prueba-final")


if __name__ == "__main__":
    unittest.main()
