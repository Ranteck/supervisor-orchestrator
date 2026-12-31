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
if cmd == "orchestration task-list":
    if cfg.get("tasks_fail"):
        out({"ok": False, "error": {"code": "run_not_found"}}, 1)
    out({"ok": True, "result": {"tasks": cfg.get("tasks", [])}})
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
        self.full(codex=90)
        levels = {"arreglo": "bajo", "mecanico": "bajo", "docs": "bajo", "implementar": "medio",
                  "analisis": "medio", "revision": "medio", "arreglo-sin-causa": "medio",
                  "seguridad": "medio", "adversario": "medio", "prueba-final": "medio", "corto": "alto"}
        for tipo, level in levels.items():
            with self.subTest(tipo=tipo):
                self.assertEqual(self.choose(tipo)["elecciones"][0]["nivel"], level)
        self.full(claude_personal=1, codex=1, gemini=17, agy_claude_gpt=1)
        for tipo in ("implementar", "analisis", "revision"):
            with self.subTest(baja=tipo):
                self.assertEqual(self.choose(tipo)["elecciones"][0]["nivel"], "bajo")
        for tipo in ("arreglo-sin-causa", "seguridad", "adversario", "prueba-final", "corto"):
            with self.subTest(no_baja=tipo):
                self.choose(tipo, rc=3)

    def test_sonnet_does_not_cover_high_level(self):
        self.full(codex=90)
        self.assertEqual(self.bags(self.choose("corto")), ["codex"])

    def test_order_and_principal_never(self):
        self.full(codex=90)
        first = self.choose("implementar")["elecciones"][0]
        self.assertEqual((first["bolsa"], first["modelo"], first["esfuerzo"]),
                         ("claude-personal", "claude-sonnet-5-6", "medium"))
        self.assertTrue(first["motivo"])
        self.assertEqual(self.bags(self.choose("implementar", sonnet=False)), ["codex"])
        for low, expected in (({"claude_personal": 10}, "codex"),
                              ({"claude_personal": 10, "codex": 10}, "gemini"),
                              ({"claude_personal": 10, "codex": 10, "gemini": 10}, "agy-claude-gpt")):
            with self.subTest(expected=expected):
                self.full(codex=90, **low) if "codex" not in low else self.full(**low)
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
        self.assertEqual(codex["estado"]["medio"], "no_alcanza")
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
        self.full(codex=90)
        self.background("codex", "antigravity")
        self.assertEqual(self.bags(self.choose("implementar")), ["codex"])
        self.full(codex=1)
        result = self.choose("implementar", rc=3)
        self.assertEqual(result["codigo"], "sin_cuota")
        self.background()
        self.assertEqual(self.choose("implementar", rc=3)["codigo"], "sin_certificado")
        self.dispatch("implementar", rc=3)
        self.assertEqual(self.lines(), [])

    def test_drop_scenario_when_only_the_low_level_fits(self):
        self.background("codex")
        self.quota(codex=(73, 50))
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
        for part in ("opciones: a) ", " · b) ", " · contexto: ", " · resumen: ", "20 %", "34 %", "6 %"):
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
        self.full(codex=90)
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
        self.full(codex=73, claude_personal=1, agy_claude_gpt=1)
        chosen = self.choose("concilio")["elecciones"]
        self.assertEqual([(e["bolsa"], e["nivel"]) for e in chosen], [("codex", "bajo"), ("gemini", "medio")])

    def test_top_question_keeps_the_summary_whole(self):
        self.full(codex=(20, 50))
        refused = self.choose("arquitectura", "--modelo", "gpt-6.3-astra", "--esfuerzo", "max",
                              "--fijado-por", "denis", rc=3)
        summary = cargar_estado().fields(refused["cuerpo"])["resumen"]
        for part in ("5h 20 %", "semana 50 %", "34 %", "6 % de la semana", "se renueva 2"):
            self.assertIn(part, summary)

    def test_top_model_variants_ask_too(self):
        self.full(claude_personal=5)
        refused = self.choose("arquitectura", "--modelo", "claude-fable-5-2[1m]", "--esfuerzo", "high",
                              "--fijado-por", "denis", rc=3)
        self.assertEqual(refused["codigo"], "pregunta")
        self.full(claude_personal=6)
        chosen = self.choose("arquitectura", "--modelo", "claude-fable-5-2[1m]", "--esfuerzo", "high",
                             "--fijado-por", "denis")
        self.assertEqual(self.bags(chosen), ["claude-personal"])

    def test_expired_certificate_is_logged(self):
        self.full(codex=90)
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

    def test_personal_margin_applies_from_any_profile(self):
        self.full(claude_personal=(90, 9), codex=90)
        for name in (".claude-personal", ".claude-personal/", ".claude", None):
            with self.subTest(name=name):
                if name is None:
                    self.env.pop("CLAUDE_CONFIG_DIR", None)
                else:
                    self.launcher(name)
                self.assertEqual(self.bags(self.choose("implementar")), ["codex"])

    def test_margin_edges_and_week_alone(self):
        for name in (".claude-personal", ".claude"):
            self.launcher(name)
            for free, bag in (((24, 10), "claude-personal"), ((23, 90), "codex"), ((90, 9), "codex")):
                with self.subTest(profile=name, free=free):
                    self.full(claude_personal=free, codex=90)
                    self.assertEqual(self.bags(self.choose("implementar")), [bag])

    def test_dropping_a_level_does_not_skip_the_margin(self):
        self.launcher()
        self.full(claude_personal=(90, 9), codex=73, gemini=1, agy_claude_gpt=1)
        chosen = self.choose("implementar")["elecciones"][0]
        self.assertEqual((chosen["bolsa"], chosen["nivel"]), ("codex", "bajo"))
        self.full(claude_personal=(90, 9), codex=1, gemini=1, agy_claude_gpt=1)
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
        self.full(claude_personal=(90, 9))
        refused = self.choose("implementar", "--modelo", "claude-sonnet-5-6", "--esfuerzo", "medium",
                              "--fijado-por", "regla", rc=3)
        self.assertIn("margen propio", refused["mensaje"])

    def test_reused_terminal_keeps_the_margin(self):
        self.launcher()
        self.full(claude_personal=(90, 10))
        self.dispatch("implementar")  # 9.9 tras descontar 0.1 del primer despacho
        result = self.dispatch("implementar", "--terminal", "term_agent", worktrees=0, rc=3)
        self.assertIn("margen propio", json.loads(result.stdout)["mensaje"])

    def test_quotas_and_table_show_the_margin(self):
        self.launcher()
        self.full(claude_personal=(90, 9))
        out = json.loads(self.run_cli("cuotas", "--json").stdout)["bolsas"]["claude-personal"]
        self.assertEqual(out["estado"]["bajo"], "no_alcanza")
        table = self.run_cli("tabla").stdout
        self.assertIn("claude-personal: mínimo propio {'semana': 10}", table)
        for text in ("24 / 10", "73 / 12", "79 / 13", "90 / 15"):
            self.assertIn(text, table)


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
        self.full(claude_personal=1, codex=90)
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
        self.full(codex=90)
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
        claude = {}
        cases = (("claude", claude, None, CLAUDE_SCREEN), ("codex", {"claude_personal": 1, "codex": 90}, None, CODEX_SCREEN),
                 ("antigravity", {"claude_personal": 1, "codex": 1}, None, CLAUDE_SCREEN),
                 ("claude", claude, "claude-personal", CLAUDE_SCREEN), ("codex", {"claude_personal": 1, "codex": 90}, "codex", CODEX_SCREEN))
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
        self.assertEqual((second["tipo"], second["nivel"]), ("arreglo", "medio"))
        self.assertEqual(self.lines("reserva")[-1]["nivel"], "medio")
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
        self.assertEqual((wait["bolsa"], wait["nivel"]), ("claude-personal", "medio"))

    def test_reused_top_terminal_asks(self):
        self.full(codex=99)
        self.orca(screen=CODEX_SCREEN)
        fixed = ("--modelo", "gpt-6.3-astra", "--esfuerzo", "max", "--fijado-por", "denis")
        self.dispatch("arquitectura", *fixed)
        # Nueva lectura antes de reusar en rutina: tras descontar cruzada_1 (34), 99 - 34 = 65 < 87.
        self.full(codex=99)
        (self.state / "despachos.jsonl").write_text(
            "".join(json.dumps({**r, "hora": iso(minutes=-10)}) + "\n" for r in self.lines()))
        self.dispatch("implementar", "--terminal", "term_agent", worktrees=0)
        self.assertEqual(self.lines("despacho")[-1]["nivel"], "tope")
        self.full(codex=20)
        result = self.dispatch("implementar", "--terminal", "term_agent", worktrees=0, rc=3)
        refused = json.loads(result.stdout)
        self.assertEqual(refused["codigo"], "pregunta")
        self.assertIn("gpt-6.3-astra", refused["asunto"])
        self.assertEqual(self.lines("espera")[-1]["nivel"], "tope")

    def test_background_reuse_needs_isolated_terminal_and_certificate(self):
        self.full(codex=99)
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
        self.full(codex=90)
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
        self.full(codex=90)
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
        self.quota(codex=80)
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
        self.quota(codex=79)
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
        for quota, shown in (({"codex": 1}, CLAUDE_SCREEN), ({"claude_personal": 1, "codex": 90}, CODEX_SCREEN)):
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


class RepartoPorMargenTests(Base):
    def reading(self, five, week, *, week_days=3, five_hours=2, age=1):
        renueva_sem = None if week_days is None else iso(days=week_days)
        return {"buena": {"hora": iso(minutes=-age), "ventanas": {
            "5h": {"libre": five, "renueva": iso(hours=five_hours)},
            "semana": {"libre": week, "renueva": renueva_sem}}},
            "intento": {"hora": iso(minutes=-age), "codigo": "ok"}}

    def add_line(self, **fields):
        self.state.mkdir(parents=True, exist_ok=True)
        fields.setdefault("hora", iso(minutes=0))
        with (self.state / "despachos.jsonl").open("a") as f:
            f.write(json.dumps(fields) + "\n")

    def test_medium_worker_discounts_per_account(self):
        # REQ-1: medio descuenta 3 / 0.1 en claude-personal y 17 / 3 en codex.
        self.full(claude_personal=(60, 50), codex=(90, 50), gemini=1, agy_claude_gpt=1)
        self.dispatch("implementar")
        self.dispatch("implementar", sonnet=False)
        bolsas = json.loads(self.run_cli("cuotas", "--json").stdout)["bolsas"]
        self.assertEqual(bolsas["claude-personal"]["ventanas"]["5h"]["libre"], 57)
        self.assertEqual(bolsas["claude-personal"]["ventanas"]["semana"]["libre"], 49.9)
        self.assertEqual(bolsas["codex"]["ventanas"]["5h"]["libre"], 73)
        self.assertEqual(bolsas["codex"]["ventanas"]["semana"]["libre"], 47)

    def test_legacy_lines_discount_as_rutina_and_junk_is_ignored(self):
        # REQ-1: línea vieja sin clase ni paso descuenta con el costo nuevo de su cuenta.
        self.full(claude_personal=(30, 10.3), codex=(90, 20))
        self.add_line(evento="reserva", id="old-cl-1", bolsa="claude-personal", nivel="medio")
        self.add_line(evento="reserva", id="old-cl-2", bolsa="claude-personal", nivel="bajo")
        self.add_line(evento="reserva", id="old-cl-3", bolsa="claude-personal", nivel="bajo")
        self.add_line(evento="reserva", id="old-cx", bolsa="codex", nivel="bajo")
        self.add_line(evento="reserva", id="bad-bag", bolsa="desconocida", nivel="medio")
        self.add_line(evento="reserva", id="bad-lvl", bolsa="codex", nivel="invalido")
        self.add_line(evento="otro", id="ajena", bolsa="codex", nivel="alto")
        bolsas = json.loads(self.run_cli("cuotas", "--json").stdout)["bolsas"]
        self.assertEqual(bolsas["claude-personal"]["ventanas"]["5h"]["libre"], 21)
        # 10.3 - 0.1 - 0.1 - 0.1 = 10.0 exacto (sin error de punto flotante).
        self.assertEqual(bolsas["claude-personal"]["ventanas"]["semana"]["libre"], 10.0)
        self.assertEqual(bolsas["codex"]["ventanas"]["5h"]["libre"], 79)
        self.assertEqual(bolsas["codex"]["ventanas"]["semana"]["libre"], 18)

    def test_routine_minimum_edges_from_both_profiles(self):
        # REQ-2: en el borde sale, un punto abajo no, desde los dos perfiles.
        cases = (
            ("claude-personal", "arreglo", True, (24, 10), (23, 90), (90, 9)),
            ("claude-personal", "prueba-final", True, (24, 10), (23, 90), (90, 9)),
            ("codex", "arreglo", False, (73, 12), (72, 90), (90, 11)),
            ("codex", "prueba-final", False, (79, 13), (78, 90), (90, 12)),
            ("codex", "corto", False, (90, 15), (89, 90), (90, 14)),
        )
        for profile in (".claude-personal", ".claude"):
            self.env["CLAUDE_CONFIG_DIR"] = f"{self.home}/{profile}"
            for bolsa, tipo, sonnet, ok, low_5h, low_week in cases:
                with self.subTest(profile=profile, bolsa=bolsa, tipo=tipo):
                    base = {"claude_personal": 1, "codex": 1, "gemini": 1, "agy_claude_gpt": 1}
                    key = bolsa.replace("-", "_")
                    self.full(**{**base, key: ok})
                    self.assertEqual(self.bags(self.choose(tipo, sonnet=sonnet)), [bolsa])
                    for bad in (low_5h, low_week):
                        self.full(**{**base, key: bad})
                        self.choose(tipo, sonnet=sonnet, rc=3)

    def test_antigravity_keeps_existing_minimums_and_costs(self):
        # REQ-1, REQ-2: gemini y agy-claude-gpt siguen con 15/5, 20/5, 35/10 y gasto 11/2, 17/3, 28/5.
        base = {"claude_personal": 1, "codex": 1, "gemini": 1, "agy_claude_gpt": 1}
        for bolsa in ("gemini", "agy-claude-gpt"):
            key = bolsa.replace("-", "_")
            for tipo, ok, bad in (("arreglo", (15, 5), (14, 90)),
                                  ("prueba-final", (20, 5), (19, 90)),
                                  ("corto", (35, 10), (34, 90))):
                with self.subTest(bolsa=bolsa, tipo=tipo):
                    self.full(**{**base, key: ok})
                    self.assertEqual(self.bags(self.choose(tipo, sonnet=False)), [bolsa])
                    self.full(**{**base, key: bad})
                    self.choose(tipo, sonnet=False, rc=3)

    def test_special_routine_and_consulta_costs(self):
        # REQ-1, REQ-6: Fable fijado en rutina gasta 6/0.5 (mínimo 27/10); Astra en rutina como alto (87/14, 28/5);
        # arquitectura en Codex con esfuerzo != max gasta y pide 28/5.
        fable = ("--modelo", "claude-fable-5-2", "--esfuerzo", "high", "--fijado-por", "denis")
        self.full(claude_personal=(26, 90))
        self.assertEqual(self.choose("implementar", *fable, rc=3)["codigo"], "pregunta")
        self.full(claude_personal=(27, 10))
        self.dispatch("implementar", *fable)
        cl = json.loads(self.run_cli("cuotas", "--json").stdout)["bolsas"]["claude-personal"]
        self.assertEqual(cl["ventanas"]["5h"]["libre"], 21)
        self.assertEqual(cl["ventanas"]["semana"]["libre"], 9.5)

        astra_h = ("--modelo", "gpt-6.3-astra", "--esfuerzo", "high", "--fijado-por", "denis")
        self.full(codex=(86, 90))
        self.assertEqual(self.choose("implementar", *astra_h, rc=3)["codigo"], "pregunta")
        self.full(codex=(27, 90))
        self.assertEqual(self.choose("arquitectura", *astra_h, rc=3)["codigo"], "pregunta")
        self.full(codex=(28, 5))
        self.orca(screen=CODEX_SCREEN)
        self.dispatch("arquitectura", *astra_h)
        cx = json.loads(self.run_cli("cuotas", "--json").stdout)["bolsas"]["codex"]
        self.assertEqual(cx["ventanas"]["5h"]["libre"], 0)
        self.assertEqual(cx["ventanas"]["semana"]["libre"], 0)

    def test_scenario_reserva_and_motivo_format(self):
        # Escenario Reserva (REQ-1, 2, 3, 9)
        self.full(claude_personal=20, codex=60, gemini=80, agy_claude_gpt=1)
        out = self.choose("implementar")["elecciones"][0]
        self.assertEqual(out["bolsa"], "gemini")
        self.assertNotIn(" · ", out["motivo"])
        self.assertIn("claude-personal 5h 20 % < 24 %", out["motivo"])
        self.assertIn("codex 5h 60 % < 79 %", out["motivo"])
        self.full(claude_personal=30, codex=60, gemini=80, agy_claude_gpt=1)
        self.assertEqual(self.choose("implementar")["elecciones"][0]["bolsa"], "claude-personal")

        self.full(claude_personal=20, codex=60, gemini=10, agy_claude_gpt=10)
        refused = self.choose("implementar", rc=3)
        self.assertEqual(refused["codigo"], "sin_cuota")
        self.assertNotIn(" · ", refused["mensaje"])
        for part in ("claude-personal 5h 20 % < 24 %", "codex 5h 60 % < 79 %"):
            self.assertIn(part, refused["mensaje"])

    def test_scenario_semana_and_ties_and_no_renewal(self):
        # Escenario Semana (REQ-3): Codex 75% a 6 días (-10.7) vs Gemini 50% a 1 día (+35.7) -> Gemini.
        self.quota(
            claude_personal=self.reading(10, 90),
            codex=self.reading(80, 75, week_days=6),
            gemini=self.reading(80, 50, week_days=1),
            agy_claude_gpt=self.reading(1, 90),
        )
        self.assertEqual(self.bags(self.choose("implementar")), ["gemini"])

        # Claude personal primero aunque Gemini tenga más margen semanal.
        self.quota(
            claude_personal=self.reading(24, 10, week_days=6),
            codex=self.reading(90, 90, week_days=1),
            gemini=self.reading(90, 90, week_days=1),
            agy_claude_gpt=self.reading(90, 90, week_days=1),
        )
        self.assertEqual(self.bags(self.choose("implementar")), ["claude-personal"])

        # Sin fecha de renovación de semana, falta el 100 % (80 - 100 = -20 < 76 - 85.7 = -9.7).
        self.quota(
            claude_personal=self.reading(10, 90),
            codex=self.reading(80, 76, week_days=6),
            gemini=self.reading(80, 80, week_days=None),
            agy_claude_gpt=self.reading(1, 90),
        )
        self.assertEqual(self.bags(self.choose("implementar")), ["codex"])

        # Reserva previa baja la semana usada en la comparación.
        self.quota(
            claude_personal=self.reading(10, 90),
            codex=self.reading(99, 50, week_days=3),
            gemini=self.reading(80, 49, week_days=3),
            agy_claude_gpt=self.reading(1, 90),
        )
        self.add_line(evento="reserva", id="r-cx", bolsa="codex", nivel="medio", clase="rutina")
        # codex queda en 50 - 3 = 47 (< 49 de gemini)
        self.assertEqual(self.bags(self.choose("implementar")), ["gemini"])

        # Empate: orden de reparto.json (limpia la reserva previa del subtest anterior).
        (self.state / "despachos.jsonl").unlink(missing_ok=True)
        ren = iso(days=3)
        raw = {k.replace("_", "-"): {"buena": {"hora": iso(minutes=-1), "ventanas": {
            "5h": {"libre": 90, "renueva": iso(hours=2)},
            "semana": {"libre": 80, "renueva": ren}}}, "intento": {"hora": iso(minutes=-1), "codigo": "ok"}}
            for k in ("codex", "gemini", "agy_claude_gpt")}
        raw["claude-personal"] = self.reading(10, 90)
        (self.control / "cuotas.json").write_text(json.dumps({"version": 1, "bolsas": raw}))
        self.assertEqual(self.bags(self.choose("implementar")), ["codex"])

    def test_scenario_concilio_comun_and_order_kept(self):
        # Escenario Concilio común (REQ-4): Codex 50 % y Claude personal 60 % -> Claude personal y Gemini.
        self.full(codex=50, claude_personal=60, gemini=60, agy_claude_gpt=60)
        self.assertCountEqual(self.bags(self.choose("concilio")), ["claude-personal", "gemini"])
        # Orden de concilios no cambia: con Codex en 79 % sigue saliendo Codex + Gemini, aunque agy tenga más margen.
        self.quota(
            claude_personal=self.reading(60, 90, week_days=1),
            codex=self.reading(79, 13, week_days=6),
            gemini=self.reading(60, 20, week_days=6),
            agy_claude_gpt=self.reading(60, 95, week_days=1),
        )
        self.assertEqual(self.bags(self.choose("concilio")), ["codex", "gemini"])

    def test_scenario_fijado(self):
        # Escenario Fijado (REQ-5): Codex con 50 % no sale, no sustituye y dice cuándo se renueva.
        self.full(codex=50, claude_personal=90, gemini=90)
        refused = self.choose("implementar", "--modelo", "gpt-6.2-sol", "--esfuerzo", "medium",
                              "--fijado-por", "denis", rc=3)
        self.assertEqual(refused["codigo"], "sin_cuota")
        self.assertIn("codex", refused["mensaje"])
        self.assertIn(refused["renueva"]["hora"], refused["mensaje"])
        self.assertIn("codex 5h 50 % < 79 %", refused["mensaje"])

    def test_scenario_cruzada_and_pairing_rules(self):
        # Escenario Cruzada (REQ-6, REQ-7)
        astra = ("--modelo", "gpt-6.3-astra", "--esfuerzo", "max", "--fijado-por", "denis")
        self.orca(screen=CODEX_SCREEN)
        self.full(codex=(44, 90))
        refused = self.choose("arquitectura", *astra, rc=3)
        self.assertEqual(refused["codigo"], "pregunta")
        self.assertIn("34 %", refused["cuerpo"])
        self.assertIn("6 %", refused["cuerpo"])
        self.assertEqual(self.lines(), [])

        self.full(codex=(45, 7))
        self.assertEqual(self.bags(self.choose("arquitectura", *astra)), ["codex"])
        self.full(codex=(90, 6))
        self.assertEqual(self.choose("arquitectura", *astra, rc=3)["codigo"], "pregunta")

        # Primera parte descuenta 34 / 6 -> quedan 56 / 84.
        self.full(codex=(90, 90))
        self.dispatch("arquitectura", *astra)
        self.assertEqual(self.lines("reserva")[-1]["clase"], "cruzada_1")
        self.assertEqual(self.lines("reserva")[-1]["run"], "run_1")
        cx = json.loads(self.run_cli("cuotas", "--json").stdout)["bolsas"]["codex"]
        self.assertEqual(cx["ventanas"]["5h"]["libre"], 56)
        self.assertEqual(cx["ventanas"]["semana"]["libre"], 84)

        # Segunda parte en el mismo run sale con 30 % (nueva lectura: pide 11 / 1, con 10 no, descuenta 11 / 1).
        (self.state / "despachos.jsonl").write_text(
            "".join(json.dumps({**r, "hora": iso(minutes=-10)}) + "\n" for r in self.lines()))
        self.full(codex=(10, 90))
        self.assertEqual(self.choose("arquitectura", *astra, rc=3)["codigo"], "pregunta")
        self.full(codex=(30, 1))
        self.dispatch("arquitectura", *astra)
        self.assertEqual(self.lines("reserva")[-1]["clase"], "cruzada_2")
        cx = json.loads(self.run_cli("cuotas", "--json").stdout)["bolsas"]["codex"]
        self.assertEqual(cx["ventanas"]["5h"]["libre"], 19)
        self.assertEqual(cx["ventanas"]["semana"]["libre"], 0)

        # Tercera cruzada en el mismo run vuelve a ser primera (pide 45).
        self.full(codex=(30, 90))
        self.assertEqual(self.choose("arquitectura", *astra, rc=3)["codigo"], "pregunta")

    def test_cruzada_claude_personal_does_not_add_weekly_margin(self):
        # REQ-6: cruzada en Claude personal pide 21 / 1.4 (descuenta 15 / 0.9); segunda 6 / 0.5; consulta 6 / 0.5.
        fable = ("--modelo", "claude-fable-5-2", "--esfuerzo", "max", "--fijado-por", "denis")
        self.full(claude_personal=(20, 90))
        self.assertEqual(self.choose("arquitectura", *fable, rc=3)["codigo"], "pregunta")
        self.full(claude_personal=(21, 1.3))
        self.assertEqual(self.choose("arquitectura", *fable, rc=3)["codigo"], "pregunta")
        self.full(claude_personal=(21, 1.4))
        self.dispatch("arquitectura", *fable)
        cl = json.loads(self.run_cli("cuotas", "--json").stdout)["bolsas"]["claude-personal"]
        self.assertEqual(cl["ventanas"]["5h"]["libre"], 6)
        self.assertEqual(cl["ventanas"]["semana"]["libre"], 0.5)
        self.dispatch("arquitectura", *fable)
        self.assertEqual(self.lines("reserva")[-1]["clase"], "cruzada_2")
        cl = json.loads(self.run_cli("cuotas", "--json").stdout)["bolsas"]["claude-personal"]
        self.assertEqual(cl["ventanas"]["5h"]["libre"], 0)
        self.assertEqual(cl["ventanas"]["semana"]["libre"], 0)

    def test_cruzada_other_run_annulled_and_retry_semantics(self):
        # REQ-6: otro run, anulada, sin run conocido y --retry-of.
        astra = ("--modelo", "gpt-6.3-astra", "--esfuerzo", "max", "--fijado-por", "denis")
        # Primera en run_otro no hace segunda a run_1.
        self.add_line(evento="reserva", id="r-other", bolsa="codex", nivel="tope",
                      clase="cruzada_1", run="run_otro", hora=iso(minutes=-10))
        self.full(codex=(30, 90))
        self.assertEqual(self.choose("arquitectura", *astra, rc=3)["codigo"], "pregunta")

        # Primera anulada no cuenta.
        self.add_line(evento="reserva", id="r-annul", bolsa="codex", nivel="tope",
                      clase="cruzada_1", run="run_1", hora=iso(minutes=-10))
        self.add_line(evento="anulada", id="r-annul")
        self.assertEqual(self.choose("arquitectura", *astra, rc=3)["codigo"], "pregunta")

        # Primera fallida relanzada con --retry-of vuelve a ser primera y la reemplaza.
        self.full(codex=(90, 90))
        self.orca(screen=CODEX_SCREEN, start={"ok": False, "result": {"dispatchId": "ctx_f1", "taskId": "task_a",
                                                                     "state": "failed"}}, start_rc=1)
        self.dispatch("arquitectura", *astra, rc=1)
        self.assertEqual(self.lines("reserva")[-1]["clase"], "cruzada_1")
        # Nueva lectura para relanzar sin que el descuento de ctx_f1 (34) deje a Codex bajo 45.
        (self.state / "despachos.jsonl").write_text(
            "".join(json.dumps({**r, "hora": iso(minutes=-10)}) + "\n" for r in self.lines()))
        self.full(codex=(90, 90))
        self.orca(screen=CODEX_SCREEN, start={"ok": True, "result": {"dispatchId": "ctx_f2", "taskId": "task_a",
                                                                     "state": "ready"}})
        self.dispatch("arquitectura", *astra, "--task", "task_a", "--retry-of", "ctx_f1")
        self.assertEqual(self.lines("reserva")[-1]["clase"], "cruzada_1")
        # Ahora la siguiente es cruzada_2; al fallar y relanzarla vuelve a ser cruzada_2.
        self.orca(screen=CODEX_SCREEN, start={"ok": False, "result": {"dispatchId": "ctx_s1", "taskId": "task_b",
                                                                     "state": "failed"}}, start_rc=1)
        self.dispatch("arquitectura", *astra, rc=1)
        self.assertEqual(self.lines("reserva")[-1]["clase"], "cruzada_2")
        self.orca(screen=CODEX_SCREEN, start={"ok": True, "result": {"dispatchId": "ctx_s2", "taskId": "task_b",
                                                                     "state": "ready"}})
        self.dispatch("arquitectura", *astra, "--task", "task_b", "--retry-of", "ctx_s1")
        self.assertEqual(self.lines("reserva")[-1]["clase"], "cruzada_2")
        # Después del par completo (primera reemplazada + segunda reemplazada), la siguiente vuelve a ser primera.
        self.full(codex=(30, 90))
        self.assertEqual(self.choose("arquitectura", *astra, rc=3)["codigo"], "pregunta")

    def test_cruzada_without_known_run_is_first_part(self):
        # REQ-6: sin run conocido, es primera.
        astra = ("--modelo", "gpt-6.3-astra", "--esfuerzo", "max", "--fijado-por", "denis")
        self.add_line(evento="reserva", id="r-prev", bolsa="codex", nivel="tope",
                      clase="cruzada_1", run=None)
        fake = (self.bin / "orca").read_text().replace(
            'if cmd == "orchestration run-current":\n    out({"ok": True, "result": {"runId": "run_1"}})',
            'if cmd == "orchestration run-current":\n    out({"ok": False, "error": {"code": "no_run"}}, 1)')
        self.script("orca", fake)
        self.full(codex=(30, 90))
        self.assertEqual(self.choose("arquitectura", *astra, rc=3)["codigo"], "pregunta")

    def test_run_current_called_before_lock(self):
        # REQ-6: run_actual() se llama antes de tomar el candado.
        fake = (self.bin / "orca").read_text().replace(
            'if cmd == "orchestration run-current":',
            'if cmd == "orchestration run-current":\n'
            '    import fcntl\n'
            '    lp = Path(os.environ["HOME"]) / ".local/state/supervisar/despachos.lock"\n'
            '    lp.parent.mkdir(parents=True, exist_ok=True)\n'
            '    with open(lp, "a") as lf:\n'
            '        fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)\n')
        self.script("orca", fake)
        self.full()
        self.dispatch("implementar")

    def test_scenario_bajar_warns_for_concilio_and_revision(self):
        # Escenario Bajar (REQ-10)
        self.full(claude_personal=1, codex=1, gemini=17, agy_claude_gpt=1)
        conc = self.choose("concilio")
        self.assertEqual([(e["bolsa"], e["nivel"]) for e in conc["elecciones"]], [("gemini", "bajo")])
        self.assertTrue(any("bajo" in a for a in conc["avisos"]), conc["avisos"])

        rev = self.choose("revision")
        self.assertEqual([(e["bolsa"], e["nivel"]) for e in rev["elecciones"]], [("gemini", "bajo")])
        self.assertTrue(any("bajo" in a for a in rev["avisos"]), rev["avisos"])

        chico = self.choose("concilio-chico")
        self.assertFalse(any("bajo" in a for a in chico["avisos"]), chico["avisos"])

    def test_scenario_otra_familia_adversario(self):
        # Escenario Otra familia (REQ-12)
        self.add_line(evento="despacho", despacho="ctx_imp1", tarea="t_imp1", paso="task_p",
                      tipo="implementar", bolsa="claude-personal")
        self.full(claude_personal=60, codex=60, gemini=60, agy_claude_gpt=60)
        # Gemini alcanza y evita familia claude (claude-personal y agy-claude-gpt).
        adv = self.choose("adversario", "--parent", "task_p")
        self.assertEqual(self.bags(adv), ["gemini"])
        self.assertEqual(adv["avisos"], [])

        # Si solo llega Claude personal (codex < 76, gemini < 20, agy excluida), sale Claude y avisa.
        self.full(claude_personal=60, codex=60, gemini=10, agy_claude_gpt=60)
        adv = self.choose("adversario", "--parent", "task_p")
        self.assertEqual(self.bags(adv), ["claude-personal"])
        self.assertTrue(adv["avisos"])

        # Lectura desconocida en otra familia no alcanza para evitar el fallback.
        self.full(claude_personal=60, codex=60, gemini=lectura(90, age=1200), agy_claude_gpt=60)
        adv = self.choose("adversario", "--parent", "task_p")
        self.assertEqual(self.bags(adv), ["claude-personal"])
        self.assertTrue(adv["avisos"])

        # agy-claude-gpt como autor excluye a claude-personal y agy-claude-gpt.
        self.add_line(evento="despacho", despacho="ctx_agy", tarea="t_agy", paso="task_agy_p",
                      tipo="implementar", bolsa="agy-claude-gpt")
        self.full(claude_personal=60, codex=60, gemini=60, agy_claude_gpt=60)
        self.assertEqual(self.bags(self.choose("adversario", "--parent", "task_agy_p")), ["gemini"])

        # Dos autores (Sonnet y Codex): excluye claude y gpt -> sale gemini.
        self.add_line(evento="despacho", despacho="ctx_cx", tarea="t_cx", paso="task_p",
                      tipo="implementar", bolsa="codex")
        self.full(claude_personal=60, codex=90, gemini=60, agy_claude_gpt=60)
        self.assertEqual(self.bags(self.choose("adversario", "--parent", "task_p")), ["gemini"])

        # Sin autor registrado supone Claude y el motivo lo dice.
        self.full(claude_personal=60, codex=60, gemini=60, agy_claude_gpt=60)
        sin = self.choose("adversario", "--parent", "task_desconocido")
        self.assertEqual(self.bags(sin), ["gemini"])
        self.assertIn("claude", sin["elecciones"][0]["motivo"].lower())
        self.assertIn("autor", sin["elecciones"][0]["motivo"].lower())

        # Modelo fijado de la familia del autor: no se sustituye y avisa.
        self.full(claude_personal=60, codex=60, gemini=60, agy_claude_gpt=60)
        fijo = self.choose("adversario", "--parent", "task_p",
                           "--modelo", "claude-sonnet-5-6", "--esfuerzo", "medium", "--fijado-por", "denis")
        self.assertEqual(self.bags(fijo), ["claude-personal"])
        self.assertTrue(fijo["avisos"])

    def test_adversario_retry_inherits_paso_from_last_task_line(self):
        # REQ-12: relanzar con --task hereda paso de la última línea de esa tarea; reserva y despacho guardan paso.
        self.add_line(evento="despacho", despacho="ctx_imp", tarea="t_imp", paso="task_p",
                      tipo="implementar", bolsa="claude-personal")
        self.full(claude_personal=60, codex=60, gemini=60, agy_claude_gpt=60)
        self.dispatch("adversario", "--parent", "task_p")
        self.assertEqual(self.lines("reserva")[-1]["paso"], "task_p")
        self.assertEqual(self.lines("despacho")[-1]["paso"], "task_p")
        self.assertEqual(self.lines("despacho")[-1]["bolsa"], "gemini")

        # Relanzar con --task task_1 (sin --parent) hereda paso task_p y vuelve a evitar claude.
        self.dispatch("adversario", "--task", "task_1", "--retry-of", self.lines("despacho")[-1]["despacho"])
        self.assertEqual(self.lines("reserva")[-1]["paso"], "task_p")
        self.assertEqual(self.lines("despacho")[-1]["paso"], "task_p")
        self.assertEqual(self.lines("despacho")[-1]["bolsa"], "gemini")

    def test_fixed_model_and_reused_terminal_use_model_level(self):
        # REQ-1, REQ-2: modelo fijado o terminal reusada se cobran y reservan por el nivel del modelo.
        self.orca(screen=CODEX_SCREEN)

        # Hacia arriba: implementar (medio) fijado en gpt-6.2-sol high -> alto (pide 90/15, descuenta 28/5).
        sol_high = ("--modelo", "gpt-6.2-sol", "--esfuerzo", "high", "--fijado-por", "denis")
        for free in ((79, 13), (89, 90)):
            self.full(codex=free)
            refused = self.choose("implementar", *sol_high, rc=3)
            self.assertEqual(refused["codigo"], "sin_cuota")
            self.assertIn("90 %", refused["mensaje"])
        self.full(codex=(90, 15))
        self.assertEqual(self.choose("implementar", *sol_high)["elecciones"][0]["nivel"], "alto")
        self.full(codex=(90, 50))
        self.dispatch("implementar", *sol_high)
        self.assertEqual(self.lines("reserva")[-1]["nivel"], "alto")
        self.assertEqual(self.lines("despacho")[-1]["nivel"], "alto")
        cx = json.loads(self.run_cli("cuotas", "--json").stdout)["bolsas"]["codex"]
        self.assertEqual((cx["ventanas"]["5h"]["libre"], cx["ventanas"]["semana"]["libre"]), (62, 45))

        # Siguiente: gpt-6.2-sol xhigh -> alto.
        (self.state / "despachos.jsonl").unlink(missing_ok=True)
        sol_xhigh = ("--modelo", "gpt-6.2-sol", "--esfuerzo", "xhigh", "--fijado-por", "denis")
        self.full(codex=(89, 90))
        self.assertEqual(self.choose("implementar", *sol_xhigh, rc=3)["codigo"], "sin_cuota")
        self.full(codex=(90, 15))
        self.assertEqual(self.choose("implementar", *sol_xhigh)["elecciones"][0]["nivel"], "alto")
        self.full(codex=(90, 50))
        self.dispatch("implementar", *sol_xhigh)
        self.assertEqual(self.lines("reserva")[-1]["nivel"], "alto")
        cx = json.loads(self.run_cli("cuotas", "--json").stdout)["bolsas"]["codex"]
        self.assertEqual((cx["ventanas"]["5h"]["libre"], cx["ventanas"]["semana"]["libre"]), (62, 45))

        # Hacia abajo: implementar (medio) fijado en gpt-6.2-sol low -> bajo (pide 73/12, descuenta 11/2).
        (self.state / "despachos.jsonl").unlink(missing_ok=True)
        sol_low = ("--modelo", "gpt-6.2-sol", "--esfuerzo", "low", "--fijado-por", "denis")
        self.full(codex=(72, 90))
        self.assertEqual(self.choose("implementar", *sol_low, rc=3)["codigo"], "sin_cuota")
        self.full(codex=(73, 12))
        self.assertEqual(self.choose("implementar", *sol_low)["elecciones"][0]["nivel"], "bajo")
        self.full(codex=(90, 50))
        self.dispatch("implementar", *sol_low)
        self.assertEqual(self.lines("reserva")[-1]["nivel"], "bajo")
        cx = json.loads(self.run_cli("cuotas", "--json").stdout)["bolsas"]["codex"]
        self.assertEqual((cx["ventanas"]["5h"]["libre"], cx["ventanas"]["semana"]["libre"]), (79, 48))

        # Mismo par en varios niveles (agy-claude-gpt claude-opus-5-5-medium en bajo y medio):
        # conserva el del tipo si está; si no, el más bajo.
        opus_med = ("--modelo", "claude-opus-5-5-medium", "--fijado-por", "denis")
        self.full(agy_claude_gpt=(90, 90))
        for tipo, esperado in (("arreglo", "bajo"), ("implementar", "medio"), ("corto", "bajo")):
            with self.subTest(tipo=tipo):
                self.assertEqual(self.choose(tipo, *opus_med)["elecciones"][0]["nivel"], esperado)

        # Par que no está en la bolsa sigue con el nivel del tipo.
        (self.state / "despachos.jsonl").unlink(missing_ok=True)
        raro = ("--modelo", "gpt-6.2-sol", "--esfuerzo", "minimal", "--fijado-por", "denis")
        self.full(codex=(78, 90))
        self.assertEqual(self.choose("implementar", *raro, rc=3)["codigo"], "sin_cuota")
        self.full(codex=(79, 13))
        self.assertEqual(self.choose("implementar", *raro)["elecciones"][0]["nivel"], "medio")

        # Terminal reusada con modelo alto para tarea media -> alto en cuota, espera, reserva y descuento.
        (self.state / "despachos.jsonl").unlink(missing_ok=True)
        self.full(claude_personal=1, codex=(90, 90))
        self.dispatch("corto", sonnet=False)
        self.full(codex=(89, 90))
        self.dispatch("implementar", "--terminal", "term_agent", worktrees=0, rc=3)
        self.assertEqual(self.lines("espera")[-1]["nivel"], "alto")
        (self.state / "despachos.jsonl").write_text(
            "".join(json.dumps({**r, "hora": iso(minutes=-10)}) + "\n" for r in self.lines()))
        self.full(codex=(90, 50))
        self.dispatch("implementar", "--terminal", "term_agent", worktrees=0)
        self.assertEqual(self.lines("reserva")[-1]["nivel"], "alto")
        self.assertEqual(self.lines("despacho")[-1]["nivel"], "alto")
        cx = json.loads(self.run_cli("cuotas", "--json").stdout)["bolsas"]["codex"]
        self.assertEqual((cx["ventanas"]["5h"]["libre"], cx["ventanas"]["semana"]["libre"]), (62, 45))

    def test_adversario_motivo_reflects_whether_family_was_avoided(self):
        # REQ-12: «evita familia …» solo cuando la evitó; si salió por familia del autor, el motivo lo dice.
        self.add_line(evento="despacho", despacho="ctx_imp1", tarea="t_imp1", paso="task_p",
                      tipo="implementar", bolsa="claude-personal")

        # Primer camino: evita claude eligiendo gemini con cuota confirmada.
        self.full(claude_personal=60, codex=60, gemini=60, agy_claude_gpt=60)
        adv = self.choose("adversario", "--parent", "task_p")["elecciones"][0]
        self.assertEqual(adv["bolsa"], "gemini")
        self.assertIn("evita familia claude", adv["motivo"])
        self.assertNotIn("familia del autor", adv["motivo"])

        # Segundo camino con fallback a la familia del autor: lo dice en motivo y en el registro, sin «evita familia».
        self.full(claude_personal=60, codex=60, gemini=10, agy_claude_gpt=60)
        fallback = self.choose("adversario", "--parent", "task_p")
        self.assertEqual(self.bags(fallback), ["claude-personal"])
        motivo = fallback["elecciones"][0]["motivo"]
        self.assertIn("familia del autor (claude)", motivo)
        self.assertIn("ninguna otra tenía cuota confirmada", motivo)
        self.assertNotIn("evita familia", motivo)
        self.dispatch("adversario", "--parent", "task_p")
        self.assertEqual(self.lines("despacho")[-1]["motivo"], motivo)

        # Segundo camino eligiendo otra familia con lectura desconocida: sí la evitó.
        self.full(claude_personal=1, codex=1, gemini=lectura(90, age=1200), agy_claude_gpt=1)
        desc = self.choose("adversario", "--parent", "task_p")
        self.assertEqual(self.bags(desc), ["gemini"])
        self.assertTrue(desc["avisos"])
        self.assertIn("evita familia claude", desc["elecciones"][0]["motivo"])
        self.assertNotIn("familia del autor", desc["elecciones"][0]["motivo"])

        # Sin autor registrado y fallback a claude-personal: supone claude y tampoco dice «evita familia».
        self.full(claude_personal=60, codex=60, gemini=10, agy_claude_gpt=60)
        sin = self.choose("adversario", "--parent", "task_sin_autor")["elecciones"][0]
        self.assertEqual(sin["bolsa"], "claude-personal")
        self.assertIn("familia del autor (claude)", sin["motivo"])
        self.assertIn("sin autor registrado, supone familia claude", sin["motivo"])
        self.assertNotIn("evita familia", sin["motivo"])

    def test_consulta_claude_personal_does_not_add_weekly_margin(self):
        # REQ-6: consulta en Claude personal pide y descuenta 6 / 0.5, sin sumar el 10 % semanal.
        fable = ("--modelo", "claude-fable-5-2", "--esfuerzo", "high", "--fijado-por", "denis")
        self.full(claude_personal=(6, 0.4))
        self.assertEqual(self.choose("arquitectura", *fable, rc=3)["codigo"], "pregunta")
        self.full(claude_personal=(6, 0.5))
        self.dispatch("arquitectura", *fable)
        self.assertEqual(self.lines("reserva")[-1]["clase"], "consulta")
        cl = json.loads(self.run_cli("cuotas", "--json").stdout)["bolsas"]["claude-personal"]
        self.assertEqual(cl["ventanas"]["5h"]["libre"], 0)
        self.assertEqual(cl["ventanas"]["semana"]["libre"], 0)

    def test_table_shows_spec_minimums_and_provisional_markers(self):
        table = self.run_cli("tabla").stdout
        for text in ("24 / 10", "73 / 12", "79 / 13", "90 / 15", "62 / 10",
                     "cruzada", "segunda parte", "consulta", "(p)", "familias"):
            self.assertIn(text, table)


class ReservaIntegridadTests(Base):
    def add_line(self, **fields):
        self.state.mkdir(parents=True, exist_ok=True)
        fields.setdefault("hora", iso(minutes=0))
        with (self.state / "despachos.jsonl").open("a") as f:
            f.write(json.dumps(fields) + "\n")

    def codex_reading(self, five=90, week=90, *, age=1, five_renueva=None, week_renueva=None,
                      omit_5h=False, omit_semana=False):
        ventanas = {}
        if not omit_5h:
            ventanas["5h"] = {"libre": five, "renueva": iso(hours=2) if five_renueva is None else five_renueva}
        if not omit_semana:
            ventanas["semana"] = {"libre": week, "renueva": iso(days=3) if week_renueva is None else week_renueva}
        return {"buena": {"hora": iso(minutes=-age), "ventanas": ventanas},
                "intento": {"hora": iso(minutes=-age), "codigo": "ok"}}

    def reservar(self, rc=0, proyecto=None):
        dest = str(self.repo if proyecto is None else proyecto)
        res = self.run_cli("reservar", "--para", "integridad", "--proyecto", dest, "--json")
        self.assertEqual(res.returncode, rc, res.stderr + res.stdout)
        return json.loads(res.stdout)

    def cerrar(self, rid, resultado, rc=0):
        res = self.run_cli("cerrar", "--id", rid, "--resultado", resultado, "--json")
        self.assertEqual(res.returncode, rc, res.stderr + res.stdout)
        return json.loads(res.stdout)

    def test_reservar_success_contract_and_libre_without_new_reservation(self):
        # REQ-8: claves exactas de salida 0; libre descuenta reservas previas, sin contar la nueva.
        self.quota(codex=self.codex_reading(90, 50))
        self.add_line(evento="reserva", id="w1", bolsa="codex", nivel="medio", clase="rutina", hora=iso(minutes=0))
        out = self.reservar(rc=0)
        self.assertEqual(set(out), {"ok", "id", "bolsa", "modelo", "esfuerzo", "libre", "leida"})
        self.assertIs(out["ok"], True)
        self.assertTrue(out["id"])
        self.assertEqual((out["bolsa"], out["modelo"], out["esfuerzo"]), ("codex", "gpt-6.3-astra", "high"))
        self.assertEqual(set(out["libre"]), {"5h", "semana"})
        self.assertEqual(set(out["libre"]["5h"]), {"libre", "renueva"})
        self.assertEqual(set(out["libre"]["semana"]), {"libre", "renueva"})
        self.assertEqual(out["libre"]["5h"]["libre"], 73)
        self.assertEqual(out["libre"]["semana"]["libre"], 47)
        self.assertTrue(out["leida"])
        [r] = [x for x in self.lines("reserva") if x["id"] == out["id"]]
        self.assertEqual(r["clase"], "integridad")
        self.assertEqual(r["bolsa"], "codex")
        self.assertEqual(r["vence"], out["libre"]["5h"]["renueva"])
        self.assertNotIn("nivel", r)

    def test_reservar_threshold_edges(self):
        # REQ-8: bordes 62/61 en 5h y 10/9 en semana.
        for free, ok in (((62, 10), True), ((61, 90), False), ((90, 10), True), ((90, 9), False)):
            with self.subTest(free=free):
                (self.state / "despachos.jsonl").unlink(missing_ok=True)
                self.quota(codex=self.codex_reading(*free))
                out = self.reservar(rc=0 if ok else 3)
                if ok:
                    self.assertIs(out["ok"], True)
                    self.assertEqual(set(out), {"ok", "id", "bolsa", "modelo", "esfuerzo", "libre", "leida"})
                else:
                    self.assertEqual(set(out), {"ok", "codigo", "mensaje", "renueva"})
                    self.assertIs(out["ok"], False)
                    self.assertEqual(out["codigo"], "sin_cuota")
                    self.assertEqual(set(out["renueva"]), {"bolsa", "hora"})
                    self.assertEqual(out["renueva"]["bolsa"], "codex")
                    self.assertTrue(out["renueva"]["hora"])
                    self.assertNotIn("nivel", out)
                    self.assertEqual(self.lines("espera"), [])
                    self.assertEqual(self.lines("reserva"), [])

    def test_two_parts_need_their_two_reservations(self):
        # REQ-12: la segunda reserva ya descuenta la primera (17 / 3): dos partes piden 79 / 13.
        for free, codes in (((79, 13), (0, 0)), ((78, 90), (0, 3)), ((90, 12), (0, 3))):
            with self.subTest(free=free):
                (self.state / "despachos.jsonl").unlink(missing_ok=True)
                self.quota(codex=self.codex_reading(*free))
                for code in codes:
                    self.reservar(rc=code)

    def test_reservar_cuota_desconocida_causes_checked_before_minimum(self):
        # REQ-8: lectura faltante, vieja (incluso baja), falta ventana o renovación vencida -> 3 y cuota_desconocida.
        cases = {
            "missing_file": None,
            "missing_codex": {},
            "stale_low": {"codex": self.codex_reading(10, 2, age=60)},
            "missing_5h": {"codex": self.codex_reading(90, 90, omit_5h=True)},
            "missing_semana": {"codex": self.codex_reading(90, 90, omit_semana=True)},
            "expired_5h_low": {"codex": self.codex_reading(10, 90, five_renueva=iso(minutes=-1))},
            "expired_semana_low": {"codex": self.codex_reading(90, 2, week_renueva=iso(minutes=-1))},
        }
        for name, bolsas in cases.items():
            with self.subTest(name=name):
                (self.state / "despachos.jsonl").unlink(missing_ok=True)
                (self.control / "cuotas.json").unlink(missing_ok=True)
                if bolsas is not None:
                    self.quota(**bolsas)
                out = self.reservar(rc=3)
                self.assertEqual(set(out), {"ok", "codigo", "mensaje", "renueva"})
                self.assertIs(out["ok"], False)
                self.assertEqual(out["codigo"], "cuota_desconocida")
                self.assertIsNone(out["renueva"])
                self.assertNotIn("nivel", out)
                self.assertEqual(self.lines("espera"), [])
                self.assertEqual(self.lines("reserva"), [])

    def test_reservar_write_failure_exits_1_without_id(self):
        # REQ-8: si no se puede anotar, sale 1 sin id y con claves exactas.
        self.quota(codex=self.codex_reading(90, 90))
        self.state.mkdir(parents=True, exist_ok=True)
        (self.state / "despachos.jsonl").mkdir()
        out = self.reservar(rc=1)
        self.assertEqual(set(out), {"ok", "codigo", "mensaje"})
        self.assertIs(out["ok"], False)
        self.assertNotIn("id", out)

    def test_two_concurrent_reservar_only_one_fits_and_annul_frees_space(self):
        # REQ-8: dos procesos reservar simultáneos con lugar para uno (65/90 -> 65-17=48 < 62).
        self.quota(codex=self.codex_reading(65, 90))
        slow = self.root / "lento_reservar.py"
        slow.write_text(
            "import importlib.machinery, importlib.util, sys, time\n"
            f"loader = importlib.machinery.SourceFileLoader('r', {str(REPARTIR)!r})\n"
            "r = importlib.util.module_from_spec(importlib.util.spec_from_loader('r', loader))\n"
            "loader.exec_module(r)\n"
            "read = r.Cuotas.__init__\n"
            "r.Cuotas.__init__ = lambda self, datos: (read(self, datos), time.sleep(1))[0]\n"
            "sys.exit(r.main())\n")
        cmd = [sys.executable, "-B", str(slow), "reservar", "--para", "integridad",
               "--proyecto", str(self.repo), "--json"]
        procs = [subprocess.Popen(cmd, cwd=self.repo, env=self.env, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True) for _ in range(2)]
        results = []
        for p in procs:
            out, _ = p.communicate(timeout=30)
            results.append((p.returncode, json.loads(out)))
        self.assertEqual(sorted(rc for rc, _ in results), [0, 3])
        winner = next(out for rc, out in results if rc == 0)
        loser = next(out for rc, out in results if rc == 3)
        self.assertEqual(loser["codigo"], "sin_cuota")
        self.assertEqual(len(self.lines("reserva")), 1)
        self.assertEqual(self.lines("espera"), [])
        # Anular la primera libera el lugar para otra.
        self.cerrar(winner["id"], "anulada", rc=0)
        second = self.reservar(rc=0)
        self.assertNotEqual(second["id"], winner["id"])

    def test_discount_table_states(self):
        # REQ-8: abierta con lectura nueva; abierta vencida (con vence y sin vence);
        # terminada hasta la primera lectura posterior al cierre; anulada nada.
        def codex_free():
            return json.loads(self.run_cli("cuotas", "--json").stdout)["bolsas"]["codex"]["ventanas"]

        # 1. Abierta descuenta aunque haya lectura posterior.
        self.quota(codex=self.codex_reading(90, 50, age=10))
        rid = self.reservar(rc=0)["id"]
        self.quota(codex=self.codex_reading(90, 50, age=1))
        w = codex_free()
        self.assertEqual((w["5h"]["libre"], w["semana"]["libre"]), (73, 47))

        # 2. Anulada deja de descontar enseguida.
        self.cerrar(rid, "anulada", rc=0)
        w = codex_free()
        self.assertEqual((w["5h"]["libre"], w["semana"]["libre"]), (90, 50))

        # 3. Abierta y vencida (vence pasado) no descuenta.
        (self.state / "despachos.jsonl").unlink(missing_ok=True)
        self.add_line(evento="reserva", id="exp-v", bolsa="codex", clase="integridad",
                      hora=iso(minutes=-30), vence=iso(minutes=-1))
        self.quota(codex=self.codex_reading(90, 50, age=1))
        w = codex_free()
        self.assertEqual((w["5h"]["libre"], w["semana"]["libre"]), (90, 50))

        # 4. Abierta sin vence: descuenta antes de 5h, vencida después de 5h.
        (self.state / "despachos.jsonl").unlink(missing_ok=True)
        self.add_line(evento="reserva", id="sin-v-ok", bolsa="codex", clase="integridad",
                      hora=iso(hours=-4))
        w = codex_free()
        self.assertEqual((w["5h"]["libre"], w["semana"]["libre"]), (73, 47))
        (self.state / "despachos.jsonl").unlink(missing_ok=True)
        self.add_line(evento="reserva", id="sin-v-exp", bolsa="codex", clase="integridad",
                      hora=iso(hours=-5, minutes=-1))
        w = codex_free()
        self.assertEqual((w["5h"]["libre"], w["semana"]["libre"]), (90, 50))

        # 5. Terminada descuenta hasta la primera lectura posterior al cierre.
        (self.state / "despachos.jsonl").unlink(missing_ok=True)
        self.add_line(evento="reserva", id="term-1", bolsa="codex", clase="integridad",
                      hora=iso(minutes=-12), vence=iso(hours=2))
        self.add_line(evento="terminada", id="term-1", hora=iso(minutes=-5))
        # Lectura anterior al cierre (-8 < -5): sigue descontando.
        self.quota(codex=self.codex_reading(90, 50, age=8))
        w = codex_free()
        self.assertEqual((w["5h"]["libre"], w["semana"]["libre"]), (73, 47))
        # Lectura igual al cierre (-5 == -5): sigue descontando.
        cierre_hora = self.lines("terminada")[0]["hora"]
        (self.control / "cuotas.json").write_text(json.dumps({"version": 1, "bolsas": {
            "codex": {"buena": {"hora": cierre_hora, "ventanas": {
                "5h": {"libre": 90, "renueva": iso(hours=2)},
                "semana": {"libre": 50, "renueva": iso(days=3)}}},
                "intento": {"hora": cierre_hora, "codigo": "ok"}}}}))
        w = codex_free()
        self.assertEqual((w["5h"]["libre"], w["semana"]["libre"]), (73, 47))
        # Lectura posterior al cierre (-2 > -5): deja de descontar.
        self.quota(codex=self.codex_reading(90, 50, age=2))
        w = codex_free()
        self.assertEqual((w["5h"]["libre"], w["semana"]["libre"]), (90, 50))

        # 6. Con lectura vieja sigue sin descontar.
        self.add_line(evento="reserva", id="abierta-vieja", bolsa="codex", clase="integridad",
                      hora=iso(minutes=-10), vence=iso(hours=2))
        self.quota(codex=self.codex_reading(90, 50, age=60))
        w = codex_free()
        self.assertEqual((w["5h"]["libre"], w["semana"]["libre"]), (90, 50))

    def test_cerrar_contract_idempotency_and_errors(self):
        # REQ-8: cerrar repetido sale 0 sin duplicar línea; desconocido, otro resultado o de worker sale 1;
        # cerrar una reserva ya vencida es válido.
        self.quota(codex=self.codex_reading(90, 90))
        rid = self.reservar(rc=0)["id"]
        closed = self.cerrar(rid, "terminada", rc=0)
        self.assertEqual(set(closed), {"ok", "id"})
        self.assertEqual(closed, {"ok": True, "id": rid})
        self.assertEqual(len(self.lines("terminada")), 1)
        # Repetir mismo resultado: sale 0 y no agrega línea.
        again = self.cerrar(rid, "terminada", rc=0)
        self.assertEqual(again, {"ok": True, "id": rid})
        self.assertEqual(len(self.lines("terminada")), 1)
        # Otro resultado: sale 1.
        other = self.cerrar(rid, "anulada", rc=1)
        self.assertEqual(set(other), {"ok", "codigo", "mensaje"})
        self.assertIs(other["ok"], False)
        self.assertEqual(self.lines("anulada"), [])

        # Anulada repetida sale 0; cambiar a terminada sale 1.
        rid2 = self.reservar(rc=0)["id"]
        self.assertEqual(self.cerrar(rid2, "anulada", rc=0), {"ok": True, "id": rid2})
        self.assertEqual(self.cerrar(rid2, "anulada", rc=0), {"ok": True, "id": rid2})
        self.assertEqual(len(self.lines("anulada")), 1)
        self.assertEqual(set(self.cerrar(rid2, "terminada", rc=1)), {"ok", "codigo", "mensaje"})

        # ID desconocido: sale 1.
        unknown = self.cerrar("no-existe", "terminada", rc=1)
        self.assertEqual(set(unknown), {"ok", "codigo", "mensaje"})

        # Reserva de un worker: sale 1.
        self.add_line(evento="reserva", id="worker-1", bolsa="codex", nivel="medio", clase="rutina")
        worker_err = self.cerrar("worker-1", "anulada", rc=1)
        self.assertEqual(set(worker_err), {"ok", "codigo", "mensaje"})

        # Reserva de integridad ya vencida: cerrarla sale 0.
        self.add_line(evento="reserva", id="old-int", bolsa="codex", clase="integridad",
                      hora=iso(hours=-6), vence=iso(hours=-1))
        self.assertEqual(self.cerrar("old-int", "terminada", rc=0), {"ok": True, "id": "old-int"})

    def test_worker_sees_open_integridad_reservation_in_elegir(self):
        # REQ-8: un worker ve la reserva abierta de integridad en elegir (80 - 17 = 63 < 79).
        self.full(claude_personal=1, codex=(80, 90), gemini=(60, 20), agy_claude_gpt=1)
        self.assertEqual(self.bags(self.choose("implementar", sonnet=False)), ["codex"])
        self.reservar(rc=0)
        chosen = self.choose("implementar", sonnet=False)
        self.assertEqual(self.bags(chosen), ["gemini"])
        self.assertIn("codex 5h 63 % < 79 %", chosen["elecciones"][0]["motivo"])


class AutorDeTareaTests(Base):
    CODEX = ("--modelo", "gpt-6.2-sol", "--esfuerzo", "medium", "--fijado-por", "denis")

    def full_without_discounts(self):
        """Cuotas llenas y leídas después de lo ya reservado, para que Codex siga llegando."""
        if self.lines():
            (self.state / "despachos.jsonl").write_text(
                "".join(json.dumps({**r, "hora": iso(minutes=-10)}) + "\n" for r in self.lines()))
        self.full(codex=(90, 90))

    def author(self, task, tasks=(), **orca):
        """Implementa `task` en Codex con --task; Codex queda con el mayor margen para el adversario."""
        self.full_without_discounts()
        self.orca(screen=CODEX_SCREEN, tasks=list(tasks), start={"ok": True, "result": {
            "dispatchId": f"ctx_{task}", "taskId": task, "state": "ready"}}, **orca)
        return self.dispatch("implementar", "--task", task, *self.CODEX)

    def attack(self, paso):
        self.full_without_discounts()
        return self.bags(self.choose("adversario", "--parent", paso))

    def test_author_with_task_takes_the_parent_from_orca(self):
        self.author("task_imp", [{"id": "task_imp", "parent_id": "task_p"}])
        self.assertEqual(self.lines("despacho")[-1]["paso"], "task_p")
        self.assertEqual(self.lines("reserva")[-1]["paso"], "task_p")
        [call] = self.calls("orchestration task-list")
        self.assertEqual(self.flag(call, "--run"), "run_1")
        self.assertEqual(self.attack("task_p"), ["claude-personal"])

    def test_task_without_parent_is_attacked_by_its_id(self):
        self.author("task_solo", [{"id": "task_solo", "parent_id": None}])
        self.assertIsNone(self.lines("despacho")[-1]["paso"])
        self.assertEqual(self.attack("task_solo"), ["claude-personal"])

    def test_authors_with_parent_and_with_task_both_count(self):
        self.full()
        self.dispatch("implementar", "--parent", "task_p")
        self.author("task_imp", [{"id": "task_imp", "parent_id": "task_p"}])
        self.assertEqual(self.attack("task_p"), ["gemini"])

    def test_known_step_is_not_asked_again_and_null_step_is(self):
        tasks = [{"id": "task_imp", "parent_id": "task_p"}]
        self.author("task_imp", [{"id": "task_imp", "parent_id": None}])
        self.author("task_imp", tasks)  # la línea previa tiene paso nulo: consulta
        self.assertEqual(self.lines("despacho")[-1]["paso"], "task_p")
        self.author("task_imp", tasks)  # ya tiene paso: no consulta
        self.assertEqual(self.lines("despacho")[-1]["paso"], "task_p")
        self.assertEqual(len(self.calls("orchestration task-list")), 2)

    def test_orca_failure_launches_with_null_step_and_warns(self):
        result = self.author("task_imp", tasks_fail=True)
        self.assertIsNone(self.lines("despacho")[-1]["paso"])
        [warning] = [e for e in events(result) if e["operation"] == "orca orchestration task-list"]
        self.assertEqual((warning["level"], warning["code"], warning["codigo_orca"]),
                         ("WARNING", "fallo", "run_not_found"))
        self.assertNotIn("task-list", result.stdout)


class HallazgosDeRevisionTests(Base):
    add_line = ReservaIntegridadTests.add_line
    codex_reading = ReservaIntegridadTests.codex_reading

    def test_dispatch_keeps_retry_of_so_a_replaced_first_part_does_not_count(self):
        astra = ("--modelo", "gpt-6.3-astra", "--esfuerzo", "max", "--fijado-por", "denis")

        def lanzar(despacho, ok, *extra):
            # Las reservas previas quedan antes de la lectura: no descuentan.
            if self.lines():
                (self.state / "despachos.jsonl").write_text(
                    "".join(json.dumps({**r, "hora": iso(minutes=-10)}) + "\n" for r in self.lines()))
            self.full(codex=(90, 90))
            self.orca(screen=CODEX_SCREEN, start={"ok": ok, "result": {
                "dispatchId": despacho, "taskId": "task_a", "state": "ready" if ok else "failed"}},
                start_rc=0 if ok else 1)
            self.dispatch("arquitectura", *astra, *extra, rc=0 if ok else 1)
            return self.lines("reserva")[-1]["clase"]

        self.assertEqual(lanzar("ctx_f1", False), "cruzada_1")
        self.assertEqual(lanzar("ctx_f2", True, "--task", "task_a", "--retry-of", "ctx_f1"), "cruzada_1")
        self.assertEqual(lanzar("ctx_s", True), "cruzada_2")
        self.full(codex=(30, 90))
        self.assertEqual(self.choose("arquitectura", *astra, rc=3)["codigo"], "pregunta")

    def test_two_short_windows_report_the_later_renewal(self):
        corta, larga = iso(hours=2), iso(days=3)
        self.quota(codex=self.codex_reading(1, 1, five_renueva=corta, week_renueva=larga))
        reserva = self.run_cli("reservar", "--para", "integridad", "--proyecto", str(self.repo), "--json")
        self.assertEqual(json.loads(reserva.stdout)["renueva"]["hora"], larga, reserva.stderr)
        fijado = self.choose("implementar", "--modelo", "gpt-6.2-sol", "--esfuerzo", "medium",
                             "--fijado-por", "denis", rc=3)
        self.assertEqual(fijado["renueva"]["hora"], larga)

    def test_adversario_in_the_authors_terminal_warns(self):
        self.full()
        self.dispatch("implementar", "--parent", "task_p")
        out = json.loads(self.dispatch("adversario", "--parent", "task_p", "--terminal", "term_agent",
                                       worktrees=0).stdout)
        self.assertTrue(any("familia del autor (claude)" in a for a in out["avisos"]), out["avisos"])


if __name__ == "__main__":
    unittest.main()
