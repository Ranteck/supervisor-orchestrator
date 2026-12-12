from pathlib import Path
import re
import subprocess
import unittest


class SupervisarSkillTest(unittest.TestCase):
    def test_decision_example_preserves_special_characters_in_answers(self):
        skill = Path(__file__).resolve().parents[1] / "skills/supervisar/SKILL.md"
        example = re.search(r'`(orca orchestration send --to run:<tu run> --subject "decisión: <msg_id>" --body [^`]+)`',
                            skill.read_text()).group(1)
        answer = """Denis dijo: 'usá "$SHELL"'"""
        command = (example.replace("<tu run>", "run_sup").replace("<msg_id>", "msg_fixture")
                   .replace("<respuesta textual>", answer.replace("'", r"'\''")))
        output = subprocess.run(["bash", "-c", 'orca() { printf "%s" "${!#}"; }\n' + command],
                                capture_output=True, text=True, check=True)
        self.assertEqual(output.stdout, answer)
        self.assertIn(r"`'\''`", skill.read_text())
