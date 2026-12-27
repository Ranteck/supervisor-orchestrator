"""Adversario (6.4) de aviso-frenada: REQ-1, REQ-2 y REQ-11 en `estado`."""
import json
import runpy
import shutil
import unittest

import test_estado

TESTS = test_estado.TESTS
ESTADO = test_estado.ESTADO


class Base(unittest.TestCase):
    """Los ayudantes de EstadoTest sin volver a correr sus pruebas."""


for name in (
    "setUp",
    "estado",
    "local_fixtures",
    "_json_report",
    "waiting_fixtures",
    "shell_fixtures",
    "fallen",
):
    setattr(Base, name, test_estado.EstadoTest.__dict__[name])


def _export_alta():
    inbox = json.loads((TESTS / "orca/orchestration-inbox-run_sup.json").read_text())
    return next(row for row in inbox["result"]["messages"] if row["id"] == "msg_alta_11")


def _set_worktree_agents(fixtures, agents):
    path = fixtures / "worktree-ps.json"
    payload = json.loads(path.read_text())
    payload["result"]["worktrees"][0]["agents"] = agents
    path.write_text(json.dumps(payload))


def _copy_tasks(fixtures, new_run):
    shutil.copy(
        fixtures / "orchestration-task-list-run_export.json",
        fixtures / f"orchestration-task-list-{new_run}.json",
    )


class AdversarioAvisoFrenadaTest(Base):
    def test_shell_con_alta_mas_nueva_cerrada_no_esconde_caido_ni_dice_vivo(self):
        """REQ-11: un run más nuevo ya cerrado (otra rama) no puede tapar la shell muerta de run_export."""
        alta = _export_alta()
        newer = dict(
            alta,
            id="msg_alta_closed_run",
            created_at="2026-01-02T13:00:00Z",
            sequence=10_000,
            from_handle="term_second",
            body=alta["body"].replace("run_export", "run_second").replace("feat/export", "feat/other"),
            sender_pane_key="tab_second:leaf_second",
        )
        closure = dict(
            id="msg_cierre_second",
            created_at="2026-01-02T13:10:00Z",
            sequence=10_001,
            from_handle="term_second",
            to_handle="run:run_sup",
            subject="cierre: intent/export/intent.md",
            body="resultado: abandonado · ya no aplica",
            sender_pane_key="tab_second:leaf_second",
        )
        fixtures = self.shell_fixtures(mail=[newer, closure])
        _copy_tasks(fixtures, "run_second")

        report, _ = self._json_report()
        orq = next(o for o in report["orchestrators"] if o["run"] == "run_export")
        ses = next(s for s in report["sessions"] if s["run"] == "run_export")
        self.assertIn("run_export", [r["run"] for r in report["caidos"]])
        self.assertNotEqual(orq["status"], "vivo")
        self.assertFalse(ses["live"])

    def test_traspaso_con_pestana_vieja_en_shell_no_figura_vivo(self):
        """REQ-11: tras un traspaso, la pestaña vieja que quedó en shell no puede seguir viva ni con preguntas abiertas."""
        alta = _export_alta()
        newer = dict(
            alta,
            id="msg_alta_handoff",
            created_at="2026-01-02T13:00:00Z",
            sequence=10_000,
            from_handle="term_second",
            body=alta["body"].replace("run_export", "run_second"),
            sender_pane_key="tab_second:leaf_second",
        )
        fixtures = self.shell_fixtures(mail=[newer])
        _copy_tasks(fixtures, "run_second")
        path = fixtures / "terminal-list.json"
        payload = json.loads(path.read_text())
        payload["result"]["terminals"].append(dict(
            handle="term_second",
            worktreePath="$REPO/export",
            tabId="tab_second",
            leafId="leaf_second",
            ptyId="pty2",
            connected=True,
            verdict="live",
            agentIdentity="claude",
        ))
        path.write_text(json.dumps(payload))

        report, _ = self._json_report()
        orq = next(o for o in report["orchestrators"] if o["run"] == "run_export")
        ses = next(s for s in report["sessions"] if s["run"] == "run_export")
        stale_terminals = [
            q["terminal"] for q in report["questions"] + report["conflicts"] if q["run"] == "run_export"
        ]
        self.assertNotEqual(orq["status"], "vivo")
        self.assertFalse(ses["live"])
        self.assertNotIn("term_new", stale_terminals)

    def test_dos_runs_en_la_misma_pestana_en_shell_no_deja_al_viejo_vivo(self):
        """REQ-11: si run_second reemplazó a run_export en term_new y term_new quedó en shell, ambos no pueden contradecirse."""
        alta = _export_alta()
        newer = dict(
            alta,
            id="msg_alta_same_tab",
            created_at="2026-01-02T13:00:00Z",
            sequence=10_000,
            subject="alta: intent/other/intent.md",
            from_handle="term_new",
            body=alta["body"].replace("run_export", "run_second").replace("feat/export", "feat/other"),
            sender_pane_key="tab_alta:leaf_alta",
        )
        fixtures = self.shell_fixtures(mail=[newer])
        _copy_tasks(fixtures, "run_second")

        report, _ = self._json_report()
        self.assertIn("run_second", [r["run"] for r in report["caidos"]])
        orq_old = next(o for o in report["orchestrators"] if o["run"] == "run_export")
        ses_old = next(s for s in report["sessions"] if s["run"] == "run_export")
        self.assertNotEqual(orq_old["status"], "vivo")
        self.assertFalse(ses_old["live"])

    def test_fila_parcial_en_agents_sin_panekey_no_da_caido_en_falso(self):
        """REQ-11: una fila parcial de agents[] sin paneKey no prueba que la pestaña no tenga agente."""
        fixtures = self.shell_fixtures()
        _set_worktree_agents(fixtures, [{"terminalId": "term_new", "state": "working"}])
        self.assertEqual(self.fallen(), [])

    def test_fila_parcial_en_terminal_list_sin_connected_ni_verdict_no_da_caido_en_falso(self):
        """REQ-11: una fila parcial sin connected ni verdict no coincide con la shell medida."""
        self.shell_fixtures(row=dict(connected=None, verdict=None))
        self.assertEqual(self.fallen(), [])

    def test_restauracion_live_sin_agent_identity_aun_no_da_caido_en_falso(self):
        """REQ-11: una pestaña connected=True y verdict=live sin agentIdentity todavía (ej. tras reinicio) no es la shell medida."""
        self.shell_fixtures(row=dict(connected=True, verdict="live"))
        self.assertEqual(self.fallen(), [])

    def test_pregunta_de_pestana_despertada_en_shell_coincide_con_estado_completo(self):
        """REQ-11: --pregunta debe coincidir con el resumen completo cuando la pregunta salió tras despertar sin nueva alta."""
        woken_question = dict(
            id="msg_woken_q",
            created_at="2026-01-02T12:55:00Z",
            sequence=9_999,
            from_handle="term_woken",
            to_handle="run:run_sup",
            subject="pregunta: ¿Seguimos tras despertar?",
            body="opciones: a) Sí · b) No",
            sender_pane_key="tab_alta:leaf_alta",
        )
        self.shell_fixtures(handle="term_woken", mail=[woken_question])

        full, _ = self._json_report()
        single = json.loads(self.estado("--json", "--pregunta", "msg_woken_q").stdout)
        self.assertIn("msg_woken_q", full["closed_questions"])
        self.assertEqual(full["closed_questions"]["msg_woken_q"]["reason"], "missing_tab")
        self.assertEqual(
            [q["msg_id"] for q in single["questions"]],
            [q["msg_id"] for q in full["questions"] if q["msg_id"] == "msg_woken_q"],
        )

    def test_archivado_sin_cierre_con_shell_no_figura_vivo(self):
        """REQ-11: un run archivado sin cierre cuya pestaña quedó en shell no debe figurar vivo ni con sesión viva."""
        self.shell_fixtures()
        archived = self.repo / "intent/archivo/export"
        archived.mkdir(parents=True)
        (archived / "intent.md").write_text("# archived\n")

        report, _ = self._json_report()
        orq = next(o for o in report["orchestrators"] if o["run"] == "run_export")
        ses = next(s for s in report["sessions"] if s["run"] == "run_export")
        self.assertEqual(report["caidos"], [])
        self.assertNotEqual(orq["status"], "vivo")
        self.assertFalse(ses["live"])

    def test_command_request_rtk_bypass_sin_comando_no_dice_bypass(self):
        """REQ-1/REQ-2: `rtk bypass` sin comando detrás (o con salto de línea) no debe nombrar `bypass` como programa."""
        command_request = runpy.run_path(str(ESTADO))["command_request"]
        for cmd in ("rtk bypass", "rtk bypass\notherword"):
            with self.subTest(cmd=cmd):
                self.assertEqual(command_request(cmd), "correr un comando")


if __name__ == "__main__":
    unittest.main()
