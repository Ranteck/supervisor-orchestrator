from pathlib import Path
import re
import subprocess
import unittest


class SupervisarSkillTest(unittest.TestCase):
    def test_failed_final_test_asks_for_the_cause_line_with_its_layer(self):
        skill = (Path(__file__).resolve().parents[1] / "skills/supervisar/SKILL.md").read_text()
        self.assertIn("`causa: <qué la produjo> · capa: <control|test|regla|ninguna|pendiente> · "
                      "cambio: <qué cambiamos para que no se repita>`", skill)
        self.assertNotIn("causa: <qué la produjo> · cambio:", skill)

    def test_red_main_is_delegated_by_the_supervisor_without_asking(self):
        skill = (Path(__file__).resolve().parents[1] / "skills/supervisar/SKILL.md").read_text()
        supervisor = " ".join(skill.split("## Si sos el supervisor")[1].split("\n## ")[0].split())

        self.assertIn("`chequeos en rojo:`", supervisor)
        self.assertIn("confirmá el rojo en su enlace", supervisor)
        self.assertIn("Si ya hay un arreglo de `main` en curso, reenviale el aviso a su orquestador y no lances otro",
                      supervisor)
        self.assertIn("delegalo sin preguntarle a Denis", supervisor)
        self.assertIn("(paso 5, sin esperar su aprobación para abrirlo)", supervisor)
        self.assertIn("no lo arregles vos", supervisor)
        self.assertIn("Pedí aprobación para lanzar o redirigir (salvo el paso 8)", supervisor)
        self.assertIn("`chequeos sin leer:`", supervisor)

    def test_archive_and_final_test_run_what_the_pipeline_runs(self):
        """pruebas-como-github REQ-4, REQ-5 y REQ-6."""
        root = Path(__file__).resolve().parents[2]
        final = "supervisar/skills/supervisar/assets/prueba-final.md"
        sdlc = "ai-native-sdlc/skills/ai-native-sdlc/SKILL.md"
        skill = "supervisar/skills/supervisar/SKILL.md"
        background = "supervisar/skills/supervisar/assets/segundo-plano.md"
        texts = {path: " ".join((root / path).read_text(encoding="utf-8").split())
                 for path in (final, sdlc, skill, background)}
        expected = {
            # Cada texto va pegado a lo que lo precede o lo sigue, para fijar también su lugar.
            final: "`<comando de la suite>`. Si el repo corre pruebas en un pipeline (p. ej. "
                   "`.github/workflows/`), usá el mismo comando del pipeline, sin saltear ninguna, y sin lo "
                   "que tiene la PC y el pipeline no: herramientas, identidad y configuración de git, y "
                   "carpeta personal. Si el comando no lo aísla solo, aislalo vos (`HOME` vacía, "
                   "`GIT_CONFIG_GLOBAL` y `GIT_CONFIG_SYSTEM` en `/dev/null`, y un `PATH` sin esas "
                   "herramientas). Corré a la vez las partes que no dependan entre sí. - Entrega:",
            sdlc: "sin borrar nada. El `intent/intent.md` raíz nunca se archiva; borrar requiere otro OK. "
                  "- Con el archivo commiteado y antes del push, corré otra vez todas las pruebas del repo, "
                  "como en la prueba final: hay tests que leen `intent/`. Si algo falla, arreglalo antes de "
                  "pushear. - Después del merge y antes de archivar",
            skill: "Commiteá `docs: archive the <slug> intent`, corré las pruebas que pide `ai-native-sdlc` "
                   "antes del push y avisá. El intent raíz y un `abandonado` no se archivan.",
            background: "y commitealo en tu rama de trabajo. Antes de integrarlo, corré las pruebas que pide "
                        "`ai-native-sdlc`. 3. Integración del archivo:",
        }
        for path, text in expected.items():
            with self.subTest(path=path):
                self.assertIn(text, texts[path])
                self.assertNotIn("tests/ci.py", texts[path])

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

    def test_waiting_orchestrator_announces_the_reason_at_any_level(self):
        skill = Path(__file__).resolve().parents[1] / "skills/supervisar/SKILL.md"
        section = skill.read_text().split("\n## Si reportás a uno\n", 1)[1].split("\n## ", 1)[0]
        items = [item for item in re.split(r"(?m)^(?=\d+\. )", section) if "'espera: <motivo>'" in item]
        self.assertEqual(len(items), 1)
        command = re.search(r"`(orca orchestration task-create [^`]*'espera: <motivo>'[^`]*)`", items[0]).group(1)
        # El motivo lleva lo que la shell expandiría fuera de comillas simples.
        reason = "hasta que finalice $HOME `id`"
        command = command.replace("<run>", "run_fixture").replace("<motivo>", reason)
        output = subprocess.run(["bash", "-c", 'orca() { printf "%s\\n" "$@"; }\n' + command],
                                capture_output=True, text=True, check=True)
        self.assertEqual(output.stdout.splitlines(),
                         ["orchestration", "task-create", "--run", "run_fixture",
                          "--task-title", f"espera: {reason}", "--spec", reason])
        rule = " ".join(items[0].split())
        self.assertIn("cualquier nivel", rule)
        self.assertIn("`pregunta:`", rule)
        self.assertIn("no es un paso", rule)

    def test_closing_unfinished_and_manual_actions_reach_denis(self):
        root = Path(__file__).resolve().parents[1]
        skill = (root / "skills/supervisar/SKILL.md").read_text()
        section = skill.split("\n## Si reportás a uno\n", 1)[1].split("\n## ", 1)[0]
        items = [" ".join(item.split()) for item in re.split(r"(?m)^(?=\d+\. )", section)]
        closing = next(item for item in items if item.startswith("11. "))
        unfinished = closing[closing.index("Antes de cerrar"):]
        for text in ("sin terminar", "traspaso", "`espera:`", "`pregunta:`", "una pausa que él pidió",
                     "con su gate (paso 9)"):
            self.assertIn(text, unfinished)
        messages = next(item for item in items if item.startswith("2. "))
        for text in ("link", "comando", "qué hacer",
                     "`opciones: a) Hecho · b) No pude · contexto: <archivo donde se decide>`", "sin secretos",
                     "Con `b)`"):
            self.assertIn(text, messages)
        scenario = (root / "tests/escenarios.md").read_text().split("\n## E141:", 1)[1].split("\n## ", 1)[0]
        for text in ("REQ-6, REQ-7", "Pregunta a:", "Pregunta b:", "Pregunta d:", "Aprueba si:"):
            self.assertIn(text, scenario)

    def test_question_in_the_tab_carries_its_message_id(self):
        skill = Path(__file__).resolve().parents[1] / "skills/supervisar/SKILL.md"
        section = skill.read_text().split("\n## Si reportás a uno\n", 1)[1].split("\n## ", 1)[0]
        step = " ".join(re.search(r"(?ms)^2\. .*?(?=^3\. )", section).group(0).split())
        self.assertIn("el `msg_…` de la pregunta va en la misma línea", step)
        self.assertIn("sin él ni el mismo texto abierto, un hook frena el turno", step)

    def test_moved_distribution_rules_live_only_in_repartir(self):
        """REQ-11: cada regla mudada aparece una vez y nada nombra la tabla vieja."""
        root = Path(__file__).resolve().parents[2]
        skills = {path: " ".join(path.read_text(encoding="utf-8").split())
                  for path in root.glob("*/skills/**/*.md")}
        repartir = root / "supervisar/skills/repartir/SKILL.md"
        rules = ("decide la dificultad", "el tipo de nivel más bajo",
                 "Si ninguna bolsa alcanza", "Si un worker se corta por cuota",
                 "2027-01-05", "`<repartir> tabla`")
        for rule in rules:
            with self.subTest(rule=rule):
                self.assertEqual({path: text.count(rule) for path, text in skills.items() if rule in text},
                                 {repartir: 1})
        for path, text in skills.items():
            with self.subTest(path=path.relative_to(root)):
                self.assertNotRegex(text, r"(?i)tabla (de reparto )?del `CLAUDE\.md`|`CLAUDE\.md` global|Reparto con Codex")

    def test_supervisar_launches_only_through_despachar(self):
        folder = Path(__file__).resolve().parents[1] / "skills/supervisar"
        for name in ("SKILL.md", "assets/segundo-plano.md"):
            with self.subTest(name=name):
                text = (folder / name).read_text(encoding="utf-8")
                self.assertIn("repartir despachar", text)
                self.assertNotIn("worker-start", text)
