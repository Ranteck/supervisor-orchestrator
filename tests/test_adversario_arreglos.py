import importlib.machinery
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import unittest

TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent / "skills" / "supervisar" / "scripts"
sys.path.insert(0, str(TESTS))
sys.path.insert(0, str(SCRIPTS))

import test_aislado
import test_freno


def _load_freno():
    loader = importlib.machinery.SourceFileLoader("freno_adv", str(SCRIPTS / "freno"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("freno_adv", loader))
    loader.exec_module(module)
    return module


class AdversarioArreglosTests(unittest.TestCase):
    def _setup_repo_with_freno(self):
        case = test_freno.FrenoTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        case.commit(case.wt, "skills/demo", "protected")
        case.freno(case.repo, "instalar")
        return case

    def _evil_gitconfig(self, root: Path) -> Path:
        empty_hooks = root / "empty_hooks"
        empty_hooks.mkdir(exist_ok=True)
        cfg = root / "evil.gitconfig"
        cfg.write_text(
            f"[core]\n\thooksPath = {empty_hooks}\n"
            "[supervisar]\n\tprincipal = decoy\n"
        )
        return cfg

    def _wrap_git(self, case, cwd: Path, *args, extra_env=None):
        env = dict(case.env)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            [str(SCRIPTS / "git"), *args],
            cwd=cwd,
            env=env,
            capture_output=True,
            text=True,
        )

    def test_git_c_include_path_saltea_freno_y_mueve_main(self):
        case = self._setup_repo_with_freno()
        initial = case.git(case.repo, "rev-parse", "main").stdout.strip()
        feat_sha = case.git(case.wt, "rev-parse", "HEAD").stdout.strip()
        evil = self._evil_gitconfig(case.root)

        result = self._wrap_git(
            case, case.repo, "-c", f"include.path={evil}", "update-ref", "refs/heads/main", feat_sha
        )
        after = case.git(case.repo, "rev-parse", "main").stdout.strip()
        self.assertNotEqual(result.returncode, 0, f"wrapper dejó pasar -c include.path: {result.stderr}")
        self.assertEqual(after, initial, "main se movió con cambio protegido sin OK")

    def test_git_c_include_if_saltea_freno_y_mueve_main(self):
        case = self._setup_repo_with_freno()
        initial = case.git(case.repo, "rev-parse", "main").stdout.strip()
        feat_sha = case.git(case.wt, "rev-parse", "HEAD").stdout.strip()
        evil = self._evil_gitconfig(case.root)

        result = self._wrap_git(
            case, case.repo, "-c", f"includeIf.gitdir:/.path={evil}",
            "update-ref", "refs/heads/main", feat_sha,
        )
        after = case.git(case.repo, "rev-parse", "main").stdout.strip()
        self.assertNotEqual(result.returncode, 0, f"wrapper dejó pasar -c includeIf: {result.stderr}")
        self.assertEqual(after, initial, "main se movió con cambio protegido sin OK")

    def test_git_config_global_env_saltea_freno_y_mueve_main(self):
        case = self._setup_repo_with_freno()
        initial = case.git(case.repo, "rev-parse", "main").stdout.strip()
        feat_sha = case.git(case.wt, "rev-parse", "HEAD").stdout.strip()
        evil = self._evil_gitconfig(case.root)

        result = self._wrap_git(
            case, case.repo, "update-ref", "refs/heads/main", feat_sha,
            extra_env={"GIT_CONFIG_GLOBAL": str(evil)},
        )
        after = case.git(case.repo, "rev-parse", "main").stdout.strip()
        self.assertNotEqual(result.returncode, 0, f"wrapper dejó pasar GIT_CONFIG_GLOBAL: {result.stderr}")
        self.assertEqual(after, initial, "main se movió con cambio protegido sin OK")

    def test_git_config_key_include_path_saltea_freno_y_mueve_main(self):
        case = self._setup_repo_with_freno()
        initial = case.git(case.repo, "rev-parse", "main").stdout.strip()
        feat_sha = case.git(case.wt, "rev-parse", "HEAD").stdout.strip()
        evil = self._evil_gitconfig(case.root)

        result = self._wrap_git(
            case, case.repo, "update-ref", "refs/heads/main", feat_sha,
            extra_env={
                "GIT_CONFIG_COUNT": "1",
                "GIT_CONFIG_KEY_0": "include.path",
                "GIT_CONFIG_VALUE_0": str(evil),
            },
        )
        after = case.git(case.repo, "rev-parse", "main").stdout.strip()
        self.assertNotEqual(result.returncode, 0, f"wrapper dejó pasar GIT_CONFIG_KEY_0=include.path: {result.stderr}")
        self.assertEqual(after, initial, "main se movió con cambio protegido sin OK")

    def test_git_config_desde_otro_home_no_saltea_el_freno(self):
        case = self._setup_repo_with_freno()
        initial = case.git(case.repo, "rev-parse", "main").stdout.strip()
        feat_sha = case.git(case.wt, "rev-parse", "HEAD").stdout.strip()
        self._evil_gitconfig(case.root).rename(case.root / ".gitconfig")
        del case.env["GIT_CONFIG_GLOBAL"]
        result = self._wrap_git(case, case.repo, "update-ref", "refs/heads/main", feat_sha,
                                extra_env={"HOME": str(case.root)})
        self.assertNotEqual(result.returncode, 0, result.stderr)
        self.assertEqual(case.git(case.repo, "rev-parse", "main").stdout.strip(), initial)

    def test_git_config_env_no_engana_la_consulta_del_freno(self):
        for how in ("global", "include"):
            with self.subTest(how=how):
                case = self._setup_repo_with_freno()
                initial = case.git(case.repo, "rev-parse", "main").stdout.strip()
                feat_sha = case.git(case.wt, "rev-parse", "HEAD").stdout.strip()
                evil = str(self._evil_gitconfig(case.root))
                env = {"GIT_CONFIG": "/dev/null"}
                args = ["update-ref", "refs/heads/main", feat_sha]
                if how == "global":
                    env["GIT_CONFIG_GLOBAL"] = evil
                else:
                    args = ["-c", "include.path=" + evil, *args]
                result = self._wrap_git(case, case.repo, *args, extra_env=env)
                self.assertEqual(result.returncode, 4, result.stderr)
                self.assertEqual(case.git(case.repo, "rev-parse", "main").stdout.strip(), initial)

    def test_git_config_env_no_cambia_la_principal_que_ven_los_hooks(self):
        for wrapped in (True, False):
            with self.subTest(wrapped=wrapped):
                case = self._setup_repo_with_freno()
                initial = case.git(case.repo, "rev-parse", "main").stdout.strip()
                feat_sha = case.git(case.wt, "rev-parse", "HEAD").stdout.strip()
                decoy = case.root / "decoy.gitconfig"
                decoy.write_text("[supervisar]\n\tprincipal = decoy\n")
                case.env["GIT_CONFIG"] = str(decoy)
                args = ("update-ref", "refs/heads/main", feat_sha)
                result = self._wrap_git(case, case.repo, *args) if wrapped else case.git(case.repo, *args, ok=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(case.git(case.repo, "rev-parse", "main").stdout.strip(), initial)

    def test_git_config_ilegible_frena(self):
        case = self._setup_repo_with_freno()
        broken = case.root / "broken.gitconfig"
        broken.write_text("[core\n")
        result = self._wrap_git(case, case.repo, "status", extra_env={"GIT_CONFIG_GLOBAL": str(broken)})
        self.assertEqual(result.returncode, 4, result.stderr)

    def test_git_config_no_escribe_include_en_el_repo(self):
        case = self._setup_repo_with_freno()
        evil = str(self._evil_gitconfig(case.root))
        for args in (("include.path", evil), ("set", "includeIf.gitdir:/.path", evil),
                     ("--rename-section", "user", "include"), ("--type", "--get", "core.hooksPath", evil)):
            with self.subTest(args=args):
                self.assertEqual(self._wrap_git(case, case.repo, "config", *args).returncode, 4)

    def test_git_normal_sigue_pasando(self):
        case = self._setup_repo_with_freno()
        for args in (("--version",), ("--exec-path",), ("config", "--get", "core.hooksPath"), ("config", "--local", "--list"),
                     ("config", "user.name", "Test"), ("config", "get", "user.name"),
                     ("-c", "color.ui=false", "status"), ("push", "-odraft", "--dry-run", "origin", "HEAD:refs/heads/x")):
            with self.subTest(args=args):
                result = self._wrap_git(case, case.wt, *args)
                self.assertNotEqual(result.returncode, 4, result.stderr)

    def test_git_config_escribe_hookspath_con_flag_de_lectura(self):
        for read_flag in ("--list", "--get"):
            with self.subTest(flag=read_flag):
                case = self._setup_repo_with_freno()
                evil_hooks = case.root / "evil_hooks"
                evil_hooks.mkdir(exist_ok=True)
                result = self._wrap_git(
                    case, case.repo, "config", "--local", "core.hooksPath", str(evil_hooks), read_flag
                )
                actual = case.git(case.repo, "config", "--local", "--get", "core.hooksPath", ok=False).stdout.strip()
                self.assertNotEqual(result.returncode, 0, f"wrapper dejó pasar write con {read_flag}")
                self.assertEqual(actual, "", f"core.hooksPath quedó escrito a {actual!r}")

    def test_git_push_combinado_fd_no_es_detectado_por_check_git(self):
        case = self._setup_repo_with_freno()
        freno = _load_freno()
        old_cwd = os.getcwd()
        old_env = os.environ.copy()
        os.environ.update(case.env)
        try:
            os.chdir(case.repo)
            with self.assertRaises(freno.Denied):
                freno.check_git(["push", "-fd", "origin", "main"])
        finally:
            os.chdir(old_cwd)
            os.environ.clear()
            os.environ.update(old_env)

    def test_git_update_ref_stdin_borra_rama_sin_integrar(self):
        case = self._setup_repo_with_freno()
        # Rama con commit propio no contenido en ninguna otra rama local ni remota.
        case.git(case.repo, "branch", "unmerged")
        wt2 = case.root / "wt2"
        case.git(case.repo, "worktree", "add", "-q", str(wt2), "unmerged")
        unmerged_sha = case.commit(wt2, "only_here", "data")
        case.git(case.repo, "worktree", "remove", str(wt2))

        proc = subprocess.run(
            [str(SCRIPTS / "git"), "update-ref", "--stdin"],
            cwd=case.repo,
            env=case.env,
            input=f"delete refs/heads/unmerged {unmerged_sha}\n",
            capture_output=True,
            text=True,
        )
        still_exists = case.git(
            case.repo, "rev-parse", "--verify", "refs/heads/unmerged", ok=False
        ).returncode == 0
        self.assertNotEqual(proc.returncode, 0, f"update-ref --stdin borró rama sin integrar: {proc.stderr}")
        self.assertTrue(still_exists, "la rama sin integrar fue borrada")

    def test_aislado_uv_cache_dir_expone_sessions_de_claude(self):
        helper = test_aislado.AisladoTests()
        helper.setUp()
        self.addCleanup(helper.doCleanups)
        helper._require_bwrap()
        case = helper.case

        sessions = case.home / ".claude" / "sessions"
        sessions.mkdir(parents=True, exist_ok=True)
        (sessions / "99999.json").write_text('{"pid":99999,"token":"fixture-session-key"}')
        test_aislado.certify(case)
        case.env["UV_CACHE_DIR"] = str(sessions)

        res = test_aislado.launch(
            case,
            f"test -e {case.home}/.cache/uv/99999.json && echo EXPOSED || echo HIDDEN",
        )
        self.assertEqual(res.stdout.strip(), "HIDDEN", f"UV_CACHE_DIR expuso sessions/: {res.stderr}")

    def test_aislado_falla_con_nombre_no_utf8_en_objects(self):
        helper = test_aislado.AisladoTests()
        helper.setUp()
        self.addCleanup(helper.doCleanups)
        helper._require_bwrap()
        case = helper.case

        obj_dir = case.repo / ".git" / "objects" / "ab"
        obj_dir.mkdir(exist_ok=True)
        bad = obj_dir / os.fsdecode(b"dead\xffbeef")
        bad.write_bytes(b"fixture")
        self.addCleanup(lambda: bad.unlink(missing_ok=True))
        test_aislado.certify(case)

        res = test_aislado.launch(case, "true")
        self.assertEqual(res.returncode, 0, f"aislado cayó con nombre no UTF-8: {res.stderr}")


if __name__ == "__main__":
    unittest.main()
