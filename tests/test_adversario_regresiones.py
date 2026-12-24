"""Pruebas adversarias del conteo de regresiones: protegen que `metricas` no pierda arreglos ni los cuente de más."""
import unittest

import test_medidas


class AdversarioRegresionesTest(unittest.TestCase):
    setUp = test_medidas.RegresionesTest.setUp
    contar = test_medidas.RegresionesTest.contar
    causas = test_medidas.RegresionesTest.causas

    def commit_con_parrafos(self, *parrafos):
        """Como `git commit -m … -m …`: cada parte queda separada por una línea en blanco."""
        self.repo.hora += 1
        self.repo.git("commit", "-q", "--allow-empty", *(arg for p in parrafos for arg in ("-m", p)))

    def test_un_fixes_separado_de_la_coautoria_no_desaparece(self):
        # Así están en main 2d0d662, ade6645 y 68019d6: git solo toma como trailers el último párrafo.
        causa = self.repo.commit("causa")
        self.commit_con_parrafos("arreglo", f"Fixes: {causa}\nSeverity: importante",
                                 "Co-Authored-By: Agente <agente@example.test>")
        res = self.contar()
        self.assertEqual(self.causas(res["regresiones"] + res["sin_resolver"]), [causa])
        self.assertEqual((res["regresiones"] + res["sin_resolver"])[0]["gravedad"], "importante")

    def test_dos_fixes_en_parrafos_distintos_se_ven_los_dos(self):
        # Así está en main 1e22521: protege que se vea 7d0776a, cuya causa ya estaba en la principal.
        uno, dos = self.repo.commit("una causa"), self.repo.commit("otra causa")
        self.commit_con_parrafos("arreglo", f"Fixes: {uno}",
                                 f"Fixes: {dos}\nCo-Authored-By: Agente <agente@example.test>")
        res = self.contar()
        self.assertEqual(self.causas(res["regresiones"] + res["sin_resolver"]), sorted([uno, dos]))

    def test_dos_causas_en_una_linea_no_pierden_la_segunda(self):
        uno, dos = self.repo.commit("una causa"), self.repo.commit("otra causa")
        for separador in (", ", " "):
            with self.subTest(separador=separador):
                self.repo.commit("arreglo", f"Fixes: {uno}{separador}{dos}")
                res = self.contar()
                vistas = " ".join(self.causas(res["regresiones"] + res["sin_resolver"]))
                self.assertIn(dos, vistas)

    def test_un_arreglo_sacado_con_reset_y_rehecho_cuenta_una(self):
        causa = self.repo.commit("causa")
        self.repo.commit("arreglo", f"Fixes: {causa}")
        self.repo.git("reset", "-q", "--soft", "HEAD~1")
        self.repo.hora += 1
        self.repo.git("commit", "-q", "-m", "arreglo mejor", "-m", f"Fixes: {causa}")
        self.assertEqual(self.contar()["total"], 1)

    def test_una_fecha_imposible_en_el_reflog_no_tira_la_cuenta(self):
        # Un archivo dañado: el OSError de `fromtimestamp` tiene que salir como `reflog_invalido`.
        nulo = "0" * 40
        with (self.repo.raiz / ".git" / "logs" / "refs" / "heads" / "main").open("a") as reflog:
            reflog.write(f"{nulo} {nulo} a <a@example.test> {10**17} +0000\tx\n")
        self.assertEqual(self.contar()["error"], {"operation": "leer reflog", "code": "reflog_invalido"})

    # Huecos: ninguna otra prueba nota si se rompen estas líneas.
    def test_hueco_rama_reusada_e_integrada_como_lo_hace_freno(self):
        # `freno integrar` hace `merge --ff-only -- refs/heads/<rama>`; vale la última alta previa.
        self.repo.rama("x/orq")
        causa = self.repo.commit("causa")
        self.repo.volver()
        self.repo.merge("refs/heads/x/orq", ff=True)
        self.repo.commit("arreglo", f"Fixes: {causa}")
        altas = [test_medidas._alta("m1", "vieja", "x/orq", "2026-12-10T00:00:00Z"),
                 test_medidas._alta("m2", "nueva", "x/orq", "2026-12-10T01:00:00Z")]
        [regresion] = self.contar(altas)["regresiones"]
        self.assertEqual(regresion["feature"], "intent/nueva/intent.md")

    def test_hueco_un_merge_que_repite_un_arreglo_que_ya_estaba_en_la_principal_no_suma(self):
        causa = self.repo.commit("causa")
        self.repo.rama("fix/b")
        self.repo.commit("otra cosa")
        self.repo.volver()
        self.repo.rama("fix/a")
        self.repo.commit("arreglo", f"Fixes: {causa}")
        self.repo.volver()
        self.repo.merge("fix/a", ff=True)
        self.repo.git("switch", "-q", "fix/b")
        self.repo.merge("fix/a", mensaje=("Merge fix/a", f"Fixes: {causa}"))
        self.repo.volver()
        self.repo.merge("fix/b")
        self.assertEqual(self.contar()["total"], 1)


if __name__ == "__main__":
    unittest.main()
