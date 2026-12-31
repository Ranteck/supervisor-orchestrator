#!/usr/bin/env python3
"""REQ-8: un crítico suelto arreglado en una rama sigue abierto en la que todavía lo tiene."""
import contextlib
import unittest

from test_integridad_correr import Base, hallazgo_base, respuesta_valida
from test_integridad_permisos import BasePermisos

RUTA = "hooks/h.py"


def texto(n, resto=""):
    return f"def f():\n    return {n}\n{resto}"


class CierreDesdeOtraRama(Base):
    def setUp(self):
        super().setUp()
        self._en_main({RUTA: texto(1), "hooks/o.py": "x = 0\n"})
        self._freno(sueltos=True)

    def _responder(self, archivos, **resp):
        self.codex_log_path.unlink(missing_ok=True)
        self.codex_estado_path.unlink(missing_ok=True)
        self._cfg_codex({"respuesta": respuesta_valida(sorted(archivos), (), **resp)})

    def _suelto(self, rama, archivos, **resp):
        self.git("checkout", "-q", "-B", rama, "main")
        self.commit(archivos)
        self._responder(archivos, **resp)
        self.assertEqual(self._correr(rama), 0)

    def _contesta(self, estado):
        return [{"id": self.kid, "estado": estado, "evidencia": "e"}]

    def _nacer(self):
        self._suelto("b", {RUTA: texto(3)}, hallazgos=[hallazgo_base(RUTA, 2, "return 3")])
        [self.kid] = self._criticos()

    def _cerrar_en_a(self):
        self._suelto("a", {RUTA: texto(2)}, criticos=self._contesta("arreglado"))

    def _frenada(self):
        self._nacer()
        self._cerrar_en_a()

    def _volver_a_correr(self, estado, archivos=(RUTA,)):
        self._responder(archivos, criticos=self._contesta(estado))
        status, salida = self._correr_con_salida("b")
        self.assertEqual(status, 0, salida)
        self.assertTrue(self.codex_log_path.exists(), salida)
        self.assertIn(self.kid, self._prompt())

    def test_desde_un_suelto_b_frena_y_a_pasa(self):
        self._frenada()
        self.assertEqual(self._motivos("main", "b"), ["critico_abierto"])
        self.assertEqual(self._motivos("main", "a"), [])

    def test_desde_un_intent_b_frena(self):
        self._nacer()
        self.git("checkout", "-q", "rama")
        self.commit({RUTA: texto(2), "intent/x/avance.md": "v\n"})
        self._codex((RUTA,), criticos=self._contesta("arreglado"))
        self.assertEqual(self._correr(), 0)
        self.assertEqual(self._motivos("main", "b"), ["critico_abierto"])
        self.assertEqual(self._motivos("main", "rama"), [])

    def test_mantenido_deja_frenada_a_b_y_no_a_a(self):
        self._frenada()
        antes = len([e for e in self._eventos() if e["evento"] == "critico"])
        self._volver_a_correr("mantenido")
        self.assertEqual(len([e for e in self._eventos() if e["evento"] == "critico"]), antes)
        self.assertEqual(self._motivos("main", "b"), ["critico_abierto"])
        self.assertEqual(self._motivos("main", "a"), [])

    def test_arreglado_en_b_pasan_las_dos(self):
        self._frenada()
        self.git("checkout", "-q", "b")
        self.commit({RUTA: texto(4)})
        self._volver_a_correr("arreglado")
        self.assertEqual(self._motivos("main", "b"), [])
        self.assertEqual(self._motivos("main", "a"), [])

    def test_el_arreglo_de_otra_rama_no_lo_reabre_para_la_que_ya_lo_arreglo(self):
        self._frenada()
        origen = self.git("rev-parse", "b").strip()
        self.git("checkout", "-q", "b")
        self.commit({RUTA: texto(4)})
        self._volver_a_correr("arreglado")
        self.git("checkout", "-q", "-B", "b2", origen)
        self.commit({RUTA: texto(5)})
        self._responder((RUTA,), criticos=self._contesta("arreglado"))
        self.assertEqual(self._correr("b2"), 0)
        self.assertEqual(self._motivos("main", "b"), [])
        self.assertEqual(self._motivos("main", "b2"), [])

    def _traer_main(self, lado):
        self._frenada()
        base = self.git("rev-parse", "main").strip()
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--ff-only", "a")
        self.git("checkout", "-q", "b")
        self.git("merge", "-q", "--no-edit", "-X", lado, "main")
        return base

    def test_traer_main_conservando_el_defecto_se_pregunta_y_frena(self):
        self._traer_main("ours")
        self._volver_a_correr("mantenido")
        self.assertEqual(self._motivos("main", "b"), ["critico_abierto"])

    def test_traer_main_tomando_su_arreglo_pasa_al_confirmarlo(self):
        self._traer_main("theirs")
        self.commit({RUTA: texto(2, "x = 1\n")})
        self._volver_a_correr("arreglado")
        self.assertEqual(self._motivos("main", "b"), [])

    def test_integrado_el_arreglo_no_frena_a_quien_parte_de_main(self):
        base = self._traer_main("ours")
        self.assertEqual(self._motivos(base, "a"), [])
        self._suelto("c", {RUTA: texto(6)})
        self.assertEqual(self._motivos("main", "c"), [])

    def test_rebasada_con_otro_commit_se_pregunta_y_el_arreglo_en_otro_archivo_la_libera(self):
        self._frenada()
        self._rebasar()
        self.commit({"hooks/o.py": "x = 1\n"})
        self._volver_a_correr("mantenido", (RUTA, "hooks/o.py"))
        self.assertEqual(self._motivos("main", "b"), ["critico_abierto"])
        self.commit({"hooks/o.py": "x = 2\n"})
        self._volver_a_correr("arreglado", (RUTA, "hooks/o.py"))
        self.assertEqual(self._motivos("main", "b"), [])

    def test_salteada_con_el_mismo_contenido_y_solo_el_arbol_frena(self):
        self._frenada()
        self.git("checkout", "-q", "-B", "s", "main")
        self.commit({RUTA: texto(3), "hooks/o.py": "x = 1\n"})  # ningún recibo cubre esta lista
        with contextlib.chdir(self.repo):
            alc = self.integridad.alcance("main", "s")
            self.integridad.anotar({"evento": "permiso", "que": "saltear", "critico": None,
                                    "huella": self.integridad.huella(alc["lista"]),
                                    "referencia": "msg_s"})
        arbol = self.git("rev-parse", "s^{tree}").strip()
        self.assertEqual(self._motivos("main", arbol), ["critico_abierto"])

    def test_arreglo_en_otro_archivo_de_la_misma_rama_queda_cerrado(self):
        self._nacer()
        self.commit({"hooks/o.py": "x = 1\n"})
        self._volver_a_correr("arreglado", (RUTA, "hooks/o.py"))
        self.assertEqual(self._motivos("main", "b"), [])
        self.commit({"docs/nota.md": "n\n"})
        self.assertEqual(self._motivos("main", "b"), [])

    def test_commit_que_no_lo_toca_se_pregunta_igual(self):
        self._frenada()
        self.git("checkout", "-q", "b")
        self.commit({"hooks/o.py": "x = 1\n"})
        self._volver_a_correr("mantenido", (RUTA, "hooks/o.py"))
        self.assertEqual(self._motivos("main", "b"), ["critico_abierto"])

    def _rebasar(self):
        self.git("checkout", "-q", "main")
        self.commit({"docs/nota.md": "n\n"})
        self.git("rebase", "-q", "main", "b")

    def test_rebasada_sin_cambios_sigue_frenada(self):
        self._frenada()
        self._rebasar()
        self.assertEqual(self._motivos("main", "b"), ["critico_abierto"])

    def test_rebasada_frenada_se_puede_volver_a_revisar(self):
        self._frenada()
        self._rebasar()
        self._volver_a_correr("arreglado")
        self.assertEqual(self._motivos("main", "b"), [])

    def test_squash_con_solo_el_arbol_frena(self):
        self._frenada()
        arbol = self.git("rev-parse", "b^{tree}").strip()
        self.assertEqual(self._motivos("main", arbol), ["critico_abierto"])

    def test_salteada_frena_igual(self):
        self._frenada()
        with contextlib.chdir(self.repo):
            alc = self.integridad.alcance("main", "b")
            self.integridad.anotar({"evento": "permiso", "que": "saltear", "critico": None,
                                    "huella": self.integridad.huella(alc["lista"]),
                                    "referencia": "msg_s"})
        self.assertEqual(self._motivos("main", "b"), ["critico_abierto"])

    def test_si_el_commit_del_cierre_ya_no_existe_el_cierre_vale(self):
        self._frenada()
        self.git("checkout", "-q", "main")
        self.git("branch", "-qD", "a")
        self.git("reflog", "expire", "--expire=now", "--all")
        self.git("gc", "-q", "--prune=now")
        self.assertEqual(self._motivos("main", "b"), [])

    def test_refutado_cierra_en_b(self):
        self._frenada()
        with contextlib.chdir(self.repo):
            self.integridad.anotar({"evento": "replica", "critico": self.kid, "worker": "ctx_rev",
                                    "evidencia": "no falla"})
        self._volver_a_correr("retirado")
        self.assertEqual(self._motivos("main", "b"), [])

    def test_critico_de_intent_cierra_en_todas_las_ramas(self):
        self.git("checkout", "-q", "-B", "b", "main")
        self.commit({RUTA: texto(3), "intent/x/avance.md": "b\n"})
        self._codex((RUTA,), hallazgos=[hallazgo_base(RUTA, 2, "return 3")])
        self.assertEqual(self._correr("b"), 0)
        [self.kid] = self._criticos()
        self.git("checkout", "-q", "-B", "a", "main")
        self.commit({RUTA: texto(2), "intent/x/avance.md": "a\n"})
        self._codex((RUTA,), criticos=self._contesta("arreglado"))
        self.assertEqual(self._correr("a"), 0)
        self.assertEqual(self._motivos("main", "b"), [])
        status, salida = self._correr_con_salida("b")
        self.assertEqual(status, 0, salida)
        self.assertIn("Ya está revisado", salida)


class SalidasDeLaRamaFrenada(BasePermisos):
    """k_1 nace en `rama` y lo cierra una revisión de `ajena`, que sale de main."""

    def setUp(self):
        super().setUp()
        self.base = self.git("rev-parse", "main")
        self.head = self.commit({"src/a.py": "a = 2\n"})
        self.lista = self._lista(self.head)
        self.poner_modo("freno", sueltos=True)
        self.sembrar_revision_y_critico(self.base, self.head, self.lista, intent=None)
        self.git("checkout", "-qB", "ajena", self.base)
        self.ajena = self.commit({"src/a.py": "a = 3\n"})
        self.git("checkout", "-q", "rama")

    def _lista(self, commit):
        return [["src/a.py", self.oid(self.base, "src/a.py"), self.oid(commit, "src/a.py")]]

    def _revision(self, commit, rev_id, intent=None, pasada=2):
        previa = next(e for e in self.eventos() if e["evento"] == "revision")
        self.sembrar({**previa, "id": rev_id, "commit": commit, "intent": intent,
                      "lista": self._lista(commit), "pasada": pasada})

    def _cerrar(self, rev_id):
        previo = [e for e in self.eventos() if e["evento"] == "critico"][-1]
        self.sembrar({**previo, "estado": "arreglado", "referencia": rev_id})

    def _cerrado_en_ajena(self):
        self._revision(self.ajena, "i_2")
        self._cerrar("i_2")

    def test_aceptar_sirve_de_salida_y_usa_la_revision_propia(self):
        self._cerrado_en_ajena()
        res = self.cli("pedir", "aceptar", "k_1")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        asunto, cuerpo = res.stdout.splitlines()
        self.responder_denis("msg_a1", asunto, cuerpo)
        res = self.cli("habilitar", "--pregunta", "msg_a1")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        permiso = next(e for e in self.eventos() if e["evento"] == "permiso")
        self.assertEqual(permiso["huella"], self._huella(self.lista))
        self.assertEqual(self.eventos()[-1]["estado"], "aceptado")

    def test_aceptar_un_abierto_ignora_la_revision_de_otra_rama(self):
        self._revision(self.ajena, "i_2")
        res = self.cli("pedir", "aceptar", "k_1")
        asunto, cuerpo = res.stdout.splitlines()
        self.responder_denis("msg_a1", asunto, cuerpo)
        self.assertEqual(self.cli("habilitar", "--pregunta", "msg_a1").returncode, 0)
        permiso = next(e for e in self.eventos() if e["evento"] == "permiso")
        self.assertEqual(permiso["huella"], self._huella(self.lista))

    def _huella(self, lista):
        from test_integridad_permisos import cargar
        return cargar().huella(lista)

    def test_refutar_sirve_de_salida(self):
        self._cerrado_en_ajena()
        self.preparar_worker()
        res = self.cli("refutar", "--critico", "k_1", "--worker", "ctx_rev")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(self.eventos()[-1]["evento"], "replica")

    def test_cerrado_en_su_propia_rama_se_rechaza(self):
        arreglo = self.commit({"src/a.py": "a = 4\n"})
        self._revision(arreglo, "i_2")
        self._cerrar("i_2")
        self.preparar_worker()
        for args in (("pedir", "aceptar", "k_1"), ("refutar", "--critico", "k_1", "--worker", "ctx_rev")):
            res = self.cli(*args)
            self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
            self.assertIn("no está abierto", res.stdout)

    def test_si_el_commit_del_cierre_no_existe_el_cierre_vale(self):
        previa = next(e for e in self.eventos() if e["evento"] == "revision")
        self.sembrar({**previa, "id": "i_2", "commit": "1" * 40})
        self._cerrar("i_2")
        res = self.cli("pedir", "aceptar", "k_1")
        self.assertEqual(res.returncode, 4, res.stdout + res.stderr)

    def test_saltear_lista_el_critico_cerrado_en_otra_rama(self):
        self.commit({"intent/x/intent.md": "# x\nEstado: aceptado\n"})
        self.commit({"hooks/h.py": "h = 1\n"})
        previa = next(e for e in self.eventos() if e["evento"] == "revision")
        cabeza = self.git("rev-parse", "HEAD")
        fila = ["hooks/h.py", None, self.oid(cabeza, "hooks/h.py")]
        self.sembrar({**previa, "id": "i_3", "commit": cabeza, "lista": [fila]})
        critico = next(e for e in self.eventos() if e["evento"] == "critico")
        self.sembrar({**critico, "id": "k_2", "revision": "i_3", "ruta": "hooks/h.py"})
        self._revision(self.ajena, "i_2")
        previo = [e for e in self.eventos() if e["evento"] == "critico"][-1]
        self.sembrar({**previo, "estado": "arreglado", "referencia": "i_2"})
        res = self.cli("pedir", "saltear", "--rama", "rama")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("k_2", res.stdout)

    def _replica_vista(self, commit, intent):
        self.sembrar({"evento": "replica", "fecha": "2026-12-30T00:02:00+00:00", "critico": "k_1",
                      "worker": "ctx_rev", "evidencia": "no falla"})
        self._revision(commit, "i_9", intent=intent)
        return self.cli("pedir", "aceptar", "k_1").stdout

    def test_replica_contestada_desde_una_revision_de_intent(self):
        despues = self.commit({"src/b.py": "b = 9\n"})
        self.assertIn("Codex ya lo mantuvo", self._replica_vista(despues, "intent/x"))

    def test_replica_no_contestada_por_otra_rama(self):
        salida = self._replica_vista(self.ajena, None)
        self.assertIn("Otro agente lo discute.", salida)
        self.assertNotIn("Codex ya lo mantuvo", salida)


if __name__ == "__main__":
    unittest.main()
