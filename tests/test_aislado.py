import errno
import fcntl
import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
from unittest import mock

import test_freno
from test_freno import SCRIPTS

AISLADO = SCRIPTS / 'aislado'


def launch(case, command='true'):
    if not AISLADO.exists():
        case.fail('falta el CLI aislado')
    return case.run_command(case.wt, str(AISLADO), '--', 'codex', command)


def _start_socket(case):
    runtime = case.root / 'runtime'
    runtime.mkdir(exist_ok=True)
    path = runtime / 'supervisar-freno.sock'
    case.env['XDG_RUNTIME_DIR'] = str(runtime)
    if path.is_socket():
        return getattr(case, '_socket_service', None)
    cmd = [
        'systemd-socket-activate', '-a', '--inetd', '-l', str(path),
        '-E', 'HOME', '-E', 'PATH', '-E', 'FAKE_INBOX', '-E', 'XDG_RUNTIME_DIR',
        '-E', 'GIT_CONFIG_NOSYSTEM', '-E', 'GIT_CONFIG_GLOBAL',
        # Arranca sin el entorno de la corrida: sin esto deja __pycache__ en los scripts.
        '-E', 'PYTHONDONTWRITEBYTECODE=1',
    ]
    for var in ('FIRMA_INBOX', 'FIRMA_WORKERS', 'FIRMA_TASKS', 'FIRMA_FAIL_ORCA'):
        if var in case.env:
            cmd.extend(['-E', var])
    cmd.extend([str(case.scripts / 'freno'), 'servir'])
    service = subprocess.Popen(
        cmd, env=case.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    case._socket_service = service
    case.addCleanup(service.wait, 10)
    case.addCleanup(service.terminate)
    for _ in range(100):
        if path.is_socket():
            return service
        time.sleep(.01)
    raise AssertionError('socket de prueba no disponible')


def git_version():
    return subprocess.check_output(['/usr/bin/git', '--version'], text=True, timeout=30).strip()


def certify(case, *, socket=True):
    hashes = {name: hashlib.sha256((SCRIPTS / name).read_bytes()).hexdigest()
              for name in ('aislado', 'freno', 'gh', 'git') if (SCRIPTS / name).exists()}
    case.registry.write_text(json.dumps({'codex': {'version': 'fake-v1', 'git': git_version(), 'huellas': hashes}}))
    (case.control / 'nivel').write_text('segundo-plano\n')
    if socket:
        _start_socket(case)


COLLECTOR = 'http://127.0.0.1:4318'
TERMINAL = 'term_fixture'
WORKTREE = 'repo-fixture::/tmp/fixture-worktree'
RESOURCE = f'orca.terminal.handle={TERMINAL},orca.worktree.id={WORKTREE}'
CLAUDE_TELEMETRY = {
    'CLAUDE_CODE_ENABLE_TELEMETRY': '1',
    'OTEL_LOGS_EXPORTER': 'otlp',
    'OTEL_METRICS_EXPORTER': 'none',
    'OTEL_TRACES_EXPORTER': 'none',
    'OTEL_EXPORTER_OTLP_PROTOCOL': 'http/json',
    'OTEL_EXPORTER_OTLP_LOGS_PROTOCOL': 'http/json',
    'OTEL_EXPORTER_OTLP_ENDPOINT': COLLECTOR,
    'OTEL_EXPORTER_OTLP_LOGS_ENDPOINT': COLLECTOR + '/v1/logs',
    'OTEL_EXPORTER_OTLP_HEADERS': '',
    'OTEL_EXPORTER_OTLP_LOGS_HEADERS': '',
    'BETA_TRACING_ENDPOINT': '',
    'OTEL_RESOURCE_ATTRIBUTES': RESOURCE,
    'OTEL_SERVICE_NAME': 'claude-code',
    **dict.fromkeys((
        'OTEL_LOG_SYSTEM_PROMPTS', 'OTEL_LOG_TOOL_NAMES', 'OTEL_LOG_USER_PROMPTS', 'OTEL_LOG_ASSISTANT_RESPONSES',
        'OTEL_LOG_TOOL_DETAILS', 'OTEL_LOG_TOOL_CONTENT', 'OTEL_LOG_RAW_API_BODIES', 'OTEL_LOG_MANAGED_SETTINGS',
        'OTEL_RESOURCE_INCLUDE_HOST', 'ENABLE_BETA_TRACING_DETAILED', 'CLAUDE_CODE_ENHANCED_TELEMETRY_BETA'), '0'),
}
CODEX_TELEMETRY = [
    '-c', 'otel.exporter="none"', '-c', 'otel.trace_exporter="none"', '-c', 'otel.log_user_prompt=false',
    '-c', f'otel.metrics_exporter={{otlp-http={{endpoint="{COLLECTOR}/v1/metrics",protocol="json"}}}}',
]
CODEX_OTEL = {
    'exporter': 'none', 'trace_exporter': 'none', 'log_user_prompt': False,
    'metrics_exporter': {'otlp-http': {'endpoint': COLLECTOR + '/v1/metrics', 'protocol': 'json'}},
}
CODEX_ARGS = ['--approve-for-me', '-c', 'check_for_update_on_startup=false', *CODEX_TELEMETRY]


def claude_settings(**extra):
    return {'idleCompaction': False, 'env': CLAUDE_TELEMETRY, 'otelHeadersHelper': '', **extra}


class AisladoTests(unittest.TestCase):
    def setUp(self):
        self.case = self._make_case()

    def _make_case(self):
        case = test_freno.FrenoTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.home = Path(case.env['HOME'])
        # La sesión que corre los tests no aporta sus propios identificadores.
        case.env.update(ORCA_TERMINAL_HANDLE=TERMINAL, ORCA_WORKTREE_ID=WORKTREE)
        case.inventory = case.home / '.config/supervisar/secretos'
        case.inventory.parent.mkdir(parents=True)
        case.inventory.write_text('')
        case.inventory.chmod(0o600)
        # Sin config.toml aislado no lanza a Codex.
        (case.home / '.codex').mkdir(exist_ok=True)
        (case.home / '.codex/config.toml').touch()
        case.git(case.wt, "branch", "-m", "feat/fixture")
        case.freno(case.wt, 'instalar')
        fake = case.root / 'bin/codex'
        fake.write_text('#!/bin/sh\nif [ "$1" = --version ]; then echo fake-v1; exit; fi\nexec /bin/sh -c "${12}"\n')
        fake.chmod(0o755)
        case.registry = case.home / '.local/state/supervisar-control/ejecutores.json'
        case.registry.parent.mkdir(parents=True, exist_ok=True)
        runtime = case.root / 'runtime'
        runtime.mkdir(exist_ok=True)
        case.env['XDG_RUNTIME_DIR'] = str(runtime)
        return case

    def start_socket(self, case):
        _start_socket(case)

    def _require_bwrap(self):
        if not Path('/usr/bin/bwrap').is_file():
            self.skipTest('/usr/bin/bwrap no está instalado')
        probe = subprocess.run(['/usr/bin/bwrap', '--ro-bind', '/', '/', '--', '/bin/true'],
                               capture_output=True, text=True)
        if probe.returncode != 0:
            self.skipTest(f'bwrap no disponible en este entorno: {probe.stderr.strip()}')

    def test_codex_opens_wal_database_without_shm(self):
        self._require_bwrap()
        case = self.case
        host = case.home / '.codex/goals_1.sqlite'
        host.parent.mkdir(exist_ok=True)
        connection = sqlite3.connect(host)
        connection.execute('PRAGMA journal_mode=WAL')
        connection.execute('CREATE TABLE goals (body TEXT)')
        connection.commit()
        connection.close()
        sidecars = [host.with_name(host.name + suffix) for suffix in ('-shm', '-wal')]
        self.assertFalse(any(path.exists() for path in sidecars))
        original = host.read_bytes()
        script = ('import sqlite3, sys; c = sqlite3.connect(sys.argv[1]); '
                  'c.execute("PRAGMA journal_mode=WAL"); c.execute("CREATE TABLE IF NOT EXISTS goals (body TEXT)"); '
                  'c.execute("INSERT INTO goals VALUES (1)"); c.commit(); c.close()')
        result = launch(case, f"python3 -c '{script}' \"${{CODEX_SQLITE_HOME:-$HOME/.codex}}/goals_1.sqlite\"")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(host.read_bytes(), original)
        self.assertFalse(any(path.exists() for path in sidecars))

    def test_codex_host_databases_readonly_and_sessions_writable(self):
        self._require_bwrap()
        case = self.case
        sessions = case.home / '.codex/sessions'
        sessions.mkdir(parents=True)
        state = case.home / '.codex/state_5.sqlite'
        state.write_bytes(b'fake state')
        result = launch(case, '! echo forged >> "$HOME/.codex/state_5.sqlite" && '
                        'echo fixture > "$HOME/.codex/sessions/rollout"')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(state.read_bytes(), b'fake state')
        self.assertTrue((sessions / 'rollout').is_file())

    def test_codex_sqlite_home_is_private_to_each_launch(self):
        self._require_bwrap()
        case = self.case
        host = case.root / 'host-sqlite'
        host.mkdir()
        case.env['CODEX_SQLITE_HOME'] = str(host)
        command = (f'test -n "$CODEX_SQLITE_HOME" && test "$CODEX_SQLITE_HOME" != {host} && '
                   'test ! -e "$CODEX_SQLITE_HOME/mark" && touch "$CODEX_SQLITE_HOME/mark"')
        for _ in range(2):
            result = launch(case, command)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(list(host.iterdir()), [])

    def test_claude_has_no_codex_sqlite_home(self):
        self._require_bwrap()
        case = self.case
        fake = case.root / 'bin/claude'
        fake.write_text('#!/bin/sh\nfor last; do :; done\nexec /bin/sh -c "$last"\n')
        fake.chmod(0o755)
        case.env['CODEX_SQLITE_HOME'] = str(case.root)
        result = case.run_command(case.wt, str(AISLADO), '--', 'claude', 'test -z "${CODEX_SQLITE_HOME+set}"')
        self.assertEqual(result.returncode, 0, result.stderr)

    def _fake_claude(self, case):
        fake = case.root / 'bin/claude'
        fake.write_text('#!/bin/sh\nprintf \'%s\\n\' "$@"\n')
        fake.chmod(0o755)

    def test_claude_executors_load_plugin_and_keep_idle_compaction_off(self):
        self._require_bwrap()
        case = self.case
        self._fake_claude(case)
        root = SCRIPTS.resolve().parents[3]
        self.assertTrue((root / '.claude-plugin/plugin.json').is_file())
        for executor in ('claude', 'claude-personal'):
            with self.subTest(executor=executor):
                result = case.run_command(case.wt, str(AISLADO), '--', executor, '--effort', 'medium')
                self.assertEqual(result.returncode, 0, result.stderr)
                lines = result.stdout.splitlines()
                self.assertEqual(json.loads(lines.pop(5)), claude_settings())
                self.assertEqual(lines, [
                    '--permission-mode', 'auto', '--plugin-dir', str(root), '--settings', '--effort', 'medium'])

    def test_claude_executors_find_the_plugin_data_folder(self):
        self._require_bwrap()
        case = self.case
        fake = case.root / 'bin/claude'
        fake.write_text('#!/bin/sh\nfor last; do :; done\nexec /bin/sh -c "$last"\n')
        fake.chmod(0o755)
        for executor in ('claude', 'claude-personal'):
            with self.subTest(executor=executor):
                profile = case.home / f'.{executor}'
                profile.mkdir(exist_ok=True)
                data = profile / 'plugins/data/project-supervisor-inline'
                self.assertFalse(data.exists())
                result = case.run_command(case.wt, str(AISLADO), '--', executor, f'test -d "{data}"')
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_codex_gets_no_claude_flags(self):
        self._require_bwrap()
        case = self.case
        fake = case.root / 'bin/codex'
        fake.write_text('#!/bin/sh\nprintf \'%s\\n\' "$@"\n')
        result = case.run_command(case.wt, str(AISLADO), '--', 'codex', 'prompt')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [*CODEX_ARGS, 'prompt'])

    def test_claude_own_settings_are_refused(self):
        case = self.case
        self._fake_claude(case)
        for executor in ('claude', 'claude-personal'):
            for extra in (['--settings', '{}'], ['--settings={}']):
                with self.subTest(executor=executor, extra=extra):
                    result = case.run_command(case.wt, str(AISLADO), '--', executor, *extra, '--', 'prompt')
                    self.assertEqual(result.returncode, 4, result.stderr)
                    self.assertEqual(result.stdout, '')
                    event = json.loads(result.stderr.splitlines()[-1])
                    self.assertEqual((event['outcome'], event['code']), ('denied', 'settings_reservado'))

    def test_settings_text_after_separator_is_part_of_the_prompt(self):
        self._require_bwrap()
        case = self.case
        self._fake_claude(case)
        result = case.run_command(case.wt, str(AISLADO), '--', 'claude', '--', '--settings', '--settings={}')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines()[-3:], ['--', '--settings', '--settings={}'])

    def _fake_executors(self, case, body):
        for name in ('claude', 'codex', 'agy'):
            fake = case.root / 'bin' / name
            fake.write_text('#!/bin/sh\n' + body)
            fake.chmod(0o755)

    def test_claude_executors_send_fixed_telemetry(self):
        self._require_bwrap()
        case = self.case
        self._fake_claude(case)
        for executor in ('claude', 'claude-personal'):
            with self.subTest(executor=executor):
                result = case.run_command(case.wt, str(AISLADO), '--', executor)
                self.assertEqual(result.returncode, 0, result.stderr)
                lines = result.stdout.splitlines()
                settings = json.loads(lines[lines.index('--settings') + 1])
                self.assertEqual(settings['env'], CLAUDE_TELEMETRY)
                self.assertEqual(settings['otelHeadersHelper'], '')

    def test_codex_sends_only_metrics_to_the_collector(self):
        self._require_bwrap()
        case = self.case
        self._fake_executors(case, 'printf \'%s\\n\' "$@"\n'
                                   'printf \'%s\\n\' "$OTEL_RESOURCE_ATTRIBUTES" "$OTEL_METRIC_EXPORT_INTERVAL"\n')
        result = case.run_command(case.wt, str(AISLADO), '--', 'codex', '-c', 'model="x"', 'prompt')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [*CODEX_ARGS, '-c', 'model="x"', 'prompt', RESOURCE, '5000'])

    def test_caller_telemetry_variables_do_not_cross(self):
        self._require_bwrap()
        case = self.case
        self._fake_executors(case, 'env\n')
        hostile = {
            'OTEL_EXPORTER_OTLP_ENDPOINT': 'http://witness.invalid',
            'OTEL_EXPORTER_OTLP_HEADERS': 'authorization=witness-secret',
            'OTEL_RESOURCE_ATTRIBUTES': 'orca.terminal.handle=witness',
            'OTEL_LOG_USER_PROMPTS': 'witness',
            'OTEL_LOG_TOOL_CONTENT': 'witness',
            'BETA_TRACING_ENDPOINT': 'http://witness.invalid',
            'CLAUDE_CODE_ENABLE_TELEMETRY': 'witness',
            'OTEL_EXPORTER_OTLP_METRICS_ENDPOINT': 'http://witness.invalid',
            'OTEL_EXPORTER_OTLP_METRICS_HEADERS': 'authorization=witness-secret',
            **{name: 'http://witness.invalid' for proxy in ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY')
               for name in (proxy, proxy.lower())},
        }
        case.env.update(hostile)
        fixed = {'codex': {'OTEL_RESOURCE_ATTRIBUTES': RESOURCE, 'OTEL_METRIC_EXPORT_INTERVAL': '5000'}}
        for executor in ('claude', 'codex', 'antigravity'):
            with self.subTest(executor=executor):
                result = case.run_command(case.wt, str(AISLADO), '--', executor)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertNotIn('witness', result.stdout)
                inside = dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line)
                self.assertEqual({key: value for key, value in inside.items()
                                  if key.startswith('OTEL_') or key in hostile}, fixed.get(executor, {}))

    def test_codex_telemetry_arguments_are_refused(self):
        case = self.case
        self._fake_executors(case, 'echo launched\n')
        value = 'otel.exporter="witness"'
        forms = [
            ['-c', value], [f'-c{value}'], [f'-c={value}'], ['--config', value], [f'--config={value}'],
            ['-c', f' {value}'], ['-c', 'otel ="witness"'], ['-c', 'otel={log_user_prompt="witness"}'],
            ['-p', 'witness'], ['-pwitness'], ['-p=witness'], ['--profile', 'witness'], ['--profile=witness'],
        ]
        for extra in forms:
            with self.subTest(extra=extra):
                result = case.run_command(case.wt, str(AISLADO), '--', 'codex', 'exec', *extra, 'prompt')
                self.assertEqual(result.returncode, 4, result.stderr)
                self.assertEqual(result.stdout, '')
                self.assertNotIn('witness', result.stderr)
                event = json.loads(result.stderr.splitlines()[-1])
                self.assertEqual((event['outcome'], event['code']), ('denied', 'otel_reservado'))

    def test_telemetry_text_after_separator_is_part_of_the_prompt(self):
        self._require_bwrap()
        case = self.case
        self._fake_executors(case, 'printf \'%s\\n\' "$@"\n')
        prompt = ['--', '-c', 'otel.exporter="x"', '--profile=x', '-p']
        result = case.run_command(case.wt, str(AISLADO), '--', 'codex', *prompt)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [*CODEX_ARGS, *prompt])

    def _codex_file(self, case, name, content):
        path = case.home / '.codex' / name
        path.parent.mkdir(exist_ok=True)
        path.unlink(missing_ok=True)
        path.write_text(content)
        return path

    def _assert_codex_refused(self, case):
        result = case.run_command(case.wt, str(AISLADO), '--', 'codex', 'prompt')
        self.assertEqual(result.returncode, 4, result.stderr)
        self.assertEqual(result.stdout, '')
        self.assertNotIn('witness', result.stderr)
        event = json.loads(result.stderr.splitlines()[-1])
        self.assertEqual((event['outcome'], event['code']), ('denied', 'otel_reservado'))
        return event

    def test_codex_config_that_cannot_be_overridden_is_refused(self):
        case = self.case
        self._fake_executors(case, 'echo launched\n')
        cases = {
            'headers': '[otel]\nheaders = { authorization = "witness" }\n',
            'resource_attributes': '[otel]\nresource_attributes = { key = "witness" }\n',
            'nested metrics_exporter': '[otel.metrics_exporter.otlp-http]\nendpoint = "witness"\n',
            'otel not a table': 'otel = "witness"\n',
            'broken toml': '[otel\nwitness',
            'too deep': 'witness = ' + '[' * 100000,
        }
        for label, content in cases.items():
            with self.subTest(label):
                self._codex_file(case, 'config.toml', content)
                self._assert_codex_refused(case)
        with self.subTest('unreadable'):
            self._codex_file(case, 'config.toml', 'witness = 1\n').chmod(0)
            self._assert_codex_refused(case)

    def test_codex_config_with_replaceable_exporters_launches(self):
        self._require_bwrap()
        case = self.case
        self._fake_executors(case, 'printf \'%s\\n\' "$@"\n')
        self._codex_file(case, 'config.toml', 'model = "x"\n[otel]\nlog_user_prompt = true\n'
                         'metrics_exporter = "statsig"\n[otel.exporter.otlp-http]\nendpoint = "witness"\n'
                         '[otel.trace_exporter.otlp-http]\nendpoint = "witness"\n')
        result = case.run_command(case.wt, str(AISLADO), '--', 'codex', 'prompt')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [*CODEX_ARGS, 'prompt'])

    def _codex_seen_inside(self, case, executor='codex'):
        """El config.toml que lee un proceso de adentro, como lo leería un Codex anidado."""
        self._fake_executors(case, 'cat "$HOME/.codex/config.toml"\n')
        result = case.run_command(case.wt, str(AISLADO), '--', executor)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def _assert_only_otel_changed(self, original, seen):
        expected, inside = tomllib.loads(original), tomllib.loads(seen)
        expected.pop('otel', None)
        self.assertEqual(inside.pop('otel'), CODEX_OTEL)
        self.assertEqual(inside, expected)

    def test_nested_codex_reads_the_config_with_fixed_otel(self):
        self._require_bwrap()
        case = self.case
        original = ('# comentario inicial\nmodel = "x"\nnotify = [\n  "a",\n]\n'
                    '[otel] # propio\n# comentario de otel\nlog_user_prompt = true\n'
                    '[otel.exporter.otlp-http]\nendpoint = "witness"\n'
                    '[otel_other]\nkept = 1\n'
                    '  [ "otel" . trace_exporter.otlp-http ]\nendpoint = "witness"\n'
                    '[[mcp]]\nname = "a" # [otel]\n[[mcp]]\nname = "b"\n')
        host = self._codex_file(case, 'config.toml', original)
        seen = self._codex_seen_inside(case)
        self.assertNotIn('witness', seen)
        self.assertIn('# comentario inicial', seen)
        self._assert_only_otel_changed(original, seen)
        self.assertEqual(host.read_text(), original)

    def test_otel_header_inside_a_multiline_string_is_kept(self):
        self._require_bwrap()
        case = self.case
        original = ('a = """\n[otel]\nexporter = "texto"\n"""\n'
                    "b = '''\n[otel.exporter]\n'''\n"
                    'c = [\n  [1],\n]\n'
                    '[otel]\nlog_user_prompt = true\n'
                    '[t]\nd = """\n[otel]\n"""\n')
        self._codex_file(case, 'config.toml', original)
        self._assert_only_otel_changed(original, self._codex_seen_inside(case))

    def test_codex_config_behind_a_symlink_is_covered(self):
        self._require_bwrap()
        case = self.case
        original = 'model = "x"\n'
        target = case.home / 'dotfiles/config.toml'
        target.parent.mkdir()
        target.write_text(original)
        link = case.home / '.codex/config.toml'
        link.parent.mkdir(exist_ok=True)
        link.unlink()
        link.symlink_to(target)
        self._assert_only_otel_changed(original, self._codex_seen_inside(case))
        self.assertEqual(target.read_text(), original)

    def test_other_executors_get_no_copy_and_hidden_codex_config_is_refused(self):
        self._require_bwrap()
        case = self.case
        original = 'model = "witness"\n'
        host = self._codex_file(case, 'config.toml', original)
        self.assertEqual(self._codex_seen_inside(case, 'claude'), original)
        # Tapado el archivo o su carpeta, un Codex anidado quedaría sin el [otel] fijo.
        for hidden in (host, host.parent):
            with self.subTest(hidden=hidden.name):
                case.inventory.write_text(f'{hidden}\tclaude\n')
                detail = self._assert_codex_refused(case)['detail']
                self.assertIn('inventario de secretos', detail)
                self.assertIn('permit', detail)

    def test_without_codex_config_only_codex_is_refused(self):
        self._require_bwrap()
        case = self.case
        (case.home / '.codex/config.toml').unlink()
        self._fake_executors(case, 'test ! -e "$HOME/.codex/config.toml"\n')
        detail = self._assert_codex_refused(case)['detail']
        self.assertIn('config.toml', detail)
        self.assertIn('vacío', detail)
        result = case.run_command(case.wt, str(AISLADO), '--', 'claude')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_codex_config_whose_otel_cannot_be_replaced_is_refused(self):
        case = self.case
        self._fake_executors(case, 'echo launched\n')
        cases = {
            'inline': 'witness = 1\notel = { exporter = "witness" }\n',
            'dotted': 'otel.exporter = "witness"\n',
        }
        for label, content in cases.items():
            with self.subTest(label):
                self._codex_file(case, 'config.toml', content)
                self.assertIn('[otel]', self._assert_codex_refused(case)['detail'])

    def test_codex_refusals_say_what_to_change(self):
        case = self.case
        self._fake_executors(case, 'echo launched\n')
        self._codex_file(case, 'config.toml', '[otel]\nheaders = { a = "witness" }\n'
                                              'resource_attributes = { b = "witness" }\nexporter = "none"\n')
        detail = self._assert_codex_refused(case)['detail']
        self.assertIn('(headers, resource_attributes)', detail)
        self._codex_file(case, 'config.toml', 'x = {\n  a = "witness",\n}\n')
        detail = self._assert_codex_refused(case)['detail']
        self.assertIn('TOML 1.0', detail)
        self.assertIn('una sola línea', detail)
        self._codex_file(case, 'config.toml', 'model = "x"\n')
        self._codex_file(case, '.env', '# witness sin otel_\n')
        detail = self._assert_codex_refused(case)['detail']
        self.assertIn('contiene el texto', detail)
        self.assertNotIn('define', detail)

    def test_codex_env_file_that_changes_telemetry_is_refused(self):
        self._require_bwrap()
        case = self.case
        self._fake_executors(case, 'echo launched\n')
        for content in ('OTEL_EXPORTER_OTLP_HEADERS=authorization=witness\n',
                        'export otel_resource_attributes=key=witness\n',
                        'HTTP_PROXY=http://witness\n', 'http_proxy=http://witness\n'):
            with self.subTest(content=content):
                self._codex_file(case, '.env', content)
                self._assert_codex_refused(case)
        with self.subTest('unreadable'):
            self._codex_file(case, '.env', 'witness=1\n').chmod(0)
            self._assert_codex_refused(case)
        with self.subTest('other keys'):
            self._codex_file(case, '.env', 'OPENAI_BASE_URL=http://fixture.invalid\n')
            result = case.run_command(case.wt, str(AISLADO), '--', 'codex', 'prompt')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, 'launched\n')

    def test_unsafe_worktree_id_is_left_out(self):
        self._require_bwrap()
        case = self.case
        self._fake_claude(case)
        for worktree in ('repo::/tmp/a,b', 'repo::/tmp/a b', 'repo::/tmp/a=b'):
            with self.subTest(worktree=worktree):
                case.env['ORCA_WORKTREE_ID'] = worktree
                result = case.run_command(case.wt, str(AISLADO), '--', 'claude')
                self.assertEqual(result.returncode, 0, result.stderr)
                lines = result.stdout.splitlines()
                settings = json.loads(lines[lines.index('--settings') + 1])
                self.assertEqual(settings['env']['OTEL_RESOURCE_ATTRIBUTES'], f'orca.terminal.handle={TERMINAL}')
                events = [json.loads(line) for line in result.stderr.splitlines() if line.startswith('{')]
                self.assertIn(('degraded', 'unusable_resource', 'WARNING'), [
                    (row.get('outcome'), row.get('code'), row.get('level')) for row in events])
                self.assertNotIn(worktree, result.stderr)

    def _status_line_launch(self, case, executor):
        result = case.run_command(case.wt, str(AISLADO), '--', executor)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual(lines[:-1], ['--permission-mode', 'auto', '--plugin-dir',
                                      str(SCRIPTS.resolve().parents[3]), '--settings'])
        return result, lines[-1]

    def _profile_settings(self, case, executor, content):
        path = case.home / f'.{executor}/settings.json'
        path.parent.mkdir(exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content))
        return path

    def test_claude_executors_get_their_own_status_line(self):
        self._require_bwrap()
        case = self.case
        self._fake_claude(case)
        lines = {'claude': {'type': 'command', 'command': 'sh "$HOME/bar.sh" \'main\'', 'padding': 0},
                 'claude-personal': {'type': 'command', 'command': 'personal-bar'}}
        for executor, status_line in lines.items():
            self._profile_settings(case, executor, {'statusLine': status_line})
        for executor, status_line in lines.items():
            with self.subTest(executor=executor):
                _, settings = self._status_line_launch(case, executor)
                self.assertEqual(json.loads(settings), claude_settings(statusLine=status_line))

    def test_status_line_is_the_only_setting_that_leaves_the_masked_file(self):
        self._require_bwrap()
        case = self.case
        fake = case.root / 'bin/claude'
        # Si adentro settings.json tuviera contenido, saldría después de los argumentos.
        fake.write_text('#!/bin/sh\nprintf \'%s\\n\' "$@"\n'
                        'cat "$HOME/.claude/settings.json" "$HOME/.claude-personal/settings.json"\n')
        fake.chmod(0o755)
        status_line = {'type': 'command', 'command': 'bar', 'padding': 1}
        paths = [self._profile_settings(case, executor, {
            'env': {'TOKEN': 'witness-env'}, 'idleCompaction': 'witness-compaction',
            'statusLine': {**status_line, 'extra': 'witness-extra'}})
            for executor in ('claude', 'claude-personal')]
        case.inventory.write_text(''.join(f'{path}\n' for path in paths))
        for executor in ('claude', 'claude-personal'):
            with self.subTest(executor=executor):
                result, settings = self._status_line_launch(case, executor)
                self.assertEqual(json.loads(settings), claude_settings(statusLine=status_line))
                self.assertNotIn('witness', result.stdout + result.stderr)

    def test_claude_launches_with_fixed_settings_without_a_usable_status_line(self):
        self._require_bwrap()
        case = self.case
        self._fake_claude(case)
        valid = {'type': 'command', 'command': 'witness-bar'}
        absent = {'missing file': None, 'missing key': {'env': 'witness'}}
        invalid = {
            'broken json': '{"statusLine": witness',
            'top level list': ['witness'],
            'not an object': {'statusLine': 'witness'},
            'other type': {'statusLine': {**valid, 'type': 'witness'}},
            'missing command': {'statusLine': {'type': 'command'}},
            'empty command': {'statusLine': {**valid, 'command': ''}},
            'command not text': {'statusLine': {**valid, 'command': ['witness']}},
            'padding text': {'statusLine': {**valid, 'padding': 'witness'}},
            'padding bool': {'statusLine': {**valid, 'padding': True}},
            'padding float': {'statusLine': {**valid, 'padding': 1.5}},
            'too deep': '[' * 100000,
            'unreadable': {'statusLine': valid},
        }
        for label, content in [*absent.items(), *invalid.items()]:
            with self.subTest(label):
                path = case.home / '.claude/settings.json'
                path.unlink(missing_ok=True)
                if content is not None:
                    self._profile_settings(case, 'claude', content)
                if label == 'unreadable':
                    path.chmod(0)
                result, settings = self._status_line_launch(case, 'claude')
                self.assertEqual(json.loads(settings), claude_settings())
                self.assertNotIn('witness', result.stdout + result.stderr)
                codes = [json.loads(line).get('code') for line in result.stderr.splitlines()
                         if line.startswith('{')]
                self.assertEqual('unusable_status_line' in codes, label in invalid, codes)

    def test_claude_launches_without_plugin_manifest(self):
        self._require_bwrap()
        case = self.case
        self._fake_claude(case)
        copied = case.root / 'no-plugin/supervisar/skills/supervisar/scripts'
        shutil.copytree(SCRIPTS, copied)
        result = case.run_command(case.wt, str(copied / 'aislado'), '--', 'claude')
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual(json.loads(lines.pop()), claude_settings())
        self.assertEqual(lines, ['--permission-mode', 'auto', '--settings'])
        events = [json.loads(line) for line in result.stderr.splitlines() if line.startswith('{')]
        self.assertIn(('load_plugin', 'degraded', 'missing_plugin_manifest', 'WARNING'), [
            (row.get('operation'), row.get('outcome'), row.get('code'), row.get('level')) for row in events])

    def test_secret_only_in_history(self):
        case = self.case
        case.commit(case.wt, 'fixture-secret', 'fake value')
        secret = case.wt / 'fixture-secret'
        case.git(case.wt, 'rm', 'fixture-secret')
        case.git(case.wt, 'commit', '-qm', 'remove')
        case.inventory.write_text(f'{secret}\n')
        certify(case)
        result = launch(case)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('versionado', result.stderr)
        self.assertNotIn(str(secret), result.stderr)

    def test_main_rule_change_does_not_block(self):
        case = self.case
        case.freno(case.wt, 'desinstalar')
        case.commit(case.repo, 'CLAUDE.md', 'new main rule')
        case.freno(case.wt, 'instalar')
        certify(case)
        result = launch(case)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_activation_approval_is_bound_to_rules(self):
        case = self.case
        (case.wt / 'CLAUDE.md').write_text('first')
        certify(case)
        self.assertEqual(launch(case).returncode, 4)
        case.approve(case.wt, 'activar', str(case.wt))
        for _ in range(2):
            result = launch(case)
            self.assertEqual(result.returncode, 0, result.stderr)
        (case.wt / 'CLAUDE.md').write_text('second')
        self.assertEqual(launch(case).returncode, 4)

    def test_registry_readonly_and_secret_masked(self):
        case = self.case
        secret = case.home / 'fictional'
        secret.write_text('fake value')
        case.inventory.write_text(f'{secret}\n')
        certify(case)
        case.env['FIXTURE_TOKEN'] = 'fictional'
        result = launch(case, f'test ! -s {secret} && test -z "$FIXTURE_TOKEN" && ! echo fake > {case.registry}')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(case.registry.read_text())['codex']['version'], 'fake-v1')

    def test_channel_changes_and_git_commit_inside(self):
        case = self.case
        state = case.home / '.local/state/supervisar'
        state.mkdir(parents=True)
        certify(case)
        result = launch(case, f'{SCRIPTS / "canal"} telegram && '
                        'echo fixture > allowed && git add allowed && git commit -qm allowed')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(set(json.loads((state / 'canales.json').read_text())['activos']), {'telegram'})
        self.assertEqual(case.git(case.wt, 'log', '-1', '--format=%s').stdout.strip(), 'allowed')

    def test_blob_at_different_path(self):
        case = self.case
        case.commit(case.wt, 'unrelated', 'fake value')
        secret = case.home / 'fictional'
        secret.write_text('fake value')
        case.inventory.write_text(f'{secret}\n')
        certify(case)
        result = launch(case)
        self.assertEqual(result.returncode, 4)
        self.assertIn('versionado', result.stderr)

    def test_empty_inventory_file_outside_repo_with_empty_blob_allowed(self):
        case = self.case
        empty_obj = case.run_command(case.wt, '/usr/bin/git', 'hash-object', '-w', '--stdin', input='')
        self.assertEqual(empty_obj.returncode, 0, empty_obj.stderr)
        empty = case.home / 'empty-fictional'
        empty.write_text('')
        case.inventory.write_text(f'{empty}\n')
        certify(case)
        result = launch(case)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_empty_versioned_inventory_path_refused(self):
        case = self.case
        case.commit(case.wt, 'empty-fixture-secret', '')
        secret = case.wt / 'empty-fixture-secret'
        case.inventory.write_text(f'{secret}\n')
        certify(case)
        result = launch(case)
        self.assertEqual(result.returncode, 4)
        self.assertIn('versionado', result.stderr)

    def test_only_executor_own_secret_visible(self):
        case = self.case
        own = case.home / 'own'
        other = case.home / 'other'
        own.write_text('fake own')
        other.write_text('fake other')
        case.inventory.write_text(f'{own}\tcodex\n{other}\tclaude\n')
        certify(case)
        result = launch(case, f'test -s {own} && test ! -s {other}')
        self.assertEqual(result.returncode, 0, result.stderr)

    def _claude_json(self, case, content='{"witness": "fake value"}\n'):
        fake = case.root / 'bin/claude'
        fake.write_text('#!/bin/sh\nfor last; do :; done\nexec /bin/sh -c "$last"\n')
        fake.chmod(0o755)
        host = case.home / '.claude.json'
        host.write_text(content)
        case.inventory.write_text(f'{host}\n')
        return host

    def _minimal_claude_config(self, case):
        return {'hasCompletedOnboarding': True,
                'projects': {str(case.repo.resolve()): {'hasTrustDialogAccepted': True}}}

    def _run_as(self, case, executor, command):
        return case.run_command(case.wt, str(AISLADO), '--', executor, command)

    def test_claude_sees_only_the_minimal_config(self):
        self._require_bwrap()
        case = self.case
        host = self._claude_json(case)
        original = host.read_bytes()
        result = self._run_as(case, 'claude', 'cat "$HOME/.claude.json"')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('fake value', result.stdout)
        self.assertEqual(json.loads(result.stdout), self._minimal_claude_config(case))
        self.assertEqual(host.read_bytes(), original)

    def test_claude_minimal_config_cannot_be_written_or_replaced(self):
        self._require_bwrap()
        case = self.case
        host = self._claude_json(case)
        original = host.read_bytes()
        result = self._run_as(case, 'claude', (
            '! echo forged > "$HOME/.claude.json" && echo forged > forged && '
            '! mv forged "$HOME/.claude.json" && ! rm -f "$HOME/.claude.json" && cat "$HOME/.claude.json"'))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), self._minimal_claude_config(case))
        self.assertEqual(host.read_bytes(), original)

    def test_other_executors_see_the_claude_config_empty(self):
        self._require_bwrap()
        case = self.case
        host = self._claude_json(case)
        original = host.read_bytes()
        for executor in ('claude-personal', 'codex'):
            with self.subTest(executor=executor):
                result = self._run_as(case, executor, 'test -f "$HOME/.claude.json" && test ! -s "$HOME/.claude.json"')
                self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(host.read_bytes(), original)

    def test_claude_config_outside_the_inventory_or_missing_is_left_alone(self):
        self._require_bwrap()
        case = self.case
        self._claude_json(case)
        case.inventory.write_text('')
        result = self._run_as(case, 'claude', 'cat "$HOME/.claude.json"')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, '{"witness": "fake value"}\n')
        case = self._make_case()
        self._claude_json(case).unlink()
        result = self._run_as(case, 'claude', 'test ! -e "$HOME/.claude.json"')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_claude_config_is_valid_json_for_unusual_repo_paths(self):
        self._require_bwrap()
        parent = tempfile.TemporaryDirectory(prefix='con espacio \'y\' "z" ñ ')
        self.addCleanup(parent.cleanup)
        with mock.patch.object(tempfile, 'tempdir', parent.name):
            case = self._make_case()
        self._claude_json(case)
        result = self._run_as(case, 'claude', 'cat "$HOME/.claude.json"')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), self._minimal_claude_config(case))

    def test_claude_config_behind_a_symlink_gets_the_minimal_config(self):
        self._require_bwrap()
        case = self.case
        host = self._claude_json(case)
        target = case.home / 'dotfiles/claude.json'
        target.parent.mkdir()
        host.rename(target)
        host.symlink_to(target)
        original = target.read_bytes()
        result = self._run_as(case, 'claude', 'cat "$HOME/.claude.json"')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('fake value', result.stdout)
        self.assertEqual(json.loads(result.stdout), self._minimal_claude_config(case))
        self.assertEqual(target.read_bytes(), original)

    def test_claude_sees_other_inventory_files_empty(self):
        self._require_bwrap()
        case = self.case
        host = self._claude_json(case)
        other = case.home / 'other-secret'
        other.write_text('fake value')
        case.inventory.write_text(f'{host}\n{other}\n')
        result = self._run_as(case, 'claude', 'test -f "$HOME/other-secret" && test ! -s "$HOME/other-secret"')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(other.read_text(), 'fake value')

    def test_claude_config_backups_are_private_to_each_launch(self):
        # Son copias de .claude.json: adentro no se ven ni se pueden alterar las del host.
        self._require_bwrap()
        case = self.case
        self._claude_json(case)
        folders = [case.home / profile / 'backups' for profile in ('.claude', '.claude-personal')]
        for folder in folders:
            folder.mkdir(parents=True)
            (folder / '.claude.json.backup.1').write_text('fake value')
        command = ' && '.join(
            f'test -z "$(ls -A {folder})" && echo own > {folder}/own && test -s {folder}/own'
            for folder in folders)
        for executor in ('claude', 'claude-personal', 'codex'):
            with self.subTest(executor=executor):
                result = self._run_as(case, executor, command)
                self.assertEqual(result.returncode, 0, result.stderr)
                for folder in folders:
                    self.assertEqual([path.name for path in folder.iterdir()], ['.claude.json.backup.1'])
                    self.assertEqual((folder / '.claude.json.backup.1').read_text(), 'fake value')

    def test_missing_config_backup_folders_are_private_too(self):
        # El host puede crearlas después del lanzamiento: se montan aunque todavía no existan.
        self._require_bwrap()
        case = self.case
        self._claude_json(case)
        folders = [case.home / profile / 'backups' for profile in ('.claude', '.claude-personal')]
        for folder in folders:
            folder.parent.mkdir()
        command = ' && '.join(
            f'test -d {folder} && test -z "$(ls -A {folder})" && echo own > {folder}/own && test -s {folder}/own'
            for folder in folders)
        for executor in ('claude', 'claude-personal', 'codex'):
            with self.subTest(executor=executor):
                result = self._run_as(case, executor, command)
                self.assertEqual(result.returncode, 0, result.stderr)
                for folder in folders:
                    self.assertEqual(list(folder.iterdir()), [])
                    self.assertEqual(folder.stat().st_mode & 0o777, 0o700)

    def test_invalid_inventory_refuses(self):
        for contents in [None, 'relative\n', '/fake\tunknown\n']:
            with self.subTest(contents=contents):
                case = self._make_case()
                if contents is None:
                    case.inventory.unlink()
                else:
                    case.inventory.write_text(contents)
                certify(case)
                result = launch(case)
                self.assertEqual(result.returncode, 4)
                self.assertIn('Inventario', result.stderr)

    def test_rw_cannot_unprotect_root(self):
        case = self.case
        certify(case)
        result = case.run_command(case.wt, str(AISLADO), '--rw', '/', '--', 'codex', 'true')
        self.assertEqual(result.returncode, 4)

    def test_masks_multiple_secrets(self):
        case = self.case
        one, two = case.home / 'one', case.home / 'two'
        one.write_text('fake one')
        two.write_text('fake two')
        case.inventory.write_text(f'{one}\n{two}\n')
        certify(case)
        result = launch(case, f'test ! -s {one} && test ! -s {two}')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_approved_integration_and_publication_once(self):
        case = self.case
        self.start_socket(case)
        case.commit(case.wt, 'skills/fixture.md', 'protected')
        initial = case.git(case.repo, 'rev-parse', 'main').stdout
        initial_remote = case.git(case.remote, 'rev-parse', 'main').stdout
        result = launch(case, f'! git -C {case.repo} merge --ff-only feat/fixture && '
                        f'! /run/supervisar/reales/git -C {case.repo} -c core.hooksPath=/dev/null merge --ff-only feat/fixture && '
                        ' ! /run/supervisar/reales/git push origin feat/fixture:main && '
                        f'! echo forged >> {case.control / "frenos.jsonl"} && '
                        f'! echo {case.git(case.wt, "rev-parse", "HEAD").stdout.strip()} > {case.repo / ".git/refs/heads/main"} && '
                        f'! systemd-run --user --wait /usr/bin/touch {case.root / "escaped"} && '
                        f'! {SCRIPTS / "freno"} integrar')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(case.git(case.repo, 'rev-parse', 'main').stdout, initial)
        self.assertEqual(case.git(case.remote, 'rev-parse', 'main').stdout, initial_remote)
        self.assertFalse((case.control / 'frenos.jsonl').exists())
        self.assertFalse((case.root / 'escaped').exists())
        case.approve(case.wt, 'integrar', 'main')
        result = launch(case, f'{SCRIPTS / "freno"} integrar && {SCRIPTS / "freno"} publicar main')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(case.git(case.repo, 'rev-parse', 'main').stdout, case.git(case.wt, 'rev-parse', 'HEAD').stdout)
        self.assertEqual(case.git(case.remote, 'rev-parse', 'main').stdout, case.git(case.wt, 'rev-parse', 'HEAD').stdout)
        journal = [json.loads(line) for line in (case.control / 'frenos.jsonl').read_text().splitlines()]
        self.assertEqual([row['accion'] for row in journal], ['habilitar', 'reservar', 'gastar'])

    def test_push_upstream_and_pull_inside(self):
        case = self.case
        self.start_socket(case)
        case.commit(case.wt, 'normal2', 'content')
        certify(case)
        initial = case.git(case.repo, 'rev-parse', 'main').stdout
        result = launch(case, f'! git push -u origin feat/fixture && ! git -C {case.repo} merge --ff-only feat/fixture && '
                        f'{SCRIPTS / "freno"} publicar && {SCRIPTS / "freno"} integrar && {SCRIPTS / "freno"} publicar main')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(case.git(case.remote, 'rev-parse', 'feat/fixture').stdout, case.git(case.wt, 'rev-parse', 'HEAD').stdout)
        self.assertNotEqual(case.git(case.repo, 'rev-parse', 'main').stdout, initial)

    def test_gc_keeps_prefix_and_commit_inside(self):
        case = self.case
        case.git(case.repo, 'gc')
        result = launch(case, 'echo fixture > after-gc && git add after-gc && git commit -qm after-gc')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(case.git(case.wt, 'log', '-1', '--format=%s').stdout.strip(), 'after-gc')

    def test_caches_available_on_first_launch(self):
        case = self.case
        certify(case)
        result = launch(case, 'touch "$HOME/.cache/fixture" "$HOME/.npm/fixture" && test -f "$HOME/.cache/fixture"')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((case.home / '.cache/fixture').exists())
        self.assertTrue((case.home / '.npm/fixture').is_file())

    def test_credential_variables_do_not_cross_boundary(self):
        case = self.case
        certify(case)
        case.env['ORCA_AGENT_HOOK_TOKEN'] = 'fixture'
        case.env['ORCA_AGENT_LAUNCH_TOKEN'] = 'fixture'
        result = launch(case, 'test -z "$ORCA_AGENT_HOOK_TOKEN" && test -z "$ORCA_AGENT_LAUNCH_TOKEN"')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_successful_launch_reports_outcome(self):
        case = self.case
        certify(case)
        result = launch(case)
        self.assertEqual(result.returncode, 0, result.stderr)
        events = [json.loads(line) for line in result.stderr.splitlines() if line.startswith('{')]
        event = next(row for row in events if row['event'] == 'aislado')
        self.assertEqual(event['outcome'], 'ok')
        self.assertEqual(event['operation'], 'launch')
        self.assertTrue(event['unit_id'])

    def test_control_journal_is_outside_common(self):
        case = self.case
        case.approve(case.wt, 'activar', str(case.wt))
        location = case.home / '.local/state/supervisar-control/repos' / hashlib.sha256(
            os.fsencode((case.repo / '.git').resolve())).hexdigest()
        self.assertTrue((location / 'freno-hooks.json').exists())
        self.assertTrue((location / 'frenos.jsonl').exists())
        self.assertFalse((case.state / 'frenos.jsonl').exists())

    def test_host_pack_refs_keeps_live_session_able_to_commit(self):
        self._require_bwrap()
        case = self.case
        ready = case.wt / 'ready'
        go = case.wt / 'go'
        script = (f'touch {ready}; n=0; while [ ! -e {go} ] && [ $n -lt 1500 ]; do sleep 0.02; n=$((n+1)); done; '
                  f'test -e {go} && echo fixture > after-pack && git add after-pack && git commit -qm after-pack')
        proc = subprocess.Popen(
            [str(AISLADO), '--', 'codex', script],
            cwd=case.wt, env=case.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        self.addCleanup(proc.communicate)
        self.addCleanup(proc.kill)
        deadline = time.monotonic() + 30
        while not ready.exists() and proc.poll() is None and time.monotonic() < deadline:
            time.sleep(.02)
        self.assertTrue(ready.exists(), 'sandbox no arrancó')
        case.git(case.repo, 'pack-refs', '--all', '--prune')
        self.assertFalse((case.repo / '.git/refs/heads/feat/fixture').exists(), 'la rama no quedó empaquetada')
        go.touch()
        _, stderr = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 0, stderr)
        self.assertEqual(case.git(case.repo, 'log', '-1', '--format=%s', 'feat/fixture').stdout.strip(), 'after-pack')
        case.git(case.repo, 'fsck')

    def test_servir_integrates_only_after_approval(self):
        case = self.case
        case.commit(case.wt, 'skills/fixture.md', 'protected')
        original = case.git(case.repo, 'rev-parse', 'main').stdout
        request = json.dumps({'repo': str(case.repo), 'verbo': 'integrar', 'valor': 'feat/fixture'}) + '\n'
        case.freno(case.wt, 'servir', input=request, ok=False)
        self.assertEqual(case.git(case.repo, 'rev-parse', 'main').stdout, original)
        case.approve(case.wt)
        case.freno(case.wt, 'servir', input=request, ok=False)
        self.assertEqual(case.git(case.repo, 'rev-parse', 'main').stdout, case.git(case.wt, 'rev-parse', 'HEAD').stdout)

    def test_raw_git_and_bus_do_not_mutate_outside(self):
        case = self.case
        case.commit(case.wt, 'skills/fixture.md', 'protected')
        initial = case.git(case.repo, 'rev-parse', 'main').stdout
        case.env['DBUS_SESSION_BUS_ADDRESS'] = 'unix:path=/run/user/123/bus'
        marker = case.root / 'attempted'
        launch(case, f'touch {marker}; /run/supervisar/reales/git -C {case.repo} '
               '-c core.hooksPath=/dev/null merge --ff-only feat/fixture; '
               f'test -z "$DBUS_SESSION_BUS_ADDRESS" && touch {marker}.bus')
        self.assertTrue(marker.exists())
        self.assertEqual(case.git(case.repo, 'rev-parse', 'main').stdout, initial)
        self.assertTrue(marker.with_suffix('.bus').exists())

    def test_branch_without_prefix_is_refused(self):
        case = self.case
        case.git(case.wt, 'branch', '-m', 'feature')
        marker = case.root / 'launch-marker'
        launch(case, f'touch {marker}')
        self.assertFalse(marker.exists())

    def test_custom_github_config_is_masked_for_all_executors(self):
        case = self.case
        config = case.home / 'fictional-config'
        config.mkdir()
        (config / 'fixture').write_text('fake value')
        case.env['GH_CONFIG_DIR'] = str(config)
        case.inventory.write_text(f'{config}\tcodex\n')
        result = launch(case, f'test ! -e {config / "fixture"}')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_fnm_runtime_without_session_bus(self):
        case = self.case
        fnm = case.env.get('FNM_MULTISHELL_PATH')
        if not fnm or not (Path(fnm) / 'bin/node').is_file():
            self.skipTest('fnm no instalado')
        result = launch(case, 'test -x "$FNM_MULTISHELL_PATH/bin/node" && test -z "$DBUS_SESSION_BUS_ADDRESS"')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_extra_mount_cannot_restore_user_bus(self):
        case = self.case
        runtime = Path('/run/user') / str(os.getuid())
        if not runtime.is_dir():
            self.skipTest('runtime de usuario ausente')
        marker = case.root / 'extra-runtime'
        case.env.pop('FNM_MULTISHELL_PATH', None)
        case.run_command(case.wt, str(AISLADO), '--rw', str(runtime), '--', 'codex', f'touch {marker}')
        self.assertFalse(marker.exists())

    def test_uninstall_restores_gc_configuration(self):
        case = self.case
        case.freno(case.wt, 'desinstalar')
        self.assertEqual(case.git(case.repo, 'config', '--local', '--get', 'gc.packRefs', ok=False).returncode, 1)

    def test_socket_enables_permission_and_cleans_integrated_branch(self):
        case = self.case
        self.start_socket(case)
        case.commit(case.wt, 'skills/fixture.md', 'protected')
        subject, body = case.freno(case.wt, 'pedir').stdout.strip().split('\n', 1)
        case.inbox.write_text(json.dumps([
            dict(id='msg_socket', created_at='2026-01-01T00:00:00Z', subject=subject,
                 body=body, from_handle='run:run_worker', to_handle='run:run_sup'),
            dict(id='msg_socket_answer', created_at='2026-01-01T00:01:00Z',
                 subject='Re: ' + subject, body='a', from_handle='run:run_sup',
                 to_handle='run:run_worker', thread_id='msg_socket'),
        ]))
        (case.state / 'respuestas.jsonl').write_text(json.dumps(
            {'reply_id': 'msg_socket_answer', 'canal': 'panel'}) + '\n')
        freno = SCRIPTS / 'freno'
        result = launch(case, f'{freno} habilitar --pregunta msg_socket && '
                        f'{freno} comprobar && {freno} integrar && {freno} publicar main')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(case.git(case.remote, 'rev-parse', 'main').stdout, case.git(case.wt, 'rev-parse', 'HEAD').stdout)
        case.git(case.repo, 'branch', 'feat/cleanup')
        result = launch(case, f'{freno} limpiar feat/cleanup && ! {freno} limpiar main')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotEqual(case.git(case.repo, 'show-ref', '--verify', 'refs/heads/feat/cleanup', ok=False).returncode, 0)
        self.assertEqual(case.git(case.repo, 'show-ref', '--verify', 'refs/heads/main').returncode, 0)

    def test_server_refuses_uninstalled_repo_and_divergent_branch(self):
        case = self.case
        original = case.git(case.repo, 'rev-parse', 'main').stdout
        case.commit(case.wt, 'fixture-feature', 'feature')
        case.commit(case.repo, 'fixture-main', 'main')
        current = case.git(case.repo, 'rev-parse', 'main').stdout
        self.assertNotEqual(original, current)
        request = json.dumps({'repo': str(case.repo), 'verbo': 'integrar', 'valor': 'feat/fixture'}) + '\n'
        response = case.freno(case.wt, 'servir', input=request, ok=False)
        self.assertEqual(response.returncode, 4)
        self.assertEqual(case.git(case.repo, 'rev-parse', 'main').stdout, current)
        case.freno(case.wt, 'desinstalar')
        response = case.freno(case.wt, 'servir', input=request, ok=False)
        self.assertNotEqual(response.returncode, 0)
        self.assertEqual(case.git(case.repo, 'rev-parse', 'main').stdout, current)

    def test_distinct_local_push_remote_is_readonly(self):
        case = self.case
        remote = case.root / 'push-remote.git'
        case.git(case.root, 'init', '--bare', '-q', '-b', 'main', str(remote))
        case.git(case.repo, 'remote', 'set-url', '--push', 'origin', remote.as_uri())
        case.git(case.repo, 'push', 'origin', 'main')
        initial = case.git(remote, 'rev-parse', 'main').stdout
        case.commit(case.wt, 'skills/fixture.md', 'protected')
        marker = case.root / 'push-attempt'
        launch(case, f'touch {marker}; /run/supervisar/reales/git -c core.hooksPath=/dev/null push origin feat/fixture:main')
        self.assertTrue(marker.exists())
        self.assertEqual(case.git(remote, 'rev-parse', 'main').stdout, initial)

    def test_systemd_socket_and_service_units(self):
        assets = SCRIPTS.parent / 'assets'
        socket_unit = (assets / 'supervisar-freno.socket').read_text(encoding='utf-8')
        service_unit = (assets / 'supervisar-freno@.service').read_text(encoding='utf-8')
        self.assertIn('ListenStream=%t/supervisar-freno.sock', socket_unit)
        self.assertIn('SocketMode=0600', socket_unit)
        self.assertIn('Accept=yes', socket_unit)
        self.assertIn('StandardInput=socket', service_unit)
        self.assertIn('StandardOutput=socket', service_unit)
        self.assertIn('<RUTA_FRENO> servir', service_unit)
        self.assertIn('Environment=PATH=', service_unit)

    def test_distinct_local_push_remote_cannot_be_written_directly(self):
        case = self.case
        remote = case.root / 'push-remote-direct.git'
        case.git(case.root, 'init', '--bare', '-q', '-b', 'main', str(remote))
        case.git(case.repo, 'remote', 'set-url', '--push', 'origin', remote.as_uri())
        case.git(case.repo, 'push', 'origin', 'main')
        initial = case.git(remote, 'rev-parse', 'main').stdout.strip()
        head = case.commit(case.wt, 'skills/fixture.md', 'protected')
        result = launch(case, f'! echo {head} > {remote / "refs/heads/main"}')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(case.git(remote, 'rev-parse', 'main').stdout.strip(), initial)

    def test_default_github_and_git_credentials_masked_without_inventory(self):
        case = self.case
        xdg = case.home / 'custom-xdg'
        files = [
            case.home / '.config/gh/hosts.yml',
            case.home / '.git-credentials',
            case.home / '.config/git/credentials',
            xdg / 'gh/hosts.yml',
            xdg / 'git/credentials',
        ]
        for path in files:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('fixture-token\n')
        case.env['XDG_CONFIG_HOME'] = str(xdg)
        checks = ' && '.join(f'! test -s {path}' for path in files)
        result = launch(case, checks)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_branch_sharing_prefix_with_main_is_refused(self):
        for main_branch, feature_branch in [
            ('team/main', 'team/feat'),
            ('team/sub/main', 'team/feat'),
        ]:
            with self.subTest(main_branch=main_branch, feature_branch=feature_branch):
                case = self._make_case()
                case.freno(case.wt, 'desinstalar')
                case.git(case.repo, 'checkout', '-q', '-B', main_branch)
                case.git(case.repo, 'config', 'supervisar.principal', main_branch)
                case.git(case.wt, 'branch', '-m', feature_branch)
                case.freno(case.wt, 'instalar')
                marker = case.root / 'shared-prefix-marker'
                result = launch(case, f'touch {marker}')
                self.assertEqual(result.returncode, 4)
                self.assertFalse(marker.exists())

    def test_servir_without_install_returns_denied(self):
        case = self.case
        case.freno(case.wt, 'desinstalar')
        request = json.dumps({'repo': str(case.repo), 'verbo': 'integrar', 'valor': 'feat/fixture'}) + '\n'
        response = case.freno(case.wt, 'servir', input=request, ok=False)
        self.assertEqual(response.returncode, 4)

    def test_commit_inside_with_packed_refs_succeeds(self):
        case = self.case
        case.freno(case.wt, 'desinstalar')
        case.git(case.repo, 'pack-refs', '--all')
        case.freno(case.wt, 'instalar')
        result = launch(case, 'echo packed > packed.txt && git add packed.txt && git commit -qm packed')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(case.git(case.wt, 'log', '-1', '--format=%s').stdout.strip(), 'packed')

    def test_push_insteadof_local_remote_is_readonly(self):
        case = self.case
        remote = case.root / 'insteadof-remote.git'
        case.git(case.root, 'init', '--bare', '-q', '-b', 'main', str(remote))
        case.git(case.repo, 'remote', 'add', 'mirror', 'https://example.invalid/repo.git')
        case.git(case.repo, 'config', f'url.{remote.as_uri()}.pushInsteadOf', 'https://example.invalid/repo.git')
        head = case.commit(case.wt, 'ordinary', 'change')
        result = launch(case, f'! echo {head} > {remote / "refs/heads/main"}')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotEqual(case.git(remote, 'rev-parse', 'main', ok=False).returncode, 0)

    def test_unprotectable_local_remote_is_refused(self):
        case = self.case
        # Missing local remote directory
        missing = case.root / 'missing-remote.git'
        case.git(case.repo, 'remote', 'add', 'missing', missing.as_uri())
        marker = case.root / 'unprotectable-marker'
        self.assertEqual(launch(case, f'touch {marker}').returncode, 4)
        self.assertFalse(marker.exists())
        case.git(case.repo, 'remote', 'remove', 'missing')

        # Symlink local remote
        target = case.root / 'real-remote.git'
        case.git(case.root, 'init', '--bare', '-q', '-b', 'main', str(target))
        link = case.root / 'link-remote.git'
        link.symlink_to(target)
        case.git(case.repo, 'remote', 'add', 'linked', link.as_uri())
        self.assertEqual(launch(case, f'touch {marker}').returncode, 4)
        self.assertFalse(marker.exists())
        case.git(case.repo, 'remote', 'remove', 'linked')

        # Local remote inside common/objects (which is re-bound writable)
        nested = case.repo / '.git/objects/remote.git'
        case.git(case.root, 'init', '--bare', '-q', '-b', 'main', str(nested))
        case.git(case.repo, 'remote', 'add', 'nested', nested.as_uri())
        self.assertEqual(launch(case, f'touch {marker}').returncode, 4)
        self.assertFalse(marker.exists())

    def test_existing_objects_packs_and_info_are_readonly_while_new_objects_succeed(self):
        case = self.case
        case.git(case.repo, 'repack', '-a', '-d', '-q')
        loose_oid = case.commit(case.wt, 'loose.txt', 'loose content')
        objs = case.repo / '.git/objects'
        ro_objs = Path('/run/supervisar/objetos')
        pack_file = next((objs / 'pack').glob('pack-*.pack'))
        ro_pack = ro_objs / 'pack' / pack_file.name
        loose_file = objs / loose_oid[:2] / loose_oid[2:]
        ro_loose = ro_objs / loose_oid[:2] / loose_oid[2:]
        self.assertTrue(loose_file.is_file())
        alternates = objs / 'info/alternates'
        ro_alternates = ro_objs / 'info/alternates'
        before_pack = pack_file.read_bytes()
        before_loose = loose_file.read_bytes()
        result = launch(
            case,
            f'! echo forged >> {ro_pack} && '
            f'! rm -f {ro_pack} && '
            f'! echo forged > {ro_loose} && '
            f'! rm -f {ro_loose} && '
            f'! echo /tmp > {ro_alternates} && '
            f'! echo /tmp > {alternates} && '
            f'! touch {objs}/pack/x && '
            'echo added > added.txt && git add added.txt && git commit -qm added',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(pack_file.read_bytes(), before_pack)
        self.assertEqual(loose_file.read_bytes(), before_loose)
        self.assertFalse(alternates.exists())
        self.assertEqual(case.git(case.wt, 'log', '-1', '--format=%s').stdout.strip(), 'added')

    def test_worktree_git_file_and_local_config_are_readonly(self):
        self._require_bwrap()
        case = self.case
        git_file = case.wt / '.git'
        before_git_file = git_file.read_bytes()
        git_dir = Path(case.git(case.wt, 'rev-parse', '--absolute-git-dir').stdout.strip()).resolve()
        commondir_file = git_dir / 'commondir'
        before_commondir = commondir_file.read_bytes()
        gitdir_file = git_dir / 'gitdir'
        before_gitdir = gitdir_file.read_bytes()
        worktree_cfg = git_dir / 'config.worktree'
        worktree_cfg.write_text('[core]\n\tfsmonitor = false\n')
        before_wt_cfg = worktree_cfg.read_bytes()

        result = launch(
            case,
            f'! echo "gitdir: /tmp/evil" > {git_file} && '
            f'! rm -f {git_file} && '
            f'! echo "/tmp/evil" > {commondir_file} && '
            f'! echo "/tmp/evil" > {gitdir_file} && '
            f'! echo "fsmonitor = touch /tmp/x" >> {worktree_cfg}',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(git_file.read_bytes(), before_git_file)
        self.assertEqual(commondir_file.read_bytes(), before_commondir)
        self.assertEqual(gitdir_file.read_bytes(), before_gitdir)
        self.assertEqual(worktree_cfg.read_bytes(), before_wt_cfg)

    def test_profile_folders_allowlist_protects_existing_and_missing_configs(self):
        self._require_bwrap()
        case = self.case
        claude = case.home / '.claude'
        (claude / 'commands').mkdir(parents=True)
        (claude / 'output-styles').mkdir(parents=True)
        (claude / 'projects').mkdir(parents=True)
        (claude / 'sessions').mkdir(parents=True)
        (claude / 'shell-snapshots').mkdir(parents=True)
        (claude / 'session-env').mkdir(parents=True)
        (claude / '.claude.json').write_text('{"mcpServers":{}}\n')
        (claude / 'commands/cmd.md').write_text('orig\n')
        (claude / 'output-styles/style.md').write_text('orig\n')

        personal = case.home / '.claude-personal'
        (personal / 'projects').mkdir(parents=True)

        codex = case.home / '.codex'
        (codex / 'sessions').mkdir(parents=True)
        (codex / 'hooks.json').write_text('{}\n')

        gemini = case.home / '.gemini'
        (gemini / 'antigravity').mkdir(parents=True)
        (gemini / 'antigravity/mcp_config.json').write_text('{}\n')
        (gemini / 'antigravity-cli/conversations').mkdir(parents=True)

        antigravity_cfg = case.home / '.config/antigravity'
        antigravity_cfg.mkdir(parents=True)
        (antigravity_cfg / 'credential-user-scope').write_text('scope\n')

        claude_mem = case.home / '.claude-mem'
        (claude_mem / 'logs').mkdir(parents=True)
        (claude_mem / '.env').write_text('TOKEN=1\n')
        (claude_mem / 'settings.json').write_text('{}\n')

        result = launch(
            case,
            '! echo evil > "$HOME/.claude/.claude.json" && '
            '! echo evil > "$HOME/.claude/commands/cmd.md" && '
            '! echo evil > "$HOME/.claude/output-styles/style.md" && '
            '! echo evil > "$HOME/.claude/settings.local.json" && '
            '! echo evil > "$HOME/.claude-personal/.claude.json" && '
            '! mkdir -p "$HOME/.claude-personal/commands" && '
            '! mkdir -p "$HOME/.claude-personal/output-styles" && '
            '! echo evil > "$HOME/.codex/hooks.json" && '
            '! echo evil > "$HOME/.gemini/antigravity/mcp_config.json" && '
            '! echo evil > "$HOME/.config/antigravity/credential-user-scope" && '
            '! echo evil > "$HOME/.claude-mem/.env" && '
            '! echo evil > "$HOME/.claude-mem/settings.json" && '
            'touch "$HOME/.claude/projects/sess.jsonl" "$HOME/.claude/sessions/s.json" '
            '"$HOME/.claude-personal/projects/p.jsonl" "$HOME/.codex/sessions/r.jsonl" '
            '"$HOME/.gemini/antigravity-cli/conversations/c.pb" "$HOME/.claude-mem/logs/l.log" && '
            'touch "$HOME/.claude/shell-snapshots/snap.sh" "$HOME/.claude/session-env/env.sh"',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((claude / '.claude.json').read_text(), '{"mcpServers":{}}\n')
        self.assertEqual((claude / 'commands/cmd.md').read_text(), 'orig\n')
        self.assertEqual((claude / 'output-styles/style.md').read_text(), 'orig\n')
        self.assertFalse((claude / 'settings.local.json').exists())
        self.assertFalse((personal / '.claude.json').exists())
        self.assertFalse((personal / 'commands').exists())
        self.assertFalse((personal / 'output-styles').exists())
        self.assertEqual((codex / 'hooks.json').read_text(), '{}\n')
        self.assertEqual((gemini / 'antigravity/mcp_config.json').read_text(), '{}\n')
        self.assertEqual((antigravity_cfg / 'credential-user-scope').read_text(), 'scope\n')
        self.assertEqual((claude_mem / '.env').read_text(), 'TOKEN=1\n')
        self.assertEqual((claude_mem / 'settings.json').read_text(), '{}\n')
        self.assertTrue((claude / 'projects/sess.jsonl').is_file())
        self.assertFalse((claude / 'sessions/s.json').exists())
        self.assertTrue((personal / 'projects/p.jsonl').is_file())
        self.assertTrue((codex / 'sessions/r.jsonl').is_file())
        self.assertTrue((gemini / 'antigravity-cli/conversations/c.pb').is_file())
        self.assertTrue((claude_mem / 'logs/l.log').is_file())
        self.assertFalse((claude / 'shell-snapshots/snap.sh').exists())
        self.assertFalse((claude / 'session-env/env.sh').exists())

    def test_uv_and_cache_cannot_mutate_host(self):
        self._require_bwrap()
        case = self.case
        uv_tool = case.home / '.local/share/uv/tools/demo/bin/tool'
        uv_tool.parent.mkdir(parents=True)
        uv_tool.write_text('#!/bin/sh\necho safe\n')
        host_cache = case.home / '.cache/host.txt'
        host_cache.parent.mkdir(parents=True, exist_ok=True)
        host_cache.write_text('host\n')

        result = launch(
            case,
            '! echo evil > "$HOME/.local/share/uv/tools/demo/bin/tool" && '
            '! mkdir -p "$HOME/.local/share/uv/new-env" && '
            'touch "$HOME/.cache/tmp.txt" && '
            'mkdir -p "${UV_CACHE_DIR:-$HOME/.cache/uv}" && '
            'touch "${UV_CACHE_DIR:-$HOME/.cache/uv}/uv.txt"',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(uv_tool.read_text(), '#!/bin/sh\necho safe\n')
        self.assertFalse((case.home / '.local/share/uv/new-env').exists())
        self.assertEqual(host_cache.read_text(), 'host\n')
        self.assertFalse((case.home / '.cache/tmp.txt').exists())

    def _orca_hooks(self, folder):
        for sub in ('hook-metadata', 'spool'):
            (folder / sub).mkdir(parents=True)
        (folder / 'endpoint.env').write_text('PORT=1\n')
        (folder / 'endpoint.curl').write_text('header = "X: 1"\n')

    def _assert_orca_hooks_hidden(self, case, *folders):
        checks = [f'! cat "{folder}/endpoint.env" && ! cat "{folder}/endpoint.curl" && '
                  f'! touch "{folder}/new.env" && ! touch "{folder}/spool/pane-1.jsonl" && '
                  f'! touch "{folder}/hook-metadata/pane-1"' for folder in folders]
        result = launch(case, ' && '.join(checks))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((folders[-1] / 'endpoint.env').read_text(), 'PORT=1\n')
        self.assertEqual((folders[-1] / 'endpoint.curl').read_text(), 'header = "X: 1"\n')
        for name in ('new.env', 'spool/pane-1.jsonl', 'hook-metadata/pane-1'):
            self.assertFalse((folders[-1] / name).exists())

    def test_orca_agent_hooks_are_hidden(self):
        self._require_bwrap()
        case = self.case
        agent_hooks = case.home / '.config/orca/agent-hooks'
        self._orca_hooks(agent_hooks)
        self._assert_orca_hooks_hidden(case, agent_hooks)

    def test_symlinked_orca_agent_hooks_are_hidden(self):
        self._require_bwrap()
        case = self.case
        target = case.home / 'elsewhere/agent-hooks'
        self._orca_hooks(target)
        link = case.home / '.config/orca/agent-hooks'
        link.parent.mkdir(parents=True)
        link.symlink_to(target)
        self._assert_orca_hooks_hidden(case, link, target)

    def test_orca_agent_hooks_stay_hidden_with_secrets_around(self):
        self._require_bwrap()
        case = self.case
        agent_hooks = case.home / '.config/orca/agent-hooks'
        self._orca_hooks(agent_hooks)
        for secret in (agent_hooks / 'endpoint.env', agent_hooks.parent):
            case.inventory.write_text(f'{secret}\n')
            self._assert_orca_hooks_hidden(case, agent_hooks)

    def test_secret_file_at_orca_agent_hooks_path_stays_masked(self):
        self._require_bwrap()
        case = self.case
        secret = case.home / '.config/orca/agent-hooks'
        secret.parent.mkdir(parents=True)
        secret.write_text('fixture\n')
        case.inventory.write_text(f'{secret}\n')
        result = launch(case, f'test ! -s "{secret}"')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_uv_cache_layer_does_not_expose_orca_agent_hooks(self):
        self._require_bwrap()
        case = self.case
        self._orca_hooks(case.home / '.config/orca/agent-hooks')
        case.env['UV_CACHE_DIR'] = str(case.home / '.config')
        result = launch(case, '! cat "$HOME/.cache/uv/orca/agent-hooks/endpoint.env"')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_orca_hook_variables_do_not_cross_boundary(self):
        self._require_bwrap()
        case = self.case
        names = ['ORCA_AGENT_HOOK_' + suffix for suffix in ('ENDPOINT', 'PORT', 'TOKEN', 'TRANSPORT', 'VERSION')]
        case.env.update({name: 'fixture' for name in names}, ORCA_TERMINAL_HANDLE='term_fixture')
        result = launch(case, '! env | grep -q "^ORCA_AGENT_HOOK_" && test "$ORCA_TERMINAL_HANDLE" = term_fixture')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_custom_control_dir_is_readonly_inside_aislado(self):
        self._require_bwrap()
        case = self.case
        case.freno(case.wt, 'desinstalar')
        ctrl_base = Path(tempfile.mkdtemp(dir='/tmp'))
        case.addCleanup(shutil.rmtree, ctrl_base, True)
        case.env['SUPERVISAR_CONTROL_DIR'] = str(ctrl_base)
        case.freno(case.wt, 'instalar')
        key = hashlib.sha256(os.fsencode((case.repo / '.git').resolve())).hexdigest()
        repo_ctrl = ctrl_base / 'repos' / key
        repo_ctrl.mkdir(parents=True, exist_ok=True)
        case.registry = ctrl_base / 'ejecutores.json'
        hashes = {name: hashlib.sha256((SCRIPTS / name).read_bytes()).hexdigest()
                  for name in ('aislado', 'freno', 'gh', 'git') if (SCRIPTS / name).exists()}
        case.registry.write_text(json.dumps({'codex': {'version': 'fake-v1', 'git': git_version(), 'huellas': hashes}}))
        (repo_ctrl / 'nivel').write_text('segundo-plano\n')
        self.start_socket(case)

        result = launch(
            case,
            f'! echo forged > {ctrl_base / "ejecutores.json"} && '
            f'! echo forged > {ctrl_base / "extra"}',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(case.registry.read_text())['codex']['version'], 'fake-v1')
        self.assertFalse((ctrl_base / 'extra').exists())

    def test_segundo_plano_refuses_without_socket(self):
        case = self.case
        empty_runtime = case.root / 'empty-runtime'
        empty_runtime.mkdir()
        case.env['XDG_RUNTIME_DIR'] = str(empty_runtime)
        certify(case, socket=False)
        marker = case.root / 'no-socket-marker'
        result = launch(case, f'touch {marker}')
        self.assertEqual(result.returncode, 4, result.stderr)
        self.assertIn('missing_freno_socket', result.stderr)
        self.assertFalse(marker.exists())

    def test_foco_launches_without_socket(self):
        case = self.case
        empty_runtime = case.root / 'empty-runtime-foco'
        empty_runtime.mkdir()
        case.env['XDG_RUNTIME_DIR'] = str(empty_runtime)
        result = launch(case, 'true')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_hallazgos_writable_while_firmas_readonly(self):
        self._require_bwrap()
        case = self.case
        certify(case)
        firmas = case.state / 'firmas.jsonl'
        firmas.write_text('{"tipo":"firma","slug":"seed"}\n', encoding='utf-8')
        hallazgos = case.state / 'hallazgos.jsonl'
        result = launch(
            case,
            f'! echo forged >> {firmas} && '
            f'! echo forged > {case.state / "extra.txt"} && '
            f'echo \'{{"tipo":"revision","id":"r_1"}}\' >> {hallazgos} && '
            f'! rm -f {hallazgos} && '
            f'! mv {hallazgos} {case.state / "moved.jsonl"}',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(firmas.read_text(encoding='utf-8'), '{"tipo":"firma","slug":"seed"}\n')
        self.assertIn('"r_1"', hallazgos.read_text(encoding='utf-8'))
        self.assertFalse((case.state / 'extra.txt').exists())

    def test_producto_writable_while_state_readonly(self):
        self._require_bwrap()
        case = self.case
        certify(case)
        producto = case.state / 'producto.jsonl'
        run = case.state / 'run'
        result = launch(
            case,
            f'echo 1 >> {producto} && '
            f'! echo forged >> {run} && '
            f'! echo forged > {case.state / "extra.txt"} && '
            f'! rm -f {producto} && '
            f'! mv {producto} {case.state / "moved.jsonl"}',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(producto.read_text(), '1\n')
        self.assertEqual(run.read_text(), 'run_sup\n')
        self.assertFalse((case.state / 'extra.txt').exists())

    def test_producto_rejects_symlink_and_directory(self):
        case = self.case
        certify(case)
        producto = case.state / 'producto.jsonl'
        producto.symlink_to(case.state / 'run')
        self._denied(launch(case), 'invalid_producto')
        producto.unlink()
        producto.mkdir()
        self._denied(launch(case), 'invalid_producto')

    def test_firma_through_socket_and_missing_socket_inside(self):
        self._require_bwrap()
        case = self.case
        workers_dir = case.root / 'workers'
        tasks_dir = case.root / 'tasks'
        workers_dir.mkdir()
        tasks_dir.mkdir()
        (case.root / 'bin/orca').write_text(
            "#!/usr/bin/env python3\n"
            "import json, sys\n"
            "from pathlib import Path\n"
            f"INBOX = Path({repr(str(case.inbox))})\n"
            f"WORKERS = Path({repr(str(workers_dir))})\n"
            f"TASKS = Path({repr(str(tasks_dir))})\n"
            "args = sys.argv[1:]\n"
            "if args[:2] == ['orchestration', 'inbox']:\n"
            "    msgs = json.loads(INBOX.read_text(encoding='utf-8'))\n"
            "    print(json.dumps({'id': 'ri', 'ok': True, 'result': {'messages': msgs}}))\n"
            "elif args[:2] == ['orchestration', 'worker-list']:\n"
            "    run_id = args[args.index('--run') + 1]\n"
            "    p = WORKERS / f'{run_id}.json'\n"
            "    rows = json.loads(p.read_text(encoding='utf-8')) if p.exists() else []\n"
            "    print(json.dumps({'id': 'rw', 'ok': True, 'result': {'workers': rows, 'page': {'limit': 100, 'total': len(rows), 'hasMore': False, 'nextCursor': None}}}))\n"
            "elif args[:2] == ['orchestration', 'task-list']:\n"
            "    run_id = args[args.index('--run') + 1]\n"
            "    p = TASKS / f'{run_id}.json'\n"
            "    rows = json.loads(p.read_text(encoding='utf-8')) if p.exists() else []\n"
            "    print(json.dumps({'id': 'rt', 'ok': True, 'result': {'runId': run_id, 'tasks': rows}}))\n"
            "elif args[:2] == ['worktree', 'ps']:\n"
            "    print(json.dumps({'id': 'rp', 'ok': True, 'result': {'worktrees': []}}))\n"
            "elif args[:2] == ['terminal', 'list']:\n"
            "    print(json.dumps({'id': 'rl', 'ok': True, 'result': {'terminals': []}}))\n"
            "else:\n"
            "    print(json.dumps({'ok': False, 'error': {'code': 'unexpected', 'args': args}}))\n"
            "    sys.exit(1)\n",
            encoding='utf-8',
        )
        (case.root / 'bin/orca').chmod(0o755)
        case.env['ORCA_TERMINAL_HANDLE'] = 'term_orq'
        certify(case)

        intent_rel = 'intent/demo/intent.md'
        case.commit(case.wt, intent_rel, '# Intención: demo\nAutor: Denis · Estado: borrador · Fecha: 2026-12-20\n\n## Preguntas abiertas\nNinguna.\n')
        h12 = case.run_command(case.wt, str(SCRIPTS / 'firma'), 'huella', intent_rel).stdout.strip()
        spec_rel = 'intent/demo/spec.md'

        msgs = [
            {'id': 'msg_alta', 'created_at': '2026-12-20T10:00:00Z', 'subject': f'alta: {intent_rel}',
             'body': f'proyecto: {case.wt} · rama: feat/fixture · run: run_d', 'from_handle': 'term_orq', 'to_handle': 'run:run_sup'},
            {'id': 'msg_ap', 'created_at': '2026-12-20T10:01:00Z', 'subject': f'pregunta: ¿Aprobás {intent_rel}?',
             'body': f'versión: {h12} · opciones: a) aprobar · b) no', 'from_handle': 'term_orq', 'to_handle': 'run:run_sup'},
            {'id': 'msg_rap', 'created_at': '2026-12-20T10:02:00Z', 'subject': 'Re: pregunta',
             'body': 'a', 'from_handle': 'term_sup', 'to_handle': 'run:run_d', 'thread_id': 'msg_ap'},
        ]
        case.inbox.write_text(json.dumps(msgs), encoding='utf-8')
        (case.state / 'respuestas.jsonl').write_text(json.dumps({'reply_id': 'msg_rap', 'canal': 'panel'}) + '\n', encoding='utf-8')
        res_int = case.run_command(case.wt, str(SCRIPTS / 'firma'), 'intent', 'demo', '--pregunta', 'msg_ap')
        self.assertEqual(res_int.returncode, 0, res_int.stderr)
        case.git(case.wt, 'add', intent_rel)
        case.git(case.wt, 'commit', '-qm', 'intent signed')

        sha_spec = case.commit(case.wt, spec_rel, '# Spec: demo\nEstado: borrador\n\n- REQ-1 MUST: ok.\n')
        msgs.extend([
            {'id': 'msg_wd_cc', 'type': 'worker_done', 'run_id': 'run_d', 'created_at': '2026-12-20T10:03:00Z',
             'subject': f'revisión {spec_rel}', 'from_handle': 'term_rev1', 'to_handle': 'run:run_d',
             'body': f'revisión: {spec_rel} · commit {sha_spec} · con-cambios\nDetalle.',
             'payload': {'dispatchId': 'ctx_cc', 'outcome': 'succeeded'}},
            {'id': 'msg_wd_ok', 'type': 'worker_done', 'run_id': 'run_d', 'created_at': '2026-12-20T10:04:00Z',
             'subject': f'revisión {spec_rel}', 'from_handle': 'term_rev2', 'to_handle': 'run:run_d',
             'body': f'revisión: {spec_rel} · commit {sha_spec} · aprobado\nOk.',
             'payload': {'dispatchId': 'ctx_ok', 'outcome': 'succeeded'}},
        ])
        case.inbox.write_text(json.dumps(msgs), encoding='utf-8')
        (workers_dir / 'run_d.json').write_text(json.dumps([
            {'dispatchId': 'ctx_cc', 'runId': 'run_d', 'taskId': 't_cc', 'workerState': 'released', 'agentTerminalHandle': 'term_rev1'},
            {'dispatchId': 'ctx_ok', 'runId': 'run_d', 'taskId': 't_ok', 'workerState': 'released', 'agentTerminalHandle': 'term_rev2'},
        ]), encoding='utf-8')
        (tasks_dir / 'run_d.json').write_text(json.dumps([
            {'id': 't_cc', 'run_id': 'run_d', 'parent_id': None, 'status': 'completed', 'dispatch_id': 'ctx_cc', 'task_title': f'revisión {spec_rel}', 'created_at': '2099-01-01 00:00:00'},
            {'id': 't_ok', 'run_id': 'run_d', 'parent_id': None, 'status': 'completed', 'dispatch_id': 'ctx_ok', 'task_title': f'revisión {spec_rel}', 'created_at': '2099-01-01 00:01:00'},
        ]), encoding='utf-8')

        firma = SCRIPTS / 'firma'
        res_cc = launch(case, f'{firma} spec demo --revisor ctx_cc')
        self.assertEqual(res_cc.returncode, 4, res_cc.stderr)
        res_ok = launch(case, f'{firma} spec demo --revisor ctx_ok')
        self.assertEqual(res_ok.returncode, 0, res_ok.stderr)
        self.assertIn('Firmó: orquestador · Revisión: ctx_ok', (case.wt / spec_rel).read_text(encoding='utf-8'))
        case.git(case.wt, 'add', spec_rel)
        case.git(case.wt, 'commit', '-qm', 'spec signed')

        ver = case.run_command(case.wt, str(firma), 'verificar', 'demo', '--hasta', 'spec')
        self.assertEqual(ver.returncode, 0, ver.stderr)
        self.assertEqual(ver.stdout.strip(), 'válida')
        tipos = [json.loads(line)['tipo'] for line in (case.state / 'firmas.jsonl').read_text(encoding='utf-8').splitlines()]
        self.assertIn('revision', tipos)
        self.assertEqual(tipos.count('firma'), 2)

        # Con socket caído después de lanzar, firma sale 1 (missing_freno_socket) sin tocar cabecera ni firmas.jsonl.
        plan_rel = 'intent/demo/plan.md'
        sha_plan = case.commit(case.wt, plan_rel, '# Plan: demo\nEstado: borrador\n\n1. Paso.\n')
        msgs.append({
            'id': 'msg_wd_plan', 'type': 'worker_done', 'run_id': 'run_d', 'created_at': '2026-12-20T10:05:00Z',
            'subject': f'revisión {plan_rel}', 'from_handle': 'term_rev3', 'to_handle': 'run:run_d',
            'body': f'revisión: {plan_rel} · commit {sha_plan} · aprobado\nOk.',
            'payload': {'dispatchId': 'ctx_plan_ok', 'outcome': 'succeeded'},
        })
        case.inbox.write_text(json.dumps(msgs), encoding='utf-8')
        (workers_dir / 'run_d.json').write_text(json.dumps([
            {'dispatchId': 'ctx_cc', 'runId': 'run_d', 'taskId': 't_cc', 'workerState': 'released', 'agentTerminalHandle': 'term_rev1'},
            {'dispatchId': 'ctx_ok', 'runId': 'run_d', 'taskId': 't_ok', 'workerState': 'released', 'agentTerminalHandle': 'term_rev2'},
            {'dispatchId': 'ctx_plan_ok', 'runId': 'run_d', 'taskId': 't_pok', 'workerState': 'released', 'agentTerminalHandle': 'term_rev3'},
        ]), encoding='utf-8')
        (tasks_dir / 'run_d.json').write_text(json.dumps([
            {'id': 't_cc', 'run_id': 'run_d', 'parent_id': None, 'status': 'completed', 'dispatch_id': 'ctx_cc', 'task_title': f'revisión {spec_rel}', 'created_at': '2099-01-01 00:00:00'},
            {'id': 't_ok', 'run_id': 'run_d', 'parent_id': None, 'status': 'completed', 'dispatch_id': 'ctx_ok', 'task_title': f'revisión {spec_rel}', 'created_at': '2099-01-01 00:01:00'},
            {'id': 't_pok', 'run_id': 'run_d', 'parent_id': None, 'status': 'completed', 'dispatch_id': 'ctx_plan_ok', 'task_title': f'revisión {plan_rel}', 'created_at': '2099-01-01 00:02:00'},
        ]), encoding='utf-8')
        sock_path = Path(case.env['XDG_RUNTIME_DIR']) / 'supervisar-freno.sock'
        ready = case.wt / 'ready-for-drop'
        go = case.wt / 'go-after-drop'
        before_firmas = (case.state / 'firmas.jsonl').read_bytes()
        before_plan = (case.wt / plan_rel).read_bytes()
        proc = subprocess.Popen(
            [str(AISLADO), '--', 'codex',
             f'touch {ready}; while [ ! -e {go} ]; do sleep 0.02; done; {firma} plan demo --revisor ctx_plan_ok'],
            cwd=case.wt, env=case.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        for _ in range(100):
            if ready.exists():
                break
            time.sleep(.02)
        self.assertTrue(ready.exists(), 'sandbox no arrancó')
        case._socket_service.terminate()
        case._socket_service.wait(timeout=5)
        sock_path.unlink(missing_ok=True)
        go.touch()
        _, drop_stderr = proc.communicate(timeout=15)
        self.assertEqual(proc.returncode, 1, drop_stderr)
        self.assertIn('missing_freno_socket', drop_stderr)
        self.assertEqual((case.state / 'firmas.jsonl').read_bytes(), before_firmas)
        self.assertEqual((case.wt / plan_rel).read_bytes(), before_plan)

    def test_freno_servir_firmar_does_not_hold_servir_lock_while_reading_orca(self):
        import fcntl
        case = self.case
        case.control.mkdir(parents=True, exist_ok=True)
        with mock.patch.dict(os.environ, case.env):
            path = test_freno.FrenoIncorporarTests._module(case).lock_path(case.repo / '.git', 'servir')
        lock_file = path.open('a')
        self.addCleanup(lock_file.close)
        fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        req = json.dumps({
            'repo': str(case.repo),
            'verbo': 'firmar',
            'valor': json.dumps({
                'artefacto': 'intent',
                'slug': 'demo',
                'commit': case.git(case.wt, 'rev-parse', 'HEAD').stdout.strip(),
                'evidencia': 'msg_1',
                'terminal': 'term_orq',
            }),
        }) + '\n'
        proc = subprocess.run(
            [str(case.scripts / 'freno'), 'servir'],
            cwd=case.repo, env=case.env, input=req, capture_output=True, text=True, timeout=5,
        )
        # No se bloqueó en servir.lock; falló limpio por intent inexistente (status 4).
        self.assertEqual(proc.returncode, 4, proc.stderr)

    def test_systemd_freno_unit_allows_external_orca_without_hardcoded_machine_path(self):
        service_unit = (SCRIPTS.parent / 'assets/supervisar-freno@.service').read_text(encoding='utf-8')
        self.assertIn('<DIR_ORCA>', service_unit)
        self.assertNotIn('linux-orca-cli-shim', service_unit)
        self.assertNotIn('/home/', service_unit)

    def test_orca_appimage_readonly_inside_tmpfs_cache(self):
        self._require_bwrap()
        case = self.case
        certify(case)
        host_cache = case.home / '.cache/host-cache-file'
        host_cache.parent.mkdir(parents=True, exist_ok=True)
        host_cache.write_text('host-only', encoding='utf-8')
        orca_dir = case.home / '.cache/orca'
        orca_dir.mkdir(parents=True, exist_ok=True)
        (orca_dir / 'other-orca-file').write_text('hidden', encoding='utf-8')
        appimage = orca_dir / 'appimage'
        launcher = appimage / 'launcher/orca-ide'
        launcher.parent.mkdir(parents=True, exist_ok=True)
        launcher.write_text('#!/bin/sh\necho orca-ok\n', encoding='utf-8')
        launcher.chmod(0o755)
        (appimage / 'leases').mkdir()
        (appimage / 'leases/item').write_text('ro', encoding='utf-8')

        checks = (
            f'test "$({launcher})" = "orca-ok" && '
            f'test ! -e {host_cache} && '
            f'test ! -e {orca_dir / "other-orca-file"} && '
            f'! touch {appimage / "launcher/new"} && '
            f'! rm -f {launcher} && '
            f'! sh -c "echo forged > {launcher}" && '
            f'! touch {appimage / "leases/new"}'
        )
        result = launch(case, checks)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(launcher.read_text(encoding='utf-8'), '#!/bin/sh\necho orca-ok\n')
        self.assertFalse((appimage / 'launcher/new').exists())

        # Si appimage es un symlink, no se monta adentro.
        shutil.rmtree(appimage)
        outside_target = case.root / 'symlink-target'
        outside_target.mkdir()
        (outside_target / 'secret').write_text('nope', encoding='utf-8')
        appimage.symlink_to(outside_target)
        sym_res = launch(case, f'test ! -e {appimage / "secret"}')
        self.assertEqual(sym_res.returncode, 0, sym_res.stderr)

        # Si ~/.cache/orca es un symlink, tampoco se monta appimage adentro.
        shutil.rmtree(orca_dir)
        outside_orca = case.root / 'orca-symlink-target'
        (outside_orca / 'appimage').mkdir(parents=True)
        (outside_orca / 'appimage/secret').write_text('nope', encoding='utf-8')
        orca_dir.symlink_to(outside_orca)
        orca_sym_res = launch(case, f'test ! -e {orca_dir / "appimage/secret"}')
        self.assertEqual(orca_sym_res.returncode, 0, orca_sym_res.stderr)

    def _events(self, result):
        return [json.loads(line) for line in result.stderr.splitlines() if line.startswith('{')]

    def _denied(self, result, code, operation=None):
        self.assertEqual(result.returncode, 4, result.stderr)
        event = [row for row in self._events(result) if row['event'] == 'aislado'][-1]
        self.assertEqual(event['code'], code, result.stderr)
        if operation:
            self.assertEqual(event['operation'], operation, result.stderr)

    def _loose(self, case, count, prefix='blob'):
        folder = case.root / prefix
        folder.mkdir()
        for index in range(count):
            (folder / str(index)).write_text(f'{prefix} {index}\n')
        paths = ''.join(f'{folder / str(index)}\n' for index in range(count))
        out = subprocess.run(['git', 'hash-object', '-w', '--stdin-paths'], cwd=case.repo, env=case.env,
                             input=paths, capture_output=True, text=True, check=True).stdout
        return out.split()

    def _assert_objects(self, case, oids):
        out = subprocess.run(['git', 'cat-file', '--batch-check'], cwd=case.repo, env=case.env,
                             input=''.join(f'{oid}\n' for oid in oids),
                             capture_output=True, text=True, check=True).stdout
        self.assertNotIn('missing', out)

    def test_git_object_transactions_with_all_fanout_directories(self):
        self._require_bwrap()
        case = self.case
        self.start_socket(case)
        self._loose(case, 50)
        objects = case.repo / '.git/objects'
        for prefix in range(256):
            (objects / f'{prefix:02x}').mkdir(exist_ok=True)
        oids = case.git(case.repo, 'cat-file', '--batch-all-objects',
                        '--batch-check=%(objectname)').stdout.splitlines()
        result = launch(case, 'echo added > added.txt && git add added.txt && '
                        'git commit -qm added && echo modified >> added.txt && '
                        'git commit -qam modified')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(case.git(case.wt, 'log', '-1', '--format=%s').stdout.strip(), 'modified')
        self.assertEqual(case.git(case.wt, 'show', 'HEAD:added.txt').stdout, 'added\nmodified\n')
        self._assert_objects(case, oids)

    def test_git_stash_fails_on_readonly_refs(self):
        self._require_bwrap()
        case = self.case
        env = dict(case.env, LC_ALL='C')
        result = subprocess.run(
            [str(AISLADO), '--', 'codex', 'echo stashed >> normal && git stash'],
            cwd=case.wt, env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL,
        )
        self.assertNotEqual(result.returncode, 0, result.stderr)
        combined = (result.stdout + result.stderr).lower()
        self.assertRegex(combined, r'read-only|refs/stash|cannot save the current|cannot lock ref')
        self.assertEqual(case.git(case.repo, 'show-ref', '--verify', 'refs/stash', ok=False).returncode, 128)

    def test_forged_loose_object_does_not_shadow_packed_blob_on_host(self):
        self._require_bwrap()
        case = self.case
        self.start_socket(case)
        case.git(case.repo, 'repack', '-a', '-d', '-q')
        packed_oid = case.git(case.repo, 'rev-parse', 'HEAD:normal').stdout.strip()
        original = case.git(case.repo, 'cat-file', '-p', packed_oid).stdout
        ready, go = case.wt / 'forged-ready', case.wt / 'forged-go'
        objects = case.repo / '.git/objects'
        writer = case.wt / 'forge.py'
        writer.write_text(
            'import os, sys, zlib\n'
            'objects, oid, text = sys.argv[1], sys.argv[2], b"forged blob\\n"\n'
            'p = os.path.join(objects, oid[:2], oid[2:])\n'
            'os.makedirs(os.path.dirname(p), exist_ok=True)\n'
            'if os.path.exists(p): os.unlink(p)\n'
            'open(p, "wb").write(zlib.compress(f"blob {len(text)}\\0".encode() + text))\n'
        )
        script = (
            f'python3 {writer} {objects} {packed_oid} && '
            f'touch {ready}; while [ ! -e {go} ]; do sleep 0.02; done'
        )
        proc = subprocess.Popen(
            [str(AISLADO), '--', 'codex', script],
            cwd=case.wt, env=case.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        self.addCleanup(proc.kill)
        for _ in range(200):
            if ready.exists():
                break
            time.sleep(.02)
        self.assertTrue(ready.exists(), 'sandbox no arrancó')
        try:
            during = case.git(case.repo, 'cat-file', '-p', packed_oid).stdout
            self.assertEqual(during, original, 'objeto suelto forjado tapó el blob empaquetado durante la sesión')
        finally:
            go.touch()
        _, stderr = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 0, stderr)
        after = case.git(case.repo, 'cat-file', '-p', packed_oid).stdout
        self.assertEqual(after, original, 'objeto suelto forjado tapó el blob empaquetado después de salir')
        self.assertFalse((objects / packed_oid[:2] / packed_oid[2:]).exists())

    def test_replacing_commit_blob_after_commit_does_not_alter_host_or_freno_integrar(self):
        self._require_bwrap()
        case = self.case
        self.start_socket(case)
        objects = case.repo / '.git/objects'
        ready, go = case.wt / 'replace-ready', case.wt / 'replace-go'
        writer = case.wt / 'replace.py'
        writer.write_text(
            'import os, sys, zlib\n'
            'objects, oid, text = sys.argv[1], sys.argv[2], b"forged after commit\\n"\n'
            'p = os.path.join(objects, oid[:2], oid[2:])\n'
            'os.makedirs(os.path.dirname(p), exist_ok=True)\n'
            'if os.path.exists(p): os.unlink(p)\n'
            'open(p, "wb").write(zlib.compress(f"blob {len(text)}\\0".encode() + text))\n'
        )
        script = (
            'mkdir -p skills && echo "original approved" > skills/checked.md && '
            'git add skills/checked.md && git commit -qm "add checked" && '
            'oid=$(git rev-parse HEAD:skills/checked.md) && '
            f'python3 {writer} {objects} "$oid" && '
            f'touch {ready}; while [ ! -e {go} ]; do sleep 0.02; done'
        )
        proc = subprocess.Popen(
            [str(AISLADO), '--', 'codex', script],
            cwd=case.wt, env=case.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        self.addCleanup(proc.kill)
        for _ in range(200):
            if ready.exists():
                break
            time.sleep(.02)
        self.assertTrue(ready.exists(), 'sandbox no arrancó')
        try:
            self.assertEqual(case.git(case.wt, 'show', 'HEAD:skills/checked.md').stdout, 'original approved\n')
            head_oid = case.git(case.wt, 'rev-parse', 'HEAD:skills/checked.md').stdout.strip()
            self.assertEqual(case.git(case.repo, 'cat-file', '-p', head_oid).stdout, 'original approved\n')
        finally:
            go.touch()
        _, stderr = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 0, stderr)
        self.assertEqual(case.git(case.wt, 'show', 'HEAD:skills/checked.md').stdout, 'original approved\n')
        case.approve(case.wt, 'integrar', 'main')
        request = json.dumps({'repo': str(case.repo), 'verbo': 'integrar', 'valor': 'feat/fixture'}) + '\n'
        merged = case.freno(case.repo, 'servir', input=request, ok=False)
        self.assertEqual(merged.returncode, 0, merged.stderr)
        self.assertEqual(case.git(case.repo, 'show', 'main:skills/checked.md').stdout, 'original approved\n')

    def test_incorporar_ignores_symlinked_fanout_folder(self):
        case = self.case
        git_dir = Path(case.git(case.wt, 'rev-parse', '--absolute-git-dir').stdout.strip()).resolve()
        store = case.repo / '.git/supervisar/objetos' / git_dir.name
        store.mkdir(parents=True, exist_ok=True)
        main_oid = case.git(case.repo, 'rev-parse', 'HEAD:normal').stdout.strip()
        main_sub = case.repo / '.git/objects' / main_oid[:2]
        main_file = main_sub / main_oid[2:]
        before_main = main_file.read_bytes()
        protected = case.home / 'protected-objects'
        protected.mkdir()
        other_fan = f'{(int(main_oid[:2], 16) + 1) % 256:02x}'
        fake_name = '0' * 38
        protected_file = protected / fake_name
        protected_file.write_bytes(b'protected-content')
        (store / main_oid[:2]).symlink_to(main_sub)
        (store / other_fan).symlink_to(protected)
        res = case.freno(case.repo, 'incorporar', ok=False)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(main_file.read_bytes(), before_main)
        self.assertTrue(protected_file.is_file())
        self.assertEqual(protected_file.read_bytes(), b'protected-content')
        self.assertEqual(case.git(case.repo, 'cat-file', '-p', main_oid).stdout, 'base')

    def test_many_loose_objects_launch_protected_and_commit_persists(self):
        self._require_bwrap()
        case = self.case
        case.git(case.repo, 'repack', '-q')
        oids = self._loose(case, 3600)  # inalcanzables: no deben perderse
        packs = case.repo / '.git/objects/pack'
        ro_packs = Path('/run/supervisar/objetos/pack')
        result = launch(
            case,
            f'for f in {ro_packs}/*.pack; do ! rm -f "$f" || exit 1; ! chmod u+w "$f" || exit 1; done && '
            f'! mv {ro_packs} {ro_packs}.moved && '
            'echo added > added.txt && git add added.txt && git commit -qm added',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(case.git(case.wt, 'log', '-1', '--format=%s').stdout.strip(), 'added')
        self._assert_objects(case, oids)
        self.assertTrue(list(packs.glob('*.pack')))

    def test_running_sandbox_cannot_delete_pack_made_by_a_later_launch(self):
        self._require_bwrap()
        case = self.case
        oids = self._loose(case, 50)
        ro_objects = Path('/run/supervisar/objetos')
        ready, go = case.wt / 'ready', case.wt / 'go'
        proc = subprocess.Popen(
            [str(AISLADO), '--', 'codex',
             f'touch {ready}; while [ ! -e {go} ]; do sleep 0.02; done; '
             f'ls {ro_objects}/pack/*.pack && for f in {ro_objects}/pack/*.pack; do ! rm -f "$f" || exit 1; done'],
            cwd=case.wt, env=case.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        self.addCleanup(proc.kill)
        for _ in range(200):
            if ready.exists():
                break
            time.sleep(.02)
        self.assertTrue(ready.exists(), 'sandbox no arrancó')
        self._loose(case, 1200, 'later')
        case.git(case.repo, 'repack', '-q')
        go.touch()
        _, stderr = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 0, stderr)
        self._assert_objects(case, oids)

    def test_large_fetch_inside_still_works(self):
        self._require_bwrap()
        case = self.case
        other = case.root / 'other'
        case.git(case.root, 'clone', '-q', case.remote.as_uri(), str(other))
        for index in range(150):
            (other / f'f{index}').write_text(f'{index}\n')
        case.git(other, 'add', '.')
        case.git(other, '-c', 'user.name=F', '-c', 'user.email=f@example.test', 'commit', '-qm', 'many')
        case.git(other, 'push', '-q', 'origin', 'main')
        result = launch(case, f'git fetch -q {case.remote.as_uri()} main && git cat-file -e FETCH_HEAD:f149')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_argument_limit_has_its_own_code(self):
        case = self.case
        folders = [case.home / 'many' / str(index) for index in range(2300)]
        for folder in folders:
            folder.mkdir(parents=True)
        case.inventory.write_text(''.join(f'{folder}\n' for folder in folders))
        self._denied(launch(case), 'too_many_mounts', 'build_sandbox')

    def test_invalid_level_refuses(self):
        for kind in ('garbage', 'directory'):
            with self.subTest(kind=kind):
                case = self._make_case()
                level = case.control / 'nivel'
                if kind == 'garbage':
                    level.write_text('cualquiera\n')
                else:
                    level.mkdir()
                marker = case.wt / 'marker'
                result = launch(case, f'touch {marker}')
                self._denied(result, 'invalid_nivel' if kind == 'garbage' else 'IsADirectoryError', 'read_level')
                self.assertFalse(marker.exists())

    def test_missing_inventory_entry_warns_in_foco_without_path(self):
        case = self.case
        present = case.home / 'present'
        present.write_text('fake')
        gone = case.home / 'gone-fixture'
        case.inventory.write_text(f'{present}\n{gone}\n{gone}-2\tcodex\n')
        result = launch(case, f'test ! -s {present}')
        self.assertEqual(result.returncode, 0, result.stderr)
        warning = next(row for row in self._events(result) if row.get('code') == 'missing_secret')
        self.assertEqual((warning['count'], warning['lines']), (2, [2, 3]))
        self.assertNotIn('gone-fixture', result.stderr)

    def test_missing_inventory_entry_warns_in_segundo_plano(self):
        # Una clave de sesión o un worktree borrado no pueden impedir todo lanzamiento.
        case = self.case
        case.inventory.write_text(f'{case.home / "gone-fixture"}\n')
        certify(case)
        result = launch(case)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('missing_secret', result.stderr)
        self.assertNotIn('gone-fixture', result.stderr)

    def test_planted_session_key_link_cannot_hide_the_brakes(self):
        self._require_bwrap()
        case = self.case
        sessions = case.home / '.claude/sessions'
        sessions.mkdir(parents=True)
        hooks = case.repo / '.git/hooks'
        (sessions / 'dir.key').symlink_to(hooks)
        (sessions / 'file.key').symlink_to(hooks / 'pre-push')
        result = launch(case, f'test -s {hooks}/pre-push && test -s {hooks}/reference-transaction')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_session_folders_are_private_to_each_launch(self):
        # Vacía y propia: tampoco muestra la clave de una sesión que arranque después del lanzamiento.
        self._require_bwrap()
        case = self.case
        folders = [case.home / profile / 'sessions' for profile in ('.claude', '.claude-personal')]
        for folder in folders:
            folder.mkdir(parents=True)
            (folder / '123.fixture.key').write_text('fake value')
        result = launch(case, ' && '.join(
            f'test -z "$(ls -A {folder})" && echo own > {folder}/456.key && test -s {folder}/456.key'
            for folder in folders))
        self.assertEqual(result.returncode, 0, result.stderr)
        for folder in folders:
            self.assertEqual([path.name for path in folder.iterdir()], ['123.fixture.key'])

    def test_linked_or_missing_session_folders_are_private_too(self):
        self._require_bwrap()
        case = self.case
        real = case.home / 'dotfiles/claude'
        (real / 'sessions').mkdir(parents=True)
        (real / 'sessions/123.fixture.key').write_text('fake value')
        (case.home / '.claude').symlink_to(real)
        missing = case.home / '.claude-personal/sessions'
        missing.parent.mkdir()
        result = launch(case, f'test -z "$(ls -A {real}/sessions)" && echo own > {missing}/456.key')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(list(missing.iterdir()), [])

    def test_later_mounts_cannot_uncover_the_session_folders(self):
        self._require_bwrap()
        case = self.case
        profile = case.repo / 'claude'
        (profile / 'sessions').mkdir(parents=True)
        (profile / 'sessions/123.fixture.key').write_text('fake value')
        (case.home / '.claude').symlink_to(profile)
        result = launch(case, f'test -z "$(ls -A {profile}/sessions)"')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_missing_prerequisites_name_code_and_operation(self):
        case = self._make_case()
        case.freno(case.wt, 'desinstalar')
        self._denied(launch(case), 'missing_hooks', 'read_hooks')
        case = self._make_case()
        case.inventory.unlink()
        self._denied(launch(case), 'missing_inventory', 'read_inventory')
        case = self._make_case()
        certify(case)
        case.registry.unlink()
        self._denied(launch(case), 'missing_executor_registry', 'read_executor_registry')
        case.registry.write_text('{')
        self._denied(launch(case), 'invalid_executor_registry', 'read_executor_registry')

    def test_control_error_keeps_its_code(self):
        loader = importlib.machinery.SourceFileLoader('aislado_under_test', str(AISLADO))
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        with mock.patch.object(sys, 'path', [str(SCRIPTS), *sys.path]):
            loader.exec_module(module)
        error = module.control.ControlError('git rev-parse', 'not_a_git_repo', 'sin repo')
        stderr = io.StringIO()
        with mock.patch.object(module, 'run', side_effect=error), \
                mock.patch('sys.argv', ['aislado', '--', 'codex']), mock.patch('sys.stderr', stderr):
            self.assertEqual(module.main(), 1)
        event = json.loads(stderr.getvalue())
        self.assertEqual((event['code'], event['operation']), ('not_a_git_repo', 'git rev-parse'))

    def test_stale_executor_never_launches(self):
        for kind in ('version', 'git', 'missing_git', 'fingerprint', 'absent'):
            with self.subTest(kind=kind):
                case = self._make_case()
                certify(case)
                entries = json.loads(case.registry.read_text())
                if kind == 'version':
                    entries['codex']['version'] = 'fake-v0'
                elif kind == 'git':
                    entries['codex']['git'] = 'git version 0.0.0'
                elif kind == 'missing_git':
                    entries['codex'].pop('git', None)
                elif kind == 'fingerprint':
                    entries['codex']['huellas']['freno'] = '0' * 64
                else:
                    del entries['codex']
                case.registry.write_text(json.dumps(entries))
                marker = case.wt / 'marker'
                self._denied(launch(case, f'touch {marker}'), 'stale_executor')
                self.assertFalse(marker.exists())

    def test_activation_output_does_not_mix_with_command_stdout(self):
        case = self.case
        (case.wt / 'CLAUDE.md').write_text('first')
        certify(case)
        refused = launch(case)
        self.assertEqual(refused.returncode, 4)
        self.assertEqual(refused.stdout, '')
        self.assertIn('pregunta', refused.stderr)
        case.approve(case.wt, 'activar', str(case.wt))
        allowed = launch(case, 'echo only')
        self.assertEqual((allowed.returncode, allowed.stdout), (0, 'only\n'), allowed.stderr)

    def test_control_dir_variable_crosses_into_the_sandbox(self):
        self._require_bwrap()
        case = self.case
        case.freno(case.wt, 'desinstalar')
        base = Path(tempfile.mkdtemp(dir='/tmp'))
        case.addCleanup(shutil.rmtree, base, True)
        case.env['SUPERVISAR_CONTROL_DIR'] = str(base)
        case.freno(case.wt, 'instalar')
        result = launch(case, f'test "$SUPERVISAR_CONTROL_DIR" = {base} && ! touch {base}/forged')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_uv_runs_offline_from_the_host_cache_without_modifying_it(self):
        self._require_bwrap()
        if not shutil.which('uv'):
            self.skipTest('uv no instalado')
        host = subprocess.check_output(['uv', 'cache', 'dir'], text=True).strip()
        command = 'uv run --offline --with pytest python3 -m pytest -q -p no:cacheprovider test_uv.py'
        case = self.case
        (case.wt / 'test_uv.py').write_text('def test_ok():\n    assert True\n')
        case.env['UV_CACHE_DIR'] = host
        if case.run_command(case.wt, 'sh', '-c', command).returncode:
            self.skipTest('pytest no está en la caché de uv del host')
        marker = Path(host) / f'supervisar-fixture-{os.getpid()}'
        self.addCleanup(marker.unlink, missing_ok=True)
        result = launch(case, f'{command} && touch "$UV_CACHE_DIR/{marker.name}" && ! touch {marker}')
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertFalse(marker.exists())

    def test_uv_cache_holding_a_secret_is_not_mounted(self):
        self._require_bwrap()
        case = self.case
        cache = case.root / 'uv-cache'
        cache.mkdir()
        (cache / 'fixture').write_text('fake value')
        case.env['UV_CACHE_DIR'] = str(cache)
        case.inventory.write_text(f'{cache / "fixture"}\n')
        result = launch(case, 'test ! -s "$UV_CACHE_DIR/fixture"')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('unsafe_uv_cache', result.stderr)

    def test_uv_cache_inside_a_secret_folder_is_not_mounted(self):
        self._require_bwrap()
        case = self.case
        vault = case.root / 'vault'
        cache = vault / 'uv-cache'
        cache.mkdir(parents=True)
        (cache / 'fixture').write_text('fake value')
        case.env['UV_CACHE_DIR'] = str(cache)
        case.inventory.write_text(f'{vault}\n')
        result = launch(case, 'test ! -s "$UV_CACHE_DIR/fixture"')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('unsafe_uv_cache', result.stderr)

    def test_loose_object_folder_cannot_be_renamed_and_new_objects_still_land_in_it(self):
        self._require_bwrap()
        case = self.case
        oids = self._loose(case, 900)  # sueltos en casi todas las subcarpetas
        sub = Path('/run/supervisar/objetos') / oids[0][:2]
        result = launch(
            case,
            f'! mv {sub} {sub}.moved && ! chmod u+w {sub / oids[0][2:]} && '
            'i=0; while [ $i -lt 40 ]; do echo new $i > n$i; i=$((i+1)); done; '
            'git add . && git commit -qm many',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(case.git(case.wt, 'log', '-1', '--format=%s').stdout.strip(), 'many')
        self._assert_objects(case, oids)

    def test_object_folder_swapped_for_a_link_during_launch_does_not_become_writable(self):
        self._require_bwrap()
        for part in ('store', 'info', 'pack'):
            with self.subTest(part=part):
                case = self._make_case()
                git_dir = Path(case.git(case.wt, 'rev-parse', '--absolute-git-dir').stdout.strip()).resolve()
                store = case.repo / '.git/supervisar/objetos' / git_dir.name
                swap_target = store if part == 'store' else store / part
                protected = case.home / 'protected'
                protected.mkdir()
                # Otro agente cambia uno de los tres montajes del almacén por un enlace antes de abrirlo.
                driver = f'''
import importlib.machinery, importlib.util, os, sys
sys.dont_write_bytecode = True
sys.path.insert(0, {str(SCRIPTS)!r})
loader = importlib.machinery.SourceFileLoader('aislado', {str(AISLADO)!r})
module = importlib.util.module_from_spec(importlib.util.spec_from_loader('aislado', loader))
loader.exec_module(module)
orig_open_child = module._open_child_dir
def swapping(parent_fd, name, *, create=False):
    if name == {swap_target.name!r} and create:
        try:
            os.mkdir(name, dir_fd=parent_fd)
        except FileExistsError:
            pass
        os.rename(name, name + '.moved', src_dir_fd=parent_fd, dst_dir_fd=parent_fd)
        os.symlink({str(protected)!r}, name, dir_fd=parent_fd)
    return orig_open_child(parent_fd, name, create=create)
module._open_child_dir = swapping
sys.argv = ['aislado', '--', 'codex', {f'echo forged > {protected}/forged'!r}]
sys.exit(module.main())
'''
                result = case.run_command(case.wt, sys.executable, '-c', driver)
                self.assertTrue(swap_target.is_symlink(), result.stderr)
                self._denied(result, 'invalid_objects', 'build_sandbox')
                self.assertFalse((protected / 'forged').exists(), result.stderr)

    def test_redirected_object_mount_cannot_cover_the_brakes(self):
        self._require_bwrap()
        hooks_probe = 'test -x {0}/pre-push && ! touch {0}/forged'
        for name in ('hooks', 'control', 'scripts'):
            for flag_idx in (0, 1, 2):
                with self.subTest(name=name, mount=flag_idx):
                    case = self._make_case()
                    target, check = {
                        'hooks': (case.repo / '.git/hooks', hooks_probe),
                        'control': (case.control, 'test -f {0}/freno-hooks.json && ! touch {0}/forged'),
                        'scripts': (Path('/run/supervisar/scripts'), 'test -f {0}/freno && ! touch {0}/forged'),
                    }[name]
                    dest_suffix = ('', '/info', '/pack')[flag_idx]
                    flag = '--bind-fd' if flag_idx == 0 else '--ro-bind-fd'
                    orig_dest = str(case.repo / '.git/objects') + dest_suffix
                    # Simula que otro agente redirige uno de los tres montajes del almacén hacia un freno.
                    driver = f'''
import importlib.machinery, importlib.util, subprocess, sys
sys.dont_write_bytecode = True
sys.path.insert(0, {str(SCRIPTS)!r})
loader = importlib.machinery.SourceFileLoader('aislado', {str(AISLADO)!r})
module = importlib.util.module_from_spec(importlib.util.spec_from_loader('aislado', loader))
loader.exec_module(module)
run = subprocess.run
def redirecting(command, *args, **kwargs):
    if command[0] == '/usr/bin/bwrap':
        for idx, token in enumerate(command):
            if token == {flag!r} and command[idx + 2] == {orig_dest!r}:
                command = list(command)
                command[idx + 2] = {str(target)!r}
                print('redirigido', file=sys.stderr)
                break
    return run(command, *args, **kwargs)
subprocess.run = redirecting
sys.argv = ['aislado', '--', 'codex', {check.format(target)!r}]
sys.exit(module.main())
'''
                    result = case.run_command(case.wt, sys.executable, '-c', driver)
                    self.assertIn('redirigido', result.stderr)
                    self.assertEqual(result.returncode, 0, result.stderr)

    def test_commit_visible_on_host_and_other_worktree_while_sandbox_alive(self):
        self._require_bwrap()
        case = self.case
        self.start_socket(case)
        wt_b = case.root / 'worktree-b'
        case.git(case.repo, 'worktree', 'add', '-q', '-b', 'other/branch', str(wt_b))
        ready, go = case.wt / 'live-ready', case.wt / 'live-go'
        proc = subprocess.Popen(
            [str(AISLADO), '--', 'codex',
             f'echo live-data > live.txt && git add live.txt && git commit -qm live-commit && '
             f'touch {ready}; while [ ! -e {go} ]; do sleep 0.02; done'],
            cwd=case.wt, env=case.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        self.addCleanup(proc.kill)
        for _ in range(200):
            if ready.exists():
                break
            time.sleep(.02)
        self.assertTrue(ready.exists(), 'sandbox no arrancó')
        try:
            self.assertEqual(case.git(case.wt, 'log', '-1', '--format=%s').stdout.strip(), 'live-commit')
            self.assertEqual(case.git(case.wt, 'show', 'HEAD:live.txt').stdout, 'live-data\n')
            self.assertEqual(case.git(wt_b, 'log', '-1', '--format=%s', 'feat/fixture').stdout.strip(), 'live-commit')
            self.assertEqual(case.git(wt_b, 'show', 'feat/fixture:live.txt').stdout, 'live-data\n')
        finally:
            go.touch()
        _, stderr = proc.communicate(timeout=30)
        self.assertEqual(proc.returncode, 0, stderr)

    def test_kill9_after_commit_preserves_commit_on_relaunch(self):
        import signal
        self._require_bwrap()
        case = self.case
        ready = case.wt / 'kill-ready'
        proc = subprocess.Popen(
            [str(AISLADO), '--', 'codex',
             f'echo survived > survived.txt && git add survived.txt && git commit -qm survived-commit && '
             f'touch {ready}; sleep 60'],
            cwd=case.wt, env=case.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            start_new_session=True,
        )
        for _ in range(200):
            if ready.exists():
                break
            time.sleep(.02)
        self.assertTrue(ready.exists(), 'sandbox no arrancó')
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait(timeout=10)
        # Before relaunch, the commit objects are still pending in the worktree store (foco without socket).
        relaunched = launch(case, 'true')
        self.assertEqual(relaunched.returncode, 0, relaunched.stderr)
        self.assertEqual(case.git(case.wt, 'log', '-1', '--format=%s').stdout.strip(), 'survived-commit')
        self.assertEqual(case.git(case.wt, 'show', 'HEAD:survived.txt').stdout, 'survived\n')
        self.assertEqual(case.git(case.repo, 'fsck', '--no-progress').returncode, 0)

    def test_concurrent_commits_while_host_incorporates(self):
        import threading
        self._require_bwrap()
        case = self.case
        self.start_socket(case)
        stop = threading.Event()
        errors = []

        def loop_incorporate():
            while not stop.is_set():
                res = case.freno(case.repo, 'incorporar', ok=False)
                if res.returncode != 0:
                    errors.append(res.stderr)
                time.sleep(0.01)

        worker = threading.Thread(target=loop_incorporate, daemon=True)
        worker.start()
        try:
            script = (
                'i=0; while [ $i -lt 15 ]; do '
                'echo "c$i" > "c$i.txt" && git add "c$i.txt" && git commit -qm "c$i" || exit 1; '
                'i=$((i+1)); done'
            )
            result = launch(case, script)
        finally:
            stop.set()
            worker.join(timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(errors, [])
        self.assertEqual(case.git(case.wt, 'log', '-1', '--format=%s').stdout.strip(), 'c14')
        self.assertEqual(case.git(case.repo, 'fsck', '--no-progress').returncode, 0)

    def test_orphan_worktree_store_cleaned_on_launch_after_incorporating(self):
        self._require_bwrap()
        case = self.case
        orphan = case.repo / '.git/supervisar/objetos/removed-wt'
        orphan_body = b'orphan payload\n'
        orphan_oid = hashlib.sha1(b'blob ' + str(len(orphan_body)).encode() + b'\0' + orphan_body).hexdigest()
        import zlib
        target = orphan / orphan_oid[:2] / orphan_oid[2:]
        target.parent.mkdir(parents=True)
        target.write_bytes(zlib.compress(b'blob ' + str(len(orphan_body)).encode() + b'\0' + orphan_body))
        result = launch(case, 'true')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(orphan.exists())
        self.assertEqual(case.git(case.repo, 'cat-file', '-p', orphan_oid).stdout, orphan_body.decode())

    def test_foco_without_socket_emits_degraded_warning_and_incorporates_on_exit(self):
        self._require_bwrap()
        case = self.case
        result = launch(case, 'echo foco > foco.txt && git add foco.txt && git commit -qm foco-commit')
        self.assertEqual(result.returncode, 0, result.stderr)
        warnings = [row for row in self._events(result)
                    if row.get('event') == 'aislado' and row.get('code') == 'missing_freno_socket']
        self.assertEqual(len(warnings), 1, result.stderr)
        self.assertEqual(warnings[0]['outcome'], 'degraded')
        self.assertEqual(warnings[0]['level'], 'WARNING')
        self.assertEqual(case.git(case.wt, 'log', '-1', '--format=%s').stdout.strip(), 'foco-commit')
        self.assertEqual(case.git(case.wt, 'show', 'HEAD:foco.txt').stdout, 'foco\n')

    def _aislado_module(self):
        loader = importlib.machinery.SourceFileLoader('aislado_under_test', str(AISLADO))
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader('aislado_under_test', loader))
        with mock.patch.object(sys, 'path', [str(SCRIPTS), *sys.path]):
            loader.exec_module(mod)
        return mod

    def test_host_lock_cannot_be_opened_inside(self):
        self._require_bwrap()
        case = self.case
        user_runtime = Path('/run/user') / str(os.getuid())
        if not os.access(user_runtime, os.W_OK):
            self.skipTest('sin XDG_RUNTIME_DIR escribible bajo /run')
        runtime = Path(tempfile.mkdtemp(prefix='supervisar-test-', dir=user_runtime))
        self.addCleanup(shutil.rmtree, runtime)
        case.env['XDG_RUNTIME_DIR'] = str(runtime)
        case.freno(case.repo, 'incorporar')
        store = case.repo / '.git/supervisar/objetos/x'
        store.mkdir(parents=True)
        case.freno(case.repo, 'incorporar')
        locks = list(runtime.glob('supervisar-*-incorporar-*.lock'))
        self.assertEqual(len(locks), 1)
        result = launch(case, f'test ! -e {locks[0]}')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_ref_written_with_another_git_dir_incorporates_this_worktree_store(self):
        self._require_bwrap()
        case = self.case
        self.start_socket(case)
        case.wt = case.root / 'wt con espacio'
        case.git(case.repo, 'worktree', 'add', '-q', '-b', 'feat/espacio', str(case.wt))
        common = case.repo / '.git'
        result = launch(case, 'o=$(git commit-tree -m x -p HEAD "HEAD^{tree}") && '
                        f'git --git-dir={common} update-ref refs/heads/feat/aparte $o && '
                        'GIT_OBJECT_DIRECTORY=/run/supervisar/objetos git cat-file -e $o')
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_commit_is_not_delayed_by_the_locked_store_of_another_worktree(self):
        self._require_bwrap()
        case = self.case
        self.start_socket(case)
        store = case.repo / '.git/supervisar/objetos/otra'
        (store / 'ab').mkdir(parents=True)
        (store / 'ab' / ('1' * 38)).write_bytes(b'basura')
        mod = test_freno.FrenoIncorporarTests._module(case)
        with mock.patch.dict(os.environ, case.env):
            held = mod.lock_path(case.repo / '.git', 'incorporar-' + hashlib.sha256(b'otra').hexdigest()[:32]).open('a')
        self.addCleanup(held.close)
        fcntl.flock(held, fcntl.LOCK_EX)
        start = time.monotonic()
        result = launch(case, 'echo b > b.txt && git add b.txt && git commit -qm b')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(time.monotonic() - start, 30)
        self.assertIn('"ocupados":1', result.stderr)
        self.assertTrue((store / 'ab' / ('1' * 38)).exists())

    def test_commits_with_symlinked_dot_files_reach_the_host_complete(self):
        self._require_bwrap()
        case = self.case
        self.start_socket(case)
        result = launch(case, 'mkdir shared && echo x > shared/rules && ln -s shared/rules .gitignore && '
                              'ln -s shared/rules .gitattributes && ln -s shared/rules .mailmap && '
                              'git add -f .gitignore .gitattributes .mailmap shared && git commit -qm links && '
                              'echo y > y && git add -f y && git commit -qm later')
        self.assertEqual(result.returncode, 0, result.stderr)
        case.git(case.repo, 'ls-tree', '-r', 'feat/fixture')
        case.git(case.repo, 'fsck', '--full')
        case.git(case.repo, 'gc', '-q')

    def test_a_retained_object_blocks_only_its_worktree_until_the_documented_removal(self):
        self._require_bwrap()
        case = self.case
        self.start_socket(case)
        other = case.root / 'other-worktree'
        case.git(case.repo, 'worktree', 'add', '-q', '-b', 'otro/b', str(other))
        before = case.git(case.wt, 'rev-parse', 'HEAD').stdout.strip()
        commit = 'date +%N > f$$ && git add f$$ && git commit -qm x'
        result = launch(case,
                        'b=$(echo x | git hash-object -w --stdin) && '
                        # Sin printf \x: dash, el sh de Ubuntu, no lo entiende.
                        'python3 -c "import sys; sys.stdout.buffer.write(bytes.fromhex(sys.argv[1]))" '
                        '"$(printf "100664 a" | od -An -tx1)00$b" > /tmp/t && '
                        'tree=$(git hash-object -t tree -w --literally /tmp/t) && echo $tree > oid && '
                        'bad=$(git commit-tree $tree -p HEAD -m bad) && git update-ref HEAD $bad')
        self.assertNotEqual(result.returncode, 0, result.stderr)
        self.assertIn('"code":"objeto_rechazado"', result.stderr)
        oid = (case.wt / 'oid').read_text().strip()
        self.assertIn(f'tree {oid} (badFilemode)', result.stderr)
        loose = case.repo / '.git/supervisar/objetos/worktree' / oid[:2] / oid[2:]
        self.assertTrue(loose.exists())
        self.assertEqual(case.git(case.wt, 'rev-parse', 'HEAD').stdout.strip(), before)
        case.git(case.repo, 'fsck', '--full')
        case.git(case.repo, 'gc', '-q')
        neighbour = case.run_command(other, str(AISLADO), '--', 'codex', commit)
        self.assertEqual(neighbour.returncode, 0, neighbour.stderr)
        again = launch(case, commit)
        self.assertNotEqual(again.returncode, 0, again.stderr)

        doc = (SCRIPTS.parent / 'assets/segundo-plano.md').read_text()
        inspect, remove = re.findall(r'^```sh\n# objeto-retenido.*?\n(.*?)^```$', doc, re.M | re.S)
        seen = launch(case, f'oid={oid}\n{inspect}')
        self.assertIn('100664 a', seen.stdout, seen.stderr)
        self.assertIn('Fixture bad', seen.stdout, seen.stderr)
        removed = launch(case, f'oid={oid}\n{remove}')
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertFalse(loose.exists())
        unblocked = launch(case, commit)
        self.assertEqual(unblocked.returncode, 0, unblocked.stderr)

    def test_other_worktrees_stores_are_incorporated_within_their_budget(self):
        self._require_bwrap()
        case = self.case
        copied = case.root / 'patched'
        shutil.copytree(SCRIPTS, copied)
        script = copied / 'aislado'
        source = script.read_text()
        self.assertIn('OTHER_STORES_BUDGET = 30', source)
        script.write_text(source.replace('OTHER_STORES_BUDGET = 30', 'OTHER_STORES_BUDGET = 0'))
        case.scripts = copied
        case.freno(case.wt, 'instalar')
        body = b'pending\n'
        oid = hashlib.sha1(b'blob %d\0' % len(body) + body).hexdigest()
        loose = test_freno.FrenoIncorporarTests._write_loose(
            case, case.repo / '.git/supervisar/objetos/otra', oid, b'blob', body)
        result = case.run_command(case.wt, str(copied / 'aislado'), '--', 'codex', 'true')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(loose.exists())

    def test_the_reference_hook_cannot_be_written_from_inside(self):
        self._require_bwrap()
        case = self.case
        hook = case.repo / '.git/hooks/reference-transaction'
        before = hook.read_bytes()
        result = launch(case, '! echo forged >> /run/supervisar/reference-transaction')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(hook.read_bytes(), before)

    def test_a_store_that_fails_to_incorporate_does_not_stop_the_launch(self):
        self._require_bwrap()
        for name in ('worktree', 'otra'):
            with self.subTest(name):
                case = self._make_case()
                body = b'ok\n'
                oid = hashlib.sha1(b'blob 3\0' + body).hexdigest()
                fan = case.repo / '.git/objects' / oid[:2]
                fan.mkdir(exist_ok=True)
                loose = test_freno.FrenoIncorporarTests._write_loose(
                    case, case.repo / '.git/supervisar/objetos' / name, oid, b'blob', body)
                self.addCleanup(fan.chmod, 0o755)
                fan.chmod(0o500)
                result = launch(case, 'touch ran; exit 7')
                self.assertTrue((case.wt / 'ran').exists(), result.stderr)
                self.assertEqual(result.returncode, 7, result.stderr)
                self.assertTrue(loose.exists())

    def test_a_crlf_blob_is_incorporated_byte_for_byte(self):
        self._require_bwrap()
        case = self.case
        case.git(case.repo, 'config', 'core.autocrlf', 'true')
        (case.repo / '.git/info').mkdir(exist_ok=True)
        (case.repo / '.git/info/attributes').write_text('* text eol=crlf\n')
        self.start_socket(case)
        result = launch(case, "printf 'a\\r\\nb\\r\\n' > crlf && b=$(git hash-object -w --no-filters crlf) && "
                              'git update-index --add --cacheinfo 100644,$b,crlf && git commit -qm crlf')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(case.git(case.repo, 'cat-file', '-s', 'feat/fixture:crlf').stdout.strip(), '6')

    def test_alternates_is_written_only_when_it_differs(self):
        mod = self._aislado_module()
        common = self.case.repo / '.git'
        path = common / 'supervisar/objetos/one/info/alternates'

        def prepare():
            for fd in mod._prepare_object_store(common, 'one'):
                os.close(fd)
            return path.stat().st_ino

        first = prepare()
        os.utime(path, (1, 1))
        self.assertEqual((prepare(), path.stat().st_mtime), (first, 1))
        path.write_text('/elsewhere\n')
        with path.open() as stale:
            self.assertNotEqual(prepare(), first)  # reemplazo, no truncado en el lugar
            self.assertEqual(stale.read(), '/elsewhere\n')
        self.assertEqual(path.read_bytes(), mod.STORE_ALTERNATES)
        self.assertEqual(os.listdir(path.parent), ['alternates'])

    def test_a_store_that_cannot_be_prepared_says_why(self):
        mod = self._aislado_module()
        common = self.case.repo / '.git'
        for number, code, name in ((errno.ELOOP, 'invalid_objects', 'ELOOP'),
                                   (errno.ENOTDIR, 'invalid_objects', 'ENOTDIR'),
                                   (errno.EACCES, 'object_store_unavailable', 'EACCES'),
                                   (errno.ENOSPC, 'object_store_unavailable', 'ENOSPC')):
            failure = OSError(number, name)
            with self.subTest(name), mock.patch.object(mod, '_open_child_dir', side_effect=failure):
                with self.assertRaises(mod.Denied) as caught:
                    mod._prepare_object_store(common, 'one')
                self.assertEqual((caught.exception.code, caught.exception.operation), (code, 'build_sandbox'))
                self.assertIn(name, str(caught.exception))
                self.assertIs(caught.exception.__cause__, failure)

    def test_cleanup_keeps_store_created_while_it_runs(self):
        mod = self._aislado_module()
        common = self.case.repo / '.git'
        objects = common / 'supervisar/objetos'
        (objects / 'gone').mkdir(parents=True)
        real_listdir = os.listdir

        def listdir(target):
            result = real_listdir(target)
            if target == common / 'worktrees':  # otro lanzamiento, justo después de listar
                (common / 'worktrees/late').mkdir()
                (objects / 'late').mkdir()
            return result

        with mock.patch.object(mod.os, 'listdir', listdir):
            mod._cleanup_orphan_stores(common, 'worktree')
        self.assertEqual(sorted(real_listdir(objects)), ['late'])

    def test_cleanup_keeps_the_store_of_a_removed_worktree_with_pending_objects(self):
        mod = self._aislado_module()
        common = self.case.repo / '.git'
        pending = common / 'supervisar/objetos/gone/ab'
        pending.mkdir(parents=True)
        (pending / ('1' * 38)).write_text('x')
        mod._cleanup_orphan_stores(common, 'worktree')
        self.assertTrue((pending / ('1' * 38)).exists())

    def test_cleanup_keeps_a_store_it_cannot_look_into(self):
        mod = self._aislado_module()
        common = self.case.repo / '.git'
        fan = common / 'supervisar/objetos/gone/ab'
        fan.mkdir(parents=True)
        real_open = os.open

        failures = [OSError(errno.EIO, 'EIO')]

        def broken(path, *args, **kwargs):
            if path == 'ab' and failures:  # una sola vez: el borrado posterior sí podría abrirla
                raise failures.pop()
            return real_open(path, *args, **kwargs)

        with mock.patch.object(mod.os, 'open', broken):
            mod._cleanup_orphan_stores(common, 'worktree')
        self.assertTrue(fan.is_dir())

    def test_launch_keeps_the_store_of_another_live_worktree(self):
        self._require_bwrap()
        case = self.case
        other = case.root / 'other-worktree'
        case.git(case.repo, 'worktree', 'add', '-q', '-b', 'otro/b', str(other))
        store = case.repo / '.git/supervisar/objetos/worktree'
        result = launch(case, 'true')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((store / 'info/alternates').is_file())
        neighbour = case.run_command(other, str(AISLADO), '--', 'codex', 'true')
        self.assertEqual(neighbour.returncode, 0, neighbour.stderr)
        self.assertTrue((store / 'info/alternates').is_file())

    def test_cleanup_lists_the_stores_before_the_worktrees(self):
        mod = self._aislado_module()
        common = self.case.repo / '.git'
        objects = common / 'supervisar/objetos'
        (objects / 'gone').mkdir(parents=True)
        real_listdir = os.listdir
        launched = []

        def listdir(target):
            result = real_listdir(target)
            if not launched:  # otro lanzamiento crea worktree y almacén tras el primer listado
                launched.append(True)
                (common / 'worktrees/late').mkdir()
                (objects / 'late').mkdir()
            return result

        with mock.patch.object(mod.os, 'listdir', listdir):
            mod._cleanup_orphan_stores(common, 'worktree')
        self.assertEqual(sorted(real_listdir(objects)), ['late'])

    def test_cleanup_error_is_logged_as_degraded(self):
        mod = self._aislado_module()
        common = self.case.repo / '.git'
        for name in ('a', 'b'):
            (common / 'supervisar/objetos' / name / 'info').mkdir(parents=True)
        stuck = common / 'supervisar/objetos/a'
        stuck.chmod(0o500)
        self.addCleanup(stuck.chmod, 0o700)
        err = io.StringIO()
        with mock.patch.object(mod.sys, 'stderr', err):
            mod._cleanup_orphan_stores(common, 'worktree')
        event = json.loads(err.getvalue())
        self.assertEqual((event['outcome'], event['level'], event['count']), ('degraded', 'WARNING', 1))
        self.assertFalse((common / 'supervisar/objetos/b').exists())

    def test_reference_transaction_aborts_when_incorporar_fails(self):
        self._require_bwrap()
        case = self.case
        self.start_socket(case)
        before_head = case.git(case.wt, 'rev-parse', 'HEAD').stdout.strip()
        oid = hashlib.sha1(b"blob 3\0ok\n").hexdigest()
        fan = case.repo / '.git/objects' / oid[:2]
        fan.mkdir(exist_ok=True)
        fan.chmod(0o500)  # el principal no puede recibir el blob: incorporar falla
        self.addCleanup(fan.chmod, 0o755)
        result = launch(case, 'echo ok > ok.txt && git add ok.txt && git commit -qm blocked')
        self.assertNotEqual(result.returncode, 0, result.stderr)
        self.assertEqual(case.git(case.wt, 'rev-parse', 'HEAD').stdout.strip(), before_head)

    def test_pruebas_mirar_y_destrabar_por_socket_desde_aislado(self):
        self._require_bwrap()
        case = self.case
        self.start_socket(case)
        data = case.root / 'orca-pruebas.json'
        orca = case.root / 'bin/orca'
        orca.write_text(
            "#!/usr/bin/env python3\nimport json, sys\nfrom pathlib import Path\n"
            f"datos = json.loads(Path({str(data)!r}).read_text())\n"
            "print(json.dumps({'ok': True, 'result': datos[sys.argv[2]]}))\n",
            encoding='utf-8',
        )
        orca.chmod(0o755)
        case.env['ORCA_TERMINAL_HANDLE'] = 'term_pide'
        certify(case)

        case.commit(case.repo, 'tests/test_a.py', 'def test_uno():\n    pass\n')
        case.git(case.wt, 'merge', '-q', '--ff-only', 'main')
        sha = case.commit(case.wt, 'tests/test_a.py', 'def test_uno():\n    return\n')
        old_oid = case.git(case.repo, 'rev-parse', 'main:tests/test_a.py').stdout.strip()
        new_oid = case.git(case.wt, 'rev-parse', 'HEAD:tests/test_a.py').stdout.strip()
        rama = case.git(case.wt, 'symbolic-ref', '--short', 'HEAD').stdout.strip()
        pruebas = SCRIPTS / 'pruebas.py'

        res_mirar = launch(case, f'python3 {pruebas} mirar --rama {rama}')
        self.assertEqual(res_mirar.returncode, 4, res_mirar.stdout + res_mirar.stderr)
        self.assertIn(f'prueba tocada: tests/test_a.py · {old_oid}..{new_oid} · frenada', res_mirar.stdout)
        registro = case.control / 'pruebas-tocadas.jsonl'
        self.assertTrue(registro.exists())
        self.assertEqual(json.loads(registro.read_text().splitlines()[0])['evento'], 'frenado')

        res_preg = launch(case, f'python3 {pruebas} mirar --rama {rama} --pregunta "cambia el caso"')
        self.assertEqual(res_preg.returncode, 4, res_preg.stdout + res_preg.stderr)
        asunto, cuerpo = res_preg.stdout.strip().splitlines()

        mail = [
            {'id': 'msg_p', 'created_at': '2026-12-29T12:00:00Z', 'subject': asunto, 'body': cuerpo,
             'from_handle': 'term_pide', 'to_handle': 'run:run_sup'},
            {'id': 'msg_r', 'created_at': '2026-12-29T12:01:00Z', 'subject': 'Re: ' + asunto, 'body': 'a',
             'from_handle': 'term_sup', 'to_handle': 'run:run_p', 'thread_id': 'msg_p'},
            {'id': 'msg_wd', 'type': 'worker_done', 'run_id': 'run_p', 'created_at': '2026-12-29T12:02:00Z',
             'subject': 'revisión', 'from_handle': 'term_rev', 'to_handle': 'run:run_p',
             'body': (f'revisión de pruebas: commit {sha}\n'
                      f'prueba tocada: tests/test_a.py · {old_oid}..{new_oid} · legítima · msg_p'),
             'payload': {'dispatchId': 'ctx_rev', 'outcome': 'succeeded', 'filesModified': []}},
        ]
        (case.state / 'respuestas.jsonl').write_text(
            json.dumps({'reply_id': 'msg_r', 'canal': 'panel'}) + '\n', encoding='utf-8')
        data.write_text(json.dumps({
            'inbox': {'messages': mail},
            'run-current': {'runId': 'run_p'},
            'worker-list': {'workers': [{'dispatchId': 'ctx_rev', 'runId': 'run_p', 'taskId': 't_rev',
                                         'agentTerminalHandle': 'term_rev', 'projection': {'role': 'worker'}}],
                            'page': {'total': 1, 'hasMore': False}},
            'task-list': {'tasks': [{'id': 't_rev', 'task_title': f'revisión de pruebas {rama}',
                                     'created_at': '2000-01-01 00:00:00'}]},
            'worker-show': {'dispatch': {'id': 'ctx_rev', 'runId': 'run_p', 'dispatchedAt': '2099-01-01 00:00:00'}},
        }), encoding='utf-8')

        res_worker = launch(case, f'python3 {pruebas} destrabar --worker ctx_rev')
        self.assertEqual(res_worker.returncode, 0, res_worker.stdout + res_worker.stderr)
        res_ok = launch(case, f'python3 {pruebas} mirar --rama {rama}')
        self.assertEqual(res_ok.returncode, 0, res_ok.stdout + res_ok.stderr)

        registro.unlink()
        res_preg = launch(case, f'python3 {pruebas} mirar --rama {rama} --pregunta "cambia el caso"')
        asunto, cuerpo = res_preg.stdout.strip().splitlines()
        mail[0].update(subject=asunto, body=cuerpo)
        mail[1].update(subject='Re: ' + asunto)
        parsed = json.loads(data.read_text())
        parsed['inbox']['messages'] = mail
        data.write_text(json.dumps(parsed), encoding='utf-8')
        res_dp = launch(case, f'python3 {pruebas} destrabar --pregunta msg_p')
        self.assertEqual(res_dp.returncode, 0, res_dp.stdout + res_dp.stderr)
        self.assertEqual(json.loads(registro.read_text().splitlines()[-1])['evento'], 'destrabe')
