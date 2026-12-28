import importlib.machinery
import importlib.util
import json
from pathlib import Path
import sys
import unittest

TESTS = Path(__file__).resolve().parent
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

import test_estado  # noqa: E402

ESTADO = test_estado.ESTADO
def _et():
    return test_estado.EstadoTest


def _cargar_estado(nombre="estado_visto_adv_mod"):
    loader = importlib.machinery.SourceFileLoader(nombre, str(ESTADO))
    spec = importlib.util.spec_from_loader(nombre, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class EstadoVistoAdversarioTest(unittest.TestCase):
    def setUp(self):
        _et().setUp(self)

    def estado(self, *a, **kw): return _et().estado(self, *a, **kw)
    def local_fixtures(self, *a, **kw): return _et().local_fixtures(self, *a, **kw)
    def _json_report(self, *a, **kw): return _et()._json_report(self, *a, **kw)

    def _base_payload(self):
        fixtures = self.local_fixtures()
        inbox = fixtures / "orchestration-inbox-run_sup.json"
        return inbox, json.loads(inbox.read_text(encoding="utf-8"))

    @staticmethod
    def _visto_msg(msg_id="msg_visto_adv", from_handle="term_inexistente", body=None):
        if body is None:
            body = (
                "opciones: a) Visto · "
                "contexto: Aviso de la guardia. No hay nada que decidir. · "
                "resumen: Es un aviso de la guardia; elegir a) Visto lo cierra."
            )
        return dict(
            id=msg_id,
            created_at="2026-01-02T12:25:00Z",
            subject="pregunta: alpha: orquestador caído",
            body=body,
            from_handle=from_handle,
        )

    # --- Falla reproducible ---

    # --- Comportamiento de a) Visto en estado y contrato de fuentes.ts ---

    def test_visto_en_conflicto_sale_en_conflicts_y_es_compatible_con_fuentes(self):
        estado_mod = _cargar_estado()
        inbox, payload = self._base_payload()
        payload["result"]["messages"].extend([
            self._visto_msg(),
            dict(
                id="msg_r1", created_at="2026-01-02T12:26:00Z",
                subject="Re: alpha: orquestador caído", body="a) Visto",
                from_handle="term_sup", thread_id="msg_visto_adv",
            ),
            dict(
                id="msg_d2", created_at="2026-01-02T12:27:00Z",
                subject="decisión: msg_visto_adv", body="revisar más tarde",
                from_handle="term_panel",
            ),
        ])
        inbox.write_text(json.dumps(payload), encoding="utf-8")

        report, _ = self._json_report()
        conflict = next((c for c in report["conflicts"] if c["msg_id"] == "msg_visto_adv"), None)
        self.assertIsNotNone(conflict)
        self.assertIsNone(conflict["terminal"])
        self.assertIsNone(conflict["run"])
        self.assertEqual(conflict["options"], ["a) Visto"])
        # Replica exactamente with_labels() de supervisar-orca/src/fuentes.ts.
        labels = [estado_mod.answer_label(a["text"], conflict["options"]) for a in conflict["answers"]]
        self.assertEqual(sorted(labels, key=lambda x: "" if x is None else x), [None, "a"])

        single = json.loads(self.estado("--json", "--pregunta", "msg_visto_adv").stdout)
        self.assertEqual([c["msg_id"] for c in single["conflicts"]], ["msg_visto_adv"])
        self.assertNotIn("msg_visto_adv", single["closed_questions"])

    def test_visto_con_respuesta_libre_queda_abierta_sin_run_ni_terminal(self):
        inbox, payload = self._base_payload()
        payload["result"]["messages"].extend([
            self._visto_msg(),
            dict(
                id="msg_libre", created_at="2026-01-02T12:26:00Z",
                subject="Re: alpha: orquestador caído", body="lo veo en un rato",
                from_handle="term_sup", thread_id="msg_visto_adv",
            ),
        ])
        inbox.write_text(json.dumps(payload), encoding="utf-8")

        report, _ = self._json_report()
        q = next((row for row in report["questions"] if row["msg_id"] == "msg_visto_adv"), None)
        self.assertIsNotNone(q)
        self.assertEqual(q["free_text"], "lo veo en un rato")
        self.assertIsNone(q["run"])
        self.assertIsNone(q["terminal"])
        self.assertNotIn("number", q)
        self.assertNotIn("msg_visto_adv", report["closed_questions"])

        single = json.loads(self.estado("--json", "--pregunta", "msg_visto_adv").stdout)
        self.assertEqual([row["msg_id"] for row in single["questions"]], ["msg_visto_adv"])
        self.assertEqual(single["questions"][0]["free_text"], "lo veo en un rato")

    def test_visto_contestada_con_pregunta_expone_closed_question_para_fuentes(self):
        inbox, payload = self._base_payload()
        payload["result"]["messages"].extend([
            self._visto_msg(),
            dict(
                id="msg_r_ok", created_at="2026-01-02T12:26:00Z",
                subject="Re: alpha: orquestador caído", body="a) Visto",
                from_handle="term_sup", thread_id="msg_visto_adv",
            ),
        ])
        inbox.write_text(json.dumps(payload), encoding="utf-8")

        single = json.loads(self.estado("--json", "--pregunta", "msg_visto_adv").stdout)
        self.assertEqual(single["questions"], [])
        detail = single["closed_questions"]["msg_visto_adv"]
        self.assertEqual(detail["reason"], "answered")
        self.assertEqual(detail["answers"], ["a) Visto"])
        # Contrato parseClosedQuestion() de fuentes.ts: con 1 respuesta requiere origin válido.
        self.assertIn(detail["origin"], ("supervisor", "tab", "other"))

    def test_visto_reemplazada_por_otra_con_pregunta_expone_replaced_sin_origin(self):
        inbox, payload = self._base_payload()
        payload["result"]["messages"].extend([
            self._visto_msg(),
            dict(
                id="msg_rep", created_at="2026-01-02T12:26:00Z",
                subject="pregunta: Nueva reemplaza a msg_visto_adv",
                body="opciones: a) Visto",
                from_handle="term_inexistente",
            ),
        ])
        inbox.write_text(json.dumps(payload), encoding="utf-8")

        single = json.loads(self.estado("--json", "--pregunta", "msg_visto_adv").stdout)
        detail = single["closed_questions"]["msg_visto_adv"]
        self.assertEqual(detail["reason"], "replaced")
        self.assertEqual(detail["answers"], [])
        self.assertNotIn("origin", detail)

    def test_visto_en_proyecto_sin_pestanas_vivas_ni_altas_queda_abierta(self):
        inbox, payload = self._base_payload()
        payload["result"]["messages"] = [self._visto_msg()]
        inbox.write_text(json.dumps(payload), encoding="utf-8")

        report, _ = self._json_report()
        self.assertEqual([q["msg_id"] for q in report["questions"]], ["msg_visto_adv"])
        self.assertIsNone(report["questions"][0]["terminal"])
        self.assertIsNone(report["questions"][0]["run"])
        self.assertEqual(report["closed_questions"], {})


if __name__ == "__main__":
    unittest.main()
