"""Tests para el hook supervisar/skills/supervisar/scripts/traspaso (Tarea 2)."""
import ast
from datetime import date, timedelta
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import random
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "supervisar" / "scripts" / "traspaso"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
PLUGIN_JSON = Path(__file__).resolve().parents[2] / ".claude-plugin" / "plugin.json"

FIXTURE_CON_RUN = (FIXTURES / "run-current-con-run.json").read_text(encoding="utf-8")
FIXTURE_SIN_RUN = (FIXTURES / "run-current-sin-run.json").read_text(encoding="utf-8")
FIXTURE_SIN_PANEL = (FIXTURES / "run-current-sin-panel.json").read_text(encoding="utf-8")
FIXTURE_SIN_PANEL_ERR = (FIXTURES / "run-current-sin-panel.stderr").read_text(encoding="utf-8")
FIXTURE_TERMINAL_CREATE = (FIXTURES / "terminal-create.json").read_text(encoding="utf-8")


def _escribir_transcript(
    ruta: Path,
    turnos_tokens: list[int],
    *,
    entrypoint: str = "cli",
    titulo: str = "",
    compact_al_final: bool = False,
    tool_use_ids_ultimo: list[str] | None = None,
    modelo: str = "claude-opus-5",
    nacio_sobre: bool = False,
) -> None:
    lineas: list[str] = []
    if entrypoint:
        lineas.append(json.dumps({"type": "user", "entrypoint": entrypoint, "message": {"role": "user", "content": "hola"}}))
    if titulo:
        lineas.append(json.dumps({"type": "custom-title", "customTitle": titulo}))
    if not nacio_sobre and turnos_tokens:
        lineas.append(
            json.dumps(
                {
                    "type": "assistant",
                    "message": {
                        "id": "msg_0",
                        "model": modelo,
                        "usage": {"input_tokens": 10_000},
                        "content": [{"type": "text", "text": "ok"}],
                    },
                }
            )
        )
    for idx, tokens in enumerate(turnos_tokens, start=1):
        contenido: list[dict] = [{"type": "text", "text": "ok"}]
        if idx == len(turnos_tokens) and tool_use_ids_ultimo:
            for tid in tool_use_ids_ultimo:
                contenido.append({"type": "tool_use", "id": tid, "name": "Bash", "input": {}})
        lineas.append(
            json.dumps(
                {
                    "type": "assistant",
                    "message": {
                        "id": f"msg_{idx}",
                        "model": modelo,
                        "usage": {"input_tokens": tokens},
                        "content": contenido,
                    },
                }
            )
        )
    if compact_al_final:
        lineas.append(json.dumps({"type": "system", "subtype": "compact_boundary"}))
    ruta.write_text("\n".join(lineas) + ("\n" if lineas else ""), encoding="utf-8")


class TraspasoTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.config = self.home / ".claude"
        (self.config / "context-window").mkdir(parents=True)
        self.bin_dir = self.root / "bin"
        self.bin_dir.mkdir()
        self.repo = self.root / "mi-repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        self.sup_dir = self.repo / ".git" / "supervisar"
        self.sup_dir.mkdir(parents=True)
        self.orca_calls = self.root / "orca.calls"
        self.session_id = "ses-test-1"
        self.transcript = self.root / f"{self.session_id}.jsonl"
        (self.config / "context-window" / self.session_id).write_text("1000000", encoding="utf-8")
        self.log_path = self.home / ".local" / "state" / "supervisar" / "traspaso.log"
        self.state_path = self.home / ".local" / "state" / "supervisar" / "traspaso" / f"{self.session_id}.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _instalar_orca_falso(
        self,
        *,
        run_current_stdout: str = FIXTURE_CON_RUN,
        run_current_stderr: str = "",
        run_current_rc: int = 0,
        sleep_s: float = 0.0,
    ) -> None:
        script = self.bin_dir / "orca"
        payload = {
            "stdout": run_current_stdout,
            "stderr": run_current_stderr,
            "rc": run_current_rc,
            "sleep": sleep_s,
            "terminal_create": FIXTURE_TERMINAL_CREATE,
            "calls": str(self.orca_calls),
        }
        script.write_text(
            "#!/usr/bin/env python3\n"
            "import json, sys, time\n"
            f"CFG = {json.dumps(payload)}\n"
            "with open(CFG['calls'], 'a', encoding='utf-8') as f:\n"
            "    f.write(json.dumps(sys.argv[1:]) + '\\n')\n"
            "if CFG['sleep']:\n"
            "    time.sleep(CFG['sleep'])\n"
            "if sys.argv[1:3] == ['orchestration', 'run-current']:\n"
            "    sys.stdout.write(CFG['stdout'])\n"
            "    sys.stderr.write(CFG['stderr'])\n"
            "    sys.exit(CFG['rc'])\n"
            "if sys.argv[1:3] == ['terminal', 'create']:\n"
            "    sys.stdout.write(CFG['terminal_create'])\n"
            "    sys.exit(0)\n"
            "sys.exit(1)\n",
            encoding="utf-8",
        )
        script.chmod(script.stat().st_mode | stat.S_IXUSR)

    def _correr_hook(
        self,
        payload: dict | str,
        *,
        env_extra: dict[str, str] | None = None,
        sin_orca: bool = False,
    ) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        env["HOME"] = str(self.home)
        env["CLAUDE_CONFIG_DIR"] = str(self.config)
        path_parts = [str(self.bin_dir)] if not sin_orca else []
        path_parts.extend(p for p in env.get("PATH", "").split(os.pathsep) if p and not (sin_orca and (Path(p) / "orca").exists()))
        env["PATH"] = os.pathsep.join(path_parts)
        env.pop("SUPERVISAR_TRASPASO_UMBRAL", None)
        env.pop("SUPERVISAR_TRASPASO_AHORA", None)
        env.pop("CLAUDE_CODE_ENTRYPOINT", None)
        env["ORCA_TERMINAL_HANDLE"] = "term_test_propio"
        if env_extra:
            env.update(env_extra)
        raw = payload if isinstance(payload, str) else json.dumps(payload)
        return subprocess.run(
            [sys.executable, "-B", str(SCRIPT)],
            input=raw,
            text=True,
            capture_output=True,
            env=env,
            timeout=10,
        )

    def _leer_log(self) -> list[dict]:
        if not self.log_path.exists():
            return []
        return [json.loads(line) for line in self.log_path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def _base_payload(self, event: str, **extra) -> dict:
        data = {
            "session_id": self.session_id,
            "transcript_path": str(self.transcript),
            "cwd": str(self.repo),
            "hook_event_name": event,
        }
        data.update(extra)
        return data

    def _post_tool_batch(self, tool_use_id: str | None = None, **extra) -> dict:
        calls = []
        if tool_use_id:
            calls.append({"tool_name": "Bash", "tool_input": {"command": "echo ok"}, "tool_use_id": tool_use_id, "tool_response": "ok"})
        return self._base_payload("PostToolBatch", tool_calls=calls, **extra)

    def _pre_tool_use(self, tool_name: str, tool_input: dict, tool_use_id: str = "toolu_1", **extra) -> dict:
        return self._base_payload("PreToolUse", tool_name=tool_name, tool_input=tool_input, tool_use_id=tool_use_id, **extra)

    def _pre_bash(self, command: str, **extra) -> subprocess.CompletedProcess[str]:
        return self._correr_hook(self._pre_tool_use("Bash", {"command": command}, **extra))

    def _assert_permitido(self, res: subprocess.CompletedProcess[str], msg: str = "") -> None:
        self.assertEqual(res.returncode, 0, msg or res.stderr)
        self.assertEqual(res.stdout.strip(), "", msg or f"Esperaba salida vacía, obtuve: {res.stdout}")

    def _assert_denegado(self, res: subprocess.CompletedProcess[str], msg: str = "") -> str:
        self.assertEqual(res.returncode, 0, msg or res.stderr)
        self.assertTrue(res.stdout.strip(), msg or "Esperaba permissionDecision=deny")
        data = json.loads(res.stdout)
        hso = data["hookSpecificOutput"]
        self.assertEqual(hso["hookEventName"], "PreToolUse", msg)
        self.assertEqual(hso["permissionDecision"], "deny", msg)
        return hso["permissionDecisionReason"]

    def _assert_stop_contexto(self, data: dict, msg: str = "") -> str:
        self.assertNotIn("decision", data, msg)
        self.assertNotIn("reason", data, msg)
        hso = data["hookSpecificOutput"]
        self.assertEqual(hso["hookEventName"], "Stop", msg)
        return hso["additionalContext"]


class PluginJsonTest(unittest.TestCase):
    def test_registra_hooks_con_timeout_y_matchers(self) -> None:
        data = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
        hooks = data["hooks"]

        for evento in ("PostToolBatch", "PreToolUse", "Stop", "StopFailure"):
            self.assertIn(evento, hooks)
            grupos = hooks[evento]
            self.assertEqual(len(grupos), 1)
            entry = grupos[0]["hooks"][0]
            self.assertEqual(entry["type"], "command")
            self.assertEqual(entry["timeout"], 10)
            self.assertIn("traspaso", entry["command"])
            self.assertNotIn("onFailure", entry)

        self.assertNotIn("matcher", hooks["PostToolBatch"][0])
        self.assertEqual(hooks["PreToolUse"][0]["matcher"], "Bash|Agent|Task|Workflow")
        self.assertEqual(hooks["StopFailure"][0]["matcher"], "rate_limit")


class PostToolBatchTest(TraspasoTestBase):
    def test_turnos_1_5_y_6(self) -> None:
        self._instalar_orca_falso()

        for turno, esperado in (
            (1, "Quedan 5 turnos"),
            (5, "Queda 1 turno"),
            (6, "sin margen"),
        ):
            with self.subTest(turno=turno):
                _escribir_transcript(self.transcript, [300_000] * turno)
                res = self._correr_hook(self._post_tool_batch())
                self.assertEqual(res.returncode, 0, res.stderr)
                data = json.loads(res.stdout)
                hso = data["hookSpecificOutput"]
                self.assertEqual(hso["hookEventName"], "PostToolBatch")
                self.assertIn(esperado, hso["additionalContext"])
                self.assertIn("handoff-clear", hso["additionalContext"])

    def test_tool_use_id_ausente_suma_turno_en_post_tool_batch(self) -> None:
        self._instalar_orca_falso()
        _escribir_transcript(self.transcript, [300_000] * 5)
        res = self._correr_hook(self._post_tool_batch(tool_use_id="toolu_nuevo"))
        self.assertEqual(res.returncode, 0, res.stderr)
        ctx = json.loads(res.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("sin margen", ctx)

    def test_bajo_umbral_no_llama_orca(self) -> None:
        self._instalar_orca_falso()
        _escribir_transcript(self.transcript, [299_999])
        res = self._correr_hook(self._post_tool_batch())
        self._assert_permitido(res)
        self.assertFalse(self.orca_calls.exists())

    def test_compact_boundary_sin_turnos_nuevos_no_ordena_ni_llama_orca(self) -> None:
        self._instalar_orca_falso()
        _escribir_transcript(self.transcript, [400_000] * 6, compact_al_final=True)
        res = self._correr_hook(self._post_tool_batch())
        self._assert_permitido(res)
        self.assertFalse(self.orca_calls.exists())

    def test_umbral_por_variable_de_entorno(self) -> None:
        self._instalar_orca_falso()
        _escribir_transcript(self.transcript, [100_000])  # 10 %
        res = self._correr_hook(self._post_tool_batch(), env_extra={"SUPERVISAR_TRASPASO_UMBRAL": "5"})
        self.assertEqual(res.returncode, 0)
        self.assertIn("Quedan 5 turnos", json.loads(res.stdout)["hookSpecificOutput"]["additionalContext"])

        for invalido in ("0", "100", "-5", "abc", "12.5", ""):
            with self.subTest(umbral=invalido):
                res = self._correr_hook(self._post_tool_batch(), env_extra={"SUPERVISAR_TRASPASO_UMBRAL": invalido})
                self._assert_permitido(res)


class PreToolUseTest(TraspasoTestBase):
    def test_worker_start_turno_5_pasa_y_turno_6_niega(self) -> None:
        self._instalar_orca_falso()
        cmd = 'orca orchestration worker-start --task-title "paso 1" --spec "hacer x"'

        _escribir_transcript(self.transcript, [300_000] * 5, tool_use_ids_ultimo=["toolu_1"])
        self._assert_permitido(self._pre_bash(cmd))

        _escribir_transcript(self.transcript, [300_000] * 6, tool_use_ids_ultimo=["toolu_1"])
        motivo = self._assert_denegado(self._pre_bash(cmd))
        self.assertIn("handoff-clear", motivo)
        self.assertIn("orq-demo", motivo)
        self.assertIn("literal", motivo.lower())

    def test_en_turno_6_pasan_permitidos_y_se_rechazan_lanzamientos(self) -> None:
        self._instalar_orca_falso()
        _escribir_transcript(self.transcript, [300_000] * 6)

        permitidos = [
            'git commit -m "avance"',
            "git push",
            'orca orchestration send --to run:run_sup --subject "info" --body "ok"',
            'orca orchestration task-create --run run_1 --task-title "paso 1" --spec "x"',
            "orca orchestration worker-stop --dispatch ctx_123",
            # Traspaso propio en foco
            'orca terminal create --command \'claude-personal -n orq-demo --effort medium --autocompact 500k -- "$(cat /tmp/p.txt)"\' --json',
            # Traspaso propio envuelto en aislado
            'orca terminal create --worktree branch:demo/orq --command "sh -c \'/s/aislado -- claude-personal -n orq-demo --effort medium --autocompact 500k -- \\"\\$(cat /tmp/p.txt)\\"\'" --json',
            # Foco 1: commit, heredoc o mensaje que NOMBRA orca terminal create
            'git commit -m "docs: explica orca terminal create"',
            'git commit -m "$(cat <<\'EOF\'\ndocs: explica orca terminal create\nEOF\n)"',
            "cat <<'EOF' > /tmp/nota.txt\norca terminal create --command 'claude'\nEOF",
            'orca orchestration send --to run:run_sup --subject "nota" --body \'mencioné orca terminal create\'',
        ]
        for cmd in permitidos:
            with self.subTest(permitido=cmd):
                self.state_path.unlink(missing_ok=True)
                self._assert_permitido(self._pre_bash(cmd), cmd)

        # Herramientas bloqueadas directamente
        for tool in ("Agent", "Task", "Workflow"):
            with self.subTest(tool=tool):
                res = self._correr_hook(self._pre_tool_use(tool, {"prompt": "algo"}))
                motivo = self._assert_denegado(res, tool)
                self.assertIn("handoff-clear", motivo)

        self._assert_denegado(self._pre_bash("orca worktree create --name x --branch feat/x"))

    def test_foco_3_supervisor_rechaza_abrir_orquestador(self) -> None:
        (self.sup_dir / "run").write_text("run_sup_1\n", encoding="utf-8")
        self._instalar_orca_falso(
            run_current_stdout=json.dumps({"ok": True, "result": {"runId": "run_sup_1", "objective": "supervisor"}})
        )
        _escribir_transcript(self.transcript, [300_000] * 6)

        motivo = self._assert_denegado(
            self._pre_bash(
                'orca terminal create --command \'claude -n orq-demo --effort medium -- "$(cat /tmp/p.txt)"\' --json'
            )
        )
        self.assertIn("sup-mi-repo", motivo)
        self.assertIn("literal", motivo.lower())

        # Su propio traspaso sí pasa
        self._assert_permitido(
            self._pre_bash(
                'orca terminal create --command \'claude -n sup-mi-repo --effort medium -- "$(cat /tmp/p.txt)"\' --json'
            )
        )

    def test_traspaso_propio_variantes_prompt_y_otro_intent(self) -> None:
        self._instalar_orca_falso()
        _escribir_transcript(self.transcript, [300_000] * 6)

        for cmd in (
            'orca terminal create --command \'claude -n orq-demo --effort medium -- "$(cat /tmp/prompt.md)"\'',
            'orca terminal create --command \'claude -n orq-demo --effort medium -- "$(cat "$VAR")"\'',
            'orca terminal create --command \'claude -n orq-demo --effort medium -- "$(< /tmp/prompt.md)"\'',
        ):
            with self.subTest(cmd=cmd):
                self.state_path.unlink(missing_ok=True)
                self._assert_permitido(self._pre_bash(cmd), cmd)

        # -n de otro intent
        self._assert_denegado(
            self._pre_bash('orca terminal create --command \'claude -n orq-otro --effort medium -- "$(cat /tmp/p.md)"\'')
        )
        # -n con sufijo distinto
        self._assert_denegado(
            self._pre_bash('orca terminal create --command \'claude -n orq-demo-2 --effort medium -- "$(cat /tmp/p.md)"\'')
        )
        # -n solo dentro del prompt (después de --)
        self._assert_denegado(
            self._pre_bash('orca terminal create --command \'claude --effort medium -- "traspaso -n orq-demo"\'')
        )

    def test_intent_raiz_usa_orq_repo(self) -> None:
        self._instalar_orca_falso(
            run_current_stdout=json.dumps({"ok": True, "result": {"runId": "run_r1", "objective": "intent/intent.md"}})
        )
        _escribir_transcript(self.transcript, [300_000] * 6)

        self._assert_permitido(
            self._pre_bash('orca terminal create --command \'claude -n orq-mi-repo --effort medium -- "$(cat /tmp/p)"\'')
        )
        motivo = self._assert_denegado(
            self._pre_bash('orca terminal create --command \'claude -n orq-otro --effort medium -- "$(cat /tmp/p)"\'')
        )
        self.assertIn("orq-mi-repo", motivo)

    def test_corpus_comandos_con_y_sin_rtk(self) -> None:
        self._instalar_orca_falso()
        _escribir_transcript(self.transcript, [300_000] * 6)

        lanzamientos = [
            'orca orchestration worker-start --terminal term_1 --task-title "t" --spec-file /tmp/b --parent p1',
            'orca-ide orchestration worker-start --task-title "t" --spec "s"',
            '/usr/local/bin/orca-ide orchestration worker-start --task-title "t" --spec "s"',
            '$ORCA orchestration worker-start --task-title "t" --spec "s"',
            '${ORCA_IDE} agent launch --spec "s"',
            'orca worktree create --name demo --branch feat/demo --base-branch main',
            'orca terminal create --worktree branch:demo --command "codex"',
            'git worktree add ../wt -b feat/x',
            'git -C /tmp/otro worktree add ../wt -b feat/x',
            'git -c core.hooksPath=/dev/null worktree add ../wt',
            'git --git-dir=/tmp/r/.git --work-tree=/tmp/r worktree add ../wt',
            'FOO=bar timeout 30 env BAZ=1 command orca agent launch --spec "s"',
            'echo hola && orca orchestration worker-start --task-title "t" --spec "s"',
            'cat <<\'EOF\'\ntexto\nEOF\norca worktree create --name a --branch b',
            '/p/supervisar/skills/repartir/scripts/repartir despachar --tipo docs --sonnet-alcanza',
            'supervisar/skills/repartir/scripts/repartir despachar --tipo docs',
            'python3 /p/repartir/scripts/repartir despachar --tipo docs',
            'timeout 60 python3 -B repartir/scripts/repartir despachar --tipo docs',
            'R=/p/repartir/scripts/repartir; "$R" despachar --tipo docs',
            'R=/p/repartir/scripts/repartir; $R despachar --tipo docs',
            '"${REPARTIR}" despachar --tipo docs',
            'python3 "$R" despachar --tipo docs',
        ]
        permitidos = [
            "orca terminal list --limit 10000",
            "orca terminal wait --terminal term_1 --for tui-idle",
            "orca terminal read --terminal term_1 --screen --json",
            'orca terminal rename --terminal "$ORCA_TERMINAL_HANDLE" --title "orq-demo"',
            'orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab',
            "orca worktree ps",
            "orca worktree rm --worktree demo",
            "orca orchestration run-current --json",
            "orca orchestration run-use --id run_1",
            'orca orchestration run-create --objective "intent/demo/intent.md"',
            "orca orchestration task-list --run run_1 --full --json",
            "orca orchestration worker-list --run run_1",
            "orca orchestration gate-list --run run_1 --full --json",
            'orca orchestration gate-create --task t1 --question "msg_1: q"',
            'orca orchestration gate-resolve --id g1 --resolution "a"',
            'orca orchestration reply --id m1 --body "a"',
            'orca search "texto"',
            "git worktree list",
            "git -C /tmp/otro status",
            "command -v orca",
            "/p/repartir/scripts/repartir tabla",
            "python3 /p/repartir/scripts/repartir cuotas --json",
            "/p/repartir/scripts/repartir elegir --tipo docs --sonnet-alcanza",
            "/p/repartir/scripts/repartir despachar --help",
            "/p/repartir/scripts/repartir --help",
            '"$R" tabla',
            '"$R" cuotas --json',
            '"${REPARTIR}" elegir --tipo docs',
            '"$R" despachar --help',
            'echo "comillas sin cerrar',
        ]

        for prefijo in ("", "rtk ", "rtk bypass "):
            for cmd in lanzamientos:
                with self.subTest(prefijo=prefijo, lanzamiento=cmd):
                    self._assert_denegado(self._pre_bash(prefijo + cmd), prefijo + cmd)
            for cmd in permitidos:
                with self.subTest(prefijo=prefijo, permitido=cmd):
                    self._assert_permitido(self._pre_bash(prefijo + cmd), prefijo + cmd)


class RolesYExclusionesTest(TraspasoTestBase):
    def test_subagente_suelta_y_sdk_al_40_pct_salen_vacios(self) -> None:
        # Subagente (agent_id)
        self._instalar_orca_falso()
        _escribir_transcript(self.transcript, [400_000] * 6)
        self._assert_permitido(self._correr_hook(self._post_tool_batch(agent_id="sub_1")))
        self._assert_permitido(self._pre_bash('orca orchestration worker-start --spec "x"', agent_id="sub_1"))
        self.assertFalse(self.orca_calls.exists())

        # claude -p (entrypoint sdk-cli) heredando ORCA_TERMINAL_HANDLE (foco 2)
        _escribir_transcript(self.transcript, [400_000] * 6, entrypoint="sdk-cli")
        env_sdk = {"ORCA_TERMINAL_HANDLE": "term_orq_padre"}
        self._assert_permitido(self._correr_hook(self._post_tool_batch(), env_extra=env_sdk))
        self._assert_permitido(
            self._correr_hook(
                self._pre_tool_use("Bash", {"command": 'orca orchestration worker-start --spec "x"'}),
                env_extra=env_sdk,
            )
        )
        self.assertFalse(self.orca_calls.exists())

        # Worker (sin run y sin título orq-) al 40 %
        self._instalar_orca_falso(run_current_stdout=FIXTURE_SIN_RUN)
        _escribir_transcript(self.transcript, [400_000] * 6, entrypoint="cli")
        env_worker = {"ORCA_TERMINAL_HANDLE": "term_worker_1"}
        self._assert_permitido(self._correr_hook(self._post_tool_batch(), env_extra=env_worker))
        self._assert_permitido(
            self._correr_hook(
                self._pre_tool_use("Bash", {"command": 'orca orchestration worker-start --spec "x"'}),
                env_extra=env_worker,
            )
        )

        # Sesión suelta con run sin intent/ y sin título orq-
        self._instalar_orca_falso(
            run_current_stdout=json.dumps({"ok": True, "result": {"runId": "run_suelto", "objective": "experimento"}})
        )
        _escribir_transcript(self.transcript, [400_000] * 6, entrypoint="cli")
        self._assert_permitido(self._correr_hook(self._post_tool_batch()))
        self._assert_permitido(self._pre_bash('orca orchestration worker-start --spec "x"'))
        self.assertFalse(self.state_path.exists())

    def test_orquestador_por_titulo_sin_run(self) -> None:
        self._instalar_orca_falso(run_current_stdout=FIXTURE_SIN_RUN)
        _escribir_transcript(self.transcript, [300_000] * 6, titulo="orq-titulo-propio")
        motivo = self._assert_denegado(self._pre_bash('orca orchestration worker-start --spec "x"'))
        self.assertIn("orq-titulo-propio", motivo)
        self._assert_permitido(
            self._pre_bash('orca terminal create --command \'claude -n orq-titulo-propio -- "$(cat /tmp/p)"\'')
        )

    def test_sesion_que_tuvo_run_y_lo_perdio_queda_libre(self) -> None:
        self._instalar_orca_falso(run_current_stdout=FIXTURE_CON_RUN)
        _escribir_transcript(self.transcript, [300_000] * 6, titulo="orq-demo")
        res = self._correr_hook(self._post_tool_batch())
        self.assertIn("sin margen", json.loads(res.stdout)["hookSpecificOutput"]["additionalContext"])

        # Ahora traspasó: run-current da runId: null
        self._instalar_orca_falso(run_current_stdout=FIXTURE_SIN_RUN)
        self._assert_permitido(self._correr_hook(self._post_tool_batch()))
        self._assert_permitido(self._pre_bash('orca orchestration worker-start --spec "x"'))


class StopYErroresTest(TraspasoTestBase):
    def test_stop_bloquea_una_vez_por_prompt_id_y_lista_crons_y_tareas(self) -> None:
        self._instalar_orca_falso()
        _escribir_transcript(self.transcript, [300_000])

        payload = self._base_payload(
            "Stop",
            prompt_id="prompt-1",
            stop_hook_active=False,
            session_crons=[{"id": "cron-7", "schedule": "7 * * * *", "recurring": True, "prompt": "exportar"}],
            background_tasks=[
                {"id": "task-9", "type": "shell", "status": "running", "description": "loop langfuse", "command": "watch -n 60 echo hi"}
            ],
        )
        res1 = self._correr_hook(payload)
        self.assertEqual(res1.returncode, 0, res1.stderr)
        data = json.loads(res1.stdout)
        ctx = self._assert_stop_contexto(data)
        self.assertIn("cron-7", ctx)
        self.assertIn("7 * * * *", ctx)
        self.assertIn("task-9", ctx)
        self.assertIn("loop langfuse", ctx)
        self.assertIn("handoff-clear", ctx)

        # Mismo prompt_id: pasa a falla, avisa por systemMessage (sin archivo run) y deja terminar
        payload_dup = dict(payload, stop_hook_active=True)
        res_dup = self._correr_hook(payload_dup)
        self.assertEqual(res_dup.returncode, 0, res_dup.stderr)
        data_dup = json.loads(res_dup.stdout)
        self.assertNotIn("decision", data_dup)
        self.assertIn("systemMessage", data_dup)

        # Otro prompt_id ya en falla: deja terminar
        payload2 = dict(payload, prompt_id="prompt-2", stop_hook_active=False)
        self._assert_permitido(self._correr_hook(payload2))

    def test_stop_failure_sale_0_sin_hacer_nada(self) -> None:
        self._instalar_orca_falso()
        res = self._correr_hook(self._base_payload("StopFailure", error="rate_limit"))
        self._assert_permitido(res)
        self.assertFalse(self.orca_calls.exists())

    def test_json_invalido_orca_caido_y_sin_transcript_salen_0_con_log(self) -> None:
        # JSON inválido
        self._assert_permitido(self._correr_hook("{no es json"))
        # Sin transcript
        self._instalar_orca_falso()
        self._assert_permitido(self._correr_hook(self._post_tool_batch()))
        # Orca sin panel (fixture real separada stdout/stderr)
        _escribir_transcript(self.transcript, [300_000] * 6)
        self._instalar_orca_falso(
            run_current_stdout=FIXTURE_SIN_PANEL,
            run_current_stderr=FIXTURE_SIN_PANEL_ERR,
            run_current_rc=1,
        )
        self._assert_permitido(self._pre_bash('orca orchestration worker-start --spec "x"'))
        # Orca ausente en PATH
        res_sin_orca = self._correr_hook(
            self._pre_tool_use("Bash", {"command": 'orca orchestration worker-start --spec "x"'}),
            sin_orca=True,
        )
        self._assert_permitido(res_sin_orca)

        logs = self._leer_log()
        codigos = {e.get("codigo") for e in logs}
        self.assertIn("json_invalido", codigos)
        self.assertIn("sin_transcript", codigos)
        self.assertIn("stable_pane_required", codigos)
        self.assertIn("orca_no_encontrado", codigos)
        # El registro no debe llevar comandos ni texto de conversación
        crudo = self.log_path.read_text(encoding="utf-8")
        self.assertNotIn("worker-start", crudo)
        self.assertNotIn("{no es json", crudo)


    def test_orca_timeout_sale_0_con_log(self) -> None:
        self._instalar_orca_falso(sleep_s=4.0)
        _escribir_transcript(self.transcript, [300_000] * 6)
        self._assert_permitido(self._pre_bash('orca orchestration worker-start --spec "x"'))
        codigos = {e.get("codigo") for e in self._leer_log()}
        self.assertIn("orca_timeout", codigos)


class RevisionArreglosTest(TraspasoTestBase):
    def test_stop_no_frena_si_no_puede_guardar_estado(self) -> None:
        # Si la carpeta de estado no es escribible (o es un archivo), guardar falla con OSError
        # incluso corriendo como root; traspaso.log en el padre sigue escribible.
        self._instalar_orca_falso()
        _escribir_transcript(self.transcript, [300_000])
        state_dir = self.state_path.parent
        state_dir.parent.mkdir(parents=True, exist_ok=True)
        state_dir.write_text("no soy un directorio", encoding="utf-8")

        payload = self._base_payload("Stop", prompt_id="prompt-err", stop_hook_active=False)
        res = self._correr_hook(payload)
        self._assert_permitido(res)
        codigos = {e.get("codigo") for e in self._leer_log()}
        self.assertIn("estado_error", codigos)

    def test_lanzamientos_envueltos_se_detectan_y_traspaso_propio_pasa(self) -> None:
        self._instalar_orca_falso()
        _escribir_transcript(self.transcript, [300_000] * 6)

        lanzamientos = [
            # Sustitución de comandos
            'H=$(orca terminal create --command "claude" --json)',
            'H="$(orca terminal create --command \'claude\' --json)"',
            'H=$(orca terminal create --command "claude" --json | jq -r ".result.handle")',
            'echo "h=$(orca terminal create --command "claude" --json | jq -r .handle)"',
            "H=`orca terminal create --command 'claude' --json`",
            'H="`orca terminal create --command \'claude\' --json | jq -r .handle`"',
            # Palabras reservadas y agrupadores
            'for x in a b; do orca orchestration worker-start --task-title "$x" --spec "s"; done',
            'if true; then orca worktree create --name a --branch feat/a; fi',
            'if false; then echo ok; else orca worktree create --name a --branch feat/a; fi',
            'if orca orchestration worker-start --spec "s"; then echo ok; fi',
            'if false; then echo a; elif orca agent launch --spec "s"; then echo b; fi',
            'while orca worktree create --name a --branch feat/a; do break; done',
            '! orca terminal create --command "claude"',
            '{ orca terminal create --command "claude"; }',
            '( orca terminal create --command "claude" )',
            '(orca terminal create --command "claude")',
            # Continuación de línea
            'VAR=x \\\norca terminal create --command "claude"',
            'orca \\\n  terminal \\\n  create \\\n  --command "claude"',
            'orca orchestration \\\n  worker-start --task-title "t" --spec "s"',
            # bash -c / sh -c / -lc
            "bash -c 'orca terminal create --command \"claude\"'",
            "sh -c 'orca orchestration worker-start --spec \"s\"'",
            'bash -lc \'VAR=1 orca worktree create --name a --branch feat/a\'',
            "sh -lc 'echo ok && orca agent launch --spec \"s\"'",
            # Traspaso propio seguido de lanzamiento ajeno en el mismo comando
            'H=$(orca terminal create --command \'claude -n orq-demo -- "$(cat /tmp/p)"\' --json) && orca worktree create --name x --branch feat/x',
            "bash -c 'orca terminal create --command \"claude -n orq-demo\" && orca orchestration worker-start --spec \"s\"'",
        ]
        for prefijo in ("", "rtk ", "rtk bypass "):
            for cmd in lanzamientos:
                with self.subTest(prefijo=prefijo, lanzamiento=cmd):
                    self._assert_denegado(self._pre_bash(prefijo + cmd), prefijo + cmd)

        traspasos_propios = [
            'H=$(orca terminal create --command \'claude -n orq-demo -- "$(cat /tmp/p.txt)"\' --json | jq -r ".result.handle")',
            "H=`orca terminal create --command 'claude -n orq-demo -- \"$(cat /tmp/p.txt)\"' --json`",
            'H="$(orca terminal create --command \'claude -n orq-demo -- "$(cat /tmp/p.txt)"\' --json)"',
            'for i in 1; do orca terminal create --command \'claude -n orq-demo -- "$(cat /tmp/p.txt)"\' --json; done',
            'if true; then orca terminal create --command \'claude -n orq-demo -- "$(cat /tmp/p.txt)"\' --json; fi',
            '{ orca terminal create --command \'claude -n orq-demo -- "$(cat /tmp/p.txt)"\' --json; }',
            '(orca terminal create --command \'claude -n orq-demo -- "$(cat /tmp/p.txt)"\' --json)',
            'VAR=1 \\\norca \\\n  terminal \\\n  create \\\n  --command \'claude -n orq-demo -- "$(cat /tmp/p.txt)"\' --json',
            "bash -c 'orca terminal create --command \"claude -n orq-demo\" --json'",
            "sh -lc 'orca terminal create --command \"claude -n orq-demo\" --json'",
        ]
        for prefijo in ("", "rtk ", "rtk bypass "):
            for cmd in traspasos_propios:
                with self.subTest(prefijo=prefijo, propio=cmd):
                    self.state_path.unlink(missing_ok=True)
                    self._assert_permitido(self._pre_bash(prefijo + cmd), prefijo + cmd)

    def test_falsos_positivos_heredoc_en_cmdsub_help_y_aritmetica(self) -> None:
        self._instalar_orca_falso()
        _escribir_transcript(self.transcript, [300_000] * 6)

        permitidos = [
            # Heredoc dentro de "$(...)" con frase entre comillas dobles en 2 líneas y apóstrofo/comilla suelta
            'git commit -m "$(cat <<\'EOF\'\nfix: detalle\n\nSe vio "algo\norca terminal create --command \'claude\'"\nEOF\n)"',
            'git commit -m "$(cat <<\'EOF\'\ndon\'t touch "this\norca orchestration worker-start --spec x\nEOF\n)"',
            'git commit -m "$(cat <<-EOF\n\t"primera\n\torca terminal create --command x"\n\tEOF\n)"',
            # --help / -h en todos los subcomandos
            "orca terminal create --help",
            "orca terminal create -h",
            "orca orchestration worker-start --help",
            "orca orchestration worker-start -h",
            "orca worktree create --help",
            "orca agent launch -h",
            "git worktree add --help",
            "git worktree add -h",
            "orca terminal create --command 'claude -n orq-otro' --help",
        ]
        for cmd in permitidos:
            with self.subTest(permitido=cmd):
                self._assert_permitido(self._pre_bash(cmd), cmd)

        # --help dentro de --command o después de -- NO es pedir ayuda
        self._assert_denegado(self._pre_bash("orca terminal create --command 'claude -- --help'"))
        self._assert_denegado(self._pre_bash("orca terminal create --command --help"))
        # $((1<<2)) no abre un heredoc que se trague el lanzamiento siguiente
        self._assert_denegado(self._pre_bash('echo $((1<<2))\norca terminal create --command "claude"'))
        self._assert_denegado(self._pre_bash('X=$((1<<2)) && orca worktree create --name a --branch feat/a'))
        # Heredoc en "$(...)" seguido de lanzamiento real sí se rechaza
        self._assert_denegado(
            self._pre_bash(
                'git commit -m "$(cat <<\'EOF\'\nnota\nEOF\n)" && orca terminal create --command "claude"'
            )
        )

    def test_nombre_propio_invalido_no_se_filtra_al_texto(self) -> None:
        _escribir_transcript(self.transcript, [300_000] * 6)

        # 1. Slug malicioso en objective con /intent.md
        for objetivo in (
            "intent/demo;rm/intent.md",
            "intent/demo$(id)/intent.md",
            "intent/demo\nmalo/intent.md",
            "intent/demo rico/intent.md",
        ):
            with self.subTest(objetivo=objetivo):
                self._instalar_orca_falso(
                    run_current_stdout=json.dumps({"ok": True, "result": {"runId": "run_bad", "objective": objetivo}})
                )
                motivo = self._assert_denegado(self._pre_bash('orca orchestration worker-start --spec "x"'))
                self.assertIn("No pude determinar tu nombre propio", motivo)
                self.assertNotIn("demo", motivo)

        # 2. Título con caracteres inválidos (sesión nueva sin run previo)
        self.state_path.unlink(missing_ok=True)
        self._instalar_orca_falso(run_current_stdout=FIXTURE_SIN_RUN)
        for titulo in ("orq-demo;evil", "orq-demo$(id)", "orq-demo\nx", "orq-demo espacio"):
            with self.subTest(titulo=titulo):
                _escribir_transcript(self.transcript, [300_000] * 6, titulo=titulo)
                motivo = self._assert_denegado(self._pre_bash('orca orchestration worker-start --spec "x"'))
                self.assertIn("No pude determinar tu nombre propio", motivo)
                self.assertNotIn(titulo, motivo)

        # 3. Repo con nombre inválido para supervisor
        bad_repo = self.root / "mi repo;malo"
        bad_repo.mkdir()
        subprocess.run(["git", "init", "-q", str(bad_repo)], check=True)
        (bad_repo / ".git" / "supervisar").mkdir(parents=True)
        (bad_repo / ".git" / "supervisar" / "run").write_text("run_sup_bad\n", encoding="utf-8")
        self._instalar_orca_falso(
            run_current_stdout=json.dumps({"ok": True, "result": {"runId": "run_sup_bad", "objective": "supervisor"}})
        )
        _escribir_transcript(self.transcript, [300_000] * 6)
        payload = self._base_payload(
            "PreToolUse",
            cwd=str(bad_repo),
            tool_name="Bash",
            tool_input={"command": 'orca orchestration worker-start --spec "x"'},
            tool_use_id="toolu_1",
        )
        motivo = self._assert_denegado(self._correr_hook(payload))
        self.assertIn("No pude determinar tu nombre propio", motivo)
        self.assertNotIn("malo", motivo)

    def test_import_medida_fallido_registra_error_y_sale_0(self) -> None:
        aislado_script = self.root / "a" / "b" / "c" / "sin_medida" / "traspaso"
        aislado_script.parent.mkdir(parents=True)
        shutil.copy2(SCRIPT, aislado_script)
        self._instalar_orca_falso()
        _escribir_transcript(self.transcript, [300_000])

        env = os.environ.copy()
        env["HOME"] = str(self.home)
        env["CLAUDE_CONFIG_DIR"] = str(self.config)
        res = subprocess.run(
            [sys.executable, "-B", str(aislado_script)],
            input=json.dumps(self._post_tool_batch()),
            text=True,
            capture_output=True,
            env=env,
            timeout=10,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout.strip(), "")
        self.assertEqual(res.stderr.strip(), "")
        logs = self._leer_log()
        self.assertTrue(any(e.get("event") == "error" for e in logs), logs)

    def test_fuzz_analizador_no_lanza_ni_se_cuelga(self) -> None:
        loader = importlib.machinery.SourceFileLoader("traspaso_fuzz", str(SCRIPT))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)

        rng = random.Random(20261223)
        piezas = [
            "'", '"', "$(", "`", "$((", "((", "))", "(", ")", "{", "}",
            "<<", "<<-", "<<'EOF'", '<<"EOF"', "<<<", "EOF", "\n", "\r\n",
            "\\", "\\\n", ";", "&&", "||", "|", "&", "#", " ", "\t",
            "orca ", "terminal ", "create ", "worktree ", "add ",
            "bash -c ", "sh -lc ", "if ", "then ", "else ", "do ", "done ",
            "fi ", "! ", "VAR=1 ", "--help ", "-- ", "foo", "1", "2",
        ]
        inicio = time.monotonic()
        for _ in range(2000):
            largo = rng.randint(0, 40)
            cmd = "".join(rng.choices(piezas, k=largo))
            res = mod._analizar_comandos_orca(cmd)
            self.assertTrue(res is None or isinstance(res, tuple))
        duracion = time.monotonic() - inicio
        self.assertLess(duracion, 2.0, f"El fuzz tardó {duracion:.2f}s")


def _escribir_transcript_nacio_sobre(ruta: Path, tokens_primero: int = 350_000) -> None:
    _escribir_transcript(ruta, [tokens_primero], nacio_sobre=True)


def _escribir_transcript_bajo_umbral_tras_compact(ruta: Path) -> None:
    lineas = [
        json.dumps({"type": "user", "entrypoint": "cli", "message": {"role": "user", "content": "hola"}}),
        json.dumps({
            "type": "assistant",
            "message": {"id": "msg_1", "model": "claude-opus-5", "usage": {"input_tokens": 350_000}, "content": [{"type": "text", "text": "ok"}]},
        }),
        json.dumps({"type": "system", "subtype": "compact_boundary"}),
        json.dumps({
            "type": "assistant",
            "message": {"id": "msg_2", "model": "claude-opus-5", "usage": {"input_tokens": 100_000}, "content": [{"type": "text", "text": "ok"}]},
        }),
    ]
    ruta.write_text("\n".join(lineas) + "\n", encoding="utf-8")


class Tarea3Test(TraspasoTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.orca_state_path = self.root / "orca_state.json"
        self.sup_run_id = "run_sup_panel"
        (self.sup_dir / "run").write_text(self.sup_run_id + "\n", encoding="utf-8")
        self.handle_viejo = "term_vieja_1"
        self.handle_nuevo = "term_00000000-0000-4000-8000-000000000003"
        self._configurar_orca(
            run_current=json.loads(FIXTURE_CON_RUN),
            terminals=[self.handle_viejo],
        )
        self._instalar_orca_dinamico()

    def _configurar_orca(
        self,
        *,
        run_current: dict | None = None,
        terminals: list[str] | None = None,
        send_ok: bool = True,
        send_rc: int = 0,
        send_sleep: float = 0.0,
        terminal_list_ok: bool = True,
        send_fail_first: int = 0,
    ) -> None:
        actual: dict = {}
        if self.orca_state_path.exists():
            actual = json.loads(self.orca_state_path.read_text(encoding="utf-8"))
        if run_current is not None:
            actual["run_current"] = run_current
        if terminals is not None:
            actual["terminals"] = terminals
        actual["send_ok"] = send_ok
        actual["send_rc"] = send_rc
        actual["send_sleep"] = send_sleep
        actual["terminal_list_ok"] = terminal_list_ok
        actual["send_fail_first"] = send_fail_first
        actual.setdefault("send_seq", 0)
        self.orca_state_path.write_text(json.dumps(actual), encoding="utf-8")

    def _instalar_orca_dinamico(self) -> None:
        script = self.bin_dir / "orca"
        script.write_text(
            "#!/usr/bin/env python3\n"
            "import json, sys, time\n"
            f"STATE = {json.dumps(str(self.orca_state_path))}\n"
            f"CALLS = {json.dumps(str(self.orca_calls))}\n"
            "with open(CALLS, 'a', encoding='utf-8') as f:\n"
            "    f.write(json.dumps(sys.argv[1:]) + '\\n')\n"
            "with open(STATE, encoding='utf-8') as f:\n"
            "    st = json.load(f)\n"
            "args = sys.argv[1:]\n"
            "if args[:2] == ['orchestration', 'run-current']:\n"
            "    sys.stdout.write(json.dumps(st['run_current']))\n"
            "    sys.exit(0)\n"
            "if args[:2] == ['terminal', 'list']:\n"
            "    if not st.get('terminal_list_ok', True):\n"
            "        sys.stdout.write(json.dumps({'ok': False, 'error': {'code': 'terminal_list_failed'}}))\n"
            "        sys.exit(1)\n"
            "    rows = [{'handle': h, 'worktreePath': '/tmp'} for h in st.get('terminals', [])]\n"
            "    sys.stdout.write(json.dumps({'ok': True, 'result': {'terminals': rows}}))\n"
            "    sys.exit(0)\n"
            "if args[:2] == ['orchestration', 'send']:\n"
            "    if st.get('send_sleep'):\n"
            "        time.sleep(st['send_sleep'])\n"
            "    if st.get('send_fail_first'):\n"
            "        st['send_fail_first'] -= 1\n"
            "        with open(STATE, 'w', encoding='utf-8') as f:\n"
            "            json.dump(st, f)\n"
            "        sys.stdout.write('basura')\n"
            "        sys.exit(1)\n"
            "    if not st.get('send_ok', True):\n"
            "        sys.stdout.write(json.dumps({'ok': False, 'error': {'code': 'send_failed'}}))\n"
            "        sys.exit(st.get('send_rc', 1))\n"
            "    st['send_seq'] = st.get('send_seq', 0) + 1\n"
            "    with open(STATE, 'w', encoding='utf-8') as f:\n"
            "        json.dump(st, f)\n"
            "    mid = f'msg_aviso_{st[\"send_seq\"]}'\n"
            "    sys.stdout.write(json.dumps({'ok': True, 'result': {'messageId': mid}}))\n"
            "    sys.exit(0)\n"
            "sys.exit(1)\n",
            encoding="utf-8",
        )
        script.chmod(script.stat().st_mode | stat.S_IXUSR)

    def _llamadas_orca(self) -> list[list[str]]:
        if not self.orca_calls.exists():
            return []
        return [json.loads(line) for line in self.orca_calls.read_text(encoding="utf-8").splitlines() if line.strip()]

    def _llamadas_send(self) -> list[list[str]]:
        return [c for c in self._llamadas_orca() if c[:2] == ["orchestration", "send"]]

    def _extraer_flag_argv(self, argv: list[str], flag: str) -> str | None:
        for i, tok in enumerate(argv):
            if tok == flag and i + 1 < len(argv):
                return argv[i + 1]
        return None

    def _env(self, ahora: float | None = None, **extra: str) -> dict[str, str]:
        e = {"ORCA_TERMINAL_HANDLE": self.handle_viejo}
        if ahora is not None:
            e["SUPERVISAR_TRASPASO_AHORA"] = str(ahora)
        e.update(extra)
        return e

    def _abrir_propio(self, ahora: float, tool_use_id: str = "toolu_create", cmd: str | None = None) -> subprocess.CompletedProcess[str]:
        comando = cmd or 'orca terminal create --command \'claude -n orq-demo --effort medium -- "$(cat /tmp/p.txt)"\' --json'
        return self._correr_hook(
            self._pre_tool_use("Bash", {"command": comando}, tool_use_id=tool_use_id),
            env_extra=self._env(ahora),
        )

    def _preparar_dos_turnos(self) -> None:
        _escribir_transcript(self.transcript, [200_000, 300_000])

    def _preparar_seis_turnos_desde_bajo(self) -> None:
        _escribir_transcript(self.transcript, [200_000] + [300_000] * 6)

    def test_stop_prompt_2_tras_interrupcion_en_pendiente_frena_una_vez(self) -> None:
        self._preparar_dos_turnos()
        res1 = self._correr_hook(
            self._base_payload("Stop", prompt_id="prompt-1", stop_hook_active=False),
            env_extra=self._env(1000),
        )
        self._assert_stop_contexto(json.loads(res1.stdout))
        # Sin segundo Stop de prompt-1: el usuario interrumpió y mandó prompt-2
        res2 = self._correr_hook(
            self._base_payload("Stop", prompt_id="prompt-2", stop_hook_active=False),
            env_extra=self._env(1010),
        )
        self._assert_stop_contexto(json.loads(res2.stdout))

    def test_abriendo_esperando_handle_de_la_llamada_correcta_y_texto_plano_y_sin_handle(self) -> None:
        self._preparar_dos_turnos()
        # Turno 1 (dentro del margen): PreToolUse reconoce la apertura propia -> abriendo
        self._assert_permitido(self._abrir_propio(1000, tool_use_id="toolu_create"))

        # Stop en abriendo frena
        res_stop = self._correr_hook(
            self._base_payload("Stop", prompt_id="prompt-a", stop_hook_active=False),
            env_extra=self._env(1005),
        )
        self._assert_stop_contexto(json.loads(res_stop.stdout))

        # PostToolBatch con otra llamada que trae otro term_ y la llamada real con terminal-create.json
        batch = self._base_payload(
            "PostToolBatch",
            tool_calls=[
                {
                    "tool_name": "Bash",
                    "tool_input": {"command": "orca terminal list"},
                    "tool_use_id": "toolu_otra",
                    "tool_response": {"stdout": "term_equivocado_999"},
                },
                {
                    "tool_name": "Bash",
                    "tool_input": {"command": "orca terminal create ..."},
                    "tool_use_id": "toolu_create",
                    "tool_response": {"stdout": FIXTURE_TERMINAL_CREATE},
                },
            ],
        )
        res_post = self._correr_hook(batch, env_extra=self._env(1010))
        ctx = json.loads(res_post.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn(self.handle_nuevo, ctx)
        self.assertNotIn("term_equivocado_999", ctx)
        estado = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.assertEqual(estado["estado"], "esperando")
        self.assertEqual(estado["handle_nuevo"], self.handle_nuevo)

        # Variante texto plano sin --json: toma el primer term_
        self.state_path.unlink()
        self._assert_permitido(self._abrir_propio(1000, tool_use_id="toolu_plano"))
        batch_plano = self._base_payload(
            "PostToolBatch",
            tool_calls=[{
                "tool_name": "Bash",
                "tool_input": {"command": "orca terminal create ..."},
                "tool_use_id": "toolu_plano",
                "tool_response": "Created terminal term_primero_1 (after term_segundo_2)",
            }],
        )
        self._correr_hook(batch_plano, env_extra=self._env(1005))
        estado = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.assertEqual(estado["estado"], "esperando")
        self.assertEqual(estado["handle_nuevo"], "term_primero_1")

        # Variante H=$(...): sin term_ en tool_response -> esperando sin handle hasta el plazo
        self.state_path.unlink()
        self._assert_permitido(self._abrir_propio(1000, tool_use_id="toolu_sub"))
        batch_sin = self._base_payload(
            "PostToolBatch",
            tool_calls=[{
                "tool_name": "Bash",
                "tool_input": {"command": "H=$(orca terminal create ...)"},
                "tool_use_id": "toolu_sub",
                "tool_response": {"stdout": ""},
            }],
        )
        res_sin = self._correr_hook(batch_sin, env_extra=self._env(1005))
        self.assertIn("esperá", json.loads(res_sin.stdout)["hookSpecificOutput"]["additionalContext"].lower())
        estado = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.assertEqual(estado["estado"], "esperando")
        self.assertIsNone(estado.get("handle_nuevo"))

    def test_abriendo_falla_terminal_create_y_cancelada_vuelven_a_pendiente(self) -> None:
        self._preparar_dos_turnos()
        # Caso 1: terminal create falló
        self._assert_permitido(self._abrir_propio(1000, tool_use_id="toolu_fail"))
        batch_fail = self._base_payload(
            "PostToolBatch",
            tool_calls=[{
                "tool_name": "Bash",
                "tool_input": {"command": "orca terminal create ..."},
                "tool_use_id": "toolu_fail",
                "is_error": True,
                "tool_response": {"stdout": "", "stderr": "boom", "exit_code": 1},
            }],
        )
        res_fail = self._correr_hook(batch_fail, env_extra=self._env(1005))
        ctx_fail = json.loads(res_fail.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("handoff-clear", ctx_fail)
        self.assertEqual(json.loads(self.state_path.read_text(encoding="utf-8"))["estado"], "pendiente")

        # Caso 2: llamada cancelada (PostToolBatch sin resultado de esa llamada)
        self._assert_permitido(self._abrir_propio(1010, tool_use_id="toolu_cancel"))
        batch_cancel = self._base_payload(
            "PostToolBatch",
            tool_calls=[{
                "tool_name": "Bash",
                "tool_input": {"command": "echo hola"},
                "tool_use_id": "toolu_otra",
                "tool_response": "hola",
            }],
        )
        res_cancel = self._correr_hook(batch_cancel, env_extra=self._env(1015))
        ctx_cancel = json.loads(res_cancel.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("orca terminal list", ctx_cancel)
        self.assertEqual(json.loads(self.state_path.read_text(encoding="utf-8"))["estado"], "pendiente")

    def test_esperando_frena_hasta_5_min_y_pasa_a_falla_con_un_aviso_y_bloqueo(self) -> None:
        self._preparar_dos_turnos()
        self._assert_permitido(self._abrir_propio(1000, tool_use_id="toolu_c"))
        batch = self._base_payload(
            "PostToolBatch",
            tool_calls=[{
                "tool_name": "Bash",
                "tool_input": {"command": "orca terminal create ..."},
                "tool_use_id": "toolu_c",
                "tool_response": {"stdout": FIXTURE_TERMINAL_CREATE},
            }],
        )
        self._correr_hook(batch, env_extra=self._env(1005))

        # En esperando, Stop frena más de una vez (mismo prompt_id) y menciona terminal wait / run-current
        for ts in (1010, 1100, 1299):
            res_s = self._correr_hook(
                self._base_payload("Stop", prompt_id="prompt-same", stop_hook_active=True),
                env_extra=self._env(ts),
            )
            data = json.loads(res_s.stdout)
            ctx = self._assert_stop_contexto(data)
            self.assertTrue("orca terminal wait" in ctx or "run-current" in ctx)

        # A los 5 minutos exactos (1300): pasa a falla, avisa una vez y deja terminar
        res_fin = self._correr_hook(
            self._base_payload("Stop", prompt_id="prompt-same", stop_hook_active=True),
            env_extra=self._env(1300),
        )
        self._assert_permitido(res_fin)
        estado = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.assertEqual(estado["estado"], "falla")
        self.assertEqual(estado["motivo_falla"], "traspaso")
        self.assertEqual(estado["aviso_msg_id"], "msg_aviso_1")

        sends = self._llamadas_send()
        self.assertEqual(len(sends), 1)
        self.assertEqual(self._extraer_flag_argv(sends[0], "--to"), f"run:{self.sup_run_id}")
        self.assertEqual(self._extraer_flag_argv(sends[0], "--subject"), "pregunta: el traspaso de orq-demo no se completó")
        body = self._extraer_flag_argv(sends[0], "--body") or ""
        self.assertIn("opciones: a) Reintentar · b) Dejarla así · contexto: ", body)
        contexto_val = body.split("contexto: ", 1)[1]
        self.assertNotIn(" · ", contexto_val)
        self.assertNotIn("--run", sends[0])

        # PostToolBatch en falla: sin orden
        self._assert_permitido(self._correr_hook(self._post_tool_batch(), env_extra=self._env(1310)))

        # Tras falla por traspaso, worker-start se rechaza (incluso en turno 2)
        self._assert_denegado(
            self._correr_hook(
                self._pre_tool_use("Bash", {"command": 'orca orchestration worker-start --spec "x"'}),
                env_extra=self._env(1315),
            )
        )
        # Traspaso propio pasa (el handle nuevo no está en terminal list)
        self._assert_permitido(self._abrir_propio(1320, tool_use_id="toolu_retry"))

    def test_esperando_sin_run_pide_tres_lineas_y_permite_cierre_propio(self) -> None:
        self._configurar_orca(run_current=json.loads(FIXTURE_SIN_RUN))
        _escribir_transcript(self.transcript, [200_000, 300_000], titulo="orq-sin-run")
        self._assert_permitido(
            self._abrir_propio(
                1000,
                tool_use_id="toolu_sr",
                cmd='orca terminal create --command \'claude -n orq-sin-run -- "$(cat /tmp/p)"\' --json',
            )
        )
        batch = self._base_payload(
            "PostToolBatch",
            tool_calls=[{
                "tool_name": "Bash",
                "tool_input": {"command": "orca terminal create ..."},
                "tool_use_id": "toolu_sr",
                "tool_response": {"stdout": FIXTURE_TERMINAL_CREATE},
            }],
        )
        res = self._correr_hook(batch, env_extra=self._env(1005))
        ctx = json.loads(res.stdout)["hookSpecificOutput"]["additionalContext"].lower()
        self.assertIn("tres líneas", ctx)
        self.assertIn("handoff-clear", ctx)

        # Cierre propio permitido sin run
        self._assert_permitido(
            self._correr_hook(
                self._pre_tool_use("Bash", {"command": 'orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab'}),
                env_extra=self._env(1010),
            )
        )

    def test_cierre_propio_con_run_rechazado_en_abriendo_esperando_y_falla(self) -> None:
        self._preparar_dos_turnos()
        cierres_propios = [
            'orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab',
            f'orca terminal close --terminal {self.handle_viejo} --tab',
            f'bash -c \'orca terminal close --terminal {self.handle_viejo} --tab\'',
        ]
        # En abriendo
        self._assert_permitido(self._abrir_propio(1000, tool_use_id="toolu_cl"))
        for cmd in cierres_propios:
            with self.subTest(estado="abriendo", cmd=cmd):
                self._assert_denegado(
                    self._correr_hook(self._pre_tool_use("Bash", {"command": cmd}), env_extra=self._env(1005))
                )
        # En esperando
        batch = self._base_payload(
            "PostToolBatch",
            tool_calls=[{
                "tool_name": "Bash",
                "tool_input": {"command": "orca terminal create ..."},
                "tool_use_id": "toolu_cl",
                "tool_response": {"stdout": FIXTURE_TERMINAL_CREATE},
            }],
        )
        self._correr_hook(batch, env_extra=self._env(1010))
        for cmd in cierres_propios:
            with self.subTest(estado="esperando", cmd=cmd):
                self._assert_denegado(
                    self._correr_hook(self._pre_tool_use("Bash", {"command": cmd}), env_extra=self._env(1015))
                )
        # En falla
        self._correr_hook(
            self._base_payload("Stop", prompt_id="p1", stop_hook_active=True),
            env_extra=self._env(1300),
        )
        for cmd in cierres_propios:
            with self.subTest(estado="falla", cmd=cmd):
                self._assert_denegado(
                    self._correr_hook(self._pre_tool_use("Bash", {"command": cmd}), env_extra=self._env(1305))
                )
        # Cerrar la pestaña nueva siempre se permite
        self._assert_permitido(
            self._correr_hook(
                self._pre_tool_use("Bash", {"command": f"orca terminal close --terminal {self.handle_nuevo} --tab"}),
                env_extra=self._env(1310),
            )
        )

    def test_segunda_apertura_rechazada_mientras_handle_vivo_y_en_paralelo(self) -> None:
        self._preparar_dos_turnos()
        self._configurar_orca(terminals=[self.handle_viejo, self.handle_nuevo])
        self._assert_permitido(self._abrir_propio(1000, tool_use_id="toolu_1"))
        batch = self._base_payload(
            "PostToolBatch",
            tool_calls=[{
                "tool_name": "Bash",
                "tool_input": {"command": "orca terminal create ..."},
                "tool_use_id": "toolu_1",
                "tool_response": {"stdout": FIXTURE_TERMINAL_CREATE},
            }],
        )
        self._correr_hook(batch, env_extra=self._env(1005))
        # Pasa a falla al vencer con handle_nuevo vivo
        self._correr_hook(
            self._base_payload("Stop", prompt_id="p1", stop_hook_active=True),
            env_extra=self._env(1300),
        )
        # Segunda apertura rechazada mientras handle_nuevo siga en terminal list
        motivo = self._assert_denegado(self._abrir_propio(1310, tool_use_id="toolu_2"))
        self.assertIn(self.handle_nuevo, motivo)
        # Cerrarla siempre se permite
        self._assert_permitido(
            self._correr_hook(
                self._pre_tool_use("Bash", {"command": f"orca terminal close --terminal {self.handle_nuevo} --tab"}),
                env_extra=self._env(1312),
            )
        )
        # Una vez cerrada (ya no está en terminal list), la segunda apertura pasa
        self._configurar_orca(terminals=[self.handle_viejo])
        self._assert_permitido(self._abrir_propio(1315, tool_use_id="toolu_3"))

        # Dos PreToolUse simultáneos dejan pasar una sola apertura
        self.state_path.unlink()
        env = os.environ.copy()
        env["HOME"] = str(self.home)
        env["CLAUDE_CONFIG_DIR"] = str(self.config)
        env["PATH"] = os.pathsep.join([str(self.bin_dir), env.get("PATH", "")])
        env.pop("CLAUDE_CODE_ENTRYPOINT", None)
        env["ORCA_TERMINAL_HANDLE"] = self.handle_viejo
        env["SUPERVISAR_TRASPASO_AHORA"] = "2000"
        payload = json.dumps(
            self._pre_tool_use(
                "Bash",
                {"command": 'orca terminal create --command \'claude -n orq-demo -- "$(cat /tmp/p)"\' --json'},
                tool_use_id="toolu_par",
            )
        )
        p1 = subprocess.Popen([sys.executable, "-B", str(SCRIPT)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
        p2 = subprocess.Popen([sys.executable, "-B", str(SCRIPT)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
        out1, err1 = p1.communicate(payload, timeout=10)
        out2, err2 = p2.communicate(payload, timeout=10)
        self.assertEqual(p1.returncode, 0, err1)
        self.assertEqual(p2.returncode, 0, err2)
        salidas = [out1.strip(), out2.strip()]
        permitidas = sum(1 for s in salidas if s == "")
        denegadas = sum(1 for s in salidas if s and json.loads(s)["hookSpecificOutput"]["permissionDecision"] == "deny")
        self.assertEqual((permitidas, denegadas), (1, 1), salidas)

    def test_apertura_propia_envuelta_en_turno_1_y_sin_nombre_valido(self) -> None:
        self._preparar_dos_turnos()
        for cmd in (
            'H=$(orca terminal create --command \'claude -n orq-demo -- "$(cat /tmp/p)"\' --json)',
            'for i in 1; do orca terminal create --command \'claude -n orq-demo -- "$(cat /tmp/p)"\' --json; done',
            'bash -c \'orca terminal create --command "claude -n orq-demo" --json\'',
        ):
            with self.subTest(cmd=cmd):
                self.state_path.unlink(missing_ok=True)
                self._assert_permitido(self._abrir_propio(1000, tool_use_id="toolu_w", cmd=cmd))
                self.assertEqual(json.loads(self.state_path.read_text(encoding="utf-8"))["estado"], "abriendo")

        # Sin nombre propio válido: terminal create pasa y cuenta como apertura; worker-start sigue bloqueado
        self.state_path.unlink(missing_ok=True)
        self._configurar_orca(run_current={"ok": True, "result": {"runId": "run_bad", "objective": "intent/demo;malo/intent.md"}})
        self._preparar_seis_turnos_desde_bajo()
        self._assert_denegado(
            self._correr_hook(
                self._pre_tool_use("Bash", {"command": 'orca orchestration worker-start --spec "x"'}),
                env_extra=self._env(1000),
            )
        )
        self._assert_permitido(
            self._abrir_propio(1005, tool_use_id="toolu_noname", cmd='orca terminal create --command "claude" --json')
        )
        self.assertEqual(json.loads(self.state_path.read_text(encoding="utf-8"))["estado"], "abriendo")

    def test_dos_fallas_misma_sesion_un_solo_send_y_supervisor_y_envio_dudoso(self) -> None:
        self._preparar_dos_turnos()
        # Primera falla: Stop dos veces en pendiente
        res1 = self._correr_hook(self._base_payload("Stop", prompt_id="p1", stop_hook_active=False), env_extra=self._env(1000))
        self._assert_stop_contexto(json.loads(res1.stdout))
        self._assert_permitido(
            self._correr_hook(self._base_payload("Stop", prompt_id="p1", stop_hook_active=True), env_extra=self._env(1005))
        )
        self.assertEqual(len(self._llamadas_send()), 1)

        # Segunda falla: reintenta y vence el plazo
        self._assert_permitido(self._abrir_propio(1010, tool_use_id="toolu_r"))
        self._correr_hook(
            self._base_payload("PostToolBatch", tool_calls=[{
                "tool_name": "Bash",
                "tool_input": {"command": "orca terminal create ..."},
                "tool_use_id": "toolu_r",
                "tool_response": {"stdout": FIXTURE_TERMINAL_CREATE},
            }]),
            env_extra=self._env(1015),
        )
        self._assert_permitido(
            self._correr_hook(self._base_payload("Stop", prompt_id="p2", stop_hook_active=True), env_extra=self._env(1320))
        )
        self.assertEqual(len(self._llamadas_send()), 1)

        # Envío dudoso (falla) no se repite en la segunda falla
        self.state_path.unlink()
        self.orca_calls.unlink(missing_ok=True)
        self._configurar_orca(send_ok=False, send_rc=1)
        self._correr_hook(self._base_payload("Stop", prompt_id="p1", stop_hook_active=False), env_extra=self._env(1000))
        self._correr_hook(self._base_payload("Stop", prompt_id="p1", stop_hook_active=True), env_extra=self._env(1005))
        self.assertEqual(len(self._llamadas_send()), 2)
        self._assert_permitido(self._abrir_propio(1010, tool_use_id="toolu_r2"))
        self._correr_hook(
            self._base_payload("PostToolBatch", tool_calls=[{
                "tool_name": "Bash",
                "tool_input": {"command": "orca terminal create ..."},
                "tool_use_id": "toolu_r2",
                "tool_response": {"stdout": FIXTURE_TERMINAL_CREATE},
            }]),
            env_extra=self._env(1015),
        )
        self._correr_hook(self._base_payload("Stop", prompt_id="p2", stop_hook_active=True), env_extra=self._env(1320))
        self.assertEqual(len(self._llamadas_send()), 2)

        # Supervisor sin nombre propio válido usa session_id y avisa al run propio
        bad_repo = self.root / "repo malo"
        bad_repo.mkdir()
        subprocess.run(["git", "init", "-q", str(bad_repo)], check=True)
        (bad_repo / ".git" / "supervisar").mkdir(parents=True)
        (bad_repo / ".git" / "supervisar" / "run").write_text("run_sup_bad\n", encoding="utf-8")
        self.state_path.unlink()
        self.orca_calls.unlink(missing_ok=True)
        self._configurar_orca(
            run_current={"ok": True, "result": {"runId": "run_sup_bad", "objective": "supervisor"}},
            send_ok=True,
        )
        self._correr_hook(self._base_payload("Stop", cwd=str(bad_repo), prompt_id="ps1", stop_hook_active=False), env_extra=self._env(1000))
        self._correr_hook(self._base_payload("Stop", cwd=str(bad_repo), prompt_id="ps1", stop_hook_active=True), env_extra=self._env(1005))
        sends_sup = self._llamadas_send()
        self.assertEqual(len(sends_sup), 1)
        self.assertEqual(self._extraer_flag_argv(sends_sup[0], "--to"), "run:run_sup_bad")
        self.assertEqual(
            self._extraer_flag_argv(sends_sup[0], "--subject"),
            f"pregunta: el traspaso de {self.session_id} no se completó",
        )

    def test_anula_aviso_al_pasar_a_hecho_bajar_del_30_y_en_cierre_propio(self) -> None:
        self._preparar_dos_turnos()

        # Caso A: pierde el run -> hecho + decisión anulada
        self._correr_hook(self._base_payload("Stop", prompt_id="p1", stop_hook_active=False), env_extra=self._env(1000))
        self._correr_hook(self._base_payload("Stop", prompt_id="p1", stop_hook_active=True), env_extra=self._env(1005))
        self._configurar_orca(run_current=json.loads(FIXTURE_SIN_RUN))
        self._assert_permitido(self._correr_hook(self._post_tool_batch(), env_extra=self._env(1010)))
        self.assertEqual(json.loads(self.state_path.read_text(encoding="utf-8"))["estado"], "hecho")
        sends = self._llamadas_send()
        self.assertEqual(len(sends), 2)
        self.assertEqual(self._extraer_flag_argv(sends[1], "--subject"), "decisión: msg_aviso_1")
        self.assertEqual(self._extraer_flag_argv(sends[1], "--body"), "anulada: traspaso resuelto")

        # Caso B: baja del 30 % -> inicio + decisión anulada
        self.state_path.unlink()
        self.orca_calls.unlink(missing_ok=True)
        self._configurar_orca(run_current=json.loads(FIXTURE_CON_RUN))
        self._correr_hook(self._base_payload("Stop", prompt_id="p1", stop_hook_active=False), env_extra=self._env(1000))
        self._correr_hook(self._base_payload("Stop", prompt_id="p1", stop_hook_active=True), env_extra=self._env(1005))
        _escribir_transcript_bajo_umbral_tras_compact(self.transcript)
        self._assert_permitido(self._correr_hook(self._post_tool_batch(), env_extra=self._env(1010)))
        sends_b = self._llamadas_send()
        self.assertEqual(len(sends_b), 2)
        self.assertEqual(self._extraer_flag_argv(sends_b[1], "--body"), "anulada: traspaso resuelto")

        # Caso C: PreToolUse de su propio terminal close (permitido) anula aviso abierto
        self.state_path.unlink()
        self.orca_calls.unlink(missing_ok=True)
        self._preparar_dos_turnos()
        self._configurar_orca(run_current=json.loads(FIXTURE_SIN_RUN))
        _escribir_transcript(self.transcript, [200_000, 300_000], titulo="orq-close")
        self._correr_hook(self._base_payload("Stop", prompt_id="p1", stop_hook_active=False), env_extra=self._env(1000))
        self._correr_hook(self._base_payload("Stop", prompt_id="p1", stop_hook_active=True), env_extra=self._env(1005))
        # En pendiente (o si tuviera aviso abierto sin run), cerrar propio manda anulada
        st = json.loads(self.state_path.read_text(encoding="utf-8"))
        msg_id_c = st["aviso_msg_id"]
        self._assert_permitido(
            self._correr_hook(
                self._pre_tool_use("Bash", {"command": 'orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab'}),
                env_extra=self._env(1010),
            )
        )
        sends_c = self._llamadas_send()
        self.assertEqual(len(sends_c), 2)
        self.assertEqual(self._extraer_flag_argv(sends_c[1], "--subject"), f"decisión: {msg_id_c}")
        self.assertEqual(self._extraer_flag_argv(sends_c[1], "--body"), "anulada: traspaso resuelto")

    def test_nacio_sobre_avisa_una_vez_y_deja_lanzar(self) -> None:
        _escribir_transcript_nacio_sobre(self.transcript, 350_000)
        # No da orden ni bloquea Stop ni lanzamientos; avisa una sola vez
        self._assert_permitido(self._correr_hook(self._post_tool_batch(), env_extra=self._env(1000)))
        self._assert_permitido(self._correr_hook(self._post_tool_batch(), env_extra=self._env(1010)))
        self._assert_permitido(
            self._correr_hook(self._base_payload("Stop", prompt_id="p1", stop_hook_active=False), env_extra=self._env(1020))
        )
        self._assert_permitido(
            self._correr_hook(
                self._pre_tool_use("Bash", {"command": 'orca orchestration worker-start --spec "x"'}),
                env_extra=self._env(1030),
            )
        )
        self.assertEqual(len(self._llamadas_send()), 1)
        estado = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.assertEqual(estado["estado"], "falla")
        self.assertEqual(estado["motivo_falla"], "nacio_sobre")

    def test_sin_medida_solo_avisa_en_stop_no_worker_ni_sdk_y_recupera_bajo_umbral(self) -> None:
        # sin_ventana en PostToolBatch y PreToolUse: solo registra, no avisa
        (self.config / "context-window" / self.session_id).unlink()
        _escribir_transcript(self.transcript, [300_000], modelo="claude-desconocido")
        self._assert_permitido(self._correr_hook(self._post_tool_batch(), env_extra=self._env(1000)))
        self._assert_permitido(
            self._correr_hook(
                self._pre_tool_use("Bash", {"command": 'orca orchestration worker-start --spec "x"'}),
                env_extra=self._env(1005),
            )
        )
        self.assertEqual(len(self._llamadas_send()), 0)

        # sin_ventana en Stop: pasa a falla y avisa una vez al panel, deja terminar y lanzar
        self._assert_permitido(
            self._correr_hook(self._base_payload("Stop", prompt_id="p1", stop_hook_active=False), env_extra=self._env(1010))
        )
        self._assert_permitido(
            self._correr_hook(self._base_payload("Stop", prompt_id="p2", stop_hook_active=False), env_extra=self._env(1015))
        )
        self.assertEqual(len(self._llamadas_send()), 1)
        estado = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.assertEqual(estado["estado"], "falla")
        self.assertEqual(estado["motivo_falla"], "sin_medida")

        # Si después se puede medir bajo el umbral, vuelve al inicio y anula el aviso
        (self.config / "context-window" / self.session_id).write_text("1000000", encoding="utf-8")
        _escribir_transcript(self.transcript, [100_000])
        self._assert_permitido(self._correr_hook(self._post_tool_batch(), env_extra=self._env(1020)))
        sends = self._llamadas_send()
        self.assertEqual(len(sends), 2)
        self.assertEqual(self._extraer_flag_argv(sends[1], "--body"), "anulada: traspaso resuelto")

        # Worker sin transcript en Stop: NO avisa ni guarda estado
        self.state_path.unlink(missing_ok=True)
        self.orca_calls.unlink(missing_ok=True)
        self.transcript.unlink(missing_ok=True)
        self._configurar_orca(run_current=json.loads(FIXTURE_SIN_RUN))
        self._assert_permitido(
            self._correr_hook(self._base_payload("Stop", prompt_id="pw", stop_hook_active=False), env_extra=self._env(1030))
        )
        self.assertEqual(len(self._llamadas_send()), 0)
        self.assertFalse(self.state_path.exists())

        # CLAUDE_CODE_ENTRYPOINT=sdk-cli: salida temprana en todos los eventos, sin Orca ni estado
        self.orca_calls.unlink(missing_ok=True)
        self._configurar_orca(run_current=json.loads(FIXTURE_CON_RUN))
        for ev in (
            self._post_tool_batch(),
            self._pre_tool_use("Bash", {"command": 'orca orchestration worker-start --spec "x"'}),
            self._base_payload("Stop", prompt_id="psdk", stop_hook_active=False),
        ):
            self._assert_permitido(
                self._correr_hook(ev, env_extra=self._env(1040, CLAUDE_CODE_ENTRYPOINT="sdk-cli"))
            )
        self.assertEqual(self._llamadas_orca(), [])
        self.assertFalse(self.state_path.exists())

    def test_cuota_vuelve_a_pendiente_sin_aviso_y_recupera_y_marca_vieja_no_tapa_falla(self) -> None:
        self._preparar_dos_turnos()
        self._configurar_orca(terminals=[self.handle_viejo, self.handle_nuevo])

        # Apertura a t=1000, esperando con handle_nuevo vivo
        self._assert_permitido(self._abrir_propio(1000, tool_use_id="toolu_q1"))
        self._correr_hook(
            self._base_payload("PostToolBatch", tool_calls=[{
                "tool_name": "Bash",
                "tool_input": {"command": "orca terminal create ..."},
                "tool_use_id": "toolu_q1",
                "tool_response": {"stdout": FIXTURE_TERMINAL_CREATE},
            }]),
            env_extra=self._env(1005),
        )
        # Otra sesión del mismo perfil golpea rate_limit a t=1050
        self._assert_permitido(
            self._correr_hook(
                self._base_payload("StopFailure", session_id="ses-hermana", error="rate_limit"),
                env_extra=self._env(1050),
            )
        )
        # Vence plazo a t=1300: NO pasa a falla ni avisa; vuelve a pendiente y conserva handle_nuevo
        res = self._correr_hook(self._post_tool_batch(), env_extra=self._env(1300))
        ctx = json.loads(res.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn(self.handle_nuevo, ctx)
        self.assertEqual(len(self._llamadas_send()), 0)
        estado = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.assertEqual(estado["estado"], "pendiente")
        self.assertEqual(estado["handle_nuevo"], self.handle_nuevo)

        # Segunda apertura rechazada mientras handle_nuevo viva; cerrarla se permite
        self._assert_denegado(self._abrir_propio(1310, tool_use_id="toolu_q2"))
        self._assert_permitido(
            self._correr_hook(
                self._pre_tool_use("Bash", {"command": f"orca terminal close --terminal {self.handle_nuevo} --tab"}),
                env_extra=self._env(1312),
            )
        )
        self._configurar_orca(terminals=[self.handle_viejo])
        self._assert_permitido(self._abrir_propio(1320, tool_use_id="toolu_q3"))
        self._correr_hook(
            self._base_payload("PostToolBatch", tool_calls=[{
                "tool_name": "Bash",
                "tool_input": {"command": "orca terminal create ..."},
                "tool_use_id": "toolu_q3",
                "tool_response": {"stdout": FIXTURE_TERMINAL_CREATE},
            }]),
            env_extra=self._env(1325),
        )
        # Ahora la nueva toma el run -> hecho sin avisos
        self._configurar_orca(run_current=json.loads(FIXTURE_SIN_RUN))
        self._assert_permitido(self._correr_hook(self._post_tool_batch(), env_extra=self._env(1330)))
        self.assertEqual(json.loads(self.state_path.read_text(encoding="utf-8"))["estado"], "hecho")
        self.assertEqual(len(self._llamadas_send()), 0)

        # Marca de cuota vieja (t=1050) NO tapa una falla real posterior (apertura t=2000, vence t=2300)
        self.state_path.unlink()
        self._configurar_orca(run_current=json.loads(FIXTURE_CON_RUN), terminals=[self.handle_viejo])
        self._assert_permitido(self._abrir_propio(2000, tool_use_id="toolu_real"))
        self._correr_hook(
            self._base_payload("PostToolBatch", tool_calls=[{
                "tool_name": "Bash",
                "tool_input": {"command": "orca terminal create ..."},
                "tool_use_id": "toolu_real",
                "tool_response": {"stdout": FIXTURE_TERMINAL_CREATE},
            }]),
            env_extra=self._env(2005),
        )
        # Otro perfil golpea cuota a t=2050: NO debe tapar la falla real
        self._assert_permitido(
            self._correr_hook(
                self._base_payload("StopFailure", session_id="ses-otro-perfil", error="rate_limit"),
                env_extra=self._env(2050, CLAUDE_CONFIG_DIR=str(self.home / ".claude-personal")),
            )
        )
        self._assert_permitido(
            self._correr_hook(self._base_payload("Stop", prompt_id="pr", stop_hook_active=True), env_extra=self._env(2300))
        )
        self.assertEqual(json.loads(self.state_path.read_text(encoding="utf-8"))["estado"], "falla")
        self.assertEqual(len(self._llamadas_send()), 1)

    def test_turno_noche_escribe_en_informe_cerrado_o_sin_permiso_va_al_panel(self) -> None:
        self._preparar_dos_turnos()
        tn_dir = self.home / "Documentos" / "turno-noche"
        tn_dir.mkdir(parents=True)
        # 2026-12-23 en epoch local aproximado: usar datetime.fromtimestamp(t) desde el test
        from datetime import date, datetime
        ahora = datetime(2026, 12, 23, 12, 0, 0).timestamp()
        hoy = date(2026, 12, 23).isoformat()
        ficha = tn_dir / f"{hoy}-mi-repo.ficha.md"
        informe = tn_dir / f"{hoy}-mi-repo.md"
        ficha.write_text(f"# Ficha\n- **Proyecto:** mi-repo\n- **Ruta:** {self.repo}\n", encoding="utf-8")
        informe.write_text(
            "# Informe\n\n## Para el usuario\n- *(Nada)*\n\n## Cierre\n- **Hora de finalización:** <HH:MM>\n- **Estado de apagado:** <No>\n",
            encoding="utf-8",
        )
        self._correr_hook(self._base_payload("Stop", prompt_id="p1", stop_hook_active=False), env_extra=self._env(ahora))
        self._correr_hook(self._base_payload("Stop", prompt_id="p1", stop_hook_active=True), env_extra=self._env(ahora + 5))
        self.assertEqual(len(self._llamadas_send()), 0)
        texto = informe.read_text(encoding="utf-8")
        self.assertIn("orq-demo", texto.split("## Cierre")[0])

        # Informe con ## Cierre completo -> va al panel
        self.state_path.unlink()
        self.orca_calls.unlink(missing_ok=True)
        informe.write_text(
            "# Informe\n\n## Para el usuario\n- *(Nada)*\n\n## Cierre\n- **Hora de finalización:** 07:10\n- **Estado de apagado:** No configurado para apagar\n- **Sesiones / workers:** todos los workers cerrados\n",
            encoding="utf-8",
        )
        self._correr_hook(self._base_payload("Stop", prompt_id="p1", stop_hook_active=False), env_extra=self._env(ahora))
        self._correr_hook(self._base_payload("Stop", prompt_id="p1", stop_hook_active=True), env_extra=self._env(ahora + 5))
        self.assertEqual(len(self._llamadas_send()), 1)

        # Informe de turno noche sin permiso de escritura -> cae al panel
        self.state_path.unlink()
        self.orca_calls.unlink(missing_ok=True)
        informe.write_text(
            "# Informe\n\n## Para el usuario\n- *(Nada)*\n\n## Cierre\n- **Hora de finalización:** <HH:MM>\n",
            encoding="utf-8",
        )
        if os.geteuid() != 0:
            informe.chmod(0o444)
            tn_dir.chmod(0o555)
            try:
                self._correr_hook(self._base_payload("Stop", prompt_id="p1", stop_hook_active=False), env_extra=self._env(ahora))
                self._correr_hook(self._base_payload("Stop", prompt_id="p1", stop_hook_active=True), env_extra=self._env(ahora + 5))
                self.assertEqual(len(self._llamadas_send()), 1)
            finally:
                tn_dir.chmod(0o755)
                informe.chmod(0o644)

    def test_sin_run_ni_turno_noche_emite_system_message_una_vez(self) -> None:
        (self.sup_dir / "run").unlink()
        self._preparar_dos_turnos()
        self._correr_hook(self._base_payload("Stop", prompt_id="p1", stop_hook_active=False), env_extra=self._env(1000))
        res = self._correr_hook(self._base_payload("Stop", prompt_id="p1", stop_hook_active=True), env_extra=self._env(1005))
        data = json.loads(res.stdout)
        self.assertIn("systemMessage", data)
        self.assertNotIn("decision", data)
        self.assertIn("orq-demo", data["systemMessage"])
        self.assertEqual(self._llamadas_send(), [])
        # Segunda vez: no repite systemMessage
        self._assert_permitido(self._correr_hook(self._post_tool_batch(), env_extra=self._env(1010)))

    def test_flock_ocupado_deja_pasar_sin_trabar(self) -> None:
        import fcntl
        self._preparar_dos_turnos()
        lock_path = self.state_path.parent / f"{self.session_id}.lock"
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        with open(lock_path, "w", encoding="utf-8") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            try:
                inicio = time.monotonic()
                res = self._correr_hook(
                    self._base_payload("Stop", prompt_id="p_lock", stop_hook_active=False),
                    env_extra=self._env(1000),
                )
                dur = time.monotonic() - inicio
            finally:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
        self._assert_permitido(res)
        self.assertLess(dur, 4.0)
        self.assertIn("lock_timeout", {e.get("codigo") for e in self._leer_log()})


    # --- Paso 3: defectos corregidos ---

    CMD_PROPIO = 'orca terminal create --command \'claude -n orq-demo -- "$(cat /tmp/p)"\' --json'
    CMD_CIERRE = 'orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab'
    CMD_WORKER = 'orca orchestration worker-start --spec "x"'

    def _estado(self) -> dict:
        return json.loads(self.state_path.read_text(encoding="utf-8"))

    def _resultado_create(self, respuesta: object, ahora: float = 1005) -> subprocess.CompletedProcess[str]:
        return self._correr_hook(
            self._base_payload("PostToolBatch", tool_calls=[{
                "tool_name": "Bash",
                "tool_input": {"command": "orca terminal create ..."},
                "tool_use_id": "toolu_create",
                "tool_response": respuesta,
            }]),
            env_extra=self._env(ahora),
        )

    def _pre_en(self, comando: str, ahora: float) -> subprocess.CompletedProcess[str]:
        return self._correr_hook(self._pre_tool_use("Bash", {"command": comando}), env_extra=self._env(ahora))

    def _stop(self, ahora: float, prompt_id: str = "p1") -> subprocess.CompletedProcess[str]:
        return self._correr_hook(self._base_payload("Stop", prompt_id=prompt_id), env_extra=self._env(ahora))

    def test_esperando_reabre_solo_si_el_handle_ya_no_vive(self) -> None:
        self._preparar_dos_turnos()
        self._assert_permitido(self._abrir_propio(1000))
        self._resultado_create(FIXTURE_TERMINAL_CREATE)
        self._configurar_orca(terminals=[self.handle_viejo, self.handle_nuevo])
        self.assertIn(self.handle_nuevo, self._assert_denegado(self._abrir_propio(1010)))
        self._configurar_orca(terminals=[self.handle_viejo])
        self._assert_permitido(self._abrir_propio(1020))
        self.assertEqual(self._estado()["estado"], "abriendo")
        self.assertEqual(self._estado()["apertura_ts"], 1020)

        self._resultado_create("", 1025)  # esperando sin handle
        self._assert_denegado(self._abrir_propio(1030))

    def test_respuesta_con_texto_y_sin_handle_es_apertura_no_hecha(self) -> None:
        self._preparar_dos_turnos()
        rechazos = [
            "Permission for this action was denied by the Claude Code auto mode classifier. Reason: x",
            "The user doesn't want to proceed with this tool use. The tool use was rejected.",
            "The server-side auto mode classifier gave no verdict for this action.",
            "PreToolUse:Bash hook error: boom",
            "no, todavía no",
            [{"type": "text", "text": "Exit code 1\nboom"}],
            [{"type": "text", "text": "denegado"}],
        ]
        for respuesta in rechazos:
            with self.subTest(respuesta=respuesta):
                self.state_path.unlink(missing_ok=True)
                self._assert_permitido(self._abrir_propio(1000))
                res = self._resultado_create(respuesta)
                ctx = json.loads(res.stdout)["hookSpecificOutput"]["additionalContext"]
                self.assertIn("orca terminal list", ctx)
                self.assertEqual(self._estado()["estado"], "pendiente")

        for respuesta in ("", "(Bash completed with no output)", [{"type": "text", "text": "(Bash completed with no output)"}]):
            with self.subTest(sin_salida=respuesta):
                self.state_path.unlink()
                self._assert_permitido(self._abrir_propio(1000))
                self._resultado_create(respuesta)
                self.assertEqual(self._estado()["estado"], "esperando")
                self.assertIsNone(self._estado()["handle_nuevo"])

        self.state_path.unlink()
        self._assert_permitido(self._abrir_propio(1000))
        self._resultado_create([{"type": "text", "text": FIXTURE_TERMINAL_CREATE}])
        self.assertEqual(self._estado()["handle_nuevo"], self.handle_nuevo)

    def test_apertura_y_cierre_propios_en_un_comando(self) -> None:
        self._preparar_dos_turnos()
        self._stop(1000)  # pendiente
        for sep in (" ; ", " && "):
            with self.subTest(sep=sep):
                motivo = self._assert_denegado(self._pre_en(self.CMD_PROPIO + sep + self.CMD_CIERRE, 1005))
                self.assertIn("run-current", motivo)
                self.assertIn("separad", motivo)
                self.assertEqual(self._estado()["estado"], "pendiente")
        self._assert_permitido(self._pre_en(self.CMD_CIERRE, 1010))

        self._configurar_orca(run_current=json.loads(FIXTURE_SIN_RUN))
        self.state_path.unlink()
        _escribir_transcript(self.transcript, [200_000, 300_000], titulo="orq-demo")
        self._assert_permitido(self._pre_en(self.CMD_PROPIO + " ; " + self.CMD_CIERRE, 1015))

    def test_vencimiento_en_pre_tool_use_sin_panel_igual_decide(self) -> None:
        (self.sup_dir / "run").unlink()
        self._preparar_dos_turnos()
        casos = [(self.CMD_WORKER, True), (self.CMD_CIERRE, True), ("orca terminal close --terminal term_otra", False)]
        for comando, rechaza in casos:
            with self.subTest(comando=comando):
                self.state_path.unlink(missing_ok=True)
                self._assert_permitido(self._abrir_propio(1000))
                self._resultado_create(FIXTURE_TERMINAL_CREATE)
                data = json.loads(self._pre_en(comando, 1300).stdout)  # un solo JSON
                self.assertIn("orq-demo", data["systemMessage"])
                if rechaza:
                    self.assertEqual(data["hookSpecificOutput"]["permissionDecision"], "deny")
                else:
                    self.assertNotIn("hookSpecificOutput", data)

    def test_nacio_sobre_que_bajo_y_volvio_recibe_la_orden(self) -> None:
        _escribir_transcript(self.transcript, [350_000], nacio_sobre=True)
        self._correr_hook(self._post_tool_batch(), env_extra=self._env(1000))
        self.assertEqual(self._estado()["motivo_falla"], "nacio_sobre")
        # Bajó y volvió a cruzar sin que el hook viera el turno de abajo.
        _escribir_transcript(self.transcript, [350_000, 100_000, 320_000], nacio_sobre=True)
        res = self._correr_hook(self._post_tool_batch(), env_extra=self._env(1010))
        self.assertIn("handoff-clear", json.loads(res.stdout)["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(self._estado()["estado"], "pendiente")

    def test_sin_medida_que_despues_se_mide_sobre_recibe_la_orden(self) -> None:
        ventana = self.config / "context-window" / self.session_id
        ventana.unlink()
        _escribir_transcript(self.transcript, [300_000], modelo="claude-desconocido")
        self._stop(1000)
        self.assertEqual(self._estado()["motivo_falla"], "sin_medida")
        ventana.write_text("1000000", encoding="utf-8")
        _escribir_transcript(self.transcript, [200_000, 300_000])
        res = self._correr_hook(self._post_tool_batch(), env_extra=self._env(1010))
        self.assertIn("handoff-clear", json.loads(res.stdout)["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(self._estado()["estado"], "pendiente")
        self.assertEqual(self._extraer_flag_argv(self._llamadas_send()[-1], "--body"), "anulada: traspaso resuelto")

    def test_anular_el_aviso_no_rompe_la_vuelta_al_inicio(self) -> None:
        self._preparar_dos_turnos()
        self._stop(1000)
        self._stop(1005)
        _escribir_transcript_bajo_umbral_tras_compact(self.transcript)
        self._correr_hook(self._post_tool_batch(), env_extra=self._env(1010))
        self.assertIsNone(self._estado()["estado"])
        self.assertNotIn("error_interno", {e.get("codigo") for e in self._leer_log()})

    def test_aviso_que_no_sale_se_reintenta_o_va_a_system_message(self) -> None:
        self._preparar_dos_turnos()
        casos = [
            ({"send_fail_first": 1}, 2, False),
            ({"send_ok": False, "send_rc": 1}, 2, True),
            ({"send_sleep": 3.0}, 1, True),
        ]
        for config, envios, a_pantalla in casos:
            with self.subTest(config=config):
                self.state_path.unlink(missing_ok=True)
                self.orca_calls.unlink(missing_ok=True)
                self._configurar_orca(**config)
                self._stop(1000)
                res = self._stop(1005)
                self.assertEqual(len(self._llamadas_send()), envios)
                if a_pantalla:
                    self.assertIn("orq-demo", json.loads(res.stdout)["systemMessage"])
                else:
                    self._assert_permitido(res)
                    self.assertTrue(self._estado()["aviso_msg_id"])
                self._assert_permitido(self._stop(1010))  # un aviso por sesión
                self.assertEqual(len(self._llamadas_send()), envios)

    def _contexto_unico(self) -> str:
        body = self._extraer_flag_argv(self._llamadas_send()[-1], "--body") or ""
        return body.split("contexto: ", 1)[1]

    def _assert_aviso_claro(self, texto: str, *fragmentos: str) -> None:
        for fragmento in ("orq-demo", *fragmentos, "Con a)", "si no contestás"):
            self.assertIn(fragmento, texto)
        self.assertNotIn(" · ", texto)
        for interno in ("esperando", "nacio_sobre", "umbral", "hook"):
            self.assertNotIn(interno, texto.lower())
        self.assertIn(len(re.findall(r"\.(?:\s|$)", texto)), (2, 3, 4), texto)

    def test_aviso_de_traspaso_fallido_se_entiende(self) -> None:
        self._preparar_dos_turnos()
        self._stop(1000)
        self._stop(1005)
        self._assert_aviso_claro(self._contexto_unico(), "30 %", "no puede lanzar trabajo nuevo")

    def test_aviso_sin_traspaso_automatico_se_entiende_y_usa_el_umbral(self) -> None:
        _escribir_transcript(self.transcript, [350_000], nacio_sobre=True)
        self._correr_hook(self._post_tool_batch(), env_extra=self._env(1000, SUPERVISAR_TRASPASO_UMBRAL="25"))
        self._assert_aviso_claro(self._contexto_unico(), "25 %", "no va a traspasar sola")

        self.state_path.unlink()
        (self.config / "context-window" / self.session_id).unlink()
        _escribir_transcript(self.transcript, [300_000], modelo="claude-desconocido")
        self._stop(1010)
        self._assert_aviso_claro(self._contexto_unico(), "30 %", "no va a traspasar sola")


    # --- Revisión final: 13 puntos y tests que faltaban ---

    def _over(self, turnos: int = 1, **kw) -> None:
        _escribir_transcript(self.transcript, [300_000] * turnos, **kw)

    def _under(self, **kw) -> None:
        _escribir_transcript(self.transcript, [100_000], **kw)

    def _hook(self, payload: dict, ahora: float = 1000, **env) -> dict:
        res = self._correr_hook(payload, env_extra=self._env(ahora, **env))
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout) if res.stdout.strip() else {}

    def _cmd(self, comando: str, ahora: float = 1000, tid: str = "toolu_1") -> dict:
        return self._hook(self._pre_tool_use("Bash", {"command": comando}, tool_use_id=tid), ahora)

    def _batch(self, comando: str, respuesta: object, ahora: float = 1000, tid: str = "toolu_1") -> dict:
        return self._hook(self._base_payload("PostToolBatch", tool_calls=[
            {"tool_name": "Bash", "tool_input": {"command": comando}, "tool_use_id": tid, "tool_response": respuesta}]), ahora)

    def _fin(self, ahora: float = 1000, **extra) -> dict:
        extra.setdefault("prompt_id", "p1")
        return self._hook(self._base_payload("Stop", **extra), ahora)

    def _denegado(self, salida: dict) -> bool:
        return salida.get("hookSpecificOutput", {}).get("permissionDecision") == "deny"

    def _contexto(self, salida: dict) -> str:
        return salida.get("hookSpecificOutput", {}).get("additionalContext", "")

    def _vivos(self, *handles: str) -> None:
        self._configurar_orca(terminals=[self.handle_viejo, *handles])

    def _abrir(self, handle: str = "term_nueva-A", ahora: float = 1000, comando: str | None = None,
               previo: str = "", tid: str = "toolu_1") -> None:
        comando = comando or self.CMD_PROPIO
        self.assertFalse(self._denegado(self._cmd(comando, ahora, tid)))
        self._vivos(handle)
        self._batch(comando, previo + json.dumps({"ok": True, "result": {"terminal": {"handle": handle}}}, indent=2), ahora, tid)

    def _cuota(self, ahora: float) -> None:
        self._hook(self._base_payload("StopFailure", session_id="ses-hermana", error="rate_limit"), ahora)

    def _preguntas(self) -> list[str]:
        asuntos = [self._extraer_flag_argv(c, "--subject") or "" for c in self._llamadas_send()]
        return [a for a in asuntos if a.startswith("pregunta:")]

    def _modulo(self):
        loader = importlib.machinery.SourceFileLoader("traspaso_mod", str(SCRIPT))
        spec = importlib.util.spec_from_loader(loader.name, loader)
        mod = importlib.util.module_from_spec(spec)
        loader.exec_module(mod)
        return mod

    # 1
    def test_p1_handle_ni_propio_ni_cerrado(self) -> None:
        nueva = json.dumps({"ok": True, "result": {"terminal": {"handle": "term_nueva-B"}}}, indent=2)
        casos = [
            f"{self.handle_viejo}\n{nueva}",
            "Closed terminal tab tab1 (term_worker-9).\n" + nueva,
            f"{self.handle_viejo}\nCreated terminal term_nueva-B",
            f"{self.handle_viejo} term_worker-9\nterm_nueva-B",
        ]
        cmd = "orca terminal close --terminal term_worker-9 --tab; " + self.CMD_PROPIO
        self._over()
        for respuesta in casos:
            with self.subTest(respuesta=respuesta):
                self.state_path.unlink(missing_ok=True)
                self.assertFalse(self._denegado(self._cmd(cmd)))
                self._batch(cmd, respuesta)
                self.assertEqual(self._estado()["handle_nuevo"], "term_nueva-B")
        self.state_path.unlink()
        self._cmd(cmd)
        self._batch(cmd, f"{self.handle_viejo}\nClosed (term_worker-9).")
        self.assertIsNone(self._estado()["handle_nuevo"])

    # 2
    def test_cuota_vencida_con_subagente_ordena_reabrir_en_el_mismo_stop(self) -> None:
        self._over(3)
        self._abrir(ahora=1010)
        self._cuota(1100)
        salida = self._fin(1400, background_tasks=[StopEsperaSubagenteTest.SUBAGENTE_ACTIVO])
        self.assertIn("cerrá term_nueva-A y abrí otra", self._assert_stop_contexto(salida))
        self.assertEqual(self._estado()["stop_prompt_ids"], ["p1"])
        self.assertEqual(self._preguntas(), [])

    def test_p2_cuota_en_stop_con_prompt_ya_visto_no_falla(self) -> None:
        for extra in ({"prompt_id": "p1", "stop_hook_active": True}, {"prompt_id": "", "stop_hook_active": True}):
            with self.subTest(extra=extra):
                self.state_path.unlink(missing_ok=True)
                self._over()
                self._vivos()
                self._assert_stop_contexto(self._fin(1000))
                self._abrir(ahora=1010)
                self._cuota(1100)
                salida = self._fin(1400, **extra)
                self.assertIn("cerrá term_nueva-A y abrí otra", self._assert_stop_contexto(salida))
                self.assertEqual(self._estado()["estado"], "pendiente")
                self.assertEqual(self._preguntas(), [])
                self.assertTrue(self._denegado(self._cmd(self.CMD_CIERRE, 1410, "toolu_3")))

    def test_p2_cuota_vista_en_otro_evento_no_deja_el_prompt_viejo(self) -> None:
        self._over()
        self._fin(1000)
        self._abrir(ahora=1010)
        self._cuota(1100)
        self._batch("echo ok", "ok", 1400, "toolu_9")
        self._assert_stop_contexto(self._fin(1410))
        self.assertEqual(self._preguntas(), [])

    # 3
    def test_p3_here_string_no_es_heredoc(self) -> None:
        self._over(6)
        self.assertTrue(self._denegado(self._cmd('grep -q x <<< "$out"; ' + self.CMD_WORKER)))
        self.assertTrue(self._denegado(self._cmd('grep -q x <<<"$out"\n' + self.CMD_WORKER)))

    # 4
    def test_p4_handle_confiable_vale_aunque_otro_comando_falle(self) -> None:
        self._over()
        for salida_create in ('Exit code 1\n{"ok": true, "result": {"terminal": {"handle": "term_nueva-A"}}}',
                              "Exit code 1\nCreated terminal term_nueva-A"):
            with self.subTest(salida=salida_create):
                self.state_path.unlink(missing_ok=True)
                self._cmd(self.CMD_PROPIO)
                self._batch(self.CMD_PROPIO, salida_create)
                self.assertEqual((self._estado()["estado"], self._estado()["handle_nuevo"]), ("esperando", "term_nueva-A"))
        for rechazo in ("Exit code 1\nterm_citado-1", "Permission for this action was denied: term_citado-1",
                        "PreToolUse:Bash hook error: cerrá term_citado-1"):
            with self.subTest(rechazo=rechazo):
                self.state_path.unlink()
                self._cmd(self.CMD_PROPIO)
                self._batch(self.CMD_PROPIO, rechazo)
                self.assertEqual((self._estado()["estado"], self._estado()["handle_nuevo"]), ("pendiente", None))

    # 5
    def test_p5_hecho_se_deja_solo_si_recupera_un_run(self) -> None:
        self._over()
        self._batch("echo ok", "ok")
        self._configurar_orca(run_current=json.loads(FIXTURE_SIN_RUN))
        self.assertEqual(self._batch("echo ok", "ok", 1010), {})
        self.assertEqual(self._batch("echo ok", "ok", 1015), {})
        self.assertEqual(self._estado()["estado"], "hecho")
        self._configurar_orca(run_current=json.loads(FIXTURE_CON_RUN))
        self.assertIn("handoff-clear", self._contexto(self._batch("echo ok", "ok", 1020)))
        self.assertEqual(self._estado()["estado"], "pendiente")

    def test_p5_otro_run_empieza_de_cero(self) -> None:
        self._over(2)
        self._fin(1000)
        self._fin(1005)
        self.assertEqual(self._estado()["motivo_falla"], "traspaso")
        self._configurar_orca(run_current={"ok": True, "result": {"runId": "run_otro", "objective": "intent/otro/intent.md"}})
        self.assertFalse(self._denegado(self._cmd(self.CMD_WORKER, 1010)))
        self.assertIn("orq-otro", self._contexto(self._batch("echo ok", "ok", 1020)))
        self.assertEqual((self._estado()["estado"], self._estado()["motivo_falla"]), ("pendiente", None))

    # 6
    def test_p6_nacio_sobre_una_sola_pestana_y_no_se_cierra_con_ella_viva(self) -> None:
        _escribir_transcript(self.transcript, [350_000], nacio_sobre=True)
        self.assertFalse(self._denegado(self._cmd(self.CMD_PROPIO, 1000)))
        self.assertTrue(self._denegado(self._cmd(self.CMD_PROPIO, 1001, "toolu_2")))  # en curso
        self.assertTrue(self._denegado(self._cmd(self.CMD_CIERRE, 1002, "toolu_3")))
        self._vivos("term_nueva-A")
        self._batch(self.CMD_PROPIO, "Created terminal term_nueva-A", 1003)
        self.assertTrue(self._denegado(self._cmd(self.CMD_PROPIO, 1010, "toolu_2")))  # viva
        self.assertTrue(self._denegado(self._cmd(self.CMD_CIERRE, 1011, "toolu_3")))
        self.assertFalse(self._denegado(self._cmd(self.CMD_WORKER, 1012, "toolu_4")))
        self.assertEqual(self._estado()["motivo_falla"], "nacio_sobre")
        self._vivos()
        self.assertFalse(self._denegado(self._cmd(self.CMD_PROPIO, 1020, "toolu_5")))

    def test_p6_nacio_sobre_sin_apertura_puede_cerrar_y_anula_el_aviso(self) -> None:
        _escribir_transcript(self.transcript, [350_000], nacio_sobre=True)
        self._batch("echo ok", "ok")
        self.assertFalse(self._denegado(self._cmd(self.CMD_CIERRE, 1010)))
        self.assertEqual(self._extraer_flag_argv(self._llamadas_send()[-1], "--body"), "anulada: traspaso resuelto")

    # 7
    def test_p7_reintento_fallido_tras_falla_sigue_bloqueando(self) -> None:
        self._over(2)
        self._fin(1000)
        self._fin(1005)
        self._cmd(self.CMD_PROPIO, 1010)
        self._batch(self.CMD_PROPIO, "Exit code 1\nboom", 1011)
        self.assertEqual(self._estado()["estado"], "pendiente")
        self.assertTrue(self._denegado(self._cmd(self.CMD_WORKER, 1012, "toolu_2")))

    # 8 y apertura bajo el umbral
    def test_p8_apertura_bajo_el_umbral_se_recuerda_sin_llamar_a_orca(self) -> None:
        self._under(titulo="orq-demo")
        self.assertEqual(self._cmd(self.CMD_PROPIO), {})
        self.assertEqual(self._batch(self.CMD_PROPIO, "Created terminal term_nueva-A"), {})
        self.assertEqual(self._llamadas_orca(), [])
        self._vivos("term_nueva-A")
        self._over(titulo="orq-demo")
        self.assertIn("term_nueva-A", self._contexto(self._batch("echo ok", "ok", 1010, "toolu_9")))
        self.assertEqual((self._estado()["estado"], self._estado()["apertura_ts"]), ("esperando", 1000))
        self.assertTrue(self._denegado(self._cmd(self.CMD_PROPIO, 1020, "toolu_2")))

    def test_p8_apertura_vieja_muerta_o_de_otro_nombre_no_frena(self) -> None:
        for titulo, handle_guardado in (("orq-demo", "term_nueva-A"), ("otro-titulo", None)):
            with self.subTest(titulo=titulo):
                self.state_path.unlink(missing_ok=True)
                self._under(titulo=titulo)
                self._cmd(self.CMD_PROPIO)
                self._batch(self.CMD_PROPIO, "Created terminal term_nueva-A")
                self.assertEqual(self._estado().get("handle_nuevo") if self.state_path.exists() else None, handle_guardado)
                self._vivos()
                self._over(titulo="orq-demo")
                self.assertIn("handoff-clear", self._contexto(self._batch("echo ok", "ok", 2000, "toolu_9")))
                self.assertEqual(self._estado()["estado"], "pendiente")
                self.assertFalse(self._denegado(self._cmd(self.CMD_PROPIO, 2010, "toolu_2")))

    def test_p8_resumen_conserva_handle_hora_y_avisado(self) -> None:
        for en_curso in (False, True):
            with self.subTest(en_curso=en_curso):
                self.state_path.unlink(missing_ok=True)
                self._vivos("term_nueva-A")
                self._over()
                self._cmd(self.CMD_PROPIO)
                if not en_curso:
                    self._batch(self.CMD_PROPIO, "Created terminal term_nueva-A")
                self._under()
                self._batch(self.CMD_PROPIO if en_curso else "echo ok",
                            "Created terminal term_nueva-A" if en_curso else "ok", 1010,
                            "toolu_1" if en_curso else "toolu_8")
                self._over()
                self._batch("echo ok", "ok", 1020, "toolu_9")
                self.assertEqual((self._estado()["handle_nuevo"], self._estado()["apertura_ts"]), ("term_nueva-A", 1000))
                self.assertTrue(self._denegado(self._cmd(self.CMD_PROPIO, 1030, "toolu_2")))

    def _fallar_traspaso(self, ahora: float) -> None:
        self._over()
        self._fin(ahora, prompt_id=f"a{ahora}")
        self._fin(ahora + 1, prompt_id=f"a{ahora}")

    def _bajar(self, ahora: float) -> None:
        self._under()
        self._batch("echo ok", "ok", ahora)

    def test_p8_cada_falla_nueva_avisa_tras_resumen(self) -> None:
        for base in (1000, 3000):
            self._fallar_traspaso(base)
            self._bajar(base + 2)
        self.assertEqual(len(self._preguntas()), 2)

    def test_p8_una_misma_falla_avisa_una_sola_vez(self) -> None:
        self._fallar_traspaso(1000)
        self._bajar(1002)
        self._fallar_traspaso(2000)
        for turno in range(3):
            self._fin(2002 + turno, prompt_id=f"b{turno}")
            self._fin(2002 + turno, prompt_id=f"b{turno}")
        self.assertEqual(len(self._preguntas()), 2)

    def test_p8_sin_medida_y_nacio_sobre_no_repiten_tras_aviso_retirado(self) -> None:
        for tipo in ("sin_medida", "nacio_sobre"):
            with self.subTest(tipo=tipo):
                self.state_path.unlink(missing_ok=True)
                self.orca_calls.unlink(missing_ok=True)
                self._fallar_traspaso(1000)
                self._bajar(1002)
                if tipo == "sin_medida":
                    self._fin(1003, transcript_path="")
                else:
                    self._over(nacio_sobre=True)
                    self._batch("echo ok", "ok", 1003)
                self.assertEqual(self._estado()["motivo_falla"], tipo)
                self.assertEqual(len(self._preguntas()), 1)

    def test_p8_aviso_que_no_se_anulo_se_anula_antes_del_nuevo(self) -> None:
        self._fallar_traspaso(1000)
        self._configurar_orca(send_ok=False, send_rc=1)
        self._bajar(1002)
        self.assertEqual(self._estado()["aviso_msg_id"], "msg_aviso_1")
        self._configurar_orca()
        antes = len(self._llamadas_send())
        self._fallar_traspaso(2000)
        asuntos = [self._extraer_flag_argv(c, "--subject") for c in self._llamadas_send()[antes:]]
        self.assertEqual(len(asuntos), 2)
        self.assertEqual(asuntos[0], "decisión: msg_aviso_1")
        self.assertTrue(asuntos[1].startswith("pregunta:"))

    def test_p8_sin_medida_sobre_el_umbral_no_reabre_la_falla_de_traspaso(self) -> None:
        self._fallar_traspaso(1000)
        self._fin(1002, transcript_path="")
        self._fallar_traspaso(1003)
        self.assertEqual(len(self._llamadas_send()), 1)
        self.assertTrue(self._denegado(self._cmd('orca orchestration worker-start --spec "x"', 1005)))

    # 9
    def test_abriendo_vencido_tras_esperar_subagente_permite_lanzar_y_reordena_en_stop(self) -> None:
        self._over(2)
        self._cmd(self.CMD_PROPIO)
        self.assertEqual(self._fin(1010, background_tasks=[StopEsperaSubagenteTest.SUBAGENTE_ACTIVO]), {})

        self.assertFalse(self._denegado(self._cmd(self.CMD_WORKER, 1400, "toolu_2")))
        estado = self._estado()
        self.assertEqual(estado["estado"], "pendiente")
        self.assertTrue(estado["aviso_cancelada"])
        self.assertEqual(estado["causa_create"], "sin_resultado")
        self.assertEqual(self._preguntas(), [])
        orden = self._assert_stop_contexto(self._fin(1410, prompt_id="p2"))
        self.assertIn("handoff-clear", orden)
        self.assertIn("orca terminal list", orden)

    def test_create_tras_vencer_abriendo_se_rechaza_una_vez_y_pide_mirar(self) -> None:
        self._over(2)
        self._cmd(self.CMD_PROPIO)
        self._vivos("term_nueva-A")  # existe, pero el hook nunca vio el resultado
        salida = self._cmd(self.CMD_PROPIO, 1400, "toolu_2")
        self.assertTrue(self._denegado(salida), salida)
        self.assertIn("orca terminal list", salida["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertFalse(self._denegado(self._cmd(self.CMD_PROPIO, 1401, "toolu_3")))
        self.assertEqual(self._preguntas(), [])

    def test_vencimiento_de_abriendo_se_registra_como_apertura_vencida(self) -> None:
        self._over(2)
        self._cmd(self.CMD_PROPIO)
        self.assertEqual(self._cmd(self.CMD_WORKER, 1400, "toolu_2"), {})
        self.assertEqual(
            [e["event"] for e in self._leer_log() if e["codigo"] == "apertura_cancelada"], ["apertura_vencida"])

    def test_abriendo_vencido_con_cuota_posterior_no_avisa_y_reordena_en_stop(self) -> None:
        self._over(2)
        self._cmd(self.CMD_PROPIO)
        self._cuota(1100)
        self.assertFalse(self._denegado(self._cmd(self.CMD_WORKER, 1400, "toolu_2")))
        self.assertEqual(self._estado()["estado"], "pendiente")
        self.assertIn("orca terminal list", self._assert_stop_contexto(self._fin(1410, prompt_id="p2")))
        self.assertEqual(self._preguntas(), [])

    def test_abriendo_en_turno_6_con_subagente_advierte_antes_de_reabrir(self) -> None:
        self._over(6)
        self._cmd(self.CMD_PROPIO)
        salida = self._fin(1001, background_tasks=[StopEsperaSubagenteTest.SUBAGENTE_ACTIVO])
        self.assertEqual(self._estado()["causa_create"], "sin_resultado")
        self.assertIn("orca terminal list", self._assert_stop_contexto(salida))

    def test_p9_stop_en_abriendo_vuelve_a_pendiente_y_el_aviso_dice_que_fallo_la_apertura(self) -> None:
        self._over(2)
        self._cmd(self.CMD_PROPIO)
        salida = self._fin(1005)
        self.assertIn("orca terminal list", self._assert_stop_contexto(salida))
        self.assertEqual(self._estado()["estado"], "pendiente")
        self._fin(1006)
        self.assertIn("pestaña nueva", self._contexto_unico())

        self.state_path.unlink()
        self._cmd(self.CMD_PROPIO)
        self._batch(self.CMD_PROPIO, "Exit code 1\nboom")
        self._fin(1010)
        self._fin(1011)
        self.assertIn("el comando que abre la pestaña nueva dio error", self._contexto_unico())
        self.assertNotIn("boom", self._contexto_unico())

    # 10
    def test_p10_informe_o_ficha_no_utf8_no_pierde_el_aviso(self) -> None:
        tn = self.home / "Documentos" / "turno-noche"
        tn.mkdir(parents=True)
        hoy = date.fromtimestamp(1000).isoformat()
        (tn / f"{hoy}-otro.ficha.md").write_bytes(b"\xff\xfe mal")
        (tn / f"{hoy}-mi-repo.ficha.md").write_text("# Ficha\n", encoding="utf-8")
        (tn / f"{hoy}-mi-repo.md").write_bytes(b"\xff\xfe mal")
        self._over(2)
        self._fin(1000)
        self._fin(1005)
        self.assertEqual(len(self._preguntas()), 1)

    def test_p10_anulacion_que_no_sale_se_reintenta(self) -> None:
        self._over(2)
        self._fin(1000)
        self._fin(1005)
        self._configurar_orca(send_ok=False, send_rc=1)
        self._under()
        self._batch("echo ok", "ok", 1010)
        self.assertEqual(self._estado()["aviso_msg_id"], "msg_aviso_1")
        self._configurar_orca()
        self._batch("echo ok", "ok", 1020)
        self.assertIsNone(self._estado()["aviso_msg_id"])
        self.assertEqual(self._extraer_flag_argv(self._llamadas_send()[-1], "--body"), "anulada: traspaso resuelto")

    # 11
    def test_p11_error_interno_dice_tipo_archivo_linea_sesion_y_evento_sin_mensaje(self) -> None:
        self._over()
        self._configurar_orca(run_current={"ok": True, "result": {"runId": "run_x", "objective": "intent/demo/intent.md"}})
        self.transcript.write_text(json.dumps({"type": "assistant", "message": {
            "id": "m", "model": "claude-opus-5", "usage": {"input_tokens": "secreto"}}}) + "\n", encoding="utf-8")
        self._batch("echo ok", "ok")
        error = [e for e in self._leer_log() if e["codigo"] == "error_interno"][-1]
        self.assertRegex(error["detalle"], r"^TypeError@medida\.py:\d+$")
        self.assertEqual((error["session_id"], error["hook"]), (self.session_id, "PostToolBatch"))

    def test_p11_stop_sin_turnos_es_sin_medida(self) -> None:
        self.transcript.write_text('{"type": "user", "entrypoint": "cli"}\n', encoding="utf-8")
        self._fin(1000)
        self.assertEqual(self._estado()["motivo_falla"], "sin_medida")
        self.assertIn("sin_turnos", {e["codigo"] for e in self._leer_log()})
        self.assertEqual(len(self._preguntas()), 1)

    # 12
    def test_p12_nombre_desde_el_objective(self) -> None:
        mod = self._modulo()
        for objective in ("Orquestar intent/x/intent.md.", "Orquestar intent/x.", "Implementar intent/x/plan.md",
                          "Ver intent/x/spec.md, y seguir"):
            with self.subTest(objective=objective):
                self.assertEqual(mod._nombre_orquestador(objective, "repo", ""), "orq-x")
        self.assertEqual(mod._nombre_orquestador("Implementar intent/plan.md", "repo", ""), "orq-repo")

    # 13
    def test_p13_cierre_sin_terminal_es_propio(self) -> None:
        self._over()
        self._abrir()
        for comando in ("orca terminal close --tab", "orca terminal close", "orca terminal close --worktree active --all"):
            with self.subTest(comando=comando):
                self.assertTrue(self._denegado(self._cmd(comando, 1010, "toolu_2")))
        self.assertFalse(self._denegado(self._cmd("orca terminal close --worktree branch:otra --all", 1011, "toolu_2")))

    def test_p13_fstrings_sin_barras_para_python_310(self) -> None:
        fuente = SCRIPT.read_text(encoding="utf-8")
        arbol = ast.parse(fuente, feature_version=(3, 10))
        for nodo in ast.walk(arbol):
            if isinstance(nodo, ast.FormattedValue):
                self.assertNotIn("\\", ast.get_source_segment(fuente, nodo.value), f"línea {nodo.lineno}")

    def test_p13_fuera_de_orca_no_registra_error(self) -> None:
        self._over(6)
        self._configurar_orca(run_current=json.loads(FIXTURE_SIN_PANEL))
        self._hook(self._pre_tool_use("Bash", {"command": self.CMD_WORKER}), ORCA_TERMINAL_HANDLE="")
        self.assertNotIn("stable_pane_required", {e["codigo"] for e in self._leer_log()})
        self._configurar_orca(run_current=json.loads(FIXTURE_SIN_RUN))
        self._over(6, titulo="orq-suelto")
        salida = self._hook(self._pre_tool_use("Bash", {"command": self.CMD_WORKER}), ORCA_TERMINAL_HANDLE="")
        self.assertTrue(self._denegado(salida))  # el rol por título no cambia

    # Tests que faltaban y mutantes
    def test_m1_turno_5_deja_abrir_pestana_ajena_y_6_no(self) -> None:
        ajena = "orca terminal create --command 'codex' --json"
        for turnos, niega in ((5, False), (6, True)):
            _escribir_transcript(self.transcript, [300_000] * turnos, tool_use_ids_ultimo=["toolu_1"])
            self.assertEqual(self._denegado(self._cmd(ajena)), niega, turnos)

    def test_abriendo_y_esperando_bloquean_en_turnos_1_a_5(self) -> None:
        for turnos in range(1, 6):
            with self.subTest(turnos=turnos):
                self.state_path.unlink(missing_ok=True)
                _escribir_transcript(self.transcript, [300_000] * turnos, tool_use_ids_ultimo=["toolu_1", "toolu_2"])
                self._cmd(self.CMD_PROPIO)
                self.assertTrue(self._denegado(self._cmd(self.CMD_WORKER, 1001, "toolu_2")))  # abriendo
                self._batch(self.CMD_PROPIO, "Created terminal term_nueva-A", 1002)
                self.assertEqual(self._estado()["estado"], "esperando")
                self.assertTrue(self._denegado(self._cmd(self.CMD_WORKER, 1003, "toolu_2")))

    def test_m17_sin_medida_deja_lanzar_aunque_no_pueda_reiniciar(self) -> None:
        import fcntl
        self._over(6)
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        self.state_path.write_text(json.dumps({"estado": "falla", "motivo_falla": "sin_medida",
                                               "tuvo_run": True, "run_id": json.loads(FIXTURE_CON_RUN)["result"]["runId"]}))
        with open(self.state_path.with_suffix(".lock"), "w") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            self.assertFalse(self._denegado(self._cmd(self.CMD_WORKER)))

    def test_m19_bajar_del_30_reinicia_la_falla(self) -> None:
        (self.sup_dir / "run").unlink()  # sin panel no queda aviso que anular
        self._over(2)
        self._fin(1000)
        self._fin(1005)
        self._under()
        self._batch("echo ok", "ok", 1010)
        self.assertEqual((self._estado()["estado"], self._estado()["motivo_falla"]), (None, None))

    def test_m20_stop_sin_prompt_id_falla_con_stop_hook_active(self) -> None:
        self._over(2)
        self._fin(1000, prompt_id="")
        self._fin(1005, prompt_id="", stop_hook_active=True)
        self.assertEqual(self._estado()["estado"], "falla")

    def test_corre_igual_desde_un_worktree(self) -> None:
        arbol = self.root / "wt"
        git = ["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@t"]
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
        subprocess.run([*git, "worktree", "add", "-q", str(arbol)], check=True)
        self._configurar_orca(run_current={"ok": True, "result": {"runId": self.sup_run_id, "objective": "s"}})
        self._over(6)
        salida = self._hook({**self._pre_tool_use("Bash", {"command": self.CMD_WORKER}), "cwd": str(arbol)})
        self.assertTrue(self._denegado(salida))
        self.assertIn("sup-mi-repo", salida["hookSpecificOutput"]["permissionDecisionReason"])

    def test_ficha_de_ayer_y_por_ruta(self) -> None:
        tn = self.home / "Documentos" / "turno-noche"
        tn.mkdir(parents=True)
        ayer = (date.fromtimestamp(100_000) - timedelta(days=1)).isoformat()
        (tn / f"{ayer}-otro-nombre.ficha.md").write_text(f"- **Ruta:** `{self.repo}`\n", encoding="utf-8")
        informe = tn / f"{ayer}-otro-nombre.md"
        informe.write_text("# Informe\n", encoding="utf-8")
        self._over(2)
        self._fin(100_000)
        self._fin(100_005)
        self.assertIn("## Para el usuario\n- La sesión orq-demo", informe.read_text(encoding="utf-8"))
        self.assertEqual(self._llamadas_send(), [])

    def test_terminal_list_argv_y_su_falla_deja_pasar(self) -> None:
        self._over(2)
        self._abrir()
        self._cmd(self.CMD_PROPIO, 1010, "toolu_2")
        self.assertIn(["terminal", "list", "--limit", "10000", "--json"], self._llamadas_orca())
        self._configurar_orca(terminal_list_ok=False)
        self.assertEqual(self._cmd(self.CMD_PROPIO, 1020, "toolu_3"), {})
        self.assertIn("terminal_list_failed", {e["codigo"] for e in self._leer_log()})

    # Segunda tanda: avisos, nombre, apertura adoptada y textos
    def _traspaso_fallido(self, ahora: float, **kw) -> None:
        self._over(2, **kw)
        self._fin(ahora, prompt_id=f"f{ahora}")
        self._fin(ahora + 1, prompt_id=f"f{ahora}")

    def _asunto_traspaso_fallido(self) -> str:
        return "pregunta: el traspaso de orq-demo no se completó"

    def _sin_ventana(self) -> None:
        (self.config / "context-window" / self.session_id).unlink()
        _escribir_transcript(self.transcript, [300_000], modelo="claude-desconocido")

    def _con_ventana(self) -> None:
        (self.config / "context-window" / self.session_id).write_text("1000000", encoding="utf-8")

    def test_aviso_sin_medida_no_tapa_el_del_traspaso_fallido(self) -> None:
        self._sin_ventana()
        self._fin(1000)
        self._con_ventana()
        self._traspaso_fallido(1010)
        self.assertEqual(len(self._preguntas()), 2)
        self.assertEqual(self._preguntas()[-1], self._asunto_traspaso_fallido())

    def test_aviso_nacio_sobre_y_resumen_no_tapan_el_del_traspaso_fallido(self) -> None:
        _escribir_transcript(self.transcript, [350_000], nacio_sobre=True)
        self._batch("echo ok", "ok")
        self._under()
        self._batch("echo ok", "ok", 1005)
        self._traspaso_fallido(1010)
        self.assertEqual(len(self._preguntas()), 2)
        self.assertEqual(self._preguntas()[-1], self._asunto_traspaso_fallido())

    def test_ciclo_de_run_nuevo_vuelve_a_avisar(self) -> None:
        self._traspaso_fallido(1000)
        self._configurar_orca(run_current={"ok": True, "result": {"runId": "run_otro", "objective": "intent/demo/intent.md"}})
        self._traspaso_fallido(1010)
        self.assertEqual(len(self._preguntas()), 2)

    def test_medida_que_va_y_viene_avisa_una_sola_vez(self) -> None:
        for base in (1000, 2000):
            self._sin_ventana()
            self._fin(base)
            self._con_ventana()
            self._under()
            self._batch("echo ok", "ok", base + 5)
        self.assertEqual(len(self._preguntas()), 1)

    def test_aviso_viejo_abierto_se_anula_antes_del_de_traspaso(self) -> None:
        self._sin_ventana()
        self._fin(1000)
        self._con_ventana()
        self._configurar_orca(send_ok=False, send_rc=1)
        self._over(2)
        self._fin(1010)  # la anulación no sale y el aviso viejo queda abierto
        self._configurar_orca()
        self._fin(1011)
        asuntos = [self._extraer_flag_argv(c, "--subject") for c in self._llamadas_send()]
        self.assertEqual(asuntos[-2:], ["decisión: msg_aviso_1", self._asunto_traspaso_fallido()])
        self.assertEqual(self._estado()["aviso_msg_id"], "msg_aviso_3")  # el 2 fue la anulación

    def test_nacio_sobre_sin_nombre_un_create_cualquiera_no_cuenta_como_traspaso(self) -> None:
        self._configurar_orca(run_current={"ok": True, "result": {"runId": "run_x", "objective": "intent/"}})
        _escribir_transcript(self.transcript, [350_000], nacio_sobre=True)
        crear = "orca terminal create --command 'claude -n orq-worker' --json"
        self.assertFalse(self._denegado(self._cmd(crear, 1000)))
        self.assertFalse(self._denegado(self._cmd(crear, 1001, "toolu_2")))
        self.assertIsNone(self._estado().get("apertura_tool_use_id"))

    def _adoptar_apertura_vieja(self) -> None:
        self._under(titulo="orq-demo")
        self._cmd(self.CMD_PROPIO)
        self._batch(self.CMD_PROPIO, "Created terminal term_nueva-A")
        self._vivos("term_nueva-A")
        self._over(titulo="orq-demo")

    def test_apertura_vieja_adoptada_no_vence_en_el_acto(self) -> None:
        for con_cuota in (False, True):
            with self.subTest(con_cuota=con_cuota):
                self.state_path.unlink(missing_ok=True)
                self._adoptar_apertura_vieja()
                if con_cuota:
                    self._cuota(1500)
                self._batch("echo ok", "ok", 5000, "toolu_9")
                self.assertEqual((self._estado()["estado"], self._estado()["apertura_ts"]), ("esperando", 1000))
                self._batch("echo ok", "ok", 5299, "toolu_9")
                self.assertEqual(self._estado()["estado"], "esperando")
                self._batch("echo ok", "ok", 5300, "toolu_9")
                # La marca de cuota se compara con la apertura, no con la adopción.
                self.assertEqual(self._estado()["estado"], "pendiente" if con_cuota else "falla")

    def test_raiz_plan_o_spec_no_le_ganan_a_la_feature_nombrada(self) -> None:
        mod = self._modulo()
        casos = {
            "Orquestar intent/x/intent.md según intent/plan.md": "orq-x",
            "Implementar intent/x, ver intent/spec.md": "orq-x",
            "Según intent/plan.md implementar intent/x": "orq-x",
            "Ver intent/intent.md e intent/x/plan.md": "orq-repo",
            "Implementar intent/spec.md": "orq-repo",
        }
        for objective, esperado in casos.items():
            with self.subTest(objective=objective):
                self.assertEqual(mod._nombre_orquestador(objective, "repo", ""), esperado)

    def test_tras_traspaso_fallido_el_texto_no_promete_margen(self) -> None:
        self._traspaso_fallido(1000)
        self._cmd(self.CMD_PROPIO, 1010)
        contexto = self._contexto(self._batch(self.CMD_PROPIO, {"exit_code": 1, "stdout": ""}, 1011))
        motivo = self._assert_stop_contexto(self._fin(1012, prompt_id="nuevo"))
        for texto in (contexto, motivo):
            self.assertIn("lanzamientos están bloqueados", texto)
            self.assertNotRegex(texto, r"antes de bloquear|Quedan? \d|margen")

    def test_sin_medida_durante_el_reintento_no_pisa_la_falla_de_traspaso(self) -> None:
        for estado_reintento in ("pendiente", "abriendo", "esperando"):
            with self.subTest(estado=estado_reintento):
                self.state_path.unlink(missing_ok=True)
                self.orca_calls.unlink(missing_ok=True)
                self._con_ventana()
                self._configurar_orca()
                self._traspaso_fallido(1000)
                self._cmd(self.CMD_PROPIO, 1010)
                if estado_reintento == "pendiente":
                    self._batch(self.CMD_PROPIO, {"exit_code": 1, "stdout": ""}, 1011)
                elif estado_reintento == "esperando":
                    self._vivos("term_nueva-A")
                    self._batch(self.CMD_PROPIO, "Created terminal term_nueva-A", 1011)
                antes = self._estado()
                self.assertEqual((antes["estado"], antes["motivo_falla"]), (estado_reintento, "traspaso"))
                envios = len(self._llamadas_send())

                self._sin_ventana()
                self._fin(1012, prompt_id="ciego")
                self.assertEqual(self._estado(), antes)
                self.assertEqual(len(self._llamadas_send()), envios)

                self._con_ventana()
                self._over(2)
                self.assertTrue(self._denegado(self._cmd(self.CMD_WORKER, 1013, "toolu_w")))
                for ahora in (2000, 2001):
                    self._fin(ahora, prompt_id="g")
                self.assertEqual(len(self._preguntas()), 1)

    def test_el_aviso_reemplazado_no_se_anula_como_traspaso_resuelto(self) -> None:
        self._sin_ventana()
        self._fin(1000)
        self._con_ventana()
        self._configurar_orca(send_ok=False, send_rc=1)
        self._over(2)
        self._fin(1010)  # la anulación por volver a medir no sale y el aviso sigue abierto
        self._configurar_orca()
        self._fin(1011)
        anulacion = self._llamadas_send()[-2]
        self.assertEqual(self._extraer_flag_argv(anulacion, "--body"), "anulada: la reemplaza un aviso nuevo")


class StopEsperaSubagenteTest(TraspasoTestBase):
    SUBAGENTE_ACTIVO = {
        "id": "a00beeee1adecb16d",
        "type": "subagent",
        "status": "running",
        "description": "Preparar «Sin arrancar» para integrar",
    }
    SHELL_ACTIVO = {
        "id": "task-9",
        "type": "shell",
        "status": "running",
        "description": "loop langfuse",
        "command": "watch -n 60 echo hi",
    }

    def _preparar(self, turnos: int) -> None:
        self._instalar_orca_falso()
        _escribir_transcript(self.transcript, [300_000] * turnos)

    def _stop(self, prompt_id: str = "prompt-sub", stop_hook_active: bool = False, **extra) -> subprocess.CompletedProcess[str]:
        return self._correr_hook(
            self._base_payload("Stop", prompt_id=prompt_id, stop_hook_active=stop_hook_active, **extra),
            env_extra={"SUPERVISAR_TRASPASO_AHORA": "1000"},
        )

    def test_subagente_en_ejecucion_deja_terminar_en_turnos_1_y_5_y_ordena_en_6(self) -> None:
        for turno in (1, 5):
            with self.subTest(turno=turno):
                self.state_path.unlink(missing_ok=True)
                self.log_path.unlink(missing_ok=True)
                self._preparar(turno)
                # Primero con estado existente ya resuelto para comprobar que no lo modifica ni toca stop_prompt_ids.
                self.state_path.parent.mkdir(parents=True, exist_ok=True)
                estado_previo = {
                    "estado": "pendiente",
                    "stop_prompt_ids": ["previo"],
                    "tuvo_run": True,
                    "run_id": "run_fixture_1234",
                    "rol": "orquestador",
                    "perfil": "claude",
                }
                self.state_path.write_text(json.dumps(estado_previo), encoding="utf-8")

                res = self._stop(prompt_id="p-sub", background_tasks=[self.SUBAGENTE_ACTIVO])
                self._assert_permitido(res)
                self.assertEqual(json.loads(self.state_path.read_text(encoding="utf-8")), estado_previo)

                eventos = [e for e in self._leer_log() if e.get("event") == "stop_espera_subagente"]
                self.assertEqual(len(eventos), 1)
                self.assertEqual(eventos[0]["codigo"], "subagente_en_ejecucion")
                self.assertEqual(eventos[0]["turno"], turno)
                self.assertNotIn("Sin arrancar", json.dumps(eventos[0], ensure_ascii=False))
                self.assertNotIn("a00beeee1adecb16d", json.dumps(eventos[0], ensure_ascii=False))

        # Turno 6: ya sin margen, sigue como hoy y emite la orden.
        self.state_path.unlink(missing_ok=True)
        self.log_path.unlink(missing_ok=True)
        self._preparar(6)
        res6 = self._stop(prompt_id="p-sub-6", background_tasks=[self.SUBAGENTE_ACTIVO])
        self.assertEqual(res6.returncode, 0, res6.stderr)
        ctx = self._assert_stop_contexto(json.loads(res6.stdout))
        self.assertIn("handoff-clear", ctx)
        self.assertIn("a00beeee1adecb16d", ctx)
        estado6 = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.assertEqual(estado6["estado"], "pendiente")
        self.assertIn("p-sub-6", estado6["stop_prompt_ids"])
        self.assertFalse([e for e in self._leer_log() if e.get("event") == "stop_espera_subagente"])

    def test_subagente_terminado_y_comando_de_fondo_no_postergan_el_stop(self) -> None:
        casos = [
            ("completed", [{"id": "s1", "type": "subagent", "status": "completed"}]),
            ("killed", [{"id": "s2", "type": "subagent", "status": "killed"}]),
            ("failed", [{"id": "s3", "type": "subagent", "status": "failed"}]),
            ("stopped", [{"id": "s4", "type": "subagent", "status": "stopped"}]),
            ("shell_running", [self.SHELL_ACTIVO]),
        ]
        for nombre, tareas in casos:
            with self.subTest(caso=nombre):
                self.state_path.unlink(missing_ok=True)
                self.log_path.unlink(missing_ok=True)
                self._preparar(1)
                res = self._stop(prompt_id=f"p-{nombre}", background_tasks=tareas)
                self.assertEqual(res.returncode, 0, res.stderr)
                ctx = self._assert_stop_contexto(json.loads(res.stdout))
                self.assertIn("handoff-clear", ctx)
                self.assertFalse([e for e in self._leer_log() if e.get("event") == "stop_espera_subagente"])

    def test_background_tasks_ausente_o_mal_formado_sigue_como_hoy(self) -> None:
        casos: list[tuple[str, dict]] = [
            ("ausente", {}),
            ("none", {"background_tasks": None}),
            ("string", {"background_tasks": "subagent"}),
            ("dict", {"background_tasks": self.SUBAGENTE_ACTIVO}),
            ("lista_vacia", {"background_tasks": []}),
            ("items_no_dict", {"background_tasks": ["subagent", None, 42]}),
            ("sin_type", {"background_tasks": [{"id": "x", "status": "running"}]}),
            ("sin_status", {"background_tasks": [{"id": "x", "type": "subagent"}]}),
            ("tipos_invalidos", {"background_tasks": [{"id": "x", "type": ["subagent"], "status": True}]}),
        ]
        for nombre, extra in casos:
            with self.subTest(caso=nombre):
                self.state_path.unlink(missing_ok=True)
                self._preparar(1)
                res = self._stop(prompt_id=f"p-{nombre}", **extra)
                self.assertEqual(res.returncode, 0, res.stderr)
                self._assert_stop_contexto(json.loads(res.stdout))

    def test_mezcla_con_un_subagente_en_ejecucion_si_espera(self) -> None:
        self._preparar(1)
        res = self._stop(
            prompt_id="p-mix",
            background_tasks=[
                None,
                "malo",
                self.SHELL_ACTIVO,
                {"id": "done", "type": "subagent", "status": "completed"},
                self.SUBAGENTE_ACTIVO,
            ],
        )
        self._assert_permitido(res)
        estado_mix = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.assertIsNone(estado_mix.get("estado"))
        self.assertFalse(estado_mix.get("stop_prompt_ids"))

    def test_tras_esperar_siguiente_stop_sin_subagente_recibe_orden_y_no_falla(self) -> None:
        for activo in (False, True):
            with self.subTest(stop_hook_active=activo):
                self.state_path.unlink(missing_ok=True)
                self.orca_calls.unlink(missing_ok=True)
                self._preparar(1)
                self._assert_permitido(self._stop(prompt_id="p-wait", background_tasks=[self.SUBAGENTE_ACTIVO]))
                estado_wait = json.loads(self.state_path.read_text(encoding="utf-8"))
                self.assertIsNone(estado_wait.get("estado"))
                self.assertFalse(estado_wait.get("stop_prompt_ids"))

                self._preparar(2)
                res2 = self._stop(prompt_id="p-wait", stop_hook_active=activo)
                self.assertEqual(res2.returncode, 0, res2.stderr)
                data2 = json.loads(res2.stdout)
                ctx = self._assert_stop_contexto(data2)
                self.assertNotIn("systemMessage", data2)
                self.assertIn("handoff-clear", ctx)
                estado = json.loads(self.state_path.read_text(encoding="utf-8"))
                self.assertEqual(estado["estado"], "pendiente")
                self.assertEqual(estado["stop_prompt_ids"], ["p-wait"])

                # Un segundo Stop de la orden con el mismo prompt_id sin subagente sí pasa a falla.
                res3 = self._stop(prompt_id="p-wait", stop_hook_active=True)
                self.assertEqual(res3.returncode, 0, res3.stderr)
                data3 = json.loads(res3.stdout)
                self.assertNotIn("hookSpecificOutput", data3)
                self.assertNotIn("decision", data3)
                self.assertIn("systemMessage", data3)
                self.assertEqual(json.loads(self.state_path.read_text(encoding="utf-8"))["estado"], "falla")

    def test_abriendo_con_subagente_no_cambia_el_estado_y_el_stop_siguiente_normaliza(self) -> None:
        self._preparar(2)
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        estado_previo = {
            "estado": "abriendo",
            "apertura_ts": 990,
            "apertura_tool_use_id": "toolu_abrir",
            "tuvo_run": True,
            "run_id": "run_fixture_1234",
            "rol": "orquestador",
            "perfil": "claude",
        }
        self.state_path.write_text(json.dumps(estado_previo), encoding="utf-8")

        self._assert_permitido(self._stop(prompt_id="p-abr", background_tasks=[self.SUBAGENTE_ACTIVO]))
        self.assertEqual(json.loads(self.state_path.read_text(encoding="utf-8")), estado_previo)

        res = self._stop(prompt_id="p-abr")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("handoff-clear", self._assert_stop_contexto(json.loads(res.stdout)))
        estado = json.loads(self.state_path.read_text(encoding="utf-8"))
        self.assertEqual(estado["estado"], "pendiente")
        self.assertEqual(estado["causa_create"], "sin_resultado")
        self.assertEqual(estado["stop_prompt_ids"], ["p-abr"])

    def test_no_aplica_a_esperando_ni_a_falla(self) -> None:
        self._preparar(2)
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        # Estado esperando: sigue frenando aunque haya subagente running.
        self.state_path.write_text(
            json.dumps({"estado": "esperando", "handle_nuevo": "term_nueva-A", "apertura_ts": 990}),
            encoding="utf-8",
        )
        res_esp = self._stop(prompt_id="p-esp", background_tasks=[self.SUBAGENTE_ACTIVO])
        self.assertEqual(res_esp.returncode, 0, res_esp.stderr)
        ctx_esp = self._assert_stop_contexto(json.loads(res_esp.stdout))
        self.assertTrue("orca terminal wait" in ctx_esp or "run-current" in ctx_esp)
        self.assertFalse([e for e in self._leer_log() if e.get("event") == "stop_espera_subagente"])

        # Estado falla: deja terminar sin registrar stop_espera_subagente.
        self.log_path.unlink(missing_ok=True)
        self.state_path.write_text(
            json.dumps({"estado": "falla", "motivo_falla": "traspaso", "aviso_enviado": True}),
            encoding="utf-8",
        )
        self._assert_permitido(self._stop(prompt_id="p-falla", background_tasks=[self.SUBAGENTE_ACTIVO]))
        self.assertFalse([e for e in self._leer_log() if e.get("event") == "stop_espera_subagente"])


if __name__ == "__main__":
    unittest.main()
