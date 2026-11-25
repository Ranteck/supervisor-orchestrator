from pathlib import Path
import subprocess
import sys
import unittest


TESTS = Path(__file__).resolve().parent
AVISOS = TESTS.parent / "skills" / "supervisar" / "scripts" / "avisos"
UNREADABLE = "no se pudo leer\n"


class AvisosTest(unittest.TestCase):
    def test_screen_output(self):
        cases = {
            "una-linea": "Revisá el índice.\n",
            "dos-lineas": "Revisá el índice antes de publicar.\n",
            "token-arriba": "Revisá el índice.\n",
            "chat": "",
            "draft": "",
            "cita-completa": "",
            "borde-sangrado": "",
            "sin-pie": "",
            "sin-separador": "",
            "mas-de-tres-continuaciones": "",
            "angosta": "Revisá el índice de clientes.\n",
            "stream": UNREADABLE,
            "screen-unavailable": UNREADABLE,
            "error-orca": UNREADABLE,
            "tail-no-lista": UNREADABLE,
            "tail-no-textos": UNREADABLE,
            "json-roto": UNREADABLE,
        }
        for name, expected in cases.items():
            with self.subTest(screen=name):
                screen = TESTS / "pantallas" / f"{name}.json"
                result = subprocess.run(
                    [sys.executable, str(AVISOS)],
                    input=screen.read_bytes(),
                    capture_output=True,
                    check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8"))
                self.assertEqual(result.stdout, expected.encode("utf-8"))
