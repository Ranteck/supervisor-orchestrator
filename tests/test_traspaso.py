"""Tests para el hook supervisar/skills/supervisar/scripts/traspaso (Tarea 2)."""
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import random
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
) -> None:
    lineas: list[str] = []
    if entrypoint:
        lineas.append(json.dumps({"type": "user", "entrypoint": entrypoint, "message": {"role": "user", "content": "hola"}}))
    if titulo:
        lineas.append(json.dumps({"type": "custom-title", "customTitle": titulo}))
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
                        "model": "claude-opus-5",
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
        self.assertEqual(data["decision"], "block")
        self.assertIn("cron-7", data["reason"])
        self.assertIn("7 * * * *", data["reason"])
        self.assertIn("task-9", data["reason"])
        self.assertIn("loop langfuse", data["reason"])
        self.assertIn("handoff-clear", data["reason"])

        # Mismo prompt_id: no vuelve a frenar
        payload_dup = dict(payload, stop_hook_active=True)
        self._assert_permitido(self._correr_hook(payload_dup))

        # Otro prompt_id: vuelve a frenar una vez
        payload2 = dict(payload, prompt_id="prompt-2", stop_hook_active=False)
        res2 = self._correr_hook(payload2)
        self.assertEqual(json.loads(res2.stdout)["decision"], "block")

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
            res = mod._analizar_lanzamientos(cmd)
            self.assertTrue(res is None or isinstance(res, list))
        duracion = time.monotonic() - inicio
        self.assertLess(duracion, 2.0, f"El fuzz tardó {duracion:.2f}s")


if __name__ == "__main__":
    unittest.main()
