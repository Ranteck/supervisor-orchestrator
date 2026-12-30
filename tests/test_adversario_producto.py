"""Adversarial tests for preguntar-producto covering real defects (REQ-1, REQ-2)."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent / "skills/supervisar/scripts"
CLI = SCRIPTS / "preguntar-producto"
sys.path.insert(0, str(SCRIPTS))
import control  # noqa: E402

ESTADO = control._cargar_estado()


def _utf16_len(texto: str) -> int:
    return len(texto.encode("utf-16-le")) // 2


class AdversarioProductoTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", str(self.repo)], check=True)
        (self.repo / "nota.md").write_text("Nota de ejemplo\n", encoding="utf-8")
        self.bin_dir = self.root / "bin"
        self.bin_dir.mkdir()
        shutil.copy(TESTS / "orca/orca", self.bin_dir / "orca")
        (self.bin_dir / "orchestration-send.json").write_text(
            '{"ok":true,"result":{"messageId":"msg_adv1"}}', encoding="utf-8"
        )
        self.calls = self.root / "calls.jsonl"
        self.env = dict(
            os.environ,
            PATH=f"{self.bin_dir}:{os.defpath}",
            FIXTURE_LOG=str(self.calls),
            FIXTURE_REPO=str(self.repo),
            HOME=str(self.root),
        )

    def _correr(self, args):
        return subprocess.run(
            [sys.executable, "-B", str(CLI), *args],
            cwd=self.repo,
            text=True,
            capture_output=True,
            env=self.env,
            timeout=10,
        )

    def _ultima_llamada(self):
        return json.loads(self.calls.read_text(encoding="utf-8").splitlines()[-1])

    def test_opcion_148_a_150_y_emojis_superan_tope_de_boton_del_bot(self):
        # bot.ts optionButton truncates at 150 UTF-16 code units AFTER "a) " is prepended.
        casos = [
            ("148_chars", "A — " + "x" * 144),
            ("150_chars", "A — " + "x" * 146),
            ("emojis_utf16", "Opción — " + "🔥" * 80),
        ]
        for nombre, opcion in casos:
            with self.subTest(caso=nombre):
                res = self._correr([
                    "--a", "run:run_demo",
                    "--pregunta", "¿Qué vista mostramos?",
                    "--opcion", opcion,
                    "--opcion", "B — más corta",
                    "--prefiero", "1",
                    "--motivo", "menos texto",
                    "--contexto", "nota.md",
                ])
                if res.returncode == 0:
                    llamada = self._ultima_llamada()
                    body = llamada[llamada.index("--body") + 1]
                    opciones = ESTADO.question_fields(body)[0]
                    elegida = next(o for o in opciones if opcion in o)
                    self.assertLessEqual(_utf16_len(elegida), 150)

    def test_marca_rechaza_usos_legitimos_sin_salida(self):
        casos = [
            ("preferido_en_opcion", "¿Qué tema usar?", "Tema preferido del usuario — más claro", "nota.md"),
            ("recomendada_en_opcion", "¿Qué ajuste cargar?", "Configuración recomendada por la guía — estándar", "nota.md"),
            ("prefiere_en_pregunta", "¿Qué pasa si el usuario prefiere compacto?", "Compacto — menos scroll", "nota.md"),
        ]
        for nombre, pregunta, opcion, contexto in casos:
            with self.subTest(caso=nombre):
                res = self._correr([
                    "--a", "run:run_demo",
                    "--pregunta", pregunta,
                    "--opcion", opcion,
                    "--opcion", "Otro — más simple",
                    "--prefiero", "1",
                    "--motivo", "razón de ejemplo",
                    "--contexto", contexto,
                ])
                self.assertEqual(res.returncode, 0, res.stderr)

    def test_rechaza_doble_rotulo_en_opcion(self):
        res = self._correr([
            "--a", "run:run_demo",
            "--pregunta", "¿Qué orden usamos?",
            "--opcion", "a) Uno — primero",
            "--opcion", "b) Dos — segundo",
            "--prefiero", "1",
            "--motivo", "razón de ejemplo",
            "--contexto", "nota.md",
        ])
        self.assertNotEqual(res.returncode, 0)
