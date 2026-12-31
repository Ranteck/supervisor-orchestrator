"""Los comandos de la revisión de integridad que nombran los textos existen en la CLI."""
import contextlib
import io
from pathlib import Path
import re
import shlex
import sys
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
SKILL = ROOT / "supervisar/skills/supervisar"
sys.path.insert(0, str(SKILL / "scripts"))

import integridad  # noqa: E402

TEXTOS = [ROOT / "supervisar/README.md", SKILL / "SKILL.md", SKILL / "orquestador.md",
          SKILL / "assets/segundo-plano.md", ROOT / "intent/revision-integridad/reglas.md"]
# En los textos, tras el primer comando entero los siguientes van sin `integridad.py`.
CORTOS = ("aplazar ", "correr --", "estado --rama", "refutar --", "pedir ", "habilitar --", "ensayo --")


def comandos(texto):
    cerca = re.compile(r"^ *```[^\n]*\n(.*?)^ *```", re.S | re.M)
    sueltos = [linea for bloque in cerca.findall(texto) for linea in bloque.splitlines()]
    # Por párrafo: un acento grave suelto no desacomoda el resto del archivo.
    for parrafo in re.split(r"\n\s*\n", cerca.sub("", texto)):
        sueltos += [" ".join(linea.split()) for linea in re.findall(r"`([^`]+)`", parrafo)]
    for comando in sueltos:
        hallado = re.search(r"integridad\.py ([^`]+)", comando)
        if hallado:
            yield hallado.group(1)
        elif comando.startswith(CORTOS):
            yield comando


def argumentos(comando):
    comando = re.sub(r"<[^<>]*>", "x", comando.replace("[", " ").replace("]", " "))
    return [parte.split("|")[0] for parte in shlex.split(comando, comments=True)]


class TextosIntegridadTest(unittest.TestCase):
    def test_los_comandos_de_los_textos_los_acepta_la_cli(self):
        for ruta in TEXTOS:
            hallados = list(comandos(ruta.read_text(encoding="utf-8")))
            with self.subTest(ruta=ruta.name):
                self.assertTrue(hallados or ruta.name == "reglas.md")
            for comando in hallados:
                with self.subTest(ruta=ruta.name, comando=comando), \
                        mock.patch.object(integridad, "_ejecutar", return_value=0), \
                        mock.patch.object(integridad.pruebas, "_en_aislamiento", return_value=False), \
                        contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(integridad.main(argumentos(comando)), 0)


if __name__ == "__main__":
    unittest.main()
