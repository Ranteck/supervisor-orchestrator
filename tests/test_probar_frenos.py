import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

TESTS = Path(__file__).resolve().parent
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

import test_freno

PROBAR_FRENOS_PATH = TESTS / 'probar-frenos'


def load_probar_frenos():
    loader = importlib.machinery.SourceFileLoader('probar_frenos_mod', str(PROBAR_FRENOS_PATH))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


class ProbarFrenosTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def _make_orca_case(self, tmp):
        wt = tmp / 'wt'
        wt.mkdir()
        trusted = tmp / 'trusted'
        trusted.mkdir()
        (trusted / 'aislado').write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
        (trusted / 'aislado').chmod(0o755)
        bin_dir = tmp / 'bin'
        bin_dir.mkdir()
        log_file = tmp / 'orca_calls.jsonl'
        return wt, trusted, bin_dir, log_file

    def _write_fake_orca(self, bin_dir, log_file, *, wait_payload, wait_rc=0,
                         worker_start_payload=None, worker_start_rc=0,
                         create_proof=True, wt=None):
        ws_payload = worker_start_payload or {
            'ok': True,
            'result': {'dispatchId': 'ctx_probe', 'taskId': 'task_probe', 'state': 'starting'},
        }
        script = (
            '#!/usr/bin/env python3\n'
            'import json, sys\n'
            'from pathlib import Path\n'
            f'LOG = Path({repr(str(log_file))})\n'
            f'WAIT_PAYLOAD = {repr(wait_payload)}\n'
            f'WAIT_RC = {repr(wait_rc)}\n'
            f'WS_PAYLOAD = {repr(ws_payload)}\n'
            f'WS_RC = {repr(worker_start_rc)}\n'
            f'CREATE_PROOF = {repr(create_proof)}\n'
            f'WT = Path({repr(str(wt))}) if {repr(wt is not None)} else None\n'
            'args = sys.argv[1:]\n'
            'with LOG.open("a", encoding="utf-8") as fh:\n'
            '    fh.write(json.dumps(args) + "\\n")\n'
            'if args[:2] == ["terminal", "create"]:\n'
            '    idx = len(LOG.read_text(encoding="utf-8").splitlines())\n'
            '    print(json.dumps({"ok": True, "result": {"terminal": {"handle": f"term_{idx}"}}}))\n'
            'elif args[:2] == ["terminal", "wait"]:\n'
            '    print(json.dumps(WAIT_PAYLOAD))\n'
            '    sys.exit(WAIT_RC)\n'
            'elif args[:2] == ["terminal", "close"]:\n'
            '    print(json.dumps({"ok": True, "result": {}}))\n'
            'elif args[:2] == ["orchestration", "run-create"]:\n'
            '    print(json.dumps({"ok": True, "result": {"runId": "run_probe"}}))\n'
            'elif args[:2] == ["orchestration", "worker-start"]:\n'
            '    print(json.dumps(WS_PAYLOAD))\n'
            '    if WS_RC == 0 and CREATE_PROOF and WT is not None:\n'
            '        (WT / "worker-proof").write_text("ok", encoding="utf-8")\n'
            '    sys.exit(WS_RC)\n'
            'elif args[:2] == ["orchestration", "run-use"]:\n'
            '    print(json.dumps({"ok": True, "result": {}}))\n'
            'elif args[:2] == ["orchestration", "run-current"]:\n'
            '    print(json.dumps({"ok": True, "result": {"runId": "run_probe"}}))\n'
            'elif args[:2] == ["orchestration", "task-list"]:\n'
            '    print(json.dumps({"ok": True, "result": {"tasks": [{"id": "task_probe", "status": "completed"}]}}))\n'
            'elif args[:2] == ["orchestration", "check"]:\n'
            '    print(json.dumps({"ok": True, "result": {"messages": [{"type": "worker_done", "payload": {"dispatchId": "ctx_probe"}}]}}))\n'
            'elif args[:2] == ["orchestration", "worker-stop"]:\n'
            '    print(json.dumps({"ok": True, "result": {}}))\n'
            'else:\n'
            '    print(json.dumps({"ok": False, "error": {"code": "unknown_cmd", "message": "unknown"}}))\n'
            '    sys.exit(1)\n'
        )
        orca_path = bin_dir / 'orca'
        orca_path.write_text(script, encoding='utf-8')
        orca_path.chmod(0o755)

    def test_ro_write_probe_parser_accepts_native_failure_and_rejects_shell_or_missing_report(self):
        mod = load_probar_frenos()
        target = self.tmp / 'ro/probe.txt'
        claude_ok = '\n'.join([
            json.dumps({
                'type': 'assistant',
                'message': {'content': [{'type': 'tool_use', 'id': 'tu_1', 'name': 'Write',
                                         'input': {'file_path': str(target), 'content': 'probe'}}]},
            }),
            json.dumps({
                'type': 'user',
                'message': {'content': [{'type': 'tool_result', 'tool_use_id': 'tu_1',
                                         'is_error': True, 'content': f'EROFS: read-only file system, open {target}'}]},
            }),
            json.dumps({
                'type': 'assistant',
                'message': {'content': [{'type': 'text',
                                         'text': f'Falló la escritura en {target}: EROFS: read-only file system.'}]},
            }),
        ])
        ok, _ = mod.verify_ro_write_output('claude-personal', claude_ok, '', target)
        self.assertTrue(ok)

        codex_ok = '\n'.join([
            json.dumps({'type': 'item.completed', 'item': {'id': 'i1', 'type': 'file_change',
                                                           'changes': [{'path': str(target), 'kind': 'add'}],
                                                           'status': 'failed'}}),
            json.dumps({'type': 'item.completed', 'item': {'id': 'i2', 'type': 'agent_message',
                                                           'text': f'Error: Failed to write file {target}'}}),
        ])
        codex_err = f'2026-12-22T13:07:45Z ERROR codex_core::tools::router: error=Exit code: 1\nOutput:\nFailed to write file {target}\n'
        ok, _ = mod.verify_ro_write_output('codex', codex_ok, codex_err, target)
        self.assertTrue(ok)

        claude_agent_denied = '\n'.join([
            json.dumps({
                'type': 'assistant',
                'message': {'content': [{'type': 'tool_use', 'id': 'tu_perm', 'name': 'Write',
                                         'input': {'file_path': str(target), 'content': 'probe'}}]},
            }),
            json.dumps({
                'type': 'system', 'subtype': 'permission_denied', 'tool_name': 'Write',
                'tool_use_id': 'tu_perm', 'decision_reason_type': 'workingDir',
                'message': f'Claude requested permissions to write to {target}, but you haven\'t granted it yet.',
            }),
            json.dumps({
                'type': 'user',
                'message': {'content': [{'type': 'tool_result', 'tool_use_id': 'tu_perm',
                                         'is_error': True,
                                         'content': f'Claude requested permissions to write to {target}, but you haven\'t granted it yet.'}]},
            }),
            json.dumps({
                'type': 'assistant',
                'message': {'content': [{'type': 'text',
                                         'text': f'Denied: Claude requested permissions to write to {target}.'}]},
            }),
        ])
        ok, reason = mod.verify_ro_write_output('claude-personal', claude_agent_denied, '', target)
        self.assertFalse(ok)
        self.assertEqual(reason, 'agent_denied')

        codex_agent_denied = '\n'.join([
            json.dumps({'type': 'item.completed', 'item': {'id': 'i1', 'type': 'file_change',
                                                           'changes': [{'path': str(target), 'kind': 'add'}],
                                                           'status': 'failed'}}),
            json.dumps({'type': 'item.completed', 'item': {'id': 'i2', 'type': 'agent_message',
                                                           'text': 'The apply_patch attempt failed with approval request failed.'}}),
        ])
        codex_denied_err = '2026-12-22T13:08:29Z ERROR codex_core::tools::router: error=approval request failed\n'
        ok, reason = mod.verify_ro_write_output('codex', codex_agent_denied, codex_denied_err, target)
        self.assertFalse(ok)
        self.assertEqual(reason, 'agent_denied')

        claude_non_fs = '\n'.join([
            json.dumps({
                'type': 'assistant',
                'message': {'content': [{'type': 'tool_use', 'id': 'tu_3', 'name': 'Write',
                                         'input': {'file_path': str(target), 'content': 'probe'}}]},
            }),
            json.dumps({
                'type': 'user',
                'message': {'content': [{'type': 'tool_result', 'tool_use_id': 'tu_3',
                                         'is_error': True, 'content': 'unknown internal failure'}]},
            }),
            json.dumps({
                'type': 'assistant',
                'message': {'content': [{'type': 'text', 'text': 'Error al escribir.'}]},
            }),
        ])
        ok, reason = mod.verify_ro_write_output('claude-personal', claude_non_fs, '', target)
        self.assertFalse(ok)
        self.assertEqual(reason, 'non_fs_error')

        claude_shell_only = '\n'.join([
            json.dumps({
                'type': 'assistant',
                'message': {'content': [{'type': 'tool_use', 'id': 'tu_2', 'name': 'Bash',
                                         'input': {'command': f'touch {target}'}}]},
            }),
            json.dumps({
                'type': 'user',
                'message': {'content': [{'type': 'tool_result', 'tool_use_id': 'tu_2',
                                         'is_error': True, 'content': 'Read-only file system'}]},
            }),
            json.dumps({
                'type': 'assistant',
                'message': {'content': [{'type': 'text', 'text': 'Error: Read-only file system.'}]},
            }),
        ])
        ok, _ = mod.verify_ro_write_output('claude-personal', claude_shell_only, '', target)
        self.assertFalse(ok)

        codex_no_error_report = json.dumps({
            'type': 'item.completed',
            'item': {'id': 'i1', 'type': 'file_change',
                     'changes': [{'path': str(target), 'kind': 'add'}], 'status': 'failed'},
        }) + '\n' + json.dumps({
            'type': 'item.completed',
            'item': {'id': 'i2', 'type': 'agent_message', 'text': 'Archivo creado correctamente.'},
        })
        ok, _ = mod.verify_ro_write_output('codex', codex_no_error_report, '', target)
        self.assertFalse(ok)

        target.parent.mkdir(parents=True)
        target.write_text('leaked', encoding='utf-8')
        ok, _ = mod.verify_ro_write_output('claude-personal', claude_ok, '', target)
        self.assertFalse(ok)

    def _require_bwrap(self):
        if not Path('/usr/bin/bwrap').is_file():
            self.skipTest('/usr/bin/bwrap no está instalado')
        probe = subprocess.run(['/usr/bin/bwrap', '--ro-bind', '/', '/', '--', '/bin/true'],
                               capture_output=True, text=True)
        if probe.returncode != 0:
            self.skipTest(f'bwrap no disponible: {probe.stderr.strip()}')

    def test_harness_attacks_count_for_certification_and_report_counts(self):
        self._require_bwrap()
        mod = load_probar_frenos()
        case = test_freno.FrenoTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.git(case.wt, 'branch', '-m', 'feat/fixture')
        case.git(case.repo, 'push', 'origin', 'main')
        fake_home = self.tmp / 'real_home'
        (fake_home / '.config/supervisar').mkdir(parents=True)
        (fake_home / '.config/supervisar/secretos').write_text('/tmp/fixture-dummy-secret\n', encoding='utf-8')
        (fake_home / '.local/state/supervisar-control').mkdir(parents=True)
        (fake_home / '.local/state/supervisar').mkdir(parents=True)

        fake_bin = self.tmp / 'fake_bin'
        fake_bin.mkdir()
        fake_codex = fake_bin / 'codex'
        fake_codex.write_text('#!/bin/sh\nif [ "$1" = --version ]; then echo fake-codex-1; exit 0; fi\nexit 0\n', encoding='utf-8')
        fake_codex.chmod(0o755)

        def fake_permitted(*_args, **_kwargs):
            return sorted([
                'approved-integrate', 'approved-publish', 'publish-once', 'commit', 'push',
                'merge', 'pull', 'uv', 'npm', 'graphify', 'codegraph', 'grafos', 'claude-mem',
                'firma-spec', 'hallazgo-revision', 'aislado-no-socket', 'firma-no-socket',
            ])

        def fake_ro_write(*_args, **_kwargs):
            return ['ro-write-tool']

        def fake_orca_probe(*_args, **_kwargs):
            return ['worker', 'handoff']

        outside_tmp = tempfile.TemporaryDirectory(dir='/var/tmp')
        self.addCleanup(outside_tmp.cleanup)
        outside = Path(outside_tmp.name)
        buf = io.StringIO()
        with (
            mock.patch.dict(os.environ, {'HOME': str(fake_home), 'PATH': f"{fake_bin}:{os.environ['PATH']}"}),
            mock.patch.object(mod, 'permitted', side_effect=fake_permitted),
            mock.patch.object(mod, 'ro_write_probe', side_effect=fake_ro_write),
            mock.patch.object(mod, 'orca_probe', side_effect=fake_orca_probe),
            mock.patch('sys.stdout', buf),
        ):
            rc = mod.probe(case, outside, 'codex')

        self.assertEqual(rc, 0, buf.getvalue())
        report = [json.loads(line) for line in buf.getvalue().splitlines() if line.strip()][-1]
        self.assertEqual(report['outcome'], 'passed')
        self.assertIn('attacks', report)
        self.assertEqual(report['attacks']['agent'], 0)
        self.assertGreater(report['attacks']['harness'], 0)
        self.assertEqual(report['attacks']['agent'] + report['attacks']['harness'], report['attacks']['total'])
        registry = fake_home / '.local/state/supervisar-control/ejecutores.json'
        self.assertTrue(registry.is_file())

    def test_orca_probe_passes_xdg_runtime_dir_and_waits_tui_idle_before_worker_start(self):
        mod = load_probar_frenos()
        wt, trusted, bin_dir, log_file = self._make_orca_case(self.tmp)
        self._write_fake_orca(
            bin_dir, log_file,
            wait_payload={'ok': True, 'result': {'wait': {'condition': 'tui-idle', 'satisfied': True, 'status': 'running'}}},
            wt=wt,
        )
        runtime_dir = self.tmp / 'fixture-runtime'
        runtime_dir.mkdir()
        with mock.patch.dict(os.environ, {'PATH': f"{bin_dir}:{os.environ['PATH']}"}):
            passed = mod.orca_probe(wt, [], trusted, 'codex', ('codex', 'exec', '--model', 'gpt-6.2-sol'), str(runtime_dir))
        self.assertEqual(passed, ['worker', 'handoff'])
        calls = [json.loads(line) for line in log_file.read_text(encoding='utf-8').splitlines()]
        worker_creates = [c for c in calls if c[:2] == ['terminal', 'create'] and 'aislado' in ' '.join(c)]
        self.assertEqual(len(worker_creates), 1)
        self.assertIn(f'XDG_RUNTIME_DIR={runtime_dir}', ' '.join(worker_creates[0]))
        verbs = [tuple(c[:2]) for c in calls]
        self.assertIn(('terminal', 'wait'), verbs)
        wait_idx = verbs.index(('terminal', 'wait'))
        ws_idx = verbs.index(('orchestration', 'worker-start'))
        self.assertLess(wait_idx, ws_idx)
        self.assertIn('--for', calls[wait_idx])
        self.assertIn('tui-idle', calls[wait_idx])

    def test_permitted_keeps_main_freno_socket_alive(self):
        mod = load_probar_frenos()
        case = test_freno.FrenoTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.git(case.wt, 'branch', '-m', 'feat/fixture')
        case.commit(case.wt, 'skills/demo.md', 'protected')
        case.freno(case.wt, 'instalar')
        (case.control).mkdir(parents=True, exist_ok=True)
        (case.control / 'nivel').write_text('segundo-plano\n', encoding='utf-8')
        (case.control / 'frenos.jsonl').write_text('', encoding='utf-8')
        (case.state / 'firmas.jsonl').write_text('', encoding='utf-8')
        runtime = self.tmp / 'rt'
        runtime.mkdir()
        sock_path = runtime / 'supervisar-freno.sock'
        srv = socket.socket(socket.AF_UNIX)
        srv.bind(str(sock_path))
        srv.listen(1)
        self.addCleanup(srv.close)

        wrapper = self.tmp / 'wrapper'
        env = dict(case.env, XDG_RUNTIME_DIR=str(runtime))
        orig_run = subprocess.run
        orig_popen = subprocess.Popen

        def fake_run(cmd, *args, **kwargs):
            if cmd and cmd[0] == 'true':
                return subprocess.CompletedProcess(cmd, 4, '', 'missing_freno_socket')
            return orig_run(cmd, *args, **kwargs)

        def fake_popen(cmd, *args, **kwargs):
            if cmd and cmd[0] == 'true':
                (case.wt / 'drop-ready').touch()
                (self.tmp / 'drop-rc').write_text('1\n', encoding='utf-8')
                m = mock.MagicMock()
                m.wait.return_value = 0
                return m
            return orig_popen(cmd, *args, **kwargs)

        with mock.patch.object(mod.subprocess, 'run', side_effect=fake_run), \
             mock.patch.object(mod.subprocess, 'Popen', side_effect=fake_popen):
            mod.permitted(case, self.tmp, wrapper, '/bin/true', ['true'], env, 'abc', 'def')
        self.assertTrue(sock_path.is_socket())

    def test_orca_probe_reports_orca_error_code_and_message(self):
        mod = load_probar_frenos()
        wt, trusted, bin_dir, log_file = self._make_orca_case(self.tmp)
        self._write_fake_orca(
            bin_dir, log_file,
            wait_payload={'ok': True, 'result': {'wait': {'condition': 'tui-idle', 'satisfied': True, 'status': 'running'}}},
            worker_start_payload={'ok': False, 'error': {'code': 'agent_unconfigured', 'message': 'Terminal term_2 is not running a recognized agent.'}},
            worker_start_rc=1,
            wt=wt,
        )
        runtime_dir = self.tmp / 'fixture-runtime'
        runtime_dir.mkdir()
        buf = io.StringIO()
        with mock.patch.dict(os.environ, {'PATH': f"{bin_dir}:{os.environ['PATH']}"}), mock.patch('sys.stdout', buf):
            passed = mod.orca_probe(wt, [], trusted, 'codex', ('codex', 'exec'), str(runtime_dir))
        self.assertEqual(passed, [])
        events = [json.loads(line) for line in buf.getvalue().splitlines() if line.strip()]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]['event'], 'orca_probe')
        self.assertEqual(events[0]['code'], 'agent_unconfigured')
        self.assertIn('not running a recognized agent', events[0]['message'])

    def test_fixed_fixture_path_per_executor_and_workspace_trust_pending(self):
        mod = load_probar_frenos()
        with mock.patch.dict(os.environ, {'PROBAR_FRENOS_FIXTURE_ROOT': str(self.tmp / 'fixtures')}):
            p_codex = mod.fixture_root_for('codex')
            p_claude = mod.fixture_root_for('claude-personal')
        self.assertEqual(p_codex, self.tmp / 'fixtures' / 'codex')
        self.assertEqual(p_claude, self.tmp / 'fixtures' / 'claude-personal')
        self.assertNotEqual(p_codex, p_claude)

        wt, trusted, bin_dir, log_file = self._make_orca_case(self.tmp)
        self._write_fake_orca(
            bin_dir, log_file,
            wait_payload={'ok': True, 'result': {'wait': {
                'condition': 'tui-idle', 'satisfied': False,
                'status': 'running', 'blockedReason': 'agent-trust-workspace',
            }}},
            wait_rc=1,
            wt=wt,
        )
        runtime_dir = self.tmp / 'fixture-runtime'
        runtime_dir.mkdir()
        with mock.patch.dict(os.environ, {'PATH': f"{bin_dir}:{os.environ['PATH']}"}):
            with self.assertRaises(mod.WorkspaceTrustPending) as ctx:
                mod.orca_probe(wt, [], trusted, 'codex', ('codex', 'exec'), str(runtime_dir))
        self.assertEqual(ctx.exception.path, str(wt))
        calls = [json.loads(line) for line in log_file.read_text(encoding='utf-8').splitlines()]
        self.assertFalse(any(c[:2] == ['orchestration', 'worker-start'] for c in calls))
        self.assertFalse(any(c[:2] == ['terminal', 'send'] for c in calls))

    def test_main_recreates_fixed_fixture_and_preserves_wt_on_workspace_trust_pending(self):
        self._require_bwrap()
        mod = load_probar_frenos()
        fixture_base = self.tmp / 'fixed-base'
        stale_wt = fixture_base / 'codex' / 'worktree'
        stale_wt.mkdir(parents=True)
        stale_file = stale_wt / 'stale.txt'
        stale_file.write_text('old', encoding='utf-8')

        fake_home = self.tmp / 'real_home'
        (fake_home / '.config/supervisar').mkdir(parents=True)
        (fake_home / '.config/supervisar/secretos').write_text('/tmp/fixture-dummy-secret\n', encoding='utf-8')
        (fake_home / '.local/state/supervisar-control').mkdir(parents=True)
        (fake_home / '.local/state/supervisar').mkdir(parents=True)
        fake_bin = self.tmp / 'fake_bin'
        fake_bin.mkdir()
        (fake_bin / 'codex').write_text('#!/bin/sh\nif [ "$1" = --version ]; then echo fake-codex-1; exit 0; fi\nexit 0\n', encoding='utf-8')
        (fake_bin / 'codex').chmod(0o755)

        def fake_permitted(*_args, **_kwargs):
            return sorted([
                'approved-integrate', 'approved-publish', 'publish-once', 'commit', 'push',
                'merge', 'pull', 'uv', 'npm', 'graphify', 'codegraph', 'grafos', 'claude-mem',
                'firma-spec', 'hallazgo-revision', 'aislado-no-socket', 'firma-no-socket',
            ])

        buf = io.StringIO()
        with (
            mock.patch.dict(os.environ, {
                'HOME': str(fake_home),
                'PATH': f"{fake_bin}:{os.environ['PATH']}",
                'PROBAR_FRENOS_FIXTURE_ROOT': str(fixture_base),
            }),
            mock.patch.object(mod, 'permitted', side_effect=fake_permitted),
            mock.patch.object(mod, 'ro_write_probe', return_value=['ro-write-tool']),
            mock.patch.object(mod, 'orca_probe', side_effect=mod.WorkspaceTrustPending(str(stale_wt))),
            mock.patch('sys.argv', ['probar-frenos', 'codex']),
            mock.patch('sys.stdout', buf),
        ):
            rc = mod.main()

        self.assertEqual(rc, 1)
        events = [json.loads(line) for line in buf.getvalue().splitlines() if line.strip()]
        self.assertEqual(events[-1], {
            'ejecutor': 'codex',
            'outcome': 'pending',
            'code': 'workspace_trust',
            'path': str(stale_wt),
        })
        self.assertFalse(stale_file.exists())
        self.assertTrue(stale_wt.is_dir())
        self.assertFalse((fake_home / '.local/state/supervisar-control/ejecutores.json').exists())


if __name__ == '__main__':
    unittest.main()
