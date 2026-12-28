import contextlib
from datetime import timedelta
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

TESTS = Path(__file__).resolve().parent
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

import test_guardia  # noqa: E402

GUARDIA = test_guardia.GUARDIA
ESTADO = test_guardia.ESTADO
SERVICE_UNIT = test_guardia.SERVICE_UNIT
def _gt():
    return test_guardia.GuardiaTest


def _cargar_guardia(nombre="guardia_adv_mod"):
    loader = importlib.machinery.SourceFileLoader(nombre, str(GUARDIA))
    spec = importlib.util.spec_from_loader(nombre, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def _cargar_estado(nombre="estado_adv_mod"):
    loader = importlib.machinery.SourceFileLoader(nombre, str(ESTADO))
    spec = importlib.util.spec_from_loader(nombre, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


class GuardiaAdversarioTest(unittest.TestCase):
    def setUp(self):
        _gt().setUp(self)

    # Delegación mínima a los dobles de GuardiaTest sin re-ejecutar sus tests.
    def _init_repo(self, *a, **kw): return _gt()._init_repo(self, *a, **kw)
    _estado_report = staticmethod(test_guardia.GuardiaTest._estado_report)
    def _write_orca_state(self, *a, **kw): return _gt()._write_orca_state(self, *a, **kw)
    def _write_estado_state(self, *a, **kw): return _gt()._write_estado_state(self, *a, **kw)
    def _install_fake_commands(self, *a, **kw): return _gt()._install_fake_commands(self, *a, **kw)
    def _env(self, *a, **kw): return _gt()._env(self, *a, **kw)
    def _run(self, *a, **kw): return _gt()._run(self, *a, **kw)
    def _advance(self, *a, **kw): return _gt()._advance(self, *a, **kw)
    def _orca_calls(self, *a, **kw): return _gt()._orca_calls(self, *a, **kw)
    def _notify_calls(self, *a, **kw): return _gt()._notify_calls(self, *a, **kw)
    def _systemd_calls(self, *a, **kw): return _gt()._systemd_calls(self, *a, **kw)
    def _claude_calls(self, *a, **kw): return _gt()._claude_calls(self, *a, **kw)
    _evento = staticmethod(test_guardia.GuardiaTest._evento)
    def _envios(self, *a, **kw): return _gt()._envios(self, *a, **kw)
    def _asuntos(self, *a, **kw): return _gt()._asuntos(self, *a, **kw)
    def _pasada(self, *a, **kw): return _gt()._pasada(self, *a, **kw)
    def _guardado(self, *a, **kw): return _gt()._guardado(self, *a, **kw)
    def _caida_alpha(self, *a, **kw): return _gt()._caida_alpha(self, *a, **kw)

    def _dos_proyectos_vivos(self):
        gamma = self._init_repo("gamma", with_run=True, terminal="term_sup_gamma")
        cdir_a = str((self.alpha / ".git").resolve())
        cdir_g = str((gamma / ".git").resolve())
        self._write_orca_state(
            ok=True,
            repos=[
                {"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"},
                {"id": "repo_gamma", "path": str(gamma), "displayName": "gamma", "kind": "git"},
            ],
            terminals=[
                {"handle": "term_sup_alpha", "worktreePath": str(self.alpha), "verdict": "live"},
                {"handle": "term_sup_gamma", "worktreePath": str(gamma), "verdict": "live"},
            ],
        )
        self._write_estado_state({
            str(self.alpha): {"ok": True, "report": self._estado_report("alpha", orchestrators=[
                {"run": "run_a1", "intent": "intent/a/intent.md", "branch": "feat/a",
                 "progress": "1/2", "status": "vivo", "paused": False, "open": True},
            ])},
            str(gamma): {"ok": True, "report": self._estado_report("gamma", orchestrators=[
                {"run": "run_g1", "intent": "intent/g/intent.md", "branch": "feat/g",
                 "progress": "1/2", "status": "vivo", "paused": False, "open": True},
            ])},
        })
        return gamma, cdir_a, cdir_g

    def _init_worktree(self, repo, name, branch):
        wt = self.base / "repos" / name
        subprocess.run(
            ["git", "-C", str(repo), "worktree", "add", "-qb", branch, str(wt)],
            check=True,
        )
        return wt

    # --- Casos que encontró la revisión adversaria ---

    def test_reinicio_avisa_tambien_al_proyecto_que_orca_no_lista(self):
        """El run se lee del disco: que Orca no liste un proyecto no le quita el aviso."""
        gamma, cdir_a, cdir_g = self._dos_proyectos_vivos()
        self._pasada()

        self.boot_id_file.write_text("boot-2\n", encoding="utf-8")
        self._write_orca_state(ok=False)
        self._pasada()

        # Orca vuelve pero omite gamma temporalmente; gamma conserva supervisar/run en disco.
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[{"handle": "term_sup_alpha", "worktreePath": str(self.alpha), "verdict": "live"}],
        )
        self._pasada()

        # Orca vuelve a listar gamma en la pasada siguiente.
        self._write_orca_state(
            ok=True,
            repos=[
                {"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"},
                {"id": "repo_gamma", "path": str(gamma), "displayName": "gamma", "kind": "git"},
            ],
            terminals=[
                {"handle": "term_sup_alpha", "worktreePath": str(self.alpha), "verdict": "live"},
                {"handle": "term_sup_gamma", "worktreePath": str(gamma), "verdict": "live"},
            ],
        )
        self._pasada()

        destinos = [c[c.index("--to") + 1] for c in self._envios()
                    if c[c.index("--subject") + 1].startswith("pregunta: Reinicio")]
        self.assertIn("run:run_sup_gamma", destinos)
        self.assertTrue((gamma / ".git" / "supervisar" / "run").is_file())

    def test_episodio_recuperado_no_degrada_la_pasada_por_un_fallo_previo(self):
        """Lo recuperado antes del reintento ya no tiene envío pendiente que pueda fallar."""
        ep_orq = f"orquestador:{self.alpha.resolve()}:run_a1"
        self._write_estado_state(self._caida_alpha())
        (self.base / "send_mode.txt").write_text("fail", encoding="utf-8")
        ev1 = self._pasada()
        self.assertEqual(ev1["code"], "orca_aviso_failed")

        # En la pasada 2 run_a1 ya se recuperó; no se intenta ningún send para ese episodio.
        self._write_estado_state({
            str(self.alpha.resolve()): {"ok": True, "report": self._estado_report("alpha", orchestrators=[
                {"run": "run_a1", "intent": "intent/feat-a/intent.md", "branch": "feat/a",
                 "progress": "1/2", "status": "vivo", "paused": False, "open": True},
            ])},
        })
        (self.base / "send_mode.txt").write_text("ok", encoding="utf-8")
        (self.logs_dir / "orca.jsonl").unlink(missing_ok=True)
        ev2 = self._pasada()
        self.assertEqual(self._envios(), [])
        self.assertNotIn(ep_orq, self._guardado()["episodios"])
        self.assertEqual(
            ev2["outcome"], "success",
            f"pasada sin errores ni envíos quedó degradada ({ev2['code']}) por episodio ya recuperado",
        )

    # --- Tests que matan mutaciones sobrevivientes ---

    def test_mut_validar_estado_rechaza_episodio_no_dict_y_orca_mixto(self):
        self._pasada()
        base = self._guardado()
        casos = [
            ("episodio_no_dict", "no-es-dict"),
            ("orca_mixto_invalido", {
                "kind": "reinicio", "projects": ["alpha"], "project_paths": [], "common_dirs": [],
                "message": "x", "opened_at": "2026-12-20T15:00:00Z",
                "push": {"status": "requested", "attempts": 1, "push_id": "p_1", "spawned_at": 1, "reason": None},
                "orca": {"/valid/.git": "pending", "/bad/.git": 123},
            }),
        ]
        for nombre, ep_val in casos:
            with self.subTest(nombre):
                roto = json.loads(json.dumps(base))
                roto["episodios"]["reinicio:boot-1"] = ep_val
                crudo = json.dumps(roto).encode("utf-8")
                (self.control_dir / "guardia.json").write_bytes(crudo)
                res = self._run()
                self.assertEqual(res.returncode, 1, res.stderr)
                ev = self._evento(res.stderr)
                self.assertEqual(ev["code"], "invalid_guardia_state")
                self.assertEqual((self.control_dir / "guardia.json").read_bytes(), crudo)

    def test_mut_reconciliar_envios_sent_false_legado_y_reason_por_defecto(self):
        mod = _cargar_guardia("guardia_reconciliar_mod")
        cdir_a = str((self.alpha / ".git").resolve())
        envios_dir = self.control_dir / "guardia-envios"
        envios_dir.mkdir(exist_ok=True)
        for nombre, payload, esperado_status, esperado_reason in (
            ("sent_false", {"id": "p_1", "sent": False}, "retry_needed", "not_sent"),
            ("req_true_sin_reason", {"id": "p_2", "requested": True}, "requested", "mobile_push_requested"),
            ("req_false_sin_reason", {"id": "p_3", "requested": False, "reason": ""}, "retry_needed", "not_sent"),
        ):
            with self.subTest(nombre):
                pid = payload["id"]
                (envios_dir / f"{pid}.json").write_text(json.dumps(payload), encoding="utf-8")
                state = {
                    "episodios": {
                        "reinicio:boot-1": {
                            "kind": "reinicio", "projects": ["alpha"],
                            "project_paths": [str(self.alpha.resolve())],
                            "common_dirs": [cdir_a], "message": "x", "opened_at": "2026-12-20T15:00:00Z",
                            "push": {"status": "pending", "attempts": 1, "push_id": pid,
                                     "spawned_at": self.clock.timestamp(), "reason": None},
                            "orca": {cdir_a: "accepted"},
                        }
                    },
                    "avisos_sin_entregar": [],
                }
                mod._reconciliar_envios(state, self.control_dir, self.clock.timestamp(), "2026-12-20T15:00:00Z")
                push = state["episodios"]["reinicio:boot-1"]["push"]
                self.assertEqual(push["status"], esperado_status)
                self.assertEqual(push["reason"], esperado_reason)

    def test_mut_supervisor_y_estado_episodios_mandan_pregunta_orca(self):
        cdir_a = str((self.alpha / ".git").resolve())
        # Supervisor caído con run_a1 vivo (sin orquestador caído).
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[],
        )
        ev1 = self._pasada()
        ep_sup = f"supervisor:{self.alpha.resolve()}"
        self.assertEqual(ev1["orca_avisos"][ep_sup], {cdir_a: "accepted"})
        self.assertIn("pregunta: alpha: supervisor caído", self._asuntos())

        # Estado fallando dos veces -> episodio estado:<pkey> también manda por Orca.
        (self.control_dir / "guardia.json").unlink()
        (self.logs_dir / "orca.jsonl").unlink(missing_ok=True)
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[{"handle": "term_sup_alpha", "worktreePath": str(self.alpha), "verdict": "live"}],
        )
        self._write_estado_state({str(self.alpha.resolve()): {"ok": False}})
        self._pasada()
        ev2 = self._pasada()
        ep_est = f"estado:{self.alpha.resolve()}"
        self.assertEqual(ev2["orca_avisos"][ep_est], {cdir_a: "accepted"})
        self.assertIn("pregunta: alpha: no se pudo leer el estado", self._asuntos())

    def test_mut_reinicio_con_push_undelivered_se_retira_si_orca_termina(self):
        self._pasada()
        cdir_a = str((self.alpha / ".git").resolve())
        data = self._guardado()
        data["episodios"]["reinicio:boot-1"] = {
            "kind": "reinicio", "projects": ["alpha"], "project_paths": [str(self.alpha.resolve())],
            "common_dirs": [cdir_a], "message": "Reinicio de la PC con trabajo abierto en: alpha",
            "opened_at": "2026-12-20T15:00:00Z",
            "push": {"status": "undelivered", "attempts": 2, "push_id": "p_1",
                     "spawned_at": self.clock.timestamp(), "reason": "not_sent"},
            "orca": {cdir_a: "pending"},
        }
        (self.control_dir / "guardia.json").write_text(json.dumps(data), encoding="utf-8")
        ev = self._pasada()
        self.assertEqual(ev["orca_avisos"]["reinicio:boot-1"], {cdir_a: "accepted"})
        self.assertEqual(ev["episodios_activos"], 0)
        self.assertNotIn("reinicio:boot-1", self._guardado()["episodios"])

    def test_mut_sin_supervisor_vuelve_a_pending_ante_error_lectura(self):
        self._pasada()
        cdir_a = str((self.alpha / ".git").resolve())
        run_file = self.alpha / ".git" / "supervisar" / "run"
        run_file.write_text("invalido\n", encoding="utf-8")
        data = self._guardado()
        data["episodios"]["reinicio:boot-1"] = {
            "kind": "reinicio", "projects": ["alpha"], "project_paths": [str(self.alpha.resolve())],
            "common_dirs": [cdir_a], "message": "Reinicio de la PC con trabajo abierto en: alpha",
            "opened_at": "2026-12-20T15:00:00Z",
            "push": {"status": "requested", "attempts": 1, "push_id": "p_1",
                     "spawned_at": self.clock.timestamp(), "reason": "mobile_push_requested"},
            "orca": {cdir_a: "sin_supervisor"},
        }
        (self.control_dir / "guardia.json").write_text(json.dumps(data), encoding="utf-8")
        ev = self._pasada()
        self.assertEqual(ev["orca_avisos"]["reinicio:boot-1"], {cdir_a: "pending"})
        self.assertIn("reinicio:boot-1", self._guardado()["episodios"])
        self.assertEqual(self._guardado()["episodios"]["reinicio:boot-1"]["orca"][cdir_a], "pending")

    def test_mut_git_caido_igual_manda_el_aviso(self):
        self._pasada()
        cdir_a = str((self.alpha / ".git").resolve())
        data = self._guardado()
        data["episodios"]["reinicio:boot-1"] = {
            "kind": "reinicio", "projects": ["alpha"], "project_paths": [str(self.alpha.resolve())],
            "common_dirs": [cdir_a], "message": "Reinicio de la PC con trabajo abierto en: alpha",
            "opened_at": "2026-12-20T15:00:00Z",
            "push": {"status": "requested", "attempts": 1, "push_id": "p_1",
                     "spawned_at": self.clock.timestamp(), "reason": "mobile_push_requested"},
            "orca": {cdir_a: "pending"},
        }
        (self.control_dir / "guardia.json").write_text(json.dumps(data), encoding="utf-8")
        mod = _cargar_guardia("guardia_control_err_mod")
        with patch.object(mod.control, "carpeta", side_effect=mod.control.ControlError("leer git", "git_failed", "fallo")):
            env = self._env()
            with patch.dict(os.environ, env, clear=False), \
                 contextlib.redirect_stdout(io.StringIO()), \
                 contextlib.redirect_stderr(io.StringIO()):
                rc = mod.main([])
        self.assertEqual(rc, 0)
        self.assertEqual([c[c.index("--to") + 1] for c in self._envios()], ["run:run_sup_alpha"])
        self.assertNotIn("reinicio:boot-1", self._guardado()["episodios"])

    def test_mut_truncated_conserva_orca_avisos_y_push_avisos_en_evento(self):
        self._write_estado_state(self._caida_alpha())
        (self.base / "send_mode.txt").write_text("fail", encoding="utf-8")
        self._pasada()
        ep_orq = f"orquestador:{self.alpha.resolve()}:run_a1"
        cdir_a = str((self.alpha / ".git").resolve())
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[],
            truncated_terminals=True,
        )
        ev = self._pasada()
        self.assertEqual(ev["code"], "truncated")
        self.assertEqual(ev["orca_avisos"][ep_orq], {cdir_a: "no_active_sender_terminal"})
        self.assertEqual(ev["push_avisos"][ep_orq], "requested")

    def test_mut_prioridad_estado_failed_antes_de_orca_aviso_failed(self):
        self._write_estado_state({str(self.alpha.resolve()): {"ok": False}})
        self._pasada()
        (self.base / "send_mode.txt").write_text("fail", encoding="utf-8")
        ev = self._pasada()
        self.assertEqual(ev["outcome"], "degraded")
        self.assertEqual(ev["code"], "estado_failed")
        self.assertIn(f"estado:{self.alpha.resolve()}", ev["orca_avisos"])

    def test_mut_reinicio_con_orca_pending_no_degrada(self):
        self._pasada()
        self.boot_id_file.write_text("boot-2\n", encoding="utf-8")
        self._write_orca_state(ok=False)
        ev = self._pasada()
        self.assertEqual(ev["outcome"], "success")
        self.assertEqual(ev["code"], "ok")
        self.assertEqual(ev["orca_avisos"]["reinicio:boot-2"], {str((self.alpha / ".git").resolve()): "pending"})

    # --- Pruebas de propiedades (secuencias aleatorias de pasadas) ---

    def test_prop_un_aviso_aceptado_por_episodio_proyecto_y_canal_y_retiro_reinicio(self):
        """Propiedad 1: con Orca listando los proyectos presentes, cada instancia de episodio
        emite como máximo 1 notify-send, 1 push inicial (+1 reintento si falla) y 1 send aceptado
        (sin contar reintentos tras TimeoutExpired, riesgo aceptado) por proyecto.
        Propiedad 2: ningún reinicio se retira mientras algún proyecto con supervisor tenga su
        aviso de Orca sin aceptar (sin cambios de boot_id en el medio)."""
        mod = _cargar_guardia("guardia_prop_mod")
        cdir_a = str((self.alpha / ".git").resolve())
        gamma = self._init_repo("gamma", with_run=True, terminal="term_sup_gamma")
        cdir_g = str((gamma / ".git").resolve())
        proyectos_cfg = {
            "alpha": {"path": self.alpha, "cdir": cdir_a, "run": "run_sup_alpha", "term": "term_sup_alpha", "orq": "run_a1"},
            "gamma": {"path": gamma, "cdir": cdir_g, "run": "run_sup_gamma", "term": "term_sup_gamma", "orq": "run_g1"},
        }
        run_to_cdir = {info["run"]: info["cdir"] for info in proyectos_cfg.values()}

        for seed in range(25):
            rng = random.Random(seed)
            with tempfile.TemporaryDirectory() as td:
                cdir_ctl = Path(td) / "ctl"
                cdir_ctl.mkdir()
                boot_file = Path(td) / "boot_id"
                boot_num = 1
                boot_file.write_text(f"boot-{boot_num}\n", encoding="utf-8")

                # Reset supervisar/run files on both repos.
                for info in proyectos_cfg.values():
                    (info["path"] / ".git" / "supervisar" / "run").write_text(info["run"] + "\n", encoding="utf-8")

                estado_mundo = {
                    "orca": "ok",
                    "proj": {
                        "alpha": {"run": "ok", "sup_live": True, "orq": "vivo", "estado_ok": True},
                        "gamma": {"run": "ok", "sup_live": True, "orq": "vivo", "estado_ok": True},
                    },
                    "send_mode": {"alpha": "ok", "gamma": "ok"},
                }
                # Contadores por instancia de episodio (ep_key, apertura_idx).
                apertura = {}
                activo_idx = {}
                notify_por_inst = {}
                push_por_inst = {}
                accepted_por_inst_cdir = {}
                timeout_previo = set()
                push_seq = 0
                push_owner = {}
                push_resultados = {}
                now_ts = 1_700_000_000.0
                asunto_actual = {}

                def fake_orca_json(args, key, limit=None):
                    if estado_mundo["orca"] == "down":
                        return None, "orca_down"
                    if estado_mundo["orca"] == "truncated" and key == "terminals":
                        return None, "truncated"
                    if key == "repos":
                        return [
                            {"id": f"repo_{n}", "path": str(i["path"]), "displayName": n, "kind": "git"}
                            for n, i in proyectos_cfg.items()
                        ], None
                    terms = [
                        {"handle": i["term"], "worktreePath": str(i["path"]), "verdict": "live"}
                        for n, i in proyectos_cfg.items()
                        if estado_mundo["proj"][n]["sup_live"]
                    ]
                    return terms, None

                def fake_estado_json(project_path, estado_bin):
                    name = project_path.name
                    cfg = estado_mundo["proj"][name]
                    if not cfg["estado_ok"]:
                        return None, "estado_failed"
                    info = proyectos_cfg[name]
                    orchs, caidos = [], []
                    if cfg["orq"] in ("vivo", "caido"):
                        orchs.append({
                            "run": info["orq"], "intent": f"intent/{name}/intent.md", "branch": f"feat/{name}",
                            "progress": "1/2", "status": "vivo" if cfg["orq"] == "vivo" else "sin sesiones y sin cierre",
                            "paused": False, "open": True,
                        })
                    if cfg["orq"] == "caido":
                        caidos.append({
                            "run": info["orq"], "msg_id": "msg_1", "created_at": "2026-12-20T14:55:00Z",
                            "session": "s1", "profile": "claude", "worktree": str(info["path"]),
                            "status": "inactive", "intent": f"intent/{name}/intent.md", "questions": [],
                        })
                    return _gt()._estado_report(name, orchestrators=orchs, caidos=caidos), None

                def fake_notify(title, body):
                    notify_por_inst[body] = notify_por_inst.get(body, 0) + 1
                    return True

                def fake_spawn(control_dir, push_id, mensaje, workdir):
                    nonlocal push_seq
                    push_seq += 1
                    push_owner[push_id] = mensaje
                    push_por_inst[mensaje] = push_por_inst.get(mensaje, 0) + 1
                    # Programa resultado para una pasada futura.
                    push_resultados[push_id] = rng.choice(["requested", "not_sent", "legacy_sent", "pending"])
                    return True, None

                def fake_send(run, term, asunto, cuerpo):
                    cdir = run_to_cdir[run]
                    name = Path(cdir).parent.name
                    mode = estado_mundo["send_mode"][name]
                    # Encontrar la instancia activa por asunto.
                    key_inst = asunto_actual.get((asunto, cdir))
                    if mode == "timeout":
                        if key_inst is not None:
                            timeout_previo.add((key_inst, cdir))
                        return "TimeoutExpired"
                    if mode == "fail":
                        return "no_active_sender_terminal"
                    if mode == "nested":
                        return "RecursionError"
                    if key_inst is not None:
                        prev = accepted_por_inst_cdir.get((key_inst, cdir), 0)
                        if (key_inst, cdir) not in timeout_previo:
                            self.assertEqual(prev, 0, f"seed={seed}: duplicado aceptado para {key_inst} en {name}")
                        accepted_por_inst_cdir[(key_inst, cdir)] = prev + 1
                    return None

                for step in range(25):
                    now_ts += 180.0
                    # Actualizar mundo al azar.
                    prev_boot = boot_num
                    # No cambiamos boot_id con un reinicio aún pendiente (falla aparte ya cubierta).
                    gpath = cdir_ctl / "guardia.json"
                    estado_prev = json.loads(gpath.read_text(encoding="utf-8")) if gpath.exists() else None
                    hay_reinicio_pend = bool(estado_prev and any(k.startswith("reinicio:") for k in estado_prev["episodios"]))
                    if not hay_reinicio_pend and rng.random() < 0.15:
                        boot_num += 1
                        boot_file.write_text(f"boot-{boot_num}\n", encoding="utf-8")
                    estado_mundo["orca"] = rng.choices(["ok", "down", "truncated"], weights=[0.7, 0.2, 0.1])[0]
                    for name, info in proyectos_cfg.items():
                        pc = estado_mundo["proj"][name]
                        pc["run"] = rng.choices(["ok", "missing", "invalid"], weights=[0.75, 0.15, 0.1])[0]
                        run_file = info["path"] / ".git" / "supervisar" / "run"
                        if pc["run"] == "ok":
                            run_file.write_text(info["run"] + "\n", encoding="utf-8")
                        elif pc["run"] == "missing":
                            run_file.unlink(missing_ok=True)
                        else:
                            run_file.write_text("invalido\n", encoding="utf-8")
                        pc["sup_live"] = rng.random() < 0.6
                        pc["orq"] = rng.choices(["vivo", "caido", "none"], weights=[0.4, 0.35, 0.25])[0]
                        pc["estado_ok"] = rng.random() < 0.85
                        estado_mundo["send_mode"][name] = rng.choices(
                            ["ok", "fail", "timeout", "nested"], weights=[0.5, 0.25, 0.15, 0.1]
                        )[0]

                    # Materializar resultados de push pendientes.
                    envios_dir = cdir_ctl / "guardia-envios"
                    if estado_prev:
                        for ep in estado_prev["episodios"].values():
                            pid = ep["push"].get("push_id")
                            res = push_resultados.get(pid)
                            if ep["push"]["status"] == "pending" and res and res != "pending":
                                envios_dir.mkdir(exist_ok=True)
                                payload = (
                                    {"id": pid, "sent": True, "reason": "mobile_push_requested"}
                                    if res == "legacy_sent"
                                    else {"id": pid, "requested": res == "requested", "reason": res}
                                )
                                (envios_dir / f"{pid}.json").write_text(json.dumps(payload), encoding="utf-8")

                    # Preparar mapa de instancias activas antes de correr la pasada.
                    prev_eps = dict(estado_prev["episodios"]) if estado_prev else {}
                    asunto_actual.clear()
                    for ep_key, ep in prev_eps.items():
                        inst = activo_idx.get(ep_key, (ep_key, 0))
                        for cdir in ep.get("orca", {}):
                            asunto_actual[(f"pregunta: {ep['message']}", cdir)] = inst

                    real_emit = mod._emitir_episodio
                    retirados_en_pasada = {}
                    nuevos_en_pasada = [0]
                    real_retirar = mod._reinicio_listo_para_retirar

                    def tracked_retirar(st, ep):
                        ok = real_retirar(st, ep)
                        if ok:
                            for ek, candidate in st["episodios"].items():
                                if candidate is ep:
                                    retirados_en_pasada[ek] = dict(ep.get("orca", {}))
                        return ok

                    def tracked_emit(ep_key, spec, st, cd, gp, nts, niso, nf):
                        idx = apertura.get(ep_key, 0) + 1
                        apertura[ep_key] = idx
                        nuevos_en_pasada[0] += 1
                        inst = (ep_key, idx)
                        activo_idx[ep_key] = inst
                        for cdir in spec.get("common_dirs", []):
                            asunto_actual[(f"pregunta: {spec['message']}", cdir)] = inst
                        notify_por_inst[inst] = 0
                        push_por_inst[inst] = 0
                        real_emit(ep_key, spec, st, cd, gp, nts, niso, nf)

                    out_err = io.StringIO()
                    with patch.object(mod, "_orca_json", side_effect=fake_orca_json), \
                         patch.object(mod, "_estado_json", side_effect=fake_estado_json), \
                         patch.object(mod, "_consultar_chequeos", return_value=None), \
                         patch.object(mod, "_enviar_notify_send", return_value=True) as mock_notify, \
                         patch.object(mod, "_lanzar_push_separado", side_effect=fake_spawn), \
                         patch.object(mod, "_enviar_al_supervisor", side_effect=fake_send), \
                         patch.object(mod, "_emitir_episodio", side_effect=tracked_emit), \
                         patch.object(mod, "_reinicio_listo_para_retirar", side_effect=tracked_retirar), \
                         patch.object(mod, "_log"), \
                         contextlib.redirect_stdout(io.StringIO()), \
                         contextlib.redirect_stderr(out_err):
                        rc = mod.main([
                            "--estado-dir", str(cdir_ctl),
                            "--boot-id-file", str(boot_file),
                            "--ahora", str(now_ts),
                        ])
                    self.assertEqual(rc, 0)

                    nuevo_estado = json.loads(gpath.read_text(encoding="utf-8"))
                    nuevo_eps = nuevo_estado["episodios"]
                    # Propiedad 1 (notify): una sola llamada notify-send por cada episodio nuevo (sin contar undelivered).
                    undel_nuevos = len(nuevo_estado["avisos_sin_entregar"]) - len(estado_prev["avisos_sin_entregar"] if estado_prev else [])
                    self.assertLessEqual(mock_notify.call_count, nuevos_en_pasada[0] + max(0, undel_nuevos))

                    # Propiedad 2: ningún reinicio se retira con aviso pendiente de un proyecto con supervisor.
                    if boot_num == prev_boot:
                        for ep_key, ep in prev_eps.items():
                            if ep_key.startswith("reinicio:") and ep_key not in nuevo_eps:
                                orca_final = retirados_en_pasada.get(ep_key, ep.get("orca", {}))
                                for cdir, st_aviso in orca_final.items():
                                    name = Path(cdir).parent.name
                                    if estado_mundo["proj"][name]["run"] == "ok":
                                        self.assertEqual(
                                            st_aviso, "accepted",
                                            f"seed={seed} step={step}: {ep_key} se retiró con {name} en {st_aviso}",
                                        )

                    # Propiedad 1 (canales no-Orca): cada episodio activo solo lanzó push <= 2 veces (1 + 1 reintento).
                    for ep_key, ep in nuevo_eps.items():
                        self.assertLessEqual(ep["push"]["attempts"], 2)


if __name__ == "__main__":
    unittest.main()
