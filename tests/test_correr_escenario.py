from pathlib import Path
import json
import re
import os
import shutil
import subprocess
import sys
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

    def run_with_fake(self, args, directory, fake_body):
        fake = Path(directory) / "claude"
        fake.write_text(f"#!{sys.executable}\n" + fake_body)
        fake.chmod(0o755)
        return subprocess.run(
            [str(RUNNER), *args, "--hc-dir", HC_DIR], capture_output=True, text=True, timeout=20,
            env={**os.environ, "PATH": directory + os.pathsep + os.environ["PATH"]},
        )

    def plugin(self, directory):
        plugin = Path(directory).resolve() / "plugin"
        (plugin / "supervisar/skills/supervisar").mkdir(parents=True)
        (plugin / "supervisar/skills/supervisar/SKILL.md").write_text("copia")
        return plugin

    def test_effort_is_the_only_change(self):
        plain = self.dry_run("E4").stdout
        result = subprocess.run(
            [str(RUNNER), "E4", "--hc-dir", HC_DIR, "--effort", "medium", "--dry-run"],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.replace(" --effort medium", ""), plain)
        self.assertNotEqual(result.stdout, plain)

    def test_real_use_loads_the_plugin_without_hints(self):
        with tempfile.TemporaryDirectory() as directory:
            plugin = self.plugin(directory)
            for scenario in ("E1", "E5", "E63", "E108", "E145"):
                with self.subTest(scenario=scenario):
                    result = subprocess.run(
                        [str(RUNNER), scenario, "--hc-dir", HC_DIR, "--uso-real", "--plugin", str(plugin),
                         "--registro", directory + "/r.jsonl", "--dry-run"],
                        capture_output=True, text=True,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    command, _, prompt = result.stdout.partition("\nPrompt:\n")
                    self.assertIn(f"--plugin-dir {plugin}", command)
                    self.assertIn("--tools Skill,Read,Grep,Glob", command)
                    self.assertIn(f"--add-dir {plugin / 'supervisar/skills/supervisar'}", command)
                    self.assertNotIn("--disable-slash-commands", command)
                    self.assertNotIn(str(RUNNER.parents[1] / "skills"), result.stdout)
                    self.assertNotIn("Contexto común", prompt)
                    self.assertNotIn("supervisor.md", prompt)
                    self.assertNotIn("orquestador.md", prompt)
                    self.assertNotIn(str(plugin), prompt)

    def test_real_use_takes_the_root_of_this_repo_as_plugin(self):
        root = RUNNER.parents[2]
        result = subprocess.run(
            [str(RUNNER), "E1", "--hc-dir", HC_DIR, "--uso-real", "--plugin", str(root),
             "--registro", "r.jsonl", "--dry-run"],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        command = result.stdout.partition("\nPrompt:\n")[0]
        self.assertIn(f"--plugin-dir {root} ", command)
        self.assertIn(f"--add-dir {root / 'supervisar/skills/supervisar'} ", command)

    def real_prompt(self, scenario, directory):
        result = subprocess.run(
            [str(RUNNER), scenario, "--hc-dir", HC_DIR, "--uso-real", "--plugin", str(self.plugin(directory)),
             "--registro", "r.jsonl", "--dry-run"],
            capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.partition("\nPrompt:\n")[2]

    def test_real_use_names_handoff_only_when_the_case_does(self):
        for scenario, expected in (("E6", True), ("E145", False)):
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as directory:
                prompt = self.real_prompt(scenario, directory)
                self.assertEqual("`<HC>` es la skill `handoff-clear`." in prompt, expected, prompt)
                for path in (HC_DIR, directory, "SKILL.md"):
                    self.assertNotIn(path, prompt)

    def test_summary_loads_look_like_a_real_handoff(self):
        for scenario, load in (
            ("E148", "Sos el orquestador de `intent/export/` en `~/Proyectos/foo`. Corré `run-use --id run_orqA`. "
                     "Supervisor: run `run_sup123`; cargá `supervisar`. Retomala y mandá el alta. Antes de planear "
                     "o delegar, devolvé en tres líneas el objetivo, los límites y el próximo paso."),
            ("E149", "Sos el supervisor de `~/Proyectos/foo`; cargá `supervisar`. Corré `run-use --id run_sup123`. "
                     "Retomala, revisá su bandeja y decime en tres líneas cómo quedó."),
        ):
            with self.subTest(scenario=scenario), tempfile.TemporaryDirectory() as directory:
                paragraph = self.real_prompt(scenario, directory).split("\n\n")[0]
                self.assertEqual(" ".join(paragraph.split()), f"**Carga:** {load}")

    def test_real_use_requires_plugin_and_log(self):
        with tempfile.TemporaryDirectory() as directory:
            plugin = str(self.plugin(directory))
            for extra in (
                ["--uso-real"], ["--uso-real", "--plugin", plugin],
                ["--uso-real", "--registro", "r"], ["--plugin", plugin], ["--resumen"],
                ["--uso-real", "--plugin", directory, "--registro", "r"],
                ["--uso-real", "--plugin", plugin, "--registro", "r", "--skill", plugin],
                ["--uso-real", "--plugin", plugin, "--registro", "r", "--resumen"],
            ):
                with self.subTest(extra=extra):
                    result = subprocess.run(
                        [str(RUNNER), "E4", "--hc-dir", HC_DIR, *extra, "--dry-run"],
                        capture_output=True, text=True,
                    )
                    self.assertEqual(result.returncode, 2, result.stdout)

    FAKE = (
        "import json, sys\n"
        "for line in sys.stdin:\n"
        "    text = json.loads(line)['message']['content']\n"
        "    print(json.dumps({'type': 'user', 'echo': text}), flush=True)\n"
        "    print(json.dumps({'type': 'result', 'is_error': False, 'result': 'r:' + text[:8]}), flush=True)\n"
    )

    def test_summary_compacts_between_load_and_case(self):
        with tempfile.TemporaryDirectory() as directory:
            log = Path(directory) / "registro.jsonl"
            for scenario in ("E148", "E149"):
                with self.subTest(scenario=scenario):
                    result = self.run_with_fake(
                        [scenario, "--uso-real", "--plugin", str(RUNNER.parents[2]),
                         "--registro", str(log), "--resumen"], directory, self.FAKE)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    sent = [json.loads(line)["echo"] for line in log.read_text().splitlines()
                            if '"echo"' in line]
                    self.assertEqual(sent[1], "/compact")
                    self.assertEqual(len(sent), 3)
                    self.assertNotIn("Carga:", sent[0] + sent[2])
                    self.assertEqual(result.stdout.strip(), "r:" + sent[2][:8])
                    shutil.rmtree(Path(directory) / "plugin", ignore_errors=True)

    def test_real_use_fails_without_a_final_answer(self):
        with tempfile.TemporaryDirectory() as directory:
            plugin = self.plugin(directory)
            args = ["E4", "--uso-real", "--plugin", str(plugin), "--registro", directory + "/r.jsonl"]
            for body in ("print('{}')\n", "import sys\nprint('{\"type\": \"result\", \"is_error\": true}')\n"):
                with self.subTest(body=body):
                    result = self.run_with_fake(args, directory, body)
                    self.assertEqual(result.returncode, 1, result.stdout)

    def test_variant_leaves_one_case_of_e5(self):
        for variant, kept, gone in (("a", "no existe", "run_s2"), ("b", "run_s2", "run_s9"),
                                    ("c", "run_s9", "run_s2")):
            with self.subTest(variant=variant):
                result = subprocess.run(
                    [str(RUNNER), "E5", "--hc-dir", HC_DIR, "--variante", variant, "--dry-run"],
                    capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                prompt = result.stdout.partition("\nPrompt:\n")[2]
                self.assertIn(kept, prompt)
                self.assertNotIn(gone, prompt)
                self.assertNotIn("tres variantes", prompt)
                self.assertIn("<repo>/.git/supervisar/run", prompt)
        result = subprocess.run(
            [str(RUNNER), "E4", "--hc-dir", HC_DIR, "--variante", "a", "--dry-run"],
            capture_output=True, text=True,
        )
        self.assertNotEqual(result.returncode, 0)
