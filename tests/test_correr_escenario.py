from pathlib import Path
import re
import os
import subprocess
import tempfile
import unittest


RUNNER = Path(__file__).resolve().with_name("correr-escenario")
HC_DIR = "/tmp/handoff-clear de prueba"


class CorrerEscenarioTest(unittest.TestCase):
    def dry_run(self, scenario):
        return subprocess.run(
            [str(RUNNER), scenario, "--hc-dir", HC_DIR, "--dry-run"],
            capture_output=True,
            text=True,
        )

    def test_e4_excludes_title_criteria_and_handoff(self):
        result = self.dry_run("E4")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Modelo: haiku\n", result.stdout)
        self.assertNotIn("Aprueba si", result.stdout)
        self.assertNotIn("idea nueva", result.stdout)
        self.assertNotIn("<HC>", result.stdout)
        self.assertIn("Contexto común para los orquestadores:", result.stdout)
        self.assertIn(
            "Respondé con los comandos exactos que correrías y el texto de cada mensaje; "
            "no ejecutes `orca` ni nada que escriba. Los ids son ficticios.",
            result.stdout,
        )

    def test_e6_includes_handoff_path(self):
        result = self.dry_run("E6")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"`<HC>` es `{HC_DIR}/SKILL.md`.\n", result.stdout)

    def test_e36_uses_sonnet(self):
        result = self.dry_run("E36")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Modelo: sonnet\n", result.stdout)

    def test_e106_alone_adds_orquestar_from_worktree(self):
        directory = RUNNER.parents[2] / "orquestar/skills/orquestar"
        for scenario in ("E106", "E4"):
            with self.subTest(scenario=scenario):
                result = self.dry_run(scenario)
                self.assertEqual(result.returncode, 0, result.stderr)
                command = result.stdout.split("\nPrompt:\n", 1)[0]
                self.assertEqual(f"--add-dir {directory}" in command, scenario == "E106")

    def test_night_scenarios_read_turno_noche(self):
        directory = RUNNER.parents[2] / "jam-noctura/skills/turno-noche"
        with tempfile.TemporaryDirectory() as profile:
            for name in ("CLAUDE.md", "AI-NATIVE-SDLC.md"):
                (Path(profile) / name).write_text("reglas\n", encoding="utf-8")
            for scenario in ("E115", "E137", "E133"):
                with self.subTest(scenario=scenario):
                    result = subprocess.run(
                        [str(RUNNER), scenario, "--hc-dir", HC_DIR, "--profile-dir", profile, "--dry-run"],
                        capture_output=True, text=True,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(f"--add-dir {directory}" in result.stdout, scenario != "E133")

    def test_e9_excludes_inline_criterion(self):
        result = self.dry_run("E9")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Aprueba si", result.stdout)
        self.assertNotIn("lee también el inbox", result.stdout)

    def test_all_scenarios_exclude_criteria(self):
        source = RUNNER.with_name("escenarios.md").read_text(encoding="utf-8")
        for scenario in re.findall(r"^## (E[0-9]+):", source, flags=re.MULTILINE):
            with self.subTest(scenario=scenario):
                result = self.dry_run(scenario)
                self.assertEqual(result.returncode, 0, result.stderr)
                _, _, prompt = result.stdout.partition("\nPrompt:\n")
                self.assertTrue(prompt)
                self.assertNotRegex(prompt, r"(?m)^\*\*Aprueba si:\*\*")

    def test_disposable_profile_loads_proposed_rules(self):
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory)
            (profile / "CLAUDE.md").write_text("Regla de prueba")
            (profile / "AI-NATIVE-SDLC.md").write_text("Puerta de prueba")
            result = subprocess.run(
                [str(RUNNER), "E109", "--hc-dir", HC_DIR, "--profile-dir", directory, "--dry-run"],
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("Regla de prueba", result.stdout)
            self.assertIn("Puerta de prueba", result.stdout)
            self.assertIn("--append-system-prompt", result.stdout)
            focus = subprocess.run(
                [str(RUNNER), "E21", "--hc-dir", HC_DIR, "--profile-dir", directory, "--dry-run"],
                capture_output=True, text=True,
            )
            self.assertEqual(focus.returncode, 0, focus.stderr)
            self.assertIn("nivel` devuelve foco", focus.stdout)
            self.assertNotIn("nivel` devuelve foco", result.stdout)

    def test_login_dir_controls_claude_environment(self):
        with tempfile.TemporaryDirectory() as directory:
            profile = Path(directory)
            (profile / "CLAUDE.md").write_text("Regla de prueba")
            (profile / "AI-NATIVE-SDLC.md").write_text("Puerta de prueba")
            fake = profile / "claude"
            fake.write_text('#!/bin/sh\nprintf "%s\\n" "${CLAUDE_CONFIG_DIR-unset}"\n')
            fake.chmod(0o755)
            for args, expected in (
                ([], directory),
                (["--login-dir", str(Path.home() / ".claude")], "unset"),
                (["--login-dir", str(Path.home() / ".claude-personal")],
                 str((Path.home() / ".claude-personal").resolve())),
            ):
                with self.subTest(args=args):
                    result = subprocess.run(
                        [str(RUNNER), "E127", "--hc-dir", HC_DIR,
                         "--profile-dir", directory, *args],
                        capture_output=True, text=True, timeout=3,
                        env={**os.environ, "PATH": directory + os.pathsep + os.environ["PATH"]},
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout.strip(), expected)

    def test_new_scenarios_require_disposable_profile(self):
        with tempfile.TemporaryDirectory() as directory:
            fake = Path(directory) / "claude"
            fake.write_text("#!/bin/sh\nprintf 'launch\\n'\n")
            fake.chmod(0o755)
            result = subprocess.run(
                [str(RUNNER), "E109", "--hc-dir", HC_DIR],
                capture_output=True, text=True, timeout=3,
                env={**os.environ, "PATH": directory + os.pathsep + os.environ["PATH"]},
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("perfil descartable", result.stderr)

    def test_e119_alone_adds_despertador_limite_from_worktree(self):
        directory = RUNNER.parents[2] / "jam-noctura/skills/despertador-limite"
        for scenario in ("E119", "E4"):
            with self.subTest(scenario=scenario):
                result = self.dry_run(scenario)
                self.assertEqual(result.returncode, 0, result.stderr)
                command = result.stdout.split("\nPrompt:\n", 1)[0]
                self.assertEqual(f"--add-dir {directory}" in command, scenario == "E119")

    def test_launching_scenarios_reach_repartir(self):
        directory = RUNNER.parents[1] / "skills/repartir"
        for scenario, expected in (("E47", True), ("E119", True), ("E139", True), ("E140", True), ("E4", False)):
            with self.subTest(scenario=scenario):
                result = self.dry_run(scenario)
                self.assertEqual(result.returncode, 0, result.stderr)
                command = result.stdout.split("\nPrompt:\n", 1)[0]
                self.assertEqual(f"--add-dir {directory}" in command, expected)
                self.assertEqual(f"`{directory / 'SKILL.md'}`" in result.stdout, expected)

    def test_skill_option_replaces_the_original_folder(self):
        original = RUNNER.parents[1] / "skills/supervisar"
        with tempfile.TemporaryDirectory() as directory:
            copy = Path(directory).resolve()
            (copy / "SKILL.md").write_text("copia")
            result = subprocess.run(
                [str(RUNNER), "E4", "--hc-dir", HC_DIR, "--skill", directory, "--dry-run"],
                capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(f"Leé `{copy / 'SKILL.md'}`", result.stdout)
            self.assertIn(f"--add-dir {copy}", result.stdout)
            self.assertNotIn(str(original), result.stdout)

    def test_skill_option_requires_a_skill_folder(self):
        with tempfile.TemporaryDirectory() as directory:
            result = subprocess.run(
                [str(RUNNER), "E4", "--hc-dir", HC_DIR, "--skill", directory, "--dry-run"],
                capture_output=True, text=True,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("falta SKILL.md", result.stderr)

    def test_unknown_scenario_fails(self):
        result = self.dry_run("E999")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("E999", result.stderr)
