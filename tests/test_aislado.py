import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest

import test_freno
from test_freno import SCRIPTS

AISLADO = SCRIPTS / 'aislado'


def launch(case, command='true'):
    if not AISLADO.exists():
        case.fail('falta el CLI aislado')
    return case.run_command(case.wt, str(AISLADO), '--', 'codex', command)


def certify(case):
    hashes = {name: hashlib.sha256((SCRIPTS / name).read_bytes()).hexdigest()
              for name in ('aislado', 'freno', 'gh', 'git') if (SCRIPTS / name).exists()}
    case.registry.write_text(json.dumps({'codex': {'version': 'fake-v1', 'huellas': hashes}}))
    (case.control / 'nivel').write_text('segundo-plano\n')


class AisladoTests(unittest.TestCase):
    def setUp(self):
        self.case = self._make_case()

    def _make_case(self):
        case = test_freno.FrenoTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.home = Path(case.env['HOME'])
        case.inventory = case.home / '.config/supervisar/secretos'
        case.inventory.parent.mkdir(parents=True)
        case.inventory.write_text('')
        case.inventory.chmod(0o600)
        case.git(case.wt, "branch", "-m", "feat/fixture")
        case.freno(case.wt, 'instalar')
        fake = case.root / 'bin/codex'
        fake.write_text('#!/bin/sh\nif [ "$1" = --version ]; then echo fake-v1; exit; fi\nexec /bin/sh -c "$4"\n')
        fake.chmod(0o755)
        case.registry = case.home / '.local/state/supervisar-control/ejecutores.json'
        case.registry.parent.mkdir(parents=True, exist_ok=True)
        return case

    def start_socket(self, case):
        runtime = case.root / 'runtime'
        runtime.mkdir(exist_ok=True)
        path = runtime / 'supervisar-freno.sock'
        case.env['XDG_RUNTIME_DIR'] = str(runtime)
        service = subprocess.Popen(
            ['systemd-socket-activate', '-a', '--inetd', '-l', str(path),
             '-E', 'HOME', '-E', 'PATH', '-E', 'FAKE_INBOX',
             '-E', 'GIT_CONFIG_NOSYSTEM', '-E', 'GIT_CONFIG_GLOBAL',
             str(case.scripts / 'freno'), 'servir'],
            env=case.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        case.addCleanup(service.wait, 10)
        case.addCleanup(service.terminate)
        for _ in range(100):
            if path.is_socket():
                return
            time.sleep(.01)
        self.fail('socket de prueba no disponible')

    def _require_bwrap(self):
        if not Path('/usr/bin/bwrap').is_file():
            self.skipTest('/usr/bin/bwrap no está instalado')
        probe = subprocess.run(['/usr/bin/bwrap', '--ro-bind', '/', '/', '--', '/bin/true'],
                               capture_output=True, text=True)
        if probe.returncode != 0:
            self.skipTest(f'bwrap no disponible en este entorno: {probe.stderr.strip()}')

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

    def test_only_executor_own_secret_visible(self):
        case = self.case
        own = case.home / 'own'
        other = case.home / 'other'
        own.write_text('fake own')
        other.write_text('fake other')
        case.inventory.write_text(f'{own}\tcodex\n{other}\tclaude\n{case.home / "missing"}\n')
        certify(case)
        result = launch(case, f'test -s {own} && test ! -s {other}')
        self.assertEqual(result.returncode, 0, result.stderr)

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
        pack_file = next((objs / 'pack').glob('pack-*.pack'))
        loose_file = objs / loose_oid[:2] / loose_oid[2:]
        # Wait: commit OID is in objects/ too
        self.assertTrue(loose_file.is_file())
        alternates = objs / 'info/alternates'
        before_pack = pack_file.read_bytes()
        before_loose = loose_file.read_bytes()
        result = launch(
            case,
            f'! echo forged >> {pack_file} && '
            f'! rm -f {pack_file} && '
            f'! echo forged > {loose_file} && '
            f'! rm -f {loose_file} && '
            f'! echo /tmp > {alternates} && '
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
        self.assertTrue((claude / 'sessions/s.json').is_file())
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

    def test_orca_agent_hooks_only_allows_spool_and_metadata(self):
        self._require_bwrap()
        case = self.case
        agent_hooks = case.home / '.config/orca/agent-hooks'
        (agent_hooks / 'hook-metadata').mkdir(parents=True)
        (agent_hooks / 'spool').mkdir(parents=True)
        (agent_hooks / 'endpoint.env').write_text('PORT=1\n')
        (agent_hooks / 'endpoint.curl').write_text('header = "X: 1"\n')
        (agent_hooks / 'agent-identities.db').write_text('db\n')

        result = launch(
            case,
            '! echo evil >> "$HOME/.config/orca/agent-hooks/endpoint.env" && '
            '! echo evil >> "$HOME/.config/orca/agent-hooks/endpoint.curl" && '
            '! echo evil > "$HOME/.config/orca/agent-hooks/agent-identities.db" && '
            '! echo evil > "$HOME/.config/orca/agent-hooks/new.env" && '
            'touch "$HOME/.config/orca/agent-hooks/hook-metadata/pane-1" '
            '"$HOME/.config/orca/agent-hooks/spool/pane-1.jsonl"',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((agent_hooks / 'endpoint.env').read_text(), 'PORT=1\n')
        self.assertEqual((agent_hooks / 'endpoint.curl').read_text(), 'header = "X: 1"\n')
        self.assertEqual((agent_hooks / 'agent-identities.db').read_text(), 'db\n')
        self.assertFalse((agent_hooks / 'new.env').exists())
        self.assertTrue((agent_hooks / 'hook-metadata/pane-1').is_file())
        self.assertTrue((agent_hooks / 'spool/pane-1.jsonl').is_file())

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
        case.registry.write_text(json.dumps({'codex': {'version': 'fake-v1', 'huellas': hashes}}))
        (repo_ctrl / 'nivel').write_text('segundo-plano\n')

        result = launch(
            case,
            f'! echo forged > {ctrl_base / "ejecutores.json"} && '
            f'! echo forged > {ctrl_base / "extra"}',
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(case.registry.read_text())['codex']['version'], 'fake-v1')
        self.assertFalse((ctrl_base / 'extra').exists())
