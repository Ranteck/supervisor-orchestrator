import json
import os
from pathlib import Path
import re
import subprocess
import unittest


FOLDER = Path(__file__).resolve().parents[1] / "skills/supervisar"


def read(name):
    return (FOLDER / name).read_text(encoding="utf-8")


def section(text, heading):
    return text.split(f"\n{heading}\n", 1)[1].split("\n## ", 1)[0].split("\n### ", 1)[0]


class SupervisarSkillTest(unittest.TestCase):
    def test_supervisor_envuelve_envios_propios(self):
        self.assertEqual(read("supervisor.md").count("python3 <carpeta de esta skill>/scripts/sin-eco <comando>"), 1)
        self.assertTrue(os.access(FOLDER / "scripts/sin-eco", os.X_OK))

    def test_failed_final_test_asks_for_the_cause_line_with_its_layer(self):
        skill = read("orquestador.md")
        self.assertIn("`causa: <qué la produjo> · capa: <control|test|regla|ninguna|pendiente> · "
                      "cambio: <qué cambiamos para que no se repita>`", skill)
        self.assertNotIn("causa: <qué la produjo> · cambio:", skill)

    def test_red_main_is_delegated_by_the_supervisor_without_asking(self):
        supervisor = " ".join(read("supervisor.md").split())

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
        skill = "supervisar/skills/supervisar/orquestador.md"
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
        skill = FOLDER / "supervisor.md"
        prefix = "python3 <carpeta de esta skill>/scripts/sin-eco "
        spans = [" ".join(span.split()) for span in re.findall(r"`([^`]*)`", skill.read_text())]
        commands = [span for span in spans if "--to run:<tu run>" in span]
        for command in commands:
            self.assertTrue(command.startswith(prefix + "orca "), command)
        example = next(c for c in commands if '--subject "decisión: <msg_id>" --body ' in c)
        answer = """Denis dijo: 'usá "$SHELL"'"""
        command = (example.replace("<tu run>", "run_sup").replace("<msg_id>", "msg_fixture")
                   .replace("<respuesta textual>", answer.replace("'", r"'\''"))
                   .replace("<carpeta de esta skill>", "/skill"))
        output = subprocess.run(["bash", "-c", 'python3() { printf "%s" "${!#}"; }\n' + command],
                                capture_output=True, text=True, check=True)
        self.assertEqual(output.stdout, answer)
        self.assertIn(r"`'\''`", skill.read_text())

    def test_waiting_orchestrator_announces_the_reason_at_any_level(self):
        items = [item for item in re.split(r"(?m)^(?=\d+\. )", read("orquestador.md")) if "'espera: <motivo>'" in item]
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
        items = [" ".join(item.split()) for item in re.split(r"(?m)^(?=\d+\. )", read("orquestador.md"))]
        closing = next(item for item in items if item.startswith("11. "))
        unfinished = closing[closing.index("Antes de cerrar"):]
        for text in ("sin terminar", "traspaso", "`espera:`", "`pregunta:`", "una pausa que él pidió",
                     "con su gate (paso 9)"):
            self.assertIn(text, unfinished)
        messages = " ".join(section(read("SKILL.md"), "### Formato de una pregunta").split())
        for text in ("link", "comando", "qué hacer",
                     "`opciones: a) Hecho · b) No pude · contexto: <archivo donde se decide>`", "sin secretos",
                     "Con `b)`"):
            self.assertIn(text, messages)
        scenario = (root / "tests/escenarios.md").read_text().split("\n## E141:", 1)[1].split("\n## ", 1)[0]
        for text in ("REQ-6, REQ-7", "Pregunta a:", "Pregunta b:", "Pregunta d:", "Aprueba si:"):
            self.assertIn(text, scenario)

    def test_question_in_the_tab_carries_its_message_id(self):
        step = " ".join(re.search(r"(?ms)^2\. .*?(?=^3\. )", read("orquestador.md")).group(0).split())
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
        for name in ("orquestador.md", "assets/segundo-plano.md"):
            with self.subTest(name=name):
                self.assertIn("repartir despachar", read(name))
        for name in ("SKILL.md", "supervisor.md", "orquestador.md", "assets/segundo-plano.md"):
            with self.subTest(name=name):
                self.assertNotIn("worker-start", read(name))

    def test_every_brake_is_in_the_common_file(self):
        """REQ-2."""
        common = " ".join(section(read("SKILL.md"), "## Con cualquier nivel").split())
        for text in ("piden OK explícito de Denis: crear, renombrar, archivar o cambiar visibilidad de un repo, "
                     "publicar, borrar fuera de la limpieza autorizada, dinero real, secretos, cambiar el intent "
                     "aceptado o reglas/permisos de agentes",
                     "**ningún agente**", "No pases credenciales a agentes",
                     "`python3 <scripts>/freno comprobar --operacion <operación> --destino <destino>`",
                     "`python3 <scripts>/freno habilitar --pregunta <msg_id>`",
                     "Para firmas y frenos, las respuestas explícitas de Denis"):
            with self.subTest(text=text):
                self.assertIn(text, common)

    def test_your_role_links_both_parts(self):
        """REQ-2 y REQ-4: el bloque va antes de las reglas y sus dos enlaces existen."""
        skill = read("SKILL.md")
        self.assertLess(skill.index("\n## Tu rol\n"), skill.index("\n## Con cualquier nivel\n"))
        role = section(skill, "## Tu rol")
        links = re.findall(r"\]\(([^)]+)\)", role)
        self.assertEqual(links, ["supervisor.md", "orquestador.md"])
        for link in links:
            with self.subTest(link=link):
                self.assertTrue((FOLDER / link).is_file())

    def test_compaction_hook_asks_to_reread_the_role_file(self):
        """REQ-5."""
        plugin = json.loads((Path(__file__).resolve().parents[2] / ".claude-plugin/plugin.json").read_text())
        commands = [hook["command"] for entry in plugin["hooks"]["SessionStart"] if entry["matcher"] == "compact"
                    for hook in entry["hooks"]]
        self.assertEqual(len(commands), 1)
        output = subprocess.run(["sh", "-c", commands[0]], capture_output=True, text=True, env={"PATH": os.defpath})
        self.assertEqual((output.returncode, output.stderr), (0, ""))
        self.assertEqual(output.stdout,
                         "Si en esta sesión cargaste la skill supervisar, el resumen borró el archivo de tu rol. "
                         "Antes de seguir, volvé a cargar supervisar y leé entero el archivo que te toca según "
                         "«Tu rol».\n")

    def test_product_questions_rule_lives_in_common_file(self):
        """preguntas-de-producto REQ-1, REQ-5, REQ-7 y REQ-8."""
        fmt = " ".join(section(read("SKILL.md"), "### Formato de una pregunta").split())
        for text in (
            "preguntar-producto",
            "--prefiero",
            "--motivo",
            "--contexto",
            "--reemplaza <msg_id> --decir-preferida",
            "¿vos qué harías?",
            "Ante la duda",
            "siguen con su recomendada",
            "no se pregunta nada que hoy decida el agente",
            "«todas las recomendadas»",
        ):
            with self.subTest(section="SKILL.md", text=text):
                self.assertIn(text, fmt)

        self.assertIn("preguntar-producto", read("orquestador.md"))
        self.assertIn("--reemplaza", read("orquestador.md"))
        supervisor = " ".join(read("supervisor.md").split())
        self.assertIn("con `sin-eco` y `python3 <carpeta de esta skill>/scripts/preguntar-producto", supervisor)
        self.assertIn("de producto con `preguntar-producto`, incluidas sus repreguntas", supervisor)
        bg = " ".join(read("assets/segundo-plano.md").split())
        self.assertIn("van con `scripts/preguntar-producto` y `--tanda '<slug>@<huella12> <k>/<n>'`", bg)
        self.assertIn("cuántas preguntas de producto faltan sin contestar", bg)

    def test_no_quota_protects_critical_and_integrity_reviews(self):
        """reparto-por-margen REQ-11."""
        root = Path(__file__).resolve().parents[2]
        repartir = (root / "supervisar/skills/repartir/SKILL.md").read_text(encoding="utf-8")
        no_quota = " ".join(section(repartir, "## Sin cuota").split())
        for text in (
            "Una revisión crítica (cruzada o consulta de arquitectura) no baja de modelo ni de esfuerzo, "
            "ni pasa a `project-supervisor:ejecutor`.",
            "Si no alcanza la cuota o se corta a mitad, usá el respaldo que nombre la regla de Denis, con el "
            "encargo original y sin lo que quedó a medias, y registrá el reemplazo con su motivo.",
            "Si el respaldo no puede salir, o en una cruzada faltan los dos (ahí no lo lances), informá y esperá a "
            "Denis; con supervisor, mandá una `pregunta:` que diga por qué no salió cada uno, también en segundo "
            "plano.",
            "La revisión de integridad tampoco baja y no tiene respaldo: espera la renovación como abajo.",
            "Si ninguna bolsa alcanza (fuera de una revisión crítica o de integridad)",
            "Si un worker se corta por cuota (fuera de una revisión crítica o de integridad)",
        ):
            with self.subTest(text=text):
                self.assertIn(text, no_quota)
        self.assertNotIn("CLAUDE.md", no_quota)
        scenarios = (root / "supervisar/tests/escenarios.md").read_text(encoding="utf-8")
        self.assertIn("\n## E157:", scenarios)
        self.assertIn("\n## E158:", scenarios)
        runner = (root / "supervisar/tests/correr-escenario").read_text(encoding="utf-8")
        con_repartir = re.search(r"CON_REPARTIR = \{([^}]+)\}", runner).group(1)
        sonnet = re.search(r"SONNET = \{([^}]+)\}", runner).group(1)
        for scenario in ('"E157"', '"E158"'):
            self.assertIn(scenario, con_repartir)
            self.assertIn(scenario, sonnet)
