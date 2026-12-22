import json
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest


TESTS = Path(__file__).resolve().parent
ESTADO = TESTS.parent / "skills/supervisar/scripts/estado"


def fixture_stamp(time, days=1):
    """Inbox date as the fake orca shifts it (see FIXTURE_AGE_DAYS)."""
    day = (datetime.now(timezone.utc) - timedelta(days=days)).date().isoformat()
    return f"{day}T{time}Z"


class EstadoTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name)
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
                        "commit", "--allow-empty", "-qm", "fixture"], cwd=self.repo, check=True)
        for name in ("export", "closed", "legacy"):
            subprocess.run(["git", "worktree", "add", "-qb", f"feat/{name}", self.repo / name],
                           cwd=self.repo, check=True)
        self.run_file = self.repo / ".git/supervisar/run"
        self.run_file.parent.mkdir()
        self.run_file.write_text("run_sup\n")
        self.log = self.repo / "calls"
        fake = self.repo / "orca"
        fake.symlink_to(TESTS / "orca/orca")
        self.env = dict(os.environ, PATH=f"{self.repo}:{os.environ['PATH']}",
                        FIXTURE_REPO=str(self.repo), FIXTURE_LOG=str(self.log),
                        ORCA_TERMINAL_HANDLE="term_sup")

    def estado(self, *args, cwd=None):
        return subprocess.run([sys.executable, ESTADO, *args], cwd=cwd or self.repo,
                              env=self.env, capture_output=True, text=True)

    def local_fixtures(self):
        fixtures = self.repo / "fixtures/orca"
        shutil.copytree(TESTS / "orca", fixtures)
        shutil.copytree(TESTS / "pantallas", fixtures.parent / "pantallas")
        self.env["PATH"] = f"{fixtures}:{self.env['PATH']}"
        return fixtures

    def test_questions_with_same_timestamp_follow_sequence(self):
        fixtures = self.local_fixtures()
        inbox = fixtures / "orchestration-inbox-run_sup.json"
        payload = json.loads(inbox.read_text())
        ids = ["msg_d", "msg_c", "msg_b", "msg_a"]
        for sequence, msg_id in enumerate(ids, start=1):
            payload["result"]["messages"].append(dict(
                id=msg_id, created_at="2026-01-02T12:20:00Z", sequence=sequence,
                subject=f"pregunta: {sequence}/4", body="", from_handle="term_new",
            ))
        inbox.write_text(json.dumps(payload))

        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        rows = json.loads(output.stdout)["questions"]
        self.assertEqual([row["msg_id"] for row in rows[-4:]], ids)

    def test_same_timestamp_answers_keep_first_by_sequence(self):
        fixtures = self.local_fixtures()
        inbox = fixtures / "orchestration-inbox-run_sup.json"
        payload = json.loads(inbox.read_text())
        payload["result"]["messages"].extend([
            dict(id="msg_z_first", created_at="2026-01-02T12:20:00Z", sequence=1,
                 subject="Re: ¿Qué formato?", body="a) CSV", from_handle="term_new",
                 thread_id="msg_oldest"),
            dict(id="msg_a_second", created_at="2026-01-02T12:20:00Z", sequence=2,
                 subject="decisión: msg_oldest", body="a) CSV confirmado", from_handle="term_new"),
        ])
        inbox.write_text(json.dumps(payload))

        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertEqual(json.loads(output.stdout)["closed_questions"]["msg_oldest"],
                         {"reason": "answered", "answers": ["a) CSV"], "origin": "other"})

    def test_question_preserves_options_and_context(self):
        fixtures = self.local_fixtures()
        inbox = fixtures / "orchestration-inbox-run_sup.json"
        payload = json.loads(inbox.read_text())
        question = next(row for row in payload["result"]["messages"] if row["id"] == "msg_oldest")
        question["body"] = "opciones: a) sí · b) no · contexto: intent/x/plan.md"
        inbox.write_text(json.dumps(payload))

        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        row = json.loads(output.stdout)["questions"][0]
        self.assertEqual(row["options"], ["a) sí", "b) no"])
        self.assertEqual(row["context"], "intent/x/plan.md")
        output = self.estado()
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertIn("a) sí · b) no · contexto: intent/x/plan.md", output.stdout)

    def test_json_keeps_details_for_questions_that_are_no_longer_open(self):
        fixtures = self.local_fixtures()
        inbox = fixtures / "orchestration-inbox-run_sup.json"
        payload = json.loads(inbox.read_text())
        payload["result"]["messages"].append(dict(
            id="msg_panel_decision", created_at="2026-01-02T12:20:00Z",
            subject="decisión: msg_oldest", body="ya resuelta (panel)", from_handle="term_panel",
        ))
        inbox.write_text(json.dumps(payload))

        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        closed = report["closed_questions"]
        self.assertEqual(closed["msg_reply"], {"reason": "answered", "answers": ["Sí"], "origin": "other"})
        self.assertEqual(closed["msg_decided"], {"reason": "answered", "answers": ["Sí"], "origin": "tab"})
        self.assertEqual(closed["msg_oldest"], {"reason": "resolved", "answers": []})
        self.assertEqual(closed["msg_closed_q"], {"reason": "closed", "answers": []})
        self.assertNotIn("msg_open", closed)
        self.assertNotIn("msg_conflict", closed)
        self.assertNotIn("Sí", output.stderr)

    def test_question_keeps_punctuation_inside_option_with_explicit_separators(self):
        fixtures = self.local_fixtures()
        inbox = fixtures / "orchestration-inbox-run_sup.json"
        payload = json.loads(inbox.read_text())
        question = next(row for row in payload["result"]["messages"] if row["id"] == "msg_oldest")
        option = "a) Enviar el acta (secciones a) alcance; b) pruebas)"
        question["body"] = f"contexto: intent/x/plan.md · opciones: {option} · b) Esperar"
        inbox.write_text(json.dumps(payload))

        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        row = json.loads(output.stdout)["questions"][0]
        self.assertEqual(row["context"], "intent/x/plan.md")
        self.assertEqual(row["options"], [option, "b) Esperar"])

    def test_panel_resolution_does_not_conflict_with_actual_reply(self):
        fixtures = self.local_fixtures()
        inbox = fixtures / "orchestration-inbox-run_sup.json"
        payload = json.loads(inbox.read_text())
        payload["result"]["messages"].extend([
            dict(id="msg_actual_reply", created_at="2026-01-02T12:20:00Z",
                 subject="Re: ¿Qué sigue?", body="a) CSV", from_handle="term_sup",
                 thread_id="msg_oldest"),
            dict(id="msg_panel_resolution", created_at="2026-01-02T12:20:01Z",
                 subject="decisión: msg_oldest", body="ya resuelta (panel)", from_handle="term_panel"),
        ])
        inbox.write_text(json.dumps(payload))

        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        self.assertNotIn("msg_oldest", {row["msg_id"] for row in report["questions"]})
        self.assertNotIn("msg_oldest", {row["msg_id"] for row in report["conflicts"]})

    def test_question_options_with_parentheses_and_trailing_fields(self):
        fixtures = self.local_fixtures()
        inbox = fixtures / "orchestration-inbox-run_sup.json"
        payload = json.loads(inbox.read_text())
        question = next(row for row in payload["result"]["messages"] if row["id"] == "msg_oldest")
        question["body"] = "opciones: a) columnas (A, B) juntas · b) separadas · nota: urgente · contexto: intent/x/plan.md"
        open_q = next(row for row in payload["result"]["messages"] if row["id"] == "msg_open")
        open_q["body"] = "contexto: intent/y/plan.md · nota: revisar"
        inbox.write_text(json.dumps(payload))

        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        questions = {row["msg_id"]: row for row in json.loads(output.stdout)["questions"]}
        with self.subTest("parentheses_and_trailing_field_in_options"):
            self.assertEqual(questions["msg_oldest"]["options"], ["a) columnas (A, B) juntas", "b) separadas"])
        with self.subTest("context_alongside_trailing_field"):
            self.assertEqual(questions["msg_oldest"]["context"], "intent/x/plan.md")
        with self.subTest("trailing_field_after_context"):
            self.assertEqual(questions["msg_open"]["context"], "intent/y/plan.md")

    def test_questions_from_replaced_runs_and_unregistered_tabs(self):
        fixtures = self.local_fixtures()
        inbox = fixtures / "orchestration-inbox-run_sup.json"
        payload = json.loads(inbox.read_text())
        rows = payload["result"]["messages"]
        message = dict(created_at="2026-01-02T12:20:00Z", from_handle="term_export_new",
                       subject="pregunta: ¿Qué exportamos?",
                       body="opciones: a) sí, con notas; b) no, c) después")
        rows.extend([
            dict(message, id="msg_new_alta", created_at="2026-01-02T12:19:00Z",
                 subject="alta: intent/export/intent.md",
                 body="proyecto: $REPO/export · rama: feat/export · run: run_export_new"),
            dict(message, id="msg_new_question"),
            dict(message, id="msg_unknown_dead", from_handle="term_unknown", body=""),
            dict(message, id="msg_unknown_live", from_handle="term_unknown_live", body=""),
        ])
        inbox.write_text(json.dumps(payload))
        self.add_live_tab(fixtures, "term_export_new")
        self.add_live_tab(fixtures, "term_unknown_live")

        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        questions = {row["msg_id"]: row for row in report["questions"]}
        self.assertEqual(set(questions), {"msg_open", "msg_new_question", "msg_unknown_live"})
        self.assertEqual(questions["msg_new_question"]["options"], ["a) sí, con notas", "b) no", "c) después"])
        self.assertEqual(questions["msg_new_question"]["terminal"], "term_export_new")
        self.assertEqual(questions["msg_unknown_live"]["orchestrator"], "orq-?")
        self.assertEqual(questions["msg_unknown_live"]["terminal"], "term_unknown_live")
        self.assertEqual(questions["msg_unknown_live"]["context"], "")
        self.assertEqual(questions["msg_unknown_live"]["options"], [])
        self.assertEqual(report["closed_questions"]["msg_oldest"], {"reason": "superseded", "answers": []})

    def test_decision_from_another_sender_closes_question(self):
        fixtures = self.local_fixtures()
        inbox = fixtures / "orchestration-inbox-run_sup.json"
        payload = json.loads(inbox.read_text())
        payload["result"]["messages"].append(dict(
            id="msg_panel_decision", created_at="2026-01-02T12:20:00Z",
            subject="decisión: msg_oldest", body="ya resuelta (panel)", from_handle="term_panel",
        ))
        self.assertIn("`msg_oldest`", self.estado().stdout)
        inbox.write_text(json.dumps(payload))

        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertEqual([row["msg_id"] for row in json.loads(output.stdout)["questions"]], ["msg_open"])
        output = self.estado()
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertNotIn("`msg_oldest`", output.stdout)
        self.assertIn("`msg_open`", output.stdout)

    def add_live_tab(self, fixtures, handle):
        path = fixtures / "terminal-list.json"
        payload = json.loads(path.read_text())
        payload["result"]["terminals"].append({"handle": handle})
        path.write_text(json.dumps(payload))

    def test_snapshot_and_read_only_commands(self):
        first = self.estado("--json")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout, self.estado("--json").stdout)
        result = json.loads(first.stdout)
        self.assertEqual([(q["number"], q["msg_id"]) for q in result["questions"]],
                         [(1, "msg_oldest"), (2, "msg_open")])
        self.assertEqual(result["questions"][0]["orchestrator"], "orq-export")
        self.assertEqual(result["questions"][0]["options"], ["a) CSV", "b) JSON"])
        self.assertEqual(result["questions"][0]["terminal"], "term_new")
        self.assertEqual(result["conflicts"][0]["msg_id"], "msg_conflict")
        self.assertNotIn("number", result["conflicts"][0])
        self.assertFalse(result["duplicates_and_blocks"])
        sessions = {row["run"]: row for row in result["sessions"]}
        self.assertEqual(set(sessions), {"run_export", "run_legacy"})
        self.assertEqual(sessions["run_export"]["command"],
                         "claude-personal --resume session-new --effort medium --autocompact 500k")
        self.assertTrue(sessions["run_export"]["live"])
        self.assertFalse(sessions["run_legacy"]["live"])
        self.assertTrue(sessions["run_legacy"]["new_session"])
        self.assertEqual(sessions["run_legacy"]["command"],
                         "orca orchestration run-use --id run_legacy")
        rows = {row["run"]: row for row in result["orchestrators"]}
        self.assertEqual(rows["run_closed"]["status"], "terminado")
        self.assertEqual(rows["run_export"]["progress"], "1/2")
        self.assertIn("avisos sin leer (posible traspaso)", str(result["notices"]))
        self.assertIn("Revisá el índice.", str(result["notices"]))
        self.assertIn('"outcome":"success"', first.stderr)
        calls = [json.loads(line) for line in self.log.read_text().splitlines()]
        allowed = {("orchestration", "inbox"), ("orchestration", "task-list"),
                   ("worktree", "ps"), ("terminal", "list"), ("terminal", "read")}
        self.assertEqual({tuple(call[:2]) for call in calls}, allowed)
        screens = [call[3] for call in calls if call[:2] == ["terminal", "read"]]
        self.assertEqual(screens, ["term_closed", "term_new"] * 2)

    def parallel_task_fixtures(self):
        fixtures = self.local_fixtures()
        inbox = fixtures / "orchestration-inbox-run_sup.json"
        payload = json.loads(inbox.read_text())
        for n in range(10):
            run_id = f"run_{n:02}"
            payload["result"]["messages"].append(dict(
                id=f"msg_parallel_{n}", created_at="2026-01-02T12:15:00Z",
                subject=f"alta: intent/parallel-{n}/intent.md",
                body=f"proyecto: $REPO/export · rama: feat/parallel-{n} · run: {run_id}",
                from_handle=f"term_parallel_{n}",
            ))
            shutil.copyfile(fixtures / "orchestration-task-list-run_export.json",
                            fixtures / f"orchestration-task-list-{run_id}.json")
        inbox.write_text(json.dumps(payload))
        gate = self.repo / "task-gate"
        gate.mkdir()
        return gate

    def test_parallel_task_lists_preserve_snapshot_and_cap(self):
        gate = self.parallel_task_fixtures()
        expected_json = self.estado("--json")
        expected_markdown = self.estado()
        self.assertEqual(expected_json.returncode, 0, expected_json.stderr)
        self.assertEqual(expected_markdown.returncode, 0, expected_markdown.stderr)

        self.env.update(FIXTURE_TASK_GATE=str(gate), FIXTURE_TASK_HOLD="1")
        for args, expected in [(("--json",), expected_json), ((), expected_markdown)]:
            with self.subTest(args=args):
                self.log.unlink()
                with subprocess.Popen([sys.executable, ESTADO, *args], cwd=self.repo,
                                      env=self.env, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, text=True) as process:
                    deadline = time.monotonic() + 3
                    while len(list(gate.glob("started-*"))) < 8 and time.monotonic() < deadline:
                        time.sleep(0.01)
                    # Hold the first eight until an extra worker would have a chance to enter.
                    deadline = time.monotonic() + 0.5
                    while not (gate / "over-cap").exists() and time.monotonic() < deadline:
                        time.sleep(0.01)
                    (gate / "release").touch()
                    stdout, stderr = process.communicate(timeout=10)
                self.assertEqual(process.returncode, 0, stderr)
                self.assertEqual(stdout, expected.stdout)
                calls = [json.loads(line) for line in self.log.read_text().splitlines()]
                self.assertCountEqual(
                    [call[3] for call in calls if call[:2] == ["orchestration", "task-list"]],
                    [f"run_{n:02}" for n in range(10)] + ["run_closed", "run_export", "run_legacy"],
                )
                self.assertFalse((gate / "over-cap").exists())
                completion_order = (gate / "completion-order").read_text().splitlines()
                self.assertLess(completion_order.index("run_01"), completion_order.index("run_00"))
                for marker in gate.iterdir():
                    marker.unlink()

    def test_parallel_task_lists_report_first_error_in_run_order(self):
        gate = self.parallel_task_fixtures()
        self.env.update(FIXTURE_TASK_GATE=str(gate), FIXTURE_TASK_ERRORS="1")
        output = self.estado("--json")
        self.assertEqual(output.returncode, 1, output.stderr)
        self.assertEqual(output.stdout, "")
        self.assertEqual(json.loads(output.stderr)["code"], "failed_run_00")
        self.assertFalse(list(gate.glob("active-*")))

    def test_retomar_con_pasos_va_en_medium(self):
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        row = next(row for row in report["orchestrators"] if row["run"] == "run_export")
        self.assertEqual(row["progress"], "1/2")
        session = next(row for row in report["sessions"] if row["run"] == "run_export")
        self.assertEqual(session["command"],
                         "claude-personal --resume session-new --effort medium --autocompact 500k")

    def test_retomar_con_todos_los_pasos_sin_completar_va_en_medium(self):
        fixtures = self.local_fixtures()
        path = fixtures / "orchestration-task-list-run_export.json"
        payload = json.loads(path.read_text())
        for task in payload["result"]["tasks"]:
            if task["status"] == "completed":
                task["status"] = "pending"
        path.write_text(json.dumps(payload))

        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        row = next(row for row in report["orchestrators"] if row["run"] == "run_export")
        self.assertRegex(row["progress"], r"^0/[1-9]")
        session = next(row for row in report["sessions"] if row["run"] == "run_export")
        self.assertEqual(session["command"],
                         "claude-personal --resume session-new --effort medium --autocompact 500k")

    def test_retomar_sin_pasos_va_en_high(self):
        fixtures = self.local_fixtures()
        path = fixtures / "orchestration-task-list-run_export.json"
        payload = json.loads(path.read_text())
        payload["result"]["tasks"] = []
        path.write_text(json.dumps(payload))

        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        row = next(row for row in report["orchestrators"] if row["run"] == "run_export")
        self.assertEqual(row["progress"], "sin plan")
        session = next(row for row in report["sessions"] if row["run"] == "run_export")
        self.assertEqual(session["command"],
                         "claude-personal --resume session-new --effort high --autocompact 500k")

    def test_retomar_con_tareas_ilegibles_va_en_high(self):
        self.env["FIXTURE_UNKNOWN_RUN"] = "run_export"
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        row = next(row for row in report["orchestrators"] if row["run"] == "run_export")
        self.assertEqual(row["progress"], "no verificable")
        session = next(row for row in report["sessions"] if row["run"] == "run_export")
        self.assertEqual(session["command"],
                         "claude-personal --resume session-new --effort high --autocompact 500k")

    def write_debt(self, *rows):
        header = ["# Deuda técnica", "",
                  "| Prioridad | Ítem | Tipo | Impacto | Riesgo | Esfuerzo | Origen | Intent |",
                  "| --- | --- | --- | --- | --- | --- | --- | --- |"]
        (self.repo / "intent").mkdir(exist_ok=True)
        (self.repo / "intent/deuda.md").write_text("\n".join([*header, *rows, ""]), encoding="utf-8")

    def test_debt_counts_open_and_top_three(self):
        self.write_debt(
            "| 40 | Migrar a pytest | pruebas | 4 | 4 | 1 | intent/a/ | — |",
            "| 30 | Quitar copia | código | 3 | 3 | 1 | intent/b/ | intent/b/intent.md |",
            "| 24 | Actualizar deps | dependencias | 4 | 4 | 3 | intent/c/ | — |",
            "| 18 | Documentar alta | documentación | 3 | 3 | 3 | intent/d/ | — |",
            "| 10 | Limpiar logs | código | 1 | 1 | 1 | intent/e/ | — |",
        )
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertEqual(json.loads(output.stdout)["debt"], dict(open=4, invalid=[], top=[
            dict(priority=40, item="Migrar a pytest", origin="intent/a/"),
            dict(priority=24, item="Actualizar deps", origin="intent/c/"),
            dict(priority=18, item="Documentar alta", origin="intent/d/"),
        ]))
        self.assertIn("## Deuda técnica\n- 4 ítems sin intent\n"
                      "- 40 · Migrar a pytest · intent/a/\n"
                      "- 24 · Actualizar deps · intent/c/\n"
                      "- 18 · Documentar alta · intent/d/", self.estado().stdout)

    def test_debt_missing_file_no_section(self):
        output = self.estado()
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertNotIn("Deuda técnica", output.stdout)
        self.assertIsNone(json.loads(self.estado("--json").stdout)["debt"])

    def test_debt_invalid_row_degrades(self):
        self.write_debt(
            "| 40 | Migrar a pytest | pruebas | 4 | 4 | 1 | intent/a/ | — |",
            "| mucho | Fila rota | código | 1 | 1 | 1 | intent/b/ | — |",
        )
        output = self.estado()
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertIn("- fila 6 de intent/deuda.md ilegible", output.stdout)
        self.assertIn("- 1 ítems sin intent", output.stdout)
        self.assertIn('"outcome":"degraded"', output.stderr)

    def test_debt_latin1_file_degrades_without_failing(self):
        (self.repo / "intent").mkdir(exist_ok=True)
        (self.repo / "intent/deuda.md").write_bytes("| Ítem |\n".encode("latin-1"))
        output = self.estado()
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertIn("intent/deuda.md ilegible", output.stdout)
        event = json.loads(output.stderr)
        self.assertEqual((event["outcome"], event["debt_code"]), ("degraded", "unreadable_debt_file"))

    def test_debt_event_keeps_unreadable_notice_and_debt_rows(self):
        self.write_debt("| mucho | Fila rota | código | 1 | 1 | 1 | intent/b/ | — |")
        self.env["FIXTURE_FAIL"] = "terminal read"
        output = self.estado()
        event = json.loads(output.stderr)
        self.assertEqual((event["operation"], event["code"]), ("orca terminal read", "unreadable_notice"))
        self.assertEqual(event["invalid_debt_rows"], [5])
        self.assertEqual(event["debt_code"], "invalid_debt_row")

    def test_text_report(self):
        output = self.estado()
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertIn("1. `msg_oldest`", output.stdout)
        self.assertIn("## Conflictos\n- `msg_conflict`", output.stdout)
        self.assertIn("## Sesiones", output.stdout)
        self.assertIn("## Para cerrar\n", output.stdout)
        self.assertIn("## Terminadas sin archivar\n- `intent/closed/` · la archiva su orquestador",
                      output.stdout)
        self.assertNotIn("## Propuestas", output.stdout)

    def test_home_relative_alta_matches_live_worktree(self):
        self.env.update(HOME=str(self.repo.parent), FIXTURE_INBOX="home_relative")
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        self.assertEqual([row["run"] for row in report["sessions"] if row["live"]], ["run_export"])
        self.assertEqual(json.loads(output.stderr)["outcome"], "success")

    def test_caidos_uses_latest_registration_and_excludes_live_and_closed_runs(self):
        self.assertEqual(json.loads(self.estado("--json").stdout)["caidos"], [])
        self.env["FIXTURE_INBOX"] = "caidos"
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertEqual(json.loads(output.stdout)["caidos"], [
            dict(run="run_export", intent="intent/export/intent.md", msg_id="msg_alta_11",
                 created_at=fixture_stamp("12:11:00"),
                 session=None, profile="claude-personal", worktree=str(self.repo / "export"),
                 status="inactive", effort="medium", questions=[
                     dict(msg_id="msg_oldest", run="run_export", intent="intent/export/intent.md",
                          orchestrator="orq-export", created_at=fixture_stamp("12:02:00"),
                          question="¿Qué formato?", options=["a) CSV", "b) JSON"],
                          options_text="a) CSV, b) JSON", recommended=None,
                          context="intent", summary="", terminal=None),
                     dict(msg_id="msg_conflict", run="run_export", intent="intent/export/intent.md",
                          orchestrator="orq-export", created_at=fixture_stamp("12:05:00"),
                          question="¿Lo aprobás?", options=[], options_text="", recommended=None,
                          context="", summary="", terminal=None,
                          answers=[dict(text="No", origin="tab"), dict(text="Sí", origin="other")]),
                 ]),
            dict(run="run_legacy", intent="intent/legacy/intent.md", msg_id="msg_alta_6",
                 created_at=fixture_stamp("12:06:00"),
                 session=None, profile=None, worktree=str(self.repo / "legacy"), status="inactive", effort="high",
                 questions=[
                     dict(msg_id="msg_open", run="run_legacy", intent="intent/legacy/intent.md",
                          orchestrator="orq-legacy", created_at=fixture_stamp("12:07:00"),
                          question="¿Qué sigue?", options=["a) esperar"], options_text="a) esperar",
                          recommended=None, context="", summary="", terminal=None),
                 ]),
        ])
        report = self.estado().stdout
        self.assertIn("sin sesión", report)
        self.assertNotIn("bad/session", report)
        self.assertEqual(json.loads(output.stderr)["caidos"], 2)

    def test_caidos_ignores_superseded_registrations_and_live_handles_without_a_path(self):
        for scenario in ("caidos_other_supervisor", "caidos_invalid_latest", "caidos_handle_only"):
            with self.subTest(scenario=scenario):
                self.env["FIXTURE_INBOX"] = scenario
                output = self.estado("--json")
                self.assertEqual(output.returncode, 0, output.stderr)
                report = json.loads(output.stdout)
                self.assertEqual([row["run"] for row in report["caidos"]], ["run_legacy"])
                if scenario != "caidos_handle_only":
                    self.assertNotIn("run_export", {row["run"] for row in report["questions"] + report["conflicts"]})

    def test_caidos_excludes_run_superseded_by_newer_alta_for_same_intent(self):
        self.env["FIXTURE_INBOX"] = "caidos_superseded_intent"
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertEqual([row["run"] for row in json.loads(output.stdout)["caidos"]], ["run_legacy"])

    def test_caidos_keeps_latest_fallen_run_and_respects_order_and_supervisor_scope(self):
        for scenario, expected in (
            ("caidos_superseded_intent_latest_fallen", ["run_export_new", "run_legacy"]),
            ("caidos_superseded_intent_same_stamp", ["run_export_new", "run_legacy"]),
            ("caidos_intent_other_supervisor", ["run_export", "run_legacy"]),
        ):
            with self.subTest(scenario=scenario):
                self.env["FIXTURE_INBOX"] = scenario
                output = self.estado("--json")
                self.assertEqual(output.returncode, 0, output.stderr)
                self.assertEqual([row["run"] for row in json.loads(output.stdout)["caidos"]], expected)

    def test_caidos_accepts_historical_closure_only_when_the_run_verifies_its_commit(self):
        for scenario, expected in (("caidos_verified_closure", ["run_legacy"]),
                                   ("caidos_mismatched_closure", ["run_export", "run_legacy"])):
            with self.subTest(scenario=scenario):
                self.env["FIXTURE_INBOX"] = scenario
                output = self.estado("--json")
                self.assertEqual(output.returncode, 0, output.stderr)
                self.assertEqual([row["run"] for row in json.loads(output.stdout)["caidos"]], expected)

    def test_caidos_ignores_plugin_temporary_terminals(self):
        self.env["FIXTURE_INBOX"] = "caidos_temporary"
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        self.assertEqual([row["run"] for row in report["caidos"]], ["run_export", "run_legacy"])
        self.assertEqual(json.loads(output.stderr)["caidos"], 2)

    def test_closed_run_with_deleted_branch_still_reports(self):
        subprocess.run(["git", "worktree", "remove", "closed"], cwd=self.repo, check=True)
        subprocess.run(["git", "branch", "-d", "feat/closed"], cwd=self.repo, check=True,
                       capture_output=True)
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        runs = {row["run"]: row["status"] for row in report["orchestrators"]}
        self.assertEqual(runs["run_closed"], "terminado")
        self.assertEqual(report["unarchived_features"], ["intent/closed/"])
        self.assertNotIn("proposals", report)
        self.assertEqual(json.loads(output.stderr)["outcome"], "success")

    def test_new_registration_reopens_closed_run(self):
        self.env["FIXTURE_INBOX"] = "reopened"
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        self.assertIn("msg_reopened_q", [q["msg_id"] for q in report["questions"]])
        self.assertIn("run_closed", [row["run"] for row in report["sessions"] if row["live"]])
        self.assertFalse(report["close_candidates"])

    def test_late_mail_from_old_handle_does_not_hide_live_session(self):
        self.env["FIXTURE_INBOX"] = "late_mail"
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        self.assertIn("run_export", [row["run"] for row in report["sessions"] if row["live"]])
        self.assertIn("Revisá el índice.", str(report["notices"]))

    def test_replacement_at_same_timestamp_closes_earlier_id(self):
        self.env["FIXTURE_INBOX"] = "same_stamp"
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertEqual([q["msg_id"] for q in json.loads(output.stdout)["questions"]],
                         ["msg_oldest", "msg_open", "msg_same_b"])

    def test_verified_legacy_handoff_close_also_hides_old_questions(self):
        self.env["FIXTURE_INBOX"] = "caidos_verified_closure"
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        self.assertNotIn("run_export", {row["run"] for row in report["caidos"]})
        self.assertNotIn("msg_oldest", {row["msg_id"] for row in report["questions"]})

    def test_missing_run(self):
        self.run_file.unlink()
        output = self.estado()
        self.assertNotEqual(output.returncode, 0)
        self.assertIn("falta el archivo", output.stderr)
        self.assertFalse(self.log.exists())

    def test_failed_orca_command(self):
        self.env["FIXTURE_FAIL"] = "terminal list"
        output = self.estado()
        self.assertNotEqual(output.returncode, 0)
        self.assertIn("orca terminal list", output.stderr)
        self.assertIn("fixture_error", output.stderr)
        self.assertEqual(output.stdout, "")

    def test_linked_worktree_uses_common_run(self):
        root = self.estado("--json")
        linked = self.estado("--json", cwd=self.repo / "export")
        self.assertEqual(linked.returncode, 0, linked.stderr)
        self.assertEqual(linked.stdout, root.stdout)

    def test_failed_screen_read_reports_unreadable(self):
        self.env["FIXTURE_FAIL"] = "terminal read"
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        event = json.loads(output.stderr)
        self.assertEqual(event["operation"], "orca terminal read")
        self.assertEqual(event["outcome"], "degraded")
        self.assertEqual(event["unreadable_notices"], 2)
        self.assertIn("no se pudo leer", str(json.loads(output.stdout)["notices"]))

    def test_replies_from_other_mailboxes(self):
        self.add_live_tab(self.local_fixtures(), "term_unknown")
        self.env["FIXTURE_INBOX"] = "threads"
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        self.assertEqual([q["msg_id"] for q in report["questions"]],
                         ["msg_oldest", "msg_open", "msg_no_reply"])
        self.assertEqual(report["conflicts"][0]["msg_id"], "msg_conflict")
        runs = {row["run"]: row["status"] for row in report["orchestrators"]}
        self.assertEqual(runs["run_lost"], "no verificable")

    def test_registration_outside_last_hundred(self):
        self.env["FIXTURE_INBOX"] = "old_registration"
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertEqual([(q["msg_id"], q["orchestrator"])
                          for q in json.loads(output.stdout)["questions"]],
                         [("msg_oldest", "orq-export"), ("msg_open", "orq-legacy")])

    def test_live_own_tab_is_skipped_without_handover_notice(self):
        self.env["ORCA_TERMINAL_HANDLE"] = "term_new"
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        runs = {row["run"]: row["status"] for row in report["orchestrators"]}
        self.assertEqual(runs["run_export"], "vivo")
        self.assertNotIn("`run_export`", str(report["notices"]))
        calls = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertEqual([call[3] for call in calls if call[:2] == ["terminal", "read"]],
                         ["term_closed"])

    def test_replacements_close_earlier_questions_across_runs(self):
        self.add_live_tab(self.local_fixtures(), "term_unknown")
        self.env["FIXTURE_INBOX"] = "replacements"
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertEqual([q["msg_id"] for q in json.loads(output.stdout)["questions"]],
                         ["msg_registered_replacement",
                          "msg_unknown_replacement", "msg_future"])

    def test_global_inbox_at_limit_fails_without_truncated_flag(self):
        self.env["FIXTURE_INBOX"] = "at_limit"
        output = self.estado()
        self.assertNotEqual(output.returncode, 0)
        self.assertEqual(output.stdout, "")
        self.assertEqual(json.loads(output.stderr)["code"], "truncated")

    def test_truncated_global_inbox_fails_without_summary(self):
        self.env["FIXTURE_INBOX"] = "truncated"
        output = self.estado()
        self.assertNotEqual(output.returncode, 0)
        self.assertEqual(output.stdout, "")
        self.assertEqual(json.loads(output.stderr)["code"], "truncated")

    def test_global_inbox_over_ten_thousand_messages_produces_summary(self):
        fixtures = self.local_fixtures()
        inbox = fixtures / "orchestration-inbox-run_sup.json"
        payload = json.loads(inbox.read_text())
        payload["result"]["messages"].extend(
            {
                "id": f"msg_noise_{index}",
                "created_at": "2026-01-02T12:15:00Z",
                "subject": "nota",
                "body": "",
                "from_handle": "term_sup",
                "thread_id": None,
            }
            for index in range(10_000)
        )
        inbox.write_text(json.dumps(payload))

        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        self.assertEqual([(q["msg_id"], q["orchestrator"]) for q in report["questions"]],
                         [("msg_oldest", "orq-export"), ("msg_open", "orq-legacy")])
        text = self.estado()
        self.assertEqual(text.returncode, 0, text.stderr)
        self.assertIn("1. `msg_oldest`", text.stdout)
        self.assertIn("2. `msg_open`", text.stdout)

    def test_invalid_registrations_only_degrade_summary(self):
        self.add_live_tab(self.local_fixtures(), "term_bad")
        self.env["FIXTURE_INBOX"] = "invalid_registration"
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        event = json.loads(output.stderr)
        self.assertEqual(event["outcome"], "degraded")
        self.assertEqual(event["invalid_registrations"], [
            {"msg_id": "msg_bad_alta", "code": "invalid_registration"},
            {"msg_id": "msg_bad_profile", "code": "invalid_profile"},
        ])
        self.assertNotIn("fixture-private", output.stderr)
        self.assertEqual([(q["msg_id"], q["orchestrator"])
                          for q in json.loads(output.stdout)["questions"]],
                         [("msg_oldest", "orq-export"), ("msg_open", "orq-legacy"),
                          ("msg_after_bad", "orq-?")])

    def set_body(self, fixtures, msg_id, body):
        inbox = fixtures / "orchestration-inbox-run_sup.json"
        payload = json.loads(inbox.read_text())
        next(row for row in payload["result"]["messages"] if row["id"] == msg_id)["body"] = body
        inbox.write_text(json.dumps(payload))

    def answers_to_oldest(self, options, *answers):
        fixtures = self.local_fixtures()
        self.set_body(fixtures, "msg_oldest", options)
        inbox = fixtures / "orchestration-inbox-run_sup.json"
        payload = json.loads(inbox.read_text())
        for index, (subject, body) in enumerate(answers):
            payload["result"]["messages"].append(dict(
                id=f"msg_answer_{index}", created_at=f"2026-01-02T12:20:{index:02d}Z",
                subject=subject, body=body, from_handle="term_new", thread_id="msg_oldest",
            ))
        inbox.write_text(json.dumps(payload))
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        event = json.loads(output.stderr)
        self.assertEqual(event["outcome"], "success")
        self.assertNotIn("no sé", output.stderr)
        return json.loads(output.stdout)

    def test_respuesta_unica_del_supervisor_conserva_origen(self):
        for body in ("a", "definitiva: a"):
            with self.subTest(body=body):
                self.setUp()
                fixtures = self.local_fixtures()
                self.set_body(fixtures, "msg_oldest", "opciones: a) sí · b) no")
                inbox = fixtures / "orchestration-inbox-run_sup.json"
                payload = json.loads(inbox.read_text())
                payload["result"]["messages"].append(dict(
                    id="msg_supervisor_answer", created_at="2026-01-02T12:20:00Z",
                    subject="Re: ¿Qué formato?", body=body, from_handle="term_sup", thread_id="msg_oldest",
                ))
                inbox.write_text(json.dumps(payload))
                (self.repo / ".git/supervisar/terminal").write_text("term_sup\n")
                output = self.estado("--json")
                self.assertEqual(output.returncode, 0, output.stderr)
                self.assertEqual(json.loads(output.stdout)["closed_questions"]["msg_oldest"],
                                 {"reason": "answered", "answers": ["a"], "origin": "supervisor"})

    def test_respuesta_ambigua_no_cierra(self):
        report = self.answers_to_oldest("opciones: a) sí · b) no", ("Re: ¿Qué formato?", "no sé"))
        self.assertIn("msg_oldest", {row["msg_id"] for row in report["questions"]})
        self.assertNotIn("msg_oldest", report["closed_questions"])

    def test_rotulo_con_separador_vale(self):
        for body in ("a — Denis aprueba", "a – x", "a - x", "a: x", "a. x", "a, x", "A—x"):
            with self.subTest(body=body):
                self.setUp()
                report = self.answers_to_oldest(
                    "opciones: a) sí · b) no", ("Re: ¿Qué formato?", body), ("Re: ¿Qué formato?", "a"),
                )
                self.assertEqual(report["closed_questions"].get("msg_oldest"),
                                 {"reason": "answered", "answers": [body], "origin": "other"})

    def test_rotulo_sin_separador_no_vale(self):
        for body in ("a + c", "a en el panel", "ab", "la a"):
            with self.subTest(body=body):
                self.setUp()
                report = self.answers_to_oldest("opciones: a) sí · b) no", ("Re: ¿Qué formato?", body))
                self.assertIn("msg_oldest", {row["msg_id"] for row in report["questions"]})
                self.assertNotIn("msg_oldest", report["closed_questions"])

    def test_texto_exacto_con_separador_conserva_su_rotulo(self):
        report = self.answers_to_oldest(
            "opciones: a) Esperar · b) A: exportar", ("Re: ¿Qué formato?", "A: exportar"),
            ("Re: ¿Qué formato?", "b"),
        )
        self.assertEqual(report["closed_questions"].get("msg_oldest"),
                         {"reason": "answered", "answers": ["A: exportar"], "origin": "other"})

    def test_misma_opcion_distinto_texto_no_es_conflicto(self):
        report = self.answers_to_oldest(
            "opciones: a) sí · b) no", ("Re: ¿Qué formato?", "no sé"),
            ("Re: ¿Qué formato?", "a"), ("decisión: msg_oldest", "A) sí, dale"),
        )
        self.assertNotIn("msg_oldest", {row["msg_id"] for row in report["conflicts"]})
        self.assertEqual(report["closed_questions"]["msg_oldest"], {"reason": "answered", "answers": ["a"], "origin": "other"})

    def test_opciones_distintas_conflicto(self):
        report = self.answers_to_oldest(
            "opciones: a) sí · b) no", ("Re: ¿Qué formato?", "a"),
            ("Re: ¿Qué formato?", "A) sí"), ("decisión: msg_oldest", "b"),
        )
        conflict = next(row for row in report["conflicts"] if row["msg_id"] == "msg_oldest")
        self.assertEqual(conflict["answers"], [
            {"text": "a", "origin": "other"},
            {"text": "b", "origin": "tab"},
        ])
        self.assertNotIn("supervisor_answers", conflict)
        self.assertNotIn("tab_answers", conflict)
        self.assertNotIn("msg_oldest", report["closed_questions"])

    def test_conflicto_distingue_origen_en_orden_de_llegada_y_en_markdown(self):
        fixtures = self.local_fixtures()
        self.set_body(fixtures, "msg_oldest", "opciones: a) sí · b) no · c) tal vez")
        inbox = fixtures / "orchestration-inbox-run_sup.json"
        payload = json.loads(inbox.read_text())
        payload["result"]["messages"].extend([
            dict(id="msg_ans_1", created_at="2026-01-02T12:20:01Z",
                 subject="Re: ¿Qué formato?", body="b) no", from_handle="term_other", thread_id="msg_oldest"),
            dict(id="msg_ans_2", created_at="2026-01-02T12:20:02Z",
                 subject="Re: ¿Qué formato?", body="a) sí", from_handle="term_sup", thread_id="msg_oldest"),
            dict(id="msg_ans_3", created_at="2026-01-02T12:20:03Z",
                 subject="decisión: msg_oldest", body="c) tal vez", from_handle="term_new"),
        ])
        inbox.write_text(json.dumps(payload))

        terminal_file = self.repo / ".git/supervisar/terminal"
        terminal_file.write_text("term_sup\n")
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        conflict = next(row for row in json.loads(output.stdout)["conflicts"] if row["msg_id"] == "msg_oldest")
        self.assertEqual(conflict["answers"], [
            {"text": "b) no", "origin": "other"},
            {"text": "a) sí", "origin": "supervisor"},
            {"text": "c) tal vez", "origin": "tab"},
        ])
        md = self.estado()
        self.assertEqual(md.returncode, 0, md.stderr)
        self.assertIn("otro canal: b) no · supervisor: a) sí · pestaña: c) tal vez. ¿Cuál vale?", md.stdout)

        terminal_file.unlink()
        output_no_term = self.estado("--json")
        self.assertEqual(output_no_term.returncode, 0, output_no_term.stderr)
        conflict_no_term = next(row for row in json.loads(output_no_term.stdout)["conflicts"] if row["msg_id"] == "msg_oldest")
        self.assertEqual(conflict_no_term["answers"], [
            {"text": "b) no", "origin": "other"},
            {"text": "a) sí", "origin": "other"},
            {"text": "c) tal vez", "origin": "tab"},
        ])
        md_no_term = self.estado()
        self.assertEqual(md_no_term.returncode, 0, md_no_term.stderr)
        self.assertIn("otro canal: b) no · otro canal: a) sí · pestaña: c) tal vez. ¿Cuál vale?", md_no_term.stdout)

    def test_sin_opciones_cualquier_texto_vale(self):
        report = self.answers_to_oldest("", ("Re: ¿Qué formato?", "Dale, exportá los dos"))
        self.assertEqual(report["closed_questions"]["msg_oldest"],
                         {"reason": "answered", "answers": ["Dale, exportá los dos"], "origin": "other"})

    def test_decision_texto_libre_cierra(self):
        report = self.answers_to_oldest("opciones: a) sí · b) no", ("decisión: msg_oldest", "dale, la a"))
        self.assertEqual(report["closed_questions"]["msg_oldest"],
                         {"reason": "answered", "answers": ["dale, la a"], "origin": "tab"})

    def test_texto_exacto_y_rotulo_numerico_equivalen(self):
        report = self.answers_to_oldest(
            "opciones: 1) Exportar · 2) Esperar", ("Re: ¿Qué formato?", "Exportar"),
            ("Re: ¿Qué formato?", "1)"), ("Re: ¿Qué formato?", "1"),
        )
        self.assertEqual(report["closed_questions"]["msg_oldest"],
                         {"reason": "answered", "answers": ["Exportar"], "origin": "other"})

    def test_titulos_supervisar_ignorados(self):
        fixtures = self.local_fixtures()
        terminals = fixtures / "terminal-list.json"
        payload = json.loads(terminals.read_text())
        payload["result"]["terminals"] = [
            dict(handle=handle, worktreePath="$REPO/export", title=f"Supervisar · {title}")
            for handle, title in (("term_new", "bot"), ("term_reply", "respuesta"), ("term_done", "resuelta"))
        ]
        terminals.write_text(json.dumps(payload))
        worktrees = fixtures / "worktree-ps.json"
        payload = json.loads(worktrees.read_text())
        export = next(row for row in payload["result"]["worktrees"] if row["displayName"] == "export")
        export["liveTerminalCount"] = 3
        worktrees.write_text(json.dumps(payload))

        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        self.assertFalse(next(row for row in report["sessions"] if row["run"] == "run_export")["live"])
        self.assertIn("run_export", {row["run"] for row in report["caidos"]})

    def archive(self, feature):
        (self.repo / "intent/archivo" / feature).mkdir(parents=True)
        (self.repo / "intent/archivo" / feature / "intent.md").write_text("Estado: aceptado\n")

    def test_questions_from_archived_intent_are_excluded(self):
        self.archive("export")
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        self.assertEqual([(q["number"], q["msg_id"]) for q in report["questions"]], [(1, "msg_open")])
        self.assertEqual(report["conflicts"], [])
        self.assertEqual(json.loads(output.stderr)["questions"], 1)
        self.assertNotIn("`msg_oldest`", self.estado().stdout)

    def test_fallen_orchestrator_questions_move_to_their_caido(self):
        self.env["FIXTURE_INBOX"] = "caidos"
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        self.assertEqual(report["questions"], [])
        self.assertEqual(report["conflicts"], [])
        self.assertEqual({row["run"]: [q["msg_id"] for q in row["questions"]] for row in report["caidos"]},
                         {"run_export": ["msg_oldest", "msg_conflict"], "run_legacy": ["msg_open"]})
        self.assertNotIn("number", report["caidos"][1]["questions"][0])
        event = json.loads(output.stderr)
        self.assertEqual((event["questions"], event["conflicts"]), (0, 0))
        text = self.estado().stdout
        self.assertNotIn("## Preguntas abiertas", text)
        self.assertNotIn("## Conflictos", text)
        fallen = text.split("## Orquestadores caídos")[1]
        self.assertIn("`run_legacy` (intent/legacy/intent.md)", fallen)
        self.assertIn("  - `msg_open` (orq-legacy) · ¿Qué sigue? · a) esperar", fallen)
        self.assertIn("  - `msg_conflict` (orq-export)", fallen)

    def test_caidos_only_for_unarchived_known_and_recent_runs(self):
        cases = (
            ("archived", dict(), ["run_legacy"]),
            ("unknown_run", dict(FIXTURE_UNKNOWN_RUN="run_export"), ["run_legacy"]),
            ("older_than_7_days", dict(FIXTURE_AGE_DAYS="8"), []),
            ("newer_than_7_days", dict(FIXTURE_AGE_DAYS="6"), ["run_export", "run_legacy"]),
        )
        for name, env, expected in cases:
            with self.subTest(name):
                archived = self.repo / "intent/archivo"
                shutil.rmtree(archived, ignore_errors=True)
                if name == "archived":
                    self.archive("export")
                output = subprocess.run([sys.executable, ESTADO, "--json"], cwd=self.repo,
                                        env=dict(self.env, FIXTURE_INBOX="caidos", **env),
                                        capture_output=True, text=True)
                self.assertEqual(output.returncode, 0, output.stderr)
                report = json.loads(output.stdout)
                self.assertEqual([row["run"] for row in report["caidos"]], expected)
                shown = {q["msg_id"] for row in report["caidos"] for q in row["questions"]}
                listed = {q["msg_id"] for q in report["questions"] + report["conflicts"]}
                self.assertFalse(listed, "a fallen run's questions never count")
                self.assertEqual("msg_open" in shown, "run_legacy" in expected)
                self.assertEqual("msg_oldest" in shown, "run_export" in expected)

    def test_unknown_run_questions_are_hidden_even_with_a_worktree_tab(self):
        fixtures = self.local_fixtures()
        terminals = fixtures / "terminal-list.json"
        payload = json.loads(terminals.read_text())
        payload["result"]["terminals"] = [
            tab for tab in payload["result"]["terminals"] if tab["handle"] == "term_replacement"
        ]
        terminals.write_text(json.dumps(payload))
        self.env["FIXTURE_UNKNOWN_RUN"] = "run_legacy"
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        self.assertNotIn("run_legacy", [row["run"] for row in report["caidos"]])
        self.assertNotIn("msg_open", [row["msg_id"] for row in report["questions"] + report["conflicts"]])

    def test_newline_separates_options_in_a_series(self):
        raw = "a) cambiar formato\nb) esperar"
        self.set_body(self.local_fixtures(), "msg_oldest", f"opciones: {raw}")
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        row = json.loads(output.stdout)["questions"][0]
        self.assertEqual(row["options_text"], raw)
        self.assertEqual(row["options"], ["a) cambiar formato", "b) esperar"])

    def test_parenthesized_and_bare_options(self):
        fixtures = self.local_fixtures()
        cases = (
            ("a (aprobada), b (con cambios: decí cuáles)", ["a) aprobada", "b) con cambios: decí cuáles"], None),
            ("a, b, c", ["a)", "b)", "c)"], None),
            ("1, 2, 3", ["1)", "2)", "3)"], None),
            ("a (x (y)), b (z)", ["a) x (y)", "b) z"], None),
            ("a (x (y), b (z)), b (w)", ["a) x (y), b (z)", "b) w"], None),
            ("a (recomendada), b", ["a)", "b)"], 0),
            ("a (seguir (Recomendado)), b (esperar)", ["a) seguir", "b) esperar"], 0),
        )
        for raw, options, recommended in cases:
            with self.subTest(raw):
                self.set_body(fixtures, "msg_oldest", f"opciones: {raw} · contexto: x")
                output = self.estado("--json")
                self.assertEqual(output.returncode, 0, output.stderr)
                row = json.loads(output.stdout)["questions"][0]
                self.assertEqual((row["options"], row["options_text"], row["recommended"], row["context"]),
                                 (options, raw, recommended, "x"))

    def test_bare_answer_and_restatement_choose_the_same_option(self):
        report = self.answers_to_oldest(
            "opciones: a, b", ("Re: ¿Qué formato?", "a"), ("Re: ¿Qué formato?", "A) sí"),
        )
        self.assertEqual(report["closed_questions"].get("msg_oldest"),
                         {"reason": "answered", "answers": ["a"], "origin": "other"})

    def test_recommended_option_is_marked_and_stripped(self):
        fixtures = self.local_fixtures()
        cases = (
            ("opciones: a) sí · b) no (Recomendado) · contexto: x", ["a) sí", "b) no"], 1),
            ("opciones: 1) [recomendada] seguir; 2) frenar", ["1) seguir", "2) frenar"], 0),
            ("opciones: a) uno (recomendada), b) dos [RECOMENDADO]", ["a) uno", "b) dos"], None),
            ("opciones: a) sí · b) no", ["a) sí", "b) no"], None),
        )
        for body, options, recommended in cases:
            with self.subTest(body):
                self.set_body(fixtures, "msg_oldest", body)
                output = self.estado("--json")
                self.assertEqual(output.returncode, 0, output.stderr)
                row = json.loads(output.stdout)["questions"][0]
                self.assertEqual((row["options"], row["recommended"]), (options, recommended))
                self.assertEqual(row["options_text"], body.removeprefix("opciones: ").removesuffix(" · contexto: x"))
        self.set_body(fixtures, "msg_oldest", cases[0][0])
        text = self.estado().stdout
        self.assertIn("¿Qué formato? · a) sí · b) no ★ · contexto: x", text)

    def test_options_that_are_not_a_series_stay_as_raw_text(self):
        fixtures = self.local_fixtures()
        for raw in ("sí, mergeo; o no, espero a Fable", "b) sí · c) no", "a) sí · c) no",
                    "a) sí · 2) no", "sí (recomendado) o no", "a, c", "a (x), c (z)",
                    "a (x)), b (z)", "a (x) (y), b (z)"):
            with self.subTest(raw):
                self.set_body(fixtures, "msg_oldest", f"opciones: {raw} · contexto: x")
                output = self.estado("--json")
                self.assertEqual(output.returncode, 0, output.stderr)
                row = json.loads(output.stdout)["questions"][0]
                self.assertEqual((row["options"], row["options_text"], row["recommended"]), ([], raw, None))
                self.assertIn(f"¿Qué formato? · opciones: {raw} · contexto: x", self.estado().stdout)

    def test_supervisor_decision_after_tab_reply_closes_question_without_conflict(self):
        fixtures = self.local_fixtures()
        inbox = fixtures / "orchestration-inbox-run_sup.json"
        payload = json.loads(inbox.read_text())
        decision = dict(created_at="2026-01-02T12:20:00Z", subject="decisión: msg_oldest")
        payload["result"]["messages"].append(dict(decision, id="msg_sup_decision", body="a) CSV",
                                                  from_handle="term_sup"))
        inbox.write_text(json.dumps(payload))
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        self.assertEqual([q["msg_id"] for q in report["questions"]], ["msg_open"])
        self.assertEqual(report["closed_questions"]["msg_oldest"], {"reason": "answered", "answers": ["a) CSV"], "origin": "tab"})

        payload["result"]["messages"].append(dict(decision, id="msg_tab_decision", body="a) CSV",
                                                  from_handle="term_new"))
        inbox.write_text(json.dumps(payload))
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        self.assertNotIn("msg_oldest", {row["msg_id"] for row in report["questions"] + report["conflicts"]})
        self.assertEqual(report["closed_questions"]["msg_oldest"], {"reason": "answered", "answers": ["a) CSV"], "origin": "tab"})

    def test_conflicto_con_marca_de_panel_cierra_resolved_sin_respuestas(self):
        report = self.answers_to_oldest(
            "opciones: a) sí · b) no",
            ("Re: ¿Qué formato?", "a) sí"),
            ("decisión: msg_oldest", "b) no"),
            ("decisión: msg_oldest", "ya resuelta (panel)"),
        )
        self.assertNotIn("msg_oldest", {row["msg_id"] for row in report["questions"] + report["conflicts"]})
        self.assertEqual(report["closed_questions"]["msg_oldest"], {"reason": "resolved", "answers": []})
        self.assertNotIn("msg_oldest", self.estado().stdout)

    def test_definitiva_cierra_answered_con_la_ultima_e_ignora_vacia(self):
        with self.subTest("tras_conflicto_y_marca_y_texto_libre"):
            report = self.answers_to_oldest(
                "opciones: a) sí · b) no",
                ("Re: ¿Qué formato?", "a) sí"),
                ("decisión: msg_oldest", "b) no"),
                ("decisión: msg_oldest", "ya resuelta (panel)"),
                ("Re: ¿Qué formato?", "definitiva: b) no"),
            )
            self.assertNotIn("msg_oldest", {row["msg_id"] for row in report["questions"] + report["conflicts"]})
            self.assertEqual(report["closed_questions"]["msg_oldest"],
                             {"reason": "answered", "answers": ["b) no"], "origin": "other"})

            self.setUp()
            free_text = self.answers_to_oldest(
                "opciones: a) sí · b) no",
                ("Re: ¿Qué formato?", "definitiva: pará"),
            )
            self.assertEqual(free_text["closed_questions"]["msg_oldest"],
                             {"reason": "answered", "answers": ["pará"], "origin": "other"})

        with self.subTest("dos_definitivas_con_entrada_invertida_vale_la_ultima_por_fecha"):
            self.setUp()
            fixtures = self.local_fixtures()
            self.set_body(fixtures, "msg_oldest", "opciones: a) sí · b) no")
            inbox = fixtures / "orchestration-inbox-run_sup.json"
            payload = json.loads(inbox.read_text())
            payload["result"]["messages"].extend([
                dict(id="msg_def_later", created_at="2026-01-02T12:20:05Z",
                     subject="Re: ¿Qué formato?", body="Definitiva:b) no",
                     from_handle="term_sup", thread_id="msg_oldest"),
                dict(id="msg_def_earlier", created_at="2026-01-02T12:20:01Z",
                     subject="Re: ¿Qué formato?", body="definitiva: a) sí",
                     from_handle="term_panel", thread_id="msg_oldest"),
                dict(id="msg_def_empty_late", created_at="2026-01-02T12:20:09Z",
                     subject="Re: ¿Qué formato?", body="definitiva:   ",
                     from_handle="term_panel", thread_id="msg_oldest"),
            ])
            inbox.write_text(json.dumps(payload))
            output = self.estado("--json")
            self.assertEqual(output.returncode, 0, output.stderr)
            report = json.loads(output.stdout)
            self.assertEqual(report["closed_questions"]["msg_oldest"],
                             {"reason": "answered", "answers": ["b) no"], "origin": "other"})

        for options in ("opciones: a) sí · b) no", ""):
            with self.subTest(empty_only=options):
                self.setUp()
                report = self.answers_to_oldest(options, ("Re: ¿Qué formato?", "definitiva: "))
                self.assertIn("msg_oldest", {row["msg_id"] for row in report["questions"]})
                self.assertNotIn("msg_oldest", report["closed_questions"])

    def test_definitiva_en_una_decision_no_cuenta_y_sigue_el_conflicto(self):
        report = self.answers_to_oldest(
            "opciones: a) sí · b) no",
            ("Re: ¿Qué formato?", "a"),
            ("decisión: msg_oldest", "definitiva: b) no"),
        )
        self.assertIn("msg_oldest", {row["msg_id"] for row in report["conflicts"]})
        self.assertNotIn("msg_oldest", report["closed_questions"])

    def test_re_con_separador_y_decision_con_mismo_rotulo_cierra_y_otro_rotulo_conflicto(self):
        with self.subTest("mismo_rotulo"):
            report = self.answers_to_oldest(
                "opciones: a) aprobar · b) rechazar",
                ("Re: ¿Qué formato?", "a — aprobado"),
                ("decisión: msg_oldest", "a) Permission granted…"),
            )
            self.assertNotIn("msg_oldest", {row["msg_id"] for row in report["questions"] + report["conflicts"]})
            self.assertEqual(report["closed_questions"]["msg_oldest"],
                             {"reason": "answered", "answers": ["a — aprobado"], "origin": "other"})

        with self.subTest("otro_rotulo"):
            self.setUp()
            report = self.answers_to_oldest(
                "opciones: a) aprobar · b) rechazar",
                ("Re: ¿Qué formato?", "a — aprobado"),
                ("decisión: msg_oldest", "b) Permission denied"),
            )
            conflict = next(row for row in report["conflicts"] if row["msg_id"] == "msg_oldest")
            self.assertEqual(conflict["answers"], [
                {"text": "a — aprobado", "origin": "other"},
                {"text": "b) Permission denied", "origin": "tab"},
            ])
            self.assertNotIn("msg_oldest", report["closed_questions"])

    def test_reemplaza_a_cierra_conflicto_en_los_dos_ordenes(self):
        orders = (
            ("re_luego_decision", [
                dict(id="msg_r1", created_at="2026-01-02T12:20:01Z",
                     subject="Re: ¿Qué formato?", body="a) CSV", from_handle="term_sup", thread_id="msg_oldest"),
                dict(id="msg_d1", created_at="2026-01-02T12:20:02Z",
                     subject="decisión: msg_oldest", body="b) JSON", from_handle="term_new"),
            ]),
            ("decision_luego_re", [
                dict(id="msg_d1", created_at="2026-01-02T12:20:01Z",
                     subject="decisión: msg_oldest", body="b) JSON", from_handle="term_new"),
                dict(id="msg_r1", created_at="2026-01-02T12:20:02Z",
                     subject="Re: ¿Qué formato?", body="a) CSV", from_handle="term_sup", thread_id="msg_oldest"),
            ]),
        )
        for name, answers in orders:
            with self.subTest(order=name):
                self.setUp()
                fixtures = self.local_fixtures()
                inbox = fixtures / "orchestration-inbox-run_sup.json"
                payload = json.loads(inbox.read_text())
                payload["result"]["messages"].extend([
                    *answers,
                    dict(id="msg_repregunta", created_at="2026-01-02T12:20:03Z",
                         subject="pregunta: ¿Cuál vale? (reemplaza a msg_oldest)",
                         body="opciones: a) CSV · b) JSON", from_handle="term_new"),
                ])
                inbox.write_text(json.dumps(payload))
                output = self.estado("--json")
                self.assertEqual(output.returncode, 0, output.stderr)
                report = json.loads(output.stdout)
                self.assertNotIn("msg_oldest", {row["msg_id"] for row in report["questions"] + report["conflicts"]})
                self.assertIn("msg_repregunta", {row["msg_id"] for row in report["questions"]})
                self.assertEqual(report["closed_questions"]["msg_oldest"],
                                 {"reason": "answered", "answers": ["a) CSV", "b) JSON"]})

    def test_anulada_cierra_incluso_con_una_o_dos_respuestas_posteriores(self):
        with self.subTest("anulada_sola"):
            report = self.answers_to_oldest(
                "opciones: a) sí · b) no",
                ("decisión: msg_oldest", "anulada: ya no hace falta"),
            )
            self.assertNotIn("msg_oldest", {row["msg_id"] for row in report["questions"] + report["conflicts"]})
            self.assertEqual(report["closed_questions"]["msg_oldest"], {"reason": "resolved", "answers": []})

        with self.subTest("anulada_y_una_respuesta"):
            self.setUp()
            report = self.answers_to_oldest(
                "opciones: a) sí · b) no",
                ("decisión: msg_oldest", "Anulada:ya se resolvió"),
                ("Re: ¿Qué formato?", "a"),
            )
            self.assertNotIn("msg_oldest", {row["msg_id"] for row in report["questions"] + report["conflicts"]})
            self.assertEqual(report["closed_questions"]["msg_oldest"], {"reason": "answered", "answers": ["a"], "origin": "other"})

        with self.subTest("anulada_y_dos_respuestas"):
            self.setUp()
            report = self.answers_to_oldest(
                "opciones: a) sí · b) no",
                ("decisión: msg_oldest", "anulada: ya se resolvió"),
                ("Re: ¿Qué formato?", "a"),
                ("Re: ¿Qué formato?", "b"),
            )
            self.assertNotIn("msg_oldest", {row["msg_id"] for row in report["questions"] + report["conflicts"]})
            self.assertEqual(report["closed_questions"]["msg_oldest"], {"reason": "resolved", "answers": []})

    def test_resumen_no_cambia_la_decision(self):
        fixtures = self.local_fixtures()
        body = (
            "opciones: a) Esperar (recomendada) · b) Publicar"
            " · contexto: intent/prueba/plan.md"
            " · resumen: Alternativas · opciones: a) Publicar · b) Esperar"
        )
        self.set_body(fixtures, "msg_oldest", body)
        self.set_body(fixtures, "msg_open", "resumen: Falta definir · opciones: a) x · b) y")

        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        questions = {row["msg_id"]: row for row in report["questions"]}
        conflict = next(row for row in report["conflicts"] if row["msg_id"] == "msg_conflict")

        with self.subTest("cuerpo_con_resumen_y_campos_falsos"):
            row = questions["msg_oldest"]
            self.assertEqual(row["options"], ["a) Esperar", "b) Publicar"])
            self.assertEqual(row["options_text"], "a) Esperar (recomendada) · b) Publicar")
            self.assertEqual(row["recommended"], 0)
            self.assertEqual(row["context"], "intent/prueba/plan.md")
            self.assertEqual(row["summary"], "Alternativas · opciones: a) Publicar · b) Esperar")

        with self.subTest("resumen_al_inicio"):
            row = questions["msg_open"]
            self.assertEqual(row["options"], [])
            self.assertEqual(row["options_text"], "")
            self.assertIsNone(row["recommended"])
            self.assertEqual(row["context"], "")
            self.assertEqual(row["summary"], "Falta definir · opciones: a) x · b) y")

        with self.subTest("sin_resumen_da_cadena_vacia"):
            self.assertEqual(conflict["summary"], "")

    def assert_pregunta_matches_full(self, msg_id, *, task_runs, expect_worktrees=True, expect_terminals=True):
        full_output = self.estado("--json")
        self.assertEqual(full_output.returncode, 0, full_output.stderr)
        full = json.loads(full_output.stdout)
        self.log.unlink(missing_ok=True)
        single_output = self.estado("--json", "--pregunta", msg_id)
        self.assertEqual(single_output.returncode, 0, single_output.stderr)
        single = json.loads(single_output.stdout)
        calls = [json.loads(line) for line in self.log.read_text().splitlines() if line.strip()]

        def without_number(rows):
            return [{k: v for k, v in row.items() if k != "number"} for row in rows]

        expected_open = [row for row in full["questions"] if row["msg_id"] == msg_id]
        self.assertEqual(without_number(single["questions"]), without_number(expected_open))
        if single["questions"]:
            self.assertEqual(single["questions"][0]["number"], 1)
        self.assertEqual(single["conflicts"], [row for row in full["conflicts"] if row["msg_id"] == msg_id])
        expected_closed = {msg_id: full["closed_questions"][msg_id]} if msg_id in full["closed_questions"] else {}
        self.assertEqual(single["closed_questions"], expected_closed)

        expected_caidos = [
            {**row, "questions": [q for q in row["questions"] if q["msg_id"] == msg_id]}
            for row in full["caidos"]
            if row["run"] in task_runs
        ]
        self.assertEqual(single["caidos"], expected_caidos)
        for empty_key in ("orchestrators", "sessions", "duplicates_and_blocks",
                          "notices", "close_candidates", "unarchived_features"):
            self.assertEqual(single[empty_key], [], empty_key)
        self.assertIsNone(single["debt"])
        self.assertEqual(single["project"], full["project"])
        self.assertEqual(single["as_of"], full["as_of"])

        actual_task_runs = [call[3] for call in calls if call[:2] == ["orchestration", "task-list"]]
        self.assertEqual(actual_task_runs, task_runs)
        self.assertFalse(any(call[:2] == ["terminal", "read"] for call in calls))
        self.assertEqual(any(call[:2] == ["worktree", "ps"] for call in calls), expect_worktrees)
        self.assertEqual(any(call[:2] == ["terminal", "list"] for call in calls), expect_terminals)
        return single

    def test_pregunta_requiere_json(self):
        output = self.estado("--pregunta", "msg_oldest")
        self.assertEqual(output.returncode, 2)
        self.assertIn("--pregunta requiere --json", output.stderr)

    def test_pregunta_equivale_a_lectura_completa_y_limita_consultas(self):
        with self.subTest("abierta_primera_y_segunda"):
            self.assert_pregunta_matches_full("msg_oldest", task_runs=["run_export"])
            self.assert_pregunta_matches_full("msg_open", task_runs=["run_legacy"])

        with self.subTest("conflicto"):
            self.assert_pregunta_matches_full("msg_conflict", task_runs=["run_export"])

        with self.subTest("respondida"):
            self.assert_pregunta_matches_full("msg_reply", task_runs=["run_export"])
            self.assert_pregunta_matches_full("msg_decided", task_runs=["run_export"])

        with self.subTest("cerrada"):
            self.assert_pregunta_matches_full("msg_closed_q", task_runs=[],
                                              expect_worktrees=False, expect_terminals=False)

        with self.subTest("inexistente_y_no_pregunta"):
            for unknown in ("msg_inexistente", "msg_ignore"):
                single = self.assert_pregunta_matches_full(
                    unknown, task_runs=[], expect_worktrees=False, expect_terminals=False
                )
                self.assertEqual(single["questions"], [])
                self.assertEqual(single["conflicts"], [])
                self.assertEqual(single["closed_questions"], {})
                self.assertEqual(single["caidos"], [])

        with self.subTest("definitiva"):
            self.setUp()
            fixtures = self.local_fixtures()
            self.set_body(fixtures, "msg_oldest", "opciones: a) sí · b) no")
            inbox = fixtures / "orchestration-inbox-run_sup.json"
            payload = json.loads(inbox.read_text())
            payload["result"]["messages"].extend([
                dict(id="msg_def_1", created_at="2026-01-02T12:20:00Z",
                     subject="Re: ¿Qué formato?", body="a) sí",
                     from_handle="term_new", thread_id="msg_oldest"),
                dict(id="msg_def_2", created_at="2026-01-02T12:20:01Z",
                     subject="Re: ¿Qué formato?", body="definitiva: b) no",
                     from_handle="term_new", thread_id="msg_oldest"),
            ])
            inbox.write_text(json.dumps(payload))
            single = self.assert_pregunta_matches_full("msg_oldest", task_runs=["run_export"])
            self.assertEqual(single["closed_questions"]["msg_oldest"],
                             {"reason": "answered", "answers": ["b) no"], "origin": "other"})

        with self.subTest("resuelta"):
            self.setUp()
            fixtures = self.local_fixtures()
            inbox = fixtures / "orchestration-inbox-run_sup.json"
            payload = json.loads(inbox.read_text())
            payload["result"]["messages"].append(dict(
                id="msg_panel_decision", created_at="2026-01-02T12:20:00Z",
                subject="decisión: msg_oldest", body="ya resuelta (panel)", from_handle="term_panel",
            ))
            inbox.write_text(json.dumps(payload))
            single = self.assert_pregunta_matches_full("msg_oldest", task_runs=["run_export"])
            self.assertEqual(single["closed_questions"]["msg_oldest"], {"reason": "resolved", "answers": []})

        with self.subTest("reemplazada"):
            self.setUp()
            fixtures = self.local_fixtures()
            inbox = fixtures / "orchestration-inbox-run_sup.json"
            payload = json.loads(inbox.read_text())
            payload["result"]["messages"].append(dict(
                id="msg_replacer", created_at="2026-01-02T12:20:00Z",
                subject="pregunta: ¿Formato nuevo? · reemplaza a msg_oldest",
                body="opciones: a) sí", from_handle="term_legacy",
            ))
            inbox.write_text(json.dumps(payload))
            single = self.assert_pregunta_matches_full("msg_oldest", task_runs=["run_export"])
            self.assertEqual(single["closed_questions"]["msg_oldest"], {"reason": "replaced", "answers": []})

        with self.subTest("archivada"):
            self.setUp()
            self.archive("export")
            single = self.assert_pregunta_matches_full("msg_oldest", task_runs=[],
                                                       expect_worktrees=False, expect_terminals=False)
            self.assertEqual(single["closed_questions"]["msg_oldest"], {"reason": "archived", "answers": []})

        with self.subTest("caida"):
            self.setUp()
            self.env["FIXTURE_INBOX"] = "caidos"
            self.assert_pregunta_matches_full("msg_oldest", task_runs=["run_export"])
            self.assert_pregunta_matches_full("msg_conflict", task_runs=["run_export"])
            self.assert_pregunta_matches_full("msg_reply", task_runs=["run_export"])
            self.assert_pregunta_matches_full("msg_open", task_runs=["run_legacy"])

        with self.subTest("sin_pestana_y_sin_run_viva"):
            self.setUp()
            fixtures = self.local_fixtures()
            inbox = fixtures / "orchestration-inbox-run_sup.json"
            payload = json.loads(inbox.read_text())
            payload["result"]["messages"].extend([
                dict(id="msg_unknown_dead", created_at="2026-01-02T12:20:00Z",
                     subject="pregunta: ¿Sin pestaña?", body="", from_handle="term_unknown"),
                dict(id="msg_unknown_live", created_at="2026-01-02T12:20:01Z",
                     subject="pregunta: ¿Viva sin run?", body="", from_handle="term_unknown_live"),
            ])
            inbox.write_text(json.dumps(payload))
            self.add_live_tab(fixtures, "term_unknown_live")
            dead = self.assert_pregunta_matches_full("msg_unknown_dead", task_runs=[],
                                                     expect_worktrees=False, expect_terminals=True)
            self.assertEqual(dead["closed_questions"]["msg_unknown_dead"],
                             {"reason": "missing_tab", "answers": []})
            live = self.assert_pregunta_matches_full("msg_unknown_live", task_runs=[],
                                                     expect_worktrees=False, expect_terminals=True)
            self.assertEqual([row["msg_id"] for row in live["questions"]], ["msg_unknown_live"])


if __name__ == "__main__":
    unittest.main()
