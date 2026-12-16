import ast
import unicodedata
import tempfile
import unittest
from pathlib import Path

ESTADO = Path(__file__).resolve().parents[1] / "skills/supervisar/scripts/estado"
HEADER = (
    "# Deuda técnica\n\n"
    "| Prioridad | Ítem | Tipo | Impacto | Riesgo | Esfuerzo | Origen | Intent |\n"
    "| --- | --- | --- | --- | --- | --- | --- | --- |\n"
)


def load_debt():
    # `estado` no se puede importar (ejecuta main): se extrae solo la función.
    source = ESTADO.read_text(encoding="utf-8")
    node = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == "debt")
    namespace = {"Path": Path, "unicodedata": unicodedata}
    exec(ast.get_source_segment(source, node), namespace)
    return namespace["debt"]


class EstadoDeudaAdversarioTest(unittest.TestCase):
    def debt(self, content):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "intent").mkdir()
        (root / "intent/deuda.md").write_text(HEADER + content, encoding="utf-8")
        return load_debt()(root)

    def test_prioridad_superindice_es_fila_ilegible(self):
        result = self.debt("| ² | x | código | 1 | 1 | 1 | intent/a/ | — |\n")
        self.assertEqual(result["invalid"], [5])

    def test_fila_con_sangria_no_se_ignora_en_silencio(self):
        result = self.debt(" | 5 | x | código | 1 | 1 | 1 | intent/a/ | — |\n")
        self.assertEqual(result["open"] + len(result["invalid"]), 1)

    def test_intent_vacio_cuenta_como_sin_intent(self):
        result = self.debt("| 5 | x | código | 1 | 1 | 1 | intent/a/ |  |\n")
        self.assertEqual(result["open"], 1)

    def test_prioridad_editada_a_mano_se_recalcula(self):
        result = self.debt("| 99 | b | código | 1 | 1 | 1 | intent/a/ | — |\n"
                           "| 30 | a | código | 3 | 3 | 1 | intent/a/ | — |\n")
        self.assertEqual([row["item"] for row in result["top"]], ["a", "b"])


if __name__ == "__main__":
    unittest.main()
