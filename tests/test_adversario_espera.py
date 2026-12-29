"""Adversario de dormidas-motivo: «En espera» (`en_espera` / `waiting`).

`DefectosTest` reproduce defectos que tuvo el cambio. El resto cubre huecos que dejaban vivas
mutaciones a mano.
"""
from datetime import timedelta
from importlib.machinery import SourceFileLoader
import importlib.util
import json
import random
import unittest

import test_estado

loader = SourceFileLoader("estado_adversario_espera", str(test_estado.ESTADO))
spec = importlib.util.spec_from_loader(loader.name, loader)
estado = importlib.util.module_from_spec(spec)
loader.exec_module(estado)

QUIET = test_estado.EstadoTest.QUIET
SINCE = QUIET.timestamp()
MOTIVE = "Espera hasta que finalice la revisión"
SILENT = "No avisó qué espera"
SEED = 20261224


class Fixtures(unittest.TestCase):
    """Los helpers de EstadoTest, sin volver a correr sus tests."""

    setUp = test_estado.EstadoTest.setUp
    estado = test_estado.EstadoTest.estado
    local_fixtures = test_estado.EstadoTest.local_fixtures
    _json_report = test_estado.EstadoTest._json_report
    QUIET = QUIET
    agent = test_estado.EstadoTest.agent
    wait_task = test_estado.EstadoTest.wait_task
    waiting_fixtures = test_estado.EstadoTest.waiting_fixtures
    waiting_by_run = test_estado.EstadoTest.waiting_by_run

    def edit(self, name, change):
        path = self.repo / "fixtures/orca" / name
        payload = json.loads(path.read_text())
        change(payload["result"])
        path.write_text(json.dumps(payload))


def ask(msg_id, minute, text, sender="term_new", **extra):
    return dict(id=msg_id, created_at=f"2026-01-02T12:{minute:02d}:00Z", subject=f"pregunta: {text}",
                body="opciones: a) sí · b) no", from_handle=sender, **extra)


class DefectosTest(Fixtures):
    def test_pregunta_de_una_pestana_despertada_gana_al_motivo(self):
        """REQ-2: la pestaña despertó (handle nuevo, mismo pane) y preguntó sin mandar otra alta."""
        question = ask("msg_woken_q", 40, "¿CSV o Parquet?", sender="term_woken",
                       sender_pane_key="tab_alta:leaf_alta")
        self.waiting_fixtures(handle="term_woken", tasks=[self.wait_task()], messages=[question])
        report, _ = self._json_report()
        self.assertIn("msg_woken_q", [row["msg_id"] for row in report["questions"]])
        self.assertEqual({row["run"]: row["waiting"] for row in report["en_espera"]},
                         {"run_export": "Espera tu respuesta: ¿CSV o Parquet?"})

    def test_waiting_no_muestra_el_id_de_la_pregunta_reemplazada(self):
        """El panel saca «reemplaza a msg_…» de sus filas de preguntas; «En espera» lo mostraba."""
        messages = [ask("msg_first", 40, "¿CSV o Parquet?"),
                    ask("msg_second", 41, "¿CSV o Parquet, con encabezado? · reemplaza a msg_first")]
        self.waiting_fixtures(messages=messages)
        self.assertEqual(self.waiting_by_run(),
                         {"run_export": "Espera tu respuesta: ¿CSV o Parquet, con encabezado?"})


class RepartoTest(Fixtures):
    """Cada pregunta o motivo cae en su trabajo."""

    def test_dos_trabajos_quietos_salen_cada_uno_con_lo_suyo(self):
        self.waiting_fixtures(tasks=[self.wait_task()])
        self.edit("terminal-list.json", lambda result: result["terminals"].append(dict(
            handle="term_legacy", worktreePath=str(self.repo / "legacy"), tabId="tab_legacy",
            leafId="leaf_legacy", connected=True, ptyId="pty", verdict="live")))
        self.edit("worktree-ps.json", lambda result: result["worktrees"][1].update(
            agents=[self.agent(pane="tab_legacy:leaf_legacy")]))
        self.edit("orchestration-inbox-run_sup.json", lambda result: next(
            row for row in result["messages"] if row["id"] == "msg_alta_6").update(
                sender_pane_key="tab_legacy:leaf_legacy"))
        self.assertEqual(self.waiting_by_run(),
                         {"run_export": MOTIVE, "run_legacy": "Espera tu respuesta: ¿Qué sigue?"})

    def test_pregunta_sin_run_de_otro_pane_no_se_atribuye(self):
        stray = ask("msg_stray", 40, "¿Es mía?", sender="term_stray", sender_pane_key="tab_stray:leaf_stray")
        self.waiting_fixtures(tasks=[self.wait_task()], messages=[stray])
        self.edit("terminal-list.json", lambda result: result["terminals"].append(dict(
            handle="term_stray", worktreePath=str(self.repo / "export"), tabId="tab_stray",
            leafId="leaf_stray", connected=True, ptyId="pty", verdict="live")))
        report, _ = self._json_report()
        self.assertIn(("msg_stray", None), [(row["msg_id"], row["run"]) for row in report["questions"]])
        self.assertEqual({row["run"]: row["waiting"] for row in report["en_espera"]}, {"run_export": MOTIVE})


class HuecosDeFiltroTest(Fixtures):
    def test_con_pregunta_del_mismo_run_no_arma_en_espera(self):
        self.waiting_fixtures(messages=[ask("msg_mine", 40, "¿Sigo?")])
        single = self.estado("--json", "--pregunta", "msg_mine")
        self.assertEqual(single.returncode, 0, single.stderr)
        self.assertNotIn("en_espera", json.loads(single.stdout))

    def test_pestana_que_ahora_esta_en_otra_carpeta_no_entra(self):
        self.waiting_fixtures(tasks=[self.wait_task()])
        self.edit("terminal-list.json", lambda result: result["terminals"][0].update(
            worktreePath=str(self.repo / "legacy")))
        self.assertNotIn("run_export", self.waiting_by_run())

    def test_proyecto_que_ya_no_es_un_worktree_no_entra(self):
        stray = self.repo / "stray"
        self.waiting_fixtures(tasks=[self.wait_task()])

        def move(result):
            alta = next(row for row in result["messages"] if row["id"] == "msg_alta_11")
            alta["body"] = alta["body"].replace("$REPO/export", "$REPO/stray")

        stray.mkdir()
        self.edit("orchestration-inbox-run_sup.json", move)
        self.edit("terminal-list.json", lambda result: result["terminals"][0].update(worktreePath=str(stray)))
        self.edit("worktree-ps.json", lambda result: result["worktrees"][0].update(path=str(stray)))
        self.assertNotIn("run_export", self.waiting_by_run())

    def test_run_dado_de_alta_despues_en_otro_supervisor_no_entra(self):
        self.waiting_fixtures(tasks=[self.wait_task()])
        newer = dict(id="msg_alta_elsewhere", created_at="2026-01-02T12:45:00Z",
                     subject="alta: intent/otro/intent.md", from_handle="term_new",
                     body="proyecto: $REPO/export · rama: feat/export · run: run_export")
        (self.repo / "fixtures/orca/orchestration-inbox-run_other.json").write_text(
            json.dumps({"result": {"messages": [newer]}}))
        self.assertEqual(self.waiting_by_run(), {})

    def test_pausado_despertado_con_cierre_verificado_no_entra(self):
        self.waiting_fixtures(tasks=[self.wait_task()], handle="term_woken")
        (self.repo / ".git/supervisar/pausas").write_text("export\n")
        self.assertEqual(self.waiting_by_run(), {"run_export": MOTIVE})
        self.edit("orchestration-inbox-run_sup.json", lambda result: result["messages"].append(dict(
            id="msg_historical_close", created_at="2026-01-02T12:30:00Z", subject="cierre: intent/export/intent.md",
            body="resultado: terminado · " + "a" * 40, from_handle="term_handoff")))
        self.edit("orchestration-task-list-run_export.json", lambda result: result["tasks"].append(dict(
            id="task_final", created_at="2026-01-02 12:29:00", task_title="prueba final", status="completed",
            parent_id=None, result={"body": f"prueba final: aprueba · commit {'a' * 40}\n- tests → exit 0"})))
        self.assertEqual(self.waiting_by_run(), {})


def question(msg_id, text="¿Sigo?", run="run_a", **extra):
    return dict(msg_id=msg_id, run=run, question=text, **extra)


def text_of(questions=(), conflicts=(), tasks=(), since=SINCE, position=None):
    rows = [*questions, *conflicts]
    position = position or {row["msg_id"]: index for index, row in enumerate(rows)}
    report = {"questions": list(questions), "conflicts": list(conflicts)}
    return estado.waiting_text("run_a", report, list(tasks), since, position)


def task(motive, before=0, status="pending", title=None, **extra):
    created = QUIET - timedelta(seconds=before)
    return dict(task_title=title if title is not None else f"espera: {motive}", spec=motive, status=status,
                created_at=created.strftime("%Y-%m-%d %H:%M:%S"), **extra)


class HuecosDeTextoTest(unittest.TestCase):
    def test_sin_hora_de_quietud_ningun_motivo_vale(self):
        for agent in ({"paneKey": "p", "state": "done"},
                      {"paneKey": "p", "state": "done", "stateStartedAt": None,
                       "mainAgent": {"state": "done", "stateStartedAt": "ayer"}}):
            working, since = estado.agent_activity(agent)
            self.assertEqual((working, since), (False, None))
            self.assertEqual(text_of(tasks=[task("viejo", before=86400)], since=since), SILENT)

    def test_el_conflicto_mas_viejo_gana_a_una_pregunta_abierta_mas_nueva(self):
        got = text_of(questions=[question("msg_b", "¿B?")], conflicts=[question("msg_a", "¿A?")],
                      position={"msg_a": 0, "msg_b": 1})
        self.assertEqual(got, "Espera que elijas cuál de tus respuestas vale: ¿A? (y 1 más)")

    def test_de_varias_contestadas_con_otro_texto_nombra_la_mas_vieja(self):
        got = text_of(questions=[question("msg_a", "¿A?", free_text="luego"),
                                 question("msg_b", "¿B?", free_text="luego")])
        self.assertEqual(got, "Espera que el orquestador lea tu respuesta a: ¿A?")

    def test_el_corte_es_exactamente_200_caracteres(self):
        for length, expected in ((199, "x" * 199), (200, "x" * 200), (201, "x" * 199 + "…")):
            with self.subTest(length=length):
                self.assertEqual(text_of(tasks=[task("x" * length)]), "Espera " + expected)

    def test_un_motivo_muy_posterior_a_la_quietud_vale(self):
        self.assertEqual(text_of(tasks=[task("nuevo", before=-3600)]), "Espera nuevo")

    def test_motivo_en_blanco_no_tapa_a_uno_anterior(self):
        self.assertEqual(text_of(tasks=[task("bueno", before=60), task("  \n ", title="espera: ")]), "Espera bueno")

    def test_solo_completed_descarta_un_motivo(self):
        for status in ("pending", "ready", "blocked", "dispatched", "failed"):
            with self.subTest(status=status):
                self.assertEqual(text_of(tasks=[task("x", status=status)]), "Espera x")

    def test_en_el_mismo_segundo_vale_la_ultima_de_la_lista(self):
        self.assertEqual(text_of(tasks=[task("zeta"), task("alfa")]), "Espera alfa")
        self.assertEqual(text_of(tasks=[task("alfa"), task("zeta")]), "Espera zeta")

    def test_espera_solo_como_prefijo_del_titulo(self):
        step = task("no es un aviso", title="paso 2: avisar con espera: <motivo>")
        self.assertFalse(estado.is_wait_task(step))
        self.assertEqual(text_of(tasks=[step]), SILENT)

    def test_un_agente_sin_pane_no_es_el_de_una_pestana_sin_pane(self):
        self.assertIsNone(estado.tab_agent({"agents": [{"state": "working"}]}, None))


class PropiedadesTest(unittest.TestCase):
    def test_waiting_text_contra_un_oraculo(self):
        rng = random.Random(SEED)
        words = ["a", "é", "🙂", "e\u0301", " ", "\n", "\t", "\u2028", "\u00a0", "x" * 90, "%s", "{0}", "'", '"', "·"]
        text = lambda: "".join(rng.choice(words) for _ in range(rng.randint(0, 8)))  # noqa: E731

        def clip(value):
            value = " ".join(value.split())
            return value if len(value) <= 200 else value[:199] + "…"

        for iteration in range(3000):
            questions, conflicts, position, mine = [], [], {}, []
            order = rng.sample(range(100), rng.randint(0, 6))
            for index, place in enumerate(order):
                run = rng.choice(("run_a", "run_a", "run_b", None))
                row = question(f"msg_{index}", text(), run=run)
                kind = rng.choice(("open", "open", "free", "conflict"))
                if kind == "free":
                    row["free_text"] = "luego"
                (conflicts if kind == "conflict" else questions).append(row)
                position[row["msg_id"]] = place
                if run == "run_a":
                    mine.append((place, kind, row["question"]))
            tasks = [task(text(), before=rng.choice((-500, 0, 299, 300, 301, 9999)),
                          status=rng.choice(("pending", "completed", "failed")),
                          title=rng.choice(("espera: m", "paso 1: m")))
                     for _ in range(rng.randint(0, 4))]
            since = rng.choice((SINCE, None))

            pending = sorted(row for row in mine if row[1] != "free")
            if pending:
                _, kind, first = pending[0]
                lead = "Espera que elijas cuál de tus respuestas vale" if kind == "conflict" else "Espera tu respuesta"
                want = f"{lead}: {clip(first)}" + (f" (y {len(pending) - 1} más)" if len(pending) > 1 else "")
            elif mine:
                want = f"Espera que el orquestador lea tu respuesta a: {clip(min(mine)[2])}"
            else:
                alive = [(row["created_at"], index, row["spec"]) for index, row in enumerate(tasks)
                         if row["task_title"].startswith("espera:") and row["status"] != "completed"
                         and row["spec"].strip()]
                newest = max(alive, default=None)
                floor = (QUIET - timedelta(seconds=300)).strftime("%Y-%m-%d %H:%M:%S")
                want = f"Espera {clip(newest[2])}" if newest and since and newest[0] >= floor else SILENT

            report = {"questions": questions, "conflicts": conflicts}
            got = estado.waiting_text("run_a", report, tasks, since, position)
            self.assertEqual(got, want, f"seed={SEED} iter={iteration}")
            self.assertEqual(got.splitlines(), [got], f"seed={SEED} iter={iteration}")

    def test_datos_raros_de_orca_no_tiran_excepciones(self):
        rng = random.Random(SEED)
        junk = [None, True, 0, -1, 1.5, 1e300, -1e300, float("inf"), float("nan"), "", "x", "2026-13-40",
                "2026-01-02 13:00:00", "2026-01-02T13:00:00+14:00", [], {}, ["a"], {"a": 1}]
        for _ in range(3000):
            agent = {key: rng.choice(junk) for key in ("state", "stateStartedAt", "mainAgent") if rng.random() < .8}
            if rng.random() < .5:
                agent["mainAgent"] = {"state": rng.choice(junk), "stateStartedAt": rng.choice(junk)}
            _, since = estado.agent_activity(agent)
            tasks = [{key: rng.choice(junk + ["espera: m"])
                      for key in ("task_title", "spec", "status", "created_at") if rng.random() < .9}
                     for _ in range(rng.randint(0, 4))]
            estado.wait_motive(tasks, since)


if __name__ == "__main__":
    unittest.main()
