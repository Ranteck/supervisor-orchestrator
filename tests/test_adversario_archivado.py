"""Pruebas adversarias para `estado` con intents archivados (commit 2de473f8)."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


sys.dont_write_bytecode = True
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

TESTS = Path(__file__).resolve().parent
ESTADO = TESTS.parent / "skills/supervisar/scripts/estado"


class AdversarioArchivadoTest(unittest.TestCase):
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
        self.home = self.repo / "fixture-home"
        self.home.mkdir()
        self.fixtures = self.repo / "fixtures/orca"
        shutil.copytree(TESTS / "orca", self.fixtures)
        shutil.copytree(TESTS / "pantallas", self.fixtures.parent / "pantallas")
        self.log = self.repo / "calls"
        self.env = dict(
            os.environ,
            HOME=str(self.home),
            PATH=f"{self.fixtures}:{os.environ['PATH']}",
            FIXTURE_REPO=str(self.repo),
            FIXTURE_LOG=str(self.log),
            ORCA_TERMINAL_HANDLE="term_sup",
        )
        archived = self.repo / "intent/archivo/export"
        archived.mkdir(parents=True)
        (archived / "intent.md").write_text("Estado: aceptado\n")

    def edit_fixture(self, name, change):
        path = self.fixtures / name
        payload = json.loads(path.read_text())
        change(payload["result"])
        path.write_text(json.dumps(payload))

    def read_estado(self, *args):
        res = subprocess.run(
            [sys.executable, str(ESTADO), "--json", *args],
            cwd=self.repo, env=self.env, capture_output=True, text=True,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)

    def test_archivado_reemplazado_por_otro_run_en_el_mismo_pane_oculta_la_pregunta(self):
        # run_export (cerró term_old) es reemplazado por run_export_2 en el mismo pane tab_e:leaf_e.
        self.edit_fixture("orchestration-inbox-run_sup.json", lambda r: (
            next(m for m in r["messages"] if m["id"] == "msg_alta_11").update(sender_pane_key="tab_e:leaf_e"),
            r["messages"].append(dict(
                id="msg_alta_new_run", created_at="2026-01-02T12:20:00Z",
                subject="alta: intent/export/intent.md",
                body="proyecto: $REPO/export · rama: feat/export · run: run_export_2",
                from_handle="term_run2", sender_pane_key="tab_e:leaf_e", thread_id=None,
            )),
        ))
        self.edit_fixture("terminal-list.json", lambda r: r["terminals"][0].update(
            handle="term_run2", tabId="tab_e", leafId="leaf_e", ptyId="pty_2",
            connected=True, verdict="live",
        ))
        (self.fixtures / "orchestration-task-list-run_export_2.json").write_text(
            json.dumps({"id": "f", "ok": True, "result": {"tasks": []}})
        )

        report = self.read_estado()
        self.assertNotIn("msg_oldest", [q["msg_id"] for q in report["questions"]])
        self.assertNotIn("msg_conflict", [c["msg_id"] for c in report["conflicts"]])
        self.assertIn(report["closed_questions"]["msg_oldest"]["reason"], {"superseded", "archived"})

    def test_archivado_con_worktree_borrado_y_pestana_sin_agente_oculta_la_pregunta(self):
        # Tras limpiar el worktree export, la pestaña quedó como shell sin agente en la carpeta principal.
        subprocess.run(["git", "worktree", "remove", "--force", str(self.repo / "export")], cwd=self.repo, check=True)
        self.edit_fixture("terminal-list.json", lambda r: (
            r["terminals"][0].update(
                worktreePath="$REPO", tabId="tab_a", leafId="leaf_a", ptyId="pty_a",
                connected=True, verdict="live",
            ),
            r["terminals"][1].update(agentIdentity="claude"),
        ))
        # `orca worktree ps` también lista la carpeta principal.
        self.edit_fixture("worktree-ps.json", lambda r: (
            r["worktrees"].append(dict(path="$REPO", displayName="main", liveTerminalCount=1, isMainWorktree=True)),
            [wt.update(agents=[]) for wt in r["worktrees"]],
        ))

        report = self.read_estado()
        self.assertNotIn("msg_oldest", [q["msg_id"] for q in report["questions"]])
        self.assertNotIn("msg_conflict", [c["msg_id"] for c in report["conflicts"]])
        self.assertEqual(report["closed_questions"]["msg_oldest"]["reason"], "archived")

    def test_archivado_con_pestana_sin_agente_en_otro_worktree_oculta_la_pregunta(self):
        # La pestaña del alta está en legacy como shell sin agente (reports_identity=True y agents=[]).
        self.edit_fixture("terminal-list.json", lambda r: (
            r["terminals"][0].update(
                worktreePath="$REPO/legacy", tabId="tab_a", leafId="leaf_a", ptyId="pty_a",
                connected=True, verdict="live",
            ),
            r["terminals"][1].update(agentIdentity="claude"),
        ))
        self.edit_fixture("worktree-ps.json", lambda r: [wt.update(agents=[]) for wt in r["worktrees"]])

        report = self.read_estado()
        self.assertNotIn("msg_oldest", [q["msg_id"] for q in report["questions"]])
        self.assertNotIn("msg_conflict", [c["msg_id"] for c in report["conflicts"]])
        self.assertEqual(report["closed_questions"]["msg_oldest"]["reason"], "archived")

    def test_archivado_con_alta_de_otro_intent_desde_la_misma_pestana_oculta_la_pregunta(self):
        # La pestaña de run_export pasa a otro intent en el mismo pane tab_e:leaf_e.
        self.edit_fixture("orchestration-inbox-run_sup.json", lambda r: (
            next(m for m in r["messages"] if m["id"] == "msg_alta_11").update(sender_pane_key="tab_e:leaf_e"),
            r["messages"].append(dict(
                id="msg_alta_new_run", created_at="2026-01-02T12:20:00Z",
                subject="alta: intent/other/intent.md",
                body="proyecto: $REPO/export · rama: feat/export · run: run_export_2",
                from_handle="term_run2", sender_pane_key="tab_e:leaf_e", thread_id=None,
            )),
        ))
        self.edit_fixture("terminal-list.json", lambda r: r["terminals"][0].update(
            handle="term_run2", tabId="tab_e", leafId="leaf_e", ptyId="pty_2",
            connected=True, verdict="live",
        ))
        (self.fixtures / "orchestration-task-list-run_export_2.json").write_text(
            json.dumps({"id": "f", "ok": True, "result": {"tasks": []}})
        )

        report = self.read_estado()
        self.assertNotIn("msg_oldest", [q["msg_id"] for q in report["questions"]])
        self.assertNotIn("msg_conflict", [c["msg_id"] for c in report["conflicts"]])
        self.assertIn(report["closed_questions"]["msg_oldest"]["reason"], {"superseded", "archived"})

    def registrar_traspaso_de_otro_run(self, *extra):
        # run_export_2 da el alta desde la pestaña de run_export (term_new) y después se traspasa a term_run2.
        altas = [("msg_alta_b", "12:20", "other", "run_export_2", "term_new"),
                 ("msg_alta_b2", "12:30", "other", "run_export_2", "term_run2"), *extra]
        self.edit_fixture("orchestration-inbox-run_sup.json", lambda r: r["messages"].extend(
            dict(id=msg_id, created_at=f"2026-01-02T{at}:00Z", subject=f"alta: intent/{intent}/intent.md",
                 body=f"proyecto: $REPO/export · rama: feat/export · run: {run}",
                 from_handle=handle, thread_id=None)
            for msg_id, at, intent, run, handle in altas
        ))
        self.edit_fixture("terminal-list.json", lambda r: r["terminals"].append(
            dict(handle="term_run2", worktreePath="$REPO/export")))
        (self.fixtures / "orchestration-task-list-run_export_2.json").write_text(
            json.dumps({"id": "f", "ok": True, "result": {"tasks": []}})
        )

    def test_archivado_oculta_la_pregunta_si_otro_run_paso_por_su_pestana_antes_de_traspasarse(self):
        self.registrar_traspaso_de_otro_run()

        for args in ((), ("--pregunta", "msg_oldest")):
            with self.subTest(args=args):
                report = self.read_estado(*args)
                self.assertNotIn("msg_oldest", [q["msg_id"] for q in report["questions"]])
                self.assertEqual(report["closed_questions"]["msg_oldest"]["reason"], "archived")

    def test_archivado_muestra_la_pregunta_si_volvio_a_dar_el_alta_desde_su_pestana(self):
        self.registrar_traspaso_de_otro_run(("msg_alta_a2", "12:40", "export", "run_export", "term_new"))

        for args in ((), ("--pregunta", "msg_oldest")):
            with self.subTest(args=args):
                self.assertIn("msg_oldest", [q["msg_id"] for q in self.read_estado(*args)["questions"]])

    def test_archivado_toma_un_pane_que_no_es_texto_como_sin_pane(self):
        self.registrar_traspaso_de_otro_run()
        self.edit_fixture("orchestration-inbox-run_sup.json", lambda r: [
            m.update(sender_pane_key=["tab_e:leaf_e"]) for m in r["messages"]
            if m["id"] in ("msg_alta_b", "msg_alta_b2")])

        for args in ((), ("--pregunta", "msg_oldest")):
            with self.subTest(args=args):
                report = self.read_estado(*args)
                self.assertNotIn("msg_oldest", [q["msg_id"] for q in report["questions"]])
                self.assertEqual(report["closed_questions"]["msg_oldest"]["reason"], "archived")

    def test_archivado_muestra_la_pregunta_si_volvio_con_el_alta_a_otro_supervisor(self):
        self.registrar_traspaso_de_otro_run()
        (self.fixtures / "orchestration-inbox-run_other.json").write_text(json.dumps(
            {"id": "f", "ok": True, "result": {"messages": [dict(
                id="msg_alta_a2", created_at="2026-01-02T12:40:00Z", subject="alta: intent/export/intent.md",
                body="proyecto: $REPO/export · rama: feat/export · run: run_export",
                from_handle="term_new", thread_id=None,
            )]}}
        ))

        for args in ((), ("--pregunta", "msg_oldest")):
            with self.subTest(args=args):
                self.assertIn("msg_oldest", [q["msg_id"] for q in self.read_estado(*args)["questions"]])


if __name__ == "__main__":
    unittest.main()
