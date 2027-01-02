import contextlib
import hashlib
import io
import json
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch


# Sin `__pycache__` junto a los scripts cargados, ni desde acá ni desde sus subprocesos.
sys.dont_write_bytecode = True
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

TESTS = Path(__file__).resolve().parent
ESTADO = TESTS.parent / "skills/supervisar/scripts/estado"


# Una sola fecha por corrida, también para el orca falso: si cada uno leyera el reloj, una corrida
# que cruza la medianoche UTC compararía fechas con un día de diferencia.
TODAY = datetime.now(timezone.utc).date()
os.environ["FIXTURE_TODAY"] = TODAY.isoformat()


def fixture_stamp(time, days=1):
    """Inbox date as the fake orca shifts it (see FIXTURE_AGE_DAYS)."""
    return f"{TODAY - timedelta(days=days)}T{time}Z"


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
        self.home = self.repo / "fixture-home"
        self.control = self.home / ".local/state/supervisar-control/repos" / hashlib.sha256(
            os.fsencode((self.repo / ".git").resolve())).hexdigest()
        self.control.mkdir(parents=True)
        self.log = self.repo / "calls"
        fake = self.repo / "orca"
        fake.symlink_to(TESTS / "orca/orca")
        self.env = dict(os.environ, HOME=str(self.home), PATH=f"{self.repo}:{os.environ['PATH']}",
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

    def _set_oldest(self, question_body, *extra_messages):
        inbox = self.local_fixtures() / "orchestration-inbox-run_sup.json"
        payload = json.loads(inbox.read_text())
        question = next(row for row in payload["result"]["messages"] if row["id"] == "msg_oldest")
        question["body"] = question_body
        for index, msg in enumerate(extra_messages):
            row = dict(
                id=f"msg_adv_{index}",
                created_at=f"2026-01-02T12:{10 + index:02d}:00Z",
                sequence=index + 1,
                from_handle="term_other",
                thread_id="msg_oldest",
            )
            row.update(msg)
            payload["result"]["messages"].append(row)
        inbox.write_text(json.dumps(payload))

    def _json_report(self):
        res = self.estado("--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout), res.stderr

    def test_respuesta_vacia_no_debe_ocultar_pregunta_ni_pisar_texto_libre(self):
        self._set_oldest(
            "opciones: a) sí · b) no",
            dict(subject="Re: ¿Qué formato?", body="   \n\t  "),
        )
        report, _ = self._json_report()
        oldest = next(q for q in report["questions"] if q["msg_id"] == "msg_oldest")
        self.assertNotIn(
            "free_text", oldest,
            f"una respuesta vacía/solo espacios ocultó la pregunta como free_text={oldest.get('free_text')!r}",
        )
        self.assertIn("number", oldest)

    def test_respuesta_vacia_posterior_no_debe_borrar_texto_libre_previo(self):
        self._set_oldest(
            "opciones: a) sí · b) no",
            dict(subject="Re: ¿Qué formato?", body="consultalo mañana"),
            dict(subject="Re: ¿Qué formato?", body="   \n  "),
        )
        report, _ = self._json_report()
        oldest = next(q for q in report["questions"] if q["msg_id"] == "msg_oldest")
        self.assertEqual(
            oldest.get("free_text"), "consultalo mañana",
            f"una respuesta vacía posterior borró el texto libre previo: quedó {oldest.get('free_text')!r}",
        )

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
                         {"reason": "answered", "answers": ["a) CSV"], "origin": "other",
                          "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?"})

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
        self.assertEqual(closed["msg_reply"], {
            "reason": "answered", "answers": ["Sí"], "origin": "other",
            "terminal": "term_new", "created_at": fixture_stamp("12:03:00"), "question": "¿Se publica?",
        })
        self.assertEqual(closed["msg_decided"], {
            "reason": "answered", "answers": ["Sí"], "origin": "tab",
            "terminal": "term_new", "created_at": fixture_stamp("12:04:00"), "question": "¿Se archiva?",
        })
        self.assertEqual(closed["msg_oldest"], {
            "reason": "resolved", "answers": [],
            "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?",
        })
        self.assertEqual(closed["msg_closed_q"], {
            "reason": "closed", "answers": [],
            "terminal": "term_closed", "created_at": fixture_stamp("12:09:00"), "question": "¿Se cierra?",
        })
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
        terminal_file = fixtures / "terminal-list.json"
        terminals = json.loads(terminal_file.read_text())
        del terminals["result"]["terminals"][0]  # run_export's tab is gone
        terminal_file.write_text(json.dumps(terminals))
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
        self.assertEqual(report["closed_questions"]["msg_oldest"], {
            "reason": "superseded", "answers": [],
            "terminal": None, "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?",
        })

    def test_newer_alta_supersedes_only_a_dead_tab_on_the_same_branch(self):
        fixtures = self.local_fixtures()
        inbox = fixtures / "orchestration-inbox-run_sup.json"
        terminal_file = fixtures / "terminal-list.json"
        messages = json.loads(inbox.read_text())
        terminals = json.loads(terminal_file.read_text())
        # pane: the pane key of run_export's alta; only "tab_new:leaf_new" is still open.
        for tab_alive, branch, superseded, pane, last_branch in (
            (True, "feat/export", False, None, None),
            (True, "feat/other", False, None, None),
            (False, "feat/other", False, None, None),
            (False, "feat/export", True, None, None),
            (False, "feat/export", True, "tab_gone:leaf_gone", None),
            (False, "feat/export", False, "tab_new:leaf_new", None),
            (False, "feat/export", True, None, "feat/other"),
        ):
            with self.subTest(tab_alive=tab_alive, branch=branch, pane=pane, last_branch=last_branch):
                payload = json.loads(json.dumps(messages))
                payload["result"]["messages"].append(dict(
                    id="msg_new_alta", created_at="2026-01-02T12:19:00Z",
                    subject="alta: intent/export/intent.md", from_handle="term_export_new",
                    body=f"proyecto: $REPO/export · rama: {branch} · run: run_export_new"))
                if last_branch:
                    payload["result"]["messages"].append(dict(
                        id="msg_last_alta", created_at="2026-01-02T12:20:00Z",
                        subject="alta: intent/export/intent.md", from_handle="term_last",
                        body=f"proyecto: $REPO/export · rama: {last_branch} · run: run_last"))
                    self.env["FIXTURE_UNKNOWN_RUN"] = "run_last"
                if pane:
                    next(row for row in payload["result"]["messages"]
                         if row["id"] == "msg_alta_11")["sender_pane_key"] = pane
                inbox.write_text(json.dumps(payload))
                rows = [row for row in terminals["result"]["terminals"]
                        if tab_alive or row["handle"] != "term_new"]
                terminal_file.write_text(json.dumps(dict(
                    terminals, result={"terminals": [
                        *rows, {"handle": "term_export_new", "tabId": "tab_new", "leafId": "leaf_new"}]})))

                for args in ((), ("--pregunta", "msg_oldest")):
                    output = self.estado("--json", *args)
                    self.assertEqual(output.returncode, 0, output.stderr)
                    report = json.loads(output.stdout)
                    shown = [q["msg_id"] for q in report["questions"]]
                    shown += [q["msg_id"] for row in report["caidos"] for q in row["questions"]]
                    self.assertEqual("msg_oldest" in shown, not superseded, (args, report["closed_questions"]))
                    self.assertEqual(report["closed_questions"].get("msg_oldest"),
                                     {"reason": "superseded", "answers": [], "terminal": None,
                                  "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?"}
                                 if superseded else None, args)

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

    def test_dormidas_requires_explicit_null_pty_and_current_registration(self):
        fixtures = self.local_fixtures()
        terminal_file = fixtures / "terminal-list.json"
        payload = json.loads(terminal_file.read_text())
        rows = payload["result"]["terminals"]
        registered = rows[0]
        registered.update(connected=True, verdict="exited")
        for invalid in ({}, {"ptyId": "pty_live"}, {"ptyId": False}, {"ptyId": 0}):
            with self.subTest(invalid=invalid):
                registered.pop("ptyId", None)
                registered.update(invalid)
                terminal_file.write_text(json.dumps(payload))
                report, _ = self._json_report()
                self.assertEqual(report["dormidas"], [])
                self.assertEqual(report["questions"][0]["terminal"], "term_new")

        registered["ptyId"] = None
        rows[1].update(ptyId=None, connected=True, verdict="exited")
        rows[2].update(ptyId=None, connected=True, verdict="exited")
        terminal_file.write_text(json.dumps(payload))
        for paused in (False, True):
            with self.subTest(paused=paused):
                if paused:
                    (self.repo / ".git/supervisar/pausas").write_text("export\n")
                report, stderr = self._json_report()
                self.assertEqual(report["dormidas"], [{
                    "run": "run_export", "intent": "intent/export/intent.md",
                    "msg_id": "msg_alta_11", "created_at": fixture_stamp("12:11:00"),
                    "questions": [], "session": "session-new", "profile": "claude-personal",
                    "worktree": str(self.repo / "export"), "effort": "medium",
                    "status": None, "terminal": "term_new",
                    "waiting": "Espera tu respuesta: ¿Qué formato? (y 1 más)", "te_toca": True, "waiting_msg": "msg_oldest",
                }])
                self.assertEqual(report["caidos"], [])
                self.assertEqual(report["suspendidos"], [])
                self.assertEqual([q["msg_id"] for q in report["questions"]], ["msg_oldest", "msg_open"])
                self.assertTrue(next(r for r in report["sessions"] if r["run"] == "run_export")["live"])
                self.assertEqual(json.loads(stderr)["dormidas"], 1)
                self.assertIn("## Orquestadores dormidos\n- `run_export`", self.estado().stdout)
        self.archive("export")
        report, _ = self._json_report()
        self.assertEqual(report["dormidas"], [])

    def test_dormidas_finds_the_registered_pane_after_orca_changes_the_handle(self):
        fixtures = self.local_fixtures()
        terminal_file = fixtures / "terminal-list.json"
        inbox_file = fixtures / "orchestration-inbox-run_sup.json"
        payload, mail = json.loads(terminal_file.read_text()), json.loads(inbox_file.read_text())
        rows = payload["result"]["terminals"]
        alta = next(row for row in mail["result"]["messages"] if row["id"] == "msg_alta_11")
        sleeping = dict(worktreePath="$REPO/export", ptyId=None, connected=True, verdict="exited")
        woken = dict(sleeping, handle="term_woken", tabId="tab_alta", leafId="leaf_alta")
        other = dict(sleeping, handle="term_other_tab", tabId="tab_alta", leafId="leaf_other")
        rows[0:1] = [other, woken]

        def report_for(pane=..., row=woken):
            alta.pop("sender_pane_key", None)
            if pane is not ...:
                alta["sender_pane_key"] = pane
            rows[1] = row
            terminal_file.write_text(json.dumps(payload))
            inbox_file.write_text(json.dumps(mail))
            return self._json_report()[0]

        for paused in (False, True):
            if paused:
                (self.repo / ".git/supervisar/pausas").write_text("export\n")
            with self.subTest(paused=paused):
                report = report_for("tab_alta:leaf_alta")
                self.assertEqual([(r["run"], r["terminal"]) for r in report["dormidas"]],
                                 [("run_export", "term_woken")])
                self.assertEqual(report["caidos"], [])
                self.assertEqual(report["suspendidos"], [])
            unmatched = [dict(pane=value) for value in (..., None, 7, ["tab_alta:leaf_alta"], "tab_alta:leaf_gone")]
            unmatched += [dict(pane="tab_alta:leaf_alta", row={k: v for k, v in woken.items() if k != missing})
                          for missing in ("tabId", "leafId")]
            unmatched.append(dict(pane="tab_alta:leaf_alta", row=dict(woken, worktreePath="$REPO/legacy")))
            for case in unmatched:
                with self.subTest(paused=paused, **case):
                    report = report_for(**case)
                    self.assertEqual(report["dormidas"], [])
                    self.assertEqual([r["run"] for r in report["suspendidos"]], ["run_export"] if paused else [])

    def test_free_text_question_reports_the_tab_of_its_pane_after_a_handle_change(self):
        reply = dict(id="msg_free", subject="Re: pregunta", thread_id="msg_oldest",
                     from_handle="term_sup", body="consultalo mañana")
        self._set_oldest("opciones: a) sí · b) no", reply)
        fixtures = self.repo / "fixtures/orca"
        terminal_file = fixtures / "terminal-list.json"
        inbox_file = fixtures / "orchestration-inbox-run_sup.json"
        payload, mail = json.loads(terminal_file.read_text()), json.loads(inbox_file.read_text())
        payload["result"]["terminals"][0:1] = [dict(
            handle="term_woken", worktreePath="$REPO/export", tabId="tab_alta", leafId="leaf_alta",
            ptyId="pty", connected=True, verdict="live")]
        terminal_file.write_text(json.dumps(payload))
        for pane, expected in (("tab_alta:leaf_alta", "term_woken"), ("tab_alta:leaf_gone", None)):
            with self.subTest(pane=pane):
                next(row for row in mail["result"]["messages"]
                     if row["id"] == "msg_alta_11")["sender_pane_key"] = pane
                inbox_file.write_text(json.dumps(mail))
                report, _ = self._json_report()
                question = next(q for q in report["questions"] if q["msg_id"] == "msg_oldest")
                self.assertEqual((question["free_text"], question["terminal"]),
                                 ("consultalo mañana", expected))

    def test_dormidas_skips_a_run_replaced_by_a_newer_alta_in_another_inbox(self):
        fixtures = self.local_fixtures()
        terminal_file = fixtures / "terminal-list.json"
        inbox_file = fixtures / "orchestration-inbox-run_sup.json"
        payload, mail = json.loads(terminal_file.read_text()), json.loads(inbox_file.read_text())
        payload["result"]["terminals"][0].update(ptyId=None, connected=True, verdict="exited")
        terminal_file.write_text(json.dumps(payload))
        report, _ = self._json_report()
        self.assertEqual([row["run"] for row in report["dormidas"]], ["run_export"])
        alta = next(row for row in mail["result"]["messages"] if row["id"] == "msg_alta_11")
        mail["result"]["messages"] = [dict(
            alta, id="msg_alta_newer", created_at="2026-01-02T13:00:00Z", sequence=10_000,
            from_handle="term_elsewhere", body=alta["body"].replace("run_export", "run_export_next"))]
        (fixtures / "orchestration-inbox-run_other.json").write_text(json.dumps(mail))
        report, _ = self._json_report()
        self.assertEqual(report["dormidas"], [])

    def test_replaces_transitive_original_case_and_send_order(self):
        self._set_oldest(
            "opciones: a) sí · b) no",
            dict(id="msg_B", created_at="2026-01-02T12:20:00Z", from_handle="term_new",
                 subject="pregunta: B reemplaza a MSG_OLDEST y msg_future", body=""),
            dict(id="msg_C", created_at="2026-01-02T12:21:00Z", from_handle="term_new",
                 subject="pregunta: C reemplaza a msg_b y msg_open", body=""),
            dict(id="msg_future", created_at="2026-01-02T12:22:00Z", from_handle="term_new",
                 subject="pregunta: future", body=""),
        )
        report, _ = self._json_report()
        opened = {row["msg_id"]: row for row in report["questions"]}
        self.assertEqual(opened["msg_C"]["replaces"], ["msg_oldest", "msg_open", "msg_B"])
        self.assertEqual(opened["msg_future"]["replaces"], [])
        for msg_id in ("msg_oldest", "msg_open", "msg_B"):
            self.assertEqual(report["closed_questions"][msg_id]["reason"], "replaced")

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
                 status="inactive", effort="medium", waiting="Espera tu respuesta: ¿Qué formato? (y 1 más)",
                 te_toca=True, waiting_msg="msg_oldest", questions=[
                     dict(msg_id="msg_oldest", run="run_export", intent="intent/export/intent.md",
                          orchestrator="orq-export", created_at=fixture_stamp("12:02:00"),
                          question="¿Qué formato?", options=["a) CSV", "b) JSON"],
                          options_text="a) CSV, b) JSON", recommended=None,
                          context="intent", summary="", terminal=None, replaces=[]),
                     dict(msg_id="msg_conflict", run="run_export", intent="intent/export/intent.md",
                          orchestrator="orq-export", created_at=fixture_stamp("12:05:00"),
                          question="¿Lo aprobás?", options=[], options_text="", recommended=None,
                          context="", summary="", terminal=None, replaces=[],
                          answers=[dict(text="No", origin="tab"), dict(text="Sí", origin="other")]),
                 ]),
            dict(run="run_legacy", intent="intent/legacy/intent.md", msg_id="msg_alta_6",
                 created_at=fixture_stamp("12:06:00"),
                 session=None, profile=None, worktree=str(self.repo / "legacy"), status="inactive", effort="high",
                 waiting="Espera tu respuesta: ¿Qué sigue?", te_toca=True, waiting_msg="msg_open", questions=[
                     dict(msg_id="msg_open", run="run_legacy", intent="intent/legacy/intent.md",
                          orchestrator="orq-legacy", created_at=fixture_stamp("12:07:00"),
                          question="¿Qué sigue?", options=["a) esperar"], options_text="a) esperar",
                          recommended=None, context="", summary="", terminal=None, replaces=[]),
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

    def test_el_orca_falso_y_fixture_stamp_coinciden_si_la_corrida_cruza_la_medianoche(self):
        class Manana(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime.now(tz) + timedelta(days=1)

        salida = io.StringIO()
        with patch("datetime.datetime", Manana), patch.dict(os.environ, self.env), \
                patch.object(sys, "argv", ["orca", "orchestration", "inbox", "--limit", "100"]), \
                contextlib.redirect_stdout(salida), self.assertRaises(SystemExit):
            runpy.run_path(str(TESTS / "orca/orca"))
        row = next(row for row in json.loads(salida.getvalue())["result"]["messages"] if row["id"] == "msg_oldest")
        self.assertEqual(row["created_at"], fixture_stamp("12:02:00"))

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
                                 {"reason": "answered", "answers": ["a"], "origin": "supervisor",
                                  "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?"})

    def test_respuesta_ambigua_no_cierra(self):
        report = self.answers_to_oldest("opciones: a) sí · b) no", ("Re: ¿Qué formato?", "no sé"))
        self.assertIn("msg_oldest", {row["msg_id"] for row in report["questions"]})
        self.assertNotIn("msg_oldest", report["closed_questions"])

    def test_free_text_keeps_question_open_without_number_or_authorization(self):
        batch = "export@0123456789ab"
        report = self.answers_to_oldest(
            f"tanda: {batch} 1/1 · opciones: a) sí · b) no",
            ("Re: ¿Qué formato?", "no sé"), ("Re: ¿Qué formato?", "consultalo\nmañana"),
        )
        row = next(q for q in report["questions"] if q["msg_id"] == "msg_oldest")
        self.assertEqual(row["free_text"], "consultalo\nmañana")
        self.assertNotIn("number", row)
        self.assertNotIn("msg_oldest", report["closed_questions"])
        self.assertNotIn("msg_oldest", {q["msg_id"] for q in report["conflicts"]})
        self.assertFalse(report["batch"][batch]["complete"])
        self.assertEqual(report["batch"][batch]["answered"], 0)
        self.assertEqual(report["batch"][batch]["open"], 1)
        self.assertEqual(next(q["number"] for q in report["questions"] if q["msg_id"] == "msg_open"), 1)
        markdown = self.estado()
        self.assertEqual(markdown.returncode, 0, markdown.stderr)
        self.assertIn("1. `msg_open`", markdown.stdout)
        self.assertNotIn("1. `msg_oldest`", markdown.stdout)
        self.assertIn("## Contestadas con otro texto, a la espera del orquestador", markdown.stdout)
        self.assertIn("consultalo mañana", markdown.stdout)
        targeted = json.loads(self.estado("--json", "--pregunta", "msg_oldest").stdout)
        self.assertEqual(targeted["questions"], [row])

        # All three authorization commands use this shared verifier; a batch uses non-strict mode.
        mail = json.loads((self.repo / "fixtures/orca/orchestration-inbox-run_sup.json").read_text())["result"]["messages"]
        for msg in mail:
            msg.setdefault("to_handle", "run:run_sup")
        (self.run_file.parent / "respuestas.jsonl").write_text(
            "\n".join(json.dumps({"reply_id": f"msg_answer_{i}", "canal": "panel"}) for i in range(2)) + "\n"
        )
        check = subprocess.run(
            [sys.executable, "-c",
             "import control, json, sys; mail=json.load(sys.stdin); "
             "assert control.respuesta_de_denis(sys.argv[1], 'msg_oldest', mail=mail) is None; "
             "assert control.respuesta_de_denis(sys.argv[1], 'msg_oldest', mail=mail, estricta=True) is None; "
             "mail = [m for m in mail if m['id'] != 'msg_answer_0']; "
             "next(m for m in mail if m['id'] == 'msg_answer_1')['body'] = 'a'; "
             "assert control.respuesta_de_denis(sys.argv[1], 'msg_oldest', mail=mail) == 'a'; "
             "assert control.respuesta_de_denis(sys.argv[1], 'msg_oldest', mail=mail, estricta=True) == 'a'",
             str(self.repo)], input=json.dumps(mail), text=True, capture_output=True,
            env=dict(self.env, PYTHONPATH=str(ESTADO.parent)),
        )
        self.assertEqual(check.returncode, 0, check.stderr)

    def test_free_text_can_still_be_closed_by_option_or_definitive(self):
        for body, expected in (("a", "a"), ("definitiva: otra cosa", "otra cosa")):
            with self.subTest(body=body):
                self.setUp()
                report = self.answers_to_oldest(
                    "opciones: a) sí · b) no",
                    ("Re: ¿Qué formato?", "no sé"), ("Re: ¿Qué formato?", body),
                )
                self.assertNotIn("msg_oldest", {q["msg_id"] for q in report["questions"]})
                self.assertEqual(report["closed_questions"]["msg_oldest"],
                                 {"reason": "answered", "answers": [expected], "origin": "other",
                                  "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?"})

    def test_rotulo_con_separador_vale(self):
        for body in ("a — Denis aprueba", "a – x", "a - x", "a: x", "a. x", "a, x", "A—x"):
            with self.subTest(body=body):
                self.setUp()
                report = self.answers_to_oldest(
                    "opciones: a) sí · b) no", ("Re: ¿Qué formato?", body), ("Re: ¿Qué formato?", "a"),
                )
                self.assertEqual(report["closed_questions"].get("msg_oldest"),
                                 {"reason": "answered", "answers": [body], "origin": "other",
                                  "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?"})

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
                         {"reason": "answered", "answers": ["A: exportar"], "origin": "other",
                          "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?"})

    def test_misma_opcion_distinto_texto_no_es_conflicto(self):
        report = self.answers_to_oldest(
            "opciones: a) sí · b) no", ("Re: ¿Qué formato?", "no sé"),
            ("Re: ¿Qué formato?", "a"), ("decisión: msg_oldest", "A) sí, dale"),
        )
        self.assertNotIn("msg_oldest", {row["msg_id"] for row in report["conflicts"]})
        self.assertEqual(report["closed_questions"]["msg_oldest"], {
            "reason": "answered", "answers": ["a"], "origin": "other",
            "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?",
        })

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
                         {"reason": "answered", "answers": ["Dale, exportá los dos"], "origin": "other",
                          "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?"})

    def test_decision_texto_libre_cierra(self):
        report = self.answers_to_oldest("opciones: a) sí · b) no", ("decisión: msg_oldest", "dale, la a"))
        self.assertEqual(report["closed_questions"]["msg_oldest"],
                         {"reason": "answered", "answers": ["dale, la a"], "origin": "tab",
                          "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?"})

    def test_texto_exacto_y_rotulo_numerico_equivalen(self):
        report = self.answers_to_oldest(
            "opciones: 1) Exportar · 2) Esperar", ("Re: ¿Qué formato?", "Exportar"),
            ("Re: ¿Qué formato?", "1)"), ("Re: ¿Qué formato?", "1"),
        )
        self.assertEqual(report["closed_questions"]["msg_oldest"],
                         {"reason": "answered", "answers": ["Exportar"], "origin": "other",
                          "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?"})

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
        self.local_fixtures()
        self.edit_fixture("terminal-list.json", lambda result: result["terminals"].pop(0))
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
                         {"reason": "answered", "answers": ["a"], "origin": "other",
                          "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?"})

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
        self.assertEqual(report["closed_questions"]["msg_oldest"], {
            "reason": "answered", "answers": ["a) CSV"], "origin": "tab",
            "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?",
        })

        payload["result"]["messages"].append(dict(decision, id="msg_tab_decision", body="a) CSV",
                                                  from_handle="term_new"))
        inbox.write_text(json.dumps(payload))
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        self.assertNotIn("msg_oldest", {row["msg_id"] for row in report["questions"] + report["conflicts"]})
        self.assertEqual(report["closed_questions"]["msg_oldest"], {
            "reason": "answered", "answers": ["a) CSV"], "origin": "tab",
            "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?",
        })

    def test_conflicto_con_marca_de_panel_cierra_resolved_sin_respuestas(self):
        report = self.answers_to_oldest(
            "opciones: a) sí · b) no",
            ("Re: ¿Qué formato?", "a) sí"),
            ("decisión: msg_oldest", "b) no"),
            ("decisión: msg_oldest", "ya resuelta (panel)"),
        )
        self.assertNotIn("msg_oldest", {row["msg_id"] for row in report["questions"] + report["conflicts"]})
        self.assertEqual(report["closed_questions"]["msg_oldest"], {
            "reason": "resolved", "answers": [],
            "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?",
        })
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
                             {"reason": "answered", "answers": ["b) no"], "origin": "other",
                              "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?"})

            self.setUp()
            free_text = self.answers_to_oldest(
                "opciones: a) sí · b) no",
                ("Re: ¿Qué formato?", "definitiva: pará"),
            )
            self.assertEqual(free_text["closed_questions"]["msg_oldest"],
                             {"reason": "answered", "answers": ["pará"], "origin": "other",
                              "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?"})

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
                             {"reason": "answered", "answers": ["b) no"], "origin": "other",
                              "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?"})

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
                             {"reason": "answered", "answers": ["a — aprobado"], "origin": "other",
                              "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?"})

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
                                 {"reason": "answered", "answers": ["a) CSV", "b) JSON"],
                                  "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?"})

    def test_anulada_cierra_incluso_con_una_o_dos_respuestas_posteriores(self):
        with self.subTest("anulada_sola"):
            report = self.answers_to_oldest(
                "opciones: a) sí · b) no",
                ("decisión: msg_oldest", "anulada: ya no hace falta"),
            )
            self.assertNotIn("msg_oldest", {row["msg_id"] for row in report["questions"] + report["conflicts"]})
            self.assertEqual(report["closed_questions"]["msg_oldest"], {
                "reason": "resolved", "answers": [],
                "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?",
            })

        with self.subTest("anulada_y_una_respuesta"):
            self.setUp()
            report = self.answers_to_oldest(
                "opciones: a) sí · b) no",
                ("decisión: msg_oldest", "Anulada:ya se resolvió"),
                ("Re: ¿Qué formato?", "a"),
            )
            self.assertNotIn("msg_oldest", {row["msg_id"] for row in report["questions"] + report["conflicts"]})
            self.assertEqual(report["closed_questions"]["msg_oldest"], {
                "reason": "answered", "answers": ["a"], "origin": "other",
                "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?",
            })

        with self.subTest("anulada_y_dos_respuestas"):
            self.setUp()
            report = self.answers_to_oldest(
                "opciones: a) sí · b) no",
                ("decisión: msg_oldest", "anulada: ya se resolvió"),
                ("Re: ¿Qué formato?", "a"),
                ("Re: ¿Qué formato?", "b"),
            )
            self.assertNotIn("msg_oldest", {row["msg_id"] for row in report["questions"] + report["conflicts"]})
            self.assertEqual(report["closed_questions"]["msg_oldest"], {
                "reason": "resolved", "answers": [],
                "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?",
            })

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

    def test_estado_muestra_nivel_por_defecto_y_fijado(self):
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        self.assertEqual(report["nivel"], "foco")
        self.assertEqual(report["pausados"], [])
        self.assertEqual(json.loads(output.stderr)["outcome"], "success")
        self.assertIn("Nivel: foco", self.estado().stdout)

        nivel_file = self.control / "nivel"
        nivel_file.write_text("segundo-plano\n", encoding="utf-8")
        for cwd in (self.repo, self.repo / "export"):
            with self.subTest(cwd=cwd.name):
                res = self.estado("--json", cwd=cwd)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertEqual(json.loads(res.stdout)["nivel"], "segundo-plano")
                self.assertEqual(json.loads(res.stderr)["outcome"], "success")
        self.assertIn("Nivel: segundo-plano", self.estado().stdout)

    def test_estado_con_nivel_invalido_rige_foco_y_degrada(self):
        (self.control / "nivel").write_text("basura\n", encoding="utf-8")
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        self.assertEqual(report["nivel"], "foco")
        event = json.loads(output.stderr)
        self.assertEqual(event["outcome"], "degraded")
        self.assertEqual(event["nivel_code"], "invalid_nivel")
        text = self.estado().stdout
        self.assertIn("Nivel: foco", text)
        self.assertIn("aviso", text.casefold())

    def test_intent_pausado_no_sale_en_caidos_y_conserva_sus_preguntas(self):
        self.env["FIXTURE_INBOX"] = "caidos"
        (self.repo / ".git/supervisar/pausas").write_text("export\n", encoding="utf-8")

        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        self.assertEqual(report["pausados"], ["export"])
        self.assertEqual([row["run"] for row in report["caidos"]], ["run_legacy"])
        self.assertEqual([q["msg_id"] for q in report["questions"]], ["msg_oldest"])
        self.assertEqual([c["msg_id"] for c in report["conflicts"]], ["msg_conflict"])
        orqs = {row["run"]: row for row in report["orchestrators"]}
        self.assertTrue(orqs["run_export"]["paused"])
        self.assertFalse(orqs["run_legacy"]["paused"])
        event = json.loads(output.stderr)
        self.assertEqual((event["questions"], event["conflicts"], event["caidos"]), (1, 1, 1))

        text = self.estado().stdout
        self.assertIn("Pausados: export", text)
        self.assertIn("1. `msg_oldest`", text)
        self.assertIn("## Conflictos\n- `msg_conflict`", text)
        fallen = text.split("## Orquestadores caídos")[1]
        self.assertIn("run_legacy", fallen)
        self.assertNotIn("run_export", fallen)

    def test_intent_pausado_y_sin_pestana_sale_en_suspendidos_sin_corte_de_dias(self):
        self.env["FIXTURE_INBOX"] = "caidos"
        report = json.loads(self.estado("--json").stdout)
        self.assertEqual(report["suspendidos"], [])
        fallen = next(row for row in report["caidos"] if row["run"] == "run_export")

        (self.repo / ".git/supervisar/pausas").write_text("export\n", encoding="utf-8")
        report = json.loads(self.estado("--json").stdout)
        self.assertEqual(report["suspendidos"], [dict(fallen, questions=[])])
        self.assertEqual([row["run"] for row in report["caidos"]], ["run_legacy"])
        self.assertEqual([q["msg_id"] for q in report["questions"]], ["msg_oldest"])

        self.env["FIXTURE_AGE_DAYS"] = "8"
        report = json.loads(self.estado("--json").stdout)
        self.assertEqual([row["run"] for row in report["suspendidos"]], ["run_export"])
        self.assertEqual(report["caidos"], [])

        self.archive("export")
        self.assertEqual(json.loads(self.estado("--json").stdout)["suspendidos"], [])

    def test_suspendidos_omite_runs_que_orca_no_tiene_y_conserva_sus_preguntas(self):
        self.env["FIXTURE_INBOX"] = "caidos"
        self.env["FIXTURE_UNKNOWN_RUN"] = "run_export"
        (self.repo / ".git/supervisar/pausas").write_text("export\n", encoding="utf-8")
        report = json.loads(self.estado("--json").stdout)
        self.assertEqual(report["suspendidos"], [])
        self.assertEqual([q["msg_id"] for q in report["questions"]], ["msg_oldest"])

    def test_suspendidos_omite_un_alta_reemplazada_en_otro_supervisor(self):
        self.env["FIXTURE_INBOX"] = "caidos_intent_other_supervisor"
        (self.repo / ".git/supervisar/pausas").write_text("export\n", encoding="utf-8")
        report = json.loads(self.estado("--json").stdout)
        self.assertEqual(report["suspendidos"], [])
        self.assertEqual([q["msg_id"] for q in report["questions"]], ["msg_oldest"])

    def test_suspendidos_solo_el_alta_mas_nueva_de_un_intent(self):
        self.env["FIXTURE_INBOX"] = "caidos_superseded_intent_latest_fallen"
        (self.repo / ".git/supervisar/pausas").write_text("export\n", encoding="utf-8")
        report = json.loads(self.estado("--json").stdout)
        self.assertEqual([row["run"] for row in report["suspendidos"]], ["run_export_new"])

    def test_estado_pausas_ilegible_degrada_sin_fallar(self):
        (self.repo / ".git/supervisar/pausas").write_bytes(b"\xff\xfe\n")
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        self.assertEqual(report["pausados"], [])
        event = json.loads(output.stderr)
        self.assertEqual(event["outcome"], "degraded")
        self.assertEqual(event["pausas_code"], "invalid_pausas")
        self.assertIn("pausas", self.estado().stdout.casefold())

    def test_estado_corre_copiado_solo_con_nivel_y_pausas(self):
        with tempfile.TemporaryDirectory() as solo:
            copia = Path(solo) / "estado"
            shutil.copy2(ESTADO, copia)
            shutil.copy2(ESTADO.with_name("avisos"), Path(solo) / "avisos")
            (self.control / "nivel").write_text("segundo-plano\n", encoding="utf-8")
            (self.repo / ".git/supervisar/pausas").write_text("export\n", encoding="utf-8")
            res = subprocess.run([sys.executable, str(copia), "--json"], cwd=self.repo,
                                 env=self.env, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            report = json.loads(res.stdout)
            self.assertEqual(report["nivel"], "segundo-plano")
            self.assertEqual(report["pausados"], ["export"])

    def _inbox_solo_tanda(self, messages):
        fixtures = self.local_fixtures()
        inbox = fixtures / "orchestration-inbox-run_sup.json"
        payload = json.loads(inbox.read_text())
        payload["result"]["messages"] = [
            dict(
                id="msg_alta_tanda",
                created_at="2026-01-02T12:00:00Z",
                subject="alta: intent/export/intent.md",
                body=f"proyecto: {self.repo / 'export'} · rama: feat/export · run: run_export",
                from_handle="term_new",
            ),
            *messages,
        ]
        inbox.write_text(json.dumps(payload))

    def test_tanda_parcial_completa_faltante_repetida_reemplazo_y_sin_tanda(self):
        huella = "0123456789ab"
        tanda_id = f"export@{huella}"

        with self.subTest("tres_de_cinco_contestadas_dejan_dos_abiertas"):
            msgs = []
            for k in range(1, 6):
                qid = f"msg_t_{k}"
                msgs.append(dict(
                    id=qid,
                    created_at=f"2026-01-02T12:0{k}:00Z",
                    subject=f"pregunta: ¿Duda {k}?",
                    body=f"tanda: {tanda_id} {k}/5 · opciones: a) sí (recomendada) · b) no · contexto: intent/export/intent.md",
                    from_handle="term_new",
                ))
                if k <= 3:
                    msgs.append(dict(
                        id=f"msg_r_{k}",
                        created_at=f"2026-01-02T12:1{k}:00Z",
                        subject=f"Re: ¿Duda {k}?",
                        body="a",
                        from_handle="term_sup",
                        thread_id=qid,
                    ))
            self._inbox_solo_tanda(msgs)
            res = self.estado("--json")
            self.assertEqual(res.returncode, 0, res.stderr)
            report = json.loads(res.stdout)
            self.assertEqual([q["msg_id"] for q in report["questions"]], ["msg_t_4", "msg_t_5"])
            self.assertEqual(report["questions"][0]["batch"], {"id": tanda_id, "slug": "export", "huella": huella, "k": 4, "n": 5})
            b = report["batch"][tanda_id]
            self.assertFalse(b["complete"])
            self.assertTrue(b["valid"])
            self.assertEqual((b["total"], b["answered"], b["open"]), (5, 3, 2))
            self.assertEqual((b["missing"], b["duplicates"]), ([], []))

        with self.subTest("falta_un_k"):
            self.setUp()
            self._inbox_solo_tanda([
                dict(id="msg_1", created_at="2026-01-02T12:01:00Z", subject="pregunta: ¿1?",
                     body=f"tanda: {tanda_id} 1/3 · opciones: a) sí · b) no", from_handle="term_new"),
                dict(id="msg_r1", created_at="2026-01-02T12:02:00Z", subject="Re: ¿1?",
                     body="a", from_handle="term_sup", thread_id="msg_1"),
                dict(id="msg_3", created_at="2026-01-02T12:03:00Z", subject="pregunta: ¿3?",
                     body=f"tanda: {tanda_id} 3/3 · opciones: a) sí · b) no", from_handle="term_new"),
                dict(id="msg_r3", created_at="2026-01-02T12:04:00Z", subject="Re: ¿3?",
                     body="a", from_handle="term_sup", thread_id="msg_3"),
            ])
            report = json.loads(self.estado("--json").stdout)
            b = report["batch"][tanda_id]
            self.assertFalse(b["complete"])
            self.assertFalse(b["valid"])
            self.assertEqual(b["missing"], [2])

        with self.subTest("hay_un_k_repetido"):
            self.setUp()
            self._inbox_solo_tanda([
                dict(id="msg_1a", created_at="2026-01-02T12:01:00Z", subject="pregunta: ¿1a?",
                     body=f"tanda: {tanda_id} 1/2 · opciones: a) sí · b) no", from_handle="term_new"),
                dict(id="msg_1b", created_at="2026-01-02T12:02:00Z", subject="pregunta: ¿1b?",
                     body=f"tanda: {tanda_id} 1/2 · opciones: a) sí · b) no", from_handle="term_new"),
                dict(id="msg_2", created_at="2026-01-02T12:03:00Z", subject="pregunta: ¿2?",
                     body=f"tanda: {tanda_id} 2/2 · opciones: a) sí · b) no", from_handle="term_new"),
            ])
            report = json.loads(self.estado("--json").stdout)
            b = report["batch"][tanda_id]
            self.assertFalse(b["complete"])
            self.assertFalse(b["valid"])
            self.assertEqual(b["duplicates"], [1])

        with self.subTest("repregunta_conserva_k_y_cambio_de_intent_no_cambia_huella"):
            self.setUp()
            intent_dir = self.repo / "intent" / "export"
            intent_dir.mkdir(parents=True, exist_ok=True)
            intent_file = intent_dir / "intent.md"
            intent_file.write_text("# Export\nEstado: borrador\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(self.repo), "add", "intent"], check=True)
            subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
                            "commit", "-qm", "intent inicial"], check=True)

            self._inbox_solo_tanda([
                dict(id="msg_1", created_at="2026-01-02T12:01:00Z", subject="pregunta: ¿1?",
                     body=f"tanda: {tanda_id} 1/2 · opciones: a) sí · b) no", from_handle="term_new"),
                dict(id="msg_1_rep", created_at="2026-01-02T12:02:00Z",
                     subject="pregunta: ¿1 aclarada? (reemplaza a msg_1)",
                     body=f"tanda: {tanda_id} 1/2 · opciones: a) sí · b) no", from_handle="term_new"),
                dict(id="msg_r1", created_at="2026-01-02T12:03:00Z", subject="Re: ¿1 aclarada?",
                     body="b", from_handle="term_sup", thread_id="msg_1_rep"),
                dict(id="msg_2", created_at="2026-01-02T12:04:00Z", subject="pregunta: ¿2?",
                     body=f"tanda: {tanda_id} 2/2 · opciones: a) sí · b) no", from_handle="term_new"),
                dict(id="msg_r2", created_at="2026-01-02T12:05:00Z", subject="Re: ¿2?",
                     body="a", from_handle="term_sup", thread_id="msg_2"),
            ])
            # El intent cambia después de abrir la tanda: la huella de la tanda no cambia.
            intent_file.write_text("# Export\nEstado: borrador\nCambio posterior\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
                            "commit", "-qam", "cambia intent"], check=True)

            report = json.loads(self.estado("--json").stdout)
            b = report["batch"][tanda_id]
            self.assertTrue(b["complete"])
            self.assertTrue(b["valid"])
            self.assertEqual(b["huella"], huella)
            self.assertEqual([q["msg_id"] for q in b["questions"]], ["msg_1_rep", "msg_2"])

        with self.subTest("pregunta_sin_tanda_se_lee_igual"):
            self.setUp()
            self._inbox_solo_tanda([
                dict(id="msg_plain", created_at="2026-01-02T12:01:00Z", subject="pregunta: ¿Sin tanda?",
                     body="opciones: a) sí (recomendada) · b) no · contexto: intent/export/intent.md",
                     from_handle="term_new"),
            ])
            report = json.loads(self.estado("--json").stdout)
            self.assertEqual(report["batch"], {})
            self.assertEqual(len(report["questions"]), 1)
            self.assertNotIn("batch", report["questions"][0])

    def test_avisos_sin_entregar_ausente_filtra_proyecto_corrupto_y_copia_sola(self):
        control_dir = self.repo / "guardia_state"
        control_dir.mkdir()
        self.env["SUPERVISAR_CONTROL_DIR"] = str(control_dir)

        # Sin guardia.json: igual que hoy, sin sección ni degradación.
        clean_json = self.estado("--json")
        self.assertEqual(clean_json.returncode, 0, clean_json.stderr)
        self.assertEqual(json.loads(clean_json.stdout)["undelivered_notices"], [])
        self.assertEqual(json.loads(clean_json.stderr)["outcome"], "success")
        self.assertNotIn("Avisos sin entregar", self.estado().stdout)

        # Con avisos sin entregar: muestra solo los de este proyecto (o globales sin projects).
        guardia_file = control_dir / "guardia.json"
        guardia_file.write_text(json.dumps({
            "version": 1,
            "boot_id": "b1",
            "avisos_sin_entregar": [
                {
                    "id": "p_1",
                    "episode": "orquestador:local:run_1",
                    "kind": "orquestador",
                    "projects": [self.repo.name],
                    "message": f"{self.repo.name}: orquestador caído",
                    "created_at": "2026-12-20T15:00:00Z",
                    "failed_at": "2026-12-20T15:06:00Z",
                    "reason": "not_sent",
                },
                {
                    "id": "p_2",
                    "episode": "orquestador:otro:run_2",
                    "kind": "orquestador",
                    "projects": ["otro-proyecto"],
                    "message": "otro-proyecto: orquestador caído",
                    "created_at": "2026-12-20T15:00:00Z",
                    "failed_at": "2026-12-20T15:06:00Z",
                    "reason": "not_sent",
                },
            ],
        }), encoding="utf-8")

        with_notices = self.estado("--json")
        self.assertEqual(with_notices.returncode, 0, with_notices.stderr)
        items = json.loads(with_notices.stdout)["undelivered_notices"]
        self.assertEqual([item["id"] for item in items], ["p_1"])
        md = self.estado().stdout
        self.assertIn("## Avisos sin entregar", md)
        self.assertIn(f"{self.repo.name}: orquestador caído", md)
        self.assertNotIn("otro-proyecto", md)

        # Copiado solo en una carpeta sin control.py ni guardia.
        with tempfile.TemporaryDirectory() as solo:
            copia = Path(solo) / "estado"
            shutil.copy2(ESTADO, copia)
            shutil.copy2(ESTADO.with_name("avisos"), Path(solo) / "avisos")
            res = subprocess.run([sys.executable, str(copia), "--json"], cwd=self.repo,
                                 env=self.env, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual([item["id"] for item in json.loads(res.stdout)["undelivered_notices"]], ["p_1"])

        # Corrupto: degrada sin romper el resumen.
        guardia_file.write_bytes(b"{roto\xff")
        degraded = self.estado("--json")
        self.assertEqual(degraded.returncode, 0, degraded.stderr)
        self.assertEqual(json.loads(degraded.stdout)["undelivered_notices"], [])
        ev = json.loads(degraded.stderr)
        self.assertEqual(ev["outcome"], "degraded")
        self.assertEqual(ev["guardia_code"], "invalid_guardia")
        self.assertIn("guardia", self.estado().stdout.casefold())

    def test_guardia_desactualizada_avisa_sin_afectar_sin_guardia(self):
        control_dir = self.repo / "guardia_state_stale"
        control_dir.mkdir()
        self.env["SUPERVISAR_CONTROL_DIR"] = str(control_dir)
        self.env["SUPERVISAR_AHORA"] = "2026-12-20T15:30:00Z"

        # Sin guardia instalada: no dice nada.
        clean = self.estado("--json")
        self.assertEqual(clean.returncode, 0, clean.stderr)
        self.assertEqual(json.loads(clean.stderr)["outcome"], "success")
        self.assertNotIn("guardia", self.estado().stdout.casefold())

        # Guardia reciente (2 min): sana.
        guardia_file = control_dir / "guardia.json"
        guardia_file.write_text(json.dumps({
            "version": 1,
            "boot_id": "b1",
            "updated_at": "2026-12-20T15:28:00Z",
            "avisos_sin_entregar": [],
        }), encoding="utf-8")
        fresh = self.estado("--json")
        self.assertEqual(fresh.returncode, 0, fresh.stderr)
        self.assertEqual(json.loads(fresh.stderr)["outcome"], "success")
        self.assertNotIn("guardia", self.estado().stdout.casefold())

        # Guardia vieja (15 min para un timer de 3 min): avisa y degrada, conservando avisos válidos.
        guardia_file.write_text(json.dumps({
            "version": 1,
            "boot_id": "b1",
            "updated_at": "2026-12-20T15:15:00Z",
            "avisos_sin_entregar": [
                {
                    "id": "p_stale",
                    "episode": "orquestador:local:run_1",
                    "kind": "orquestador",
                    "projects": ["Nombre Visible"],
                    "common_dirs": [str((self.repo / ".git").resolve())],
                    "message": "Nombre Visible: orquestador caído",
                    "created_at": "2026-12-20T15:00:00Z",
                    "failed_at": "2026-12-20T15:06:00Z",
                    "reason": "not_sent",
                }
            ],
        }), encoding="utf-8")
        stale = self.estado("--json")
        self.assertEqual(stale.returncode, 0, stale.stderr)
        self.assertEqual([n["id"] for n in json.loads(stale.stdout)["undelivered_notices"]], ["p_stale"])
        ev = json.loads(stale.stderr)
        self.assertEqual(ev["outcome"], "degraded")
        self.assertEqual(ev["guardia_code"], "stale_guardia")
        md = self.estado().stdout
        self.assertIn("guardia", md.casefold())
        self.assertIn("desactualizada", md.casefold())

    def test_avisos_sin_entregar_filtra_por_common_dir_y_soporta_formato_viejo(self):
        control_dir = self.repo / "guardia_state_t8"
        control_dir.mkdir()
        self.env["SUPERVISAR_CONTROL_DIR"] = str(control_dir)
        self.env["SUPERVISAR_AHORA"] = "2026-12-20T15:05:00Z"

        common_dir = str((self.repo / ".git").resolve())
        guardia_file = control_dir / "guardia.json"
        guardia_file.write_text(json.dumps({
            "version": 1,
            "boot_id": "b1",
            "updated_at": "2026-12-20T15:04:00Z",
            "avisos_sin_entregar": [
                {
                    "id": "p_new_match",
                    "kind": "supervisor",
                    "projects": ["Nombre Distinto"],
                    "project_paths": [str(self.repo.resolve())],
                    "common_dirs": [common_dir],
                    "message": "Nombre Distinto: supervisor caído",
                    "reason": "not_sent",
                },
                {
                    "id": "p_new_other_same_name",
                    "kind": "supervisor",
                    "projects": [self.repo.name],
                    "project_paths": ["/otro/repo"],
                    "common_dirs": ["/otro/repo/.git"],
                    "message": "Otro con mismo nombre: supervisor caído",
                    "reason": "not_sent",
                },
                {
                    "id": "p_old_format",
                    "kind": "orquestador",
                    "projects": [self.repo.name],
                    "message": f"{self.repo.name}: formato viejo",
                    "reason": "not_sent",
                },
            ],
        }), encoding="utf-8")

        res = self.estado("--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        ids = [item["id"] for item in json.loads(res.stdout)["undelivered_notices"]]
        self.assertEqual(ids, ["p_new_match", "p_old_format"])

    def test_exited_connected_false_marks_caidos_and_keeps_close_candidates(self):
        fixtures = self.local_fixtures()
        ps_path = fixtures / "worktree-ps.json"
        ps_data = json.loads(ps_path.read_text())
        for row in ps_data["result"]["worktrees"]:
            row.update(liveTerminalCount=0, status="inactive")
        ps_path.write_text(json.dumps(ps_data))

        tl_path = fixtures / "terminal-list.json"
        tl_path.write_text(json.dumps({
            "id": "fixture",
            "ok": True,
            "result": {
                "terminals": [
                    {"handle": "term_new", "worktreePath": "$REPO/export", "verdict": "exited", "connected": False, "ptyId": None},
                    {"handle": "term_extra_dead", "worktreePath": "$REPO/export", "verdict": "exited", "connected": False},
                    {"handle": "term_replacement", "worktreePath": "$REPO/legacy", "verdict": "exited"},
                    {"handle": "term_closed", "worktreePath": "$REPO/closed", "verdict": "exited", "connected": False},
                ]
            },
        }))

        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        self.assertEqual([row["run"] for row in report["caidos"]], ["run_export", "run_legacy"])
        self.assertEqual(report["dormidas"], [])
        sessions = {row["run"]: row for row in report["sessions"]}
        self.assertFalse(sessions["run_export"]["live"])
        self.assertFalse(sessions["run_legacy"]["live"])
        self.assertEqual([q["terminal"] for row in report["caidos"] for q in row["questions"]],
                         [None, None, None])
        self.assertIn("orca terminal close --terminal term_closed --tab",
                      [item["command"] for item in report["close_candidates"]])
        self.assertIn("orca terminal close --terminal term_closed --tab", self.estado().stdout)

    def test_exited_connected_true_counts_as_live_and_missing_verdict_unchanged(self):
        fixtures = self.local_fixtures()
        ps_path = fixtures / "worktree-ps.json"
        ps_data = json.loads(ps_path.read_text())
        for row in ps_data["result"]["worktrees"]:
            if Path(row["path"]).name == "export":
                row.update(liveTerminalCount=1, status="active")
            else:
                row.update(liveTerminalCount=0, status="inactive")
        ps_path.write_text(json.dumps(ps_data))

        tl_path = fixtures / "terminal-list.json"
        tl_path.write_text(json.dumps({
            "id": "fixture",
            "ok": True,
            "result": {
                "terminals": [
                    {"handle": "term_new", "worktreePath": "$REPO/export", "verdict": "exited", "connected": True},
                    {"handle": "term_temp_dead", "title": "Supervisar · lectura",
                     "worktreePath": "$REPO/export", "verdict": "exited", "connected": False},
                    {"handle": "term_replacement", "worktreePath": "$REPO/legacy"},
                ]
            },
        }))

        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        report = json.loads(output.stdout)
        self.assertEqual(report["caidos"], [])
        self.assertEqual(report["dormidas"], [])
        sessions = {row["run"]: row for row in report["sessions"]}
        self.assertTrue(sessions["run_export"]["live"])
        self.assertFalse(sessions["run_legacy"]["live"])
        self.assertEqual(report["questions"][0]["terminal"], "term_new")
        self.assertIn("posible traspaso", str(report["notices"]))

    def test_aviso_piloto_a_los_14_dias_sale_una_vez_y_json_no_lo_gasta(self):
        fixtures = self.local_fixtures()
        sup_dir = self.repo / ".git" / "supervisar"
        (self.control / "niveles.jsonl").write_text(
            json.dumps({"fecha": "2026-12-01T10:00:00Z", "anterior": "foco", "nuevo": "segundo-plano", "pestaña": "term_sup"}) + "\n",
            encoding="utf-8",
        )

        # Antes de 14 días: no avisa
        env_antes = dict(self.env, SUPERVISAR_AHORA="2026-12-14T10:00:00Z")
        antes = subprocess.run([sys.executable, str(ESTADO)], cwd=self.repo, env=env_antes, capture_output=True, text=True)
        self.assertEqual(antes.returncode, 0, antes.stderr)
        self.assertNotIn("Piloto:", antes.stdout)
        self.assertFalse((sup_dir / "piloto-aviso").exists())

        # A los 14 días: --json lo ve pero NO lo gasta
        env_14 = dict(self.env, SUPERVISAR_AHORA="2026-12-15T10:00:00Z")
        lectura_json = subprocess.run([sys.executable, str(ESTADO), "--json"], cwd=self.repo, env=env_14, capture_output=True, text=True)
        self.assertEqual(lectura_json.returncode, 0, lectura_json.stderr)
        self.assertTrue(any("Piloto:" in n for n in json.loads(lectura_json.stdout)["notices"]))
        self.assertFalse((sup_dir / "piloto-aviso").exists())

        # Primera lectura humana: sale el aviso y queda marcado
        primera_humana = subprocess.run([sys.executable, str(ESTADO)], cwd=self.repo, env=env_14, capture_output=True, text=True)
        self.assertEqual(primera_humana.returncode, 0, primera_humana.stderr)
        self.assertIn("Piloto:", primera_humana.stdout)
        self.assertTrue((sup_dir / "piloto-aviso").is_file())

        # Segunda lectura humana: ya no sale
        segunda_humana = subprocess.run([sys.executable, str(ESTADO)], cwd=self.repo, env=env_14, capture_output=True, text=True)
        self.assertEqual(segunda_humana.returncode, 0, segunda_humana.stderr)
        self.assertNotIn("Piloto:", segunda_humana.stdout)
        self.assertFalse(any("Piloto:" in n for n in json.loads(
            subprocess.run([sys.executable, str(ESTADO), "--json"], cwd=self.repo, env=env_14, capture_output=True, text=True).stdout
        )["notices"]))

    def test_aviso_piloto_a_los_5_cierres_delegados_y_copia_sola(self):
        fixtures = self.local_fixtures()
        sup_dir = self.repo / ".git" / "supervisar"
        (self.control / "niveles.jsonl").write_text(
            json.dumps({"fecha": "2026-12-10T10:00:00Z", "anterior": "foco", "nuevo": "segundo-plano", "pestaña": "term_sup"}) + "\n",
            encoding="utf-8",
        )
        firmas = []
        msgs = [
            {"id": "m_alta", "created_at": "2026-12-11T09:00:00Z", "from_handle": "term_sup_o",
             "to_handle": "run:run_sup", "subject": "alta: intent/f1/intent.md",
             "body": f"proyecto: {self.repo} · rama: feat/f1 · run: run_f1"},
        ]
        for idx in range(1, 6):
            ruta = f"intent/f{idx}/intent.md"
            firmas.append({"tipo": "firma", "slug": f"f{idx}", "artefacto": "intent", "ruta": ruta, "firmante": "Denis"})
            msgs.append({
                "id": f"m_c_{idx}", "created_at": f"2026-12-11T1{idx}:00:00Z",
                "from_handle": f"term_o_{idx}", "to_handle": "run:run_sup",
                "subject": f"cierre: {ruta}", "body": f"resultado: terminado · {'a' * 40}",
            })
        # Un cierre repetido de f1 y uno sin firma (f6) no deben sumar como 6to cierre
        msgs.append({
            "id": "m_c_1_dup", "created_at": "2026-12-11T19:00:00Z",
            "from_handle": "term_o_1", "to_handle": "run:run_sup",
            "subject": "cierre: intent/f1/intent.md", "body": f"resultado: terminado · {'a' * 40}",
        })
        msgs.append({
            "id": "m_c_6_nofirma", "created_at": "2026-12-11T19:05:00Z",
            "from_handle": "term_o_6", "to_handle": "run:run_sup",
            "subject": "cierre: intent/f6/intent.md", "body": f"resultado: terminado · {'a' * 40}",
        })
        (sup_dir / "firmas.jsonl").write_text("".join(json.dumps(f) + "\n" for f in firmas), encoding="utf-8")
        (fixtures / "orchestration-inbox-run_sup.json").write_text(
            json.dumps({"id": "fix", "ok": True, "result": {"messages": msgs}}), encoding="utf-8"
        )
        (fixtures / "orchestration-task-list-run_f1.json").write_text(
            json.dumps({"id": "fix", "ok": True, "result": {"runId": "run_f1", "tasks": []}}), encoding="utf-8"
        )

        env_5 = dict(self.env, SUPERVISAR_AHORA="2026-12-12T10:00:00Z")
        with tempfile.TemporaryDirectory() as solo:
            copia = Path(solo) / "estado"
            shutil.copy2(ESTADO, copia)
            shutil.copy2(ESTADO.with_name("avisos"), Path(solo) / "avisos")
            res = subprocess.run([sys.executable, str(copia)], cwd=self.repo, env=env_5, capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn("Piloto:", res.stdout)
            self.assertIn("5 cierres", res.stdout)
            res2 = subprocess.run([sys.executable, str(copia)], cwd=self.repo, env=env_5, capture_output=True, text=True)
            self.assertNotIn("Piloto:", res2.stdout)

    def test_aviso_piloto_con_linea_corrupta_en_niveles_devuelve_invalid_niveles(self):
        self.local_fixtures()
        sup_dir = self.repo / ".git" / "supervisar"
        valid_line = json.dumps({
            "fecha": "2026-12-01T10:00:00Z", "anterior": "foco", "nuevo": "segundo-plano", "pestaña": "term_sup",
        })
        env_14 = dict(self.env, SUPERVISAR_AHORA="2026-12-16T10:00:00Z")
        for corrupt_line in (
            "{roto",
            json.dumps({"fecha": "2026-12-02T10:00:00Z", "anterior": "foco", "nuevo": "otro"}),
            json.dumps({"fecha": "no-es-fecha", "anterior": "foco", "nuevo": "foco"}),
        ):
            with self.subTest(linea=corrupt_line):
                (self.control / "niveles.jsonl").write_text(f"{valid_line}\n{corrupt_line}\n", encoding="utf-8")
                res = subprocess.run([sys.executable, str(ESTADO), "--json"], cwd=self.repo, env=env_14, capture_output=True, text=True)
                self.assertEqual(res.returncode, 0, res.stderr)
                ev = json.loads(res.stderr)
                self.assertEqual(ev["outcome"], "degraded")
                self.assertEqual(ev.get("pilot_code"), "invalid_niveles")
                self.assertEqual(ev.get("code"), "invalid_niveles")
                self.assertFalse(any("Piloto:" in n for n in json.loads(res.stdout)["notices"]))
                self.assertFalse((sup_dir / "piloto-aviso").exists())
                md = subprocess.run([sys.executable, str(ESTADO)], cwd=self.repo, env=env_14, capture_output=True, text=True)
                self.assertEqual(md.returncode, 0, md.stderr)
                self.assertIn("niveles", md.stdout.casefold())

    def test_aviso_piloto_con_otro_archivo_ilegible_no_culpa_a_los_niveles(self):
        self.local_fixtures()
        (self.control / "niveles.jsonl").write_text(json.dumps({
            "fecha": "2026-12-01T10:00:00Z", "anterior": "foco", "nuevo": "segundo-plano", "pestaña": "term_sup",
        }) + "\n", encoding="utf-8")
        (self.repo / ".git" / "supervisar" / "piloto-aviso").mkdir()
        res = self.estado()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("no se pudo revisar el piloto", res.stdout)
        self.assertNotIn("historial de niveles", res.stdout)

    def test_aviso_piloto_lee_niveles_de_carpeta_control_y_no_de_supervisar(self):
        self.local_fixtures()
        sup_dir = self.repo / ".git" / "supervisar"
        custom_ctrl = self.repo / "ctrl_custom"
        key = hashlib.sha256(os.fsencode((self.repo / ".git").resolve())).hexdigest()
        repo_ctrl = custom_ctrl / "repos" / key
        repo_ctrl.mkdir(parents=True, exist_ok=True)
        (repo_ctrl / "niveles.jsonl").write_text(
            json.dumps({"fecha": "2026-12-01T10:00:00Z", "anterior": "foco", "nuevo": "segundo-plano", "pestaña": "term_sup"}) + "\n",
            encoding="utf-8",
        )
        # Archivo corrupto en la ruta vieja no debe interferir ni leerse.
        (sup_dir / "niveles.jsonl").write_text("{corrupto\n", encoding="utf-8")
        env_ctrl = dict(self.env, SUPERVISAR_CONTROL_DIR=str(custom_ctrl), SUPERVISAR_AHORA="2026-12-15T10:00:00Z")
        res = subprocess.run([sys.executable, str(ESTADO), "--json"], cwd=self.repo, env=env_ctrl, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        ev = json.loads(res.stderr)
        self.assertEqual(ev["outcome"], "success")
        self.assertTrue(any("Piloto:" in n for n in json.loads(res.stdout)["notices"]))

    def test_aviso_piloto_solo_lectura_informa_sin_caer(self):
        self.local_fixtures()
        sup_dir = self.repo / ".git" / "supervisar"
        (self.control / "niveles.jsonl").write_text(
            json.dumps({"fecha": "2026-12-01T10:00:00Z", "anterior": "foco", "nuevo": "segundo-plano", "pestaña": "term_sup"}) + "\n",
            encoding="utf-8",
        )
        sup_dir.chmod(0o555)
        self.addCleanup(sup_dir.chmod, 0o755)
        env_14 = dict(self.env, SUPERVISAR_AHORA="2026-12-15T10:00:00Z")
        res = subprocess.run([sys.executable, str(ESTADO)], cwd=self.repo, env=env_14, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        ev = json.loads(res.stderr)
        self.assertEqual(ev["outcome"], "degraded")
        self.assertEqual(ev.get("pilot_code"), "unwritable_piloto_aviso")
        self.assertIn("piloto-aviso", res.stdout.casefold())
        self.assertIn("Piloto:", res.stdout)
        self.assertFalse((sup_dir / "piloto-aviso").exists())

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

        motive = ("waiting", "te_toca", "waiting_msg", "waiting_at")  # con --pregunta no van
        expected_caidos = [
            {**{k: v for k, v in row.items() if k not in motive}, "questions": [q for q in row["questions"] if q["msg_id"] == msg_id]}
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
                                              expect_worktrees=False, expect_terminals=True)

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
                             {"reason": "answered", "answers": ["b) no"], "origin": "other",
                              "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?"})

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
            self.assertEqual(single["closed_questions"]["msg_oldest"], {
                "reason": "resolved", "answers": [],
                "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?",
            })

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
            self.assertEqual(single["closed_questions"]["msg_oldest"], {
                "reason": "replaced", "answers": [],
                "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?",
            })

        with self.subTest("archivada"):
            self.setUp()
            self.archive("export")
            self.local_fixtures()
            self.edit_fixture("terminal-list.json", lambda result: result["terminals"].pop(0))
            single = self.assert_pregunta_matches_full("msg_oldest", task_runs=["run_export"])
            self.assertEqual(single["closed_questions"]["msg_oldest"], {
                "reason": "archived", "answers": [],
                "terminal": None, "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?",
            })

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
                             {"reason": "missing_tab", "answers": [],
                              "terminal": None, "created_at": fixture_stamp("12:20:00"), "question": "¿Sin pestaña?"})
            live = self.assert_pregunta_matches_full("msg_unknown_live", task_runs=[],
                                                     expect_worktrees=False, expect_terminals=True)
            self.assertEqual([row["msg_id"] for row in live["questions"]], ["msg_unknown_live"])

    def test_pregunta_con_tanda_y_pausa_no_arma_agregados(self):
        tanda_id = "export@0123456789ab"
        self._inbox_solo_tanda([
            dict(id=f"msg_t_{k}", created_at=f"2026-01-02T12:0{k}:00Z", subject=f"pregunta: ¿Duda {k}?",
                 body=f"tanda: {tanda_id} {k}/2 · opciones: a) sí · b) no", from_handle="term_new")
            for k in (1, 2)
        ])
        (self.repo / ".git/supervisar/pausas").write_text("export\n")
        control_dir = self.repo / "control"
        self.env["SUPERVISAR_CONTROL_DIR"] = str(control_dir)
        common = (self.repo / ".git").resolve()
        niveles = control_dir / "repos" / hashlib.sha256(os.fsencode(common)).hexdigest() / "niveles.jsonl"
        niveles.parent.mkdir(parents=True)
        niveles.write_text(json.dumps({"nuevo": "segundo-plano", "fecha": "2026-01-01T00:00:00Z"}) + "\n")

        full = json.loads(self.estado("--json").stdout)
        self.assertTrue(any("Piloto:" in notice for notice in full["notices"]))
        output = self.estado("--json", "--pregunta", "msg_t_2")
        self.assertEqual(output.returncode, 0, output.stderr)
        single = json.loads(output.stdout)
        self.assertEqual(single["questions"], [dict(full["questions"][1], number=1)])
        self.assertEqual(single["questions"][0]["batch"]["k"], 2)
        self.assertEqual(single["pausados"], ["export"])
        self.assertEqual(single["batch"], {})
        self.assertEqual(single["notices"], [])

    # «En espera»: run_export queda quieto en su pestaña (pane tab_alta:leaf_alta).

    def waiting_fixtures(self, agents=None, tasks=(), dormant=False, answered=True, messages=(), handle="term_new"):
        """Deja la pestaña de run_export quieta; `answered` cierra sus dos preguntas de fábrica."""
        fixtures = self.repo / "fixtures/orca"
        if not fixtures.exists():
            self.local_fixtures()
        for name in ("terminal-list.json", "worktree-ps.json", "orchestration-task-list-run_export.json",
                     "orchestration-inbox-run_sup.json"):
            payload = json.loads((TESTS / "orca" / name).read_text())
            result = payload["result"]
            if name == "terminal-list.json":
                result["terminals"][0].update(handle=handle, tabId="tab_alta", leafId="leaf_alta", connected=True,
                                              ptyId=None if dormant else "pty", verdict="exited" if dormant else "live")
            elif name == "worktree-ps.json":
                result["worktrees"][0]["agents"] = [self.agent()] if agents is None else agents
            elif name == "orchestration-task-list-run_export.json":
                result["tasks"].extend(tasks)
            else:
                alta = next(row for row in result["messages"] if row["id"] == "msg_alta_11")
                alta["sender_pane_key"] = "tab_alta:leaf_alta"
                if answered:
                    result["messages"].extend(
                        dict(id=f"msg_done_{target}", created_at="2026-01-02T12:20:00Z", subject=f"decisión: {target}",
                             body="ya resuelta (panel)", from_handle="term_panel")
                        for target in ("msg_oldest", "msg_conflict"))
                result["messages"].extend(messages)
            (fixtures / name).write_text(json.dumps(payload))
        return fixtures

    QUIET = datetime(2026, 1, 2, 13, 0, tzinfo=timezone.utc)

    def agent(self, state="done", started=QUIET, main=..., pane="tab_alta:leaf_alta"):
        """Agente como lo da `worktree ps`; `main=None` imita una versión sin mainAgent."""
        millis = lambda moment: int(moment.timestamp() * 1000)  # noqa: E731
        row = dict(paneKey=pane, state=state, stateStartedAt=millis(started))
        if main is ...:
            main = (state, started)
        if main is not None:
            row["mainAgent"] = dict(state=main[0], stateStartedAt=millis(main[1]))
        return row

    def wait_task(self, motive="hasta que finalice la revisión", before=0, status="pending", name="task_wait"):
        created = self.QUIET - timedelta(seconds=before)
        # Orca corta el título a 80 caracteres y no pone zona en created_at.
        return dict(id=name, created_at=created.strftime("%Y-%m-%d %H:%M:%S"), task_title=f"espera: {motive}"[:80],
                    spec=motive, status=status, parent_id=None, result=None)

    def waiting_by_run(self):
        report, _ = self._json_report()
        return {row["run"]: row["waiting"] for row in report.get("en_espera", [])}

    def test_en_espera_con_motivo_despierto_y_dormido(self):
        expected = [{"run": "run_export", "intent": "intent/export/intent.md",
                     "waiting": "Espera hasta que finalice la revisión"}]
        for dormant in (False, True):
            with self.subTest(dormant=dormant):
                self.waiting_fixtures(tasks=[self.wait_task()], dormant=dormant)
                report, stderr = self._json_report()
                self.assertEqual(report["en_espera"], expected)
                self.assertEqual(json.loads(stderr)["en_espera"], 1)
                output = self.estado()
                self.assertEqual(output.returncode, 0, output.stderr)
                self.assertIn("## En espera\n- `run_export` (intent/export/intent.md) · "
                              "Espera hasta que finalice la revisión", output.stdout)
                single = self.estado("--json", "--pregunta", "msg_open")
                self.assertNotIn("en_espera", json.loads(single.stdout))

    def test_en_espera_la_pregunta_gana_al_motivo(self):
        tasks = [self.wait_task()]
        ask = lambda name, minute, text: dict(  # noqa: E731
            id=name, created_at=f"2026-01-02T12:{minute}:00Z", subject=f"pregunta: {text}",
            body="opciones: a) sí · b) no", from_handle="term_new")
        reply = dict(id="msg_free", created_at="2026-01-02T12:25:00Z", subject="Re: pregunta",
                     thread_id="msg_free_q", from_handle="term_other", body="consultalo mañana")
        free = [ask("msg_free_q", 15, "¿Libre?"), reply]
        decide = lambda target: dict(  # noqa: E731
            id=f"msg_only_{target}", created_at="2026-01-02T12:20:00Z", subject=f"decisión: {target}",
            body="ya resuelta (panel)", from_handle="term_panel")
        cases = [
            ("sin contestar y conflicto", False, [], "Espera tu respuesta: ¿Qué formato? (y 1 más)"),
            ("contestada con otro texto y dos sin contestar", True,
             [*free, ask("msg_two", 21, "¿Dos?"), ask("msg_three", 22, "¿Tres?")],
             "Espera tu respuesta: ¿Dos? (y 1 más)"),
            ("conflicto", False, [decide("msg_oldest")],
             "Espera que elijas cuál de tus respuestas vale: ¿Lo aprobás?"),
            ("solo la contestada", True, free, "Espera que el orquestador lea tu respuesta a: ¿Libre?"),
        ]
        for label, answered, messages, expected in cases:
            with self.subTest(label):
                self.waiting_fixtures(tasks=tasks, answered=answered, messages=messages)
                self.assertEqual(self.waiting_by_run(), {"run_export": expected})

    def test_en_espera_una_linea_de_hasta_200_caracteres(self):
        long = "primera línea\n\tsegunda " + "x" * 300
        clipped = " ".join(long.split())[:199] + "…"
        self.waiting_fixtures(tasks=[self.wait_task(long)])
        self.assertEqual(self.waiting_by_run(), {"run_export": f"Espera {clipped}"})
        self.waiting_fixtures(messages=[dict(
            id="msg_long", created_at="2026-01-02T12:21:00Z", subject=f"pregunta: {long}",
            body="", from_handle="term_new")])
        self.assertEqual(self.waiting_by_run(), {"run_export": f"Espera tu respuesta: {clipped}"})

    def test_en_espera_no_incluye_al_que_trabaja(self):
        listed = {"run_export": "Espera hasta que finalice la revisión"}
        other = "tab_alta:leaf_other"
        cases = [
            ("trabajando sin mainAgent", [self.agent("working", main=None)], {}),
            ("mainAgent trabajando", [self.agent("done", main=("working", self.QUIET))], {}),
            ("mainAgent done con un hijo trabajando", [self.agent("working", main=("done", self.QUIET))], listed),
            ("otro agente trabajando no lo tapa", [self.agent("working", pane=other), self.agent()], listed),
            ("trabaja él y otro está quieto", [self.agent(pane=other), self.agent("working")], {}),
            ("despierto sin agente a la vista", [], {}),
        ]
        for label, agents, expected in cases:
            with self.subTest(label):
                self.waiting_fixtures(agents=agents, tasks=[self.wait_task()])
                self.assertEqual(self.waiting_by_run(), expected)

    def test_en_espera_motivo_vence_a_los_cinco_minutos(self):
        motive = {"run_export": "Espera hasta que finalice la revisión"}
        silent = {"run_export": "No avisó qué espera"}
        long = "hasta que Denis conteste si sigo con el plan corregido después de la tercera revisión del día"
        cases = [
            ("5 minutos antes", self.wait_task(before=300), motive),
            ("5 minutos y 1 segundo", self.wait_task(before=301), silent),
            ("después de quedar quieto", self.wait_task(before=-60), motive),
            ("completada", self.wait_task(status="completed"), silent),
            ("título cortado", self.wait_task(long), {"run_export": f"Espera {long}"}),
        ]
        for zone in (None, "UTC+3", "UTC-3"):
            if zone:
                self.env["TZ"] = zone
            for label, task, expected in cases:
                with self.subTest(label, zone=zone):
                    self.waiting_fixtures(tasks=[task])
                    self.assertEqual(self.waiting_by_run(), expected)

    def test_en_espera_con_dos_horas_de_quietud_decide_la_mayor(self):
        earlier = self.QUIET - timedelta(hours=1)
        orders = {"mainAgent más reciente": self.agent(started=earlier, main=("done", self.QUIET)),
                  "estado más reciente": self.agent(started=self.QUIET, main=("done", earlier))}
        for label, agent in orders.items():
            for before, expected in ((300, "Espera hasta que finalice la revisión"), (301, "No avisó qué espera")):
                with self.subTest(label, before=before):
                    self.waiting_fixtures(agents=[agent], tasks=[self.wait_task(before=before)])
                    self.assertEqual(self.waiting_by_run(), {"run_export": expected})

    def test_en_espera_vale_la_tarea_mas_nueva_sin_completar(self):
        old = self.wait_task("viejo", before=120, name="task_old")
        new = self.wait_task("nuevo", before=60, name="task_new")
        done = self.wait_task("completado", status="completed", name="task_done")
        for tasks in ([old, new, done], [done, new, old]):
            with self.subTest(order=[task["id"] for task in tasks]):
                self.waiting_fixtures(tasks=tasks)
                self.assertEqual(self.waiting_by_run(), {"run_export": "Espera nuevo"})

    def test_en_espera_sin_motivo_o_dormido_sin_agente(self):
        for label, agents, dormant, tasks, expected in (
                ("sin motivo", None, False, [], "No avisó qué espera"),
                ("sin motivo, dormido", None, True, [], "No avisó qué espera"),
                ("dormido sin agente", [], True, [self.motive_task()], "Espera la revisión")):
            with self.subTest(label):
                self.waiting_fixtures(agents=agents, tasks=tasks, dormant=dormant)
                self.assertEqual(self.waiting_by_run(), {"run_export": expected})

    def test_en_espera_no_cambia_dormida_avance_ni_la_salida_sin_quietos(self):
        dormant = []
        for agents in ([], [self.agent("blocked")]):
            self.waiting_fixtures(agents=agents, dormant=True)
            report, _ = self._json_report()
            self.assertEqual([(row["run"], row["terminal"]) for row in report["dormidas"]],
                             [("run_export", "term_new")])
            self.assertEqual(len(report["en_espera"]), 1)
            dormant.append(report["dormidas"])
        self.assertEqual(*dormant)

        self.waiting_fixtures(agents=[self.agent("working")])
        plain, stderr = self._json_report()
        self.assertNotIn("en_espera", plain)
        self.assertEqual(json.loads(stderr)["en_espera"], 0)
        self.assertNotIn("En espera", self.estado().stdout)
        self.waiting_fixtures(agents=[self.agent("working")], tasks=[self.wait_task()])
        self.assertEqual(self._json_report()[0], plain)

    def test_en_espera_no_entra_cerrado_ni_sin_pestana_y_pausado_si(self):
        fixtures = self.waiting_fixtures()
        terminals = fixtures / "terminal-list.json"
        ps = fixtures / "worktree-ps.json"
        payload, trees = json.loads(terminals.read_text()), json.loads(ps.read_text())
        # El cerrado conserva una pestaña quieta, con su agente.
        payload["result"]["terminals"][2].update(tabId="tab_closed", leafId="leaf_closed")
        trees["result"]["worktrees"][2]["agents"] = [self.agent(pane="tab_closed:leaf_closed")]
        ps.write_text(json.dumps(trees))
        terminals.write_text(json.dumps(payload))
        silent = {"run_export": "No avisó qué espera"}
        self.assertEqual(self.waiting_by_run(), silent)

        pauses = self.repo / ".git/supervisar/pausas"
        pauses.write_text("export\n")
        self.assertEqual(self.waiting_by_run(), silent)

        del payload["result"]["terminals"][0]
        terminals.write_text(json.dumps(payload))
        for paused in (True, False):
            with self.subTest("sin pestaña", paused=paused):
                if not paused:
                    pauses.unlink()
                self.assertEqual(self.waiting_by_run(), {})

        close = dict(id="msg_close_export", created_at="2026-01-02T12:30:00Z",
                     subject="cierre: intent/export/intent.md", body="resultado: abandonado · ya no",
                     from_handle="term_new")
        self.waiting_fixtures(messages=[close])
        self.assertEqual(self.waiting_by_run(), {})

    def test_en_espera_pestana_despertada_con_handle_nuevo(self):
        self.waiting_fixtures(tasks=[self.wait_task()], handle="term_woken")
        self.assertEqual(self.waiting_by_run(), {"run_export": "Espera hasta que finalice la revisión"})

    def test_en_espera_un_solo_renglon_por_intent(self):
        newer = dict(id="msg_alta_newer", created_at="2026-01-02T12:30:00Z",
                     subject="alta: intent/export/intent.md", from_handle="term_new",
                     body="proyecto: $REPO/export · rama: feat/export · run: run_export_new",
                     sender_pane_key="tab_alta:leaf_alta")
        self.waiting_fixtures(messages=[newer])
        self.assertEqual(self.waiting_by_run(), {"run_export_new": "No avisó qué espera"})

        fixtures = self.waiting_fixtures()
        (fixtures / "orchestration-inbox-run_other.json").write_text(json.dumps(
            {"result": {"messages": [newer]}}))
        self.assertEqual(self.waiting_by_run(), {})

    # El inbox falso fecha los mensajes en el día de ayer; las tareas de estas pruebas, también.
    DAY = (TODAY - timedelta(days=1)).isoformat()
    LISTS = {"cerrada": "caidos", "suspendida": "suspendidos", "despertada": "suspendidos",
             "dormida": "dormidas", "abierta": None}
    UNREAD = "Nadie leyó tu respuesta, hay que reabrir el trabajo: ¿Dos?"
    UNREAD_DORMANT = "Nadie leyó tu respuesta, hay que despertar la pestaña: ¿Dos?"
    SILENT = "No avisó qué espera"

    def motive_task(self, motive="la revisión", minute=0, **extra):
        return dict(id=f"task_wait_{minute}", created_at=f"{self.DAY} 13:{minute:02d}:00",
                    task_title=f"espera: {motive}", spec=motive, status="pending", parent_id=None,
                    result=None, **extra)

    def tab_fixtures(self, state, tasks=(), messages=(), agents=None):
        """run_export en cada estado de pestaña; `despertada` es una suspendida con handle nuevo."""
        fixtures = self.waiting_fixtures(agents=agents, tasks=tasks, messages=messages,
                                         dormant=state == "dormida",
                                         handle="term_woken" if state == "despertada" else "term_new")
        if state in ("cerrada", "suspendida"):
            for name, change in (("terminal-list.json", lambda result: result["terminals"].pop(0)),
                                 ("worktree-ps.json", lambda result: result["worktrees"][0].update(
                                     liveTerminalCount=0, agents=[]))):
                payload = json.loads((fixtures / name).read_text())
                change(payload["result"])
                (fixtures / name).write_text(json.dumps(payload))
        pauses = self.repo / ".git/supervisar/pausas"
        pauses.unlink(missing_ok=True)
        if state in ("suspendida", "despertada"):
            pauses.write_text("export\n")

    def export_row(self, state):
        """La fila de run_export en su lista y en «En espera», sin lo que ya traía."""
        report, _ = self._json_report()
        keys = ("waiting", "te_toca", "waiting_msg", "waiting_at")
        rows = []
        for name in (self.LISTS[state], "en_espera"):
            found = [row for row in report.get(name, []) if row["run"] == "run_export"] if name else []
            rows.append({key: found[0][key] for key in keys if key in found[0]} if found else None)
        return rows

    def shown(self, state):
        listed, waiting = self.export_row(state)
        return listed if listed is not None else waiting

    def ask(self, msg_id="msg_two", minute=20, text="¿Dos?"):
        return dict(id=msg_id, created_at=f"2026-01-02T12:{minute}:00Z", subject=f"pregunta: {text}",
                    body="opciones: a) sí · b) no", from_handle="term_new")

    def answer(self, body="a", read=0, target="msg_two", name="msg_re"):
        row = dict(id=name, created_at="2026-01-02T12:40:00Z", subject="Re: pregunta", thread_id=target,
                   from_handle="term_other", body=body)
        return row if read is None else dict(row, read=read)

    def test_cada_pestana_quieta_dice_que_espera(self):
        at = f"{self.DAY}T13:00:00Z"
        for state in ("cerrada", "suspendida", "despertada", "dormida"):
            for tasks in ([self.motive_task()], []):
                with self.subTest(state, motive=bool(tasks)):
                    self.tab_fixtures(state, tasks=tasks)
                    listed, waiting = self.export_row(state)
                    expected = {"waiting": "Espera la revisión" if tasks else self.SILENT}
                    # Con hora de quietud (la despertada tiene agente) no hay `waiting_at`.
                    if tasks and state != "despertada":
                        expected["waiting_at"] = at
                    if state == "dormida":
                        # El agente de la dormida dice desde cuándo está quieta: no va `waiting_at`.
                        expected.pop("waiting_at", None)
                    self.assertEqual(listed, expected)
                    if state in ("despertada", "dormida"):
                        self.assertEqual(waiting, {"waiting": expected["waiting"]})
                    else:
                        self.assertIsNone(waiting)

    def test_abierta_y_quieta_con_pregunta_o_conflicto_le_toca_en_espera(self):
        conflict = [self.answer("a", 1), self.answer("b", 1, name="msg_re_b")]
        for label, answers in (("sin contestar", []), ("conflicto", conflict)):
            with self.subTest(label):
                self.tab_fixtures("abierta", messages=[self.ask(), *answers])
                self.assertIs(self.shown("abierta").get("te_toca"), True)

    def test_dormida_quieta_no_usa_una_espera_anterior_a_esa_quietud(self):
        self.tab_fixtures("dormida", tasks=[self.wait_task(before=3600)])
        self.assertEqual(self.shown("dormida"), {"waiting": self.SILENT})

    def test_pregunta_tras_despertar_contestada_con_otro_texto_o_sin_leer(self):
        woken = dict(self.ask(), from_handle="term_woken", sender_pane_key="tab_alta:leaf_alta")
        for read, lead, turn in (
                (1, "Espera que el orquestador lea tu respuesta a: ¿Dos?", {}),
                (0, self.UNREAD, {"te_toca": True})):
            with self.subTest(read=read):
                self.tab_fixtures("cerrada", messages=[woken, self.answer("otro texto", read)])
                self.assertEqual(self.shown("cerrada"), {"waiting": lead, "waiting_msg": "msg_two", **turn})

    def test_la_respuesta_sin_leer_le_toca_a_denis_si_esta_cerrado_o_dormido(self):
        marked = {"waiting": self.UNREAD, "te_toca": True, "waiting_msg": "msg_two"}
        free = {"waiting": "Espera que el orquestador lea tu respuesta a: ¿Dos?", "waiting_msg": "msg_two"}
        for state in ("cerrada", "suspendida", "dormida", "abierta"):
            for body, read in (("a", 0), ("definitiva: a", 0), ("a", 1), ("después", 0), ("después", 1), ("a", None)):
                with self.subTest(state, body=body, read=read):
                    self.tab_fixtures(state, messages=[self.ask(), self.answer(body, read)])
                    if read == 0 and state != "abierta":
                        expected = {**marked, "waiting": self.UNREAD_DORMANT} if state == "dormida" else marked
                    else:
                        expected = free if body == "después" else {"waiting": self.SILENT}
                    if state == "abierta":
                        expected = {"waiting": expected["waiting"]}
                    self.assertEqual(self.shown(state), expected)
                    if state == "dormida":
                        in_waiting = {key: value for key, value in expected.items()
                                      if key != "waiting_msg" or "te_toca" in expected}
                        self.assertEqual(self.export_row(state)[1], in_waiting)

    def test_lo_que_no_le_toca_a_denis_va_sin_marca(self):
        conflict = [self.ask(), self.answer("a"), self.answer("b", name="msg_re_b")]
        self.tab_fixtures("cerrada", messages=conflict)
        self.assertEqual(self.shown("cerrada"), {
            "waiting": "Espera que elijas cuál de tus respuestas vale: ¿Dos?", "te_toca": True,
            "waiting_msg": "msg_two"})

        annulled = dict(id="msg_void", created_at="2026-01-02T12:45:00Z", subject="decisión: msg_two",
                        body="anulada: ya no", from_handle="term_panel")
        self.tab_fixtures("cerrada", messages=[self.ask(), self.answer(), annulled])
        self.assertEqual(self.shown("cerrada"), {"waiting": self.SILENT})

        newer = self.ask("msg_new", 50, "¿Nueva? (reemplaza a msg_two)")
        self.tab_fixtures("cerrada", messages=[self.ask(), self.answer(), newer])
        self.assertEqual(self.shown("cerrada"), {
            "waiting": "Espera tu respuesta: ¿Nueva?", "te_toca": True, "waiting_msg": "msg_new"})

        for text in ("¿Nueva? (reemplaza a msg_two) ahora", "¿Nueva? reemplaza a msg_two ahora"):
            with self.subTest(text=text):
                mid = self.ask("msg_mid", 50, text)
                self.tab_fixtures("cerrada", messages=[self.ask(), self.answer(), mid])
                self.assertEqual(self.shown("cerrada"), {
                    "waiting": "Espera tu respuesta: ¿Nueva? ahora", "te_toca": True, "waiting_msg": "msg_mid"})

    def test_gana_lo_mas_viejo_y_cuenta_el_resto_sin_repetir(self):
        later = self.ask("msg_three", 30, "¿Tres?")
        self.tab_fixtures("cerrada", messages=[self.ask(), self.answer(), later])
        self.assertEqual(self.shown("cerrada")["waiting"], f"{self.UNREAD} (y 1 más)")
        self.tab_fixtures("cerrada", messages=[self.ask(minute=35), self.answer(), later])
        self.assertEqual(self.shown("cerrada")["waiting"], "Espera tu respuesta: ¿Tres? (y 1 más)")

    def test_un_caido_conserva_la_respuesta_con_otro_texto(self):
        self.tab_fixtures("cerrada", messages=[self.ask(), self.answer("después\ndel almuerzo", 1)])
        report, _ = self._json_report()
        row, = report["caidos"][0]["questions"]
        self.assertEqual(row["free_text"], "después\ndel almuerzo")
        fallen = self.estado().stdout.split("## Orquestadores caídos")[1].split("\n## ")[0]
        self.assertIn("respuesta: después del almuerzo", fallen)

    def test_el_motivo_vale_hasta_que_el_orquestador_sigue(self):
        def message(sender, **extra):
            return dict(id="msg_later", created_at="2026-01-02T13:30:00Z", subject="worker_done", body="",
                        from_handle=sender, **extra)

        def later_task(**author):
            return dict(id="task_later", created_at=f"{self.DAY} 13:30:00", task_title="paso 9: seguir",
                        status="pending", parent_id=None, result=None, **author)

        kept = {"waiting": "Espera la revisión", "waiting_at": f"{self.DAY}T13:00:00Z"}
        voided = {"waiting": self.SILENT}
        alta = dict(id="msg_alta_again", created_at="2026-01-02T13:30:00Z", subject="alta: intent/export/intent.md",
                    body="proyecto: $REPO/export · rama: feat/export · run: run_export", from_handle="term_resumed",
                    sender_pane_key="tab_alta:leaf_alta")
        cases = [
            ("mensaje del handle", [message("term_new")], [], voided),
            ("mensaje del handle de un alta anterior", [message("term_old")], [], voided),
            ("mensaje del pane", [message("term_woken", sender_pane_key="tab_alta:leaf_alta")], [], voided),
            ("alta nueva", [alta], [], voided),
            ("tarea del handle", [], [later_task(created_by_terminal_handle="term_new")], voided),
            ("tarea del pane", [], [later_task(created_by_pane_key="tab_alta:leaf_alta")], voided),
            ("tarea sin autor", [], [later_task()], voided),
            ("worker_done de un worker", [message("term_worker", sender_pane_key="tab_w:leaf_w")], [], kept),
            ("tarea de un worker", [], [later_task(created_by_terminal_handle="term_worker",
                                                   created_by_pane_key="tab_w:leaf_w")], kept),
            ("otra espera", [message("term_new")], [self.motive_task("el deploy", 45)],
             {"waiting": "Espera el deploy", "waiting_at": f"{self.DAY}T13:45:00Z"}),
        ]
        for label, messages, tasks, expected in cases:
            with self.subTest(label):
                self.tab_fixtures("cerrada", tasks=[self.motive_task(), *tasks], messages=messages)
                self.assertEqual(self.shown("cerrada"), expected)

    def test_dormida_que_figura_trabajando_muestra_el_ultimo_motivo(self):
        self.tab_fixtures("dormida", tasks=[self.motive_task()], agents=[self.agent("working")])
        self.assertEqual(self.export_row("dormida"), [
            {"waiting": "Espera la revisión", "waiting_at": f"{self.DAY}T13:00:00Z"}, None])

    def test_el_texto_dice_lo_mismo_que_el_json(self):
        sections = {"cerrada": "Orquestadores caídos", "suspendida": "Orquestadores suspendidos",
                    "dormida": "Orquestadores dormidos"}
        for state, title in sections.items():
            for messages in ([], [self.ask()]):
                with self.subTest(state, asked=bool(messages)):
                    self.tab_fixtures(state, tasks=[self.motive_task()], messages=messages, agents=[])
                    text = self.estado().stdout
                    line = next(line for line in text.split(f"## {title}\n")[1].splitlines()
                                if line.startswith("- `run_export`"))
                    if messages:
                        self.assertIn("Espera tu respuesta: ¿Dos? · Te toca · `msg_two`", line)
                    else:
                        self.assertIn(f"Espera la revisión · avisado {self.DAY} 13:00 UTC", line)
                        self.assertNotIn("Te toca", text)
                    if state == "dormida":
                        waiting = text.split("## En espera\n")[1].split("\n## ")[0]
                        self.assertEqual("· Te toca" in waiting, bool(messages))

    def test_los_campos_nuevos_no_cambian_grupos_ni_salen_con_pregunta(self):
        self.tab_fixtures("cerrada", messages=[self.ask(), self.answer()])
        report, stderr = self._json_report()
        self.assertEqual([row["run"] for row in report["caidos"]], ["run_export"])
        self.assertEqual((report["suspendidos"], report["dormidas"]), ([], []))
        self.assertEqual(report["caidos"][0]["questions"], [])
        self.assertEqual(report["closed_questions"]["msg_two"],
                         {"reason": "answered", "answers": ["a"], "origin": "other", "terminal": None,
                          "created_at": f"{self.DAY}T12:20:00Z", "question": "¿Dos?"})
        event = json.loads(stderr)
        self.assertEqual((event["caidos"], event["questions"], event["en_espera"]), (1, 1, 0))
        single = self.estado("--json", "--pregunta", "msg_two").stdout
        self.assertNotIn("waiting", single)
        self.assertNotIn("te_toca", single)

    def test_en_espera_agentes_invalidos_fallan_como_una_lectura_de_orca(self):
        self.waiting_fixtures(agents=["roto"])
        output = self.estado("--json")
        self.assertEqual(output.returncode, 1)
        event = json.loads(output.stderr)
        self.assertEqual((event["operation"], event["code"]), ("orca worktree ps", "invalid_rows"))

    # «Sin arrancar»: intents de la carpeta principal sin ninguna alta.

    def write_intent(self, feature, header="Autor: Denis · Estado: aceptado · Fecha: 2026-01-01", raw=None):
        path = self.repo / "intent" / feature / "intent.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw if raw is not None else f"# Intención\n{header}\n\n## Problema\nx\n".encode())

    def add_to_inbox(self, *messages, inbox="run_sup"):
        fixtures = self.repo / "fixtures/orca"
        if not fixtures.exists():
            self.local_fixtures()
        path = fixtures / f"orchestration-inbox-{inbox}.json"
        payload = json.loads(path.read_text()) if path.exists() else {"result": {"messages": []}}
        payload["result"]["messages"].extend(messages)
        path.write_text(json.dumps(payload))

    def alta(self, feature, folder="$REPO/export", run="run_new", name="msg_new_alta"):
        return dict(id=name, created_at="2026-01-02T12:30:00Z", subject=f"alta: intent/{feature}/intent.md",
                    body=f"proyecto: {folder} · rama: feat/{feature} · run: {run}", from_handle=f"term_{run}")

    def not_started(self):
        report, stderr = self._json_report()
        return {row["intent"]: row["detail"] for row in report.get("sin_arrancar", [])}, json.loads(stderr)

    def test_sin_arrancar_aceptado_borrador_y_anidado(self):
        self.write_intent("nuevo")
        self.write_intent("idea", "Estado: borrador")
        self.write_intent("a/b")
        rows, event = self.not_started()
        self.assertEqual(rows, {"intent/a/b/intent.md": "aceptado, sin orquestador",
                                "intent/idea/intent.md": "borrador, sin aceptar",
                                "intent/nuevo/intent.md": "aceptado, sin orquestador"})
        self.assertEqual(event["sin_arrancar"], 3)
        self.assertEqual(event["outcome"], "success")
        output = self.estado()
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertIn("## Sin arrancar\n"
                      "- `intent/a/b/` · aceptado, sin orquestador\n"
                      "- `intent/idea/` · borrador, sin aceptar\n"
                      "- `intent/nuevo/` · aceptado, sin orquestador", output.stdout)

    def test_sin_arrancar_va_despues_de_en_espera(self):
        self.write_intent("nuevo")
        self.waiting_fixtures(tasks=[self.wait_task()])
        output = self.estado()
        self.assertLess(output.stdout.index("## En espera"), output.stdout.index("## Sin arrancar"))

    def test_sin_arrancar_con_alta_viva_o_cerrada_no_sale(self):
        # export tiene un alta viva y closed una con su cierre.
        self.write_intent("export")
        self.write_intent("closed")
        rows, _ = self.not_started()
        self.assertEqual(rows, {})

    def test_sin_arrancar_omite_raiz_y_archivados_y_no_muestra_la_seccion_vacia(self):
        for feature in ("", "archivo/vieja", "archivo/a/b"):
            self.write_intent(feature)
        report, stderr = self._json_report()
        self.assertNotIn("sin_arrancar", report)
        self.assertEqual(json.loads(stderr)["sin_arrancar"], 0)
        self.assertNotIn("## Sin arrancar", self.estado().stdout)

    def test_sin_arrancar_desde_un_worktree_mira_la_carpeta_principal(self):
        self.write_intent("nuevo")
        output = self.estado("--json", cwd=self.repo / "export")
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertEqual([row["intent"] for row in json.loads(output.stdout)["sin_arrancar"]],
                         ["intent/nuevo/intent.md"])

    def test_sin_arrancar_no_supone_un_estado_ni_falla_con_un_archivo_ilegible(self):
        self.write_intent("sin-cabecera", "Autor: Denis")
        self.write_intent("otro-estado", "Estado: aprobado")
        self.write_intent("cuerpo", raw=b"# x\n\n## Problema\nEstado: aceptado\n")
        self.write_intent("latin1", raw="Estado: aceptado · ñ\n".encode("latin-1"))
        rows, event = self.not_started()
        missing = "`Estado:` ausente o no reconocido"
        self.assertEqual(rows, {"intent/cuerpo/intent.md": missing,
                                "intent/latin1/intent.md": "archivo ilegible",
                                "intent/otro-estado/intent.md": missing,
                                "intent/sin-cabecera/intent.md": missing})
        self.assertEqual(event["outcome"], "degraded")
        self.assertEqual(event["unreadable_intents"], ["intent/latin1/intent.md"])

    def test_sin_arrancar_el_alta_de_otro_proyecto_no_cuenta(self):
        self.write_intent("nuevo")
        self.add_to_inbox(self.alta("nuevo", folder="/otro/proyecto"), inbox="run_ajeno")
        rows, _ = self.not_started()
        self.assertEqual(list(rows), ["intent/nuevo/intent.md"])

    def test_sin_arrancar_cuenta_un_alta_en_otro_buzon_o_con_el_worktree_borrado(self):
        self.write_intent("otro-buzon")
        self.write_intent("borrado")
        self.add_to_inbox(self.alta("otro-buzon"), inbox="run_anterior")
        self.add_to_inbox(self.alta("borrado", folder="/ya/no/existe", run="run_gone", name="msg_gone"))
        self.env["FIXTURE_UNKNOWN_RUN"] = "run_gone"
        rows, _ = self.not_started()
        self.assertEqual(rows, {})

    def test_sin_arrancar_no_sale_con_pregunta(self):
        self.write_intent("nuevo")
        output = self.estado("--json", "--pregunta", "msg_open")
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertNotIn("sin_arrancar", json.loads(output.stdout))

    @unittest.skipIf(os.geteuid() == 0, "root lee cualquier carpeta")
    def test_sin_arrancar_una_carpeta_sin_permiso_sale_ilegible_y_degrada(self):
        self.write_intent("secreta")
        for folder, mode, intent in (("intent/secreta", 0, "intent/secreta/intent.md"),
                                     ("intent/secreta", 0o600, "intent/secreta/intent.md"),
                                     ("intent", 0, "intent/intent.md")):
            with self.subTest(folder=folder, mode=oct(mode)):
                path = self.repo / folder
                before = path.stat().st_mode & 0o7777
                path.chmod(mode)
                try:
                    rows, event = self.not_started()
                finally:
                    path.chmod(before)
                self.assertEqual(rows, {intent: "carpeta ilegible"})
                self.assertEqual(event["outcome"], "degraded")
                self.assertEqual(event["unreadable_intents"], [intent])

    @unittest.skipIf(os.geteuid() == 0, "root lee cualquier carpeta")
    def test_sin_arrancar_una_carpeta_archivada_sin_permiso_no_sale(self):
        self.write_intent("archivo/vieja")
        for folder in ("intent/archivo/vieja", "intent/archivo"):
            with self.subTest(folder=folder):
                path = self.repo / folder
                before = path.stat().st_mode & 0o7777
                path.chmod(0)
                try:
                    rows, event = self.not_started()
                finally:
                    path.chmod(before)
                self.assertEqual(rows, {})
                self.assertEqual(event["outcome"], "success")

    def test_sin_arrancar_el_estado_puede_llevar_una_aclaracion(self):
        self.write_intent("aceptado", 'Autor: D · Estado: aceptado (Denis: "dale") · Fecha: 2026-01-01')
        self.write_intent("pegado", "Estado: aceptado(tanda 2)")
        self.write_intent("borrador", "Estado: borrador (falta un dato)")
        rows, _ = self.not_started()
        self.assertEqual(rows, {"intent/aceptado/intent.md": "aceptado, sin orquestador",
                                "intent/borrador/intent.md": "borrador, sin aceptar",
                                "intent/pegado/intent.md": "aceptado, sin orquestador"})

    def test_sin_arrancar_omite_los_descartados(self):
        self.write_intent("baja", "Autor: D · Estado: descartado · Fecha: 2026-01-01")
        self.write_intent("baja-con-motivo", "Estado: descartado (duplicado)")
        rows, event = self.not_started()
        self.assertEqual(rows, {})
        self.assertEqual(event["outcome"], "success")

    def test_sin_arrancar_lee_un_intent_largo(self):
        self.write_intent("largo", raw="Estado: aceptado\n\n## Problema\n".encode() + b"x" * 100_000)
        rows, _ = self.not_started()
        self.assertEqual(rows, {"intent/largo/intent.md": "aceptado, sin orquestador"})

    def test_sin_arrancar_el_buzon_propio_cuenta_sin_ningun_worktree_vivo(self):
        self.write_intent("borrado")
        path = self.local_fixtures() / "orchestration-inbox-run_sup.json"
        payload = json.loads(path.read_text())
        payload["result"]["messages"] = [
            self.alta("borrado", folder="/ya/no/existe", run="run_gone", name="msg_gone")]
        path.write_text(json.dumps(payload))
        self.env["FIXTURE_UNKNOWN_RUN"] = "run_gone"
        rows, _ = self.not_started()
        self.assertEqual(rows, {})

    def test_sin_arrancar_un_alta_sin_run_valido_o_de_otro_archivo_se_avisa(self):
        self.write_intent("nuevo")
        bad_run = self.alta("nuevo", run="sin-prefijo", name="msg_bad_run")
        bad_name = dict(self.alta("nuevo", name="msg_bad_name"), subject="alta: intent/nuevo/plan.md")
        self.add_to_inbox(bad_run, bad_name)
        rows, event = self.not_started()
        self.assertEqual(sorted(row["msg_id"] for row in event.get("invalid_registrations", [])),
                         ["msg_bad_name", "msg_bad_run"])
        self.assertEqual(list(rows), ["intent/nuevo/intent.md"])

    # «Pestañas que te esperan»: cartel de permiso, cartel de auto mode y pregunta sin mandar.

    AUTO_MODE = (TESTS / "fixtures/pantalla-auto-mode.txt").read_text().splitlines()

    def tab_file(self, handle="term_new", at=None, aviso=True, raw=None):
        path = self.home / ".local/state/supervisar/avisos-pestana" / f"{handle}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        at = self.QUIET.timestamp() - 10 if at is None else at
        path.write_text(raw if raw is not None else json.dumps(
            {"version": 1, "sesion": "s1", "prompt_id": "p1", "at": at, "aviso": aviso}))

    def screen(self, lines, handle="term_new"):
        fixtures = self.repo / "fixtures"
        path = (fixtures / "pantallas/una-linea.json" if handle == "term_new"
                else fixtures / f"orca/terminal-read-{handle}.json")
        path.write_text(json.dumps({"ok": True, "result": {"terminal": {"source": "screen", "tail": lines}}}))

    def permission_agent(self, **kwargs):
        row = self.agent(**{"state": "waiting", **kwargs})
        row["programStatus"] = dict(state="blocked", kind="permission", message="Bash: cat /ruta/reservada")
        return row

    def tab_notices(self):
        report, _ = self._json_report()
        return report.get("avisos_pestana", [])

    def kinds(self):
        return [(row["terminal"], row["kind"]) for row in self.tab_notices()]

    def test_avisos_permiso_sin_el_mensaje(self):
        for state, main in (("waiting", ...), ("blocked", ...), ("waiting", ("working", self.QUIET))):
            with self.subTest(state=state, main=main):
                self.waiting_fixtures(agents=[self.permission_agent(state=state, main=main)])
                output = self.estado("--json")
                self.assertEqual(json.loads(output.stdout)["avisos_pestana"], [
                    {"terminal": "term_new", "name": "orq-export", "kind": "permiso",
                     "since": "2026-01-02T13:00:00Z"}])
                self.assertNotIn("reservada", output.stdout + output.stderr)

    def test_avisos_la_misma_pestana_quieta_da_el_aviso_y_la_fila_te_toca(self):
        self.waiting_fixtures(agents=[self.permission_agent()], answered=False)
        report, _ = self._json_report()
        self.assertEqual([(row["terminal"], row["kind"]) for row in report["avisos_pestana"]],
                         [("term_new", "permiso")])
        row, = report["en_espera"]
        self.assertEqual((row["run"], row["te_toca"], row["waiting_msg"]), ("run_export", True, "msg_oldest"))

    def test_avisos_dormida_con_respuesta_sin_leer_da_aviso_y_filas_sin_cambiar_pregunta(self):
        single = []
        for read in (0, 1):
            reply = dict(id="msg_unread", created_at="2026-01-02T12:25:00Z", subject="Re: pregunta",
                         thread_id="msg_oldest", from_handle="term_sup", body="a", read=read)
            other = dict(id="msg_done_other", created_at="2026-01-02T12:20:00Z", subject="decisión: msg_conflict",
                         body="ya resuelta (panel)", from_handle="term_panel")
            self.waiting_fixtures(dormant=True, answered=False, messages=[other, reply])
            self.tab_file()
            report, _ = self._json_report()
            self.assertEqual([(row["terminal"], row["kind"]) for row in report["avisos_pestana"]],
                             [("term_new", "sin_mandar")])
            (dormant,), (waiting,) = report["dormidas"], report["en_espera"]
            self.assertEqual(dormant["waiting"], waiting["waiting"])
            self.assertEqual((dormant.get("te_toca"), waiting.get("te_toca")), (True, True) if not read else (None, None))
            output = self.estado("--json", "--pregunta", "msg_oldest")
            self.assertEqual(output.returncode, 0, output.stderr)
            single.append(json.loads(output.stdout))
        self.assertEqual(single[0], single[1])
        self.assertNotIn("avisos_pestana", single[0])
        self.assertNotIn("en_espera", single[0])

    def test_avisos_de_dos_orquestadores_del_mismo_intent_en_la_misma_carpeta(self):
        # shared: el alta nueva sale de la misma pestaña; dormant: la vieja se durmió.
        for branch, shared, dormant, expected in (
            ("feat/export", False, False, ["term_new", "term_second"]),
            ("feat/otra", False, False, ["term_new", "term_second"]),
            ("feat/otra", True, False, ["term_new"]),
            ("feat/otra", False, True, ["term_second"]),
        ):
            with self.subTest(branch=branch, shared=shared, dormant=dormant):
                handle, pane = ("term_new", "tab_alta:leaf_alta") if shared else ("term_second", "tab_2:leaf_2")
                fixtures = self.waiting_fixtures(
                    agents=[self.permission_agent(), self.permission_agent(pane="tab_2:leaf_2")], dormant=dormant,
                    messages=[dict(
                        id="msg_second", created_at="2026-01-02T12:30:00Z", subject="alta: intent/export/intent.md",
                        from_handle=handle, sender_pane_key=pane,
                        body=f"proyecto: $REPO/export · rama: {branch} · run: run_second")])
                tabs = fixtures / "terminal-list.json"
                data = json.loads(tabs.read_text())
                if not shared:
                    data["result"]["terminals"].append(dict(
                        data["result"]["terminals"][0], handle="term_second", tabId="tab_2", leafId="leaf_2",
                        ptyId="pty", verdict="live"))
                tabs.write_text(json.dumps(data))
                tasks = fixtures / "orchestration-task-list-run_export.json"
                (fixtures / "orchestration-task-list-run_second.json").write_text(tasks.read_text())

                report, _ = self._json_report()

                self.assertEqual(sorted(row["terminal"] for row in report["avisos_pestana"]), expected)
                self.assertEqual(len(report["en_espera"]), len(expected))
                self.assertEqual(report["dormidas"], [])

    def test_avisos_permiso_pide_estado_quieto_y_programstatus_de_permiso(self):
        other = self.permission_agent()
        other["programStatus"]["kind"] = "question"
        done = self.permission_agent()
        done["programStatus"]["state"] = "done"
        for name, agent in (("otro kind", other), ("programa sin bloqueo", done),
                            ("agente trabajando", self.permission_agent(state="working")),
                            ("sin programStatus", self.agent(state="waiting"))):
            with self.subTest(name):
                self.waiting_fixtures(agents=[agent])
                self.assertEqual(self.tab_notices(), [])

    def test_avisos_auto_mode_aunque_el_agente_figure_trabajando(self):
        split = [*self.AUTO_MODE[1:-1], "  ↑/↓ to navigate · esc to", "  cancel", "", "   "]
        for name, lines in (("captura", self.AUTO_MODE), ("partido y con filas vacías", [self.AUTO_MODE[0], *split])):
            with self.subTest(name):
                self.waiting_fixtures(agents=[self.agent(state="working")])
                self.screen(lines)
                self.assertEqual(self.tab_notices(), [
                    {"terminal": "term_new", "name": "orq-export", "kind": "auto_mode",
                     "since": "2026-01-02T13:00:00Z"}])

    def test_una_hora_imposible_de_orca_conserva_el_aviso_sin_mandar(self):
        self.tab_file()
        for name, value in (("enorme", 1e30), ("negativa", -1e30), ("nan", float("nan")), ("entero", 10 ** 400)):
            with self.subTest(name):
                row = self.agent()
                row["stateStartedAt"] = row["mainAgent"]["stateStartedAt"] = value
                self.waiting_fixtures(agents=[row])
                self.assertEqual([r["terminal"] for r in self.tab_notices()], ["term_new"])

    def test_avisos_auto_mode_con_una_palabra_partida_entre_dos_filas(self):
        rows = [row[i:i + 50] for row in self.AUTO_MODE for i in range(0, len(row), 50)]
        self.waiting_fixtures()
        self.screen(rows)
        self.assertEqual(self.kinds(), [("term_new", "auto_mode")])

    def test_una_hora_imposible_de_orca_se_ignora(self):
        for name, value in (("enorme", 1e30), ("negativa", -1e30), ("nan", float("nan")), ("entero", 10 ** 400)):
            with self.subTest(name):
                row = self.agent()
                row["stateStartedAt"] = row["mainAgent"]["stateStartedAt"] = value
                self.waiting_fixtures(agents=[row], answered=False)
                self.screen(self.AUTO_MODE)
                report, _ = self._json_report()
                self.assertEqual([r["terminal"] for r in report["avisos_pestana"]], ["term_new"])
                self.assertEqual([r["run"] for r in report["en_espera"]], ["run_export"])

    def test_avisos_una_charla_que_cita_el_cartel_no_avisa(self):
        below = ["─" * 40, "❯ ", "─" * 40, "  ? for shortcuts"]
        far = [self.AUTO_MODE[0], *[f"fila {n}" for n in range(15)], "  esc to cancel"]
        for name, lines in (("con el prompt abajo", [*self.AUTO_MODE, *below]), ("título lejos del pie", far),
                            ("otro diálogo", ["  ¿Permitir?", "  esc to cancel"])):
            with self.subTest(name):
                self.waiting_fixtures()
                self.screen(lines)
                self.assertEqual(self.tab_notices(), [])

    def test_avisos_sin_mandar_despierto_y_dormido(self):
        self.tab_file()
        for dormant, agents in ((False, None), (True, []), (True, None)):
            with self.subTest(dormant=dormant, agents=agents):
                self.waiting_fixtures(dormant=dormant, agents=agents)
                self.assertEqual(self.tab_notices(), [
                    {"terminal": "term_new", "name": "orq-export", "kind": "sin_mandar",
                     "since": "2026-01-02T12:59:50Z"}])

    def test_avisos_sin_mandar_apagado_vencido_o_trabajando(self):
        cases = (
            ("apagado", dict(aviso=False), {}),
            ("vencido", dict(at=self.QUIET.timestamp() - 301), {}),
            ("trabajando", {}, dict(state="working")),
            ("la quietud de mainAgent manda", {},
             dict(main=("done", self.QUIET + timedelta(hours=1)))),
        )
        for name, file, agent in cases:
            with self.subTest(name):
                self.tab_file(**file)
                self.waiting_fixtures(agents=[self.agent(**agent)])
                self.assertEqual(self.tab_notices(), [])

    def test_avisos_sin_mandar_vale_hasta_300_segundos_despues(self):
        late = self.QUIET + timedelta(hours=1)
        main_first = dict(started=late, main=("done", self.QUIET))
        for name, at, agent in (("límite", 300, {}), ("mainAgent sobre agente", 10, main_first),
                                ("sin mainAgent", 10, dict(main=None))):
            with self.subTest(name):
                self.tab_file(at=self.QUIET.timestamp() - at)
                self.waiting_fixtures(agents=[self.agent(**agent)])
                self.assertEqual(self.kinds(), [("term_new", "sin_mandar")])

    def test_avisos_archivo_ilegible_no_avisa_y_queda_en_el_registro(self):
        self.waiting_fixtures()
        _, stderr = self._json_report()
        self.assertEqual(json.loads(stderr)["outcome"], "success")
        for raw in ("{", "[]", "{}", '{"version": 2, "at": 1, "aviso": true}',
                    '{"version": 1, "at": "ayer", "aviso": true}', '{"version": 1, "at": NaN, "aviso": true}',
                    '{"version": 1, "at": Infinity, "aviso": true}', '{"version": 1, "at": 1, "aviso": "no"}',
                    "[" * 4000, " " * 5000):
            with self.subTest(raw=raw[:40]):
                self.tab_file(raw=raw)
                report, stderr = self._json_report()
                self.assertNotIn("avisos_pestana", report)
                event = json.loads(stderr)
                self.assertEqual((event["outcome"], event["operation"], event["code"]),
                                 ("degraded", "leer aviso de pestaña", "invalid_aviso_pestana"))

    def supervisor_fixtures(self, registered="term_sup_tab", handle="term_sup_tab", agents=(), dormant=False):
        fixtures = self.waiting_fixtures(messages=[
            dict(id="msg_sup_sent", created_at="2026-01-02T12:21:00Z", subject="nota", body="",
                 from_handle=registered, sender_pane_key="tab_sup:leaf_sup")])
        (self.repo / ".git/supervisar/terminal").write_text(registered + "\n")
        terminals = json.loads((fixtures / "terminal-list.json").read_text())
        terminals["result"]["terminals"].append(dict(
            handle=handle, worktreePath="$REPO", tabId="tab_sup", leafId="leaf_sup", connected=True,
            ptyId=None if dormant else "pty", verdict="exited" if dormant else "live"))
        (fixtures / "terminal-list.json").write_text(json.dumps(terminals))
        trees = json.loads((fixtures / "worktree-ps.json").read_text())
        trees["result"]["worktrees"].append(dict(path="$REPO", displayName="main", liveTerminalCount=1,
                                                 isMainWorktree=True, agents=list(agents)))
        (fixtures / "worktree-ps.json").write_text(json.dumps(trees))

    def test_avisos_pestana_del_supervisor_tambien_despertada(self):
        for registered, handle in (("term_sup_tab", "term_sup_tab"), ("term_sup_old", "term_sup_woken")):
            with self.subTest(handle=handle):
                self.tab_file(handle=handle)
                self.supervisor_fixtures(registered=registered, handle=handle)
                self.screen([], handle)
                self.assertEqual(self.tab_notices(), [
                    {"terminal": handle, "name": f"sup-{self.repo.name}", "kind": "sin_mandar",
                     "since": "2026-01-02T12:59:50Z"}])

    def test_avisos_supervisor_con_permiso(self):
        self.supervisor_fixtures(agents=[self.permission_agent(pane="tab_sup:leaf_sup")])
        self.assertEqual(self.kinds(), [("term_sup_tab", "permiso")])

    def test_avisos_supervisor_dormido_no_lee_la_pantalla(self):
        self.tab_file(handle="term_sup_tab")
        self.supervisor_fixtures(dormant=True)
        report, stderr = self._json_report()
        self.assertEqual([row["kind"] for row in report["avisos_pestana"]], ["sin_mandar"])
        self.assertEqual(json.loads(stderr)["outcome"], "success")
        self.assertNotIn('"term_sup_tab"', self.log.read_text())

    def test_avisos_pantalla_ilegible_queda_en_el_registro(self):
        self.tab_file(handle="term_sup_tab")
        self.supervisor_fixtures()
        report, stderr = self._json_report()
        self.assertEqual([row["kind"] for row in report["avisos_pestana"]], ["sin_mandar"])
        event = json.loads(stderr)
        self.assertEqual((event["outcome"], event["code"], event["unreadable_notices"]),
                         ("degraded", "unreadable_notice", 1))

    def test_avisos_ni_worker_ni_run_cerrado_ni_archivado(self):
        fixtures = self.waiting_fixtures(agents=[self.agent(), self.permission_agent(pane="tab_w:leaf_w")])
        terminals = json.loads((fixtures / "terminal-list.json").read_text())
        terminals["result"]["terminals"].append(dict(
            handle="term_worker", worktreePath="$REPO/export", tabId="tab_w", leafId="leaf_w"))
        (fixtures / "terminal-list.json").write_text(json.dumps(terminals))
        for handle in ("term_worker", "term_closed"):
            self.tab_file(handle=handle)
        self.assertEqual(self.tab_notices(), [])
        self.tab_file()
        self.assertEqual(self.kinds(), [("term_new", "sin_mandar")])
        archived = self.repo / "intent/archivo/export"
        archived.mkdir(parents=True)
        (archived / "intent.md").write_text("archivado\n")
        self.waiting_fixtures(agents=[self.agent()], messages=[dict(
            id="msg_close_export", created_at="2026-01-02T12:30:00Z", subject="cierre: intent/export/intent.md",
            body="resultado: terminado · " + "a" * 40, from_handle="term_new")])
        self.assertEqual(self.tab_notices(), [])

    def archive_export(self):
        archived = self.repo / "intent/archivo/export"
        archived.mkdir(parents=True)
        (archived / "intent.md").write_text("archivado\n")

    def shown_as_open(self, task_runs=("run_export",)):
        report, _ = self._json_report()
        self.assertIn("msg_oldest", [row["msg_id"] for row in report["questions"]])
        self.assertNotIn("msg_oldest", report["closed_questions"])
        self.assert_pregunta_matches_full("msg_oldest", task_runs=list(task_runs))

    def edit_fixture(self, name, change):
        path = self.repo / "fixtures/orca" / name
        payload = json.loads(path.read_text())
        change(payload["result"])
        path.write_text(json.dumps(payload))

    def test_archivado_con_la_pestana_abierta_conserva_la_pregunta(self):
        for where in ("sin commitear en el worktree", "commiteado en la rama"):
            with self.subTest(where):
                self.setUp()
                archived = self.repo / "export/intent/archivo/export"
                archived.mkdir(parents=True)
                (archived / "intent.md").write_text("archivado\n")
                if where == "commiteado en la rama":
                    for args in (["add", "-A", "intent"], ["commit", "-qm", "archive"]):
                        subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
                                        *args], cwd=self.repo / "export", check=True)
                self.shown_as_open()

    def test_archivado_con_la_pestana_dormida_conserva_la_pregunta(self):
        self.waiting_fixtures(answered=False, dormant=True)
        self.archive_export()
        self.shown_as_open()

    def test_archivado_con_la_pestana_en_otro_worktree_conserva_la_pregunta(self):
        self.waiting_fixtures(answered=False)
        self.edit_fixture("terminal-list.json",
                          lambda result: result["terminals"][0].update(worktreePath="$REPO/legacy"))
        self.archive_export()
        self.shown_as_open()

    def test_archivado_no_devuelve_preguntas_que_nadie_espera(self):
        def message(name, subject, body="", sender="term_new"):
            return dict(id=name, created_at="2026-01-02T12:30:00Z", subject=subject, body=body, from_handle=sender)

        close = message("msg_close_export", "cierre: intent/export/intent.md", "resultado: abandonado · ya no")

        def without_agent():
            self.waiting_fixtures(answered=False, agents=[])
            self.edit_fixture("terminal-list.json",
                              lambda result: result["terminals"][1].update(agentIdentity="claude"))

        cases = (
            ("contestada", "answered", lambda: self.add_to_inbox(
                message("msg_answer", "decisión: msg_oldest", "a) CSV"))),
            ("anulada", "resolved", lambda: self.add_to_inbox(
                message("msg_void", "decisión: msg_oldest", "anulada: ya no hace falta"))),
            ("reemplazada", "replaced", lambda: self.add_to_inbox(
                message("msg_new", "pregunta: ¿Otra? · reemplaza a msg_oldest", "opciones: a) sí"))),
            ("con cierre", "closed", lambda: self.add_to_inbox(close)),
            ("con cierre en otro supervisor", "closed", lambda: self.add_to_inbox(close, inbox="run_other")),
            ("sin pestaña", "archived", lambda: self.edit_fixture(
                "terminal-list.json", lambda result: result["terminals"].pop(0))),
            ("pestaña sin agente", "archived", without_agent),
            ("run que Orca no tiene", "fallen", lambda: self.env.update(FIXTURE_UNKNOWN_RUN="run_export")),
        )
        for name, reason, arrange in cases:
            with self.subTest(name):
                self.setUp()
                self.waiting_fixtures(answered=False)
                self.archive_export()
                arrange()
                report, _ = self._json_report()
                self.assertNotIn("msg_oldest", [row["msg_id"] for row in report["questions"]])
                self.assertEqual(report["closed_questions"]["msg_oldest"]["reason"], reason)

    def test_avisos_de_un_archivado_sin_cierre(self):
        self.waiting_fixtures()
        self.tab_file()
        self.archive_export()
        self.assertEqual(self.kinds(), [("term_new", "sin_mandar")])
        self.waiting_fixtures(messages=[dict(
            id="msg_close_export", created_at="2026-01-02T12:30:00Z", subject="cierre: intent/export/intent.md",
            body="resultado: abandonado · ya no", from_handle="term_new")])
        self.assertEqual(self.tab_notices(), [])

    def test_avisos_de_un_archivado_no_cambian_el_resto(self):
        self.waiting_fixtures(answered=False)
        self.archive_export()
        without, _ = self._json_report()
        self.tab_file()
        report, _ = self._json_report()
        self.assertTrue(report.pop("avisos_pestana"))
        self.assertEqual(report, without)
        self.assertNotIn("en_espera", report)
        self.assertIn("run_export", [row["run"] for row in report["questions"]])

    def test_avisos_dos_motivos_dan_una_fila_y_gana_el_cartel(self):
        self.tab_file()
        for agent, expected in ((self.permission_agent(), "permiso"), (self.agent(), "auto_mode")):
            with self.subTest(expected):
                self.waiting_fixtures(agents=[agent])
                self.screen(self.AUTO_MODE)
                self.assertEqual(self.kinds(), [("term_new", expected)])

    def test_avisos_el_resto_del_resumen_no_cambia_y_cada_pantalla_se_lee_una_vez(self):
        self.waiting_fixtures()
        without, _ = self._json_report()
        self.assertNotIn("avisos_pestana", without)
        self.assertNotIn("Pestañas que te esperan", self.estado().stdout)
        self.tab_file()
        self.log.write_text("")
        report, _ = self._json_report()
        reads = [json.loads(line) for line in self.log.read_text().splitlines()]
        self.assertEqual(sum(args[:4] == ["terminal", "read", "--terminal", "term_new"] for args in reads), 1)
        self.assertTrue(report.pop("avisos_pestana"))
        self.assertEqual(report, without)
        output = self.estado()
        self.assertIn("## Pestañas que te esperan\n- `term_new` (orq-export) · terminó con una pregunta sin mandar",
                      output.stdout)
        single = self.estado("--json", "--pregunta", "msg_open")
        self.assertEqual(single.returncode, 0, single.stderr)
        self.assertNotIn("avisos_pestana", json.loads(single.stdout))

    def test_avisos_sin_mandar_acepta_hasta_64_kib_y_rechaza_mas(self):
        self.waiting_fixtures()
        hashes_60 = [f"{i:064x}" for i in range(60)]
        grande = json.dumps({
            "version": 1, "sesion": "s1", "prompt_id": "p1",
            "at": self.QUIET.timestamp() - 10, "aviso": True, "frenadas": hashes_60,
        })
        self.assertGreater(len(grande.encode("utf-8")), 4096)
        self.assertLessEqual(len(grande.encode("utf-8")), 65536)
        self.tab_file(raw=grande)
        report, stderr = self._json_report()
        self.assertEqual(json.loads(stderr)["outcome"], "success")
        self.assertEqual([row["kind"] for row in report["avisos_pestana"]], ["sin_mandar"])

        hashes_1000 = [f"{i:064x}" for i in range(1000)]
        demasiado = json.dumps({
            "version": 1, "sesion": "s1", "prompt_id": "p1",
            "at": self.QUIET.timestamp() - 10, "aviso": True, "frenadas": hashes_1000,
        })
        self.assertGreater(len(demasiado.encode("utf-8")), 65536)
        self.tab_file(raw=demasiado)
        report, stderr = self._json_report()
        self.assertNotIn("avisos_pestana", report)
        event = json.loads(stderr)
        self.assertEqual((event["outcome"], event["operation"], event["code"]),
                         ("degraded", "leer aviso de pestaña", "invalid_aviso_pestana"))

    def test_closed_questions_incluye_terminal_created_at_y_question_en_todas_las_ramas(self):
        fixtures = self.local_fixtures()
        inbox = fixtures / "orchestration-inbox-run_sup.json"
        payload = json.loads(inbox.read_text())
        payload["result"]["messages"].extend([
            dict(id="msg_def_q", created_at="2026-01-02T12:20:00Z",
                 subject="pregunta: ¿Definitiva?", body="opciones: a) sí · b) no", from_handle="term_new"),
            dict(id="msg_def_a", created_at="2026-01-02T12:20:01Z",
                 subject="Re: ¿Definitiva?", body="definitiva: a) sí", from_handle="term_panel", thread_id="msg_def_q"),
            dict(id="msg_conf_res_q", created_at="2026-01-02T12:21:00Z",
                 subject="pregunta: ¿Conflicto resuelto?", body="opciones: a) sí · b) no", from_handle="term_new"),
            dict(id="msg_conf_res_1", created_at="2026-01-02T12:21:01Z",
                 subject="Re: ¿Conflicto resuelto?", body="a) sí", from_handle="term_panel", thread_id="msg_conf_res_q"),
            dict(id="msg_conf_res_2", created_at="2026-01-02T12:21:02Z",
                 subject="decisión: msg_conf_res_q", body="b) no", from_handle="term_new"),
            dict(id="msg_conf_res_3", created_at="2026-01-02T12:21:03Z",
                 subject="decisión: msg_conf_res_q", body="ya resuelta (panel)", from_handle="term_panel"),
            dict(id="msg_miss_q", created_at="2026-01-02T12:22:00Z",
                 subject="pregunta: ¿Sin pestaña?", body="", from_handle="term_unknown"),
        ])
        inbox.write_text(json.dumps(payload))

        report, _ = self._json_report()
        closed = report["closed_questions"]
        self.assertEqual(closed["msg_def_q"], {
            "reason": "answered", "answers": ["a) sí"], "origin": "other",
            "terminal": "term_new", "created_at": fixture_stamp("12:20:00"), "question": "¿Definitiva?",
        })
        self.assertEqual(closed["msg_conf_res_q"], {
            "reason": "resolved", "answers": [],
            "terminal": "term_new", "created_at": fixture_stamp("12:21:00"), "question": "¿Conflicto resuelto?",
        })
        self.assertEqual(closed["msg_miss_q"], {
            "reason": "missing_tab", "answers": [],
            "terminal": None, "created_at": fixture_stamp("12:22:00"), "question": "¿Sin pestaña?",
        })
        self.assertEqual(closed["msg_reply"], {
            "reason": "answered", "answers": ["Sí"], "origin": "other",
            "terminal": "term_new", "created_at": fixture_stamp("12:03:00"), "question": "¿Se publica?",
        })


    def test_avisos_permiso_dice_que_pide(self):
        cases = [
            ("Bash", "git push origin rama", "correr git push"),
            ("Bash", "cd /ruta/x && git push", "correr git push"),
            ("Bash", "cd '/una ruta'; gh pr create --fill", "correr gh pr"),
            ("Bash", "cd /x && rtk orca plugin update id", "correr orca plugin"),
            ("Bash", "rtk bypass git commit -m x", "correr git commit"),
            ("Bash", "claude plugin update x", "correr claude plugin"),
            ("Bash", "claude arreglalo", "correr claude"),
            ("Bash", "git status", "correr git"),
            ("Bash", "git -C ruta push", "correr git"),
            ("Bash", "git\npush", "correr git"),
            ("Bash", "npm install paquete", "correr npm"),
            ("Bash", "python3.12 x.py", "correr python3.12"),
            ("Bash", "X=1 make", "correr un comando"),
            ("Bash", "export X=1", "correr un comando"),
            ("Bash", "./script.sh", "correr un comando"),
            ("Bash", "/usr/bin/env x", "correr un comando"),
            ("Bash", "'git' push", "correr un comando"),
            ("Bash", "$EDITOR x", "correr un comando"),
            ("Bash", "(cd x && ls)", "correr un comando"),
            ("Bash", "cd x || exit", "correr un comando"),
            ("Bash", "cd $(secreto) && ls", "correr un comando"),
            ("Bash", "for x in a b; do ls; done", "correr un comando"),
            ("Bash", "git;ls", "correr un comando"),
            ("Bash", "", "correr un comando"),
            ("Bash", None, "correr un comando"),
            ("Bash", {"command": "git push"}, "correr un comando"),
            ("Edit", "/ruta/x", "editar un archivo"),
            ("Write", None, "editar un archivo"),
            ("NotebookEdit", None, "editar un archivo"),
            ("Read", "/ruta/x", "leer un archivo"),
            ("WebFetch", "https://ejemplo.test", "abrir una página web"),
            ("mcp__server__tool-name", {}, "usar mcp__server__tool-name"),
            ("con espacios", None, None),
            ("x" * 65, None, None),
            (None, "git push", None),
            (7, "git push", None),
        ]
        request = runpy.run_path(str(ESTADO))["permission_request"]
        for tool, tool_input, expected in cases:
            with self.subTest(tool=tool, tool_input=tool_input):
                self.assertEqual(request(dict(toolName=tool, toolInput=tool_input)), expected)
        self.assertIsNone(request({}))

    def test_avisos_pide_llega_solo_en_el_permiso(self):
        self.waiting_fixtures(agents=[dict(self.permission_agent(), toolName="Bash", toolInput="git push origin rama")])
        row, = self.tab_notices()
        self.assertEqual(row, {"terminal": "term_new", "name": "orq-export", "kind": "permiso",
                               "since": "2026-01-02T13:00:00Z", "pide": "correr git push"})
        self.assertNotIn("git push", self.estado().stdout)

        self.waiting_fixtures(agents=[dict(self.agent(), toolName="Bash", toolInput="git push")])
        self.tab_file()
        row, = self.tab_notices()
        self.assertEqual(row["kind"], "sin_mandar")
        self.assertNotIn("pide", row)

    def test_avisos_pide_no_deja_salir_nada_mas_del_comando(self):
        secret = "s3cr3to9999"
        key = "sk-" + "a1b2c3d4e5f6"
        for command in (
            f"CLAVE={secret} curl https://sitio.test/?token={secret}",
            f"{secret}={secret} make",
            f"{key} --flag",
            f"ghp_{secret}",
            f"AKIA{secret.upper()}",
            "0f9e8d7c6b5a4f3e",
            f"git {secret}",
            f"claude {secret}",
            f"git push https://{secret}@host.test/repo",
            f"cd /ruta/{secret} && ls",
            f"cd \"{secret}\"; ls",
            f"ls; echo {secret}",
            f"ls\necho {secret}",
            f"# {secret}\nls",
        ):
            with self.subTest(command=command):
                agent = dict(self.permission_agent(), toolName="Bash", toolInput=command)
                agent["programStatus"]["message"] = f"approve Bash: {command} {secret}"
                self.waiting_fixtures(agents=[agent])
                for args in ((), ("--json",), ("--json", "--pregunta", "msg_oldest")):
                    output = self.estado(*args)
                    self.assertEqual(output.returncode, 0, output.stderr)
                    for leaked in (secret, secret.upper(), key, "0f9e8d7c", "sitio.test", "/ruta/"):
                        self.assertNotIn(leaked, output.stdout.replace(str(self.repo), "") + output.stderr)

    def shell_fixtures(self, row=(), agents=(), other="claude", handle="term_new", pane=True, mail=()):
        """La pestaña del alta de run_export en una fila de `terminal list`; `other` es la identidad de otra pestaña."""
        fixtures = self.waiting_fixtures(agents=list(agents), answered=False, messages=mail)
        path = fixtures / "terminal-list.json"
        payload = json.loads(path.read_text())
        rows = payload["result"]["terminals"]
        tab = dict(handle=handle, worktreePath="$REPO/export", tabId="tab_alta", leafId="leaf_alta",
                   ptyId="pty", connected=False, verdict="unverifiable")
        tab.update(row)
        rows[0] = tab
        if other:
            rows[1]["agentIdentity"] = other
        path.write_text(json.dumps(payload))
        if not pane:
            inbox = fixtures / "orchestration-inbox-run_sup.json"
            payload = json.loads(inbox.read_text())
            for msg in payload["result"]["messages"]:
                msg.pop("sender_pane_key", None)
            inbox.write_text(json.dumps(payload))
        return fixtures

    def fallen(self, *args):
        report, _ = self._json_report() if not args else (json.loads(self.estado("--json", *args).stdout), "")
        return [row["run"] for row in report["caidos"]]

    def test_caidos_por_shell_en_la_pestana_del_alta(self):
        named = [self.agent()]
        for name, row, agents, expected in (
            ("dormida", dict(ptyId=None, connected=True, verdict="exited", agentIdentity="claude"), [], []),
            ("despertando", dict(agentIdentity="claude"), [], []),
            ("no reanudada", {}, [], ["run_export"]),
            ("no reanudada, identidad null", dict(agentIdentity=None), [], ["run_export"]),
            ("no reanudada, identidad vacía", dict(agentIdentity=""), [], ["run_export"]),
            ("despierta sin foco", dict(agentIdentity="claude"), named, []),
            # Solo dura los primeros 3 s, antes de que el agente mande su alta.
            ("recién abierta, sin el campo", dict(connected=True, verdict="live"), [], ["run_export"]),
            ("recién abierta", dict(connected=True, verdict="live", agentIdentity="claude"), named, []),
            ("agents la nombra", {}, named, []),
            ("agents nombra otra", {}, [self.agent(pane="tab_x:leaf_x")], ["run_export"]),
            ("sin pane", dict(leafId=None), [], []),
        ):
            with self.subTest(name):
                self.shell_fixtures(row, agents)
                self.assertEqual(self.fallen(), expected)
                self.assertEqual(self.fallen("--pregunta", "msg_oldest"), expected)

    def test_caidos_por_shell_queda_como_hoy_sin_datos(self):
        self.shell_fixtures(other=None)
        self.assertEqual(self.fallen(), [])
        fixtures = self.shell_fixtures()
        path = fixtures / "worktree-ps.json"
        payload = json.loads(path.read_text())
        del payload["result"]["worktrees"][0]["agents"]
        path.write_text(json.dumps(payload))
        self.assertEqual(self.fallen(), [])

    def test_caidos_por_shell_no_figura_vivo_en_ninguna_parte(self):
        # La otra pestaña de la carpeta tiene sesión: igual está caído.
        fixtures = self.shell_fixtures()
        path = fixtures / "terminal-list.json"
        payload = json.loads(path.read_text())
        payload["result"]["terminals"].append(dict(
            handle="term_other", worktreePath="$REPO/export", ptyId="pty2", connected=True, verdict="live",
            agentIdentity="claude"))
        path.write_text(json.dumps(payload))
        self.screen(self.AUTO_MODE)
        report, _ = self._json_report()
        row, = report["caidos"]
        self.assertEqual(row["run"], "run_export")
        self.assertEqual([(q["msg_id"], q["terminal"]) for q in row["questions"]],
                         [("msg_oldest", None), ("msg_conflict", None)])
        self.assertNotIn("run_export", [q["run"] for q in report["questions"] + report["conflicts"]])
        orchestrator, = [o for o in report["orchestrators"] if o["run"] == "run_export"]
        self.assertEqual(orchestrator["status"], "sin sesiones y sin cierre")
        self.assertFalse(next(s for s in report["sessions"] if s["run"] == "run_export")["live"])
        self.assertNotIn("run_export", str(report["notices"]))
        self.assertNotIn("term_new", str(report["notices"]))
        self.assertNotIn("avisos_pestana", report)
        self.assertNotIn("term_new", str(report["close_candidates"]))
        single = json.loads(self.estado("--json", "--pregunta", "msg_oldest").stdout)
        self.assertEqual(single["caidos"][0]["questions"][0]["terminal"], None)

    def test_caidos_por_shell_de_la_pestana_despertada_con_otro_handle(self):
        self.shell_fixtures(handle="term_woken")
        self.assertEqual(self.fallen(), ["run_export"])
        self.shell_fixtures(handle="term_woken", pane=False, other="claude")
        report, _ = self._json_report()
        # Sin pane no hay pestaña que mirar: sigue el camino de siempre.
        self.assertFalse(next(s for s in report["sessions"] if s["run"] == "run_export")["live"])

    def test_caidos_por_shell_en_pausa_sale_suspendido(self):
        self.shell_fixtures()
        (self.repo / ".git/supervisar/pausas").write_text("export\n")
        report, _ = self._json_report()
        self.assertEqual([r["run"] for r in report["suspendidos"]], ["run_export"])
        self.assertEqual(report["caidos"], [])
        self.assertEqual([q["terminal"] for q in report["questions"] if q["run"] == "run_export"], [None])

    def test_caidos_por_shell_con_un_alta_mas_nueva_no_cuenta(self):
        alta = next(row for row in json.loads((TESTS / "orca/orchestration-inbox-run_sup.json").read_text())
                    ["result"]["messages"] if row["id"] == "msg_alta_11")
        newer = dict(alta, id="msg_alta_newer", created_at="2026-01-02T13:00:00Z", sequence=10_000,
                     from_handle="term_second", body=alta["body"].replace("run_export", "run_second"),
                     sender_pane_key="tab_second:leaf_second")
        fixtures = self.shell_fixtures(mail=[newer])
        shutil.copy(fixtures / "orchestration-task-list-run_export.json",
                    fixtures / "orchestration-task-list-run_second.json")
        self.assertNotIn("run_export", self.fallen())

    def test_caidos_por_shell_con_mas_de_7_dias_sigue_visible(self):
        self.env["FIXTURE_AGE_DAYS"] = "8"
        self.shell_fixtures()
        report, _ = self._json_report()
        row, = report["caidos"]
        self.assertEqual(row["run"], "run_export")
        self.assertEqual([q["msg_id"] for q in row["questions"]], ["msg_oldest", "msg_conflict"])
        # Un caído sin pestaña conserva el corte de 7 días.
        self.assertNotIn("run_legacy", [r["run"] for r in report["caidos"]])

    def test_pregunta_solo_visto_sin_pestana_queda_abierta_sin_terminal(self):
        fixtures = self.local_fixtures()
        inbox = fixtures / "orchestration-inbox-run_sup.json"
        payload = json.loads(inbox.read_text())
        body = (
            "opciones: a) Visto · "
            "contexto: Aviso de la guardia. No hay nada que decidir. · "
            "resumen: Es un aviso de la guardia; elegir a) Visto lo cierra."
        )
        payload["result"]["messages"].append(dict(
            id="msg_guardia_visto", created_at="2026-01-02T12:25:00Z",
            subject="pregunta: alpha: orquestador caído",
            body=body, from_handle="term_inexistente",
        ))
        inbox.write_text(json.dumps(payload))

        report, _ = self._json_report()
        q = next((row for row in report["questions"] if row["msg_id"] == "msg_guardia_visto"), None)
        self.assertIsNotNone(q)
        self.assertIsNone(q["terminal"])
        self.assertIsNone(q["run"])
        self.assertEqual(q["options"], ["a) Visto"])
        self.assertNotIn("msg_guardia_visto", report["closed_questions"])
        self.assertNotIn(
            "msg_guardia_visto",
            [item["msg_id"] for c in report["caidos"] for item in c["questions"]],
        )
        single = json.loads(self.estado("--json", "--pregunta", "msg_guardia_visto").stdout)
        self.assertEqual([row["msg_id"] for row in single["questions"]], ["msg_guardia_visto"])
        self.assertIsNone(single["questions"][0]["terminal"])

    def test_pregunta_visto_con_otra_opcion_u_otra_unica_opcion_sigue_missing_tab(self):
        casos = {
            "visto_y_otra": "opciones: a) Visto · b) Otra",
            "otra_unica": "opciones: a) Otra",
            "visto_minuscula": "opciones: a) visto",
            "visto_numerica": "opciones: 1) Visto",
            "visto_con_punto": "opciones: a) Visto.",
            "vacia": "",
        }
        fixtures = self.local_fixtures()
        inbox = fixtures / "orchestration-inbox-run_sup.json"
        base_payload = json.loads(inbox.read_text())
        for nombre, body in casos.items():
            with self.subTest(nombre):
                payload = json.loads(json.dumps(base_payload))
                payload["result"]["messages"].append(dict(
                    id="msg_case", created_at="2026-01-02T12:25:00Z",
                    subject="pregunta: Prueba", body=body, from_handle="term_inexistente",
                ))
                inbox.write_text(json.dumps(payload))
                report, _ = self._json_report()
                self.assertEqual(report["closed_questions"]["msg_case"]["reason"], "missing_tab")
                self.assertNotIn("msg_case", [row["msg_id"] for row in report["questions"]])

    def test_pregunta_solo_visto_se_cierra_al_contestar_reemplazar_o_resolver(self):
        fixtures = self.local_fixtures()
        inbox = fixtures / "orchestration-inbox-run_sup.json"
        base_payload = json.loads(inbox.read_text())
        pregunta = dict(
            id="msg_visto", created_at="2026-01-02T12:25:00Z",
            subject="pregunta: alpha: orquestador caído",
            body="opciones: a) Visto · contexto: Aviso. · resumen: Cerrar con a) Visto.",
            from_handle="term_inexistente",
        )
        casos = [
            ("contestada", dict(id="msg_r", created_at="2026-01-02T12:26:00Z",
                                subject="Re: alpha: orquestador caído", body="a) Visto",
                                from_handle="term_sup", thread_id="msg_visto"), "answered"),
            ("reemplazada", dict(id="msg_rep", created_at="2026-01-02T12:26:00Z",
                                 subject="pregunta: Nueva reemplaza a msg_visto",
                                 body="opciones: a) Visto", from_handle="term_inexistente"), "replaced"),
            ("resuelta", dict(id="msg_res", created_at="2026-01-02T12:26:00Z",
                              subject="decisión: msg_visto", body="ya resuelta (panel)",
                              from_handle="term_panel"), "resolved"),
        ]
        for nombre, extra, expected_reason in casos:
            with self.subTest(nombre):
                payload = json.loads(json.dumps(base_payload))
                payload["result"]["messages"].extend([pregunta, extra])
                inbox.write_text(json.dumps(payload))
                report, _ = self._json_report()
                self.assertEqual(report["closed_questions"]["msg_visto"]["reason"], expected_reason)
                self.assertNotIn("msg_visto", [row["msg_id"] for row in report["questions"]])

    def test_pregunta_visto_recomendada_queda_abierta_tras_parsear(self):
        fixtures = self.local_fixtures()
        inbox = fixtures / "orchestration-inbox-run_sup.json"
        payload = json.loads(inbox.read_text())
        payload["result"]["messages"].append(dict(
            id="msg_visto_rec", created_at="2026-01-02T12:25:00Z",
            subject="pregunta: alpha: supervisor caído",
            body="opciones: a) Visto (recomendada)",
            from_handle="term_inexistente",
        ))
        inbox.write_text(json.dumps(payload))
        report, _ = self._json_report()
        q = next((row for row in report["questions"] if row["msg_id"] == "msg_visto_rec"), None)
        self.assertIsNotNone(q)
        self.assertEqual(q["options"], ["a) Visto"])
        self.assertIsNone(q["terminal"])

class PruebaFinalChequeosTest(unittest.TestCase):
    """`terminado` exige chequeos legibles en la prueba final, ninguno fallido."""

    def _assert_status(self, expected, casos):
        task_status = runpy.run_path(str(ESTADO))["task_status"]
        sha = "a" * 40
        closure = {"body": f"resultado: terminado · {sha}"}
        for nombre, lineas in casos.items():
            body = f"prueba final: aprueba · commit {sha}\n" + "".join(f"{linea}\n" for linea in lineas)
            tasks = [{"id": "pf", "task_title": "prueba final", "status": "completed",
                      "result": json.dumps({"body": body}), "created_at": "2026-01-02 13:00:00"}]
            with self.subTest(nombre):
                self.assertEqual(task_status(tasks, closure, False, False)[1], expected)

    def test_chequeos_fallidos_o_ausentes(self):
        revision = 'Resultado esperado · "Funciona" → cumple · app.py:1'
        casos = {
            "exit_1": ["pytest → exit 1"],
            "falla": ["Escenario principal → falla · no responde"],
            "lista_de_exits": ["corrida repetida → exit 0/1/0"],
            "segundo_resultado": ["ruff → exit 0 · ok; mypy → exit 2"],
            "exito_y_despues_fallo": ["pytest → exit 0", "pytest → exit 1"],
            "otro_comando_no_repite": ["pytest tests → exit 1", "pytest → exit 0"],
            "falla_esperado": ["Escenario negativo → falla (esperado)"],
            "esperado_despegado": ["test ! -e x → exit 1 · salida vacía (esperado)"],
            "ninguno": [],
            "resultado_en_cita": ['nota: el log decía "pytest → exit 0"', "salida: `pytest → exit 0`"],
        }
        self._assert_status("sin verificar", {n: [*c, revision] for n, c in casos.items()})

    def test_fallos_fuera_de_los_chequeos_y_repeticiones_sin_exito(self):
        casos = {
            "criterio": ["Escenario B → falla · no cumple el criterio"],
            "no_verificable": ["smoke → exit 1 · no verificable"],
            "mayusculas": ["E → FALLA"],
            "pasado": ["E → falló"],
            "igual": ["t → exit=1"],
            "exit_mayusculas": ["p → EXIT 1"],
            "negativo": ["p → exit -1"],
            "prefijo": ["Revisión: pytest → exit 1"],
            "otra_flecha": ["A → falla · paso -> cumple"],
            "cita": ['A → falla · el log decía "campo → cumple"'],
            "codigo_largo": ["pytest → exit " + "1" * 4301],
            "previa_no_corrige": ["pytest → exit 1", "pytest → previa"],
            "sin_comando": ["→ exit 1", "→ exit 0"],
        }
        self._assert_status("sin verificar", {n: ["ruff → exit 0", *c] for n, c in casos.items()})

    def test_fallos_en_evidencia_o_citas_de_revision(self):
        self._assert_status("terminado", {
            "evidencia": ["ruff → exit 0", 'Resultado · "x" → cumple · `cmd` → exit 1'],
            "restricciones": ["ruff → exit 0", 'Restricciones · "a" → no verificable · falla la red'],
            "cita": ["ruff → exit 0", 'R · "a → falla" → cumple · x'],
        })

    def test_repeticion_que_pasa_prueba_negativa_y_citas(self):
        revision = 'Resultado esperado · "Funciona" → cumple · app.py:1'
        casos = {
            "repeticion_exit": ["pytest → exit 1", "pytest → exit 0"],
            "repeticion_escenario": ["Escenario principal → falla · timeout", "Escenario principal → pasa"],
            "negativa_esperada": ["grep -q secreto app.py → exit 1 (esperado)"],
            "fallo_solo_en_cita": ['E1 → pasa · el test espera "cmd → exit 1"'],
            "comando_con_comillas": ['grep -q "a → b" app.py → exit 0'],
        }
        self._assert_status("terminado", {n: [*c, revision] for n, c in casos.items()})

    def test_lineas_que_no_son_chequeos(self):
        self._assert_status("terminado", {"repo_deuda_y_revisiones": [
            "pytest → exit 0",
            "ruff check → exit 0",
            f"repo app · commit {'b' * 40}",
            "deuda · falta cubrir `pytest -k lento → exit 1`",
            'Resultado esperado · "Funciona" → cumple · app.py:1',
            'Restricciones · "Sin red" → no verificable · no hay entorno',
        ]})


if __name__ == "__main__":
    unittest.main()
