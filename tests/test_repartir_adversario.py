"""Casos adversarios de reparto por margen, con el CLI y el Orca falso de test_repartir."""
import json

import test_repartir as base


ASTRA = ("--modelo", "gpt-6.3-astra", "--esfuerzo", "max", "--fijado-por", "denis")


class RepartirAdversarioTests(base.Base):
    add_line = base.ReservaIntegridadTests.add_line
    codex_reading = base.ReservaIntegridadTests.codex_reading

    def free(self):
        result = self.run_cli("cuotas", "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        windows = json.loads(result.stdout)["bolsas"]["codex"]["ventanas"]
        return windows["5h"]["libre"], windows["semana"]["libre"]

    def test_partial_reading_is_not_confirmed_quota(self):
        # REQ-3, REQ-12: sin la ventana corta solo Gemini confirma las dos ventanas.
        self.full(codex=self.codex_reading(omit_5h=True), gemini=(40, 20))
        self.assertEqual(self.bags(self.choose("adversario")), ["gemini"])

    def test_worker_at_reading_time_still_counts(self):
        reading = base.lectura(76, 12)
        self.quota(codex=reading)
        self.add_line(evento="reserva", id="r", hora=reading["buena"]["hora"], bolsa="codex", nivel="medio")
        self.assertEqual(self.free(), (59, 9))

    def test_other_account_cannot_start_pair(self):
        self.quota(codex=(11, 1))
        self.add_line(evento="reserva", id="c", clase="cruzada_1", run="run_1",
                      bolsa="claude-personal", nivel="tope")
        self.assertEqual(self.choose("arquitectura", *ASTRA, rc=3)["codigo"], "pregunta")

    def test_second_from_other_run_does_not_complete_pair(self):
        self.quota(codex=(45, 7))
        self.add_line(evento="reserva", id="a", clase="cruzada_1", run="run_1", bolsa="codex", nivel="tope")
        self.add_line(evento="reserva", id="b", clase="cruzada_2", run="run_2",
                      bolsa="codex", nivel="tope", hora=base.iso(minutes=-5))
        self.assertEqual(self.choose("arquitectura", *ASTRA)["elecciones"][0]["clase"], "cruzada_2")

    def test_retry_does_not_leave_an_extra_first_part(self):
        for rid, retry in (("a", None), ("b", "ctx_a")):
            self.add_line(evento="reserva", id=rid, clase="cruzada_1", run="run_1",
                          bolsa="codex", nivel="tope", retry_of=retry, hora=base.iso(minutes=-5))
            self.add_line(evento="despacho", despacho="ctx_" + rid, reserva=rid, clase="cruzada_1")
        self.add_line(evento="reserva", id="c", clase="cruzada_2", run="run_1",
                      bolsa="codex", nivel="tope", hora=base.iso(minutes=-5))
        self.quota(codex=(11, 1))
        self.assertEqual(self.choose("arquitectura", *ASTRA, rc=3)["codigo"], "pregunta")

    def test_council_prefers_confirmed_member_over_unknown(self):
        self.full(codex=90, gemini=base.lectura(90, age=60))
        self.assertEqual(self.bags(self.choose("concilio")), ["codex", "agy-claude-gpt"])
