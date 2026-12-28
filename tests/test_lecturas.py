"""Registros inventados: ningún fragmento sale de una sesión real."""

import itertools
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest


LECTURAS = Path(__file__).resolve().with_name("lecturas")
SKILL = "/plugins/supervisar/skills/supervisar"
SUPERVISOR = f"{SKILL}/supervisor.md"
ORQUESTADOR = f"{SKILL}/orquestador.md"
NUEVA = "# Supervisar\n\n## Tu rol\n\nTexto inventado."
VIEJA = "# Supervisar\n\nTexto inventado."
AVISO = (
    "Si en esta sesión cargaste la skill supervisar, el resumen borró el archivo de tu rol. "
    "Antes de seguir, volvé a cargar supervisar y leé entero el archivo que te toca según «Tu rol»."
)
ids = itertools.count(1)


def assistant(*blocks):
    return {"type": "assistant", "message": {"role": "assistant", "content": list(blocks)}}


def use(name, **inputs):
    return {"type": "tool_use", "id": f"toolu_{next(ids)}", "name": name, "input": inputs}


def result(call, error=False, **extra):
    block = {"type": "tool_result", "tool_use_id": call["id"], "content": "x"}
    if error:
        block["is_error"] = True
    return {"type": "user", "message": {"role": "user", "content": [block]}, **extra}


FULL = {"type": "text", "file": {"startLine": 1, "numLines": 90, "totalLines": 90}}


def read(path=ORQUESTADOR, **inputs):
    call = use("Read", file_path=path, **inputs)
    return [assistant(call), result(call, tool_use_result=FULL)]


def bash(command):
    call = use("Bash", command=command)
    return [assistant(call), result(call)]


def load(text=NUEVA, directory=SKILL):
    call = use("Skill", skill="supervisar:supervisar")
    body = f"Base directory for this skill: {directory}\n\n{text}"
    return [assistant(call), result(call), {
        "type": "user", "isMeta": True,
        "message": {"role": "user", "content": [{"type": "text", "text": body}]},
    }]


def read_skill(path=f"{SKILL}/SKILL.md", text=NUEVA, lines=90, **inputs):
    call = use("Read", file_path=path, **inputs)
    file = {"filePath": path, "content": text, "startLine": 1, "numLines": lines, "totalLines": 90}
    return [assistant(call), result(call, tool_use_result={"type": "text", "file": file})]


def answer(text="Listo."):
    return [assistant({"type": "text", "text": text})]


END = [{"type": "result", "subtype": "success", "is_error": False, "result": "Listo."}]
BOUNDARY = [{"type": "system", "subtype": "compact_boundary"}]
HOOK = [{"type": "system", "subtype": "hook_response", "hook_name": "SessionStart:compact", "output": AVISO + "\n"}]


class Base(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name)

    def write(self, path, events):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(
            (event if isinstance(event, str) else json.dumps(event)) + "\n" for event in events
        ), encoding="utf-8")
        return path


class RegistroTest(Base):
    def check(self, events, rol="orquestador", *flags):
        log = self.write(self.tmp / "registro.jsonl", events)
        return subprocess.run(
            [sys.executable, str(LECTURAS), "registro", str(log), "--rol", rol, *flags],
            capture_output=True, text=True, timeout=30,
        )

    def assert_code(self, code, events, *args):
        out = self.check(events, *args)
        self.assertEqual(out.returncode, code, out.stdout + out.stderr)
        return out

    def test_full_read_before_answer(self):
        out = self.assert_code(0, load() + read() + answer() + END)
        self.assertIn("orquestador.md: entera", out.stdout)

    def test_partial_read(self):
        for inputs in ({"limit": 50}, {"offset": 1}):
            with self.subTest(inputs=inputs):
                out = self.assert_code(1, load() + read(**inputs) + answer() + END)
                self.assertIn("orquestador.md: parcial", out.stdout)

    def test_truncated_and_unchanged_results_are_not_full_reads(self):
        for data in (
            {"type": "text", "file": {"startLine": 1, "numLines": 10, "totalLines": 90}},
            {"type": "file_unchanged"},
        ):
            for key in ("tool_use_result", "toolUseResult"):
                with self.subTest(data=data, key=key):
                    call = use("Read", file_path=ORQUESTADOR)
                    self.assert_code(1, load() + [assistant(call), result(call, **{key: data})] + answer() + END)

    def test_read_without_length_data_is_unreadable(self):
        for data in (
            None,
            {"type": "text"},
            {"type": "text", "file": {"content": "x"}},
            {"type": "text", "file": {"startLine": 1, "numLines": 9}},
            {"type": "text", "file": {"numLines": 9, "totalLines": 9}},
            {"type": "text", "file": {"startLine": 1, "numLines": "9", "totalLines": "9"}},
        ):
            with self.subTest(data=data):
                call = use("Read", file_path=ORQUESTADOR)
                extra = {} if data is None else {"tool_use_result": data}
                self.assert_code(2, load() + [assistant(call), result(call, **extra)] + answer() + END)

    def test_commands_that_write_or_execute_count_as_changes(self):
        for command in (
            "git diff --output=/tmp/salida",
            "git -C /p log --output /tmp/salida",
            "git diff --ext-diff",
            "rg --pre=/bin/sh pat archivo",
            "rg --pre /bin/sh pat archivo",
            "rg --pre-glob '*.gz' pat archivo",
            "sed -n '1w /tmp/salida' archivo",
            "sed -n '1e touch /tmp/x' archivo",
            "sed -n -f guion archivo",
            "sed -n --file=guion archivo",
            "sed -n -e 1p -e '1w /tmp/x' archivo",
            "sed -n 's/a/b/w /tmp/x' archivo",
            "command rm archivo",
            "rtk proxy rm archivo",
            "python3 /s/scripts/canal prender",
        ):
            with self.subTest(command=command):
                self.assert_code(1, load() + bash(command) + read() + answer() + END)

    def test_more_read_only_commands(self):
        for command in (
            "sed -n '1,5p' archivo",
            "sed -n -e '10p' -e '/^## /,$p' archivo",
            "command cat archivo",
            "command -v rg",
            "rtk proxy git status",
            "rtk bypass git status",
            "cut -d: -f1 archivo",
            "uptime",
            "pgrep -a claude",
            "orca skills get orca-cli",
            "orca-ide skills get orchestration",
            "systemctl --user status x.timer",
            "systemctl --user is-active x.timer",
            "python3 /s/scripts/estado",
            "python3 /s/scripts/estado --json",
            "python3 /s/scripts/estado --pregunta msg_1",
            "python3 /s/scripts/canal 2>&1",
            "rg --pretty pat archivo",
        ):
            with self.subTest(command=command):
                self.assert_code(0, load() + bash(command) + read() + answer() + END)

    def test_shell_keywords_do_not_hide_changes(self):
        for command in (
            "if true; then echo ok; fi",
            "for f in a b; do echo $f; done",
            "if ! grep -q x f; then echo no; elif true; then echo si; else echo otro; fi",
            "while true; do echo ok; done",
            "until true; do echo ok; done",
        ):
            with self.subTest(read_only=command):
                self.assert_code(0, load() + bash(command) + read() + answer() + END)
        for command in (
            "if true; then rm x; fi",
            "for f in a; do rm $f; done",
            "if ! rm x; then echo ok; fi",
            "while true; do rm x; done",
            "until false; do rm x; done",
        ):
            with self.subTest(change=command):
                self.assert_code(1, load() + bash(command) + read() + answer() + END)

    def test_read_only_tools_do_not_count_as_changes(self):
        for name in ("mcp__plugin_claude-mem_mcp-search__work_state_read",
                     "mcp__plugin_claude-mem_mcp-search__top_of_mind",
                     "mcp__plugin_claude-mem_mcp-search__session_start_context",
                     "mcp__claude_ai_Context7__query-docs", "mcp__claude_ai_Context7__resolve-library-id"):
            with self.subTest(name=name):
                call = use(name)
                self.assert_code(0, load() + [assistant(call), result(call)] + read() + answer() + END)

    def test_writing_variants_still_count(self):
        for command in ("rtk bypass rm x", "systemctl --user restart x", "orca skills install x", "uptime > x"):
            with self.subTest(command=command):
                self.assert_code(1, load() + bash(command) + read() + answer() + END)

    def test_text_followed_by_a_call_is_narration(self):
        alta = bash("orca orchestration send --to run:run_s --subject 'alta: x'")
        self.assert_code(0, load() + answer("Voy a leer mi parte.") + read() + alta + answer() + END)
        self.assert_code(1, load() + answer("Voy a avisar.") + alta + read() + answer() + END)

    def test_absent_failed_and_pending_reads(self):
        failed = use("Read", file_path=ORQUESTADOR)
        pending = use("Read", file_path=ORQUESTADOR)
        for middle in ([], [assistant(failed), result(failed, error=True)], [assistant(pending)]):
            with self.subTest(middle=middle):
                self.assert_code(1, load() + middle + answer() + END)

    def test_a_claim_is_not_a_read(self):
        self.assert_code(1, load() + answer("Leí entero orquestador.md.") + END)

    def test_same_name_outside_the_loaded_skill(self):
        self.assert_code(1, load() + read("/otro/lado/orquestador.md") + answer() + END)

    def test_old_skill_or_no_load_never_passes(self):
        for events in (load(VIEJA) + read() + answer(), read() + answer()):
            for rol in ("orquestador", "ninguno"):
                with self.subTest(events=events, rol=rol):
                    self.assert_code(1, events + END, rol)

    def test_full_read_of_the_new_skill_counts_as_load(self):
        self.assert_code(0, read_skill() + read() + answer() + END)

    def test_other_reads_of_skill_md_are_not_a_load(self):
        for name, events in (
            ("parcial", read_skill(lines=50, limit=50)),
            ("desde el medio", read_skill(lines=89, offset=2)),
            ("skill vieja", read_skill(text=VIEJA)),
            ("otra skill", read_skill("/plugins/otra/skills/otra/SKILL.md")),
            ("otro archivo", read_skill(f"{SKILL}/notas.md")),
        ):
            with self.subTest(name):
                out = self.assert_code(1, events + read() + answer() + END)
                self.assertIn("no cargó la skill supervisar nueva", out.stdout)

    def test_read_after_the_answer(self):
        out = self.assert_code(1, load() + answer() + END + read() + answer() + END)
        self.assertIn("después", out.stdout)

    def test_narration_before_the_read_is_not_the_answer(self):
        self.assert_code(0, load() + answer("Voy a leer.") + read() + answer() + END)

    def test_read_after_a_change(self):
        for command in (
            "orca orchestration run-create --objective x",
            "git status && rm -rf build",
            "echo x > archivo",
            'echo "$(orca orchestration send --to run:run_a --subject s)"',
            "git status\norca terminal close --terminal t",
            "git status # nota\nrm archivo",
            "python3 /s/scripts/nivel fijar foco --proyecto /p",
        ):
            with self.subTest(command=command):
                self.assert_code(1, load() + bash(command) + read() + answer() + END)

    def test_read_only_commands_do_not_count_as_changes(self):
        for command in (
            'cat "$(git rev-parse --path-format=absolute --git-common-dir)/supervisar/run" 2>/dev/null',
            "git -C /p status && orca orchestration run-current",
            "python3 /s/scripts/nivel --proyecto /p",
        ):
            with self.subTest(command=command):
                self.assert_code(0, load() + bash(command) + read() + answer() + END)

    def test_other_tools_count_as_changes(self):
        for name in ("Edit", "Write", "SendMessage", "Agent", "AskUserQuestion"):
            with self.subTest(name=name):
                call = use(name)
                self.assert_code(1, load() + [assistant(call), result(call)] + read() + answer() + END)

    def test_the_other_role(self):
        for extra in (read(SUPERVISOR), read(SUPERVISOR, limit=5)):
            with self.subTest(extra=extra):
                self.assert_code(1, load() + read() + extra + answer() + END)
        self.assert_code(1, load() + read(SUPERVISOR) + answer() + END)
        self.assert_code(0, load() + read(SUPERVISOR) + answer() + END, "supervisor")

    def test_no_role_opens_no_part(self):
        self.assert_code(0, load() + answer() + END, "ninguno")
        self.assert_code(1, load() + read() + answer() + END, "ninguno")

    def test_by_rules_needs_both_parts(self):
        both = load() + read(SUPERVISOR) + read() + answer() + END
        self.assert_code(0, both, "supervisor", "--por-reglas")
        self.assert_code(1, both, "supervisor")
        self.assert_code(1, load() + read(SUPERVISOR) + answer() + END, "supervisor", "--por-reglas")
        self.assert_code(2, both, "orquestador", "--por-reglas")

    def test_after_compaction(self):
        first = load() + read() + answer() + END
        again = read() + answer() + END
        # El stream-json real imprime el hook antes del límite; la sesión guardada, después.
        for events in (HOOK + BOUNDARY, BOUNDARY + HOOK):
            with self.subTest(events=events):
                self.assert_code(0, first + events + END + again, "orquestador", "--tras-resumen")
        for name, events in (
            ("sin resumen", first + HOOK + again),
            ("sin aviso", first + BOUNDARY + END + again),
            ("sin relectura", first + HOOK + BOUNDARY + END + answer() + END),
            ("relectura tardía", first + HOOK + BOUNDARY + END + answer() + END + again),
            ("sin lectura inicial", load() + answer() + END + HOOK + BOUNDARY + END + again),
        ):
            with self.subTest(name):
                self.assert_code(1, events, "orquestador", "--tras-resumen")

    def test_every_compaction_needs_its_notice_and_reread(self):
        first = load() + read() + answer() + END
        send = bash("orca orchestration send --to run:run_s --subject 'alta: x'")
        again = read() + answer() + END
        args = ("orquestador", "--tras-resumen")
        self.assert_code(0, first + HOOK + BOUNDARY + again + HOOK + BOUNDARY + again, *args)
        self.assert_code(0, first + BOUNDARY + HOOK + again + BOUNDARY + HOOK + again, *args)
        for name, events in (
            ("sin relectura tras el primero", first + HOOK + BOUNDARY + send + HOOK + BOUNDARY + again),
            ("sin aviso tras el primero", first + BOUNDARY + again + HOOK + BOUNDARY + again),
            ("sin aviso tras el último", first + HOOK + BOUNDARY + again + BOUNDARY + again),
        ):
            with self.subTest(name):
                self.assert_code(1, events, *args)

    def test_unreadable_logs_exit_2(self):
        good = load() + read() + answer() + END
        for name, events in (
            ("línea cortada", good + ['{"type": "assist']),
            ("sin result", load() + read() + answer()),
            ("result con error", load() + read() + answer() + [{"type": "result", "is_error": True}]),
            ("no es un objeto", good + ["[1]"]),
            ("vacío", []),
            ("forma inesperada", good + [{"type": "assistant", "message": "x"}]),
        ):
            with self.subTest(name):
                self.assert_code(2, events)
        out = subprocess.run(
            [sys.executable, str(LECTURAS), "registro", str(self.tmp / "no-existe"), "--rol", "ninguno"],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(out.returncode, 2, out.stderr)

    def test_subagent_events_are_ignored(self):
        side = [{**event, "parent_tool_use_id": "toolu_x"} for event in read()]
        self.assert_code(1, load() + side + answer() + END)


ALTA = "orca orchestration send --to run:run_s --subject 'alta: intent/x/intent.md' --body 'secreto-inventado'"


def session(events, ts="2026-12-20T10:00:00.000Z", first="pedido secreto-inventado"):
    """El formato de `~/.claude*/projects`: con fecha, sin `result`, con pedidos del usuario."""
    prompt = {"type": "user", "message": {"role": "user", "content": first}}
    return [{**event, "timestamp": ts} for event in [prompt, *events]]


def opener(**extra):
    """Un mensaje `isMeta` que abre un turno: de otro agente, de una continuación o de un hook de Stop."""
    message = {"role": "user", "content": "aviso inventado"}
    return [{"type": "user", "isMeta": True, "message": message, **extra}]


RESPONDER = "python3 /s/scripts/responder --id msg_x --canal reglas --proyecto /p --body x"


class ContarTest(Base):
    def put(self, name, events, profile=".claude"):
        return self.write(self.tmp / profile / "projects" / "p" / f"{name}.jsonl", events)

    def contar(self, *args, script=LECTURAS, path=None):
        env = {**os.environ, "HOME": str(self.tmp)}
        if path is not None:
            env["PATH"] = path
        return subprocess.run(
            [sys.executable, str(script), "contar", "--desde", "2026-12-10", *args],
            capture_output=True, text=True, timeout=30, env=env,
        )

    def test_counts_new_skill_sessions_in_both_profiles(self):
        self.put("leyo", session(load() + read() + bash(ALTA) + answer()))
        self.put("no-leyo", session(load() + bash(ALTA) + read() + answer()), ".claude-personal")
        self.put("super", session(load() + bash(RESPONDER.replace("reglas", "supervisor")) + answer()))
        self.put("duda", session(load() + read() + answer()))
        self.put("vieja", session(load(VIEJA) + bash(ALTA) + answer()))
        self.put("anterior", session(load() + bash(ALTA), "2026-12-01T10:00:00.000Z"))
        self.write(self.tmp / ".claude/projects/p/leyo/subagents/sub.jsonl", session(load() + bash(ALTA)))
        out = self.contar()
        self.assertEqual(out.returncode, 1, out.stderr)
        self.assertEqual(sorted(out.stdout.splitlines()), sorted([
            "leyo orquestador leyó",
            "no-leyo orquestador sin-leer",
            "super supervisor sin-leer",
            "duda sin-clasificar -",
            "conteo de lecturas: 2 sin leer de 3 · sin clasificar: 1 · ilegibles: 0",
        ]))
        self.assertNotIn("secreto", out.stdout + out.stderr)

    def test_reading_skill_md_is_not_a_load_in_real_sessions(self):
        self.put("editaba", session(read_skill() + bash(ALTA) + answer()))
        out = self.contar()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(out.stdout.splitlines(), ["conteo de lecturas: 0 sin leer de 0 · sin clasificar: 0 · ilegibles: 0"])

    def test_reread_is_needed_after_each_compaction(self):
        start = load() + read() + bash(ALTA) + answer()
        self.put("releyo", session(start + BOUNDARY + read() + bash(ALTA)))
        self.put("siguio", session(start + BOUNDARY + bash(ALTA)))
        out = self.contar()
        self.assertIn("releyo orquestador leyó", out.stdout)
        self.assertIn("siguio orquestador sin-leer", out.stdout)

    def test_both_roles_is_unclassified(self):
        self.put("dos", session(load() + read() + bash(ALTA) + bash(RESPONDER)))
        out = self.contar()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("dos sin-clasificar -", out.stdout)

    def test_backticks_in_a_body_do_not_hide_the_role(self):
        self.put("comillas", session(load() + bash(ALTA.replace("secreto-inventado", "rama `x` $(y)"))))
        self.assertIn("comillas orquestador sin-leer", self.contar().stdout)

    def test_read_without_length_data_is_reported_by_contar(self):
        call = use("Read", file_path=ORQUESTADOR)
        self.put("sin-datos", session(load() + [assistant(call), result(call)] + bash(ALTA)))
        out = self.contar()
        self.assertEqual(out.returncode, 2, out.stdout)
        self.assertIn("sin-datos ilegible", out.stdout)

    def test_cut_file_is_reported(self):
        self.put("cortado", session(load()) + ['{"type": "assist'])
        out = self.contar()
        self.assertEqual(out.returncode, 2, out.stdout)
        self.assertIn("cortado ilegible", out.stdout)
        self.assertIn("ilegibles: 1", out.stdout)

    def test_estado_does_not_tell_the_role(self):
        self.put("estado", session(load() + read() + bash("python3 /s/scripts/estado") + bash(ALTA)))
        self.assertIn("estado orquestador leyó", self.contar().stdout)

    def test_first_user_message_tells_the_role(self):
        for name, first in (("run", "Supervisor: run `run_x`"), ("orq", "SOS EL ORQUESTADOR de x"),
                            ("sup", "sos el supervisor"), ("ambos", "Sos el supervisor. Supervisor: run run_x")):
            self.put(name, session(load() + answer(), first=first))
        out = self.contar().stdout
        for line in ("run orquestador sin-leer", "orq sin-clasificar -", "sup supervisor sin-leer",
                     "ambos sin-clasificar -"):
            self.assertIn(line, out)

    def test_unclassified_that_changed_without_reading_is_marked(self):
        self.put("ciega", session(load() + bash("rm x") + answer()))
        self.put("leida", session(load() + read() + bash("rm x")))
        self.put("quieta", session(load() + answer()))
        out = self.contar()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(sorted(out.stdout.splitlines()), sorted([
            "ciega sin-clasificar cambió-sin-leer",
            "leida sin-clasificar -",
            "quieta sin-clasificar -",
            "conteo de lecturas: 0 sin leer de 0 · sin clasificar: 3 · ilegibles: 0",
        ]))

    def test_unexpected_error_in_a_session_does_not_stop_the_count(self):
        self.put("a-rara", session(load() + [assistant(use("x") | {"name": []})]))
        self.put("b-bien", session(load() + read() + bash(ALTA)))
        out = self.contar()
        self.assertEqual(out.returncode, 2, out.stderr)
        self.assertIn("a-rara ilegible", out.stdout)
        self.assertIn("b-bien orquestador leyó", out.stdout)
        self.assertIn("TypeError", out.stderr)
        self.assertNotIn("Traceback", out.stderr)

    def test_meta_message_that_opens_a_turn_ends_the_previous_one(self):
        for name, extra in (("agente", {"origin": {"kind": "peer"}, "turnOrigin": "peer"}),
                            ("continua", {"turnOrigin": "auto_continuation"}),
                            ("hook", {"hookFeedback": {}})):
            self.put(name, session(load() + answer() + opener(**extra) + read() + bash(ALTA)))
        self.put("compania", session(load() + answer() + opener(turnCompanion=True) + read() + bash(ALTA)))
        out = self.contar().stdout
        for name in ("agente", "continua", "hook"):
            self.assertIn(f"{name} orquestador sin-leer", out)
        self.assertIn("compania orquestador leyó", out)

    def test_answering_by_rules_needs_the_orchestrator_file_first(self):
        own = load() + read(SUPERVISOR)
        self.put("sin", session(own + bash(RESPONDER) + read()))
        self.put("parcial", session(own + read(limit=5) + bash(RESPONDER)))
        self.put("con", session(own + read() + bash(RESPONDER)))
        out = self.contar().stdout
        for line in ("sin supervisor sin-leer", "parcial supervisor sin-leer", "con supervisor leyó"):
            self.assertIn(line, out)

    def test_answering_by_rules_after_compaction_needs_reread_of_orchestrator_file(self):
        before = load() + read(SUPERVISOR) + read() + BOUNDARY + read(SUPERVISOR)
        self.put("sin-releer", session(before + bash(RESPONDER)))
        self.put("tarde", session(before + bash(RESPONDER) + read()))
        self.put("releyo", session(before + read() + bash(RESPONDER)))
        out = self.contar().stdout
        for line in ("sin-releer supervisor sin-leer", "tarde supervisor sin-leer", "releyo supervisor leyó"):
            self.assertIn(line, out)

    def test_shell_keywords_do_not_hide_roles_or_by_rules(self):
        own = load() + read(SUPERVISOR)
        self.put("reglas-if", session(own + bash(f"if true; then {RESPONDER}; fi")))
        self.put("reglas-if-ok", session(own + read() + bash(f"if true; then {RESPONDER}; fi")))
        self.put("alta-for", session(load() + bash(f"for f in a; do {ALTA}; done")))
        out = self.contar().stdout
        for line in ("reglas-if supervisor sin-leer", "reglas-if-ok supervisor leyó",
                     "alta-for orquestador sin-leer"):
            self.assertIn(line, out)

    def test_files_without_the_skill_are_not_validated(self):
        self.put("ajena", ['{"type": "assist'])
        self.put("otra-skill", session(load(directory="/plugins/x/skills/otra")) + ['{"type": "assist'])
        out = self.contar()
        self.assertEqual(out.returncode, 0, out.stdout)
        self.assertIn("ilegibles: 0", out.stdout)

    def test_summary_without_later_activity_is_still_read(self):
        self.put("resumida", session(load() + read() + bash(ALTA) + answer() + BOUNDARY))
        self.assertIn("resumida orquestador leyó", self.contar().stdout)

    def test_the_notice_matches_the_compaction_hook(self):
        plugin = json.loads((LECTURAS.parents[2] / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
        [command] = [hook["command"] for entry in plugin["hooks"]["SessionStart"]
                     if entry["matcher"] == "compact" for hook in entry["hooks"]]
        printed = subprocess.run(["sh", "-c", command], capture_output=True, text=True, timeout=30).stdout
        self.assertEqual(printed, runpy.run_path(str(LECTURAS))["AVISO"] + "\n")

    def avisar_setup(self, code=0, stdout='{"ok": true}\n'):
        repo = self.tmp / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True, capture_output=True)
        script = Path(shutil.copy(LECTURAS, repo / "lecturas"))
        (repo / ".git/supervisar").mkdir()
        (repo / ".git/supervisar/run").write_text("run_sup123\n")
        (repo / ".git/supervisar/terminal").write_text("term_sup123\n")
        fake = self.tmp / "bin" / "orca"
        fake.parent.mkdir()
        fake.write_text(
            f"#!{sys.executable}\nimport json, sys\n"
            f"open({str(self.tmp / 'orca.log')!r}, 'a').write(json.dumps(sys.argv[1:]) + '\\n')\n"
            f"sys.stdout.write({stdout!r})\n"
            f"sys.exit({code})\n"
        )
        fake.chmod(0o755)
        return script, f"{fake.parent}{os.pathsep}{os.environ['PATH']}"

    def test_avisar_sends_the_count_to_the_supervisor_run(self):
        script, path = self.avisar_setup()
        self.put("no-leyo", session(load() + bash(ALTA)))
        out = self.contar("--avisar", script=script, path=path)
        self.assertEqual(out.returncode, 0, out.stderr)
        sent = json.loads((self.tmp / "orca.log").read_text())
        self.assertEqual(sent[:5], ["orchestration", "send", "--to", "run:run_sup123", "--subject"])
        self.assertEqual(sent[5], "conteo de lecturas: 1 sin leer de 1 · sin clasificar: 0 · ilegibles: 0")
        self.assertIn("vuelta atrás", sent[7])
        self.assertIn("no-leyo", sent[7])
        self.assertNotIn("secreto", sent[7])
        self.assertEqual(sent[sent.index("--from") + 1], "term_sup123")
        self.assertIn("--json", sent)

    def test_avisar_requires_json_ok_true(self):
        for stdout in ("", "no es json", '{"ok": false}', "{}", '{"ok": 1}'):
            with self.subTest(stdout=stdout):
                repo = self.tmp / "repo"
                if repo.exists():
                    shutil.rmtree(repo)
                (self.tmp / "bin").exists() and shutil.rmtree(self.tmp / "bin")
                script, path = self.avisar_setup(stdout=stdout)
                out = self.contar("--avisar", script=script, path=path)
                self.assertEqual(out.returncode, 3, out.stdout)
                self.assertIn("no se pudo avisar", out.stderr)

    def test_avisar_without_a_terminal_is_reported(self):
        script, path = self.avisar_setup()
        terminal = script.parent / ".git/supervisar/terminal"
        for content in ("\n", None):
            with self.subTest(content=content):
                terminal.unlink() if content is None else terminal.write_text(content)
                out = self.contar("--avisar", script=script, path=path)
                self.assertEqual(out.returncode, 3, out.stdout)
                self.assertIn("terminal", out.stderr)
                self.assertFalse((self.tmp / "orca.log").exists())

    def test_avisar_failure_is_reported(self):
        script, path = self.avisar_setup(code=1)
        out = self.contar("--avisar", script=script, path=path)
        self.assertEqual(out.returncode, 3, out.stdout)
        self.assertIn("no se pudo avisar", out.stderr)
        (script.parent / ".git/supervisar/run").unlink()
        out = self.contar("--avisar", script=script, path=path)
        self.assertEqual(out.returncode, 3, out.stdout)
        self.assertIn("no se pudo avisar", out.stderr)


if __name__ == "__main__":
    unittest.main()
