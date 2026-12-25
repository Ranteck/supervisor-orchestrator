import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from test_estado import fixture_stamp

TESTS = Path(__file__).resolve().parent
ESTADO = TESTS.parent / "skills/supervisar/scripts/estado"
TELEGRAM = TESTS.parent / "skills/supervisar/scripts/telegram"


class AdversarioEstadoOriginTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name)
        subprocess.run(["git", "init", "-q", self.repo], check=True)
        subprocess.run(
            ["git", "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
             "commit", "--allow-empty", "-qm", "fixture"],
            cwd=self.repo, check=True,
        )
        for name in ("export", "closed", "legacy"):
            subprocess.run(
                ["git", "worktree", "add", "-qb", f"feat/{name}", self.repo / name],
                cwd=self.repo, check=True,
            )
        run_file = self.repo / ".git/supervisar/run"
        run_file.parent.mkdir()
        run_file.write_text("run_sup\n")
        self.env = dict(
            os.environ,
            PATH=f"{self.repo}:{os.environ['PATH']}",
            FIXTURE_REPO=str(self.repo),
            FIXTURE_LOG=str(self.repo / "calls"),
            ORCA_TERMINAL_HANDLE="term_other_env",
        )
        self.fixtures = self.repo / "fixtures/orca"
        shutil.copytree(TESTS / "orca", self.fixtures)
        shutil.copytree(TESTS / "pantallas", self.fixtures.parent / "pantallas")
        self.env["PATH"] = f"{self.fixtures}:{self.env['PATH']}"

    def set_supervisor_terminal(self, handle):
        (self.repo / ".git/supervisar/terminal").write_text(f"{handle}\n")

    def read_inbox(self):
        path = self.fixtures / "orchestration-inbox-run_sup.json"
        return path, json.loads(path.read_text())

    def set_question_body(self, payload, msg_id, body):
        for row in payload["result"]["messages"]:
            if row["id"] == msg_id:
                row["body"] = body
                return
        raise AssertionError(f"missing {msg_id}")

    def run_estado(self):
        output = subprocess.run(
            [sys.executable, ESTADO, "--json"],
            cwd=self.repo, env=self.env, capture_output=True, text=True,
        )
        self.assertEqual(output.returncode, 0, output.stderr)
        return json.loads(output.stdout)

    def test_same_label_multiple_origins_matches_first_shown_answer(self):
        cases = [
            ("tab_first", [
                dict(id="msg_a1", created_at="2026-01-02T12:20:01Z",
                     subject="decisión: msg_oldest", body="a) desde tab", from_handle="term_new"),
                dict(id="msg_a2", created_at="2026-01-02T12:20:02Z",
                     subject="Re: ¿Qué formato?", body="a) desde sup", from_handle="term_sup", thread_id="msg_oldest"),
            ], "a) desde tab", "tab"),
            ("supervisor_first", [
                dict(id="msg_a1", created_at="2026-01-02T12:20:01Z",
                     subject="Re: ¿Qué formato?", body="a) desde sup", from_handle="term_sup", thread_id="msg_oldest"),
                dict(id="msg_a2", created_at="2026-01-02T12:20:02Z",
                     subject="decisión: msg_oldest", body="a) desde tab", from_handle="term_new"),
            ], "a) desde sup", "supervisor"),
            ("other_first", [
                dict(id="msg_a1", created_at="2026-01-02T12:20:01Z",
                     subject="Re: ¿Qué formato?", body="a) desde otro", from_handle="term_panel", thread_id="msg_oldest"),
                dict(id="msg_a2", created_at="2026-01-02T12:20:02Z",
                     subject="decisión: msg_oldest", body="a) desde tab", from_handle="term_new"),
            ], "a) desde otro", "other"),
        ]
        for label, messages, expected_body, expected_origin in cases:
            with self.subTest(label=label):
                self.setUp()
                self.set_supervisor_terminal("term_sup")
                path, payload = self.read_inbox()
                self.set_question_body(payload, "msg_oldest", "opciones: a) sí · b) no")
                payload["result"]["messages"].extend(messages)
                path.write_text(json.dumps(payload))
                report = self.run_estado()
                self.assertEqual(report["closed_questions"]["msg_oldest"], {
                    "reason": "answered", "answers": [expected_body], "origin": expected_origin,
                    "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?",
                })

    def test_definitiva_origin_belongs_to_definitiva_author_not_prior_conflict(self):
        cases = [
            ("supervisor_definitiva", "term_sup", "supervisor"),
            ("other_definitiva", "term_panel", "other"),
        ]
        for name, handle, expected_origin in cases:
            with self.subTest(name=name):
                self.setUp()
                self.set_supervisor_terminal("term_sup")
                path, payload = self.read_inbox()
                self.set_question_body(payload, "msg_oldest", "opciones: a) sí · b) no")
                payload["result"]["messages"].extend([
                    dict(id="msg_t1", created_at="2026-01-02T12:20:01Z",
                         subject="decisión: msg_oldest", body="a) sí", from_handle="term_new"),
                    dict(id="msg_o1", created_at="2026-01-02T12:20:02Z",
                         subject="Re: ¿Qué formato?", body="b) no", from_handle="term_panel", thread_id="msg_oldest"),
                    dict(id="msg_d1", created_at="2026-01-02T12:20:03Z",
                         subject="Re: ¿Qué formato?", body="definitiva: a) sí", from_handle=handle, thread_id="msg_oldest"),
                ])
                path.write_text(json.dumps(payload))
                report = self.run_estado()
                self.assertEqual(report["closed_questions"]["msg_oldest"], {
                    "reason": "answered", "answers": ["a) sí"], "origin": expected_origin,
                    "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?",
                })

    def test_definitiva_origin_ignores_tab_decision_prefix(self):
        self.set_supervisor_terminal("term_sup")
        path, payload = self.read_inbox()
        self.set_question_body(payload, "msg_oldest", "opciones: a) sí · b) no")
        payload["result"]["messages"].extend([
            dict(id="msg_o1", created_at="2026-01-02T12:20:01Z",
                 subject="Re: ¿Qué formato?", body="a) sí", from_handle="term_sup", thread_id="msg_oldest"),
            dict(id="msg_t1", created_at="2026-01-02T12:20:02Z",
                 subject="decisión: msg_oldest", body="definitiva: b) no", from_handle="term_new"),
        ])
        path.write_text(json.dumps(payload))
        report = self.run_estado()
        self.assertIn("msg_oldest", {q["msg_id"] for q in report["conflicts"]})
        self.assertNotIn("msg_oldest", report["closed_questions"])

    def test_free_text_same_body_keeps_first_origin(self):
        self.set_supervisor_terminal("term_sup")
        path, payload = self.read_inbox()
        self.set_question_body(payload, "msg_oldest", "")
        payload["result"]["messages"].extend([
            dict(id="msg_t1", created_at="2026-01-02T12:20:01Z",
                 subject="decisión: msg_oldest", body="Dale, mandalo", from_handle="term_new"),
            dict(id="msg_o1", created_at="2026-01-02T12:20:02Z",
                 subject="Re: ¿Qué formato?", body="Dale, mandalo", from_handle="term_sup", thread_id="msg_oldest"),
        ])
        path.write_text(json.dumps(payload))
        report = self.run_estado()
        self.assertEqual(report["closed_questions"]["msg_oldest"], {
            "reason": "answered", "answers": ["Dale, mandalo"], "origin": "tab",
            "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?",
        })

    def test_anulada_with_single_answer_from_tab_and_supervisor_keeps_origin(self):
        for name, extra, expected in [
            ("anulada_tab", dict(id="msg_r", created_at="2026-01-02T12:20:02Z",
                                 subject="decisión: msg_oldest", body="a) sí", from_handle="term_new"),
             {"reason": "answered", "answers": ["a) sí"], "origin": "tab",
              "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?"}),
            ("anulada_supervisor", dict(id="msg_r", created_at="2026-01-02T12:20:02Z",
                                        subject="Re: ¿Qué formato?", body="a) sí", from_handle="term_sup", thread_id="msg_oldest"),
             {"reason": "answered", "answers": ["a) sí"], "origin": "supervisor",
              "terminal": "term_new", "created_at": fixture_stamp("12:02:00"), "question": "¿Qué formato?"}),
        ]:
            with self.subTest(name=name):
                self.setUp()
                self.set_supervisor_terminal("term_sup")
                path, payload = self.read_inbox()
                self.set_question_body(payload, "msg_oldest", "opciones: a) sí · b) no")
                payload["result"]["messages"].extend([
                    dict(id="msg_ann", created_at="2026-01-02T12:20:01Z",
                         subject="decisión: msg_oldest", body="anulada: ya no va", from_handle="term_new"),
                    extra,
                ])
                path.write_text(json.dumps(payload))
                report = self.run_estado()
                self.assertEqual(report["closed_questions"]["msg_oldest"], expected)

    def test_excluded_run_closed_with_zero_one_two_answers(self):
        # msg_closed_q belongs to a closed run in the standard fixture.
        meta = {"terminal": "term_closed", "created_at": fixture_stamp("12:09:00"), "question": "¿Se cierra?"}
        for name, extras, expected in [
            ("zero", [], {"reason": "closed", "answers": [], **meta}),
            ("one_tab", [dict(id="msg_x1", created_at="2026-01-02T12:20:01Z",
                              subject="decisión: msg_closed_q", body="a", from_handle="term_closed")],
             {"reason": "answered", "answers": ["a"], "origin": "tab", **meta}),
            ("one_supervisor", [dict(id="msg_x1", created_at="2026-01-02T12:20:01Z",
                                     subject="Re: Pregunta cerrada", body="a", from_handle="term_sup", thread_id="msg_closed_q")],
             {"reason": "answered", "answers": ["a"], "origin": "supervisor", **meta}),
            ("two_conflict", [
                dict(id="msg_x1", created_at="2026-01-02T12:20:01Z",
                     subject="decisión: msg_closed_q", body="a", from_handle="term_closed"),
                dict(id="msg_x2", created_at="2026-01-02T12:20:02Z",
                     subject="Re: Pregunta cerrada", body="b", from_handle="term_sup", thread_id="msg_closed_q"),
            ], {"reason": "answered", "answers": ["a", "b"], **meta}),
        ]:
            with self.subTest(name=name):
                self.setUp()
                self.set_supervisor_terminal("term_sup")
                path, payload = self.read_inbox()
                payload["result"]["messages"].extend(extras)
                path.write_text(json.dumps(payload))
                report = self.run_estado()
                self.assertEqual(report["closed_questions"]["msg_closed_q"], expected)

    def test_telegram_accepts_closed_questions_with_origin(self):
        import importlib.machinery
        import importlib.util
        loader = importlib.machinery.SourceFileLoader("tg_mod", str(TELEGRAM))
        spec = importlib.util.spec_from_loader("tg_mod", loader)
        tg = importlib.util.module_from_spec(spec)
        loader.exec_module(tg)

        payload = {
            "questions": [],
            "conflicts": [],
            "caidos": [],
            "closed_questions": {
                "msg_tab": {"reason": "answered", "answers": ["a) CSV"], "origin": "tab"},
                "msg_sup": {"reason": "answered", "answers": ["b) JSON"], "origin": "supervisor"},
                "msg_multi": {"reason": "answered", "answers": ["a", "b"]},
                "msg_closed": {"reason": "closed", "answers": []},
            },
        }
        orig_ejecutar = tg.ejecutar
        orig_estado = tg.ESTADO
        try:
            tg.ejecutar = lambda *args, **kwargs: json.dumps(payload)
            tg.ESTADO = Path("/bin/true")
            lectura = tg.leer_proyecto(str(self.repo), "demo", common=self.repo / ".git")
            self.assertEqual(lectura.closed_questions, {
                "msg_tab": "answered",
                "msg_sup": "answered",
                "msg_multi": "answered",
                "msg_closed": "closed",
            })
        finally:
            tg.ejecutar = orig_ejecutar
            tg.ESTADO = orig_estado


if __name__ == "__main__":
    unittest.main()
