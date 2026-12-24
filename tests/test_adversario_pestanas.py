"""Adversario (6.4) de la primera entrega de observabilidad-panel: qué espera cada pestaña y si le toca a Denis.

`--e2e <escenario>` deja en disco el repo de prueba que lee `supervisar-orca/test/adversario-pestanas.test.ts`.
"""
import importlib.machinery
import importlib.util
import json
import random
import sys
import tempfile
import unittest

import test_estado

ASK_PANE = "tab_alta:leaf_alta"


class Base(unittest.TestCase):
    """Los ayudantes de EstadoTest sin volver a correr sus pruebas."""


for name in ("QUIET", "DAY", "LISTS", "UNREAD", "SILENT", "setUp", "estado", "local_fixtures", "_json_report",
             "waiting_fixtures", "agent", "motive_task", "tab_fixtures", "export_row", "shown", "ask", "answer"):
    setattr(Base, name, test_estado.EstadoTest.__dict__[name])


class AdversarioPestanasTest(Base):
    def test_req3_pregunta_con_decision_no_queda_como_respuesta_sin_leer(self):
        """REQ-2/REQ-3; plan, «waiting» 1: «no cuentan las `decisión:`»."""
        decided = dict(id="msg_decided_two", created_at="2026-01-02T12:45:00Z", subject="decisión: msg_two",
                       body="a) sí", from_handle="term_new")
        self.tab_fixtures("cerrada", messages=[self.ask(), self.answer("a", 0), decided])
        self.assertNotIn("te_toca", self.shown("cerrada"))

    def test_req2_pregunta_hecha_tras_despertar_no_desaparece_al_cerrar(self):
        """REQ-2: despertar cambia el handle, no el pane; la pregunta sigue sin contestar al cerrar."""
        woken = dict(self.ask(), from_handle="term_woken", sender_pane_key=ASK_PANE)
        self.tab_fixtures("cerrada", messages=[woken])
        self.assertEqual(self.shown("cerrada"), {
            "waiting": "Espera tu respuesta: ¿Dos?", "te_toca": True, "waiting_msg": "msg_two"})

    def test_req5_suspendida_despierta_no_muestra_un_motivo_viejo(self):
        """REQ-5; plan, «waiting» 3b: el último motivo vale solo cerrada, o dormida."""
        for label, agents in (("trabajando", [self.agent("working")]), ("sin dato del agente", [])):
            with self.subTest(label):
                self.tab_fixtures("despertada", tasks=[self.motive_task()], agents=agents)
                self.assertEqual(self.shown("despertada"), {"waiting": self.SILENT})

    def test_req2_solo_cuenta_como_respuesta_un_re_con_texto(self):
        """REQ-2: ni una `decisión:` sin leer (la manda el orquestador) ni un `Re:` vacío le tocan a Denis."""
        decided = dict(id="msg_decided_two", created_at="2026-01-02T12:45:00Z", subject="decisión: msg_two",
                       body="a) sí", from_handle="term_new", read=0)
        open_one = {"waiting": "Espera tu respuesta: ¿Dos?", "te_toca": True, "waiting_msg": "msg_two"}
        for label, message, expected in (("decisión sin leer", decided, {"waiting": self.SILENT}),
                                         ("respuesta vacía", self.answer("  \n ", 0), open_one)):
            with self.subTest(label):
                self.tab_fixtures("cerrada", messages=[self.ask(), message])
                self.assertEqual(self.shown("cerrada"), expected)

    def test_req5_alta_sin_pane_no_confunde_a_un_worker_con_el_orquestador(self):
        """REQ-5: con un alta sin `sender_pane_key`, un mensaje sin pane de un worker no anula el motivo."""
        worker = dict(id="msg_later", created_at="2026-01-02T13:30:00Z", subject="worker_done", body="",
                      from_handle="term_worker")
        self.tab_fixtures("cerrada", tasks=[self.motive_task()], messages=[worker])
        inbox = self.repo / "fixtures/orca/orchestration-inbox-run_sup.json"
        payload = json.loads(inbox.read_text())
        for message in payload["result"]["messages"]:
            message.pop("sender_pane_key", None)
        inbox.write_text(json.dumps(payload))
        self.assertEqual(self.shown("cerrada")["waiting"], "Espera la revisión")

    def test_req5_el_alta_de_otro_run_no_anula_el_motivo(self):
        """REQ-5: el orquestador son los handles de las altas de este run, no de las de otros."""
        other = dict(id="msg_later", created_at="2026-01-02T13:30:00Z", subject="nota", body="",
                     from_handle="term_legacy")
        self.tab_fixtures("cerrada", tasks=[self.motive_task()], messages=[other])
        self.assertEqual(self.shown("cerrada")["waiting"], "Espera la revisión")

    def test_req5_abierta_sin_hora_de_quietud_no_usa_el_motivo_viejo(self):
        """REQ-5; plan, «waiting» 3: el último motivo vale solo cerrada o dormida."""
        timeless = dict(paneKey=ASK_PANE, state="done", mainAgent=dict(state="done"))
        self.tab_fixtures("abierta", tasks=[self.motive_task()], agents=[timeless])
        self.assertEqual(self.shown("abierta"), {"waiting": self.SILENT})

    def test_textos_raros_quedan_en_una_linea_acotada(self):
        """REQ-1/REQ-8: preguntas y motivos con saltos, largos, backticks, « · » y Unicode (semilla fija)."""
        loader = importlib.machinery.SourceFileLoader("estado_adversario", str(test_estado.ESTADO))
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(module)
        atoms = ["a", "ñ", "é", "́", "🧪", "‮", "`", " · ", " ", "\n", "\r\n", "\u2028", "\t", "|",
                 "(reemplaza a msg_x)", " — reemplaza a msg_y", "Te toca", "## En espera", "x" * 90]
        generator = random.Random(20261224)
        for case in range(1500):
            text = "".join(generator.choice(atoms) for _ in range(generator.randrange(1, 14)))
            report = dict(questions=[dict(msg_id="msg_q", run="run_x", question=text)], conflicts=[])
            marks = {}
            asked = module.waiting_text("run_x", report, [], None, {"msg_q": 0}, marks=marks)
            motive = module.waiting_text("run_x", dict(questions=[], conflicts=[]), [], None, {},
                                         stale=(text, "2026-01-02T13:00:00Z"))
            for shown, prefix in ((asked, "Espera tu respuesta: "), (motive, "Espera ")):
                self.assertEqual(shown.splitlines(), [shown], (case, text))
                self.assertLessEqual(len(shown), len(prefix) + module.WAIT_TEXT_CHARS, (case, text))
            self.assertTrue(marks["te_toca"], (case, text))


LONG_ASK = ("Corré en tu PC el paso que falta para publicar la versión nueva del panel de prueba, "
            "que no puedo correr desde acá porque necesita tu sesión, y contestá cuando termine. "
            "Antes fijate que no haya otra corrida en marcha. El comando es: make verificar-despliegue-demo")


def e2e_fixture(scenario):
    """Arma el repo y el orca falso de un escenario y los deja en disco para el test de TypeScript."""
    keep = tempfile.mkdtemp(prefix="adversario-e2e-")

    class Kept:
        def __init__(self):
            self.name = keep

        def cleanup(self):
            pass

    tempfile.TemporaryDirectory = Kept
    test = AdversarioPestanasTest("test_textos_raros_quedan_en_una_linea_acotada")
    test.setUp()
    state, kwargs = {
        "motivo": ("cerrada", dict(tasks=[test.motive_task()])),
        "sin_leer": ("dormida", dict(messages=[test.ask(), test.answer("a", 0)])),
        "pedido_largo": ("cerrada", dict(messages=[test.ask(text=LONG_ASK)])),
    }[scenario]
    test.tab_fixtures(state, **kwargs)
    names = ("HOME", "PATH", "FIXTURE_REPO", "FIXTURE_LOG")
    print(json.dumps(dict(repo=str(test.repo), env={name: test.env[name] for name in names})))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--e2e"]:
        e2e_fixture(sys.argv[2])
    else:
        unittest.main()
