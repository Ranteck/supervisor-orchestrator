from datetime import datetime, timedelta, timezone
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

TESTS = Path(__file__).resolve().parent
FIXTURES = TESTS / "fixtures"
SCRIPTS_DIR = TESTS.parent / "skills" / "supervisar" / "scripts"
TRAZA_PATH = SCRIPTS_DIR / "traza"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _cargar_traza():
    loader = importlib.machinery.SourceFileLoader("traza_adv_mod", str(TRAZA_PATH))
    spec = importlib.util.spec_from_loader("traza_adv_mod", loader)
    modulo = importlib.util.module_from_spec(spec)
    loader.exec_module(modulo)
    return modulo


FAKE_ORCA = """#!/usr/bin/env python3
import json
import os
from pathlib import Path
import sys

args = sys.argv[1:]
fix_dir = Path(os.environ["FIXTURE_ORCA_DIR"])
repo = os.environ["FIXTURE_REPO"]
cmd = "-".join(args[:2])

if cmd == "orchestration-inbox":
    text = (fix_dir / "inbox.json").read_text(encoding="utf-8")
elif cmd in ("orchestration-task-list", "orchestration-worker-list"):
    run_id = args[args.index("--run") + 1]
    prefix = "task-list" if cmd == "orchestration-task-list" else "worker-list"
    suffix = "-" + args[args.index("--cursor") + 1] if "--cursor" in args else ""
    path = fix_dir / f"{prefix}-{run_id}{suffix}.json"
    if not path.is_file():
        print(json.dumps({"id": "fix", "ok": False, "error": {"code": "run_not_found"}}))
        sys.exit(1)
    text = path.read_text(encoding="utf-8")
elif cmd == "orchestration-worker-show":
    did = args[args.index("--dispatch") + 1]
    path = fix_dir / f"{did}.json"
    dispatch = json.loads(path.read_text()) if path.exists() else {}
    text = json.dumps({"id": "show", "ok": True, "result": {"dispatch": dispatch}})
elif cmd == "terminal-list":
    text = (fix_dir / "terminal-list.json").read_text(encoding="utf-8")
elif cmd == "worktree-ps":
    text = json.dumps({"id": "wp", "ok": True, "result": {"worktrees": []}})
else:
    print(json.dumps({"id": "fix", "ok": False, "error": {"code": "unknown_command"}}))
    sys.exit(1)

print(text.replace("$REPO", repo))
"""


def _iso(dt):
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class AdversarioLineaTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.repo = self.base / "repo"
        self.repo.mkdir()
        self._git(self.repo, "init", "-q", "-b", "main")
        self._git(self.repo, "config", "user.name", "Fixture")
        self._git(self.repo, "config", "user.email", "fixture@example.test")
        (self.repo / "README.md").write_text("base\n", encoding="utf-8")
        self._git(self.repo, "add", "README.md")
        self._git(self.repo, "commit", "-qm", "init", date="2026-12-14T09:50:00Z")

        self.worktree = self.repo / "demo"
        self._git(self.repo, "worktree", "add", "-qb", "feat/demo", str(self.worktree))

        demo_dir = self.worktree / "intent/demo"
        demo_dir.mkdir(parents=True)
        (demo_dir / "intent.md").write_text("# Intención\nEstado: borrador\n", encoding="utf-8")
        self._git(self.worktree, "add", "intent/demo/intent.md")
        self._git(self.worktree, "commit", "-qm", "draft intent", date="2026-12-14T09:55:00Z")

        (demo_dir / "intent.md").write_text("# Intención\nAutor: Denis · Estado: aceptado · Fecha: 2026-12-14\n", encoding="utf-8")
        self._git(self.worktree, "add", "intent/demo/intent.md")
        self._git(self.worktree, "commit", "-qm", "accept intent", date="2026-12-14T10:00:30Z")

        (demo_dir / "spec.md").write_text("# Spec\nEstado: aceptado\n", encoding="utf-8")
        self._git(self.worktree, "add", "intent/demo/spec.md")
        self._git(self.worktree, "commit", "-qm", "accept spec", date="2026-12-14T10:03:15Z")

        (demo_dir / "plan.md").write_text("# Plan\nEstado: aceptado\n", encoding="utf-8")
        self._git(self.worktree, "add", "intent/demo/plan.md")
        self._git(self.worktree, "commit", "-qm", "accept plan", date="2026-12-14T10:04:30Z")

        sup_dir = self.repo / ".git/supervisar"
        sup_dir.mkdir(parents=True)
        (sup_dir / "run").write_text("run_sup\n", encoding="utf-8")
        (sup_dir / "terminal").write_text("term_sup\n", encoding="utf-8")

        self.fix_dir = self.base / "orca_fixtures"
        shutil.copytree(FIXTURES, self.fix_dir)
        (self.fix_dir / "ctx_w1.json").write_text(json.dumps({
            "dispatchedAt": "2026-12-14T10:05:00Z", "completedAt": "2026-12-14T10:07:00Z",
        }))
        self.otel_dir = self.base / "otel"
        self.otel_dir.mkdir()
        jsonl_src = (FIXTURES / "2026-12-14.jsonl").read_text(encoding="utf-8")
        (self.otel_dir / "2026-12-14.jsonl").write_text(
            jsonl_src.replace("$REPO", str(self.repo)), encoding="utf-8",
        )

        self.bin_dir = self.base / "bin"
        self.bin_dir.mkdir()
        orca_bin = self.bin_dir / "orca"
        orca_bin.write_text(FAKE_ORCA, encoding="utf-8")
        orca_bin.chmod(0o755)

        self.env = dict(
            os.environ,
            PATH=f"{self.bin_dir}:{os.environ['PATH']}",
            FIXTURE_ORCA_DIR=str(self.fix_dir),
            FIXTURE_REPO=str(self.repo),
            SUPERVISAR_OTEL_DIR=str(self.otel_dir),
        )

    def _git(self, cwd, *args, date=None):
        env = dict(os.environ)
        if date:
            env["GIT_AUTHOR_DATE"] = date
            env["GIT_COMMITTER_DATE"] = date
        subprocess.run(["git", "-C", str(cwd), *args], env=env, check=True, capture_output=True, text=True)

    def _correr_traza(self, *args, cwd=None, extra_env=None):
        env = dict(self.env)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            [sys.executable, str(TRAZA_PATH), *args],
            cwd=cwd or self.repo,
            env=env,
            capture_output=True,
            text=True,
            timeout=15,
        )

    def _modelo(self, slug="demo", ahora=None):
        traza = _cargar_traza()
        with patch.dict(os.environ, self.env), \
             patch.object(traza, "_resolver_repo", return_value=(self.repo, self.repo, "run_sup", "term_sup")):
            modelo = traza._construir_modelo_traza(slug, ahora) if ahora else traza._construir_modelo_traza(slug)
        return traza, modelo

    def _mensajes(self, editar):
        ruta = self.fix_dir / "inbox.json"
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        editar(datos["result"]["messages"])
        ruta.write_text(json.dumps(datos), encoding="utf-8")

    # ── REGRESSIONS ────────────────────────────────────────────────────────────

    def test_cargar_telemetria_error_de_lectura_a_mitad_de_archivo_es_traza_error(self):
        """Mid-file OSError in _cargar_telemetria must raise TrazaError(telemetry_read_failed), not crash unhandled or silently drop lines."""
        traza = _cargar_traza()
        linea_valida = json.dumps({
            "recibido": "2026-12-14T10:05:00Z", "senal": "logs",
            "servicio": "codex_cli_rs", "nombre": "codex.sse_event",
            "recurso": {"orca.terminal.handle": "term_w1"},
            "atributos": {"model": "gpt-6.2-sol", "input_token_count": 1000, "output_token_count": 100},
        }) + "\n"
        (self.otel_dir / "2026-12-14.jsonl").write_text(linea_valida + linea_valida, encoding="utf-8")

        class HalfBrokenFile:
            def __init__(self, first_line):
                self._lines = [first_line]
                self._raised = False

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def __iter__(self):
                return self

            def __next__(self):
                if self._lines:
                    return self._lines.pop(0)
                if not self._raised:
                    self._raised = True
                    raise OSError(5, "Input/output error")
                raise StopIteration

        orig_open = Path.open

        def fake_open(self_path, *args, **kwargs):
            if self_path.name == "2026-12-14.jsonl":
                return HalfBrokenFile(linea_valida)
            return orig_open(self_path, *args, **kwargs)

        t_ini = datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc)
        t_fin = datetime(2026, 12, 14, 11, 0, tzinfo=timezone.utc)
        with patch.object(Path, "open", fake_open):
            with self.assertRaises(traza.TrazaError) as ctx:
                traza._cargar_telemetria(self.otel_dir, t_ini, t_fin, filtrar_ventana=True)
        self.assertEqual(ctx.exception.code, "telemetry_read_failed")

    def test_cargar_telemetria_bytes_utf8_invalidos_no_crashea_sin_manejar(self):
        """Invalid UTF-8 bytes mid-file in telemetry JSONL must raise TrazaError or count invalid lines, not crash with UnicodeDecodeError."""
        traza = _cargar_traza()
        linea_valida = json.dumps({
            "recibido": "2026-12-14T10:05:00Z", "senal": "logs",
            "servicio": "codex_cli_rs", "nombre": "codex.sse_event",
            "recurso": {"orca.terminal.handle": "term_w1"},
            "atributos": {"model": "gpt-6.2-sol", "input_token_count": 1000, "output_token_count": 100},
        }).encode("utf-8")
        (self.otel_dir / "2026-12-14.jsonl").write_bytes(linea_valida + b"\n" + b"\xff\xfe\x00bad\n")
        t_ini = datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc)
        t_fin = datetime(2026, 12, 14, 11, 0, tzinfo=timezone.utc)
        try:
            _, invalidas = traza._cargar_telemetria(self.otel_dir, t_ini, t_fin, filtrar_ventana=True)
        except traza.TrazaError as err:
            self.assertEqual(err.code, "telemetry_read_failed")
            return
        self.assertGreater(invalidas, 0)

    def test_cargar_telemetria_timestamp_invalido_en_una_linea_degrada_en_vez_de_abortar(self):
        """A single telemetry line with an unparseable timestamp must be counted as invalid, not abort the entire job."""
        traza = _cargar_traza()
        buena = json.dumps({
            "recibido": "2026-12-14T10:05:00Z", "senal": "logs",
            "servicio": "codex_cli_rs", "nombre": "codex.sse_event",
            "recurso": {"orca.terminal.handle": "term_w1"},
            "atributos": {"model": "gpt-6.2-sol", "input_token_count": 1000, "output_token_count": 100},
        })
        mala = json.dumps({
            "recibido": "not-a-timestamp", "senal": "logs",
            "servicio": "codex_cli_rs", "nombre": "codex.sse_event",
        })
        (self.otel_dir / "2026-12-14.jsonl").write_text(buena + "\n" + mala + "\n", encoding="utf-8")
        t_ini = datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc)
        t_fin = datetime(2026, 12, 14, 11, 0, tzinfo=timezone.utc)
        eventos, invalidas = traza._cargar_telemetria(self.otel_dir, t_ini, t_fin, filtrar_ventana=True)
        self.assertEqual(len(eventos), 1)
        self.assertEqual(invalidas, 1)

    def test_cierre_anterior_al_alta_del_run_nuevo_no_se_toma_como_su_cierre(self):
        """When the same handle closed an older run for the same intent before starting a new run, the new run must stay open."""
        def editar(ms):
            old_alta = {
                "id": "m_old_alta", "run_id": "run_old", "delivery_contract": "current_delivery",
                "from_handle": "term_orq_1", "to_handle": "run:run_sup",
                "subject": "alta: intent/demo/intent.md",
                "body": f"proyecto: {self.worktree} · rama: feat/demo · run: run_old · perfil: claude",
                "type": "status", "priority": "normal", "thread_id": None, "payload": None,
                "read": 1, "sequence": 1, "created_at": "2026-12-14T09:00:00Z", "delivered_at": "2026-12-14T09:00:00Z",
            }
            old_cierre = {
                "id": "m_old_cierre", "run_id": "run_other_tag", "delivery_contract": "current_delivery",
                "from_handle": "term_orq_1", "to_handle": "run:run_sup",
                "subject": "cierre: intent/demo/intent.md",
                "body": "resultado: terminado · old1234",
                "type": "status", "priority": "normal", "thread_id": None, "payload": None,
                "read": 1, "sequence": 2, "created_at": "2026-12-14T09:30:00Z", "delivered_at": "2026-12-14T09:30:00Z",
            }
            ms[:] = [m for m in ms if m["id"] != "msg_cierre_demo"]
            ms.insert(0, old_cierre)
            ms.insert(0, old_alta)

        self._mensajes(editar)
        ahora = datetime(2026, 12, 14, 10, 30, tzinfo=timezone.utc)
        _, modelo = self._modelo("demo", ahora=ahora)
        self.assertEqual(modelo["run_id"], "run_demo")
        self.assertEqual(modelo["estado"], "abierto")

    # ── COVERAGE / INVARIANTS THAT SHOULD HOLD ────────────────────────────────

    def test_fases_archivado_y_reabierto_con_diff_renames_true_y_false(self):
        """Archiving and reopening an intent preserves original acceptance dates under both diff.renames=true and false."""
        fechas_esperadas = [
            datetime(2026, 12, 14, 10, 0, 30, tzinfo=timezone.utc),
            datetime(2026, 12, 14, 10, 3, 15, tzinfo=timezone.utc),
            datetime(2026, 12, 14, 10, 4, 30, tzinfo=timezone.utc),
        ]
        (self.worktree / "intent/archivo").mkdir()
        self._git(self.worktree, "mv", "intent/demo", "intent/archivo/demo")
        self._git(self.worktree, "commit", "-qm", "archive demo", date="2026-12-14T10:06:00Z")
        self._git(self.worktree, "mv", "intent/archivo/demo", "intent/demo")
        self._git(self.worktree, "commit", "-qm", "reopen demo", date="2026-12-14T10:08:00Z")

        for valor in ("true", "false"):
            with self.subTest(diff_renames=valor):
                self._git(self.repo, "config", "diff.renames", valor)
                _, m = self._modelo()
                self.assertEqual([f["estado"] for f in m["fases"][:3]], ["aceptada"] * 3)
                self.assertEqual([f["fecha"] for f in m["fases"][:3]], fechas_esperadas)

    def test_fases_archivado_reabierto_como_borrador_y_reaceptado_con_diff_renames_true_y_false(self):
        """Reopening an archived intent back to borrador and reaccepting it uses the new acceptance date under both diff.renames settings."""
        (self.worktree / "intent/archivo").mkdir()
        self._git(self.worktree, "mv", "intent/demo", "intent/archivo/demo")
        self._git(self.worktree, "commit", "-qm", "archive demo", date="2026-12-14T10:06:00Z")
        self._git(self.worktree, "mv", "intent/archivo/demo", "intent/demo")
        (self.worktree / "intent/demo/plan.md").write_text("# Plan\nEstado: borrador\n", encoding="utf-8")
        self._git(self.worktree, "add", "intent/demo/plan.md")
        self._git(self.worktree, "commit", "-qm", "reopen demo as draft", date="2026-12-14T10:08:00Z")
        (self.worktree / "intent/demo/plan.md").write_text("# Plan\nEstado: aceptado\n", encoding="utf-8")
        self._git(self.worktree, "add", "intent/demo/plan.md")
        self._git(self.worktree, "commit", "-qm", "reaccept plan", date="2026-12-14T10:09:00Z")

        for valor in ("true", "false"):
            with self.subTest(diff_renames=valor):
                self._git(self.repo, "config", "diff.renames", valor)
                _, m = self._modelo()
                self.assertEqual(m["fases"][0]["fecha"], datetime(2026, 12, 14, 10, 0, 30, tzinfo=timezone.utc))
                self.assertEqual(m["fases"][1]["fecha"], datetime(2026, 12, 14, 10, 3, 15, tzinfo=timezone.utc))
                self.assertEqual(m["fases"][2]["fecha"], datetime(2026, 12, 14, 10, 9, 0, tzinfo=timezone.utc))

    def test_fases_con_diff_noprefix_true(self):
        """User git config diff.noprefix=true must not break phase detection."""
        self._git(self.repo, "config", "diff.noprefix", "true")
        _, m = self._modelo()
        self.assertEqual([f["estado"] for f in m["fases"][:3]], ["aceptada"] * 3)

    def test_tiempos_suman_duracion_con_entradas_generadas(self):
        """Property test: across 200 generated timelines with overlapping/replaced/voided questions, equal clocks and post-close notices, the four buckets sum to duracion_s."""
        traza = _cargar_traza()
        rng = random.Random(20261226)
        base = datetime(2026, 12, 14, 10, 0, 0, tzinfo=timezone.utc)

        for trial in range(200):
            dur_s = rng.choice([0, 0, 1, 2, 5, 17, 60, 3599, 86400]) if trial < 40 else rng.randint(0, 7200)
            sub_ini = rng.choice([0, 0, 0.25, 0.5, 0.9])
            sub_fin = rng.choice([0, 0, 0.1, 0.4, 0.75])
            t_ini = base.timestamp() + sub_ini
            t_fin = t_ini + dur_s + sub_fin

            def rand_iv():
                a = t_ini + rng.uniform(-300, dur_s + 300)
                b = a + rng.choice([0, rng.uniform(0, 600)])
                return (a, b)

            trab = [rand_iv() for _ in range(rng.randint(0, 6))]
            preg = [(*rand_iv(), rng.choice(["Denis", "sin atribuir", "anulada"])) for _ in range(rng.randint(0, 8))]
            quiet = [(*rand_iv(), rng.choice(["retenido", "avisado"])) for _ in range(rng.randint(0, 8))]
            est = [rand_iv() for _ in range(rng.randint(0, 4))]

            rep = traza._particionar_tiempo(t_ini, t_fin, trab, preg, quiet, est)
            cuatro = [rep["trabajando"], rep["pregunta_abierta"], rep["agente_quieto"], rep["sin_causa"]]
            for v in cuatro:
                self.assertIsInstance(v, int, f"trial {trial}")
                self.assertGreaterEqual(v, 0, f"trial {trial}")
            self.assertEqual(sum(cuatro), rep["total"], f"trial {trial}: {rep}")
            self.assertEqual(rep["pregunta_denis"] + rep["pregunta_sin_atribuir"], rep["pregunta_abierta"], f"trial {trial}")
            self.assertEqual(rep["quieto_retenido"] + rep["quieto_avisado"], rep["agente_quieto"], f"trial {trial}")

    def test_modelo_completo_preguntas_superpuestas_reemplazadas_anuladas_relojes_iguales_y_avisos_post_cierre(self):
        """Full model: overlapping, replaced, voided questions, equal timestamps and post-close notices keep exact sum and never extend duracion_s."""
        base = datetime(2026, 12, 14, 10, 0, 0, tzinfo=timezone.utc)
        cierre = base + timedelta(minutes=30)

        def mk(mid, de, para, asunto, cuerpo, creado, seq, thread_id=None, delivered=None):
            return {
                "id": mid, "run_id": "run_demo", "delivery_contract": "current_delivery",
                "from_handle": de, "to_handle": para, "subject": asunto, "body": cuerpo,
                "type": "status", "priority": "normal", "thread_id": thread_id, "payload": None,
                "read": 1, "sequence": seq,
                "created_at": _iso(creado),
                "delivered_at": _iso(delivered) if delivered is not None else None,
            }

        mensajes = [
            mk("m_alta", "term_orq", "run:run_sup", "alta: intent/demo/intent.md",
               f"proyecto: {self.worktree} · rama: feat/demo · run: run_demo · perfil: claude",
               base, 1, delivered=base),
            # Overlapping questions: q1 (replaced by q2), q2 (answered), q3 (voided), q4 (same clock as closure)
            mk("m_q1", "term_orq", "run:run_sup", "pregunta: secret_q1?", "opciones: a) si · b) no",
               base + timedelta(minutes=2), 2, delivered=base + timedelta(minutes=2)),
            mk("m_q2", "term_orq", "run:run_sup", "pregunta: secret_q2? (reemplaza a m_q1)", "opciones: a) si · b) no",
               base + timedelta(minutes=5), 3, delivered=base + timedelta(minutes=5)),
            mk("m_re_q2", "term_sup", "term_orq", "Re: pregunta: secret_q2?", "a) secret_ans_q2",
               base + timedelta(minutes=12), 4, thread_id="m_q2", delivered=base + timedelta(minutes=12)),
            mk("m_q3", "term_orq", "run:run_sup", "pregunta: secret_q3?", "opciones: a) x · b) y",
               base + timedelta(minutes=10), 5, delivered=base + timedelta(minutes=10)),
            mk("m_anula_q3", "term_orq", "run:run_sup", "decisión: m_q3", "anulada: secret_void_q3",
               base + timedelta(minutes=15), 6, delivered=base + timedelta(minutes=15)),
            mk("m_q4", "term_orq", "run:run_sup", "pregunta: secret_q4?", "opciones: a) x · b) y",
               cierre, 7, delivered=cierre),
            mk("m_cierre", "term_orq", "run:run_sup", "cierre: intent/demo/intent.md",
               "resultado: terminado · secret_close_body",
               cierre, 8, delivered=cierre),
            # Post-close notices and replies must not extend duration or leak
            mk("m_post_aviso", "term_sup", "term_orq", "aviso: secret_post_subj", "secret_post_body",
               cierre + timedelta(hours=2), 9, delivered=cierre + timedelta(hours=3)),
            mk("m_post_re", "term_sup", "term_orq", "Re: pregunta: secret_q4?", "a) secret_post_ans",
               cierre + timedelta(hours=1), 10, thread_id="m_q4", delivered=cierre + timedelta(hours=1)),
        ]
        (self.fix_dir / "inbox.json").write_text(json.dumps({
            "id": "fix", "ok": True, "result": {"messages": mensajes, "count": len(mensajes)},
        }), encoding="utf-8")
        (self.fix_dir / "task-list-run_demo.json").write_text(
            json.dumps({"id": "t", "ok": True, "result": {"tasks": []}}), encoding="utf-8"
        )
        (self.fix_dir / "worker-list-run_demo.json").write_text(
            json.dumps({"id": "w", "ok": True, "result": {
                "workers": [], "page": {"limit": 100, "total": 0, "hasMore": False, "nextCursor": None},
            }}), encoding="utf-8"
        )

        res = self._correr_traza("intent/demo/intent.md", "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        t = data["tiempos"]
        self.assertEqual(data["duracion_s"], 1800)
        self.assertEqual(t["trabajando_s"] + t["respuesta_s"] + t["quieto_s"] + t["sin_causa_s"], data["duracion_s"])
        for secret in (
            "secret_q1", "secret_q2", "secret_ans_q2", "secret_q3", "secret_void_q3",
            "secret_q4", "secret_close_body", "secret_post_subj", "secret_post_body", "secret_post_ans",
        ):
            self.assertNotIn(secret, res.stdout)
            self.assertNotIn(secret, res.stderr)

    def test_senuelos_en_asuntos_cuerpos_respuestas_cierres_y_errores(self):
        """No decoy from subjects, bodies, answers, decisions, closures, worker_done or respuestas.jsonl may appear in JSON stdout or stderr."""
        senuelos = [
            "SNL_SUBJ_Q_101", "SNL_BODY_Q_102", "SNL_RE_SUBJ_103", "SNL_RE_BODY_104",
            "SNL_DEC_BODY_105", "SNL_AVISO_SUBJ_106", "SNL_AVISO_BODY_107",
            "SNL_CIERRE_BODY_108", "SNL_WDONE_BODY_109", "SNL_RESP_FILE_110",
        ]
        def editar(ms):
            for m in ms:
                if m["id"] == "msg_q1":
                    m["subject"] = "pregunta: SNL_SUBJ_Q_101?"
                    m["body"] = "SNL_BODY_Q_102"
                elif m["id"] == "msg_re_1":
                    m["subject"] = "Re: SNL_RE_SUBJ_103"
                    m["body"] = "a) SNL_RE_BODY_104"
                elif m["id"] == "msg_cierre_demo":
                    m["body"] = "resultado: terminado · SNL_CIERRE_BODY_108"
            ms.append(dict(ms[3], id="m_dec", thread_id=None, subject="decisión: msg_q1", body="SNL_DEC_BODY_105"))
            ms.append(dict(ms[3], id="m_av", thread_id=None, subject="SNL_AVISO_SUBJ_106", body="SNL_AVISO_BODY_107"))
            ms.append(dict(ms[3], id="m_wd", type="worker_done", thread_id=None, subject="done", body="SNL_WDONE_BODY_109"))

        self._mensajes(editar)
        sup_dir = self.repo / ".git/supervisar"
        (sup_dir / "respuestas.jsonl").write_text(
            json.dumps({"msg_id": "msg_q1", "canal": "telegram", "texto": "SNL_RESP_FILE_110"}) + "\n",
            encoding="utf-8",
        )
        res = self._correr_traza("intent/demo/intent.md", "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        for s in senuelos:
            self.assertNotIn(s, res.stdout)
            self.assertNotIn(s, res.stderr)

    def test_relanzamiento_en_la_misma_terminal_y_en_otra_suma_cada_consumo_una_vez(self):
        ruta = self.fix_dir / "worker-list-run_demo.json"
        datos = json.loads(ruta.read_text())
        workers = datos["result"]["workers"]
        for dispatch, handle in (("misma", "term_w1"), ("otra", "term_ant")):
            workers.append(dict(workers[0], dispatchId=dispatch, agentTerminalHandle=handle,
                                dispatchStatus="failed", workerState="stopped",
                                projection={"outcome": "stopped"}))
            (self.fix_dir / f"{dispatch}.json").write_text(json.dumps({
                "dispatchedAt": "2026-12-14T10:05:00Z", "completedAt": "2026-12-14T10:05:05Z",
            }))
        datos["result"]["page"]["total"] = 3
        ruta.write_text(json.dumps(datos))
        (self.otel_dir / "2026-12-14.jsonl").write_text("".join(
            json.dumps({
                "recibido": "2026-12-14T10:06:00Z", "senal": "metrics", "servicio": "codex_exec",
                "recurso": {"orca.terminal.handle": handle}, "nombre": "codex.turn.token_usage",
                "inicio": None, "fin": "2026-12-14T10:06:00Z", "valor": None,
                "atributos": {"model": "gpt-6.2-sol", "input_token_count": entrada,
                              "cached_token_count": 0, "output_token_count": 10},
            }) + "\n"
            for handle, entrada in (("term_w1", 100), ("term_ant", 300))
        ), encoding="utf-8")
        _, m = self._modelo()
        worker = next(a for a in m["agentes"] if a["rol"] == "worker")
        self.assertEqual((worker["consumo"]["entrada"], worker["consumo"]["salida"]), (400, 20))
        self.assertFalse(worker["consumo"]["parcial"])

    def test_run_not_found_en_una_sola_lectura_no_filtra_el_dispatch_como_titulo(self):
        for fuente in ("task-list", "worker-list"):
            with self.subTest(fuente=fuente):
                ruta = self.fix_dir / f"{fuente}-run_demo.json"
                guardado = ruta.read_text()
                ruta.unlink()
                res = self._correr_traza("intent/demo/intent.md", "--json")
                ruta.write_text(guardado)
                self.assertEqual(res.returncode, 0, res.stderr)
                datos = json.loads(res.stdout)
                self.assertEqual((datos["incompleto"], datos["consumo"]["parcial"]), (True, True))
                for agente in datos["agentes"]:
                    self.assertFalse((agente["titulo"] or "").startswith("ctx_"), agente["titulo"])

    def test_las_cabeceras_aceptadas_del_repo_siguen_contando(self):
        regex = _cargar_traza()._ESTADO_ACEPTADO_RE
        intents = TESTS.parent.parent / "intent"
        if not intents.is_dir():
            self.skipTest("el espejo de la carpeta no trae los intents del monorepo")
        cabeceras = [
            linea
            for ruta in intents.rglob("*.md") if ruta.name in ("intent.md", "spec.md", "plan.md")
            for linea in ruta.read_text(encoding="utf-8").splitlines()[:5]
            if linea.startswith(("Estado:", "Autor:")) and "Estado: aceptado" in linea
        ]
        self.assertGreater(len(cabeceras), 50)
        self.assertEqual([c for c in cabeceras if not regex.match("+" + c)], [])


if __name__ == "__main__":
    unittest.main()
