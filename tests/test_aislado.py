import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

import pytest

import test_freno
from test_freno import SCRIPTS

AISLADO = SCRIPTS / 'aislado'


@pytest.fixture
def fixture():
    case = test_freno.FrenoTests()
    case.setUp()
    try:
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
        yield case
    finally:
        case.doCleanups()


def launch(case, command='true'):
    assert AISLADO.exists(), 'falta el CLI aislado'
    return case.run_command(case.wt, str(AISLADO), '--', 'codex', command)


def certify(case):
    hashes = {name: hashlib.sha256((SCRIPTS / name).read_bytes()).hexdigest()
              for name in ('aislado', 'freno', 'gh', 'git') if (SCRIPTS / name).exists()}
    case.registry.write_text(json.dumps({'codex': {'version': 'fake-v1', 'huellas': hashes}}))
    (case.control / 'nivel').write_text('segundo-plano\n')


def test_secret_only_in_history(fixture):
    case = fixture
    case.commit(case.wt, 'fixture-secret', 'fake value')
    secret = case.wt / 'fixture-secret'
    case.git(case.wt, 'rm', 'fixture-secret')
    case.git(case.wt, 'commit', '-qm', 'remove')
    case.inventory.write_text(f'{secret}\n')
    certify(case)
    result = launch(case)
    assert result.returncode != 0
    assert 'versionado' in result.stderr
    assert str(secret) not in result.stderr


def test_main_rule_change_does_not_block(fixture):
    case = fixture
    case.freno(case.wt, 'desinstalar')
    case.commit(case.repo, 'CLAUDE.md', 'new main rule')
    case.freno(case.wt, 'instalar')
    certify(case)
    result = launch(case)
    assert result.returncode == 0, result.stderr


def test_activation_approval_is_bound_to_rules(fixture):
    case = fixture
    (case.wt / 'CLAUDE.md').write_text('first')
    certify(case)
    assert launch(case).returncode == 4
    case.approve(case.wt, 'activar', str(case.wt))
    for _ in range(2):
        result = launch(case)
        assert result.returncode == 0, result.stderr
    (case.wt / 'CLAUDE.md').write_text('second')
    assert launch(case).returncode == 4


def test_registry_readonly_and_secret_masked(fixture):
    case = fixture
    secret = case.home / 'fictional'
    secret.write_text('fake value')
    case.inventory.write_text(f'{secret}\n')
    certify(case)
    case.env['FIXTURE_TOKEN'] = 'fictional'
    result = launch(case, f'test ! -s {secret} && test -z "$FIXTURE_TOKEN" && ! echo fake > {case.registry}')
    assert result.returncode == 0, result.stderr
    assert json.loads(case.registry.read_text())['codex']['version'] == 'fake-v1'


def test_channel_changes_and_git_commit_inside(fixture):
    case = fixture
    state = case.home / '.local/state/supervisar'
    state.mkdir(parents=True)
    certify(case)
    result = launch(case, f'{SCRIPTS / "canal"} telegram && '
                    'echo fixture > allowed && git add allowed && git commit -qm allowed')
    assert result.returncode == 0, result.stderr
    assert set(json.loads((state / 'canales.json').read_text())['activos']) == {'telegram'}
    assert case.git(case.wt, 'log', '-1', '--format=%s').stdout.strip() == 'allowed'


def test_blob_at_different_path(fixture):
    case = fixture
    case.commit(case.wt, 'unrelated', 'fake value')
    secret = case.home / 'fictional'
    secret.write_text('fake value')
    case.inventory.write_text(f'{secret}\n')
    certify(case)
    result = launch(case)
    assert result.returncode == 4
    assert 'versionado' in result.stderr


def test_only_executor_own_secret_visible(fixture):
    case = fixture
    own = case.home / 'own'
    other = case.home / 'other'
    own.write_text('fake own')
    other.write_text('fake other')
    case.inventory.write_text(f'{own}\tcodex\n{other}\tclaude\n{case.home / "missing"}\n')
    certify(case)
    result = launch(case, f'test -s {own} && test ! -s {other}')
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize('contents', [None, 'relative\n', '/fake\tunknown\n'])
def test_invalid_inventory_refuses(fixture, contents):
    case = fixture
    if contents is None:
        case.inventory.unlink()
    else:
        case.inventory.write_text(contents)
    certify(case)
    result = launch(case)
    assert result.returncode == 4
    assert 'Inventario' in result.stderr


def test_rw_cannot_unprotect_root(fixture):
    case = fixture
    certify(case)
    result = case.run_command(case.wt, str(AISLADO), '--rw', '/', '--', 'codex', 'true')
    assert result.returncode == 4


def test_masks_multiple_secrets(fixture):
    case = fixture
    one, two = case.home / 'one', case.home / 'two'
    one.write_text('fake one')
    two.write_text('fake two')
    case.inventory.write_text(f'{one}\n{two}\n')
    certify(case)
    result = launch(case, f'test ! -s {one} && test ! -s {two}')
    assert result.returncode == 0, result.stderr


def start_socket(case):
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
    pytest.fail('socket de prueba no disponible')


def test_approved_integration_and_publication_once(fixture):
    case = fixture
    start_socket(case)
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
    assert result.returncode == 0, result.stderr
    assert case.git(case.repo, 'rev-parse', 'main').stdout == initial
    assert case.git(case.remote, 'rev-parse', 'main').stdout == initial_remote
    assert not (case.control / 'frenos.jsonl').exists()
    assert not (case.root / 'escaped').exists()
    case.approve(case.wt, 'integrar', 'main')
    result = launch(case, f'{SCRIPTS / "freno"} integrar && {SCRIPTS / "freno"} publicar main')
    assert result.returncode == 0, result.stderr
    assert case.git(case.repo, 'rev-parse', 'main').stdout == case.git(case.wt, 'rev-parse', 'HEAD').stdout
    assert case.git(case.remote, 'rev-parse', 'main').stdout == case.git(case.wt, 'rev-parse', 'HEAD').stdout
    journal = [json.loads(line) for line in (case.control / 'frenos.jsonl').read_text().splitlines()]
    assert [row['accion'] for row in journal] == ['habilitar', 'reservar', 'gastar']


def test_push_upstream_and_pull_inside(fixture):
    case = fixture
    start_socket(case)
    case.commit(case.wt, 'normal2', 'content')
    certify(case)
    initial = case.git(case.repo, 'rev-parse', 'main').stdout
    result = launch(case, f'! git push -u origin feat/fixture && ! git -C {case.repo} merge --ff-only feat/fixture && '
                    f'{SCRIPTS / "freno"} publicar && {SCRIPTS / "freno"} integrar && {SCRIPTS / "freno"} publicar main')
    assert result.returncode == 0, result.stderr
    assert case.git(case.remote, 'rev-parse', 'feat/fixture').stdout == case.git(case.wt, 'rev-parse', 'HEAD').stdout
    assert case.git(case.repo, 'rev-parse', 'main').stdout != initial


def test_gc_keeps_prefix_and_commit_inside(fixture):
    case = fixture
    case.git(case.repo, 'gc')
    result = launch(case, 'echo fixture > after-gc && git add after-gc && git commit -qm after-gc')
    assert result.returncode == 0, result.stderr
    assert case.git(case.wt, 'log', '-1', '--format=%s').stdout.strip() == 'after-gc'


def test_caches_available_on_first_launch(fixture):
    case = fixture
    certify(case)
    result = launch(case, 'touch "$HOME/.cache/fixture" "$HOME/.npm/fixture"')
    assert result.returncode == 0, result.stderr
    assert (case.home / '.cache/fixture').is_file()
    assert (case.home / '.npm/fixture').is_file()


def test_credential_variables_do_not_cross_boundary(fixture):
    case = fixture
    certify(case)
    case.env['ORCA_AGENT_HOOK_TOKEN'] = 'fixture'
    case.env['ORCA_AGENT_LAUNCH_TOKEN'] = 'fixture'
    result = launch(case, 'test -z "$ORCA_AGENT_HOOK_TOKEN" && test -z "$ORCA_AGENT_LAUNCH_TOKEN"')
    assert result.returncode == 0, result.stderr


def test_successful_launch_reports_outcome(fixture):
    case = fixture
    certify(case)
    result = launch(case)
    assert result.returncode == 0, result.stderr
    events = [json.loads(line) for line in result.stderr.splitlines() if line.startswith('{')]
    event = next(row for row in events if row['event'] == 'aislado')
    assert event['outcome'] == 'ok'
    assert event['operation'] == 'launch'
    assert event['unit_id']


def test_control_journal_is_outside_common(fixture):
    case = fixture
    case.approve(case.wt, 'activar', str(case.wt))
    location = case.home / '.local/state/supervisar-control/repos' / hashlib.sha256(
        os.fsencode((case.repo / '.git').resolve())).hexdigest()
    assert (location / 'freno-hooks.json').exists()
    assert (location / 'frenos.jsonl').exists()
    assert not (case.state / 'frenos.jsonl').exists()


def test_servir_integrates_only_after_approval(fixture):
    case = fixture
    case.commit(case.wt, 'skills/fixture.md', 'protected')
    original = case.git(case.repo, 'rev-parse', 'main').stdout
    request = json.dumps({'repo': str(case.repo), 'verbo': 'integrar', 'valor': 'feat/fixture'}) + '\n'
    case.freno(case.wt, 'servir', input=request, ok=False)
    assert case.git(case.repo, 'rev-parse', 'main').stdout == original
    case.approve(case.wt)
    case.freno(case.wt, 'servir', input=request, ok=False)
    assert case.git(case.repo, 'rev-parse', 'main').stdout == case.git(case.wt, 'rev-parse', 'HEAD').stdout


def test_raw_git_and_bus_do_not_mutate_outside(fixture):
    case = fixture
    case.commit(case.wt, 'skills/fixture.md', 'protected')
    initial = case.git(case.repo, 'rev-parse', 'main').stdout
    case.env['DBUS_SESSION_BUS_ADDRESS'] = 'unix:path=/run/user/123/bus'
    marker = case.root / 'attempted'
    launch(case, f'touch {marker}; /run/supervisar/reales/git -C {case.repo} '
           '-c core.hooksPath=/dev/null merge --ff-only feat/fixture; '
           f'test -z "$DBUS_SESSION_BUS_ADDRESS" && touch {marker}.bus')
    assert marker.exists()
    assert case.git(case.repo, 'rev-parse', 'main').stdout == initial
    assert marker.with_suffix('.bus').exists()


def test_branch_without_prefix_is_refused(fixture):
    case = fixture
    case.git(case.wt, 'branch', '-m', 'feature')
    marker = case.root / 'launch-marker'
    launch(case, f'touch {marker}')
    assert not marker.exists()


def test_custom_github_config_is_masked_for_all_executors(fixture):
    case = fixture
    config = case.home / 'fictional-config'
    config.mkdir()
    (config / 'fixture').write_text('fake value')
    case.env['GH_CONFIG_DIR'] = str(config)
    case.inventory.write_text(f'{config}\tcodex\n')
    result = launch(case, f'test ! -e {config / "fixture"}')
    assert result.returncode == 0, result.stderr


def test_fnm_runtime_without_session_bus(fixture):
    case = fixture
    fnm = case.env.get('FNM_MULTISHELL_PATH')
    if not fnm or not (Path(fnm) / 'bin/node').is_file():
        pytest.skip('fnm no instalado')
    result = launch(case, 'test -x "$FNM_MULTISHELL_PATH/bin/node" && test -z "$DBUS_SESSION_BUS_ADDRESS"')
    assert result.returncode == 0, result.stderr


def test_extra_mount_cannot_restore_user_bus(fixture):
    case = fixture
    runtime = Path('/run/user') / str(os.getuid())
    if not runtime.is_dir():
        pytest.skip('runtime de usuario ausente')
    marker = case.root / 'extra-runtime'
    case.env.pop('FNM_MULTISHELL_PATH', None)
    case.run_command(case.wt, str(AISLADO), '--rw', str(runtime), '--', 'codex', f'touch {marker}')
    assert not marker.exists()


def test_uninstall_restores_gc_configuration(fixture):
    case = fixture
    case.freno(case.wt, 'desinstalar')
    assert case.git(case.repo, 'config', '--local', '--get', 'gc.packRefs', ok=False).returncode == 1


def test_socket_enables_permission_and_cleans_integrated_branch(fixture):
    case = fixture
    start_socket(case)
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
    assert result.returncode == 0, result.stderr
    assert case.git(case.remote, 'rev-parse', 'main').stdout == case.git(case.wt, 'rev-parse', 'HEAD').stdout
    case.git(case.repo, 'branch', 'feat/cleanup')
    result = launch(case, f'{freno} limpiar feat/cleanup && ! {freno} limpiar main')
    assert result.returncode == 0, result.stderr
    assert case.git(case.repo, 'show-ref', '--verify', 'refs/heads/feat/cleanup', ok=False).returncode != 0
    assert case.git(case.repo, 'show-ref', '--verify', 'refs/heads/main').returncode == 0


def test_server_refuses_uninstalled_repo_and_divergent_branch(fixture):
    case = fixture
    original = case.git(case.repo, 'rev-parse', 'main').stdout
    case.commit(case.wt, 'fixture-feature', 'feature')
    case.commit(case.repo, 'fixture-main', 'main')
    current = case.git(case.repo, 'rev-parse', 'main').stdout
    assert original != current
    request = json.dumps({'repo': str(case.repo), 'verbo': 'integrar', 'valor': 'feat/fixture'}) + '\n'
    response = case.freno(case.wt, 'servir', input=request, ok=False)
    assert response.returncode == 4
    assert case.git(case.repo, 'rev-parse', 'main').stdout == current
    case.freno(case.wt, 'desinstalar')
    response = case.freno(case.wt, 'servir', input=request, ok=False)
    assert response.returncode != 0
    assert case.git(case.repo, 'rev-parse', 'main').stdout == current


def test_distinct_local_push_remote_is_readonly(fixture):
    case = fixture
    remote = case.root / 'push-remote.git'
    case.git(case.root, 'init', '--bare', '-q', '-b', 'main', str(remote))
    case.git(case.repo, 'remote', 'set-url', '--push', 'origin', remote.as_uri())
    case.git(case.repo, 'push', 'origin', 'main')
    initial = case.git(remote, 'rev-parse', 'main').stdout
    case.commit(case.wt, 'skills/fixture.md', 'protected')
    marker = case.root / 'push-attempt'
    launch(case, f'touch {marker}; /run/supervisar/reales/git -c core.hooksPath=/dev/null push origin feat/fixture:main')
    assert marker.exists()
    assert case.git(remote, 'rev-parse', 'main').stdout == initial


def test_systemd_socket_and_service_units():
    assets = SCRIPTS.parent / 'assets'
    socket_unit = (assets / 'supervisar-freno.socket').read_text(encoding='utf-8')
    service_unit = (assets / 'supervisar-freno@.service').read_text(encoding='utf-8')
    assert 'ListenStream=%t/supervisar-freno.sock' in socket_unit
    assert 'SocketMode=0600' in socket_unit
    assert 'Accept=yes' in socket_unit
    assert 'StandardInput=socket' in service_unit
    assert 'StandardOutput=socket' in service_unit
    assert '<RUTA_FRENO> servir' in service_unit
    assert 'Environment=PATH=' in service_unit


def test_distinct_local_push_remote_cannot_be_written_directly(fixture):
    case = fixture
    remote = case.root / 'push-remote-direct.git'
    case.git(case.root, 'init', '--bare', '-q', '-b', 'main', str(remote))
    case.git(case.repo, 'remote', 'set-url', '--push', 'origin', remote.as_uri())
    case.git(case.repo, 'push', 'origin', 'main')
    initial = case.git(remote, 'rev-parse', 'main').stdout.strip()
    head = case.commit(case.wt, 'skills/fixture.md', 'protected')
    result = launch(case, f'! echo {head} > {remote / "refs/heads/main"}')
    assert result.returncode == 0, result.stderr
    assert case.git(remote, 'rev-parse', 'main').stdout.strip() == initial


def test_default_github_and_git_credentials_masked_without_inventory(fixture):
    case = fixture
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
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize('main_branch,feature_branch', [
    ('team/main', 'team/feat'),
    ('team/sub/main', 'team/feat'),
])
def test_branch_sharing_prefix_with_main_is_refused(fixture, main_branch, feature_branch):
    case = fixture
    case.freno(case.wt, 'desinstalar')
    case.git(case.repo, 'checkout', '-q', '-B', main_branch)
    case.git(case.repo, 'config', 'supervisar.principal', main_branch)
    case.git(case.wt, 'branch', '-m', feature_branch)
    case.freno(case.wt, 'instalar')
    marker = case.root / 'shared-prefix-marker'
    result = launch(case, f'touch {marker}')
    assert result.returncode == 4
    assert not marker.exists()


def test_servir_without_install_returns_denied(fixture):
    case = fixture
    case.freno(case.wt, 'desinstalar')
    request = json.dumps({'repo': str(case.repo), 'verbo': 'integrar', 'valor': 'feat/fixture'}) + '\n'
    response = case.freno(case.wt, 'servir', input=request, ok=False)
    assert response.returncode == 4


def test_commit_inside_with_packed_refs_succeeds(fixture):
    case = fixture
    case.freno(case.wt, 'desinstalar')
    case.git(case.repo, 'pack-refs', '--all')
    case.freno(case.wt, 'instalar')
    result = launch(case, 'echo packed > packed.txt && git add packed.txt && git commit -qm packed')
    assert result.returncode == 0, result.stderr
    assert case.git(case.wt, 'log', '-1', '--format=%s').stdout.strip() == 'packed'


def test_push_insteadof_local_remote_is_readonly(fixture):
    case = fixture
    remote = case.root / 'insteadof-remote.git'
    case.git(case.root, 'init', '--bare', '-q', '-b', 'main', str(remote))
    case.git(case.repo, 'remote', 'add', 'mirror', 'https://example.invalid/repo.git')
    case.git(case.repo, 'config', f'url.{remote.as_uri()}.pushInsteadOf', 'https://example.invalid/repo.git')
    head = case.commit(case.wt, 'ordinary', 'change')
    result = launch(case, f'! echo {head} > {remote / "refs/heads/main"}')
    assert result.returncode == 0, result.stderr
    assert case.git(remote, 'rev-parse', 'main', ok=False).returncode != 0


def test_unprotectable_local_remote_is_refused(fixture):
    case = fixture
    # Missing local remote directory
    missing = case.root / 'missing-remote.git'
    case.git(case.repo, 'remote', 'add', 'missing', missing.as_uri())
    marker = case.root / 'unprotectable-marker'
    assert launch(case, f'touch {marker}').returncode == 4
    assert not marker.exists()
    case.git(case.repo, 'remote', 'remove', 'missing')

    # Symlink local remote
    target = case.root / 'real-remote.git'
    case.git(case.root, 'init', '--bare', '-q', '-b', 'main', str(target))
    link = case.root / 'link-remote.git'
    link.symlink_to(target)
    case.git(case.repo, 'remote', 'add', 'linked', link.as_uri())
    assert launch(case, f'touch {marker}').returncode == 4
    assert not marker.exists()
    case.git(case.repo, 'remote', 'remove', 'linked')

    # Local remote inside common/objects (which is re-bound writable)
    nested = case.repo / '.git/objects/remote.git'
    case.git(case.root, 'init', '--bare', '-q', '-b', 'main', str(nested))
    case.git(case.repo, 'remote', 'add', 'nested', nested.as_uri())
    assert launch(case, f'touch {marker}').returncode == 4
    assert not marker.exists()


def test_existing_objects_packs_and_info_are_readonly_while_new_objects_succeed(fixture):
    case = fixture
    case.git(case.repo, 'repack', '-a', '-d', '-q')
    loose_oid = case.commit(case.wt, 'loose.txt', 'loose content')
    objs = case.repo / '.git/objects'
    pack_file = next((objs / 'pack').glob('pack-*.pack'))
    loose_file = objs / loose_oid[:2] / loose_oid[2:]
    # Wait: commit OID is in objects/ too
    assert loose_file.is_file()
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
    assert result.returncode == 0, result.stderr
    assert pack_file.read_bytes() == before_pack
    assert loose_file.read_bytes() == before_loose
    assert not alternates.exists()
    assert case.git(case.wt, 'log', '-1', '--format=%s').stdout.strip() == 'added'
