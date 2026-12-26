"""Prueba adversaria: `responder` entrega al run cuando la pestaña que preguntó ya no existe."""

import importlib.machinery
import importlib.util
import json
import subprocess
import unittest

import test_responder as base

PERDIDA = "La pestaña que preguntó ya no existe. Pedile al supervisor que retome ese trabajo y repita la pregunta."


def _cargar_freno():
    loader = importlib.machinery.SourceFileLoader("freno_adv", str(base.SCRIPTS_DIR / "freno"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("freno_adv", loader))
    loader.exec_module(module)
    return module


class DesvioAdversarioTests(unittest.TestCase):
    # Se toman prestados los ayudantes sin heredar, para no correr otra vez los tests de ResponderTests.
    setUp = base.ResponderTests.setUp
    _git = base.ResponderTests._git
    _set_reply_payload = base.ResponderTests._set_reply_payload
    _run = base.ResponderTests._run
    _orca_calls = base.ResponderTests._orca_calls
    _stderr_events = base.ResponderTests._stderr_events
    _preparar_tanda_env = base.ResponderTests._preparar_tanda_env
    _preparar_pestania_cerrada = base.ResponderTests._preparar_pestania_cerrada
    _pregunta_de_la_cerrada = base.ResponderTests._pregunta_de_la_cerrada
    _sends = base.ResponderTests._sends

    def _responder(self, env, body="a", canal="supervisor"):
        return self._run("--id", "msg_q", "--canal", canal, "--proyecto", str(self.repo),
                         f"--body={body}", env=env)

    def _alta(self, msg_id, run, rama="feat/demo", handle="term_otro"):
        return dict(id=msg_id, created_at="2026-01-02T12:05:00Z", subject="alta: intent/export/intent.md",
                    body=f"proyecto: {self.worktree} · rama: {rama} · run: {run}", from_handle=handle)

    def _al_fallar_el_reply(self, *messages):
        """Los mensajes llegan al buzón del supervisor entre el `reply` fallido y la lectura de estado."""
        inbox = str(self.base / "fixtures_orca/orchestration-inbox-run_sup.json")
        head = 'if command == "orchestration reply":\n'
        extra = (f"    data = json.loads(Path({inbox!r}).read_text())\n"
                 f"    data['result']['messages'] += json.loads({json.dumps(json.dumps(messages))})\n"
                 f"    Path({inbox!r}).write_text(json.dumps(data))\n")
        script = self.orca.read_text(encoding="utf-8")
        self.assertIn(head, script)
        self.orca.write_text(script.replace(head, head + extra, 1), encoding="utf-8")

    # --- Falla: el mensaje de pestaña inexistente sale también para preguntas ya cerradas ---

    def test_pregunta_ya_cerrada_no_pide_repetirla(self):
        casos = {
            "respondida": dict(id="msg_r", created_at="2026-01-02T12:03:00Z", subject="Re: pregunta: ¿Formato?",
                               body="a", from_handle="term_sup", thread_id="msg_q"),
            "anulada": dict(id="msg_d", created_at="2026-01-02T12:03:00Z", subject="decisión: msg_q",
                            body="anulada: ya no hace falta", from_handle="term_new"),
            "reemplazada": dict(id="msg_q2", created_at="2026-01-02T12:03:00Z",
                                subject="pregunta: ¿Qué formato? · reemplaza a msg_q",
                                body="opciones: a) CSV · b) JSON", from_handle="term_new"),
        }
        for nombre, mensaje in casos.items():
            with self.subTest(caso=nombre):
                env = self._preparar_pestania_cerrada(self._pregunta_de_la_cerrada(), mensaje)
                res = self._responder(env)
                self.assertEqual(res.returncode, 1, res.stderr)
                self.assertNotEqual(self._stderr_events(res)[-1]["detail"], PERDIDA)

    # --- Lo que resistió ---

    def test_lo_que_cambia_entre_el_reply_y_el_send_no_se_envia(self):
        casos = {
            "ya respondida": [dict(id="msg_r", created_at="2026-01-02T12:04:00Z", subject="decisión: msg_q",
                                   body="b", from_handle="term_new")],
            "anulada": [dict(id="msg_d", created_at="2026-01-02T12:04:00Z", subject="decisión: msg_q",
                             body="anulada: cambió el plan", from_handle="term_new")],
            "otro run toma la rama": [self._alta("msg_alta_b", "run_nuevo")],
        }
        for nombre, mensajes in casos.items():
            with self.subTest(caso=nombre):
                # Sin la alta sucesora del mismo run, para que la del run nuevo lo reemplace.
                env = self._preparar_pestania_cerrada(
                    self._pregunta_de_la_cerrada(), sucesora=nombre != "otro run toma la rama")
                self._al_fallar_el_reply(*mensajes)
                before = len(self._sends())
                res = self._responder(env)
                self.assertEqual(res.returncode, 1, res.stderr)
                self.assertEqual(len(self._sends()), before)

    def test_dos_runs_del_mismo_intent_entrega_al_de_quien_pregunto(self):
        env = self._preparar_pestania_cerrada(
            self._pregunta_de_la_cerrada(), self._alta("msg_alta_b", "run_otro", rama="feat/otra"))
        res = self._responder(env)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual([c[c.index("--to") + 1] for c in self._sends()], ["run:run_export"])

    def test_asunto_con_comillas_y_reemplazo_y_cuerpo_con_guion(self):
        asunto = "¿\"Formato\" de O'Brien; $(touch x)? · reemplaza a msg_viejo"
        env = self._preparar_pestania_cerrada(
            dict(self._pregunta_de_la_cerrada(), subject="pregunta: " + asunto, body="sin opciones"))
        # El send falso del implementador no entiende `--body=`: se lo enseño.
        script = self.orca.read_text(encoding="utf-8")
        marker = '    if "--body" in args:\n'
        self.orca.write_text(script.replace(
            marker, '    args = [p for a in args for p in (a.split("=", 1) if a.startswith("--body=") else [a])]\n'
            + marker, 1), encoding="utf-8")
        res = self._responder(env, body="--help")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self._sends(), [["orchestration", "send", "--to", "run:run_export", "--thread-id", "msg_q",
                                          "--subject", "Re: pregunta: " + asunto, "--body=--help", "--json", "--full"]])

    def test_estado_con_error_no_envia_y_sale_con_1(self):
        env = self._preparar_pestania_cerrada(self._pregunta_de_la_cerrada())
        res = self._responder(dict(env, FIXTURE_FAIL="orchestration inbox"))
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertEqual(self._stderr_events(res)[-1]["operation"], "ejecutar estado")
        self.assertEqual(self._sends(), [])

    def test_freno_habilitar_con_la_respuesta_del_desvio(self):
        freno = _cargar_freno()
        permiso = {"operacion": "integrar", "destino": "main",
                   "version": {"skills/demo": [None, ["100644", "0" * 40]]}}
        subject, body = freno.compose(permiso)
        pregunta = dict(self._pregunta_de_la_cerrada(), subject=subject, body=body)
        for canal, codigo in (("panel", 0), ("reglas", 4)):
            with self.subTest(canal=canal):
                env = self._preparar_pestania_cerrada(pregunta)
                control = self.base / f"control-{canal}"
                env = dict(env, SUPERVISAR_CONTROL_DIR=str(control), HOME=str(self.base / "home"))
                res = self._responder(env, canal=canal)
                self.assertEqual(res.returncode, 0, res.stderr)
                self.assertTrue(self._sends())
                habilitar = subprocess.run(
                    [str(base.SCRIPTS_DIR / "freno"), "habilitar", "--pregunta", "msg_q"],
                    cwd=self.repo, env=env, capture_output=True, text=True, timeout=10)
                self.assertEqual(habilitar.returncode, codigo, habilitar.stderr)
                self.assertEqual(any(control.rglob("frenos.jsonl")), codigo == 0)


if __name__ == "__main__":
    unittest.main()
