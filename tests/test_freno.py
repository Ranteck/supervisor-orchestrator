import hashlib
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "supervisar" / "scripts"


class FrenoTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.scripts = SCRIPTS
        self.env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null",
                        HOME=str(self.root / "home"))
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git(self.repo, "init", "-q", "-b", "main")
        self.git(self.repo, "config", "user.name", "Fixture")
        self.git(self.repo, "config", "user.email", "fixture@example.test")
        self.git(self.repo, "config", "supervisar.principal", "main")
        self.commit(self.repo, "normal", "base")
        self.remote = self.root / "remote.git"
        self.git(self.root, "init", "--bare", "-q", "-b", "main", str(self.remote))
        self.git(self.repo, "remote", "add", "origin", self.remote.as_uri())
        self.git(self.repo, "push", "-q", "-u", "origin", "main")
        self.wt = self.root / "worktree"
        self.git(self.repo, "worktree", "add", "-q", "-b", "feature", str(self.wt))
        self.state = self.repo / ".git" / "supervisar"
        self.state.mkdir()
        self.control = Path(self.env["HOME"]) / ".local/state/supervisar-control/repos" / hashlib.sha256(
            os.fsencode((self.repo / ".git").resolve())).hexdigest()
        (self.state / "run").write_text("run_sup\n")
        self.inbox = self.root / "inbox.json"
        self.inbox.write_text("[]")
        fake = self.root / "bin"
        fake.mkdir()
        (fake / "orca").write_text(
            "#!/usr/bin/env python3\nimport json, os\n"
            "from pathlib import Path\n"
            "print(json.dumps({'ok': True, 'result': {'messages': json.loads(Path(os.environ['FAKE_INBOX']).read_text())}}))\n"
        )
        (fake / "orca").chmod(0o755)
        self.env.update(PATH=f"{fake}:{self.env['PATH']}", FAKE_INBOX=str(self.inbox))

    def run_command(self, cwd, *args, input=None):
        # fake-gh lee stdin: heredado puede no dar EOF nunca.
        return subprocess.run(args, cwd=cwd, env=self.env, capture_output=True, text=True, input=input,
                              stdin=subprocess.DEVNULL if input is None else None)

    def git(self, cwd, *args, ok=True):
        result = self.run_command(cwd, "/usr/bin/git", *args)
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def freno(self, cwd, *args, input=None, ok=True):
        if not (self.scripts / "freno").exists():
            self.fail("falta el CLI freno que instala y aplica las puertas")
        result = self.run_command(cwd, str(self.scripts / "freno"), *args, input=input)
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def commit(self, cwd, path, body):
        target = cwd / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body)
        self.git(cwd, "add", "--", path)
        self.git(cwd, "commit", "-qm", path)
        return self.git(cwd, "rev-parse", "HEAD").stdout.strip()

    def approve(self, cwd, operation="integrar", destination="main", command=(), stdin=None,
                id="msg_approval"):
        subject, body = self.ask(cwd, operation, destination, command, stdin)
        self.answered(cwd, subject, body, id)
        self.freno(cwd, "habilitar", "--pregunta", id)
        return id

    def ask(self, cwd, operation="integrar", destination="main", command=(), stdin=None):
        request = self.freno(cwd, "pedir", "--operacion", operation, "--destino",
                             destination, *command, input=stdin)
        return request.stdout.strip().split("\n", 1)

    def answered(self, cwd, subject, body, id):
        question = dict(id=id, created_at="2026-01-01T00:00:00Z", subject=subject,
                        body=body, from_handle="run:run_worker", to_handle="run:run_sup")
        answer = dict(id=id + "_answer", created_at="2026-01-01T00:01:00Z",
                      subject="Re: " + subject, body="a", from_handle="run:run_sup",
                      to_handle="run:run_worker", thread_id=id)
        messages = json.loads(self.inbox.read_text())
        self.inbox.write_text(json.dumps(messages + [question, answer]))
        with (self.state / "respuestas.jsonl").open("a") as output:
            output.write(json.dumps({"reply_id": answer["id"], "canal": "panel"}) + "\n")

    def assert_rejected(self, cwd, subject, body, id):
        self.answered(cwd, subject, body, id)
        journal = self.control / "frenos.jsonl"
        before = journal.read_bytes() if journal.exists() else None
        result = self.freno(cwd, "habilitar", "--pregunta", id, ok=False)
        self.assertEqual(result.returncode, 4, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(journal.read_bytes() if journal.exists() else None, before)
        return result

    @staticmethod
    def with_permission(body, **changes):
        head, rest = body.split(" · permiso: ")
        payload, separator, tail = rest.partition(" · ")
        payload = json.dumps({**json.loads(payload), **changes}, sort_keys=True, separators=(",", ":"))
        return head + " · permiso: " + payload + separator + tail

    def test_habilitar_rechaza_una_pregunta_distinta_de_la_generada(self):
        self.commit(self.wt, "skills/demo", "protected")
        subject, body = self.ask(self.wt)
        head = body.split(" · resumen: ")[0]
        cases = {
            "resumen": (subject, head + " · resumen: solo corrige un typo"),
            "permiso_destino": (subject, self.with_permission(body, destino="otra")),
            "permiso_operacion": (subject, self.with_permission(body, operacion="publicar")),
            "permiso_version": (subject, self.with_permission(body, version={})),
            "contexto": (subject, body.replace(" · resumen: ", " · contexto: nada.md · resumen: ")),
            "asunto_operacion": (subject.replace("integrar", "activar"), body),
            "asunto_destino": (subject + "-otra", body),
        }
        for name, (changed_subject, changed_body) in cases.items():
            with self.subTest(name):
                result = self.assert_rejected(self.wt, changed_subject, changed_body, "msg_" + name)
                self.assertIn("freno pedir", result.stdout)
        self.answered(self.wt, subject + "  ", "\n " + body + "\n", "msg_edges")
        self.freno(self.wt, "habilitar", "--pregunta", "msg_edges")

    def test_habilitar_rechaza_version_o_permiso_con_forma_invalida(self):
        self.commit(self.wt, "skills/demo", "protected")
        subject, body = self.ask(self.wt)
        versions = [1, [], "abc", "A" * 64, "a" * 64, {"skills/demo": 1}, {"skills/demo": [None]},
                    {"skills/demo": [None, ["100644"]]}, {"skills/demo": [None, ["100644", 1]]},
                    {"": [None, None]}]
        bodies = [self.with_permission(body, version=version) for version in versions]
        bodies += [self.with_permission(body, operacion=[]), self.with_permission(body, destino=1)]
        bodies += [f"opciones: a) x · permiso: {payload} · resumen: x"
                   for payload in ("{roto", "5", "[]", "null", "[" * 100000)]
        for index, changed in enumerate(bodies):
            with self.subTest(index):
                self.assert_rejected(self.wt, subject, changed, f"msg_shape_{index}")

    def test_habilitar_la_pregunta_sin_tocar(self):
        self.commit(self.wt, "CLAUDE.md", "rule")
        for index, (operation, destination) in enumerate(
                [("integrar", "main"), ("activar", str(self.wt)), ("publicar", "origin/main")]):
            with self.subTest(operation):
                self.approve(self.wt, operation, destination, id=f"msg_plain_{index}")
                self.freno(self.wt, "comprobar", "--operacion", operation, "--destino", destination)

    def test_habilitar_gh_exige_el_detalle_que_corresponde_a_la_version(self):
        self.fake_gh()
        payload = self.root / "payload"
        payload.write_text("one")
        destination = "github.com/repos/owner/repo"
        for index, (source, stdin) in enumerate([(str(payload), None), ("-", "original")]):
            command = ("--", "gh", "api", "repos/owner/repo", "--input", source)
            with self.subTest(source):
                subject, body = self.ask(self.repo, "publicar", destination, command, stdin)
                self.assertIn(" · detalle: {", body)
                fields = runpy.run_path(str(SCRIPTS / "estado"))["question_fields"](body)
                self.assertEqual(fields[0], ["a) Autorizar", "b) Rechazar"])
                self.assertEqual(fields[4], body.split(" · resumen: ")[1])
                for name, changed in [("comando", body.replace('"--input"', '"-XDELETE","--input"', 1)),
                                      ("sin_detalle", body.split(" · detalle: ")[0]
                                       + " · resumen: " + body.split(" · resumen: ")[1])]:
                    self.assertNotEqual(changed, body)
                    self.assert_rejected(self.repo, subject, changed, f"msg_{name}_{index}")
                self.answered(self.repo, subject, body, f"msg_gh_{index}")
                self.freno(self.repo, "habilitar", "--pregunta", f"msg_gh_{index}")
                result = self.run_command(self.repo, str(self.scripts / "gh"), *command[2:], input=stdin)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_resumen_de_gh_cortado_lo_dice(self):
        self.fake_gh()
        command = ("--", "gh", "api", "repos/owner/repo", "-f", "name=" + "x" * 600, "-XDELETE")
        _, body = self.ask(self.repo, "publicar", "github.com/repos/owner/repo", command)
        summary = body.split(" · resumen: ")[1]
        self.assertLessEqual(len(summary), 500)
        self.assertIn("cortado", summary)
        self.assertIn("Sin tu OK no se hace", summary)
        self.assertTrue(summary.endswith("con un comentario no autoriza."), summary)

    def test_protected_merge_commit_update_ref_and_push_block(self):
        initial = self.git(self.repo, "rev-parse", "HEAD").stdout
        feature = self.commit(self.wt, "skills/demo", "protected")
        self.freno(self.wt, "instalar")
        self.assertEqual(self.freno(self.wt, "comprobar", ok=False).returncode, 4)
        for cwd, command in [(self.repo, ("merge", "--ff-only", "feature")),
                             (self.wt, ("update-ref", "refs/heads/main", feature)),
                             (self.wt, ("push", "origin", "feature:main"))]:
            result = self.git(cwd, *command, ok=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(self.git(self.repo, "rev-parse", "main").stdout, initial)
        self.git(self.repo, "reset", "--merge")
        (self.repo / "AGENTS.md").write_text("protected")
        self.git(self.repo, "add", "AGENTS.md")
        self.assertNotEqual(self.git(self.repo, "commit", "-qm", "rules", ok=False).returncode, 0)
        self.assertEqual(self.git(self.repo, "rev-parse", "main").stdout, initial)

    def test_permission_once_and_main_unrelated_advance(self):
        self.commit(self.wt, "skills/demo", "protected")
        self.freno(self.repo, "instalar")
        question = self.approve(self.wt)
        self.assertEqual(self.freno(self.wt, "habilitar", "--pregunta", question, ok=False).returncode, 4)
        self.commit(self.repo, "other", "unrelated")
        self.git(self.repo, "merge", "--no-edit", "feature")
        self.git(self.repo, "push", "origin", "main")
        self.assertEqual(self.freno(self.wt, "habilitar", "--pregunta", question, ok=False).returncode, 4)

    def test_changed_blob_invalidates_permission(self):
        self.commit(self.wt, "skills/demo", "one")
        self.freno(self.repo, "instalar")
        self.approve(self.wt)
        self.commit(self.wt, "skills/demo", "two")
        self.assertEqual(self.freno(self.wt, "comprobar", ok=False).returncode, 4)
        self.assertNotEqual(self.git(self.repo, "merge", "feature", ok=False).returncode, 0)

    def test_normal_push_pull_and_merge(self):
        self.freno(self.repo, "instalar")
        self.commit(self.wt, "ordinary", "work")
        self.git(self.wt, "push", "-u", "origin", "feature")
        self.git(self.repo, "merge", "--ff-only", "feature")
        self.git(self.repo, "push")
        self.git(self.repo, "pull", "--ff-only")

    def test_foreign_hook_and_uninstall(self):
        hooks = self.repo / ".git" / "hooks"
        foreign = hooks / "pre-push"
        foreign.write_text("#!/bin/sh\nexit 0\n")
        self.assertEqual(self.freno(self.repo, "instalar", ok=False).returncode, 4)
        self.assertEqual(foreign.read_text(), "#!/bin/sh\nexit 0\n")
        foreign.unlink()
        self.freno(self.repo, "instalar")
        self.freno(self.wt, "desinstalar")
        self.assertFalse(foreign.exists())
        self.assertFalse((hooks / "reference-transaction").exists())

    def test_git_wrapper_blocks_global_config_and_nonintegrated_delete(self):
        wrapper = SCRIPTS / "git"
        if not wrapper.exists():
            self.fail("falta el reemplazo git")
        self.commit(self.wt, "ordinary", "unmerged")
        self.git(self.wt, "push", "origin", "feature")
        for args in [("-C", str(self.repo), "-c", "core.hooksPath=/tmp", "status"),
                     ("-C", str(self.repo), "push", "--no-ver", "origin", "main"),
                     ("-C", str(self.repo), "push", "origin", ":feature")]:
            self.assertEqual(self.run_command(self.repo, str(wrapper), *args).returncode, 4)

    def fake_gh(self):
        if not (SCRIPTS / "gh").exists():
            self.fail("falta el reemplazo gh")
        copied = self.root / "scripts"
        shutil.copytree(SCRIPTS, copied)
        binary = self.root / "fake-gh"
        binary.write_text(
            "#!/usr/bin/env python3\nimport json, os, sys\n"
            "a = sys.argv[1:]\n"
            "if a[:2] == ['alias', 'list']: print(os.environ.get('FAKE_ALIASES','')); sys.exit(0)\n"
            "if a[:2] == ['pr', 'view']: print(os.environ['FAKE_PR']); sys.exit(0)\n"
            "if a[:2] == ['repo', 'view']:\n"
            "    repo=a[2] if not a[2].startswith('-') else 'owner/repo'; print(json.dumps({'nameWithOwner':repo,'url':'https://github.com/'+repo})); sys.exit(0)\n"
            "print(json.dumps({'args': a, 'stdin': sys.stdin.read()}))\n"
        )
        binary.chmod(0o755)
        script = copied / "freno"
        script.write_text(script.read_text().replace('Path("/usr/bin") / name', f'Path("{binary.parent}") / ("fake-gh" if name == "gh" else "/usr/bin/git")'))
        self.scripts = copied
        return copied

    def test_gh_api_implicit_post_and_get_transparency(self):
        scripts = self.fake_gh()
        for args in [("api", "repos/owner/repo", "-f", "name=other"),
                     ("api", "repos/owner/repo", "-XPOST"),
                     ("api", "repos/owner/repo", "--method=DELETE")]:
            self.assertEqual(self.run_command(self.repo, str(scripts / "gh"), *args).returncode, 4)
        result = self.run_command(self.repo, str(scripts / "gh"), "api", "repos/owner/repo", input="stdin")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"args": ["api", "repos/owner/repo"], "stdin": "stdin"})

    def test_missing_installed_freno_blocks_principal(self):
        copied = self.root / "scripts"
        if not (SCRIPTS / "freno").exists():
            self.fail("falta el CLI freno")
        shutil.copytree(SCRIPTS, copied)
        feature = self.commit(self.wt, "skills/demo", "protected")
        self.assertEqual(self.run_command(self.repo, str(copied / "freno"), "instalar").returncode, 0)
        (copied / "freno").unlink()
        result = self.git(self.wt, "update-ref", "refs/heads/main", feature, ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("freno", result.stderr)

    def test_gh_permission_binds_command_destination_file_and_stdin(self):
        scripts = self.fake_gh()
        command = ("--", "gh", "api", "repos/owner/repo", "--input", "-")
        self.approve(self.repo, "publicar", "github.com/repos/owner/repo", command, "original")
        wrapper = str(scripts / "gh")
        for args, data in [(command[2:], "changed"),
                           (("api", "repos/owner/other", "--input", "-"), "original"),
                           ((*command[2:], "-XDELETE"), "original")]:
            self.assertEqual(self.run_command(self.repo, wrapper, *args, input=data).returncode, 4)
        good = self.run_command(self.repo, wrapper, *command[2:], input="original")
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertEqual(json.loads(good.stdout)["stdin"], "original")
        self.assertEqual(self.run_command(self.repo, wrapper, *command[2:], input="original").returncode, 4)
        path = self.root / "payload"
        path.write_text("one")
        command = ("--", "gh", "api", "repos/owner/repo", "--input", str(path))
        self.approve(self.repo, "publicar", "github.com/repos/owner/repo", command, id="msg_file")
        path.write_text("two")
        self.assertEqual(self.run_command(self.repo, wrapper, *command[2:]).returncode, 4)
        path.write_text("one")
        self.assertEqual(self.run_command(self.repo, wrapper, *command[2:]).returncode, 0)

    def test_abort_restores_reserved_permission_and_commit_spends_it(self):
        feature = self.commit(self.wt, "skills/demo", "protected")
        original = self.git(self.repo, "rev-parse", "main").stdout.strip()
        self.freno(self.repo, "instalar")
        self.approve(self.wt)
        # Real update-ref transactions issue prepared and aborted in the same process.
        commands = f"start\nupdate refs/heads/main {feature} {original}\nprepare\nabort\n"
        result = self.run_command(self.wt, "/usr/bin/git", "update-ref", "--stdin", input=commands)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git(self.repo, "rev-parse", "main").stdout.strip(), original)
        self.assertEqual(self.freno(self.wt, "comprobar").returncode, 0)
        self.git(self.wt, "update-ref", "refs/heads/main", feature)
        log = [json.loads(line) for line in (self.control / "frenos.jsonl").read_text().splitlines()]
        self.assertEqual([event["accion"] for event in log], ["habilitar", "reservar", "abortar", "reservar", "gastar"])

    def test_concurrent_gh_spending_has_one_winner(self):
        from concurrent.futures import ThreadPoolExecutor
        scripts = self.fake_gh()
        args = ("api", "repos/owner/repo", "-XDELETE")
        self.approve(self.repo, "publicar", "github.com/repos/owner/repo", ("--", "gh", *args))
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(
                lambda _: self.run_command(self.repo, str(scripts / "gh"), *args), range(2)))
        self.assertEqual(sorted(result.returncode for result in results), [0, 4])

    def test_archive_intact_is_not_protected_but_edit_accepted_intent_is(self):
        self.commit(self.repo, "intent/demo/intent.md", "Autor: Denis · Estado: aceptado\noriginal")
        self.git(self.wt, "merge", "--ff-only", "main")
        self.freno(self.repo, "instalar")
        (self.wt / "intent/archivo").mkdir()
        self.git(self.wt, "mv", "intent/demo", "intent/archivo/demo")
        self.git(self.wt, "commit", "-qm", "archive")
        self.git(self.repo, "merge", "--ff-only", "feature")
        self.git(self.wt, "merge", "--ff-only", "main")
        self.commit(self.wt, "intent/archivo/demo/intent.md", "Estado: aceptado\nchanged")
        self.assertNotEqual(self.git(self.repo, "merge", "--ff-only", "feature", ok=False).returncode, 0)

    def test_relative_hooks_restore_and_foreign_other_worktree(self):
        self.git(self.repo, "config", "core.hooksPath", "custom-hooks")
        foreign = self.wt / "custom-hooks" / "pre-push"
        foreign.parent.mkdir()
        foreign.write_text("#!/bin/sh\nexit 0\n")
        self.assertEqual(self.freno(self.repo, "instalar", ok=False).returncode, 4)
        self.assertEqual(self.git(self.repo, "config", "core.hooksPath").stdout.strip(), "custom-hooks")
        foreign.unlink()
        self.freno(self.wt, "instalar")
        self.assertEqual(self.git(self.repo, "config", "core.hooksPath").stdout.strip(), str(self.repo / "custom-hooks"))
        self.freno(self.wt, "desinstalar")
        self.assertEqual(self.git(self.repo, "config", "core.hooksPath").stdout.strip(), "custom-hooks")

    def test_cleanup_integrated_local_and_remote_branch(self):
        self.commit(self.wt, "ordinary", "integrated")
        self.git(self.wt, "push", "origin", "feature")
        self.git(self.repo, "merge", "--ff-only", "feature")
        self.freno(self.repo, "instalar")
        self.git(self.wt, "checkout", "--detach")
        wrapper = str(SCRIPTS / "git")
        for args in [("branch", "-D", "feature"), ("push", "origin", "--delete", "feature")]:
            result = self.run_command(self.repo, wrapper, *args)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_activation_permission_valid_only_for_worktree_and_blobs(self):
        self.commit(self.wt, "CLAUDE.md", "feature rule")
        self.approve(self.wt, "activar", str(self.wt))
        for _ in range(2):
            self.freno(self.wt, "comprobar", "--operacion", "activar", "--destino", str(self.wt))
        self.commit(self.wt, "CLAUDE.md", "changed rule")
        result = self.freno(self.wt, "comprobar", "--operacion", "activar", "--destino", str(self.wt), ok=False)
        self.assertEqual(result.returncode, 4)

    def test_protected_pull_from_origin_is_allowed(self):
        self.freno(self.repo, "instalar")
        upstream = self.root / "upstream"
        self.git(self.root, "clone", "-q", self.remote.as_uri(), str(upstream))
        self.git(upstream, "config", "user.name", "Fixture")
        self.git(upstream, "config", "user.email", "fixture@example.test")
        head = self.commit(upstream, "skills/demo", "approved upstream")
        self.git(upstream, "push", "origin", "main")
        self.git(self.repo, "pull", "--ff-only")
        self.assertEqual(self.git(self.repo, "rev-parse", "HEAD").stdout.strip(), head)

    def test_git_config_read_transparency_and_alias_bypass(self):
        wrapper = str(SCRIPTS / "git")
        self.git(self.repo, "config", "core.hooksPath", str(self.repo / ".git/hooks"))
        result = self.run_command(self.repo, wrapper, "config", "core.hooksPath")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, str(self.repo / ".git/hooks") + "\n")
        result = self.run_command(self.repo, wrapper, "-c", "alias.publish=push --no-verify",
                                  "publish", "origin", "main")
        self.assertEqual(result.returncode, 4)

    def test_gh_pr_merge_with_protected_diff(self):
        scripts = self.fake_gh()
        head = self.commit(self.wt, "skills/demo", "protected")
        base = self.git(self.repo, "rev-parse", "main").stdout.strip()
        self.env["FAKE_PR"] = json.dumps({"number": 42, "baseRefOid": base, "headRefOid": head})
        command = ("pr", "merge", "42", "--merge")
        self.assertEqual(self.run_command(self.repo, str(scripts / "gh"), *command).returncode, 4)
        self.approve(self.repo, "publicar", "github.com/owner/repo#42", ("--", "gh", *command))
        result = self.run_command(self.repo, str(scripts / "gh"), *command)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(head, json.loads(result.stdout)["args"])
        self.assertEqual(self.run_command(self.repo, str(scripts / "gh"), *command).returncode, 4)

    def test_gh_alias_cannot_bypass_api_permission(self):
        scripts = self.fake_gh()
        self.env["FAKE_ALIASES"] = "mutate: api repos/owner/repo -XPOST\n"
        self.assertEqual(self.run_command(self.repo, str(scripts / "gh"), "mutate").returncode, 4)
        self.approve(self.repo, "publicar", "github.com/repos/owner/repo", ("--", "gh", "mutate"))
        result = self.run_command(self.repo, str(scripts / "gh"), "mutate")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["args"], ["api", "repos/owner/repo", "-XPOST", "--hostname", "github.com"])

    def test_gh_repo_visibility_uses_explicit_repository(self):
        scripts = self.fake_gh()
        args = ("repo", "edit", "owner/other", "--visibility", "private")
        self.assertEqual(self.freno(self.repo, "pedir", "--operacion", "publicar", "--destino",
                                    "github.com/owner/repo", "--", "gh", *args, ok=False).returncode, 4)
        self.approve(self.repo, "publicar", "github.com/owner/other", ("--", "gh", *args))
        self.assertEqual(self.run_command(self.repo, str(scripts / "gh"), *args).returncode, 0)

    def test_git_principal_config_cannot_override_protected_ref(self):
        wrapper = str(SCRIPTS / "git")
        for args in [("config", "supervisar.principal", "feature"),
                     ("-c", "supervisar.principal=feature", "status")]:
            self.assertEqual(self.run_command(self.repo, wrapper, *args).returncode, 4)

    def test_reinstall_rejects_changed_hook_location(self):
        self.freno(self.repo, "instalar")
        self.git(self.repo, "config", "core.hooksPath", str(self.root / "different"))
        self.assertEqual(self.freno(self.repo, "instalar", ok=False).returncode, 4)

    def test_gh_publication_pins_host_and_does_not_read_unknown_options(self):
        scripts = self.fake_gh()
        wrapper = str(scripts / "gh")
        args = ("api", "repos/owner/repo", "-XPOST")
        self.approve(self.repo, "publicar", "github.com/repos/owner/repo", ("--", "gh", *args))
        result = self.run_command(self.repo, wrapper, *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["args"], [*args, "--hostname", "github.com"])
        result = self.run_command(self.repo, wrapper, *args, "--future-file", "unknown")
        self.assertEqual(result.returncode, 4)

    def test_pr_and_precheck_use_current_accepted_intent_after_base_advances(self):
        path = "intent/demo/intent.md"
        content = "Estado: borrador\n" + "\n".join(str(i) for i in range(12)) + "\noriginal"
        self.commit(self.repo, path, content)
        self.git(self.wt, "merge", "--ff-only", "main")
        head = self.commit(self.wt, path, content.replace("original", "changed"))
        base = self.commit(self.repo, path, content.replace("borrador", "aceptado"))
        self.assertEqual(self.freno(self.wt, "comprobar", ok=False).returncode, 4)
        scripts = self.fake_gh()
        self.env["FAKE_PR"] = json.dumps({"number": 42, "baseRefOid": base, "headRefOid": head})
        self.assertEqual(self.run_command(self.repo, str(scripts / "gh"), "pr", "merge", "42").returncode, 4)

    def test_git_separator_is_not_an_abbreviated_option(self):
        result = self.run_command(self.repo, str(SCRIPTS / "git"), "push", "--", "origin", "main")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_prune_integrated_remote_branch_with_hook(self):
        self.commit(self.wt, "ordinary", "integrated")
        self.git(self.wt, "push", "origin", "feature")
        self.git(self.repo, "merge", "--ff-only", "feature")
        self.git(self.wt, "checkout", "--detach")
        self.git(self.repo, "branch", "-D", "feature")
        self.freno(self.repo, "instalar")
        result = self.run_command(self.repo, str(SCRIPTS / "git"), "push", "--prune",
                                  "origin", "refs/heads/*:refs/heads/*")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git(self.repo, "ls-remote", "--heads", "origin", "feature").stdout, "")

    def test_step_cleanup_and_unintegrated_rename(self):
        head = self.commit(self.wt, "ordinary", "step")
        self.git(self.wt, "branch", "step", head)
        self.git(self.wt, "push", "origin", "step")
        self.git(self.wt, "checkout", "-b", "unfinished")
        self.commit(self.wt, "unmerged", "independent work")
        self.git(self.wt, "checkout", "feature")
        self.freno(self.repo, "instalar")
        wrapper = str(SCRIPTS / "git")
        for args in [("branch", "-d", "step"), ("push", "origin", "--delete", "step"),
                     ("branch", "-m", "unfinished", "renamed")]:
            result = self.run_command(self.wt, wrapper, *args)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.git(self.wt, "branch", "unique", "feature")
        self.git(self.wt, "checkout", "unique")
        self.commit(self.wt, "unique", "unmerged")
        self.git(self.wt, "checkout", "feature")
        self.git(self.wt, "push", "origin", "unique")
        self.assertEqual(self.run_command(self.wt, wrapper, "branch", "-D", "unique").returncode, 4)
        self.assertEqual(self.run_command(self.wt, wrapper, "push", "origin", "--delete", "unique").returncode, 4)
        self.assertNotEqual(self.git(self.wt, "push", "origin", "--delete", "unique", ok=False).returncode, 0)
        self.git(self.wt, "branch", "-D", "unique")
        self.git(self.wt, "branch", "unique", "origin/unique")
        self.git(self.wt, "push", "origin", "unique:elsewhere")
        self.assertEqual(self.run_command(self.wt, wrapper, "push", "origin", "--delete", "unique").returncode, 0)
        self.assertEqual(self.run_command(self.wt, wrapper, "branch", "-D", "unique").returncode, 0)

    def test_pack_refs_gc_and_principal_remains_protected(self):
        self.freno(self.repo, "instalar")
        self.git(self.repo, "pack-refs", "--all")
        before = self.commit(self.repo, "ordinary", "new loose principal") + "\n"
        self.git(self.repo, "gc")
        self.git(self.repo, "checkout", "--detach")
        for args in [("branch", "-D", "main"), ("branch", "-m", "main", "renamed"),
                     ("update-ref", "-d", "refs/heads/main")]:
            self.assertEqual(self.run_command(self.repo, str(SCRIPTS / "git"), *args).returncode, 4)
        for loose in ("packed", "identical", "different"):
            if loose == "identical":
                (self.repo / ".git/refs/heads/main").write_text(before)
            elif loose == "different":
                self.commit(self.repo, "different", "new")
                self.git(self.repo, "update-ref", "refs/heads/main", "HEAD")
                before = self.git(self.repo, "rev-parse", "main").stdout
            for args in [("branch", "-D", "main"), ("branch", "-m", "main", "renamed"),
                         ("update-ref", "-d", "refs/heads/main"),
                         ("update-ref", "-d", "refs/heads/main", before.strip())]:
                self.assertNotEqual(self.git(self.repo, *args, ok=False).returncode, 0)
                self.assertEqual(self.git(self.repo, "rev-parse", "main").stdout, before)
                self.assertNotEqual(self.git(self.repo, "rev-parse", "--verify", "renamed", ok=False).returncode, 0)

    def test_feature_commit_has_no_hook_events(self):
        import sys
        import time
        self.freno(self.repo, "instalar")
        probe = self.root / "python-invocations"
        python = self.root / "bin/python3"
        python.write_text(f'#!/bin/sh\necho call >> "{probe}"\nexec "{sys.executable}" "$@"\n')
        python.chmod(0o755)
        (self.wt / "ordinary").write_text("change")
        self.git(self.wt, "add", "ordinary")
        start = time.monotonic()
        result = self.git(self.wt, "commit", "-qm", "ordinary")
        print(f"commit: {time.monotonic() - start:.3f}s, {len(result.stderr.splitlines())} stderr lines")
        self.assertEqual(result.stderr, "")
        self.assertFalse(probe.exists())

    def test_gh_builtin_aliases_and_release_edit(self):
        scripts = self.fake_gh()
        for index, args in enumerate([("repo", "new", "owner/demo", "--public"),
                                      ("release", "new", "v1"),
                                      ("release", "edit", "v1", "--draft=false")]):
            with self.subTest(args=args):
                self.assertEqual(self.run_command(self.repo, str(scripts / "gh"), *args).returncode, 4)
                dest = "github.com/owner/demo" if index == 0 else "github.com/owner/repo"
                self.approve(self.repo, "publicar", dest, ("--", "gh", *args), id=f"msg_{index}")
                self.assertEqual(self.run_command(self.repo, str(scripts / "gh"), *args).returncode, 0)

    def test_question_summary_parsed_by_estado(self):
        self.commit(self.wt, "skills/demo", "protected")
        self.commit(self.wt, "ordinary", "ordinary")
        request = self.freno(self.wt, "pedir")
        subject, body = request.stdout.strip().split("\n", 1)
        self.assertIn("main", subject)
        self.assertEqual(len(body.splitlines()), 1)
        options, _, _, _, summary = runpy.run_path(str(SCRIPTS / "estado"))["question_fields"](body)
        self.assertEqual(options, ["a) Autorizar", "b) Rechazar"])
        self.assertIn("skills/demo", summary)
        self.assertIn("2", summary)
        self.assertNotIn("version", summary)
        self.assertLessEqual(len(summary), 500)

    def test_sensitive_paths_across_worktrees_and_gates(self):
        home = self.root / "home"
        config = home / ".config/supervisar/rutas-sensibles"
        config.parent.mkdir(parents=True)
        config.write_text(f"{self.repo}\tdata/**/*.txt\n")
        self.env["HOME"] = str(home)
        head = self.commit(self.wt, "data/nested/example.txt", "protected")
        self.freno(self.repo, "instalar")
        self.assertEqual(self.freno(self.wt, "comprobar", ok=False).returncode, 4)
        self.assertNotEqual(self.git(self.repo, "merge", "--ff-only", "feature", ok=False).returncode, 0)
        self.assertNotEqual(self.git(self.wt, "push", "origin", "feature:main", ok=False).returncode, 0)
        scripts = self.fake_gh()
        base = self.git(self.repo, "rev-parse", "main").stdout.strip()
        self.env["FAKE_PR"] = json.dumps({"number": 42, "baseRefOid": base, "headRefOid": head})
        self.assertEqual(self.run_command(self.wt, str(scripts / "gh"), "pr", "merge", "42").returncode, 4)
        self.freno(self.wt, "comprobar", "--operacion", "activar")
        config.write_text("invalid line\n")
        result = self.freno(self.wt, "pedir", ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("invalid line", result.stdout + result.stderr)

    def test_sensitive_renames_modifications_and_deletions(self):
        path = "data/example.txt"
        self.commit(self.repo, path, "base")
        self.git(self.wt, "merge", "--ff-only", "main")
        self.env["HOME"] = str(self.root / "home")
        config = Path(self.env["HOME"]) / ".config/supervisar/rutas-sensibles"
        config.parent.mkdir(parents=True)
        config.write_text(f"\n{self.repo}\tdata/**/*.txt\n{self.root / 'other'}\t**\n")
        for action in ("modify", "rename", "delete"):
            with self.subTest(action=action):
                self.git(self.wt, "reset", "--hard", "main")
                if action == "modify":
                    self.commit(self.wt, path, "modified")
                else:
                    if action == "rename":
                        self.git(self.wt, "mv", path, "ordinary")
                    else:
                        self.git(self.wt, "rm", path)
                    self.git(self.wt, "commit", "-qm", action)
                self.assertEqual(self.freno(self.wt, "comprobar", ok=False).returncode, 4)
                request = self.freno(self.wt, "pedir")
                summary = request.stdout.split(" · resumen: ")[1].rstrip("\n")
                self.assertIn(path, summary)
                self.assertIn("1 ruta protegida:", summary)
                self.assertTrue(summary.endswith("con un comentario no autoriza."), summary)
                self.assertLessEqual(len(summary), 500)
                self.assertNotIn("data/**/*.txt", request.stdout + request.stderr)
        self.git(self.wt, "reset", "--hard", "main")
        self.commit(self.wt, "other.txt", "ordinary")
        self.freno(self.wt, "comprobar")
        config.unlink()
        config.mkdir()
        self.assertNotEqual(self.freno(self.wt, "comprobar", ok=False).returncode, 0)

    def test_fast_hook_without_principal_falls_back_to_python(self):
        self.git(self.repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        self.freno(self.repo, "instalar")
        self.git(self.repo, "config", "--unset", "supervisar.principal")
        head = self.commit(self.wt, "skills/example", "protected")
        self.assertNotEqual(self.git(self.repo, "update-ref", "refs/heads/main", head, ok=False).returncode, 0)
        self.git(self.repo, "config", "supervisar.principal", "invalid branch")
        result = self.git(self.wt, "update-ref", "refs/heads/feature", "main", ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('"outcome":"denied"', result.stderr)

    def test_habilitar_rechaza_b_y_respuesta_no_estricta_sin_escribir_frenos(self):
        self.commit(self.wt, "skills/demo", "protected")
        request = self.freno(self.wt, "pedir", "--operacion", "integrar", "--destino", "main")
        subject, body = request.stdout.strip().split("\n", 1)
        frenos = self.control / "frenos.jsonl"
        for idx, resp_bodies in enumerate((
            ("b",),
            ("b) Rechazar",),
            ("a, pero todavía no",),
            ("a - no, mejor no",),
            ("definitiva: a, pero no",),
            ("a", "no, pará"),
        ), start=1):
            qid = f"msg_freno_deny_{idx}"
            msgs = [{
                "id": qid, "created_at": "2026-01-01T00:00:00Z", "subject": subject,
                "body": body, "from_handle": "run:run_worker", "to_handle": "run:run_sup",
            }]
            reg = []
            for r_idx, r_body in enumerate(resp_bodies, start=1):
                rid = f"{qid}_r{r_idx}"
                msgs.append({
                    "id": rid, "created_at": f"2026-01-01T00:0{r_idx}:00Z",
                    "subject": "Re: " + subject, "body": r_body, "from_handle": "run:run_sup",
                    "to_handle": "run:run_worker", "thread_id": qid,
                })
                reg.append({"reply_id": rid, "canal": "panel"})
            self.inbox.write_text(json.dumps(msgs))
            (self.state / "respuestas.jsonl").write_text("".join(json.dumps(e) + "\n" for e in reg))
            antes = frenos.read_bytes() if frenos.exists() else None
            with self.subTest(respuestas=resp_bodies):
                res = self.freno(self.wt, "habilitar", "--pregunta", qid, ok=False)
                self.assertEqual(res.returncode, 4, res.stderr)
                despues = frenos.read_bytes() if frenos.exists() else None
                self.assertEqual(despues, antes)

    def servir(self, verbo, valor, ok=False):
        request = json.dumps({"repo": str(self.repo), "verbo": verbo, "valor": valor}) + "\n"
        result = self.freno(self.repo, "servir", input=request, ok=ok)
        return result, json.loads(result.stdout.splitlines()[-1])

    def events(self, result):
        return [json.loads(line) for line in result.stderr.splitlines() if line.startswith('{"')]

    def patched_scripts(self, old, new):
        copied = self.root / "patched"
        shutil.copytree(SCRIPTS, copied)
        script = copied / "freno"
        source = script.read_text()
        self.assertIn(old, source)
        script.write_text(source.replace(old, new))
        self.scripts = copied

    def test_servir_integrar_ignora_sin_trackear_que_el_merge_no_pisa(self):
        head = self.commit(self.wt, "ordinary", "work")
        self.freno(self.repo, "instalar")
        (self.repo / "loose").write_text("mine")
        _, response = self.servir("integrar", "feature", ok=True)
        self.assertEqual(response["status"], 0, response)
        self.assertEqual(self.git(self.repo, "rev-parse", "HEAD").stdout.strip(), head)
        self.assertEqual((self.repo / "loose").read_text(), "mine")

    def test_servir_integrar_frena_cambios_y_sin_trackear_que_pisaria(self):
        self.commit(self.wt, "incoming", "theirs")
        self.freno(self.repo, "instalar")
        base = self.git(self.repo, "rev-parse", "HEAD").stdout
        exclude = self.repo / ".git/info/exclude"
        for case in ("modified", "staged", "untracked", "ignored"):
            with self.subTest(case=case):
                exclude.write_text("incoming\n" if case == "ignored" else "")
                if case in ("modified", "staged"):
                    (self.repo / "normal").write_text("local")
                    if case == "staged":
                        self.git(self.repo, "add", "normal")
                    mine = self.repo / "normal"
                else:
                    mine = self.repo / "incoming"
                    mine.write_text("local")
                result, response = self.servir("integrar", "feature")
                self.assertEqual((result.returncode, response["status"]), (4, 4), response)
                self.assertEqual(mine.read_text(), "local")
                self.assertEqual(self.git(self.repo, "rev-parse", "HEAD").stdout, base)
                self.git(self.repo, "reset", "-q", "--hard")
                (self.repo / "incoming").unlink(missing_ok=True)

    def remote_hook(self, body):
        hook = self.remote / "hooks/pre-receive"
        hook.write_text("#!/bin/sh\n" + body + "\n")
        hook.chmod(0o755)

    def test_push_vencido_es_resultado_desconocido(self):
        import time
        self.patched_scripts("PUSH_TIMEOUT = 120", "PUSH_TIMEOUT = 1")
        self.freno(self.repo, "instalar")
        self.commit(self.repo, "ordinary", "work")
        self.remote_hook("sleep 3; exit 1")
        result, response = self.servir("publicar", "main")
        self.assertEqual(response["status"], 1, response)
        self.assertIn("desconocido", response["message"])
        self.assertIn("remoto", response["message"])
        event = self.events(result)[-1]
        self.assertEqual((event["verbo"], event["code"]), ("publicar", "push_vencido"))
        time.sleep(3)

    def test_fallo_de_push_distingue_denegado_de_fallo_sin_copiar_credenciales(self):
        self.freno(self.repo, "instalar")
        self.commit(self.repo, "ordinary", "work")
        self.remote_hook("exit 1")
        result, response = self.servir("publicar", "main")
        self.assertEqual(response["status"], 4, response)
        event = self.events(result)[-1]
        self.assertEqual((event["verbo"], event["code"], event["outcome"]), ("publicar", "push_rechazado", "denied"))
        self.assertEqual(event["salida"], 1)
        self.assertIn("pre-receive", event["detalle"])
        self.remote_hook("echo token=hunter2; exit 1")
        result, _ = self.servir("publicar", "main")
        self.assertEqual(self.events(result)[-1]["detalle"], "omitida: puede traer credenciales")
        self.assertNotIn("hunter2", result.stdout + result.stderr)
        self.git(self.repo, "remote", "set-url", "origin", "file://user:hunter2@/nonexistent")
        result, response = self.servir("publicar", "main")
        self.assertEqual(response["status"], 1, response)
        event = self.events(result)[-1]
        self.assertEqual((event["code"], event["outcome"]), ("push_fallo", "error"))
        self.assertEqual(event["salida"], 128)
        self.assertIn("remoto", response["message"])
        self.assertNotIn("hunter2", result.stdout + result.stderr)

    def test_fallo_de_firma_no_es_denegado_y_queda_en_el_journal(self):
        self.patched_scripts("PUSH_TIMEOUT = 120", "PUSH_TIMEOUT = 120")
        self.freno(self.repo, "instalar")
        (self.scripts / "firma").write_text(
            'import json, sys\nprint(json.dumps({"code": "git_error", "detail": "no se pudo leer"}), file=sys.stderr)\n'
            "sys.exit(1)\n")
        payload = json.dumps({"artefacto": "spec", "slug": "demo", "commit": "a" * 40,
                              "evidencia": "ctx_1", "terminal": ""})
        result, response = self.servir("firmar", payload)
        self.assertEqual(response["status"], 1, response)
        event = self.events(result)[-1]
        self.assertEqual((event["verbo"], event["code"], event["salida"]), ("firmar", "git_error", 1))
        self.assertEqual(event["detalle"], "no se pudo leer")

    def test_cliente_sin_respuesta_al_publicar_dice_resultado_desconocido(self):
        import socket
        import threading
        runtime = self.root / "run"
        runtime.mkdir()
        self.env["XDG_RUNTIME_DIR"] = str(runtime)
        with socket.socket(socket.AF_UNIX) as server:
            server.bind(str(runtime / "supervisar-freno.sock"))
            server.listen(1)

            def drop():
                connection, _ = server.accept()
                connection.recv(4096)
                connection.close()

            thread = threading.Thread(target=drop, daemon=True)
            thread.start()
            result = self.freno(self.repo, "publicar", "main", ok=False)
            thread.join(5)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("desconocido", result.stdout)
        self.assertIn("remoto", result.stdout)

    def test_plazos_del_push_cliente_y_unidad_acordes(self):
        import runpy
        import re
        import sys
        sys.path.insert(0, str(SCRIPTS))
        self.addCleanup(sys.path.remove, str(SCRIPTS))
        freno = runpy.run_path(str(SCRIPTS / "freno"))
        unit = (SCRIPTS.parent / "assets/supervisar-freno@.service").read_text()
        limits = dict(re.findall(r"^(TimeoutStartSec|RuntimeMaxSec)=(\d+)$", unit, re.M))
        self.assertGreater(freno["PUSH_TIMEOUT"], 30)
        self.assertGreater(int(limits["RuntimeMaxSec"]), freno["PUSH_TIMEOUT"])
        self.assertEqual(limits["TimeoutStartSec"], limits["RuntimeMaxSec"])
        self.assertGreater(freno["CLIENT_TIMEOUT"], int(limits["RuntimeMaxSec"]))

    def test_ok_gastado_por_push_que_no_llego_lo_dice(self):
        self.commit(self.wt, "skills/demo", "protected")
        self.freno(self.repo, "instalar")
        self.approve(self.wt, "publicar", "origin/main")
        self.remote_hook("exit 1")
        first = self.git(self.wt, "push", "origin", "feature:main", ok=False)
        self.assertNotEqual(first.returncode, 0)
        self.assertIn("OK gastado", first.stderr)
        second = self.git(self.wt, "push", "origin", "feature:main", ok=False)
        self.assertIn("ya se gastó", second.stdout + second.stderr)

    def test_sin_script_el_hook_solo_frena_lo_que_toca_la_principal(self):
        self.patched_scripts("PUSH_TIMEOUT = 120", "PUSH_TIMEOUT = 120")
        self.freno(self.repo, "instalar")
        (self.scripts / "freno").unlink()
        self.commit(self.wt, "ordinary", "work")
        self.git(self.wt, "push", "-q", "origin", "feature")
        for args in (("push", "origin", "feature:main"), ("push", "origin", ":feature"),
                     ("update-ref", "refs/heads/main", "HEAD")):
            with self.subTest(args=args):
                result = self.git(self.wt, *args, ok=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("freno instalar", result.stderr)

    def test_gh_niega_opciones_antes_del_subcomando_y_subcomandos_desconocidos(self):
        scripts = self.fake_gh()
        wrapper = str(scripts / "gh")
        self.env["FAKE_PR"] = "{}"
        for args in [("pr", "--body", "foo", "merge", "5"), ("--body", "foo", "pr", "merge", "5"),
                     ("repo", "--yes", "delete", "owner/repo"), ("release", "-t", "x", "create", "v1"),
                     ("pr", "--body", "view", "merge", "5"),
                     ("pr", "mergex", "5"), ("repo", "destroy"), ("release", "publish", "v1")]:
            with self.subTest(args=args):
                self.assertEqual(self.run_command(self.repo, wrapper, *args).returncode, 4)
        for args in [("pr", "view", "5"), ("pr", "-R", "owner/repo", "list"), ("pr", "--repo=owner/repo", "checks"),
                     ("pr", "diff", "5"), ("pr", "status"), ("repo", "view", "owner/repo"), ("repo", "clone", "owner/repo"),
                     ("release", "list"), ("release", "view", "v1"), ("release", "download", "v1"),
                     ("pr", "--help"), ("--version",), ("pr", "create", "--title", "x"), ("pr", "ls")]:
            with self.subTest(args=args):
                result = self.run_command(self.repo, wrapper, *args)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_gh_help_como_valor_no_saltea_el_freno(self):
        scripts = self.fake_gh()
        wrapper = str(scripts / "gh")
        self.env["FAKE_PR"] = "{}"
        for args in [("pr", "merge", "5", "-t", "--help"), ("repo", "delete", "owner/repo", "--", "--help"),
                     ("release", "create", "v1", "--notes", "--help"),
                     ("api", "repos/owner/repo", "-X", "DELETE", "-q", "--help"),
                     ("repo", "edit", "--visibility", "public", "--description", "--help"),
                     ("desconocido", "--help"), ("extension", "exec", "otra", "--help")]:
            with self.subTest(args=args):
                self.assertNotEqual(self.run_command(self.repo, wrapper, *args).returncode, 0)
        for args in [("pr", "merge", "--help"), ("repo", "delete", "--help"), ("api", "--help"),
                     ("release", "create", "--help"), ("pr", "view", "--help"), ("--help",)]:
            with self.subTest(args=args):
                result = self.run_command(self.repo, wrapper, *args)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_gh_niega_cambiar_archivos_de_releases_y_sincronizar_repos(self):
        scripts = self.fake_gh()
        for args in [("release", "delete", "v1", "--yes"), ("release", "delete-asset", "v1", "a.zip"),
                     ("release", "upload", "v1", "a.zip", "--clobber"),
                     ("repo", "sync", "owner/fork", "--force")]:
            with self.subTest(args=args):
                self.assertEqual(self.run_command(self.repo, str(scripts / "gh"), *args).returncode, 4)

    def test_gh_repo_delete_archive_rename_piden_ok_de_una_vez(self):
        scripts = self.fake_gh()
        wrapper = str(scripts / "gh")
        for index, (args, dest) in enumerate([
                (("repo", "delete", "owner/other", "--yes"), "github.com/owner/other"),
                (("repo", "archive", "owner/other", "--yes"), "github.com/owner/other"),
                (("repo", "rename", "newname", "--yes"), "github.com/owner/repo")]):
            with self.subTest(args=args):
                self.assertEqual(self.run_command(self.repo, wrapper, *args).returncode, 4)
                self.approve(self.repo, "publicar", dest, ("--", "gh", *args), id=f"msg_{index}")
                self.assertEqual(self.run_command(self.repo, wrapper, *args).returncode, 0)
                self.assertEqual(self.run_command(self.repo, wrapper, *args).returncode, 4)

    def test_git_real_no_borra_la_principal_remota(self):
        self.git(self.remote, "config", "receive.denyDeleteCurrent", "ignore")
        self.freno(self.repo, "instalar")
        result = self.git(self.repo, "push", "origin", ":main", ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("No se permite borrar la principal remota", result.stdout + result.stderr)
        self.assertTrue(self.git(self.repo, "ls-remote", "--heads", "origin", "main").stdout)

    def test_servir_limpiar_conserva_una_rama_subida_sin_integrar(self):
        self.git(self.wt, "checkout", "-q", "-b", "step")
        self.commit(self.wt, "ordinary", "unmerged")
        self.git(self.wt, "push", "-q", "-u", "origin", "step")
        self.git(self.wt, "checkout", "-q", "feature")
        self.freno(self.repo, "instalar")
        result, response = self.servir("limpiar", "step")
        self.assertEqual((result.returncode, response["status"]), (4, 4), response)
        self.git(self.repo, "rev-parse", "--verify", "refs/heads/step")

    def test_archivar_y_editar_un_intent_en_el_mismo_commit_frena(self):
        self.commit(self.repo, "intent/demo/intent.md", "Autor: Denis · Estado: aceptado\noriginal")
        self.git(self.wt, "merge", "--ff-only", "main")
        self.freno(self.repo, "instalar")
        (self.wt / "intent/archivo").mkdir()
        self.git(self.wt, "mv", "intent/demo", "intent/archivo/demo")
        self.commit(self.wt, "intent/archivo/demo/intent.md", "Autor: Denis · Estado: aceptado\nchanged")
        self.assertNotEqual(self.git(self.repo, "merge", "--ff-only", "feature", ok=False).returncode, 0)
