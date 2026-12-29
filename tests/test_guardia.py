from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

# Sin `__pycache__` junto a los scripts cargados, ni desde acá ni desde sus subprocesos.
sys.dont_write_bytecode = True
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent / "skills" / "supervisar" / "scripts"
ASSETS = TESTS.parent / "skills" / "supervisar" / "assets"
GUARDIA = SCRIPTS / "guardia"
ESTADO = SCRIPTS / "estado"
SERVICE_UNIT = ASSETS / "supervisar-guardia.service"
TIMER_UNIT = ASSETS / "supervisar-guardia.timer"
UNIVERSO = TESTS.parents[1] / "supervisar-orca" / "test" / "fixtures" / "universo-bot.json"
ACTIVACION = "a" * 32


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

    def _write_orca_state(
        self, *, ok=True, repos=None, terminals=None, sleep_s=0.0,
        fail_terminal_list=False, truncated_terminals=False, error_code="orca_down",
    ):
        self.orca_state_file.write_text(
            json.dumps({
                "ok": ok,
                "repos": repos or [],
                "terminals": terminals or [],
                "sleep_s": sleep_s,
                "fail_terminal_list": fail_terminal_list,
                "truncated_terminals": truncated_terminals,
                "error_code": error_code,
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
            "args = sys.argv[1:]\n"
            "orca_log = os.environ.get('FAKE_ORCA_LOG')\n"
            "if orca_log:\n"
            "    with open(orca_log, 'a', encoding='utf-8') as f:\n"
            "        f.write(json.dumps(args) + '\\n')\n"
            "if state.get('sleep_s', 0):\n"
            "    time.sleep(state['sleep_s'])\n"
            "if not state.get('ok', True):\n"
            "    print(json.dumps({'ok': False, 'error': {'code': state.get('error_code', 'orca_down')}}))\n"
            "    sys.exit(1)\n"
            "if args[:2] == ['repo', 'list']:\n"
            "    print(json.dumps({'id': 'r1', 'ok': True, 'result': {'repos': state.get('repos', [])}}))\n"
            "    sys.exit(0)\n"
            "if args[:2] == ['terminal', 'list']:\n"
            "    if state.get('fail_terminal_list'):\n"
            "        print(json.dumps({'ok': False, 'error': {'code': state.get('error_code', 'terminal_list_down')}}))\n"
            "        sys.exit(1)\n"
            "    res = {'terminals': state.get('terminals', [])}\n"
            "    if state.get('truncated_terminals'):\n"
            "        res['truncated'] = True\n"
            "    print(json.dumps({'id': 't1', 'ok': True, 'result': res}))\n"
            "    sys.exit(0)\n"
            "if args[:2] == ['orchestration', 'inbox']:\n"
            "    print(json.dumps({'id': 'i1', 'ok': True, 'result': {'messages': []}}))\n"
            "    sys.exit(0)\n"
            "if args[:2] == ['orchestration', 'send']:\n"
            "    mode_file = Path(os.environ['FAKE_SEND_MODE'])\n"
            "    mode = mode_file.read_text(encoding='utf-8').strip() if mode_file.exists() else 'ok'\n"
            "    saved = Path(os.environ['SUPERVISAR_CONTROL_DIR']) / 'guardia.json'\n"
            "    Path(os.environ['FAKE_SEND_MODE'] + '.guardia').write_bytes(saved.read_bytes() if saved.exists() else b'{}')\n"
            "    if mode == 'hang':\n"
            "        time.sleep(60)\n"
            "    if mode == 'exit1':\n"
            "        print(json.dumps({'ok': True, 'result': {}}))\n"
            "        sys.exit(1)\n"
            "    if mode.startswith('nested ') and mode.split()[1] in args:\n"
            "        print('[' * 1000000)\n"
            "        sys.exit(0)\n"
            "    if mode == 'fail':\n"
            "        print(json.dumps({'ok': False, 'error': {'code': 'no_active_sender_terminal'}}))\n"
            "        sys.exit(1)\n"
            "    result = {'messageId': 'msg_1'}\n"
            "    if mode == 'held':\n"
            "        result['warnings'] = ['recipient_delivery_held: draft']\n"
            "    print(json.dumps({'id': 's1', 'ok': True, 'result': result}))\n"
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
            HOME=str(self.base),
            SUPERVISAR_CONTROL_DIR=str(self.control_dir),
            SUPERVISAR_BOOT_ID_FILE=str(self.boot_id_file),
            SUPERVISAR_ESTADO_BIN=str(self.fake_estado),
            SUPERVISAR_AHORA=self.clock.strftime("%Y-%m-%dT%H:%M:%SZ"),
            FAKE_ORCA_STATE=str(self.orca_state_file),
            FAKE_SEND_MODE=str(self.base / "send_mode.txt"),
            FAKE_GH_STATE=str(self.base / "gh_state.json"),
            FAKE_GH_LOG=str(self.logs_dir / "gh.jsonl"),
            FAKE_ORCA_LOG=str(self.logs_dir / "orca.jsonl"),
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

    def _orca_calls(self):
        p = self.logs_dir / "orca.jsonl"
        if not p.exists():
            return []
        return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]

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
            self.assertEqual(data["requested"], expected_sent)
            self.assertNotIn("sent", data)
            ev = self._evento(res.stderr)
            self.assertEqual(ev["requested"], expected_sent)
            self.assertNotIn("sent", ev)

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
        self._advance(60)
        ok = self._run("limpiar", "--id", notice_id)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        data2 = json.loads((self.control_dir / "guardia.json").read_text(encoding="utf-8"))
        self.assertEqual(data2["avisos_sin_entregar"], [])
        # limpiar no es una pasada: refrescar la marca escondería que la guardia dejó de correr.
        self.assertEqual(data2["updated_at"], data["updated_at"])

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

    # --- Tests de revisión de rama (E1, E2, R6, E3, T8, A5, P9) ---

    def test_e1_proyecto_con_run_ilegible_o_invalido_conserva_inventario_y_avisa(self):
        # Pasada 1 sana: alpha queda en el inventario con trabajo abierto.
        self.assertEqual(self._run().returncode, 0)

        # Caso A: run inválido -> conserva inventario, cuenta estado_failures, degrada y avisa en 2da lectura.
        run_file = self.alpha / ".git" / "supervisar" / "run"
        run_file.write_text("basura-no-es-run\n", encoding="utf-8")
        self._advance(3)
        r1 = self._run()
        self.assertEqual(r1.returncode, 0, r1.stderr)
        ev1 = self._evento(r1.stderr)
        self.assertEqual(ev1["outcome"], "degraded")
        data1 = json.loads((self.control_dir / "guardia.json").read_text(encoding="utf-8"))
        self.assertIn(str(self.alpha.resolve()), data1["inventario"]["proyectos"])
        self.assertEqual(data1["estado_failures"][str(self.alpha.resolve())], 1)
        self.assertEqual(self._notify_calls(), [])

        self._advance(3)
        r2 = self._run()
        self.assertEqual(r2.returncode, 0, r2.stderr)
        ev2 = self._evento(r2.stderr)
        self.assertEqual(ev2["outcome"], "degraded")
        data2 = json.loads((self.control_dir / "guardia.json").read_text(encoding="utf-8"))
        self.assertIn(str(self.alpha.resolve()), data2["inventario"]["proyectos"])
        self.assertEqual(data2["estado_failures"][str(self.alpha.resolve())], 2)
        self.assertEqual(len(self._notify_calls()), 1)
        self.assertIn("alpha", " ".join(self._notify_calls()[0]))

        # Caso B: git falla al consultar alpha -> no sale del inventario y degrada.
        run_file.write_text("run_sup_alpha\n", encoding="utf-8")
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)  # recupera
        real_git = subprocess.check_output(["which", "git"], text=True).strip()
        fake_git = self.bin_dir / "git"
        fake_git.write_text(
            "#!/usr/bin/env python3\n"
            "import os, sys\n"
            f"alpha = {str(self.alpha.resolve())!r}\n"
            "if '-C' in sys.argv and sys.argv[sys.argv.index('-C') + 1] == alpha:\n"
            "    sys.exit(128)\n"
            f"os.execv({real_git!r}, ['git', *sys.argv[1:]])\n",
            encoding="utf-8",
        )
        fake_git.chmod(0o755)
        self.addCleanup(lambda: fake_git.unlink(missing_ok=True))

        self._advance(3)
        rg = self._run()
        self.assertEqual(rg.returncode, 0, rg.stderr)
        evg = self._evento(rg.stderr)
        self.assertEqual(evg["outcome"], "degraded")
        datag = json.loads((self.control_dir / "guardia.json").read_text(encoding="utf-8"))
        self.assertIn(str(self.alpha.resolve()), datag["inventario"]["proyectos"])
        self.assertEqual(datag["estado_failures"][str(self.alpha.resolve())], 1)

    def test_e1_repo_list_vacio_con_trabajo_abierto_no_vacia_inventario(self):
        self.assertEqual(self._run().returncode, 0)
        self._write_orca_state(ok=True, repos=[], terminals=[])
        self._advance(3)
        res = self._run()
        self.assertEqual(res.returncode, 0, res.stderr)
        ev = self._evento(res.stderr)
        self.assertEqual(ev["outcome"], "degraded")
        self.assertEqual(ev.get("orca_error"), "empty_repo_list")
        data = json.loads((self.control_dir / "guardia.json").read_text(encoding="utf-8"))
        self.assertIn(str(self.alpha.resolve()), data["inventario"]["proyectos"])

    def test_e2_orca_roto_desde_arranque_sale_degraded_con_orca_failures_y_codigo(self):
        self._write_orca_state(ok=False, error_code="orca_boot_fail")
        r1 = self._run()
        self.assertEqual(r1.returncode, 0, r1.stderr)
        ev1 = self._evento(r1.stderr)
        self.assertEqual(ev1["outcome"], "degraded")
        self.assertEqual(ev1["orca_failures"], 1)
        self.assertEqual(ev1["orca_error"], "orca_boot_fail")

        self._advance(3)
        r2 = self._run()
        self.assertEqual(r2.returncode, 0, r2.stderr)
        ev2 = self._evento(r2.stderr)
        self.assertEqual(ev2["outcome"], "degraded")
        self.assertEqual(ev2["orca_failures"], 2)
        self.assertEqual(ev2["orca_error"], "orca_boot_fail")

    def test_r6_terminal_list_usa_limit_10000_y_truncada_no_es_orca_caido(self):
        self.assertEqual(self._run().returncode, 0)
        tl_calls = [c for c in self._orca_calls() if c[:2] == ["terminal", "list"]]
        self.assertTrue(tl_calls)
        self.assertIn("--limit", tl_calls[0])
        self.assertEqual(tl_calls[0][tl_calls[0].index("--limit") + 1], "10000")

        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[],
            truncated_terminals=True,
        )
        for _ in range(2):
            self._advance(3)
            res = self._run()
            self.assertEqual(res.returncode, 0, res.stderr)
            ev = self._evento(res.stderr)
            self.assertEqual(ev["outcome"], "degraded")
            self.assertEqual(ev.get("orca_error"), "truncated")
        # Truncada NO se informa como Orca caído y conserva el inventario.
        self.assertEqual(self._notify_calls(), [])
        data = json.loads((self.control_dir / "guardia.json").read_text(encoding="utf-8"))
        self.assertIn(str(self.alpha.resolve()), data["inventario"]["proyectos"])

    def test_e3_guarda_cada_episodio_al_emitirlo_si_muere_la_pasada(self):
        gamma = self._init_repo("gamma", with_run=True, terminal="term_sup_gamma")
        self._write_orca_state(
            ok=True,
            repos=[
                {"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"},
                {"id": "repo_gamma", "path": str(gamma), "displayName": "gamma", "kind": "git"},
            ],
            terminals=[],
        )
        self._write_estado_state({
            str(self.alpha): {
                "ok": True,
                "report": self._estado_report("alpha", orchestrators=[
                    {"run": "run_a1", "intent": "intent/a/intent.md", "branch": "feat/a",
                     "progress": "1/2", "status": "vivo", "paused": False, "open": True},
                ]),
            },
            str(gamma): {
                "ok": True,
                "report": self._estado_report("gamma", orchestrators=[
                    {"run": "run_g1", "intent": "intent/g/intent.md", "branch": "feat/g",
                     "progress": "1/2", "status": "vivo", "paused": False, "open": True},
                ]),
            },
        })
        # Simular muerte de la pasada justo en el 2do notify-send.
        wrapper = (
            "import importlib.machinery, importlib.util, sys\n"
            "loader = importlib.machinery.SourceFileLoader('guardia_mod', sys.argv[1])\n"
            "spec = importlib.util.spec_from_loader('guardia_mod', loader)\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "loader.exec_module(mod)\n"
            "real_notify = mod._enviar_notify_send\n"
            "count = {'n': 0}\n"
            "def die_on_second(title, body):\n"
            "    count['n'] += 1\n"
            "    if count['n'] == 2:\n"
            "        raise SystemExit(9)\n"
            "    return real_notify(title, body)\n"
            "mod._enviar_notify_send = die_on_second\n"
            "sys.exit(mod.main(sys.argv[2:]))\n"
        )
        res_crash = subprocess.run(
            [sys.executable, "-c", wrapper, str(GUARDIA)],
            env=self._env(), capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(res_crash.returncode, 9)
        self.assertEqual(len(self._notify_calls()), 1)
        data = json.loads((self.control_dir / "guardia.json").read_text(encoding="utf-8"))
        self.assertEqual(len(data["episodios"]), 1)

        # La siguiente pasada NO repite el 1er aviso, solo emite el 2do.
        self._advance(3)
        res_ok = self._run()
        self.assertEqual(res_ok.returncode, 0, res_ok.stderr)
        self.assertEqual(len(self._notify_calls()), 2)

    def test_e3_oserror_sale_como_evento_sin_traceback(self):
        archivo_bloqueante = self.base / "not_a_dir"
        archivo_bloqueante.write_text("x", encoding="utf-8")
        env = self._env()
        env["SUPERVISAR_CONTROL_DIR"] = str(archivo_bloqueante / "sub")
        res = subprocess.run(
            [sys.executable, str(GUARDIA)], env=env, capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertNotIn("Traceback", res.stderr)
        ev = self._evento(res.stderr)
        self.assertEqual(ev["outcome"], "error")

    def test_e3_no_entregado_al_reconciliar_no_se_repite_si_la_pasada_muere(self):
        self.assertEqual(self._run().returncode, 0)
        self.claude_mode_file.write_text("not_sent\n", encoding="utf-8")
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[],
        )
        for _ in range(2):
            self._advance(3)
            self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)
        wrapper = (
            "import importlib.machinery, importlib.util, sys\n"
            "loader = importlib.machinery.SourceFileLoader('guardia_mod', sys.argv[1])\n"
            "spec = importlib.util.spec_from_loader('guardia_mod', loader)\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "loader.exec_module(mod)\n"
            "def die(*a, **kw):\n"
            "    raise SystemExit(9)\n"
            "mod._orca_json = die\n"
            "sys.exit(mod.main(sys.argv[2:]))\n"
        )
        self._advance(3)
        muerta = subprocess.run(
            [sys.executable, "-c", wrapper, str(GUARDIA)],
            env=self._env(), capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(muerta.returncode, 9, muerta.stderr)
        self.assertEqual(len(self._notify_calls()), 2)

        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(len(self._notify_calls()), 2)

    def test_a5_clave_vieja_de_worktree_no_deja_supresion_huerfana(self):
        self.assertEqual(self._run().returncode, 0)
        estado_path = self.control_dir / "guardia.json"
        data = json.loads(estado_path.read_text(encoding="utf-8"))
        principal = str(self.alpha.resolve())
        vieja = str(self.base / "repos" / "alpha-viejo")
        data["inventario"]["proyectos"][vieja] = dict(data["inventario"]["proyectos"][principal])
        data["reboot_suppressed"]["projects"][vieja] = {"supervisor": True, "runs": ["run_a1"]}
        estado_path.write_text(json.dumps(data), encoding="utf-8")

        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        data = json.loads(estado_path.read_text(encoding="utf-8"))
        self.assertNotIn(vieja, data["inventario"]["proyectos"])
        self.assertNotIn(vieja, data["reboot_suppressed"]["projects"])

    def test_e1_falla_de_proyecto_sin_inventario_no_queda_contada(self):
        delta = self._init_repo("delta", with_run=True, terminal="term_sup_delta")
        run_file = delta / ".git" / "supervisar" / "run"
        run_file.write_text("basura\n", encoding="utf-8")
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_delta", "path": str(delta), "displayName": "delta", "kind": "git"}],
            terminals=[],
        )
        self.assertEqual(self._run().returncode, 0)
        run_file.unlink()
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        data = json.loads((self.control_dir / "guardia.json").read_text(encoding="utf-8"))
        self.assertNotIn(str(delta.resolve()), data["estado_failures"])

    def test_e1_run_que_no_se_puede_abrir_conserva_inventario(self):
        self.assertEqual(self._run().returncode, 0)
        run_file = self.alpha / ".git" / "supervisar" / "run"
        run_file.unlink()
        run_file.mkdir()
        self._advance(3)
        res = self._run()
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(self._evento(res.stderr)["outcome"], "degraded")
        data = json.loads((self.control_dir / "guardia.json").read_text(encoding="utf-8"))
        self.assertIn(str(self.alpha.resolve()), data["inventario"]["proyectos"])

    def test_e3_oserror_al_guardar_el_estado_sale_como_evento(self):
        wrapper = (
            "import importlib.machinery, importlib.util, sys\n"
            "loader = importlib.machinery.SourceFileLoader('guardia_mod', sys.argv[1])\n"
            "spec = importlib.util.spec_from_loader('guardia_mod', loader)\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "loader.exec_module(mod)\n"
            "def lleno(*a, **kw):\n"
            "    raise OSError(28, 'sin espacio')\n"
            "mod._escribir_estado = lleno\n"
            "sys.exit(mod.main(sys.argv[2:]))\n"
        )
        res = subprocess.run(
            [sys.executable, "-c", wrapper, str(GUARDIA)],
            env=self._env(), capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertNotIn("Traceback", res.stderr)
        self.assertEqual(self._evento(res.stderr)["outcome"], "error")

    def test_t8_aviso_guarda_project_paths_y_common_dirs(self):
        self.claude_mode_file.write_text("not_sent\n", encoding="utf-8")
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "Alpha Visible", "kind": "git"}],
            terminals=[{"handle": "term_sup_alpha", "worktreePath": str(self.alpha), "verdict": "live"}],
        )
        self.assertEqual(self._run().returncode, 0)
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "Alpha Visible", "kind": "git"}],
            terminals=[],
        )
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)
        self._advance(3)
        self.assertEqual(self._run().returncode, 0)

        data = json.loads((self.control_dir / "guardia.json").read_text(encoding="utf-8"))
        aviso = data["avisos_sin_entregar"][0]
        self.assertEqual(aviso["projects"], ["Alpha Visible"])
        self.assertEqual(aviso["project_paths"], [str(self.alpha.resolve())])
        self.assertEqual(aviso["common_dirs"], [str((self.alpha / ".git").resolve())])

        est = subprocess.run(
            [sys.executable, str(ESTADO), "--json"],
            cwd=self.alpha, env=self._env(), capture_output=True, text=True,
        )
        self.assertEqual(est.returncode, 0, est.stderr)
        notices = json.loads(est.stdout)["undelivered_notices"]
        self.assertEqual(len(notices), 1)
        self.assertIn("Alpha Visible", notices[0]["message"])

    def test_a5_dos_worktrees_mismo_repo_son_un_solo_proyecto(self):
        wt = self.base / "repos" / "alpha-wt"
        subprocess.run(
            ["git", "-C", str(self.alpha), "worktree", "add", "-q", "-b", "feat/wt", str(wt)],
            check=True,
        )
        self._write_orca_state(
            ok=True,
            repos=[
                {"id": "r_main", "path": str(self.alpha), "displayName": "alpha", "kind": "git"},
                {"id": "r_wt", "path": str(wt), "displayName": "alpha-wt", "kind": "git"},
            ],
            terminals=[],
        )
        self._write_estado_state({
            str(self.alpha): {
                "ok": True,
                "report": self._estado_report("alpha", orchestrators=[
                    {"run": "run_a1", "intent": "intent/a/intent.md", "branch": "feat/a",
                     "progress": "1/2", "status": "vivo", "paused": False, "open": True},
                ]),
            },
            str(wt): {
                "ok": True,
                "report": self._estado_report("alpha", orchestrators=[
                    {"run": "run_a1", "intent": "intent/a/intent.md", "branch": "feat/a",
                     "progress": "1/2", "status": "vivo", "paused": False, "open": True},
                ]),
            },
        })
        res = self._run()
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads((self.control_dir / "guardia.json").read_text(encoding="utf-8"))
        self.assertEqual(len(data["inventario"]["proyectos"]), 1)
        self.assertEqual(len(self._notify_calls()), 1)

    def test_p9_reinicio_con_push_suprimido_reintenta_y_queda_sin_entregar(self):
        for label, orca_up_on_retry in (("orca_caido", False), ("orca_arriba", True)):
            with self.subTest(case=label):
                self.setUp()
                self.assertEqual(self._run().returncode, 0)
                self.claude_mode_file.write_text("not_sent\n", encoding="utf-8")
                self.boot_id_file.write_text("boot-2\n", encoding="utf-8")
                self._write_orca_state(ok=False)

                # Pasada 1: reinicio -> notify #1 + push intento #1 (not_sent).
                self._advance(3)
                self.assertEqual(self._run().returncode, 0)
                self.assertEqual(len(self._notify_calls()), 1)
                self.assertEqual(len(self._systemd_calls()), 1)

                if orca_up_on_retry:
                    self._write_orca_state(
                        ok=True,
                        repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
                        terminals=[{"handle": "term_sup_alpha", "worktreePath": str(self.alpha), "verdict": "live"}],
                    )

                # Pasada 2 (+3m): reintenta push una vez (intento #2, not_sent).
                self._advance(3)
                self.assertEqual(self._run().returncode, 0)
                self.assertEqual(len(self._notify_calls()), 1)
                self.assertEqual(len(self._systemd_calls()), 2)

                # Pasada 3 (+6m): queda en avisos_sin_entregar + notify #2.
                self._advance(3)
                self.assertEqual(self._run().returncode, 0)
                self.assertEqual(len(self._notify_calls()), 2)
                self.assertEqual(len(self._systemd_calls()), 2)
                data = json.loads((self.control_dir / "guardia.json").read_text(encoding="utf-8"))
                self.assertEqual(len(data["avisos_sin_entregar"]), 1)

    def test_p9_systemd_run_falla_reintenta_y_marca_sin_entregar(self):
        self.assertEqual(self._run().returncode, 0)
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[],
        )
        # Pasada 1: notify #1 + systemd-run falla (attempts=1, status=failed).
        self._advance(3)
        self.assertEqual(self._run(systemd_fail=True).returncode, 0)
        self.assertEqual(len(self._notify_calls()), 1)
        self.assertEqual(len(self._systemd_calls()), 1)
        data1 = json.loads((self.control_dir / "guardia.json").read_text(encoding="utf-8"))
        ep1 = next(iter(data1["episodios"].values()))
        self.assertEqual(ep1["push"]["status"], "failed")
        self.assertEqual(ep1["push"]["reason"], "systemd_run_failed")

        # Pasada 2 (+1m < push timeout): reintenta systemd-run (attempts=2), vuelve a fallar -> undelivered + notify #2.
        self._advance(1)
        self.assertEqual(self._run(systemd_fail=True).returncode, 0)
        self.assertEqual(len(self._notify_calls()), 2)
        self.assertEqual(len(self._systemd_calls()), 2)
        data = json.loads((self.control_dir / "guardia.json").read_text(encoding="utf-8"))
        self.assertEqual(len(data["avisos_sin_entregar"]), 1)
        self.assertEqual(data["avisos_sin_entregar"][0]["reason"], "systemd_run_failed")

        # Pasada 3 (+6m): no reintenta más.
        self._advance(3)
        self.assertEqual(self._run(systemd_fail=True).returncode, 0)
        self.assertEqual(len(self._systemd_calls()), 2)

    def test_p9_falla_solo_terminal_list(self):
        self.assertEqual(self._run().returncode, 0)
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[],
            fail_terminal_list=True,
            error_code="terminal_list_down",
        )
        self._advance(3)
        r1 = self._run()
        self.assertEqual(r1.returncode, 0, r1.stderr)
        ev1 = self._evento(r1.stderr)
        self.assertEqual(ev1["outcome"], "degraded")
        self.assertEqual(ev1["orca_failures"], 1)
        self.assertEqual(ev1["orca_error"], "terminal_list_down")
        self.assertEqual(self._notify_calls(), [])

        self._advance(3)
        r2 = self._run()
        self.assertEqual(r2.returncode, 0, r2.stderr)
        ev2 = self._evento(r2.stderr)
        self.assertEqual(ev2["outcome"], "degraded")
        self.assertEqual(ev2["orca_failures"], 2)
        self.assertEqual(len(self._notify_calls()), 1)
        self.assertIn("orca", " ".join(self._notify_calls()[0]).casefold())


    # --- Chequeos de `main` (REQ-11) ---

    def _activar_chequeos(self, valor="chequeos.yml"):
        subprocess.run(["git", "-C", str(self.alpha), "config", "--local", "supervisar.chequeos", valor], check=True)
        gh = self.bin_dir / "gh"
        gh.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys, time\n"
            "from pathlib import Path\n"
            "args = sys.argv[1:]\n"
            "with open(os.environ['FAKE_GH_LOG'], 'a', encoding='utf-8') as f:\n"
            "    f.write(json.dumps(args) + '\\n')\n"
            "state = json.loads(Path(os.environ['FAKE_GH_STATE']).read_text(encoding='utf-8'))\n"
            "time.sleep(state.get('sleep_s', 0))\n"
            "if state.get('exit'):\n"
            "    sys.stderr.write('secreto-de-gh\\n')\n"
            "    sys.exit(state['exit'])\n"
            "if 'raw' in state:\n"
            "    print(state['raw'])\n"
            "    sys.exit(0)\n"
            "def opt(name):\n"
            "    return args[args.index(name) + 1]\n"
            "rows = [r for r in state['runs'] if r['status'] == opt('--status') and r['event'] == opt('--event')\n"
            "        and r.get('workflow', 'chequeos.yml') == opt('--workflow')\n"
            "        and r['headBranch'] == opt('--branch')]\n"
            "rows.sort(key=lambda r: r['databaseId'], reverse=True)\n"
            "print(json.dumps(rows[:int(opt('--limit'))]))\n",
            encoding="utf-8",
        )
        gh.chmod(0o755)

    @staticmethod
    def _corrida(numero, conclusion="failure", status="completed"):
        sha = f"{numero:040x}"[::-1]
        return {
            "databaseId": numero, "conclusion": conclusion, "status": status, "event": "push",
            "headBranch": "main", "headSha": sha, "url": f"https://github.com/o/r/actions/runs/{numero}",
        }

    def _gh(self, *runs, **extra):
        (self.base / "gh_state.json").write_text(json.dumps({"runs": list(runs), **extra}), encoding="utf-8")

    def _envios(self):
        return [c for c in self._orca_calls() if c[:2] == ["orchestration", "send"]]

    def _asuntos(self):
        return [c[c.index("--subject") + 1] for c in self._envios()]

    def _pasada(self):
        res = self._run()
        self.assertEqual(res.returncode, 0, res.stderr)
        self._advance()
        return self._evento(res.stderr)

    def _guardado(self):
        return json.loads((self.control_dir / "guardia.json").read_text(encoding="utf-8"))

    def test_chequeos_rojos_un_mensaje_por_corrida(self):
        self._activar_chequeos()
        roja = self._corrida(10)
        self._gh(roja)
        self._pasada()
        self._pasada()
        self.assertEqual(self._asuntos(), [f"chequeos en rojo: alpha · {roja['headSha'][:7]}"])
        envio = self._envios()[0]
        self.assertEqual(envio[envio.index("--to") + 1], "run:run_sup_alpha")
        self.assertEqual(envio[envio.index("--from") + 1], "term_sup_alpha")
        cuerpo = envio[envio.index("--body") + 1]
        for dato in ("failure", roja["headSha"], roja["url"]):
            self.assertIn(dato, cuerpo)

        self._gh(roja, self._corrida(11))
        self._pasada()
        self.assertEqual(len(self._envios()), 2)

    def test_chequeos_verdes_callan_y_una_en_curso_no_tapa_la_ultima_terminada(self):
        self._activar_chequeos()
        self._gh(self._corrida(10, "success"))
        ev = self._pasada()
        self.assertEqual(ev["outcome"], "success")
        self.assertEqual(self._envios(), [])

        self._gh(self._corrida(11), self._corrida(12, None, "in_progress"), self._corrida(13, None, "queued"))
        self._pasada()
        self.assertEqual(len(self._envios()), 1)

    def test_chequeos_cancelados_vencidos_neutros_o_salteados_avisan_con_su_resultado(self):
        self._activar_chequeos()
        for numero, resultado in ((10, "cancelled"), (11, "timed_out"), (12, "neutral"), (13, "skipped")):
            self._gh(self._corrida(numero, resultado))
            self._pasada()
            self.assertIn(resultado, self._envios()[-1][self._envios()[-1].index("--body") + 1])
        self.assertEqual(len(self._envios()), 4)

    def test_chequeos_sin_leer_un_aviso_a_la_segunda_pasada_y_las_caidas_siguen(self):
        self._activar_chequeos()
        casos = {
            "gh falla": {"exit": 1},
            "salida no JSON": {"raw": "no es json{"},
            "campo inválido": {"raw": json.dumps([{**self._corrida(1), "headSha": "x; rm"}])},
            "sin corridas": {},
        }
        for nombre, extra in casos.items():
            with self.subTest(nombre):
                (self.control_dir / "guardia.json").unlink(missing_ok=True)
                (self.logs_dir / "orca.jsonl").unlink(missing_ok=True)
                self._gh(**extra)
                ev = self._pasada()
                self.assertEqual(ev["outcome"], "degraded")
                self.assertEqual(self._envios(), [])
                self._pasada()
                self._pasada()
                self.assertEqual(self._asuntos(), ["chequeos sin leer: alpha"])
                self.assertIn("2026-12-20T", self._envios()[0][self._envios()[0].index("--body") + 1])
                self.assertNotIn("secreto-de-gh", json.dumps(self._envios()))

    def test_chequeos_con_gh_ausente_avisan_sin_leer(self):
        self._activar_chequeos()
        (self.bin_dir / "gh").unlink()
        herramientas = self.base / "herramientas"
        herramientas.mkdir()
        for nombre, real in (("git", shutil.which("git")), ("python3", sys.executable)):
            (herramientas / nombre).symlink_to(real)
        env_original = self._env
        self._env = lambda **kw: {**env_original(**kw), "PATH": f"{self.bin_dir}:{herramientas}"}
        self._pasada()
        self._pasada()
        self.assertEqual(self._asuntos(), ["chequeos sin leer: alpha"])

    def test_chequeos_volver_a_leer_rearma_el_aviso(self):
        self._activar_chequeos()
        self._gh(exit=1)
        self._pasada()
        self._pasada()
        self._gh(self._corrida(10, "success"))
        self._pasada()
        self._gh(exit=1)
        self._pasada()
        self.assertEqual(len(self._envios()), 1)
        self._pasada()
        self.assertEqual(self._asuntos(), ["chequeos sin leer: alpha"] * 2)

    def test_chequeos_gh_colgada_no_frena_el_aviso_de_una_caida(self):
        self._activar_chequeos()
        self._gh(sleep_s=40)
        self._write_estado_state({
            str(self.alpha.resolve()): {"report": self._estado_report(
                "alpha",
                orchestrators=[{"run": "run_a1", "intent": "intent/a/intent.md", "status": "sin sesiones y sin cierre",
                                "open": True, "paused": False}],
                caidos=[{"run": "run_a1", "intent": "intent/a/intent.md"}],
            )},
        })
        for _ in range(2):
            inicio = time.monotonic()
            self._pasada()
            self.assertLess(time.monotonic() - inicio, 30)
        self.assertTrue(any("orquestador caído" in json.dumps(c, ensure_ascii=False) for c in self._notify_calls()))
        self.assertEqual(self._asuntos(), ["pregunta: alpha: orquestador caído", "chequeos sin leer: alpha"])

    def test_chequeos_envio_fallido_no_se_anota_y_se_reintenta(self):
        self._activar_chequeos()
        self._gh(self._corrida(10))
        (self.base / "send_mode.txt").write_text("fail", encoding="utf-8")
        ev = self._pasada()
        self.assertEqual(ev["outcome"], "degraded")
        (self.base / "send_mode.txt").write_text("ok", encoding="utf-8")
        self._pasada()
        self._pasada()
        self.assertEqual(len(self._envios()), 2)

    def test_chequeos_retenido_por_borrador_no_repite(self):
        self._activar_chequeos()
        self._gh(self._corrida(10))
        (self.base / "send_mode.txt").write_text("held", encoding="utf-8")
        self._pasada()
        self._pasada()
        self.assertEqual(len(self._envios()), 1)

    def test_chequeos_supervisor_caido_no_anota_y_avisa_al_volver(self):
        self._activar_chequeos()
        self._gh(self._corrida(10))
        vivo = json.loads(self.orca_state_file.read_text(encoding="utf-8"))
        self._write_orca_state(repos=vivo["repos"], terminals=[])
        ev = self._pasada()
        self.assertEqual([a for a in self._asuntos() if a.startswith("chequeos")], [])
        self.assertEqual(ev["chequeos"][str(self.alpha)]["send"], "supervisor_no_vivo")
        # Con el supervisor caído la pasada sigue sana en lo que toca a `chequeos`.
        self.assertNotEqual(ev["code"], "chequeos_failed")
        self.orca_state_file.write_text(json.dumps(vivo), encoding="utf-8")
        self._pasada()
        self.assertEqual(len([a for a in self._asuntos() if a.startswith("chequeos")]), 1)

    def test_chequeos_proyecto_sin_la_clave_no_consulta_ni_avisa(self):
        self._activar_chequeos()
        subprocess.run(["git", "-C", str(self.alpha), "config", "--unset", "supervisar.chequeos"], check=True)
        self._gh(self._corrida(10))
        self._pasada()
        self.assertFalse((self.logs_dir / "gh.jsonl").exists())
        self.assertEqual(self._envios(), [])

    def test_chequeos_valor_que_no_es_un_workflow_no_llega_a_gh(self):
        self._activar_chequeos("--repo=otro/repo")
        self._gh(self._corrida(10))
        self._pasada()
        self._pasada()
        self.assertFalse((self.logs_dir / "gh.jsonl").exists())
        self.assertEqual(self._asuntos(), ["chequeos sin leer: alpha"])

    def test_chequeos_guardia_json_anterior_se_sigue_leyendo(self):
        self._pasada()
        viejo = self._guardado()
        viejo.pop("chequeos", None)
        (self.control_dir / "guardia.json").write_text(json.dumps(viejo), encoding="utf-8")
        self._activar_chequeos()
        self._gh(self._corrida(10))
        self._pasada()
        self.assertEqual(len(self._envios()), 1)
        self.assertEqual(self._guardado()["version"], 1)

    def _segundo_proyecto(self, nombre="gama", display=None):
        """Otro proyecto con supervisor vivo y los chequeos activados, además de alpha."""
        repo = self._init_repo(nombre, with_run=True, terminal=f"term_sup_{nombre}")
        subprocess.run(["git", "-C", str(repo), "config", "--local", "supervisar.chequeos", "chequeos.yml"], check=True)
        orca = json.loads(self.orca_state_file.read_text(encoding="utf-8"))
        self._write_orca_state(
            repos=orca["repos"] + [{"id": nombre, "path": str(repo), "displayName": display or nombre, "kind": "git"}],
            terminals=orca["terminals"]
            + [{"handle": f"term_sup_{nombre}", "worktreePath": str(repo), "verdict": "live"}],
        )
        estados = json.loads(self.estado_state_file.read_text(encoding="utf-8"))
        estados[str(repo)] = {"report": self._estado_report(nombre)}
        self._write_estado_state(estados)

    def test_chequeos_una_corrida_menor_que_la_vista_no_avisa_ni_cambia_lo_guardado(self):
        self._activar_chequeos()
        self._gh(self._corrida(11))
        self._pasada()
        for vieja in (self._corrida(10), self._corrida(10, "success")):
            self._gh(vieja)
            self._pasada()
            self._gh(self._corrida(11))
            self._pasada()
        self.assertEqual(len(self._envios()), 1)

        self._gh(self._corrida(12, "success"))
        self._pasada()
        self._gh(self._corrida(11, "timed_out"))
        self._pasada()
        self.assertEqual(len(self._envios()), 1)

    def test_chequeos_leer_una_corrida_menor_cuenta_como_lectura(self):
        self._activar_chequeos()
        self._gh(self._corrida(11, "success"))
        self._pasada()
        for estado in ({"exit": 1}, None, {"exit": 1}):
            self._gh(self._corrida(10), **(estado or {}))
            self._pasada()
        self.assertEqual(self._envios(), [])

    def test_chequeos_la_misma_corrida_que_pasa_a_verde_y_vuelve_a_rojo_avisa(self):
        self._activar_chequeos()
        for resultado in ("failure", "success", "failure"):
            self._gh(self._corrida(10, resultado))
            self._pasada()
        self.assertEqual(len(self._envios()), 2)

    def test_chequeos_url_con_bytes_no_imprimibles_es_salida_invalida(self):
        self._activar_chequeos()
        for cola in ("\x00x", "\ud800", "\x1b]52;c;ZHVtbXk=\x07", "\u202e", "ñ"):
            with self.subTest(cola=ascii(cola)):
                (self.control_dir / "guardia.json").unlink(missing_ok=True)
                self._gh({**self._corrida(10), "url": "https://github.com/o/r/10" + cola})
                ev = self._pasada()
                self.assertEqual(ev["chequeos"][str(self.alpha)]["code"], "invalid_output")
                self.assertEqual(self._envios(), [])

    def test_chequeos_un_envio_que_falla_no_pierde_lo_anotado_de_otro(self):
        self._activar_chequeos()
        self._gh(self._corrida(10))
        casos = {"nombre con byte nulo": ("alpha\x00x", "ok"), "respuesta que rompe el parser": (None, "nested run:run_sup_alpha")}
        for caso, (display, modo) in casos.items():
            with self.subTest(caso):
                (self.control_dir / "guardia.json").unlink(missing_ok=True)
                (self.logs_dir / "orca.jsonl").unlink(missing_ok=True)
                orca = json.loads(self.orca_state_file.read_text(encoding="utf-8"))
                orca["repos"][0]["displayName"] = display or "alpha"
                self.orca_state_file.write_text(json.dumps(orca), encoding="utf-8")
                if not (self.base / "repos" / "gama").exists():
                    self._segundo_proyecto()
                (self.base / "send_mode.txt").write_text(modo, encoding="utf-8")
                for _ in range(2):
                    ev = self._pasada()
                    self.assertEqual(ev["outcome"], "degraded")
                    self.assertNotEqual(ev["chequeos"][str(self.alpha)]["send"], "accepted")
                gama = [c for c in self._envios() if c[c.index("--to") + 1] == "run:run_sup_gama"]
                self.assertEqual(len(gama), 1)

    def test_chequeos_otro_worktree_del_mismo_repo_no_repite_el_rojo(self):
        self._activar_chequeos()
        self._gh(self._corrida(10))
        otro = self.base / "repos" / "alpha-wt"
        subprocess.run(["git", "-C", str(self.alpha), "worktree", "add", "-q", "-b", "wt", str(otro)], check=True)
        estados = json.loads(self.estado_state_file.read_text(encoding="utf-8"))
        estados[str(otro)] = {"report": self._estado_report("alpha")}
        self._write_estado_state(estados)
        orca = json.loads(self.orca_state_file.read_text(encoding="utf-8"))
        for ruta in (otro, self.alpha, otro):
            self._write_orca_state(
                repos=[{"id": "r", "path": str(ruta), "displayName": "alpha", "kind": "git"}],
                terminals=orca["terminals"],
            )
            self._pasada()
        self.assertEqual(len(self._envios()), 1)

    def test_chequeos_sin_sesion_de_gh_tiene_su_propio_motivo(self):
        self._activar_chequeos()
        self._gh(exit=4)
        ev = self._pasada()
        self.assertEqual(ev["chequeos"][str(self.alpha)]["code"], "gh_auth")
        self._pasada()
        self.assertIn("gh no tiene sesión iniciada", self._envios()[0][self._envios()[0].index("--body") + 1])

    def test_chequeos_config_ilegible_no_se_toma_por_sin_clave(self):
        self._activar_chequeos()
        self._gh(self._corrida(10, "success"))
        self._pasada()
        git = self.bin_dir / "git"
        git.write_text(
            "#!/usr/bin/env python3\n"
            "import os, sys\n"
            "if 'supervisar.chequeos' in sys.argv:\n"
            "    sys.exit(128)\n"
            f"os.execv({shutil.which('git')!r}, ['git', *sys.argv[1:]])\n",
            encoding="utf-8",
        )
        git.chmod(0o755)
        self._pasada()
        self._pasada()
        self.assertEqual(self._asuntos(), ["chequeos sin leer: alpha"])

    def test_chequeos_el_estado_se_guarda_antes_de_enviar(self):
        self._activar_chequeos()
        self._gh(self._corrida(10))
        self._pasada()
        al_enviar = json.loads((self.base / "send_mode.txt.guardia").read_text(encoding="utf-8"))
        self.assertEqual(len(al_enviar.get("chequeos", {})), 1)

    def test_chequeos_send_con_codigo_distinto_de_cero_no_se_anota(self):
        self._activar_chequeos()
        self._gh(self._corrida(10))
        (self.base / "send_mode.txt").write_text("exit1", encoding="utf-8")
        self._pasada()
        self._pasada()
        self.assertEqual(len(self._envios()), 2)

    def test_chequeos_gh_con_error_deja_su_codigo_de_salida_sin_stderr(self):
        self._activar_chequeos()
        self._gh(exit=1)
        res = self._run()
        self.assertEqual(self._evento(res.stderr)["chequeos"][str(self.alpha)], {"code": "gh_failed", "exit_code": 1})
        self.assertNotIn("secreto-de-gh", res.stdout + res.stderr)
        self._gh(exit=4)
        (self.control_dir / "guardia.json").unlink()
        self.assertEqual(self._pasada()["chequeos"][str(self.alpha)], {"code": "gh_auth", "exit_code": 4})

    def test_chequeos_una_pasada_sin_leer_el_run_no_repite_el_rojo(self):
        self._activar_chequeos()
        self._gh(self._corrida(10))
        self._pasada()
        run = self.alpha / ".git" / "supervisar" / "run"
        original = run.read_text(encoding="utf-8")
        run.write_text("no es un run\n", encoding="utf-8")
        self._pasada()
        run.write_text(original, encoding="utf-8")
        self._pasada()
        self.assertEqual(len(self._envios()), 1)

    def test_chequeos_un_repo_sin_common_dir_conserva_lo_anotado_por_el_inventario(self):
        # Si ni el `common_dir` se puede leer, solo el inventario (`preserved_keys`) dice de qué repo es.
        self._activar_chequeos()
        self._gh(self._corrida(10))
        self._pasada()
        git = self.alpha / ".git"
        git.rename(self.alpha / "git-oculto")
        git.write_text("roto\n", encoding="utf-8")
        self._pasada()
        git.unlink()
        (self.alpha / "git-oculto").rename(git)
        self._pasada()
        self.assertEqual(len(self._envios()), 1)

    def test_chequeos_un_worktree_sin_inventario_que_no_lee_conserva_lo_anotado(self):
        # Otra ruta del mismo repo, fuera del inventario: solo `errores_lectura` trae el `common_dir`.
        self._activar_chequeos()
        self._gh(self._corrida(10))
        self._pasada()
        otro = self.base / "repos" / "alpha-wt"
        subprocess.run(["git", "-C", str(self.alpha), "worktree", "add", "-q", "-b", "wt", str(otro)], check=True)
        orca = json.loads(self.orca_state_file.read_text(encoding="utf-8"))
        data = self._guardado()
        data["inventario"]["proyectos"] = {}
        (self.control_dir / "guardia.json").write_text(json.dumps(data), encoding="utf-8")
        run = self.alpha / ".git" / "supervisar" / "run"
        original = run.read_text(encoding="utf-8")
        run.write_text("no es un run\n", encoding="utf-8")
        self._write_orca_state(
            repos=[{"id": "r", "path": str(otro), "displayName": "alpha", "kind": "git"}],
            terminals=orca["terminals"],
        )
        self._pasada()
        run.write_text(original, encoding="utf-8")
        self.orca_state_file.write_text(json.dumps(orca), encoding="utf-8")
        self._pasada()
        self.assertEqual(len(self._envios()), 1)

    def test_chequeos_un_reinicio_corta_las_pasadas_seguidas_sin_leer(self):
        self._activar_chequeos()
        self._gh(exit=1)
        self._pasada()
        self.boot_id_file.write_text("boot-2\n", encoding="utf-8")
        self._pasada()  # la pasada del reinicio no consulta los chequeos
        self._pasada()
        self.assertEqual([a for a in self._asuntos() if a.startswith("chequeos")], [])
        self._pasada()
        self.assertEqual([a for a in self._asuntos() if a.startswith("chequeos")], ["chequeos sin leer: alpha"])
        self.boot_id_file.write_text("boot-3\n", encoding="utf-8")
        for _ in range(3):
            self._pasada()
        self.assertEqual(len([a for a in self._asuntos() if a.startswith("chequeos")]), 1)

    def test_chequeos_config_que_falla_en_un_repo_sin_entrada_no_avisa(self):
        self._activar_chequeos()
        git = self.bin_dir / "git"
        git.write_text(
            "#!/usr/bin/env python3\n"
            "import os, sys\n"
            "if 'supervisar.chequeos' in sys.argv:\n"
            "    sys.exit(128)\n"
            f"os.execv({shutil.which('git')!r}, ['git', *sys.argv[1:]])\n",
            encoding="utf-8",
        )
        git.chmod(0o755)
        self._pasada()
        self._pasada()
        self.assertEqual(self._envios(), [])

    def test_chequeos_envio_colgado_termina_por_el_tope_y_no_se_anota(self):
        self._activar_chequeos()
        self._gh(self._corrida(10))
        (self.base / "send_mode.txt").write_text("hang", encoding="utf-8")
        inicio = time.monotonic()
        ev = self._pasada()
        self.assertLess(time.monotonic() - inicio, 8 + 4)  # SEND_TIMEOUT_S y el resto de la pasada
        self.assertEqual(ev["chequeos"][str(self.alpha)]["send"], "TimeoutExpired")
        self.assertIsNone(self._guardado()["chequeos"][str(self.alpha / ".git")]["notificado"])

    # --- Aviso de caída por Orca (guardia-celular) ---

    @staticmethod
    def _cargar_estado():
        import importlib.machinery, importlib.util
        loader = importlib.machinery.SourceFileLoader("estado_mod_test", str(ESTADO))
        spec = importlib.util.spec_from_loader("estado_mod_test", loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        return mod

    def _caida_alpha(self, run_id="run_a1"):
        return {
            str(self.alpha.resolve()): {
                "ok": True,
                "report": self._estado_report(
                    "alpha",
                    orchestrators=[
                        {"run": run_id, "intent": "intent/feat-a/intent.md", "branch": "feat/a",
                         "progress": "1/2", "status": "sin sesiones y sin cierre", "paused": False, "open": True},
                    ],
                    caidos=[{
                        "run": run_id, "msg_id": "msg_1", "created_at": "2026-12-20T14:55:00Z",
                        "session": "sess1", "profile": "claude",
                        "worktree": str(self.alpha), "status": "inactive",
                        "intent": "intent/feat-a/intent.md", "questions": [],
                    }],
                ),
            }
        }

    def test_orca_aviso_orquestador_caido_tambien_con_supervisor_exited(self):
        estado_mod = self._cargar_estado()
        cdir = str((self.alpha / ".git").resolve())
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[{"handle": "term_sup_alpha", "worktreePath": str(self.alpha), "verdict": "exited", "connected": False}],
        )
        self._write_estado_state(self._caida_alpha())
        ev1 = self._pasada()
        self.assertEqual(ev1["outcome"], "success")
        self.assertEqual(ev1["code"], "ok")
        self.assertEqual(len(self._notify_calls()), 2)
        self.assertEqual(len(self._systemd_calls()), 2)
        # supervisor caído + orquestador caído: ambos mandan una pregunta: al run aunque la pestaña esté exited.
        ep_orq = f"orquestador:{self.alpha.resolve()}:run_a1"
        envios = [c for c in self._envios() if c[c.index("--subject") + 1] == "pregunta: alpha: orquestador caído"]
        self.assertEqual(len(envios), 1)
        envio = envios[0]
        self.assertEqual(envio[envio.index("--to") + 1], "run:run_sup_alpha")
        self.assertEqual(envio[envio.index("--from") + 1], "term_sup_alpha")
        cuerpo = envio[envio.index("--body") + 1]
        options, _, _, context, summary = estado_mod.question_fields(cuerpo)
        self.assertEqual(options, ["a) Visto"])
        self.assertTrue(context)
        self.assertTrue(summary)
        self.assertNotIn(" · ", context)
        self.assertNotIn(" · ", summary)
        self.assertIn("guardia", (context + " " + summary).casefold())
        self.assertIn("a) Visto", summary)

        # Evento con resultado de Orca y push, sin el texto del aviso.
        self.assertEqual(ev1["orca_avisos"][ep_orq], {cdir: "accepted"})
        self.assertEqual(ev1["push_avisos"][ep_orq], "pending")
        self.assertNotIn("orquestador caído", json.dumps(ev1, ensure_ascii=False))
        data1 = self._guardado()
        self.assertEqual(data1["episodios"][ep_orq]["orca"], {cdir: "accepted"})
        self.assertEqual(data1["episodios"][ep_orq]["push"]["status"], "pending")

        # Pasada 2: no repite send ni notify ni push; push pasa a requested (no sent).
        ev2 = self._pasada()
        self.assertEqual(ev2["orca_avisos"][ep_orq], {cdir: "accepted"})
        self.assertEqual(ev2["push_avisos"][ep_orq], "requested")
        self.assertEqual(self._guardado()["episodios"][ep_orq]["push"]["status"], "requested")
        self.assertEqual(len([c for c in self._envios() if c[c.index("--subject") + 1] == "pregunta: alpha: orquestador caído"]), 1)
        self.assertEqual(len(self._notify_calls()), 2)  # 1 orq + 1 sup en pasada 1, 0 en pasada 2
        self.assertEqual(len(self._systemd_calls()), 2)

    def test_orca_aviso_sin_archivo_terminal_o_invalido_manda_from_inexistente(self):
        term_file = self.alpha / ".git" / "supervisar" / "terminal"
        for caso, contenido in (("ausente", None), ("invalido", "no-es-terminal\n")):
            with self.subTest(caso):
                (self.control_dir / "guardia.json").unlink(missing_ok=True)
                (self.logs_dir / "orca.jsonl").unlink(missing_ok=True)
                if contenido is None:
                    term_file.unlink(missing_ok=True)
                else:
                    term_file.write_text(contenido, encoding="utf-8")
                self._write_estado_state(self._caida_alpha())
                ev = self._pasada()
                envios = [c for c in self._envios() if c[c.index("--subject") + 1] == "pregunta: alpha: orquestador caído"]
                self.assertEqual(len(envios), 1)
                self.assertEqual(envios[0][envios[0].index("--to") + 1], "run:run_sup_alpha")
                self.assertEqual(envios[0][envios[0].index("--from") + 1],
                                 "term_00000000-0000-0000-0000-000000000000")
                cdir = str((self.alpha / ".git").resolve())
                ep_orq = f"orquestador:{self.alpha.resolve()}:run_a1"
                self.assertEqual(ev["orca_avisos"][ep_orq], {cdir: "accepted"})

    def test_orca_aviso_falla_reintenta_solo_send_y_degrada(self):
        cdir = str((self.alpha / ".git").resolve())
        ep_orq = f"orquestador:{self.alpha.resolve()}:run_a1"
        self._write_estado_state(self._caida_alpha())
        (self.base / "send_mode.txt").write_text("fail", encoding="utf-8")

        ev1 = self._pasada()
        self.assertEqual(ev1["outcome"], "degraded")
        self.assertEqual(ev1["code"], "orca_aviso_failed")
        self.assertEqual(ev1["orca_avisos"][ep_orq], {cdir: "no_active_sender_terminal"})
        self.assertEqual(len(self._notify_calls()), 1)
        self.assertEqual(len(self._systemd_calls()), 1)
        self.assertEqual(len(self._envios()), 1)

        (self.base / "send_mode.txt").write_text("ok", encoding="utf-8")
        ev2 = self._pasada()
        self.assertEqual(ev2["outcome"], "success")
        self.assertEqual(ev2["code"], "ok")
        self.assertEqual(ev2["orca_avisos"][ep_orq], {cdir: "accepted"})
        self.assertEqual(ev2["push_avisos"][ep_orq], "requested")
        self.assertEqual(len(self._notify_calls()), 1)
        self.assertEqual(len(self._systemd_calls()), 1)
        self.assertEqual(len(self._envios()), 2)

        ev3 = self._pasada()
        self.assertEqual(ev3["outcome"], "success")
        self.assertEqual(len(self._notify_calls()), 1)
        self.assertEqual(len(self._systemd_calls()), 1)
        self.assertEqual(len(self._envios()), 2)

    def test_orca_aviso_recuperado_antes_del_reintento_queda_en_el_evento(self):
        ep_orq = f"orquestador:{self.alpha.resolve()}:run_a1"
        self._write_estado_state(self._caida_alpha())
        (self.base / "send_mode.txt").write_text("fail", encoding="utf-8")
        self._pasada()
        self._write_estado_state({str(self.alpha): {"ok": True, "report": self._estado_report("alpha")}})
        ev = self._pasada()
        self.assertEqual(ev["orca_avisos"][ep_orq], {str((self.alpha / ".git").resolve()): "recuperado"})

    def test_orca_aviso_reinicio_dos_proyectos_no_retira_antes_y_reporta_al_retirar(self):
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
        self._pasada()

        # Reinicio con Orca todavía cerrada.
        self.boot_id_file.write_text("boot-2\n", encoding="utf-8")
        orca_up = self.orca_state_file.read_text(encoding="utf-8")
        self._write_orca_state(ok=False)
        ev_reb = self._pasada()
        ep_reb = "reinicio:boot-2"
        self.assertEqual(self._envios(), [])
        self.assertEqual(len(self._notify_calls()), 1)
        self.assertEqual(len(self._systemd_calls()), 1)
        self.assertEqual(ev_reb["episodios_activos"], 1)
        self.assertEqual(ev_reb["orca_avisos"][ep_reb], {cdir_a: "pending", cdir_g: "pending"})
        self.assertEqual(ev_reb["push_avisos"][ep_reb], "pending")
        self.assertNotIn("Reinicio", json.dumps(ev_reb, ensure_ascii=False))

        # Orca vuelve, todo recuperado, pero el send falla: no retira el episodio.
        self.orca_state_file.write_text(orca_up, encoding="utf-8")
        (self.base / "send_mode.txt").write_text("fail", encoding="utf-8")
        ev_fail = self._pasada()
        self.assertEqual(ev_fail["outcome"], "degraded")
        self.assertEqual(ev_fail["code"], "orca_aviso_failed")
        self.assertEqual(ev_fail["episodios_activos"], 1)
        self.assertEqual(ev_fail["push_avisos"][ep_reb], "requested")
        self.assertIn(ep_reb, self._guardado()["episodios"])

        # Siguiente pasada: send ok -> ambos supervisores reciben 1 pregunta:, episodio retira y evento igual informa.
        (self.base / "send_mode.txt").write_text("ok", encoding="utf-8")
        ev_ok = self._pasada()
        self.assertEqual(ev_ok["outcome"], "success")
        self.assertEqual(ev_ok["orca_avisos"][ep_reb], {cdir_a: "accepted", cdir_g: "accepted"})
        self.assertEqual(ev_ok["push_avisos"][ep_reb], "requested")
        self.assertEqual(ev_ok["episodios_activos"], 0)
        self.assertNotIn(ep_reb, self._guardado()["episodios"])

        envios_ok = [c for c in self._envios() if c[c.index("--subject") + 1].startswith("pregunta: Reinicio")]
        # 2 fallidos + 2 aceptados
        self.assertEqual(len(envios_ok), 4)
        destinos_ultimos = sorted(c[c.index("--to") + 1] for c in envios_ok[-2:])
        self.assertEqual(destinos_ultimos, ["run:run_sup_alpha", "run:run_sup_gamma"])
        self.assertEqual(len(self._notify_calls()), 1)
        self.assertEqual(len(self._systemd_calls()), 1)

        # Otra pasada no vuelve a enviar.
        self._pasada()
        self.assertEqual(len(self._envios()), 4)

    def test_orca_aviso_sin_supervisor_error_lectura_y_aparicion_posterior(self):
        cdir_a = str((self.alpha / ".git").resolve())
        run_file = self.alpha / ".git" / "supervisar" / "run"

        # A) Sin run de supervisor (y sin error de lectura): sin_supervisor, no degrada y no retiene reinicio.
        self._pasada()
        self.boot_id_file.write_text("boot-2\n", encoding="utf-8")
        self._write_orca_state(ok=False)
        self._pasada()
        run_file.unlink()
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[],
        )
        ev = self._pasada()
        self.assertEqual(ev["outcome"], "success")
        self.assertEqual(ev["orca_avisos"]["reinicio:boot-2"], {cdir_a: "sin_supervisor"})
        self.assertEqual(ev["push_avisos"]["reinicio:boot-2"], "requested")
        self.assertEqual(ev["episodios_activos"], 0)
        self.assertEqual(self._envios(), [])

        # B) Error al leer run: sigue pendiente y retiene reinicio.
        run_file.write_text("run_sup_alpha\n", encoding="utf-8")
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[{"handle": "term_sup_alpha", "worktreePath": str(self.alpha), "verdict": "live"}],
        )
        self._pasada()
        self.boot_id_file.write_text("boot-3\n", encoding="utf-8")
        self._write_orca_state(ok=False)
        self._pasada()
        run_file.write_text("invalido\n", encoding="utf-8")
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[],
        )
        ev_err = self._pasada()
        self.assertEqual(ev_err["orca_avisos"]["reinicio:boot-3"], {cdir_a: "pending"})
        self.assertEqual(ev_err["episodios_activos"], 1)
        self.assertEqual(self._envios(), [])

        # C) Estaba sin_supervisor con push todavía pendiente; después aparece supervisor y sale el aviso.
        run_file.unlink()
        data = self._guardado()
        data["episodios"]["reinicio:boot-3"]["push"]["status"] = "pending"
        data["episodios"]["reinicio:boot-3"]["push"]["spawned_at"] = self.clock.timestamp()
        data["reboot_suppressed"] = {"orca": False, "projects": {}}
        (self.control_dir / "guardia.json").write_text(json.dumps(data), encoding="utf-8")
        ev_sin = self._pasada()
        self.assertEqual(ev_sin["orca_avisos"]["reinicio:boot-3"], {cdir_a: "sin_supervisor"})
        self.assertEqual(ev_sin["episodios_activos"], 1)
        self.assertEqual(self._envios(), [])

        run_file.write_text("run_sup_alpha\n", encoding="utf-8")
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[{"handle": "term_sup_alpha", "worktreePath": str(self.alpha), "verdict": "live"}],
        )
        ev_up = self._pasada()
        self.assertEqual(ev_up["orca_avisos"]["reinicio:boot-3"], {cdir_a: "accepted"})
        self.assertEqual(len(self._envios()), 1)
        self.assertTrue(self._asuntos()[0].startswith("pregunta: Reinicio"))

    def test_orca_aviso_episodio_orca_no_intenta_send(self):
        self._pasada()
        self._write_orca_state(ok=False)
        self._pasada()
        ev = self._pasada()
        self.assertIn("orca", ev["push_avisos"])
        self.assertNotIn("orca", ev.get("orca_avisos", {}))
        self.assertNotIn("orca", self._guardado()["episodios"]["orca"])
        self.assertEqual(self._envios(), [])

    def test_orca_aviso_episodio_legado_sin_campo_orca_y_push_sent(self):
        self._pasada()
        cdir_a = str((self.alpha / ".git").resolve())
        data = self._guardado()
        data["episodios"]["reinicio:boot-1"] = {
            "kind": "reinicio",
            "projects": ["alpha"],
            "project_paths": [str(self.alpha.resolve())],
            "common_dirs": [cdir_a],
            "message": "Reinicio de la PC con trabajo abierto en: alpha",
            "opened_at": "2026-12-20T14:50:00Z",
            "push": {
                "status": "sent",
                "attempts": 1,
                "push_id": "p_viejo",
                "spawned_at": self.clock.timestamp(),
                "reason": "mobile_push_requested",
            },
        }
        (self.control_dir / "guardia.json").write_text(json.dumps(data), encoding="utf-8")
        ev = self._pasada()
        self.assertEqual(ev["outcome"], "success")
        self.assertEqual(ev["push_avisos"]["reinicio:boot-1"], "sent")
        self.assertNotIn("reinicio:boot-1", ev.get("orca_avisos", {}))
        self.assertEqual(ev["episodios_activos"], 0)
        self.assertEqual(self._envios(), [])

        # Resultado viejo de guardia-envios con "sent": true también se lee y pasa el episodio a requested.
        envios_dir = self.control_dir / "guardia-envios"
        envios_dir.mkdir(exist_ok=True)
        (envios_dir / "p_envio_viejo.json").write_text(
            json.dumps({"id": "p_envio_viejo", "sent": True, "reason": "mobile_push_requested",
                        "finished_at": "2026-12-20T15:00:00Z"}),
            encoding="utf-8",
        )
        data = self._guardado()
        data["episodios"]["reinicio:boot-1"] = {
            "kind": "reinicio",
            "projects": ["alpha"],
            "project_paths": [str(self.alpha.resolve())],
            "common_dirs": [cdir_a],
            "message": "Reinicio de la PC con trabajo abierto en: alpha",
            "opened_at": "2026-12-20T15:00:00Z",
            "push": {
                "status": "pending",
                "attempts": 1,
                "push_id": "p_envio_viejo",
                "spawned_at": self.clock.timestamp(),
                "reason": None,
            },
        }
        (self.control_dir / "guardia.json").write_text(json.dumps(data), encoding="utf-8")
        ev2 = self._pasada()
        self.assertEqual(ev2["push_avisos"]["reinicio:boot-1"], "requested")
        self.assertEqual(self._envios(), [])

    def test_orca_aviso_validar_campo_orca_en_guardia_json(self):
        self._pasada()
        base = self._guardado()
        base["episodios"]["reinicio:boot-1"] = {
            "kind": "reinicio", "projects": ["alpha"], "project_paths": [], "common_dirs": [],
            "message": "x", "opened_at": "2026-12-20T15:00:00Z",
            "push": {"status": "requested", "attempts": 1, "push_id": "p_1", "spawned_at": 1, "reason": None},
        }
        for malo in (None, ["a"], {"/repo/.git": 123}, {"": "pending"}, {"/repo/.git": ""}):
            with self.subTest(orca=malo):
                roto = json.loads(json.dumps(base))
                roto["episodios"]["reinicio:boot-1"]["orca"] = malo
                crudo = json.dumps(roto).encode("utf-8")
                (self.control_dir / "guardia.json").write_bytes(crudo)
                res = self._run()
                self.assertEqual(res.returncode, 1, res.stderr)
                ev = self._evento(res.stderr)
                self.assertEqual(ev["code"], "invalid_guardia_state")
                self.assertEqual((self.control_dir / "guardia.json").read_bytes(), crudo)

    def test_orca_aviso_guarda_aceptado_apenas_vuelve_y_paralelo_aisla_falla(self):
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
            str(self.alpha): {"ok": True, "report": self._estado_report("alpha")},
            str(gamma): {"ok": True, "report": self._estado_report("gamma")},
        })
        self._pasada()
        data = self._guardado()
        data["episodios"]["reinicio:boot-1"] = {
            "kind": "reinicio",
            "projects": ["alpha", "gamma"],
            "project_paths": [str(self.alpha.resolve()), str(gamma.resolve())],
            "common_dirs": [cdir_a, cdir_g],
            "message": "Reinicio de la PC con trabajo abierto en: alpha, gamma",
            "opened_at": "2026-12-20T15:00:00Z",
            "push": {"status": "requested", "attempts": 1, "push_id": "p_1",
                     "spawned_at": self.clock.timestamp(), "reason": "mobile_push_requested"},
            "orca": {cdir_a: "pending", cdir_g: "pending"},
        }
        (self.control_dir / "guardia.json").write_text(json.dumps(data), encoding="utf-8")

        # Caso 1: apenas vuelve el 1ro aceptado ya queda en disco antes de que termine el 2do;
        # y una excepción en el 2do no pierde lo anotado del 1ro.
        wrapper = (
            "import importlib.machinery, importlib.util, json, sys, time\n"
            "from pathlib import Path\n"
            "loader = importlib.machinery.SourceFileLoader('guardia_mod', sys.argv[1])\n"
            "spec = importlib.util.spec_from_loader('guardia_mod', loader)\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "loader.exec_module(mod)\n"
            "real_send = mod._enviar_al_supervisor\n"
            f"gpath = Path({str(self.control_dir / 'guardia.json')!r})\n"
            f"cdir_a = {cdir_a!r}\n"
            "def send_then_die(run, term, subj, body):\n"
            "    if run == 'run_sup_alpha':\n"
            "        return real_send(run, term, subj, body)\n"
            "    deadline = time.monotonic() + 2.0\n"
            "    visto = False\n"
            "    while time.monotonic() < deadline:\n"
            "        ep = json.loads(gpath.read_text(encoding='utf-8'))['episodios']['reinicio:boot-1']\n"
            "        if ep['orca'][cdir_a] == 'accepted':\n"
            "            visto = True\n"
            "            break\n"
            "        time.sleep(0.02)\n"
            "    if not visto:\n"
            "        raise AssertionError('alpha no se guardo antes de que termine gamma')\n"
            "    raise RuntimeError('boom')\n"
            "mod._enviar_al_supervisor = send_then_die\n"
            "sys.exit(mod.main(sys.argv[2:]))\n"
        )
        res = subprocess.run([sys.executable, "-c", wrapper, str(GUARDIA)],
                             env=self._env(), capture_output=True, text=True, timeout=30)
        self.assertEqual(res.returncode, 0, res.stderr)
        guardado = self._guardado()["episodios"]["reinicio:boot-1"]["orca"]
        self.assertEqual(guardado[cdir_a], "accepted")
        self.assertEqual(guardado[cdir_g], "RuntimeError")
        ev = self._evento(res.stderr)
        self.assertEqual(ev["outcome"], "degraded")
        self.assertEqual(ev["code"], "orca_aviso_failed")

        # Caso 2: segunda pasada solo reintenta gamma; no repite alpha.
        (self.logs_dir / "orca.jsonl").unlink(missing_ok=True)
        ev2 = self._pasada()
        self.assertEqual(ev2["outcome"], "success")
        destinos = [c[c.index("--to") + 1] for c in self._envios()]
        self.assertEqual(destinos, ["run:run_sup_gamma"])

        # Caso 3: respuesta rota en alpha (nested) no impide guardar accepted en gamma.
        data = self._guardado()
        data["episodios"]["reinicio:boot-2"] = {
            "kind": "reinicio",
            "projects": ["alpha", "gamma"],
            "project_paths": [str(self.alpha.resolve()), str(gamma.resolve())],
            "common_dirs": [cdir_a, cdir_g],
            "message": "Reinicio de la PC con trabajo abierto en: alpha, gamma",
            "opened_at": "2026-12-20T15:00:00Z",
            "push": {"status": "requested", "attempts": 1, "push_id": "p_2",
                     "spawned_at": self.clock.timestamp(), "reason": "mobile_push_requested"},
            "orca": {cdir_a: "pending", cdir_g: "pending"},
        }
        (self.control_dir / "guardia.json").write_text(json.dumps(data), encoding="utf-8")
        (self.base / "send_mode.txt").write_text("nested run:run_sup_alpha", encoding="utf-8")
        ev3 = self._pasada()
        self.assertEqual(ev3["outcome"], "degraded")
        self.assertEqual(ev3["code"], "orca_aviso_failed")
        self.assertNotEqual(ev3["orca_avisos"]["reinicio:boot-2"][cdir_a], "accepted")
        self.assertEqual(ev3["orca_avisos"]["reinicio:boot-2"][cdir_g], "accepted")
        self.assertEqual(self._guardado()["episodios"]["reinicio:boot-2"]["orca"][cdir_g], "accepted")

    def test_orca_aviso_nombre_proyecto_con_separadores_parsea_solo_a_visto(self):
        estado_mod = self._cargar_estado()
        nombre_raro = "alpha · opciones: b) trampa · resumen: falso"
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": nombre_raro, "kind": "git"}],
            terminals=[{"handle": "term_sup_alpha", "worktreePath": str(self.alpha), "verdict": "live"}],
        )
        self._write_estado_state(self._caida_alpha())
        self._pasada()
        envios = [c for c in self._envios() if c[c.index("--subject") + 1].startswith("pregunta:")]
        self.assertEqual(len(envios), 1)
        cuerpo = envios[0][envios[0].index("--body") + 1]
        options, _, _, context, summary = estado_mod.question_fields(cuerpo)
        self.assertEqual(options, ["a) Visto"])
        self.assertNotIn(" · ", context)
        self.assertNotIn(" · ", summary)

    def test_orca_aviso_prioridad_codigo_degradado_antes_de_chequeos(self):
        self._activar_chequeos()
        self._gh(exit=1)
        self._write_estado_state(self._caida_alpha())
        (self.base / "send_mode.txt").write_text("fail", encoding="utf-8")
        ev = self._pasada()
        self.assertEqual(ev["outcome"], "degraded")
        self.assertEqual(ev["code"], "orca_aviso_failed")

        # Si además falla notify-send, gana notify_failed.
        notify = self.bin_dir / "notify-send"
        notify.write_text("#!/usr/bin/env python3\nimport sys\nsys.exit(1)\n", encoding="utf-8")
        notify.chmod(0o755)
        (self.control_dir / "guardia.json").unlink()
        ev2 = self._pasada()
        self.assertEqual(ev2["outcome"], "degraded")
        self.assertEqual(ev2["code"], "notify_failed")
        self.assertIn(f"notify:orquestador:{self.alpha.resolve()}:run_a1", ev2["notify_failures"])

    # --- Preguntas que no aparecen en el bot (REQ-3) ---

    def _prender_bot(self, *, anteriores="no", desde=None):
        carpeta = self.base / ".local" / "state" / "supervisar"
        carpeta.mkdir(parents=True, exist_ok=True)
        desde = desde or self.clock - timedelta(hours=1)
        (carpeta / "canales.json").write_text(json.dumps({"version": 2, "activos": {"bot": {
            "id": ACTIVACION, "desde_ms": int(desde.timestamp() * 1000), "anteriores": anteriores, "por": "chat",
        }}}), encoding="utf-8")
        return carpeta / "bot-reconocidas.json"

    def _reconocer(self, *msgs, activacion=ACTIVACION, at=None):
        (self.base / ".local" / "state" / "supervisar" / "bot-reconocidas.json").write_text(json.dumps({
            "version": 1, "activacion": activacion,
            "at": int((at or self.clock).timestamp()), "reconocidas": list(msgs),
        }), encoding="utf-8")

    def _pregunta(self, msg_id, *, edad=600, run="run_a1", orq="orq-feat-a", **extra):
        creada = (self.clock - timedelta(seconds=edad)).strftime("%Y-%m-%dT%H:%M:%SZ")
        return {"msg_id": msg_id, "run": run, "orchestrator": orq, "created_at": creada,
                "options": ["a) Sí", "b) No"], "question": "¿Texto confidencial?", **extra}

    def _abiertas(self, *preguntas, caidas=()):
        caidos = [{"run": "run_c1", "intent": "intent/feat-c/intent.md", "questions": list(caidas)}] if caidas else []
        self._write_estado_state({str(self.alpha): {
            "ok": True, "report": self._estado_report("alpha", questions=list(preguntas), caidos=caidos),
        }})

    def _sin_item(self):
        return [a.removeprefix("pregunta: ") for a in self._asuntos() if "bot" in a]

    def test_universo_del_fixture_compartido(self):
        loader = SourceFileLoader("guardia_universo", str(GUARDIA))
        guardia = module_from_spec(spec_from_loader(loader.name, loader))
        loader.exec_module(guardia)
        casos = json.loads(UNIVERSO.read_text(encoding="utf-8"))["casos"]
        for caso in casos:
            with self.subTest(caso["nombre"]):
                act = caso["activacion"]
                universo = guardia._universo_bot(caso, act["desde_ms"], act["anteriores"])
                self.assertEqual(sorted(universo), caso["ids"])

    def test_sin_item_599_no_y_600_si_una_sola_vez_sin_la_pregunta(self):
        self._prender_bot()
        self._abiertas(self._pregunta("msg_p1", edad=599))
        self._reconocer()
        self._pasada()
        self.assertEqual(self._sin_item(), [])
        self.clock -= timedelta(seconds=179)  # la pasada adelantó 180: queda en 600
        self._reconocer()
        self._pasada()
        self.assertEqual(self._sin_item(), ["alpha: una pregunta de orq-feat-a no aparece en el bot"])
        self.assertEqual(len(self._notify_calls()), 1)
        self.assertEqual(len(self._claude_calls()), 1)
        envio = self._envios()[0]
        self.assertIn("opciones: a) Visto", envio[envio.index("--body") + 1])
        self.assertNotIn("confidencial", json.dumps([self._orca_calls(), self._notify_calls(), self._guardado()]))
        self._reconocer()
        self._pasada()
        self.assertEqual(len(self._sin_item()), 1)

    def test_sin_item_no_avisa(self):
        archivo = self._prender_bot()
        for nombre, pregunta, reconocidas in (
            ("reconocida", {}, ("msg_p1",)),
            ("aviso", {"options": ["a) Visto"]}, ()),
            ("texto libre", {"free_text": "otra"}, ()),
        ):
            with self.subTest(nombre):
                self._abiertas(self._pregunta("msg_p1", **pregunta))
                self._reconocer(*reconocidas)
                self._pasada()
                self.assertEqual(self._sin_item(), [])
        for anteriores in ("no", "pendiente"):
            with self.subTest(anteriores=anteriores):
                self._prender_bot(anteriores=anteriores, desde=self.clock)
                self._abiertas(self._pregunta("msg_p1", edad=900))
                self._reconocer()
                self._pasada()
                self.assertEqual(self._sin_item(), [])
        with self.subTest("bot apagado"):
            (archivo.parent / "canales.json").unlink()
            self._pasada()
            self.assertEqual(self._sin_item(), [])

    def test_sin_item_cuenta_desde_la_activacion_si_la_pregunta_es_anterior(self):
        self._prender_bot(anteriores="si", desde=self.clock - timedelta(seconds=599))
        self._abiertas(self._pregunta("msg_p1", edad=7200))
        self._reconocer()
        self._pasada()
        self.assertEqual(self._sin_item(), [])
        self._reconocer()
        self._pasada()
        self.assertEqual(len(self._sin_item()), 1)

    def test_sin_item_junta_por_proyecto_incluye_caidos_y_al_supervisor(self):
        self._prender_bot()
        self._abiertas(self._pregunta("msg_p1", run=None, orq="orq-?"),
                       caidas=[self._pregunta("msg_p2", run="run_c1", orq="orq-feat-c")])
        self._reconocer()
        self._pasada()
        self.assertEqual(self._sin_item(),
                         ["alpha: 2 preguntas no aparecen en el bot (del supervisor, orq-feat-c)"])

    def test_sin_item_del_supervisor_en_singular(self):
        self._prender_bot()
        self._abiertas(self._pregunta("msg_p1", run=None, orq="orq-?"))
        self._reconocer()
        self._pasada()
        self.assertEqual(self._sin_item(), ["alpha: una pregunta del supervisor no aparece en el bot"])

    def test_sin_item_no_repite_aunque_estado_falle_en_el_medio(self):
        self._prender_bot()
        self._abiertas(self._pregunta("msg_p1"))
        self._reconocer()
        self._pasada()
        self._write_estado_state({str(self.alpha): {"ok": False}})
        for _ in range(2):
            self._pasada()
        self._abiertas(self._pregunta("msg_p1", edad=1200))
        self._reconocer()
        self._pasada()
        self.assertEqual(len(self._sin_item()), 1)
        # Contestada, el episodio se va; otra pregunta vuelve a avisar.
        self._abiertas()
        self._reconocer()
        self._pasada()
        self.assertEqual([k for k in self._guardado()["episodios"] if k.startswith("sin-item:")], [])
        self._abiertas(self._pregunta("msg_p2"))
        self._reconocer()
        self._pasada()
        self.assertEqual(len(self._sin_item()), 2)

    def test_sin_item_sobrevive_a_un_reinicio_sin_repetir(self):
        self._prender_bot()
        self._write_estado_state({str(self.alpha): {"ok": True, "report": self._estado_report(
            "alpha", questions=[self._pregunta("msg_p1")],
            orchestrators=[{"run": "run_a1", "intent": "intent/feat-a/intent.md", "status": "vivo", "open": True}])}})
        self._reconocer()
        self._pasada()
        self.boot_id_file.write_text("boot-2\n", encoding="utf-8")
        self._pasada()
        self._reconocer()
        self._pasada()
        self.assertEqual(len(self._sin_item()), 1)

    def test_archivo_del_bot_viejo_en_una_pasada_no_y_en_dos_si_uno_solo(self):
        self._prender_bot()
        self._abiertas(self._pregunta("msg_p1"))
        viejo = self.clock - timedelta(seconds=301)
        self._reconocer(at=viejo)
        self._pasada()
        self.assertEqual(self._sin_item(), [])
        self._reconocer()  # el plugin volvió: la racha se corta
        self._reconocer("msg_p1")
        self._pasada()
        for nombre, preparar in (
            ("viejo", lambda: self._reconocer(at=viejo)),
            ("otra activación", lambda: self._reconocer(activacion="b" * 32)),
            ("inválido", lambda: (self.base / ".local/state/supervisar/bot-reconocidas.json").write_text("{")),
        ):
            with self.subTest(nombre):
                self._abiertas()
                self._reconocer()
                self._pasada()
                antes = len(self._sin_item())
                self._abiertas(self._pregunta("msg_p1"), self._pregunta("msg_p2"))
                preparar()
                self._pasada()
                self.assertEqual(len(self._sin_item()), antes)
                for _ in range(3):
                    preparar()
                    self._pasada()
                self.assertEqual(self._sin_item()[antes:], ["El bot no confirma preguntas de alpha (orq-feat-a)"])

    def test_archivo_del_bot_recuperado_no_vuelve_a_avisar_las_mismas(self):
        self._prender_bot()
        self._abiertas(self._pregunta("msg_p1"))
        for _ in range(2):
            self._reconocer(at=self.clock - timedelta(seconds=301))
            self._pasada()
        self._reconocer()
        self._pasada()
        self.assertEqual(len(self._sin_item()), 1)

    def test_sin_archivo_del_bot_degrada_sin_avisar(self):
        self._prender_bot()
        self._abiertas(self._pregunta("msg_p1"))
        for _ in range(2):
            ev = self._pasada()
        self.assertEqual((ev["outcome"], ev["code"]), ("degraded", "sin_archivo_bot"))
        self.assertEqual(self._envios(), [])

    def test_sin_item_con_el_envio_fallido_no_genera_otro_aviso(self):
        self._prender_bot()
        self._abiertas(self._pregunta("msg_p1"))
        self._reconocer()
        (self.base / "send_mode.txt").write_text("fail", encoding="utf-8")
        ev = self._pasada()
        self.assertEqual(ev["code"], "orca_aviso_failed")
        # El propio aviso queda como pregunta abierta y sin ítem: no cuenta.
        self._abiertas(self._pregunta("msg_p1", edad=1200),
                       self._pregunta("msg_aviso", run=None, options=["a) Visto"]))
        (self.base / "send_mode.txt").write_text("ok", encoding="utf-8")
        self._reconocer()
        self._pasada()
        self.assertEqual(len(set(self._sin_item())), 1)
        self.assertEqual(len(self._guardado()["episodios"]), 1)
        self.assertEqual(len(self._notify_calls()), 1)

    def test_error_propio_del_bot_no_frena_los_avisos_de_caidas(self):
        self._prender_bot()
        self._write_estado_state(self._caida_alpha())
        report = json.loads(self.estado_state_file.read_text(encoding="utf-8"))
        report[str(self.alpha.resolve())]["report"]["questions"] = [self._pregunta("msg_p1", created_at="ayer")]
        self._write_estado_state(report)
        self._reconocer()
        ev = self._pasada()
        self.assertEqual((ev["outcome"], ev["code"]), ("degraded", "bot_failed"))
        self.assertEqual(ev["bot_error"], "ValueError")
        self.assertIn("pregunta: alpha: orquestador caído", self._asuntos())

if __name__ == "__main__":
    unittest.main()
