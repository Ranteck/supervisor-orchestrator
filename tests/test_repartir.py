"""Tests de `repartir`: elegir, lanzar y registrar, con Orca y ejecutores falsos."""

from datetime import datetime, timedelta, timezone
import hashlib
import importlib.machinery
import importlib.util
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
if "--retry-of" in args and "--task" not in args:
    out({"ok": False, "error": {"code": "invalid_argument"}}, 1)
if cmd == "worktree show":
    out({"ok": True, "result": {"worktree": {"repoId": "r1", "path": cfg["worktree"]}}})
if cmd == "worktree list":
    rows = [{"path": p, "hostId": "local", "isArchived": False} for p in cfg["worktrees"]]
    out({"ok": True, "result": {"worktrees": rows, "truncated": False}})
if cmd == "terminal create":
    with open(base / "calls") as f:
        n = sum('"create"' in line for line in f)
    out({"ok": True, "result": {"terminal": {"handle": f"term_{n}"}}})
if cmd == "terminal wait":
    time.sleep(cfg.get("sleep", 0))
    out({"ok": not cfg.get("wait_fail"), "result": {}, "error": cfg.get("wait_error")})
if cmd == "terminal read":
    handle = args[args.index("--terminal") + 1]
    rows = [json.loads(line)["args"] for line in (base / "calls").read_text().splitlines()]
    commands = [a[a.index("--command") + 1] for a in rows if a[:2] == ["terminal", "create"]]
    n = int(handle[5:]) if handle[5:].isdigit() else 0
    agy = 0 < n <= len(commands) and commands[n - 1].startswith("agy ")
    out(cfg["screen_agy" if agy else "screen"])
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


def lectura(five, week=90, age=1):
    return {"buena": {"hora": iso(minutes=-age), "ventanas": {
        "5h": {"libre": five, "renueva": iso(hours=2)}, "semana": {"libre": week, "renueva": iso(days=3)}}},
        "intento": {"hora": iso(), "codigo": "formato"}}


def events(result):
    return [json.loads(line) for line in result.stderr.splitlines() if line.startswith("{")]


def iso(**delta):
    return (datetime.now(timezone.utc) + timedelta(**delta)).strftime("%Y-%m-%dT%H:%M:%SZ")


def cargar_estado():
    loader = importlib.machinery.SourceFileLoader("estado_real", str(SCRIPTS / "estado"))
    modulo = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
    loader.exec_module(modulo)
    return modulo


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
            "XDG_RUNTIME_DIR": str(self.root), "CLAUDE_CONFIG_DIR": str(self.home / ".claude"),
        }
        self.orca()
        self.state = self.home / ".local/state/supervisar"

    def script(self, name, text):
        path = self.bin / name
        path.write_text(text)
        path.chmod(0o755)

    def orca(self, **cfg):
        cfg.setdefault("screen", CLAUDE_SCREEN)
        cfg.setdefault("worktree", str(self.repo.resolve()))
        cfg.setdefault("worktrees", [str(self.repo.resolve())])
        cfg.setdefault("screen_agy", json.loads((PANTALLAS / "agy-lista.json").read_text()))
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

    def reserve(self, age, count=1):
        self.state.mkdir(parents=True, exist_ok=True)
        with (self.state / "despachos.jsonl").open("a") as f:
            for n in range(count):
                f.write(json.dumps({"evento": "reserva", "hora": iso(minutes=-age), "id": f"r{age}-{n}",
                                    "bolsa": "codex", "nivel": "medio"}) + "\n")

    def quotas(self):
        return json.loads(self.run_cli("cuotas", "--json").stdout)["bolsas"]["codex"]

    def test_reservations_discount_both_windows_of_a_fresh_reading(self):
        self.full(codex=(90, 9))
        self.reserve(age=5, count=3)
        self.assertEqual([w["libre"] for w in self.quotas()["ventanas"].values()], [90, 9])
        self.reserve(age=0, count=2)
        codex = self.quotas()
        self.assertEqual([w["libre"] for w in codex["ventanas"].values()], [56, 3])
        self.assertEqual(codex["estado"]["medio"], "no_alcanza")

    def test_stale_reading_is_not_discounted(self):
        self.full(codex=lectura(90, week=40, age=1200))
        self.reserve(age=0, count=13)
        codex = self.quotas()
        self.assertEqual([w["libre"] for w in codex["ventanas"].values()], [90, 40])
        self.assertEqual(codex["estado"]["medio"], "desconocida")
        self.full(codex=lectura(90, week=4, age=1200))
        self.assertEqual(self.quotas()["estado"]["medio"], "no_alcanza")

    def test_council_member_drops_a_level_on_its_own(self):
        self.full(codex=17, claude_personal=1, agy_claude_gpt=1)
        chosen = self.choose("concilio")["elecciones"]
        self.assertEqual([(e["bolsa"], e["nivel"]) for e in chosen], [("codex", "bajo"), ("gemini", "medio")])

    def test_top_question_keeps_the_summary_whole(self):
        self.full(codex=(20, 50))
        refused = self.choose("arquitectura", "--modelo", "gpt-6.3-astra", "--esfuerzo", "max",
                              "--fijado-por", "denis", rc=3)
        summary = cargar_estado().fields(refused["cuerpo"])["resumen"]
        for part in ("5h 20 %", "semana 50 %", "28 %", "5 % de la semana", "se renueva 2"):
            self.assertIn(part, summary)

    def test_top_model_variants_ask_too(self):
        self.full(claude_personal=20)
        refused = self.choose("arquitectura", "--modelo", "claude-fable-5-2[1m]", "--esfuerzo", "high",
                              "--fijado-por", "denis", rc=3)
        self.assertEqual(refused["codigo"], "pregunta")

    def test_expired_certificate_is_logged(self):
        self.full()
        self.background("claude-personal", "codex")
        path = self.control / "ejecutores.json"
        registry = json.loads(path.read_text())
        registry["claude-personal"]["version"] = "vieja"
        path.write_text(json.dumps(registry))
        result = self.run_cli("elegir", "--tipo", "implementar", "--sonnet-alcanza", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([(e["level"], e["code"], e["ejecutor"]) for e in events(result)],
                         [("WARNING", "certificado_vencido", "claude-personal")])

    def test_table_comes_from_data(self):
        result = self.run_cli("tabla")
        self.assertEqual(result.returncode, 0, result.stderr)
        for text in ("prueba-final", "gpt-6.2-sol", "gemini-4-carbon-medium", "claude-opus-5-5-high",
                     "claude-fable-5-2", "xhigh"):
            self.assertIn(text, result.stdout)


class MargenPropioTests(Base):
    def launcher(self, name=".claude-personal"):
        self.env["CLAUDE_CONFIG_DIR"] = f"{self.home}/{name}"

    def test_personal_launcher_keeps_its_own_margin(self):
        self.full(claude_personal=30)
        for name in (".claude-personal", ".claude-personal/"):
            with self.subTest(name=name):
                self.launcher(name)
                self.assertEqual(self.bags(self.choose("implementar")), ["codex"])
        self.launcher(".claude")
        self.assertEqual(self.bags(self.choose("implementar")), ["claude-personal"])
        del self.env["CLAUDE_CONFIG_DIR"]
        self.assertEqual(self.bags(self.choose("implementar")), ["claude-personal"])

    def test_margin_edges_and_week_alone(self):
        self.launcher()
        for free, bag in (((35, 10), "claude-personal"), ((34, 90), "codex"), ((90, 9), "codex")):
            with self.subTest(free=free):
                self.full(claude_personal=free)
                self.assertEqual(self.bags(self.choose("implementar")), [bag])

    def test_dropping_a_level_does_not_skip_the_margin(self):
        self.launcher()
        self.full(claude_personal=30, codex=17, gemini=1, agy_claude_gpt=1)
        chosen = self.choose("implementar")["elecciones"][0]
        self.assertEqual((chosen["bolsa"], chosen["nivel"]), ("codex", "bajo"))
        self.full(claude_personal=30, codex=1, gemini=1, agy_claude_gpt=1)
        refused = self.choose("implementar", rc=3)
        self.assertEqual(refused["codigo"], "sin_cuota")
        self.assertIn("claude-personal no llega a su margen propio", refused["mensaje"])

    def test_message_only_names_the_margin_when_it_is_the_reason(self):
        self.launcher()
        self.full(claude_personal=1, codex=1, gemini=1, agy_claude_gpt=1)
        self.assertNotIn("margen", self.choose("implementar", rc=3)["mensaje"])

    def test_unknown_reading_is_still_launched(self):
        self.launcher()
        self.full(claude_personal=lectura(90, age=1200), codex=1, gemini=1, agy_claude_gpt=1)
        self.assertEqual(self.bags(self.choose("implementar")), ["claude-personal"])

    def test_fixed_model_keeps_the_margin(self):
        self.launcher()
        self.full(claude_personal=30)
        refused = self.choose("implementar", "--modelo", "claude-sonnet-5-6", "--esfuerzo", "medium",
                              "--fijado-por", "regla", rc=3)
        self.assertIn("margen propio", refused["mensaje"])

    def test_reused_terminal_keeps_the_margin(self):
        self.launcher()
        self.full()
        self.dispatch("implementar")
        self.full(claude_personal=47)  # 30 tras descontar la reserva del primer despacho
        result = self.dispatch("implementar", "--terminal", "term_agent", worktrees=0, rc=3)
        self.assertIn("margen propio", json.loads(result.stdout)["mensaje"])

    def test_quotas_and_table_show_the_margin(self):
        self.launcher()
        self.full(claude_personal=30)
        out = json.loads(self.run_cli("cuotas", "--json").stdout)["bolsas"]["claude-personal"]
        self.assertEqual(out["estado"]["bajo"], "no_alcanza")
        self.assertIn("claude-personal: mínimo propio {'5h': 35, 'semana': 10}", self.run_cli("tabla").stdout)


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

    def agy_screen(self, name):
        return json.loads((PANTALLAS / f"agy-{name}.json").read_text())

    def test_foreground_codex_uses_agent(self):
        self.full(claude_personal=1)
        self.dispatch("implementar", "--task", "task_old", "--retry-of", "ctx_old")
        self.assertEqual(self.calls("terminal create"), [])
        [start] = self.calls("orchestration worker-start")
        self.assertEqual(self.flag(start, "--agent"), "codex")
        self.assertEqual(self.flag(start, "--effort"), "medium")
        self.assertEqual(self.flag(start, "--worktree"), "branch:w0")
        self.assertEqual(self.flag(start, "--retry-of"), "ctx_old")

    def test_foreground_antigravity_opens_its_own_terminal_in_auto_mode(self):
        self.full(claude_personal=1, codex=1)
        self.dispatch("implementar", "--task", "task_old", "--retry-of", "ctx_old")
        [create] = self.calls("terminal create")
        self.assertEqual(self.flag(create, "--command"), "agy --model gemini-helium-high --mode auto")
        self.assertEqual(self.flag(create, "--worktree"), "branch:w0")
        [start] = self.calls("orchestration worker-start")
        self.assertEqual(self.flag(start, "--terminal"), "term_1")
        self.assertEqual(self.flag(start, "--retry-of"), "ctx_old")
        for flag in ("--agent", "--model", "--effort", "--worktree"):
            self.assertNotIn(flag, start["args"])

    def test_antigravity_menu_or_typed_text_is_left_untouched(self):
        self.full(claude_personal=1, codex=1)
        draft = self.agy_screen("lista")
        draft["result"]["terminal"]["tail"][-3] = "> borrar todo"
        for name, shown in (("trust", self.agy_screen("menu-confianza")), ("draft", draft)):
            with self.subTest(name):
                self.orca(screen_agy=shown)
                self.dispatch("implementar", rc=4)
        self.assertEqual(self.calls("orchestration worker-start"), [])

    def test_antigravity_needs_the_idle_footer_and_no_esc_hint(self):
        self.full(claude_personal=1, codex=1)
        tail = self.agy_screen("lista")["result"]["terminal"]["tail"]
        card = ["│ press esc to dismiss │"]
        cases = {"mid_turn": [*tail[:-1], "esc to cancel"], "card_above": [*tail[:-4], *card, *tail[-4:]],
                 "no_footer": tail[:-1], "footer_above": [tail[-1], *tail[:-1]],
                 "both_footers": [*tail, "esc to cancel"]}
        for name, shown in cases.items():
            with self.subTest(name):
                self.orca(screen_agy=screen(*shown))
                self.dispatch("implementar", rc=4)
        self.assertEqual(self.calls("orchestration worker-start"), [])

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

    def test_every_spec_file_ends_with_the_test_phrase(self):
        phrase = ("Si una prueba que ya existía contradice lo que te piden, frená y avisale a tu orquestador "
                  "citando las dos cosas, sin cambiar la prueba.")
        claude, codex = {}, {"claude_personal": 1}
        cases = (("claude", claude, None, CLAUDE_SCREEN), ("codex", codex, None, CODEX_SCREEN),
                 ("antigravity", {"claude_personal": 1, "codex": 1}, None, CLAUDE_SCREEN),
                 ("claude", claude, "claude-personal", CLAUDE_SCREEN), ("codex", codex, "codex", CODEX_SCREEN))
        for ejecutor, quota, certified, shown in cases:
            with self.subTest(ejecutor, fondo=bool(certified)):
                (self.fake / "calls").unlink(missing_ok=True)
                self.full(**quota)
                if certified:
                    self.background(certified)
                self.orca(screen=shown)
                out = json.loads(self.dispatch("implementar").stdout)
                self.assertEqual([e["ejecutor"] for e in out["elecciones"]],
                                 ["claude-personal" if ejecutor == "claude" else ejecutor])
                [start] = self.calls("orchestration worker-start")
                self.assertTrue(start["spec"].startswith("hacé el paso\n"), start["spec"])
                self.assertTrue(start["spec"].endswith(f"\n{phrase}\n"), start["spec"])
                self.assertEqual(start["spec"].count(phrase), 1)
                certification = "si el sandbox de tu herramienta" in start["spec"]
                self.assertEqual(certification, ejecutor == "codex" and bool(certified))
                self.assertEqual(self.spec.read_text(), "hacé el paso\n")

    def test_with_task_warns_that_the_test_phrase_was_not_added(self):
        phrase = ("Si una prueba que ya existía contradice lo que te piden, frená y avisale a tu orquestador "
                  "citando las dos cosas, sin cambiar la prueba.")
        self.full()
        out = json.loads(self.dispatch("implementar", "--task", "task_9").stdout)
        [warning] = out["avisos"]
        self.assertIn("no se agrega", warning)
        self.assertIn(phrase, warning)
        [start] = self.calls("orchestration worker-start")
        self.assertNotIn("--spec-file", start["args"])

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
        self.dispatch("arreglo", "--terminal", "term_agent", worktrees=0, sonnet=False)
        self.assertEqual(len(self.calls("terminal create")), 1)
        first, second = self.lines("despacho")
        for key in ("bolsa", "ejecutor", "modelo", "esfuerzo"):
            self.assertEqual(second[key], first[key])
        self.assertEqual((second["tipo"], second["nivel"]), ("arreglo", "bajo"))
        self.assertEqual(self.lines("reserva")[-1]["nivel"], "bajo")
        result = self.dispatch("arreglo", "--terminal", "term_nueva", worktrees=0, rc=1)
        self.assertIn("term_nueva", result.stdout)

    def test_reused_terminal_checks_quota(self):
        self.full()
        self.dispatch("implementar")
        self.full(claude_personal=1)
        result = self.dispatch("arreglo", "--terminal", "term_agent", worktrees=0, rc=3)
        self.assertEqual(json.loads(result.stdout)["codigo"], "sin_cuota")
        self.assertEqual(len(self.calls("orchestration worker-start")), 1)
        self.assertEqual(len(self.lines("reserva")), 1)
        [wait] = self.lines("espera")
        self.assertEqual((wait["bolsa"], wait["nivel"]), ("claude-personal", "bajo"))

    def test_reused_top_terminal_asks(self):
        self.full(codex=99)
        self.orca(screen=CODEX_SCREEN)
        fixed = ("--modelo", "gpt-6.3-astra", "--esfuerzo", "max", "--fijado-por", "denis")
        self.dispatch("arquitectura", *fixed)
        self.dispatch("implementar", "--terminal", "term_agent", worktrees=0)
        self.assertEqual(self.lines("despacho")[-1]["nivel"], "tope")
        self.full(codex=20)
        result = self.dispatch("implementar", "--terminal", "term_agent", worktrees=0, rc=3)
        refused = json.loads(result.stdout)
        self.assertEqual(refused["codigo"], "pregunta")
        self.assertIn("gpt-6.3-astra", refused["asunto"])
        self.assertEqual(self.lines("espera")[-1]["nivel"], "tope")

    def test_background_reuse_needs_isolated_terminal_and_certificate(self):
        self.full()
        self.orca(screen=CODEX_SCREEN)
        self.background("codex")
        self.dispatch("implementar")
        self.dispatch("implementar", "--terminal", "term_agent", worktrees=0)
        self.assertEqual([r["aislado"] for r in self.lines("despacho")], [True, True])
        self.background()
        result = self.dispatch("implementar", "--terminal", "term_agent", worktrees=0, rc=3)
        self.assertIn("terminal nueva", result.stdout)
        self.background("codex")
        path = self.state / "despachos.jsonl"
        for value in ({"aislado": False}, {}):
            with self.subTest(value=value):
                row = {k: v for k, v in self.lines("despacho")[0].items() if k != "aislado"}
                with path.open("a") as f:
                    f.write(json.dumps({**row, **value}) + "\n")
                result = self.dispatch("implementar", "--terminal", "term_agent", worktrees=0, rc=3)
                self.assertIn("terminal nueva", result.stdout)
        self.assertEqual(len(self.calls("orchestration worker-start")), 2)

    def test_foreground_line_is_not_isolated(self):
        self.full()
        self.dispatch("implementar")
        self.assertIs(self.lines("despacho")[0]["aislado"], False)

    def test_background_claude_goes_through_aislado(self):
        self.full()
        self.background("claude-personal")
        self.dispatch("implementar")
        command = self.flag(self.calls("terminal create")[0], "--command")
        self.assertTrue(command.startswith("sh -c "), command)
        self.assertIn(f"{SCRIPTS / 'aislado'} -- claude-personal --model claude-sonnet-5-6", command)

    def test_retry_needs_task(self):
        self.full()
        result = self.dispatch("implementar", "--retry-of", "ctx_old", rc=2)
        self.assertIn("--task", result.stderr)
        self.assertEqual((self.lines(), self.calls()), ([], []))

    def test_orca_code_is_reported_without_its_message(self):
        self.full()
        for error, shown in (({"code": "invalid_argument", "message": "secreto"}, "invalid_argument"),
                             ({"code": "Secreto con espacios", "message": "secreto"}, None),
                             ({"code": "x" * 65}, None)):
            for cfg in ({"start": {"ok": False, "error": error}, "start_rc": 1},
                        {"wait_fail": True, "wait_error": error}):
                with self.subTest(shown=shown, cfg=list(cfg)):
                    self.orca(**cfg)
                    result = self.dispatch("implementar", rc=1)
                    self.assertEqual(json.loads(result.stdout).get("codigo_orca"), shown)
                    self.assertEqual([e.get("codigo_orca") for e in events(result) if e["level"] == "ERROR"],
                                     [shown])
                    self.assertNotIn("secreto", (result.stdout + result.stderr).lower())

    def test_unknown_outcome_and_failed_record_say_not_to_relaunch(self):
        self.full()
        self.orca(start="no es json", start_rc=1)
        unknown = json.loads(self.dispatch("implementar", rc=1).stdout)["mensaje"]
        self.orca(start={"ok": True, "result": {"dispatchId": "ctx_live", "runId": "run_9"}})
        fake = (self.bin / "orca").read_text().replace(
            "    reply = cfg.get", "    p = Path(os.environ['HOME']) / '.local/state/supervisar/despachos.jsonl'\n"
            "    p.unlink(); p.mkdir()\n    reply = cfg.get")
        self.script("orca", fake)
        unrecorded = json.loads(self.dispatch("implementar", rc=5).stdout)["mensaje"]
        for message, run in ((unknown, "run_1"), (unrecorded, "run_9")):
            self.assertIn("No relances", message)
            self.assertIn(f"orca orchestration worker-list --run {run}", message)

    def test_spec_that_is_not_utf8_returns_the_reservation(self):
        self.full()
        self.background("codex")
        self.orca(screen=CODEX_SCREEN)
        self.spec.write_bytes(b"hac\xe9\n")
        result = self.dispatch("implementar", rc=1)
        self.assertEqual(json.loads(result.stdout)["terminal"], "term_1")
        self.assertEqual([r["evento"] for r in self.lines()], ["reserva", "anulada"])

    def test_half_council_is_one_json_and_events_carry_ids(self):
        self.full(codex=1)
        self.orca(screen=screen("❯ 1. Yes", "  2. No"))
        result = self.dispatch("concilio", worktrees=2, rc=4)
        out = json.loads(result.stdout)
        self.assertEqual((out["ok"], [e["bolsa"] for e in out["elecciones"]]), (False, ["gemini"]))
        self.assertEqual(([f["codigo"] for f in out["fallos"]], out["avisos"]), (["pantalla"], []))
        claude, gemini = self.lines("reserva")
        done = {e["level"]: e for e in events(result)}
        self.assertEqual((done["INFO"]["reserva"], done["INFO"]["despacho"]),
                         (gemini["id"], out["elecciones"][0]["despacho"]))
        self.assertEqual(done["ERROR"]["reserva"], claude["id"])

    def test_other_errors_name_operation_and_code(self):
        self.full()
        plain = self.root / "sin-git"
        plain.mkdir()
        result = self.run_cli("elegir", "--tipo", "docs", "--sonnet-alcanza", "--proyecto", str(plain), "--json")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(json.loads(result.stdout)["codigo"], "not_a_git_repo")
        self.assertIn(("git rev-parse", "not_a_git_repo"),
                      [(e["operation"], e["code"]) for e in events(result)])
        (self.state / "despachos.lock").mkdir(parents=True)
        result = self.dispatch("docs", rc=1)
        self.assertIn(("despachar", "EISDIR"), [(e["operation"], e["code"]) for e in events(result)])

    def test_council_uses_one_worktree_per_member(self):
        self.full()
        self.dispatch("concilio", worktrees=1, rc=1)
        self.assertEqual(self.lines(), [])
        self.dispatch("concilio", worktrees=2)
        starts = self.calls("orchestration worker-start")
        # Gemini abre su terminal: su worktree va en `terminal create`, no en `worker-start`.
        [create] = self.calls("terminal create")
        self.assertEqual([self.flag(c, "--worktree") for c in (starts[0], create)], ["branch:w0", "branch:w1"])
        self.assertEqual(self.flag(starts[1], "--terminal"), "term_1")
        self.assertEqual([r["bolsa"] for r in self.lines("despacho")], ["codex", "gemini"])

    def test_two_concurrent_dispatches_do_not_count_the_same_quota(self):
        self.background("codex")
        self.quota(codex=30)
        self.orca(screen=CODEX_SCREEN)
        # Alarga la sección crítica: sin el candado, los dos leen antes de que alguno reserve.
        slow = self.root / "lento.py"
        slow.write_text(
            "import importlib.machinery, importlib.util, sys, time\n"
            f"loader = importlib.machinery.SourceFileLoader('r', {str(REPARTIR)!r})\n"
            "r = importlib.util.module_from_spec(importlib.util.spec_from_loader('r', loader))\n"
            "loader.exec_module(r)\n"
            "read = r.Cuotas.__init__\n"
            "r.Cuotas.__init__ = lambda self, datos: (read(self, datos), time.sleep(1))[0]\n"
            "sys.exit(r.main())\n")
        command = [sys.executable, "-B", str(slow), *self.dispatch_args("prueba-final")]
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


class ConfianzaAntigravityTests(Base):
    """El settings es el del HOME temporal: el real no se toca."""

    def setUp(self):
        super().setUp()
        self.settings = self.home / ".gemini/antigravity-cli/settings.json"
        self.ruta = str(self.repo.resolve())
        self.full(claude_personal=1, codex=1)

    def guardar(self, text, mode=0o640):
        self.settings.parent.mkdir(parents=True, exist_ok=True)
        self.settings.write_text(text)
        self.settings.chmod(mode)

    def test_adds_the_exact_worktree_keeping_the_rest(self):
        self.guardar('{"colorScheme": "ñandú", "trustedWorkspaces": ["/otro"], "permissions": {"allow": []}}')
        self.dispatch("implementar")
        expected = {"colorScheme": "ñandú", "trustedWorkspaces": ["/otro", self.ruta], "permissions": {"allow": []}}
        self.assertEqual(self.settings.read_text(), json.dumps(expected, ensure_ascii=False, indent=2) + "\n")
        self.assertEqual(self.settings.stat().st_mode & 0o777, 0o640)
        self.assertEqual(os.listdir(self.settings.parent), ["settings.json"])

    def test_the_event_says_the_worktree_was_trusted_only_when_added(self):
        self.guardar('{"secreto": "valor"}')
        first, second = self.dispatch("implementar"), self.dispatch("implementar")
        [added], [already] = ([e for e in events(r) if e["code"] == "lanzado"] for r in (first, second))
        self.assertIs(added.get("worktree_confiado"), True)
        self.assertNotIn("worktree_confiado", already)
        self.assertNotIn("secreto", first.stderr + first.stdout)

    def test_a_failed_launch_still_says_the_worktree_was_trusted(self):
        self.orca(screen_agy=screen("> No, exit"))
        result = self.dispatch("implementar", rc=4)
        [error] = [e for e in events(result) if e["level"] == "ERROR"]
        self.assertIs(error.get("worktree_confiado"), True)

    def test_does_not_duplicate_or_rewrite(self):
        original = json.dumps({"trustedWorkspaces": [self.ruta + "/"]})
        self.guardar(original)
        self.dispatch("implementar")
        self.assertEqual(self.settings.read_text(), original)

    def test_absent_file_is_created_private(self):
        self.dispatch("implementar")
        self.assertEqual(json.loads(self.settings.read_text()), {"trustedWorkspaces": [self.ruta]})
        self.assertEqual(self.settings.stat().st_mode & 0o777, 0o600)

    def test_symlinked_settings_stays_a_link(self):
        real = self.root / "dotfiles.json"
        real.write_text("{}")
        self.settings.parent.mkdir(parents=True)
        self.settings.symlink_to(real)
        self.dispatch("implementar")
        self.assertTrue(self.settings.is_symlink())
        self.assertEqual(json.loads(real.read_text()), {"trustedWorkspaces": [self.ruta]})

    def test_unreadable_or_odd_settings_are_left_alone_and_nothing_launches(self):
        for text in ('{"secreto": ', '[]', '{"trustedWorkspaces": "/x"}', '{"trustedWorkspaces": [1]}', '{"a": NaN}'):
            with self.subTest(text):
                self.guardar(text)
                result = self.dispatch("implementar", rc=3)
                self.assertEqual(json.loads(result.stdout)["codigo"], "confianza_ilegible")
                self.assertNotIn("secreto", result.stdout + result.stderr)
                self.assertEqual(self.settings.read_text(), text)
        self.assertEqual(self.calls("terminal create"), [])
        self.assertEqual(len(self.lines("anulada")), 5)

    def test_project_mismatch_and_unlisted_worktree_have_distinct_remedies(self):
        otro = self.root / "otro"
        subprocess.run(["git", "init", "-q", str(otro)], check=True)
        distinto = self.dispatch("implementar", "--proyecto", str(otro), rc=3)
        self.assertIn("--proyecto", json.loads(distinto.stdout)["mensaje"])

        self.orca(worktrees=[])
        ausente = self.dispatch("implementar", rc=3)
        self.assertIn("Orca", json.loads(ausente.stdout)["mensaje"])
        self.assertNotIn("--proyecto", json.loads(ausente.stdout)["mensaje"])
        self.assertEqual(self.calls("terminal create"), [])
        self.assertFalse(self.settings.exists())

    def test_trust_io_failure_names_the_worktree_and_returns_the_reservation(self):
        # La reserva ya tomó el primer candado cuando Orca lista los worktrees.
        fake = (self.bin / "orca").read_text().replace(
            'if cmd == "worktree list":',
            'if cmd == "worktree list":\n'
            '    lock = Path(os.environ["HOME"]) / ".local/state/supervisar/despachos.lock"\n'
            '    lock.unlink(); lock.mkdir()')
        self.script("orca", fake)
        result = self.dispatch("implementar", rc=3)
        error = json.loads(result.stdout)
        self.assertEqual(error["codigo"], "EISDIR")
        self.assertIn("worktree", error["mensaje"])
        self.assertNotIn("encargo", error["mensaje"])
        self.assertIn(("confiar_worktree", "EISDIR"), [(e["operation"], e["code"]) for e in events(result)])
        self.assertEqual([r["evento"] for r in self.lines()], ["reserva", "anulada"])
        self.assertEqual(self.calls("terminal create"), [])
        self.assertFalse(self.settings.exists())

    def test_only_a_listed_worktree_of_the_project_is_trusted(self):
        home, other = str(self.home.resolve()), str(self.root.resolve() / "otro")
        cases = {"unlisted": (other, [self.ruta]), "other_repo": (other, [other]),
                 "home": (home, [self.ruta, home]),
                 "home_parent": (str(self.root.resolve()), [self.ruta, str(self.root.resolve())])}
        for name, (target, listed) in cases.items():
            with self.subTest(name):
                self.orca(worktree=target, worktrees=listed)
                result = self.dispatch("implementar", rc=3)
                self.assertEqual(json.loads(result.stdout)["codigo"], "worktree_no_confiable")
        self.assertFalse(self.settings.exists())
        self.assertEqual(self.calls("terminal create"), [])

    def test_claude_and_codex_do_not_touch_it(self):
        for quota, shown in (({"codex": 1}, CLAUDE_SCREEN), ({"claude_personal": 1}, CODEX_SCREEN)):
            self.full(**quota)
            self.orca(screen=shown)
            self.dispatch("implementar")
        self.assertFalse(self.settings.exists())

    def test_background_neither_trusts_nor_launches(self):
        self.background("antigravity")
        result = self.dispatch("implementar", rc=3)
        self.assertEqual(json.loads(result.stdout)["codigo"], "sin_certificado")
        self.assertFalse(self.settings.exists())
        self.assertEqual(self.calls("terminal create"), [])


if __name__ == "__main__":
    unittest.main()
