"""Adversario del conjunto `447e175..fb7231b`: `estado --pregunta` contra la lectura completa,
el paralelismo de las listas de tareas y el comentario que viaja con una opción. Escenarios generados con una semilla fija; cada
falla imprime la semilla para reproducirla con ADV2_SEED=<n>."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

TESTS = Path(__file__).resolve().parent
ESTADOS = [
    TESTS.parent / "skills/supervisar/scripts/estado",
    TESTS.parent.parent / "supervisar-orca/scripts/estado",
]
ESTADO = ESTADOS[0]

FAKE_ORCA = r'''#!/usr/bin/env python3
import json, os, sys, time
from pathlib import Path
args = sys.argv[1:]
scen = json.loads(Path(os.environ["SCEN"]).read_text())
log = os.environ.get("SCEN_LOG")
if log:
    with open(log, "a") as handle:
        print(json.dumps([os.getpid()] + args), file=handle)
def out(result):
    print(json.dumps({"ok": True, "id": "req", "result": result}))
command = " ".join(args[:2])
if command == "orchestration inbox":
    out({"messages": scen["inbox"]})
elif command == "worktree ps":
    out({"worktrees": scen["worktrees"]})
elif command == "terminal list":
    out({"terminals": scen["terminals"]})
elif command == "terminal read":
    out({"terminal": {"source": "screen", "tail": []}})
elif command == "orchestration task-list":
    run_id = args[3]
    behaviour = scen.get("behaviour", {}).get(run_id)
    if behaviour == "sleep":
        time.sleep(float(scen.get("sleep", 60)))
    if behaviour == "fail":
        print(json.dumps({"ok": False, "id": "req_fail", "error": {"code": "boom_" + run_id}}))
        sys.exit(1)
    tasks = scen["tasks"].get(run_id)
    if tasks is None:
        print(json.dumps({"ok": False, "error": {"code": "run_not_found"}}))
        sys.exit(1)
    out({"tasks": tasks})
else:
    print(json.dumps({"ok": False, "error": {"code": "unknown"}}))
    sys.exit(1)
'''

FEATURES = ["intent/f0/intent.md", "intent/f1/intent.md", "intent/intent.md"]
SHA = "a" * 40


def stamp(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def generate(seed, repo, scen_dir):
    """Un buzón aleatorio pero coherente con el protocolo del supervisor."""
    rng = random.Random(seed)
    now = datetime.now(timezone.utc)
    clock = [now - timedelta(days=rng.choice([1, 3, 10]), minutes=rng.randint(0, 600))]
    counter = [0]
    inbox = []

    def push(subject, body, from_handle, to_handle="run:run_sup", **extra):
        clock[0] += timedelta(minutes=rng.choice([0, 1, 7]))  # 0: misma fecha, orden por id
        counter[0] += 1
        row = dict(id=f"msg_{counter[0]:03d}", created_at=stamp(clock[0]), subject=subject,
                   body=body, from_handle=from_handle, to_handle=to_handle, **extra)
        inbox.append(row)
        return row

    worktree_paths = [repo / f"w{i}" for i in range(3)]
    runs = [f"run_{chr(97 + i)}" for i in range(rng.randint(1, 4))]
    handles = {run: [f"term_{run}_0"] for run in runs}
    run_path = {}
    run_intent = {}
    for run in runs:
        choice = rng.choice(["w0", "w1", "w2", "root", "archived", "gone"])
        intent = rng.choice(FEATURES)
        run_intent[run] = intent
        if choice == "root":
            path = repo
        elif choice == "archived" and intent != "intent/intent.md":
            path = scen_dir / f"p_{run}"
            feature = Path(intent).parent.relative_to("intent")
            (path / "intent/archivo" / feature).mkdir(parents=True, exist_ok=True)
        elif choice == "gone":
            path = scen_dir / f"gone_{run}"
        else:
            path = worktree_paths[int(choice[1])] if choice.startswith("w") else repo
        run_path[run] = path

    def alta(run, handle, intent=None, to="run:run_sup"):
        intent = intent or run_intent[run]
        extra = rng.choice(["", " · sesión: s1 · perfil: claude", " · sesión: bad/one"])
        return push(f"alta: {intent}", f"run: {run} · rama: feat/{run} · proyecto: {run_path[run]}{extra}",
                    handle, to)

    for run in runs:
        if rng.random() < 0.9:
            alta(run, handles[run][0])

    questions = []
    all_handles = lambda: [h for hs in handles.values() for h in hs] + ["term_stranger", "term_sup"]
    for _ in range(rng.randint(3, 14)):
        kind = rng.choices(
            ["pregunta", "reply", "decision", "cierre", "traspaso", "realta", "other_sup", "historic"],
            weights=[5, 6, 3, 2, 1, 1, 1, 1])[0]
        run = rng.choice(runs)
        if kind == "pregunta" or not questions and kind in {"reply", "decision"}:
            handle = rng.choice(handles[run] + ["term_stranger"])
            subject = "pregunta: ¿Seguimos?"
            if questions and rng.random() < 0.25:
                subject += f" reemplaza a {rng.choice(questions)['id']}"
            body = "opciones: a) uno · b) dos — explica · contexto: x.md"
            if rng.random() < 0.5:
                body += " · resumen: algo"
            questions.append(push(subject, body, handle))
        elif kind == "reply":
            target = rng.choice(questions)
            body = rng.choice(["a", "b) dos", "a) uno — comentario: b) otra", "definitiva: b",
                               "definitiva:", "libre", "c) tres", "B"])
            push("Re: ¿Seguimos?", body, rng.choice(["term_sup", "term_stranger"] + all_handles()),
                 rng.choice(["run:run_sup", f"run:{run}", "run:run_other"]), thread_id=target["id"])
        elif kind == "decision":
            target = rng.choice(questions)
            push(f"decisión: {target['id']}",
                 rng.choice(["a) uno", "b", "ya resuelta (panel)", "anulada: ya no", "libre"]),
                 rng.choice(handles[run]))
        elif kind == "cierre":
            body = rng.choice([f"resultado: terminado · {SHA}", "resultado: abandonado"])
            intent = run_intent[run] if rng.random() < 0.8 else rng.choice(FEATURES)
            push(f"cierre: {intent}", body, rng.choice(handles[run]),
                 rng.choice(["run:run_sup", "run:run_sup", "run:run_other"]))
        elif kind == "historic":
            push(f"cierre: {run_intent[run]}", f"resultado: terminado · {SHA}", "term_ghost")
        elif kind == "traspaso":
            new = f"term_{run}_{len(handles[run])}"
            handles[run].append(new)
            alta(run, new)
        elif kind == "realta":
            # Otro run toma el mismo intent (reemplazo) o el mismo run cambia de intent (mezcla).
            if rng.random() < 0.5 and len(runs) > 1:
                other = rng.choice([r for r in runs if r != run])
                alta(other, handles[other][-1], intent=run_intent[run])
            else:
                alta(run, handles[run][-1], intent=rng.choice(FEATURES))
        else:
            row = push("pregunta: ¿De otro?", "opciones: a) sí · b) no", rng.choice(all_handles()),
                       "run:run_other")
            if rng.random() < 0.2:
                questions.append(row)

    terminals = []
    for handle in all_handles():
        if handle == "term_sup" or rng.random() < 0.5:
            owner = next((r for r, hs in handles.items() if handle in hs), None)
            path = run_path.get(owner, repo) if rng.random() < 0.8 else rng.choice(worktree_paths)
            terminals.append(dict(handle=handle, worktreePath=str(path)))
    if rng.random() < 0.3:
        terminals.append(dict(handle="term_temp", worktreePath=str(rng.choice(worktree_paths)),
                              title="Supervisar · temporal"))
    worktrees = [dict(path=str(p), displayName=p.name, liveTerminalCount=rng.randint(0, 2),
                      isMainWorktree=False, status="active") for p in worktree_paths]
    tasks = {}
    for run in runs:
        shape = rng.choice(["missing", "empty", "steps", "final"])
        if shape == "missing":
            continue
        rows = []
        if shape in {"steps", "final"}:
            rows.append(dict(id="t1", created_at=stamp(now), task_title="paso 1: x",
                             status=rng.choice(["completed", "pending", "blocked"]), parent_id=None, result=None))
        if shape == "final":
            rows.append(dict(id="t2", created_at=stamp(now), task_title="prueba final", status="completed",
                             parent_id=None, result=json.dumps({"body": f"prueba final: aprueba · commit {SHA}\nok"})))
        tasks[run] = rows
    ids = [q["id"] for q in questions if q["to_handle"] == "run:run_sup"]
    other = [q["id"] for q in questions if q["to_handle"] != "run:run_sup"]
    return dict(inbox=inbox, worktrees=worktrees, terminals=terminals, tasks=tasks), ids, other


def classify(report, msg_id):
    for row in report["questions"]:
        if row["msg_id"] == msg_id:
            return "abierta", {k: v for k, v in row.items() if k != "number"}
    for row in report["conflicts"]:
        if row["msg_id"] == msg_id:
            return "conflicto", row
    for fallen in report["caidos"]:
        for row in fallen["questions"]:
            if row["msg_id"] == msg_id:
                return "caida", row
    if msg_id in report["closed_questions"]:
        return "cerrada", report["closed_questions"][msg_id]
    return "ausente", None


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.repo = Path(cls.temp.name) / "repo"
        cls.repo.mkdir()
        git = lambda *a: subprocess.run(["git", *a], cwd=cls.repo, check=True, capture_output=True)
        git("init", "-q")
        git("-c", "user.name=F", "-c", "user.email=f@x.test", "commit", "--allow-empty", "-qm", "f")
        for i in range(3):
            git("worktree", "add", "-qb", f"feat/w{i}", str(cls.repo / f"w{i}"))
        (cls.repo / ".git/supervisar").mkdir()
        (cls.repo / ".git/supervisar/run").write_text("run_sup\n")
        (cls.repo / ".git/supervisar/terminal").write_text("term_sup\n")
        cls.bin = Path(cls.temp.name) / "bin"
        cls.bin.mkdir()
        (cls.bin / "orca").write_text(FAKE_ORCA)
        (cls.bin / "orca").chmod(0o755)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def estado(self, scen_file, *extra, script=ESTADO, log=None, timeout=60):
        env = dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}", SCEN=str(scen_file))
        env.pop("ORCA_TERMINAL_HANDLE", None)
        if log:
            env["SCEN_LOG"] = str(log)
        return subprocess.run([sys.executable, script, "--json", *extra], cwd=self.repo, env=env,
                              capture_output=True, text=True, timeout=timeout)


class PreguntaContraCompletaTest(Base):
    def check_seed(self, seed):
        scen_dir = Path(self.temp.name) / f"s{seed}"
        scen_dir.mkdir()
        scen, ids, other = generate(seed, self.repo, scen_dir)
        scen_file = scen_dir / "scen.json"
        scen_file.write_text(json.dumps(scen))
        full = self.estado(scen_file)
        self.assertEqual(full.returncode, 0, f"seed {seed}: {full.stderr}")
        report = json.loads(full.stdout)
        problems = []
        for msg_id in ids + other + ["msg_nope", "MSG_001"]:
            single = self.estado(scen_file, "--pregunta", msg_id)
            if single.returncode:
                problems.append(f"seed {seed} {msg_id}: sale {single.returncode} {single.stderr[-300:]}")
                continue
            got = classify(json.loads(single.stdout), msg_id)
            want = classify(report, msg_id)
            if got != want:
                problems.append(f"seed {seed} {msg_id}: completa={want} pregunta={got}")
        kinds = set()
        for msg_id in ids:
            kind, row = classify(report, msg_id)
            kinds.add(f"{kind}:{row['reason']}" if kind == "cerrada" else kind)
        return problems, kinds

    def test_adv2_1_pregunta_equivale_a_completa_en_escenarios_generados(self):
        seeds = ([int(os.environ["ADV2_SEED"])] if os.environ.get("ADV2_SEED")
                 else range(int(os.environ.get("ADV2_CASES", "120"))))
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(self.check_seed, seeds))
        problems = [p for found, _ in results for p in found]
        self.assertEqual(problems, [], "\n".join(problems[:20]))
        if not os.environ.get("ADV2_SEED"):
            # Sin esto la equivalencia podría pasar sin haber generado los casos que importan.
            seen = set().union(*(kinds for _, kinds in results))
            expected = {"abierta", "conflicto", "caida", *(f"cerrada:{r}" for r in (
                "answered", "resolved", "closed", "superseded", "replaced", "archived", "fallen", "missing_tab"))}
            self.assertEqual(expected - seen, set())


class ParaleloTest(Base):
    def scenario(self, name, runs, behaviour=None, sleep=None):
        scen_dir = Path(self.temp.name) / name
        scen_dir.mkdir()
        now = datetime.now(timezone.utc)
        inbox = [dict(id=f"msg_{i:03d}", created_at=stamp(now - timedelta(minutes=100 - i)),
                      subject="alta: intent/intent.md" if i == 0 else f"alta: intent/f{i}/intent.md",
                      body=f"run: {run} · rama: feat/{run} · proyecto: {self.repo}",
                      from_handle=f"term_{run}", to_handle="run:run_sup")
                 for i, run in enumerate(runs)]
        scen = dict(inbox=inbox, worktrees=[], terminals=[], tasks={run: [] for run in runs},
                    behaviour=behaviour or {})
        if sleep is not None:
            scen["sleep"] = sleep
        scen_file = scen_dir / "scen.json"
        scen_file.write_text(json.dumps(scen))
        return scen_file, scen_dir

    def test_adv2_2_error_en_una_sola_lista_corta_con_su_codigo_y_sin_salida(self):
        runs = [f"run_{i:02d}" for i in range(12)]
        scen_file, _ = self.scenario("una_falla", runs, {"run_07": "fail"})
        result = self.estado(scen_file)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        event = json.loads(result.stderr.strip().splitlines()[-1])
        self.assertEqual((event["operation"], event["code"], event.get("request_id")),
                         ("orca orchestration task-list", "boom_run_07", "req_fail"))

    def test_adv2_3_orden_de_salida_estable_con_respuestas_desordenadas(self):
        runs = [f"run_{i:02d}" for i in range(10)]
        scen_file, _ = self.scenario("orden", runs, {"run_00": "sleep", "run_03": "sleep"}, sleep=0.6)
        first = self.estado(scen_file)
        self.assertEqual(first.returncode, 0, first.stderr)
        report = json.loads(first.stdout)
        self.assertEqual([row["run"] for row in report["orchestrators"]], sorted(runs))
        self.assertEqual([row["run"] for row in report["sessions"]], sorted(runs))

    def test_adv2_4_no_quedan_procesos_orca_vivos_tras_un_error(self):
        runs = [f"run_{i:02d}" for i in range(9)]
        scen_file, scen_dir = self.scenario("vivos", runs, {"run_00": "fail", **{r: "sleep" for r in runs[1:]}},
                                            sleep=1.5)
        log = scen_dir / "calls"
        result = self.estado(scen_file, log=log)
        self.assertEqual(result.returncode, 1)
        pids = [json.loads(line)[0] for line in log.read_text().splitlines()]
        alive = [pid for pid in pids if Path(f"/proc/{pid}").exists()
                 and "orca" in Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="replace")]
        self.assertEqual(alive, [], "estado salió dejando listas de tareas corriendo")

    def test_adv2_5_corte_del_panel_a_los_18s_no_deja_listas_huerfanas(self):
        # fuentes.ts corre `estado` con timeout=18 y subprocess.run solo mata a `estado`;
        # `run()` en `estado` espera hasta 30 s por cada lista. Con el pool quedan hasta 8 huérfanos.
        runs = [f"run_{i:02d}" for i in range(8)]
        scen_file, scen_dir = self.scenario("huerfanos", runs, {r: "sleep" for r in runs}, sleep=6)
        log = scen_dir / "calls"
        env = dict(os.environ, PATH=f"{self.bin}:{os.environ['PATH']}", SCEN=str(scen_file), SCEN_LOG=str(log))
        with self.assertRaises(subprocess.TimeoutExpired):
            subprocess.run([sys.executable, ESTADO, "--json"], cwd=self.repo, env=env, capture_output=True,
                           timeout=1.5)
        time.sleep(0.3)
        pids = [json.loads(line)[0] for line in log.read_text().splitlines()]
        alive = [pid for pid in pids if Path(f"/proc/{pid}").exists()]
        for pid in alive:
            os.kill(pid, 9)
        self.assertLessEqual(len(alive), 1, f"{len(alive)} listas de tareas siguen vivas tras cortar estado")


class ComentarioTest(Base):
    def test_adv2_6_respuesta_con_comentario_cierra_con_su_texto_entero(self):
        now = datetime.now(timezone.utc)
        row = lambda i, subject, body, sender, to="run:run_sup", **extra: dict(
            id=f"msg_{i:03d}", created_at=stamp(now - timedelta(minutes=100 - i)), subject=subject,
            body=body, from_handle=sender, to_handle=to, **extra)
        option = "a) Mergear — sin pushear, con prueba"
        comments = ["b) Esperar", "definitiva: b", 'con "comillas" y \'simples\'', "x · b) y · resumen: z",
                    "--body", "a) otra ) y ) más"]
        inbox = [row(0, "alta: intent/intent.md", f"run: run_a · rama: main · proyecto: {self.repo}", "term_a")]
        for i, comment in enumerate(comments):
            inbox.append(row(2 * i + 1, "pregunta: ¿Va?", f"opciones: {option} · b) Esperar", "term_a"))
            inbox.append(row(2 * i + 2, "Re: ¿Va?", f"{option} — comentario: {comment}", "term_x",
                             thread_id=f"msg_{2 * i + 1:03d}"))
        scen_file = Path(self.temp.name) / "comentario.json"
        scen_file.write_text(json.dumps(dict(inbox=inbox, worktrees=[], terminals=[dict(handle="term_a")],
                                             tasks={"run_a": []})))
        for i, comment in enumerate(comments):
            msg_id = f"msg_{2 * i + 1:03d}"
            result = self.estado(scen_file, "--pregunta", msg_id)
            self.assertEqual(result.returncode, 0, result.stderr)
            closed = json.loads(result.stdout)["closed_questions"][msg_id]
            self.assertEqual((closed["reason"], closed["answers"]),
                             ("answered", [f"{option} — comentario: {comment}"]), comment)


class CopiasTest(unittest.TestCase):
    def test_adv2_7_las_dos_copias_de_estado_son_identicas(self):
        self.assertEqual(ESTADOS[0].read_bytes(), ESTADOS[1].read_bytes())


if __name__ == "__main__":
    unittest.main()
