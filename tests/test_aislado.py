import hashlib
import json
import os
from pathlib import Path
import subprocess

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
        case.freno(case.wt, 'instalar')
        fake = case.root / 'bin/codex'
        fake.write_text('#!/bin/sh\nif [ "$1" = --version ]; then echo fake-v1; exit; fi\nexec /bin/sh -c "$4"\n')
        fake.chmod(0o755)
        case.registry = case.home / '.local/state/supervisar-control/ejecutores.json'
        case.registry.parent.mkdir(parents=True)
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
    (case.state / 'nivel').write_text('segundo-plano\n')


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


def test_approved_integration_and_publication_once(fixture):
    case = fixture
    case.commit(case.wt, 'skills/fixture.md', 'protected')
    cmd = ('gh', 'api', '--hostname', 'fixture.invalid', '-X', 'POST', '/publish')
    case.approve(case.wt, 'integrar', 'main')
    case.approve(case.wt, 'publicar', 'fixture.invalid/publish', ('--', *cmd), id='msg_publish')
    fake_gh = case.root / 'fake-gh'
    published = case.root / 'published'
    fake_gh.write_text(f'#!/bin/sh\necho fixture >> {published}\n')
    fake_gh.chmod(0o755)
    certify(case)
    result = case.run_command(case.wt, '/usr/bin/bwrap', '--bind', '/', '/', '--dev', '/dev', '--proc', '/proc', '--ro-bind',
                              str(fake_gh), '/usr/bin/gh', '--', str(AISLADO), '--', 'codex',
                              f'git -C {case.repo} merge --ff-only feature && '
                              'gh api --hostname fixture.invalid -X POST /publish && '
                              '! gh api --hostname fixture.invalid -X POST /publish')
    assert result.returncode == 0, result.stderr
    assert published.read_text().splitlines() == ['fixture']
    assert case.git(case.repo, 'rev-parse', 'HEAD').stdout == case.git(case.wt, 'rev-parse', 'HEAD').stdout


def test_push_upstream_and_pull_inside(fixture):
    case = fixture
    certify(case)
    result = launch(case, f'git push -u origin feature && git -C {case.repo} pull --ff-only')
    assert result.returncode == 0, result.stderr
    assert case.git(case.wt, 'rev-parse', '@{u}').returncode == 0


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
