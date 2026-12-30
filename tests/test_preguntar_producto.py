"""Preguntas de producto, con el buzón de prueba y un repositorio descartable."""

from concurrent.futures import ThreadPoolExecutor
import errno
import json
import os
from pathlib import Path
import runpy
import shlex
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_traspaso

TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent / "skills/supervisar/scripts"
CLI = SCRIPTS / "preguntar-producto"
sys.path.insert(0, str(SCRIPTS))
import control

ESTADO = control._cargar_estado()
OPCIONES = ['Lista "breve" — Se lee rápido, incluso en el celular', "Tarjetas — Hay más espacio"]
TANDA = "lista@abcdef012345 2/3"
MOTIVO = "Prefiero ahorrar espacio"
PREGUNTA = "¿Cómo mostramos las tareas?"


class Producto(test_traspaso.TraspasoTestBase):
    def setUp(self):
        super().setUp()
        shutil.copy(TESTS / "orca/orca", self.bin_dir)
        self.respuesta = self.bin_dir / "orchestration-send.json"
        self.respuesta.write_text('{"ok":true, "result":{"messageId":"msg_uno"}}')
        self.registro = self.sup_dir / "producto.jsonl"
        self.contexto = self.repo / "lista.md"
        self.contexto.write_text("Una lista de tareas")
        self.env = dict(os.environ, PATH=f"{self.bin_dir}:{os.defpath}", FIXTURE_LOG=str(self.orca_calls),
                        FIXTURE_REPO=str(self.repo), HOME=str(self.home))
        self.base = ["--a", "run:run_demo"]
        self.args = self.base + ["--pregunta", PREGUNTA, "--opcion", OPCIONES[0], "--opcion", OPCIONES[1],
                                 "--prefiero", "1", "--motivo", MOTIVO, "--contexto", "lista.md", "--tanda", TANDA]

    def correr(self, args, **env):
        return subprocess.run([sys.executable, "-B", CLI, *args], cwd=self.repo, text=True,
                              capture_output=True, env={**self.env, **env}, timeout=10)

    def eventos(self):
        return [json.loads(line) for line in self.registro.read_text().splitlines()]

    def mensaje(self):
        args = json.loads(self.orca_calls.read_text().splitlines()[-1])
        self.assertEqual(args[:2], ["orchestration", "send"])
        self.assertIn("--json", args)
        self.assertEqual(args[args.index("--to") + 1], "run:run_demo")
        return args[args.index("--subject") + 1], args[args.index("--body") + 1]

    def test_sorteo_registro_y_mensaje_sin_marca(self):
        def invertir(opciones):
            opciones.reverse()

        with patch("secrets.SystemRandom.shuffle", side_effect=invertir) as sorteo, \
                patch.dict(os.environ, self.env), patch.object(sys, "argv", [str(CLI), *self.args]), \
                patch("pathlib.Path.cwd", return_value=self.repo), patch("sys.stdout") as salida:
            runpy.run_path(str(CLI), run_name="__main__")
            sorteo.assert_called_once()
            self.assertEqual(salida.buffer.write.call_args.args[0], self.respuesta.read_bytes() + b"\n")
        declarada, enviada = self.eventos()
        self.assertRegex(declarada["id"], r"^p_[a-f0-9]{12}$")
        self.assertEqual(declarada, dict(evento="declarada", id=declarada["id"], ts=declarada["ts"],
                                        pregunta=PREGUNTA, opciones=["a) " + OPCIONES[1], "b) " + OPCIONES[0]],
                                        preferida="b", motivo=MOTIVO, contexto="lista.md", tanda=TANDA))
        self.assertEqual(enviada, dict(evento="enviada", id=declarada["id"], ts=enviada["ts"],
                                      msg_id="msg_uno", reemplaza=None))
        asunto, cuerpo = self.mensaje()
        self.assertEqual(asunto, "pregunta: " + PREGUNTA)
        self.assertEqual(ESTADO.question_fields(cuerpo), (declarada["opciones"], " · ".join(declarada["opciones"]),
                                                         None, "lista.md", ""))
        lote = ESTADO.question_batch(cuerpo)
        self.assertEqual(f"{lote['id']} {lote['k']}/{lote['n']}", TANDA)
        self.assertNotIn(MOTIVO, cuerpo)

    def test_rechaza_marca_en_cada_campo_publico(self):
        for marca in ("Recomendada", "★", "PREFIERO", "mi elección", "yo elegiría"):
            for campo in ("--pregunta", "--opcion", "--contexto", "--resumen"):
                with self.subTest(marca=marca, campo=campo):
                    args = self.args + ["--resumen", "Dos vistas"]
                    if campo == "--contexto":
                        (self.repo / marca).touch()
                        args[args.index(campo) + 1] = marca
                    else:
                        args[args.index(campo) + 1] += " " + marca
                    res = self.correr(args)
                    self.assertNotEqual(res.returncode, 0)
                    self.assertIn(campo, res.stderr)
                    self.assertNotIn(PREGUNTA, res.stderr)
        self.assertFalse(self.orca_calls.exists())

    def test_opcion_invalida_identificada(self):
        for texto in ("Sin argumento", " — Algo", "Algo — ", "A — " + "x" * 147, "A — x · y",
                      "A — x|y", "A — x\ny", "A — opciones: a) otra"):
            with self.subTest(texto=texto):
                args = self.args.copy()
                args[args.index("--opcion") + 1] = texto
                res = self.correr(args)
                self.assertNotEqual(res.returncode, 0)
                self.assertIn("--opcion 1", res.stderr)
                self.assertNotIn(texto, res.stderr)
        self.assertFalse(self.orca_calls.exists())

    def test_faltantes_y_limites(self):
        for campo in ("--prefiero", "--motivo"):
            args = self.args.copy()
            i = args.index(campo)
            del args[i:i+2]
            self.assertIn(campo, self.correr(args).stderr)
        for campo, valor in (("--prefiero", "0"), ("--prefiero", "3"), ("--tanda", "mal"),
                             ("--motivo", " "), ("--a", "term_x"), ("--contexto", "ausente")):
            args = self.args.copy()
            args[args.index(campo) + 1] = valor
            res = self.correr(args)
            self.assertNotEqual(res.returncode, 0)
            self.assertIn(campo, res.stderr)
        self.assertFalse(self.orca_calls.exists())

    def test_no_confunde_dos_opciones_iguales_ni_corta_el_motivo_al_repreguntar(self):
        for campo, valor in (("--opcion", OPCIONES[1]), ("--motivo", "m" * 500)):
            args = self.args.copy()
            args[args.index(campo) + 1] = valor
            res = self.correr(args)
            self.assertNotEqual(res.returncode, 0)
            self.assertIn(campo, res.stderr)
        self.assertFalse(self.orca_calls.exists())

    def test_orca_sin_confirmacion(self):
        for respuesta in ("", '{"ok":true,"result":{}}', '{"ok":false,"result":{"messageId":"msg_error"}}'):
            self.respuesta.write_text(respuesta)
            res = self.correr(self.args)
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("buzón", res.stderr)
            self.assertEqual(res.stdout, "")
        self.assertEqual([e["evento"] for e in self.eventos()], ["declarada"] * 3)

    def test_logs_identifican_el_envio_sin_mostrar_la_decision(self):
        res = self.correr(self.args)
        self.assertEqual(res.returncode, 0, res.stderr)
        lineas = res.stderr.splitlines()
        log = json.loads(lineas[0])
        self.assertEqual((log["unit_id"], log["msg_id"], log["outcome"]),
                         (self.eventos()[0]["id"], "msg_uno", "success"))
        self.assertEqual(lineas[1:], self.eventos()[0]["opciones"])
        for privado in (MOTIVO, PREGUNTA, "preferida"):
            self.assertNotIn(privado, res.stderr)
        res = self.correr(self.args + ["--desconocido", MOTIVO])
        self.assertNotEqual(res.returncode, 0)
        self.assertNotIn(MOTIVO, res.stderr)
        self.assertEqual(len(self.orca_calls.read_text().splitlines()), 1)

    def test_no_inyecta_un_reemplazo_en_el_asunto(self):
        args = self.args.copy()
        args[args.index("--pregunta") + 1] += " reemplaza a msg_otra"
        res = self.correr(args)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("--pregunta", res.stderr)
        self.assertFalse(self.orca_calls.exists())

    def test_reenvio_y_repregunta_tras_linea_rota(self):
        res = self.correr(self.args + ["--resumen", "Dos vistas"])
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout, self.respuesta.read_text() + "\n")
        self.assertNotIn(MOTIVO, res.stdout + res.stderr)
        asunto, cuerpo = self.mensaje()
        declarada = self.eventos()[0]
        with self.registro.open("ab") as f:
            f.write(b'{roto\xff\n')
        self.respuesta.write_text('{"ok":true,"result":{"messageId":"msg_dos"}}')
        res = self.correr(self.base + ["--reemplaza", "msg_uno", "--resumen", "Dos vistas"])
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout, self.respuesta.read_text() + "\n")
        self.assertEqual(res.stderr.splitlines()[1:], declarada["opciones"])
        self.assertEqual(self.mensaje(), (asunto + " · reemplaza a msg_uno", cuerpo))
        res = self.correr(self.base + ["--reemplaza", "msg_dos", "--decir-preferida"])
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(res.stdout, self.respuesta.read_text() + "\n")
        self.assertEqual(res.stderr.splitlines()[2:], declarada["opciones"])
        nuevo, texto = self.mensaje()
        self.assertEqual(nuevo, asunto + " · reemplaza a msg_dos")
        self.assertEqual(ESTADO.question_fields(texto)[:4], ESTADO.question_fields(cuerpo)[:4])
        resumen = ESTADO.question_fields(texto)[4]
        self.assertIn(declarada["preferida"] + ")", resumen)
        self.assertIn(MOTIVO, resumen)
        self.assertNotIn(MOTIVO, res.stderr)
        self.assertNotIn("preferida", res.stderr)
        lineas = self.registro.read_bytes().splitlines()
        self.assertEqual(len(lineas), 5)
        for linea, anterior in zip(lineas[-2:], ("msg_uno", "msg_dos")):
            evento = json.loads(linea)
            self.assertEqual((evento["id"], evento["reemplaza"]), (declarada["id"], anterior))

    def test_reemplazo_desconocido_o_con_cambios(self):
        for args in (self.base + ["--reemplaza", "msg_otra"], self.args + ["--reemplaza", "msg_otra"],
                     self.args + ["--decir-preferida"]):
            self.assertNotEqual(self.correr(args).returncode, 0)
        self.assertFalse(self.orca_calls.exists())

    def test_no_sale_si_el_registro_es_de_solo_lectura(self):
        with patch.dict(os.environ, self.env), patch.object(sys, "argv", [str(CLI), *self.args]), \
                patch.object(Path, "cwd", return_value=self.repo), \
                patch.object(control, "agregar", side_effect=OSError(errno.EROFS, "read only")), \
                self.assertRaises(SystemExit) as salida, self.assertLogs(level="ERROR") as logs:
            runpy.run_path(str(CLI), run_name="__main__")
        self.assertNotEqual(salida.exception.code, 0)
        self.assertIn("solo lectura", logs.output[0])
        self.assertIn("no se mandó", logs.output[0])
        self.assertIn("registro_solo_lectura", logs.output[0])
        self.assertFalse(self.orca_calls.exists())

    def test_falla_orca_y_falla_al_anotar_enviada(self):
        res = self.correr(self.args, FIXTURE_FAIL="orchestration send")
        self.assertNotEqual(res.returncode, 0)
        log = json.loads(res.stderr)
        self.assertEqual(log["code"], "fixture_error")
        self.assertIn("buzón", log["detail"])
        self.assertEqual([e["evento"] for e in self.eventos()], ["declarada"])
        with patch.dict(os.environ, self.env), patch.object(sys, "argv", [str(CLI), *self.args]), \
                patch.object(Path, "cwd", return_value=self.repo), \
                patch.object(control, "agregar", side_effect=[None, OSError()]), \
                self.assertRaises(SystemExit), self.assertLogs(level="ERROR") as logs:
            runpy.run_path(str(CLI), run_name="__main__")
        self.assertIn("msg_uno", logs.output[0])
        self.assertIn("enviada", logs.output[0])

    def test_error_de_orca_con_resultado_incierto_o_desconocido_manda_a_mirar_el_buzon(self):
        for codigo in (
            "runtime_timeout", "outcome_unknown", "in_progress", "runtime_unavailable",
            "client_disconnected", "internal_error", "TIMEOUT",
            "invalid_args extra", "pre_invalid_args", "run_not_found_extra",
        ):
            with self.subTest(codigo=codigo):
                self.respuesta.write_text(json.dumps({"ok": False, "error": {"code": codigo}}))
                res = self.correr(self.args)
                self.assertNotEqual(res.returncode, 0)
                log = json.loads(res.stderr)
                self.assertEqual(log["code"], codigo)
                self.assertIn("buzón", log["detail"])

    def test_error_de_orca_con_rechazo_seguro_dice_que_no_se_mando(self):
        for codigo in ("invalid_argument", "invalid_target", "run_not_found", "recipient_not_found"):
            with self.subTest(codigo=codigo):
                self.respuesta.write_text(json.dumps({"ok": False, "error": {"code": codigo}}))
                res = self.correr(self.args)
                self.assertNotEqual(res.returncode, 0)
                log = json.loads(res.stderr)
                self.assertEqual(log["code"], codigo)
                self.assertIn("no se mandó", log["detail"])
                self.assertNotIn("buzón", log["detail"])

    def test_control_error_expone_code_y_operation(self):
        error = control.ControlError("git rev-parse", "not_a_git_repo", "la carpeta no pertenece a un repo")
        with patch.dict(os.environ, self.env), patch.object(sys, "argv", [str(CLI), *self.args]), \
                patch.object(Path, "cwd", return_value=self.repo), \
                patch.object(control, "carpeta", side_effect=error), \
                self.assertRaises(SystemExit) as salida, self.assertLogs(level="ERROR") as logs:
            runpy.run_path(str(CLI), run_name="__main__")
        self.assertNotEqual(salida.exception.code, 0)
        payload = json.loads(logs.output[0].split(":", 2)[2])
        self.assertEqual((payload["operation"], payload["code"]), ("git rev-parse", "not_a_git_repo"))

    def test_filtro_de_marca_citas_y_formas(self):
        for palabra in ("recomendados", "recomendadas", "preferidos", "preferidas", "prefiere"):
            with self.subTest(permitida=palabra):
                args = self.args.copy()
                args[args.index("--pregunta") + 1] = f"¿Mostramos {palabra}?"
                res = self.correr(args)
                self.assertEqual(res.returncode, 0, res.stderr)
        for marca in ("recomendaría", "preferiría", "sugiero", "yo iría por",
                      "recomendado", "recomendada", "preferido", "preferida", "★", "prefiero"):
            with self.subTest(rechazada=marca):
                args = self.args.copy()
                args[args.index("--pregunta") + 1] += f" {marca}"
                res = self.correr(args)
                self.assertNotEqual(res.returncode, 0)
                self.assertEqual(json.loads(res.stderr)["code"], "marca")
        # Sin --reemplaza, ni siquiera entre «» pasa la marca.
        res = self.correr(self.args + ["--resumen", "«prefiero la b»"])
        self.assertNotEqual(res.returncode, 0)
        self.assertEqual(json.loads(res.stderr)["code"], "marca")
        # Con --reemplaza, lo que va entre «» no se revisa; el resto sí.
        res = self.correr(self.args)
        self.assertEqual(res.returncode, 0, res.stderr)
        res = self.correr(self.base + ["--reemplaza", "msg_uno", "--resumen", "«prefiero la b» y «recomendada»"])
        self.assertEqual(res.returncode, 0, res.stderr)
        res = self.correr(self.base + ["--reemplaza", "msg_uno", "--resumen", "«prefiero la b» y prefiero la a"])
        self.assertNotEqual(res.returncode, 0)
        self.assertEqual(json.loads(res.stderr)["code"], "marca")
        self.assertIn("--resumen", res.stderr)

    def test_doble_rotulo_dice_que_el_programa_pone_las_letras(self):
        for opcion in ("a) Uno — primero", "1) Dos — segundo", "H) Ocho — octavo"):
            with self.subTest(opcion=opcion):
                args = self.args.copy()
                args[args.index("--opcion") + 1] = opcion
                res = self.correr(args)
                self.assertNotEqual(res.returncode, 0)
                self.assertIn("--opcion 1", res.stderr)
                self.assertIn("letras", res.stderr)
        self.assertFalse(self.orca_calls.exists())

    def test_resumen_largo_solo_y_con_decir_preferida(self):
        res = self.correr(self.args + ["--resumen", "r" * 501])
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("--resumen", res.stderr)
        self.assertFalse(self.orca_calls.exists())
        args = self.args.copy()
        args[args.index("--motivo") + 1] = "m" * 100
        res = self.correr(args)
        self.assertEqual(res.returncode, 0, res.stderr)
        res = self.correr(self.base + ["--reemplaza", "msg_uno", "--decir-preferida", "--resumen", "r" * 450])
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("--resumen", res.stderr)
        self.assertEqual(len(self.orca_calls.read_text().splitlines()), 1)

    def test_pasa_from_con_la_terminal(self):
        res = self.correr(self.args, ORCA_TERMINAL_HANDLE="term_prueba")
        self.assertEqual(res.returncode, 0, res.stderr)
        args = json.loads(self.orca_calls.read_text().splitlines()[-1])
        self.assertEqual(args[args.index("--from") + 1], "term_prueba")

    def test_cantidad_de_opciones_y_ocho_al_maximo(self):
        una = self.base + ["--pregunta", PREGUNTA, "--opcion", OPCIONES[0],
                           "--prefiero", "1", "--motivo", MOTIVO, "--contexto", "lista.md"]
        nueve_ops = [f"Op{i} — arg {i}" for i in range(1, 10)]
        nueve = self.base + ["--pregunta", PREGUNTA] + [x for op in nueve_ops for x in ("--opcion", op)] + [
            "--prefiero", "1", "--motivo", MOTIVO, "--contexto", "lista.md"]
        for args in (una, nueve):
            res = self.correr(args)
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("--opcion", res.stderr)
        self.assertFalse(self.orca_calls.exists())
        ocho_ops = [f"Op{i} — " + "x" * (147 - len(f"Op{i} — ")) for i in range(1, 9)]
        for op in ocho_ops:
            self.assertEqual(len(op), 147)
        ocho = self.base + ["--pregunta", PREGUNTA] + [x for op in ocho_ops for x in ("--opcion", op)] + [
            "--prefiero", "1", "--motivo", MOTIVO, "--contexto", "lista.md"]
        res = self.correr(ocho)
        self.assertEqual(res.returncode, 0, res.stderr)
        _, cuerpo = self.mensaje()
        leidas = ESTADO.question_fields(cuerpo)[0]
        self.assertEqual(len(leidas), 8)
        self.assertEqual(leidas, self.eventos()[0]["opciones"])
        for op in leidas:
            self.assertEqual(len(op.encode("utf-16-le")) // 2, 150)

    def test_dos_agentes_comparten_registro(self):
        with ThreadPoolExecutor(2) as pool:
            resultados = list(pool.map(self.correr, [self.args, self.args]))
        for res in resultados:
            self.assertEqual(res.returncode, 0, res.stderr)
        eventos = self.eventos()
        self.assertEqual(len(eventos), 4)
        self.assertEqual(len({e["id"] for e in eventos}), 2)
        for identificador in {e["id"] for e in eventos}:
            self.assertEqual([e["evento"] for e in eventos if e["id"] == identificador], ["declarada", "enviada"])

    def test_hook_permite_preguntar_tras_orden_de_traspaso(self):
        self._instalar_orca_falso()
        test_traspaso._escribir_transcript(self.transcript, [300_000] * 6)
        self._assert_denegado(self._pre_bash("orca worktree create --name x --branch feat/x"))
        self._assert_permitido(self._pre_bash(shlex.join(["python3", str(CLI), *self.args])))
