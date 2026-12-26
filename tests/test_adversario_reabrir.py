"""Adversarial checks for equal-second messages in old and mixed inboxes."""
import json
import unittest

import test_estado as fixtures


class ReabrirOrderTest(unittest.TestCase):
    setUp = fixtures.EstadoTest.setUp
    estado = fixtures.EstadoTest.estado
    local_fixtures = fixtures.EstadoTest.local_fixtures

    def test_mixed_sequence_keeps_legacy_id_fallback_and_explicit_order(self):
        inbox = self.local_fixtures() / "orchestration-inbox-run_sup.json"
        payload = json.loads(inbox.read_text())
        for msg_id, sequence in [("msg_z_seq", 1), ("msg_b_legacy", None),
                                 ("msg_a_seq", 2), ("msg_a_legacy", None)]:
            row = dict(id=msg_id, created_at="2026-01-02T12:20:00Z",
                       subject=f"pregunta: {msg_id}", body="", from_handle="term_new")
            if sequence is not None:
                row["sequence"] = sequence
            payload["result"]["messages"].append(row)
        inbox.write_text(json.dumps(payload))
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertEqual([row["msg_id"] for row in json.loads(output.stdout)["questions"][-4:]],
                         ["msg_a_legacy", "msg_b_legacy", "msg_z_seq", "msg_a_seq"])

    def test_same_second_legacy_answers_keep_id_fallback(self):
        inbox = self.local_fixtures() / "orchestration-inbox-run_sup.json"
        payload = json.loads(inbox.read_text())
        payload["result"]["messages"].extend([
            dict(id="msg_z_second", created_at="2026-01-02T12:20:00Z",
                 subject="decisión: msg_oldest", body="a) CSV confirmado", from_handle="term_new"),
            dict(id="msg_a_first", created_at="2026-01-02T12:20:00Z",
                 subject="Re: ¿Qué formato?", body="a) CSV", from_handle="term_new", thread_id="msg_oldest"),
        ])
        inbox.write_text(json.dumps(payload))
        output = self.estado("--json")
        self.assertEqual(output.returncode, 0, output.stderr)
        self.assertEqual(json.loads(output.stdout)["closed_questions"]["msg_oldest"],
                         {"reason": "answered", "answers": ["a) CSV"], "origin": "other",
                          "terminal": "term_new", "created_at": fixtures.fixture_stamp("12:02:00"), "question": "¿Qué formato?"})


if __name__ == "__main__":
    unittest.main()
