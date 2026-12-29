"""Adversarial tests for delivery 1 of intent/preguntas-por-canal (guardia).

Tests that fail reveal confirmed bugs in the current code; passing tests cover
gaps not exercised by test_guardia.py or test_adversario_guardia.py.
"""

from datetime import timedelta
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

TESTS = Path(__file__).resolve().parent
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

import test_guardia  # noqa: E402

GUARDIA = test_guardia.GUARDIA
ACTIVACION = test_guardia.ACTIVACION


def _gt():
    return test_guardia.GuardiaTest


class GuardiaAdversarioPpcTest(unittest.TestCase):
    def setUp(self):
        _gt().setUp(self)

    def _init_repo(self, *a, **kw): return _gt()._init_repo(self, *a, **kw)
    _estado_report = staticmethod(test_guardia.GuardiaTest._estado_report)
    def _write_orca_state(self, *a, **kw): return _gt()._write_orca_state(self, *a, **kw)
    def _write_estado_state(self, *a, **kw): return _gt()._write_estado_state(self, *a, **kw)
    def _install_fake_commands(self, *a, **kw): return _gt()._install_fake_commands(self, *a, **kw)
    def _env(self, *a, **kw): return _gt()._env(self, *a, **kw)
    def _run(self, *a, **kw): return _gt()._run(self, *a, **kw)
    def _advance(self, *a, **kw): return _gt()._advance(self, *a, **kw)
    def _orca_calls(self, *a, **kw): return _gt()._orca_calls(self, *a, **kw)
    def _notify_calls(self, *a, **kw): return _gt()._notify_calls(self, *a, **kw)
    _sin_lanzamientos = _gt()._sin_lanzamientos
    _evento = staticmethod(test_guardia.GuardiaTest._evento)
    def _envios(self, *a, **kw): return _gt()._envios(self, *a, **kw)
    def _asuntos(self, *a, **kw): return _gt()._asuntos(self, *a, **kw)
    def _pasada(self, *a, **kw): return _gt()._pasada(self, *a, **kw)
    def _guardado(self, *a, **kw): return _gt()._guardado(self, *a, **kw)
    def _caida_alpha(self, *a, **kw): return _gt()._caida_alpha(self, *a, **kw)
    def _prender_bot(self, *a, **kw): return _gt()._prender_bot(self, *a, **kw)
    def _reconocer(self, *a, **kw): return _gt()._reconocer(self, *a, **kw)
    def _pregunta(self, *a, **kw): return _gt()._pregunta(self, *a, **kw)
    def _abiertas(self, *a, **kw): return _gt()._abiertas(self, *a, **kw)
    def _sin_item(self): return _gt()._sin_item(self)

    # --- Hallazgos en guardia ---

    def test_bot_reconocidas_tipos_raros_deben_ser_invalid_contract(self):
        """version=true, at=NaN/Infinity/-Infinity/true/false must be rejected as invalid_contract."""
        archivo = self._prender_bot()
        self._abiertas(self._pregunta("msg_p1", edad=700))
        now = int(self.clock.timestamp())
        casos = {
            "version_true": json.dumps({"version": True, "activacion": ACTIVACION, "at": now, "reconocidas": []}),
            "at_nan": f'{{"version": 1, "activacion": "{ACTIVACION}", "at": NaN, "reconocidas": []}}',
            "at_infinity": f'{{"version": 1, "activacion": "{ACTIVACION}", "at": Infinity, "reconocidas": []}}',
            "at_neg_infinity": f'{{"version": 1, "activacion": "{ACTIVACION}", "at": -Infinity, "reconocidas": []}}',
            "at_true": json.dumps({"version": 1, "activacion": ACTIVACION, "at": True, "reconocidas": []}),
            "at_false": json.dumps({"version": 1, "activacion": ACTIVACION, "at": False, "reconocidas": []}),
        }
        for nombre, contenido in casos.items():
            with self.subTest(nombre):
                (self.control_dir / "guardia.json").unlink(missing_ok=True)
                (self.logs_dir / "orca.jsonl").unlink(missing_ok=True)
                (self.logs_dir / "notify.jsonl").unlink(missing_ok=True)
                archivo.write_text(contenido, encoding="utf-8")
                ev = self._pasada()
                self.assertEqual(
                    ev.get("bot_archivo"), "invalid_contract",
                    f"{nombre}: se esperaba bot_archivo='invalid_contract', llegó evento={ev}",
                )
                self.assertEqual(self._sin_item(), [])

    def test_bot_reconocidas_invalido_o_gigante_degrada_la_pasada(self):
        """A corrupt or oversized bot-reconocidas.json should mark the pass degraded."""
        archivo = self._prender_bot()
        self._abiertas(self._pregunta("msg_p1", edad=700))
        archivo.write_bytes(b"{" + b"a" * (4 * 1024 * 1024 + 10))
        ev = self._pasada()
        self.assertEqual(ev.get("bot_archivo"), "too_large")
        self.assertEqual(
            ev["outcome"], "degraded",
            f"con bot-reconocidas.json > 4 MiB la pasada salió {ev['outcome']}/{ev['code']}",
        )

    def test_rollback_guardia_vieja_con_reinicio_sin_push_queda_trabado(self):
        """Rolling back to origin/main guardia with a reinicio written by new guardia traps the episode."""
        vieja_dir = self.base / "vieja_scripts"
        vieja_dir.mkdir()
        scripts_real = TESTS.parent / "skills" / "supervisar" / "scripts"
        for entry in scripts_real.iterdir():
            if entry.is_file() and entry.name != "guardia":
                (vieja_dir / entry.name).symlink_to(entry)
        vieja_code = subprocess.check_output(
            ["git", "show", "origin/main:supervisar/skills/supervisar/scripts/guardia"],
            cwd=TESTS.parents[1],
            text=True,
        )
        vieja = vieja_dir / "guardia"
        vieja.write_text(vieja_code, encoding="utf-8")
        vieja.chmod(0o755)

        # Nueva guardia emite reinicio:boot-2 (sin campo `push`).
        self._pasada()
        self.boot_id_file.write_text("boot-2\n", encoding="utf-8")
        self._write_orca_state(ok=False)
        ev_new = self._pasada()
        self.assertIn("reinicio:boot-2", self._guardado()["episodios"])
        self.assertNotIn("push", self._guardado()["episodios"]["reinicio:boot-2"])
        self.assertEqual(ev_new["episodios_activos"], 1)

        # Se vuelve a la guardia vieja con Orca y proyectos sanos.
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"}],
            terminals=[{"handle": "term_sup_alpha", "worktreePath": str(self.alpha), "verdict": "live"}],
        )
        for _ in range(3):
            res = subprocess.run(
                [sys.executable, str(vieja)],
                env=self._env(),
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self._advance(3)
        data = self._guardado()
        self.assertNotIn(
            "reinicio:boot-2", data["episodios"],
            f"tras volver a la guardia vieja, reinicio:boot-2 quedó trabado para siempre: {data['episodios']}",
        )

    def test_proyecto_omitido_por_orca_no_cierra_ni_repite_sin_item(self):
        """A temporary omission from `orca repo list` should not close sin-item or cause a duplicate alert."""
        self._prender_bot()
        self._abiertas(self._pregunta("msg_p1", edad=700))
        self._reconocer()
        (self.base / "send_mode.txt").write_text("fail", encoding="utf-8")
        self._pasada()
        self.assertEqual(len(self._sin_item()), 1)
        self.assertEqual(len(self._guardado()["avisos_sin_entregar"]), 0)

        # Orca omite alpha en una pasada (pero gamma sigue listado, así no dispara empty_repo_list).
        gamma = self._init_repo("gamma", with_run=True, terminal="term_sup_gamma")
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_gamma", "path": str(gamma), "displayName": "gamma", "kind": "git"}],
            terminals=[{"handle": "term_sup_gamma", "worktreePath": str(gamma), "verdict": "live"}],
        )
        self._write_estado_state({str(gamma): {"ok": True, "report": self._estado_report("gamma")}})
        self._reconocer()
        self._pasada()

        # Orca vuelve a listar alpha con msg_p1 todavía abierta.
        self._write_orca_state(
            ok=True,
            repos=[
                {"id": "repo_alpha", "path": str(self.alpha), "displayName": "alpha", "kind": "git"},
                {"id": "repo_gamma", "path": str(gamma), "displayName": "gamma", "kind": "git"},
            ],
            terminals=[
                {"handle": "term_sup_alpha", "worktreePath": str(self.alpha), "verdict": "live"},
                {"handle": "term_sup_gamma", "worktreePath": str(gamma), "verdict": "live"},
            ],
        )
        self._write_estado_state({
            str(self.alpha): {"ok": True, "report": self._estado_report(
                "alpha", questions=[self._pregunta("msg_p1", edad=1200)])},
            str(gamma): {"ok": True, "report": self._estado_report("gamma")},
        })
        (self.base / "send_mode.txt").write_text("ok", encoding="utf-8")
        self._reconocer()
        self._pasada()
        self.assertEqual(
            len(self._sin_item()), 1,
            f"se repitió el aviso sin-item al volver alpha a repo list: {self._sin_item()}",
        )
        self.assertEqual(
            len(self._guardado()["avisos_sin_entregar"]), 0,
            "se registró avisos_sin_entregar cuando el episodio no había terminado",
        )

    def test_sin_item_otro_worktree_ilegible_no_cierra_ni_repite(self):
        """If Orca switches alpha to another worktree whose estado fails, sin-item should stay open."""
        self._prender_bot()
        self._abiertas(self._pregunta("msg_p1", edad=700))
        self._reconocer()
        self._pasada()
        self.assertEqual(len(self._sin_item()), 1)

        wt = self.base / "repos" / "alpha-wt"
        subprocess.run(
            ["git", "-C", str(self.alpha), "worktree", "add", "-q", "-b", "feat/wt", str(wt)],
            check=True,
        )
        self._write_orca_state(
            ok=True,
            repos=[{"id": "repo_alpha", "path": str(wt), "displayName": "alpha", "kind": "git"}],
            terminals=[{"handle": "term_sup_alpha", "worktreePath": str(wt), "verdict": "live"}],
        )
        self._write_estado_state({str(wt): {"ok": False}})
        self._reconocer()
        self._pasada()

        # Vuelve el estado en alpha-wt con msg_p1 todavía abierta.
        self._write_estado_state({
            str(wt): {"ok": True, "report": self._estado_report(
                "alpha", questions=[self._pregunta("msg_p1", edad=1200)])},
        })
        self._reconocer()
        self._pasada()
        self.assertEqual(
            len(self._sin_item()), 1,
            f"se repitió sin-item porque ilegibles compara project_paths y no common_dir: {self._sin_item()}",
        )

    # --- Cobertura de huecos (pasan hoy) ---

    def test_sin_item_pregunta_nueva_no_entra_en_episodio_ya_abierto_y_no_repite_vieja(self):
        """A second overdue question opens its own episode while the first stays covered without repeating."""
        self._prender_bot()
        self._abiertas(self._pregunta("msg_p1", edad=700))
        self._reconocer()
        self._pasada()
        self.assertEqual(len(self._sin_item()), 1)
        self.assertEqual(len(self._guardado()["episodios"]), 1)

        self._abiertas(self._pregunta("msg_p1", edad=880), self._pregunta("msg_p2", edad=600))
        self._reconocer()
        self._pasada()
        self.assertEqual(len(self._sin_item()), 2)
        eps = self._guardado()["episodios"]
        self.assertEqual(len(eps), 2)
        # Ninguna pregunta entra en dos episodios.
        todas = [m for ep in eps.values() for m in ep["msgs"]]
        self.assertEqual(len(todas), len(set(todas)))

    def test_bot_reconocidas_fifo_y_a_medio_escribir_y_reloj_atras(self):
        """Non-regular files and truncated UTF-8 do not hang or crash; clock stepping back stays quiet."""
        archivo = self._prender_bot()
        self._abiertas(self._pregunta("msg_p1", edad=700))
        # FIFO sin escritor no debe bloquear.
        os.mkfifo(archivo)
        ev_fifo = self._pasada()
        self.assertEqual(ev_fifo.get("bot_archivo"), "not_regular_file")
        self.assertEqual(self._sin_item(), [])
        archivo.unlink()

        # UTF-8 cortado a la mitad.
        archivo.write_bytes(b'{"version":1,"activacion":"\xff')
        ev_utf = self._pasada()
        self.assertEqual(ev_utf.get("bot_archivo"), "invalid_json")
        # Van 2 pasadas seguidas (FIFO + UTF-8) con vencida -> abre bot-relevo una vez.
        self.assertEqual(self._sin_item(), ["El bot no confirma preguntas de alpha (orq-feat-a)"])

        # Reloj hacia atrás respecto a `at` no genera falso bot-relevo.
        (self.control_dir / "guardia.json").unlink()
        (self.logs_dir / "orca.jsonl").unlink(missing_ok=True)
        archivo.write_text(json.dumps({
            "version": 1, "activacion": ACTIVACION,
            "at": int((self.clock + timedelta(hours=1)).timestamp()),
            "reconocidas": ["msg_p1"],
        }), encoding="utf-8")
        self._pasada()
        self._pasada()
        self.assertEqual(self._sin_item(), [])

    def test_borde_desde_ms_exacto_y_un_milisegundo_antes(self):
        """Exact boundary at desde_ms and 1ms before."""
        desde = self.clock - timedelta(seconds=600)
        self._prender_bot(anteriores="no", desde=desde)
        antes = (desde - timedelta(milliseconds=1)).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
        igual = desde.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
        self._abiertas(
            self._pregunta("msg_antes", created_at=antes),
            self._pregunta("msg_igual", created_at=igual),
        )
        self._reconocer()
        self._pasada()
        self.assertEqual(self._sin_item(), ["alpha: una pregunta de orq-feat-a no aparece en el bot"])
        eps = [ep for k, ep in self._guardado()["episodios"].items() if k.startswith("sin-item:")]
        self.assertEqual(eps[0]["msgs"], ["msg_igual"])

    def test_bot_relevo_cierra_y_reabre_sin_perder_aviso_si_msg_vieja_se_contesta(self):
        """Closing the question tied to bot-relevo while another is overdue rotates to a new bot-relevo."""
        self._prender_bot()
        self._abiertas(self._pregunta("msg_p1", edad=700), self._pregunta("msg_p2", edad=400))
        self._reconocer(at=self.clock - timedelta(seconds=301))
        self._pasada()
        self._abiertas(self._pregunta("msg_p1", edad=880), self._pregunta("msg_p2", edad=580))
        self._reconocer(at=self.clock - timedelta(seconds=481))
        self._pasada()
        self.assertEqual(len(self._sin_item()), 1)
        self.assertEqual(self._guardado()["episodios"]["bot-relevo"]["msgs"], ["msg_p1"])
        # Se contesta msg_p1, queda msg_p2 vencida y bot-reconocidas sigue viejo.
        self._abiertas(self._pregunta("msg_p2", edad=760))
        self._reconocer(at=self.clock - timedelta(seconds=661))
        self._pasada()
        self.assertEqual(len(self._sin_item()), 2)
        self.assertEqual(self._guardado()["episodios"]["bot-relevo"]["msgs"], ["msg_p2"])

    def test_guardia_json_corrupto_sin_item_no_frena_caida(self):
        """A sin_item episode missing `msgs` in guardia.json is isolated and does not block crash alerts."""
        self._prender_bot()
        self._pasada()
        data = self._guardado()
        data["episodios"]["sin-item:roto:msg_1"] = {
            "kind": "sin_item", "projects": ["alpha"], "project_paths": [str(self.alpha.resolve())],
            "common_dirs": [str((self.alpha / ".git").resolve())],
            "message": "roto", "opened_at": "2026-12-20T15:00:00Z",
        }
        (self.control_dir / "guardia.json").write_text(json.dumps(data), encoding="utf-8")
        self._write_estado_state(self._caida_alpha())
        self._reconocer()
        ev = self._pasada()
        self.assertEqual(ev["outcome"], "degraded")
        self.assertEqual(ev["bot_error"], "KeyError")
        self.assertIn("pregunta: alpha: orquestador caído", self._asuntos())

    def test_prop_secuencias_bot_sin_item_y_relevo_semilla_fija(self):
        """Property test with fixed seed: no crash, no question text leak, no question in two episodes."""
        rng = random.Random(20261229)
        archivo = self._prender_bot(anteriores="si")
        for step in range(25):
            edad_base = 500 + step * 60
            qs = []
            for idx in range(3):
                if rng.random() < 0.6:
                    extra = {}
                    if rng.random() < 0.2:
                        extra["free_text"] = "secreto-libre"
                    if rng.random() < 0.2:
                        extra["options"] = ["a) Visto"]
                    qs.append(self._pregunta(f"msg_s{idx}", edad=edad_base - idx * 50, **extra))
            if rng.random() < 0.15:
                self._write_estado_state({str(self.alpha): {"ok": False}})
            else:
                self._abiertas(*qs)
            modo = rng.choices(["ok", "viejo", "otra", "roto"], weights=[0.5, 0.25, 0.15, 0.1])[0]
            if modo == "ok":
                self._reconocer(*(q["msg_id"] for q in qs if rng.random() < 0.5))
            elif modo == "viejo":
                self._reconocer(at=self.clock - timedelta(seconds=350))
            elif modo == "otra":
                self._reconocer(activacion="c" * 32)
            else:
                archivo.write_text("{roto", encoding="utf-8")
            ev = self._pasada()
            self.assertNotIn("confidencial", json.dumps([ev, self._guardado(), self._orca_calls(), self._notify_calls()]))
            eps_bot = [ep for ep in self._guardado()["episodios"].values() if ep.get("kind") == "sin_item"]
            msgs = [m for ep in eps_bot for m in ep["msgs"]]
            self.assertEqual(len(msgs), len(set(msgs)), f"step={step}: msg repetida en dos episodios: {eps_bot}")


if __name__ == "__main__":
    unittest.main()
