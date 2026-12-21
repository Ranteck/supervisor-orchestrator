from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent / "skills" / "supervisar" / "scripts"
ASSETS = TESTS.parent / "skills" / "supervisar" / "assets"
GUARDIA = SCRIPTS / "guardia"
ESTADO = SCRIPTS / "estado"
SERVICE_UNIT = ASSETS / "supervisar-guardia.service"
TIMER_UNIT = ASSETS / "supervisar-guardia.timer"


class GuardiaTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)

        self.control_dir = self.base / "control"
        self.control_dir.mkdir()
        self.bin_dir = self.base / "bin"
        self.bin_dir.mkdir()
        self.logs_dir = self.base / "logs"
        self.logs_dir.mkdir()

        self.boot_id_file = self.base / "boot_id"
        self.boot_id_file.write_text("boot-1\n", encoding="utf-8")

        self.clock = datetime(2026, 12, 20, 15, 0, 0, tzinfo=timezone.utc)

        # Dos proyectos git falsos: alpha (con supervisar) y beta (sin supervisar/run).
        self.alpha = self._init_repo("alpha", with_run=True, terminal="term_sup_alpha")
        self.beta = self._init_repo("beta", with_run=False)

        self.orca_state_file = self.base / "orca_state.json"
        self.estado_state_file = self.base / "estado_state.json"
        self.claude_mode_file = self.base / "claude_mode.txt"
        self.claude_mode_file.write_text("requested\n", encoding="utf-8")

        self._write_orca_state(
            ok=True,
            repos=[
                {"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"},
                {"id": "repo_beta", "path": str(self.beta), "displayName": "beta", "kind": "git"},
            ],
            terminals=[
                {"handle": "term_sup_alpha", "worktreePath": str(self.alpha), "verdict": "live"},
            ],
        )
        self._write_estado_state({
            str(self.alpha): {
                "ok": True,
                "report": self._estado_report("alpha", orchestrators=[
                    {"run": "run_a1", "intent": "intent/feat-a/intent.md", "branch": "feat/a",
                     "progress": "1/2", "status": "vivo", "paused": False, "open": True},
                ]),
            }
        })

        self._install_fake_commands()

    def _init_repo(self, name, *, with_run, terminal=None):
        repo = self.base / "repos" / name
        repo.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
        subprocess.run(
            ["git", "-C", str(repo), "-c", "user.name=Fix", "-c", "user.email=fix@example.test",
             "commit", "--allow-empty", "-qm", "init"],
            check=True,
        )
        if with_run:
            sup = repo / ".git" / "supervisar"
            sup.mkdir(parents=True)
            (sup / "run").write_text(f"run_sup_{name}\n", encoding="utf-8")
            if terminal is not None:
                (sup / "terminal").write_text(f"{terminal}\n", encoding="utf-8")
        return repo

    @staticmethod
    def _estado_report(project, *, orchestrators=None, caidos=None, pausados=None, questions=None):
        return {
            "project": project,
            "as_of": "2026-12-20T15:00:00Z",
            "nivel": "segundo-plano",
            "pausados": pausados or [],
            "orchestrators": orchestrators or [],
            "sessions": [],
            "caidos": caidos or [],
            "duplicates_and_blocks": [],
            "notices": [],
            "close_candidates": [],
            "unarchived_features": [],
            "questions": questions or [],
            "conflicts": [],
            "closed_questions": {},
            "batch": {},
            "debt": None,
        }

    def _write_orca_state(self, *, ok=True, repos=None, terminals=None, sleep_s=0.0):
        self.orca_state_file.write_text(
            json.dumps({
                "ok": ok,
                "repos": repos or [],
                "terminals": terminals or [],
                "sleep_s": sleep_s,
            }),
            encoding="utf-8",
        )

    def _write_estado_state(self, by_path):
        self.estado_state_file.write_text(json.dumps(by_path), encoding="utf-8")

    def _install_fake_commands(self):
        # Fake orca
        orca = self.bin_dir / "orca"
        orca.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys, time\n"
            "from pathlib import Path\n"
            "state = json.loads(Path(os.environ['FAKE_ORCA_STATE']).read_text(encoding='utf-8'))\n"
            "if state.get('sleep_s', 0):\n"
            "    time.sleep(state['sleep_s'])\n"
            "args = sys.argv[1:]\n"
            "if not state.get('ok', True):\n"
            "    print(json.dumps({'ok': False, 'error': {'code': 'orca_down'}}))\n"
            "    sys.exit(1)\n"
            "if args[:2] == ['repo', 'list']:\n"
            "    print(json.dumps({'id': 'r1', 'ok': True, 'result': {'repos': state.get('repos', [])}}))\n"
            "    sys.exit(0)\n"
            "if args[:2] == ['terminal', 'list']:\n"
            "    print(json.dumps({'id': 't1', 'ok': True, 'result': {'terminals': state.get('terminals', [])}}))\n"
            "    sys.exit(0)\n"
            "if args[:2] == ['orchestration', 'inbox']:\n"
            "    print(json.dumps({'id': 'i1', 'ok': True, 'result': {'messages': []}}))\n"
            "    sys.exit(0)\n"
            "if args[:2] == ['worktree', 'ps']:\n"
            "    print(json.dumps({'id': 'w1', 'ok': True, 'result': {'worktrees': []}}))\n"
            "    sys.exit(0)\n"
            "print(json.dumps({'ok': False, 'error': {'code': 'unknown_cmd'}}))\n"
            "sys.exit(1)\n",
            encoding="utf-8",
        )
        orca.chmod(0o755)

        # Fake estado
        self.fake_estado = self.bin_dir / "estado"
        self.fake_estado.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys, time\n"
            "from pathlib import Path\n"
            "cwd = str(Path.cwd().resolve())\n"
            "state = json.loads(Path(os.environ['FAKE_ESTADO_STATE']).read_text(encoding='utf-8'))\n"
            "entry = state.get(cwd)\n"
            "if not entry:\n"
            "    sys.stderr.write('{\"event\":\"estado\",\"outcome\":\"error\"}\\n')\n"
            "    sys.exit(1)\n"
            "if entry.get('sleep_s', 0):\n"
            "    time.sleep(entry['sleep_s'])\n"
            "if not entry.get('ok', True):\n"
            "    sys.stderr.write('{\"event\":\"estado\",\"outcome\":\"error\"}\\n')\n"
            "    if entry.get('bad_json'):\n"
            "        print('not json{')\n"
            "        sys.exit(0)\n"
            "    sys.exit(entry.get('exit_code', 1))\n"
            "print(json.dumps(entry['report']))\n"
            "sys.stderr.write('{\"event\":\"estado\",\"outcome\":\"success\"}\\n')\n",
            encoding="utf-8",
        )
        self.fake_estado.chmod(0o755)

        # Fake notify-send
        notify = self.bin_dir / "notify-send"
        notify.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys\n"
            "with open(os.environ['FAKE_NOTIFY_LOG'], 'a', encoding='utf-8') as f:\n"
            "    f.write(json.dumps(sys.argv[1:]) + '\\n')\n",
            encoding="utf-8",
        )
        notify.chmod(0o755)

        # Fake claude (writes expected output inside PTY and exits)
        claude = self.bin_dir / "claude"
        claude.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys\n"
            "from pathlib import Path\n"
            "with open(os.environ['FAKE_CLAUDE_LOG'], 'a', encoding='utf-8') as f:\n"
            "    f.write(json.dumps(sys.argv[1:]) + '\\n')\n"
            "mode = Path(os.environ['FAKE_CLAUDE_MODE']).read_text(encoding='utf-8').strip()\n"
            "if mode == 'requested':\n"
            "    print('Terminal notification sent. Mobile push requested.', flush=True)\n"
            "elif mode == 'not_sent':\n"
            "    print(\"Not sent because you're active in this terminal.\", flush=True)\n"
            "elif mode == 'empty':\n"
            "    pass\n"
            "else:\n"
            "    print(mode, flush=True)\n",
            encoding="utf-8",
        )
        claude.chmod(0o755)

        # Fake systemd-run: logs call and optionally runs the detached command synchronously or skips
        systemd_run = self.bin_dir / "systemd-run"
        systemd_run.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, subprocess, sys\n"
            "with open(os.environ['FAKE_SYSTEMD_LOG'], 'a', encoding='utf-8') as f:\n"
            "    f.write(json.dumps(sys.argv[1:]) + '\\n')\n"
            "if os.environ.get('FAKE_SYSTEMD_FAIL') == '1':\n"
            "    sys.exit(1)\n"
            "if os.environ.get('FAKE_SYSTEMD_EXEC') == '1' and '--' in sys.argv[1:]:\n"
            "    idx = sys.argv.index('--')\n"
            "    cmd = sys.argv[idx + 1:]\n"
            "    wd = None\n"
            "    for a in sys.argv[1:idx]:\n"
            "        if a.startswith('--working-directory='):\n"
            "            wd = a.split('=', 1)[1]\n"
            "    res = subprocess.run(cmd, cwd=wd, env=os.environ, capture_output=True, text=True)\n"
            "    sys.stdout.write(res.stdout)\n"
            "    sys.stderr.write(res.stderr)\n",
            encoding="utf-8",
        )
        systemd_run.chmod(0o755)

    def _env(self, *, systemd_exec=True, systemd_fail=False):
        env = dict(
            os.environ,
            PATH=f"{self.bin_dir}:{os.environ['PATH']}",
            SUPERVISAR_CONTROL_DIR=str(self.control_dir),
            SUPERVISAR_BOOT_ID_FILE=str(self.boot_id_file),
            SUPERVISAR_ESTADO_BIN=str(self.fake_estado),
            SUPERVISAR_AHORA=self.clock.strftime("%Y-%m-%dT%H:%M:%SZ"),
            FAKE_ORCA_STATE=str(self.orca_state_file),
            FAKE_ESTADO_STATE=str(self.estado_state_file),
            FAKE_NOTIFY_LOG=str(self.logs_dir / "notify.jsonl"),
            FAKE_CLAUDE_LOG=str(self.logs_dir / "claude.jsonl"),
            FAKE_CLAUDE_MODE=str(self.claude_mode_file),
            FAKE_SYSTEMD_LOG=str(self.logs_dir / "systemd.jsonl"),
            FAKE_SYSTEMD_EXEC="1" if systemd_exec else "0",
            FAKE_SYSTEMD_FAIL="1" if systemd_fail else "0",
        )
        return env

    def _run(self, *args, systemd_exec=True, systemd_fail=False):
        return subprocess.run(
            [sys.executable, str(GUARDIA), *args],
            env=self._env(systemd_exec=systemd_exec, systemd_fail=systemd_fail),
            capture_output=True,
            text=True,
            timeout=30,
        )

    def _advance(self, minutes=3):
        self.clock += timedelta(minutes=minutes)

    def _notify_calls(self):
        p = self.logs_dir / "notify.jsonl"
        if not p.exists():
            return []
        return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]

    def _systemd_calls(self):
        p = self.logs_dir / "systemd.jsonl"
        if not p.exists():
            return []
        return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]

    def _claude_calls(self):
        p = self.logs_dir / "claude.jsonl"
        if not p.exists():
            return []
        return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]

    @staticmethod
    def _evento(stderr):
        lineas = [line for line in stderr.splitlines() if line.strip()]
        assert len(lineas) == 1, f"se esperaba un único evento JSON en stderr, llegó: {stderr!r}"
        return json.loads(lineas[0])

    def test_unidades_systemd_existen_con_timer_3min_y_ruta_parametrizada(self):
        self.assertTrue(SERVICE_UNIT.is_file())
        self.assertTrue(TIMER_UNIT.is_file())
        service_txt = SERVICE_UNIT.read_text(encoding="utf-8")
        timer_txt = TIMER_UNIT.read_text(encoding="utf-8")
        self.assertIn("ExecStart=", service_txt)
        self.assertRegex(service_txt, r"<[^>]*GUARDIA[^>]*>")
        self.assertIn("<DIR_ORCA>", service_txt)
        self.assertNotIn("linux-orca-cli-shim", service_txt)
        self.assertNotIn("/home/", service_txt)
        self.assertIn("OnUnitActiveSec=3min", timer_txt)

    def test_pasada_sana_guarda_inventario_sin_avisar(self):
        res = self._run()
        self.assertEqual(res.returncode, 0, res.stderr)
        ev = self._evento(res.stderr)
        self.assertEqual(ev["event"], "guardia")
        self.assertEqual(ev["outcome"], "success")
        self.assertEqual(self._notify_calls(), [])
        self.assertEqual(self._systemd_calls(), [])

        guardia_json = self.control_dir / "guardia.json"
        self.assertTrue(guardia_json.is_file())
        data = json.loads(guardia_json.read_text(encoding="utf-8"))
        self.assertEqual(data["version"], 1)
        self.assertEqual(data["boot_id"], "boot-1")
        self.assertIn(str(self.alpha.resolve()), data["inventario"]["proyectos"])
        self.assertNotIn(str(self.beta.resolve()), data["inventario"]["proyectos"])

    def test_episodio_orquestador_caido_avisa_una_sola_vez_sin_rutas_ni_preguntas(self):
        # Primero una pasada sana.
        self.assertEqual(self._run().returncode, 0)
        # Ahora alpha tiene un orquestador caído con pregunta abierta (cuyo contenido NO debe ir al aviso).
        self._write_estado_state({
            str(self.alpha): {
                "ok": True,
                "report": self._estado_report(
                    "alpha",
                    orchestrators=[
                        {"run": "run_a1", "intent": "intent/secreto-ruta/intent.md", "branch": "feat/a",
                         "progress": "1/2", "status": "sin sesiones y sin cierre", "paused": False, "open": True},
                    ],
                    caidos=[{
                        "run": "run_a1", "msg_id": "msg_1", "created_at": "2026-12-20T14:55:00Z",
                        "session": "sess1", "profile": "claude",
                        "worktree": str(self.alpha / "wt-secreto"), "status": "inactive",
                        "intent": "intent/secreto-ruta/intent.md",
                        "questions": [{"msg_id": "msg_q1", "question": "¿Contenido confidencial de pregunta?"}],
                    }],
                ),
            }
        })
        self._advance(3)
        r1 = self._run()
        self.assertEqual(r1.returncode, 0, r1.stderr)
        self.assertEqual(len(self._notify_calls()), 1)
        self.assertEqual(len(self._systemd_calls()), 1)
        self.assertEqual(len(self._claude_calls()), 1)

        # Texto del aviso: solo proyecto y qué cayó; nada de rutas ni preguntas.
        aviso_txt = " ".join(self._notify_calls()[0])
        self.assertIn("alpha", aviso_txt)
        self.assertNotIn("intent/", aviso_txt)
        self.assertNotIn(str(self.alpha), aviso_txt)
        self.assertNotIn("wt-secreto", aviso_txt)
        self.assertNotIn("confidencial", aviso_txt)

        # Contrato de sesión temporal de push: PTY, --tools/--allowedTools PushNotification, hook sleep 65.
        systemd_args = self._systemd_calls()[0]
        self.assertIn("--user", systemd_args)
        claude_args = self._claude_calls()[0]
        self.assertIn("--tools", claude_args)
        self.assertEqual(claude_args[claude_args.index("--tools") + 1], "PushNotification")
        self.assertIn("--allowedTools", claude_args)
        self.assertEqual(claude_args[claude_args.index("--allowedTools") + 1], "PushNotification")
        settings = json.loads(claude_args[claude_args.index("--settings") + 1])
        hook_cmd = settings["hooks"]["SessionStart"][0]["hooks"][0]["command"]
        self.assertIn("sleep 65", hook_cmd)

        # Pasadas siguientes mientras sigue caído: NO vuelve a avisar.
        for _ in range(3):
            self._advance(3)
            self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)
        self.assertEqual(len(self._systemd_calls()), 1)

        # Se recupera y luego vuelve a caer: nuevo episodio sí avisa una vez.
        self._write_estado_state({
            str(self.alpha): {
                "ok": True,
                "report": self._estado_report("alpha", orchestrators=[
                    {"run": "run_a1", "intent": "intent/feat-a/intent.md", "branch": "feat/a",
                     "progress": "1/2", "status": "vivo", "paused": False, "open": True},
                ]),
            }
        })
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)

        self._write_estado_state({
            str(self.alpha): {
                "ok": True,
                "report": self._estado_report(
                    "alpha",
                    orchestrators=[
                        {"run": "run_a1", "intent": "intent/feat-a/intent.md", "branch": "feat/a",
                         "progress": "1/2", "status": "sin sesiones y sin cierre", "paused": False, "open": True},
                    ],
                    caidos=[{
                        "run": "run_a1", "msg_id": "msg_2", "created_at": "2026-12-20T15:20:00Z",
                        "session": "sess1", "profile": "claude",
                        "worktree": str(self.alpha), "status": "inactive",
                        "intent": "intent/feat-a/intent.md", "questions": [],
                    }],
                ),
            }
        })
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 2)
        self.assertEqual(len(self._systemd_calls()), 2)

    def test_pausado_no_avisa(self):
        self._write_estado_state({
            str(self.alpha): {
                "ok": True,
                "report": self._estado_report(
                    "alpha",
                    pausados=["feat-a"],
                    orchestrators=[
                        {"run": "run_a1", "intent": "intent/feat-a/intent.md", "branch": "feat/a",
                         "progress": "1/2", "status": "sin sesiones y sin cierre", "paused": True, "open": True},
                    ],
                    caidos=[],
                ),
            }
        })
        # Supervisor también ausente, pero todo el trabajo está pausado: no avisa.
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[],
        )
        for _ in range(3):
            self._advance(3)
            self.assertEqual(self._run().returncode, 0)
        self.assertEqual(self._notify_calls(), [])
        self.assertEqual(self._systemd_calls(), [])

    def test_episodio_supervisor_ausente_con_trabajo_abierto(self):
        self.assertEqual(self._run().returncode, 0)
        # Supervisor desaparece de terminal list mientras alpha tiene trabajo abierto.
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[{"handle": "term_sup_alpha", "worktreePath": str(self.alpha), "verdict": "exited"}],
        )
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)
        self.assertIn("alpha", " ".join(self._notify_calls()[0]))
        self.assertIn("supervisor", " ".join(self._notify_calls()[0]).casefold())
        self.assertEqual(len(self._systemd_calls()), 1)

        # Sigue ausente: no repite.
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)

        # Sin trabajo abierto (terminado), supervisor ausente tampoco avisa al volver.
        self._write_estado_state({
            str(self.alpha): {
                "ok": True,
                "report": self._estado_report("alpha", orchestrators=[
                    {"run": "run_a1", "intent": "intent/feat-a/intent.md", "branch": "feat/a",
                     "progress": "2/2", "status": "terminado", "paused": False, "open": False},
                ]),
            }
        })
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)

    def test_episodio_orca_sin_responder_en_dos_lecturas_y_ausente_desde_el_arranque(self):
        # Guardar inventario bueno previo en guardia.json.
        self.assertEqual(self._run().returncode, 0)

        # Lectura fallida aislada: NO avisa.
        self._write_orca_state(ok=False)
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(self._notify_calls(), [])

        # Si Orca se recupera antes de la 2da lectura, se resetea el conteo.
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[{"handle": "term_sup_alpha", "worktreePath": str(self.alpha), "verdict": "live"}],
        )
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(self._notify_calls(), [])

        # Ahora Orca cae desde el arranque de una nueva racha: 1ra lectura no avisa, 2da lectura sí (<10m) usando inventario guardado.
        self._write_orca_state(ok=False)
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(self._notify_calls(), [])

        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)
        txt = " ".join(self._notify_calls()[0])
        self.assertIn("alpha", txt)
        self.assertIn("orca", txt.casefold())

        # Sigue caído en 3ra lectura: no repite.
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)

    def test_episodio_estado_ilegible_en_dos_lecturas_con_su_propio_texto(self):
        self.assertEqual(self._run().returncode, 0)
        # 1ra lectura fallida de estado: no avisa.
        self._write_estado_state({str(self.alpha): {"ok": False, "bad_json": True}})
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(self._notify_calls(), [])

        # 2da lectura fallida: avisa con su propio texto.
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)
        txt = " ".join(self._notify_calls()[0])
        self.assertIn("alpha", txt)
        self.assertIn("estado", txt.casefold())

        # 3ra lectura fallida: no repite.
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)

    def test_episodio_reinicio_con_trabajo_agrupa_los_demas_y_sin_trabajo_no_avisa(self):
        # Inventario con trabajo abierto -> cambia boot_id y todo cae (Orca, supervisor, orquestador).
        self.assertEqual(self._run().returncode, 0)
        self.boot_id_file.write_text("boot-2\n", encoding="utf-8")
        self._write_orca_state(ok=False)
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)
        txt = " ".join(self._notify_calls()[0])
        self.assertIn("alpha", txt)
        self.assertIn("reinicio", txt.casefold())

        # Dos pasadas más con Orca aún sin abrir tras el reinicio: agrupado, no duplica con aviso de Orca.
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)

        # Ahora sin trabajo abierto -> cambia boot_id -> no avisa.
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[{"handle": "term_sup_alpha", "worktreePath": str(self.alpha), "verdict": "live"}],
        )
        self._write_estado_state({
            str(self.alpha): {
                "ok": True,
                "report": self._estado_report("alpha", orchestrators=[
                    {"run": "run_a1", "intent": "intent/feat-a/intent.md", "branch": "feat/a",
                     "progress": "2/2", "status": "terminado", "paused": False, "open": False},
                ]),
            }
        })
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.boot_id_file.write_text("boot-3\n", encoding="utf-8")
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)

    def test_push_suprimido_reintenta_una_vez_y_queda_visible_en_estado(self):
        self.assertEqual(self._run().returncode, 0)
        self.claude_mode_file.write_text("not_sent\n", encoding="utf-8")
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[],
        )

        # Pasada 1: detecta caída, notify-send #1 + push intento #1 (falla: Not sent).
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)
        self.assertEqual(len(self._systemd_calls()), 1)

        # Pasada 2 (+3 min): lee resultado fallido y reintenta push una vez (intento #2, también Not sent).
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)
        self.assertEqual(len(self._systemd_calls()), 2)

        # Pasada 3 (+6 min): intento #2 también falló -> otro notify-send y visible en estado («Avisos sin entregar»).
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 2)
        self.assertEqual(len(self._systemd_calls()), 2)
        self.assertIn("sin entregar", " ".join(self._notify_calls()[1]).casefold())

        # Pasada 4 (+9 min): no reintenta más ni repite el segundo notify-send.
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 2)
        self.assertEqual(len(self._systemd_calls()), 2)

        # Verificar con el script real `estado` (apuntando al fake orca/control_dir).
        est_env = self._env()
        est_res = subprocess.run(
            [sys.executable, str(ESTADO), "--json"],
            cwd=self.alpha,
            env=est_env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(est_res.returncode, 0, est_res.stderr)
        est_json = json.loads(est_res.stdout)
        self.assertEqual(len(est_json["undelivered_notices"]), 1)
        self.assertIn("alpha", est_json["undelivered_notices"][0]["message"])

        est_md = subprocess.run(
            [sys.executable, str(ESTADO)],
            cwd=self.alpha,
            env=est_env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(est_md.returncode, 0, est_md.stderr)
        self.assertIn("## Avisos sin entregar", est_md.stdout)
        self.assertIn("alpha", est_md.stdout)

    def test_dos_pasadas_a_la_vez_no_avisan_dos_veces(self):
        self.assertEqual(self._run().returncode, 0)
        self._write_estado_state({
            str(self.alpha): {
                "ok": True,
                "sleep_s": 0.4,
                "report": self._estado_report(
                    "alpha",
                    orchestrators=[
                        {"run": "run_a1", "intent": "intent/feat-a/intent.md", "branch": "feat/a",
                         "progress": "1/2", "status": "sin sesiones y sin cierre", "paused": False, "open": True},
                    ],
                    caidos=[{
                        "run": "run_a1", "msg_id": "msg_1", "created_at": "2026-12-20T14:55:00Z",
                        "session": "sess1", "profile": "claude",
                        "worktree": str(self.alpha), "status": "inactive",
                        "intent": "intent/feat-a/intent.md", "questions": [],
                    }],
                ),
            }
        })
        self._advance(3)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: self._run(), range(2)))
        for res in results:
            self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(len(self._notify_calls()), 1)
        self.assertEqual(len(self._systemd_calls()), 1)

    def test_estado_propio_ilegible_no_se_pisa_ni_repite_avisos(self):
        guardia_json = self.control_dir / "guardia.json"
        basura = b"{corrupto\xff"
        guardia_json.write_bytes(basura)
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[],
        )
        for _ in range(3):
            res = self._run()
            self.assertEqual(res.returncode, 1, res.stderr)
            ev = self._evento(res.stderr)
            self.assertEqual(ev["outcome"], "error")
            self.assertEqual(guardia_json.read_bytes(), basura)
        self.assertEqual(self._notify_calls(), [])
        self.assertEqual(self._systemd_calls(), [])

    def test_enviar_push_solo_cuenta_mobile_push_requested(self):
        salida = self.base / "push_res.json"
        for mode, expected_rc, expected_sent in (
            ("requested", 0, True),
            ("not_sent", 4, False),
            ("empty", 4, False),
        ):
            self.claude_mode_file.write_text(f"{mode}\n", encoding="utf-8")
            salida.unlink(missing_ok=True)
            res = self._run("enviar-push", "--id", "p_test", "--salida", str(salida), "--mensaje", "alpha: caída")
            self.assertEqual(res.returncode, expected_rc, res.stderr)
            data = json.loads(salida.read_text(encoding="utf-8"))
            self.assertEqual(data["sent"], expected_sent)

    def test_reinicio_recupera_y_vuelve_a_avisar_en_caida_posterior(self):
        self.assertEqual(self._run().returncode, 0)
        self.boot_id_file.write_text("boot-2\n", encoding="utf-8")
        self._write_orca_state(ok=False)
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)

        # Se recupera todo (Orca, supervisor, orquestador vivo).
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[{"handle": "term_sup_alpha", "worktreePath": str(self.alpha), "verdict": "live"}],
        )
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)

        # Luego cae el supervisor: como ya se recuperó tras el reinicio, vuelve a avisar.
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[],
        )
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 2)

    def test_limpiar_y_timeout_de_push_y_boot_id_ilegible(self):
        self.assertEqual(self._run().returncode, 0)
        # Simular systemd-run que no escribe resultado (systemd_exec=False) -> timeout tras >150s -> reintenta.
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[],
        )
        self._advance(3)
        self.assertEqual(self._run(systemd_exec=False).returncode, 0)
        self.assertEqual(len(self._systemd_calls()), 1)

        # Pasada +3m (180s > 150s): sin archivo de envío -> reintenta una vez.
        self._advance(3)
        self.assertEqual(self._run(systemd_exec=False).returncode, 0)
        self.assertEqual(len(self._systemd_calls()), 2)

        # Pasada +3m: segundo intento también sin archivo -> sin entregar + segundo notify-send.
        self._advance(3)
        self.assertEqual(self._run(systemd_exec=False).returncode, 0)
        self.assertEqual(len(self._notify_calls()), 2)

        data = json.loads((self.control_dir / "guardia.json").read_text(encoding="utf-8"))
        notice_id = data["avisos_sin_entregar"][0]["id"]

        # limpiar --id inexistente sale 4.
        bad = self._run("limpiar", "--id", "inexistente")
        self.assertEqual(bad.returncode, 4, bad.stderr)

        # limpiar --id válido borra el aviso sin entregar.
        ok = self._run("limpiar", "--id", notice_id)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        data2 = json.loads((self.control_dir / "guardia.json").read_text(encoding="utf-8"))
        self.assertEqual(data2["avisos_sin_entregar"], [])

        # boot_id ilegible sale 1 sin tocar guardia.json ni avisar.
        before = (self.control_dir / "guardia.json").read_bytes()
        self.boot_id_file.unlink()
        err = self._run()
        self.assertEqual(err.returncode, 1, err.stderr)
        self.assertEqual((self.control_dir / "guardia.json").read_bytes(), before)

    def test_pasada_paralela_con_varios_proyectos(self):
        repos_orca = []
        estado_map = {}
        for i in range(6):
            r = self._init_repo(f"p{i}", with_run=True, terminal=f"term_sup_p{i}")
            repos_orca.append({"id": f"r{i}", "path": str(r), "displayName": f"p{i}", "kind": "git"})
            estado_map[str(r.resolve())] = {
                "ok": True,
                "sleep_s": 0.4,
                "report": self._estado_report(f"p{i}"),
            }
        self._write_orca_state(ok=True, repos=repos_orca, terminals=[])
        self._write_estado_state(estado_map)
        import time
        t0 = time.monotonic()
        res = self._run()
        elapsed = time.monotonic() - t0
        self.assertEqual(res.returncode, 0, res.stderr)
        # 6 * 0.4s secuencial serían >=2.4s; en paralelo debe ser claramente menor.
        self.assertLess(elapsed, 1.8)

    def test_supervisor_exited_connected_true_no_avisa(self):
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[
                {"handle": "term_sup_alpha", "worktreePath": str(self.alpha),
                 "verdict": "exited", "connected": True},
            ],
        )
        for _ in range(2):
            self._advance(3)
            self.assertEqual(self._run().returncode, 0)
        self.assertEqual(self._notify_calls(), [])
        self.assertEqual(self._systemd_calls(), [])

    def test_supervisor_exited_connected_false_avisa_y_sin_verdict_sigue_vivo(self):
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[{"handle": "term_sup_alpha", "worktreePath": str(self.alpha)}],
        )
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(self._notify_calls(), [])

        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[
                {"handle": "term_sup_alpha", "worktreePath": str(self.alpha),
                 "verdict": "exited", "connected": False},
                {"handle": "term_otra_muerta", "worktreePath": str(self.alpha),
                 "verdict": "exited", "connected": False},
            ],
        )
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)
        self.assertEqual(len(self._systemd_calls()), 1)
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)

    def test_orquestador_caido_a_posible_traspaso_a_caido_da_un_solo_aviso(self):
        self._write_estado_state({
            str(self.alpha): {
                "ok": True,
                "report": self._estado_report(
                    "alpha",
                    orchestrators=[
                        {"run": "run_a1", "intent": "intent/feat-a/intent.md", "branch": "feat/a",
                         "progress": "1/2", "status": "sin sesiones y sin cierre", "paused": False, "open": True},
                    ],
                    caidos=[{
                        "run": "run_a1", "msg_id": "msg_1", "created_at": "2026-12-20T14:55:00Z",
                        "session": "sess1", "profile": "claude",
                        "worktree": str(self.alpha), "status": "inactive",
                        "intent": "intent/feat-a/intent.md", "questions": [],
                    }],
                ),
            }
        })
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)

        # Pasa a posible traspaso: no está vivo ni pausado ni cerrado, el episodio sigue activo.
        self._write_estado_state({
            str(self.alpha): {
                "ok": True,
                "report": self._estado_report(
                    "alpha",
                    orchestrators=[
                        {"run": "run_a1", "intent": "intent/feat-a/intent.md", "branch": "feat/a",
                         "progress": "1/2", "status": "posible traspaso", "paused": False, "open": True},
                    ],
                    caidos=[],
                ),
            }
        })
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)

        # Vuelve a caído: mismo episodio, no repite aviso.
        self._write_estado_state({
            str(self.alpha): {
                "ok": True,
                "report": self._estado_report(
                    "alpha",
                    orchestrators=[
                        {"run": "run_a1", "intent": "intent/feat-a/intent.md", "branch": "feat/a",
                         "progress": "1/2", "status": "sin sesiones y sin cierre", "paused": False, "open": True},
                    ],
                    caidos=[{
                        "run": "run_a1", "msg_id": "msg_1", "created_at": "2026-12-20T14:55:00Z",
                        "session": "sess1", "profile": "claude",
                        "worktree": str(self.alpha), "status": "inactive",
                        "intent": "intent/feat-a/intent.md", "questions": [],
                    }],
                ),
            }
        })
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)
        self.assertEqual(len(self._systemd_calls()), 1)

    def test_reinicio_orquestador_posible_traspaso_a_caido_no_duplica(self):
        self.assertEqual(self._run().returncode, 0)
        self.boot_id_file.write_text("boot-2\n", encoding="utf-8")
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)

        # Tras reinicio pasa por posible traspaso antes de volver a caído: sigue suprimido.
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[{"handle": "term_sup_alpha", "worktreePath": str(self.alpha), "verdict": "live"}],
        )
        self._write_estado_state({
            str(self.alpha): {
                "ok": True,
                "report": self._estado_report(
                    "alpha",
                    orchestrators=[
                        {"run": "run_a1", "intent": "intent/feat-a/intent.md", "branch": "feat/a",
                         "progress": "1/2", "status": "posible traspaso", "paused": False, "open": True},
                    ],
                    caidos=[],
                ),
            }
        })
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)

        self._write_estado_state({
            str(self.alpha): {
                "ok": True,
                "report": self._estado_report(
                    "alpha",
                    orchestrators=[
                        {"run": "run_a1", "intent": "intent/feat-a/intent.md", "branch": "feat/a",
                         "progress": "1/2", "status": "sin sesiones y sin cierre", "paused": False, "open": True},
                    ],
                    caidos=[{
                        "run": "run_a1", "msg_id": "msg_1", "created_at": "2026-12-20T14:55:00Z",
                        "session": "sess1", "profile": "claude",
                        "worktree": str(self.alpha), "status": "inactive",
                        "intent": "intent/feat-a/intent.md", "questions": [],
                    }],
                ),
            }
        })
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)
        self.assertEqual(len(self._systemd_calls()), 1)

    def test_orquestador_caido_a_vivo_a_caido_da_dos_avisos(self):
        caido_report = self._estado_report(
            "alpha",
            orchestrators=[
                {"run": "run_a1", "intent": "intent/feat-a/intent.md", "branch": "feat/a",
                 "progress": "1/2", "status": "sin sesiones y sin cierre", "paused": False, "open": True},
            ],
            caidos=[{
                "run": "run_a1", "msg_id": "msg_1", "created_at": "2026-12-20T14:55:00Z",
                "session": "sess1", "profile": "claude",
                "worktree": str(self.alpha), "status": "inactive",
                "intent": "intent/feat-a/intent.md", "questions": [],
            }],
        )
        self._write_estado_state({str(self.alpha): {"ok": True, "report": caido_report}})
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)

        self._write_estado_state({
            str(self.alpha): {
                "ok": True,
                "report": self._estado_report("alpha", orchestrators=[
                    {"run": "run_a1", "intent": "intent/feat-a/intent.md", "branch": "feat/a",
                     "progress": "1/2", "status": "vivo", "paused": False, "open": True},
                ]),
            }
        })
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)

        self._write_estado_state({str(self.alpha): {"ok": True, "report": caido_report}})
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 2)
        self.assertEqual(len(self._systemd_calls()), 2)

    def test_enviar_push_pasa_strict_mcp_config(self):
        salida = self.base / "push_strict.json"
        res = self._run("enviar-push", "--id", "p_strict", "--salida", str(salida), "--mensaje", "alpha: caída")
        self.assertEqual(res.returncode, 0, res.stderr)
        claude_args = self._claude_calls()[0]
        self.assertIn("--strict-mcp-config", claude_args)


if __name__ == "__main__":
    unittest.main()
