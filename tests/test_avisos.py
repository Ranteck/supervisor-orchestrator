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
            "tres-continuaciones": "Revisá estos puntos: Punto 1. Punto 2. Punto 3.\n",
            "prompt-minimo": "Revisá el índice.\n",
            "separador-con-titulo": "Revisá el índice.\n",
            "real-forma-con-titulo": "Revisá el índice antes de publicar.\n",
            "token-arriba": "Revisá el índice.\n",
            "chat": "",
            "draft": "",
            "cita-completa": "",
            "cita-nbsp": "",
            "cita-menu-abajo": "",
            "cita-prompt-con-texto": "",
            "prompt-con-texto": "",
            "borde-sangrado": "",
            "sangria-arbitraria": "",
            "sin-pie": "",
            "sin-separador": "",
            "sin-separador-abajo": "",
            "sin-separador-inferior": "",
            "mas-de-tres-continuaciones": "",
            "encabezado-vacio": "",
            "no-imprimible": "",
            "fake-frame-width": "",
            # Límite conocido sin señal externa de Orca: copia exacta de un marco válido
            # con barra de estado sintética, que Claude Code no produce debajo del prompt activo.
            "fake-frame-status": "FILA_AJENA_0\n",
            "angosta": "Revisá el índice de clientes.\n",
            "stream": UNREADABLE,
            "screen-unavailable": UNREADABLE,
            "error-orca": UNREADABLE,
            "error-con-result": UNREADABLE,
            "tail-no-lista": UNREADABLE,
            "tail-no-textos": UNREADABLE,
            "tailrows-roto": UNREADABLE,
            "tailrows-largo": UNREADABLE,
            "tailrows-wrapped-invalido": UNREADABLE,
            "tailrows-primero-wrapped": UNREADABLE,
            "tailrows-null": UNREADABLE,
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
