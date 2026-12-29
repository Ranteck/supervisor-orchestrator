import hashlib
import importlib.machinery
import importlib.util
import io
import json
import os
import re
from pathlib import Path
import runpy
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "supervisar" / "scripts"


class FrenoTests(unittest.TestCase):
    def setUp(self):
        # Heredada apuntaría fuera del repo descartable, también para lo que corre en este proceso.
        environ = mock.patch.dict(os.environ)
        environ.start()
        self.addCleanup(environ.stop)
        os.environ.pop("SUPERVISAR_CONTROL_DIR", None)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.scripts = SCRIPTS
        self.env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null",
                        HOME=str(self.root / "home"), XDG_RUNTIME_DIR=str(self.root))
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git(self.repo, "init", "-q", "-b", "main")
        self.git(self.repo, "config", "user.name", "Fixture")
        self.git(self.repo, "config", "user.email", "fixture@example.test")
        self.git(self.repo, "config", "supervisar.principal", "main")
        self.commit(self.repo, "normal", "base")
        self.remote = self.root / "remote.git"
        self.git(self.root, "init", "--bare", "-q", "-b", "main", str(self.remote))
        self.git(self.repo, "remote", "add", "origin", self.remote.as_uri())
        self.git(self.repo, "push", "-q", "-u", "origin", "main")
        self.wt = self.root / "worktree"
        self.git(self.repo, "worktree", "add", "-q", "-b", "feature", str(self.wt))
        self.state = self.repo / ".git" / "supervisar"
        self.state.mkdir()
        self.control = Path(self.env["HOME"]) / ".local/state/supervisar-control/repos" / hashlib.sha256(
            os.fsencode((self.repo / ".git").resolve())).hexdigest()
        (self.state / "run").write_text("run_sup\n")
        self.inbox = self.root / "inbox.json"
        self.inbox.write_text("[]")
        fake = self.root / "bin"
        fake.mkdir()
        (fake / "orca").write_text(
            "#!/usr/bin/env python3\nimport json, os\n"
            "from pathlib import Path\n"
            "print(json.dumps({'ok': True, 'result': {'messages': json.loads(Path(os.environ['FAKE_INBOX']).read_text())}}))\n"
        )
        (fake / "orca").chmod(0o755)
        self.env.update(PATH=f"{fake}:{self.env['PATH']}", FAKE_INBOX=str(self.inbox))

    def run_command(self, cwd, *args, input=None):
        # fake-gh lee stdin: heredado puede no dar EOF nunca.
        return subprocess.run(args, cwd=cwd, env=self.env, capture_output=True, text=True, input=input,
                              stdin=subprocess.DEVNULL if input is None else None)

    def git(self, cwd, *args, ok=True):
        result = self.run_command(cwd, "/usr/bin/git", *args)
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def freno(self, cwd, *args, input=None, ok=True):
        if not (self.scripts / "freno").exists():
            self.fail("falta el CLI freno que instala y aplica las puertas")
        result = self.run_command(cwd, str(self.scripts / "freno"), *args, input=input)
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def commit(self, cwd, path, body):
        target = cwd / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(body)
        self.git(cwd, "add", "--", path)
        self.git(cwd, "commit", "-qm", path)
        return self.git(cwd, "rev-parse", "HEAD").stdout.strip()

    def approve(self, cwd, operation="integrar", destination="main", command=(), stdin=None,
                id="msg_approval"):
        subject, body = self.ask(cwd, operation, destination, command, stdin)
        self.answered(cwd, subject, body, id)
        self.freno(cwd, "habilitar", "--pregunta", id)
        return id

    def ask(self, cwd, operation="integrar", destination="main", command=(), stdin=None):
        request = self.freno(cwd, "pedir", "--operacion", operation, "--destino",
                             destination, *command, input=stdin)
        return request.stdout.strip().split("\n", 1)

    def answered(self, cwd, subject, body, id):
        question = dict(id=id, created_at="2026-01-01T00:00:00Z", subject=subject,
                        body=body, from_handle="run:run_worker", to_handle="run:run_sup")
        answer = dict(id=id + "_answer", created_at="2026-01-01T00:01:00Z",
                      subject="Re: " + subject, body="a", from_handle="run:run_sup",
                      to_handle="run:run_worker", thread_id=id)
        messages = json.loads(self.inbox.read_text())
        self.inbox.write_text(json.dumps(messages + [question, answer]))
        with (self.state / "respuestas.jsonl").open("a") as output:
            output.write(json.dumps({"reply_id": answer["id"], "canal": "panel"}) + "\n")

    def assert_rejected(self, cwd, subject, body, id):
        self.answered(cwd, subject, body, id)
        journal = self.control / "frenos.jsonl"
        before = journal.read_bytes() if journal.exists() else None
        result = self.freno(cwd, "habilitar", "--pregunta", id, ok=False)
        self.assertEqual(result.returncode, 4, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(journal.read_bytes() if journal.exists() else None, before)
        return result

    @staticmethod
    def with_permission(body, **changes):
        head, rest = body.split(" · permiso: ")
        payload, separator, tail = rest.partition(" · ")
        payload = json.dumps({**json.loads(payload), **changes}, sort_keys=True, separators=(",", ":"))
        return head + " · permiso: " + payload + separator + tail

    def test_habilitar_rechaza_una_pregunta_distinta_de_la_generada(self):
        self.commit(self.wt, "skills/demo", "protected")
        subject, body = self.ask(self.wt)
        head = body.split(" · resumen: ")[0]
        cases = {
            "resumen": (subject, head + " · resumen: solo corrige un typo"),
            "permiso_destino": (subject, self.with_permission(body, destino="otra")),
            "permiso_operacion": (subject, self.with_permission(body, operacion="publicar")),
            "permiso_version": (subject, self.with_permission(body, version={})),
            "contexto": (subject, body.replace(" · resumen: ", " · contexto: nada.md · resumen: ")),
            "asunto_operacion": (subject.replace("integrar", "activar"), body),
            "asunto_destino": (subject + "-otra", body),
        }
        for name, (changed_subject, changed_body) in cases.items():
            with self.subTest(name):
                result = self.assert_rejected(self.wt, changed_subject, changed_body, "msg_" + name)
                self.assertIn("freno pedir", result.stdout)
        self.answered(self.wt, subject + "  ", "\n " + body + "\n", "msg_edges")
        self.freno(self.wt, "habilitar", "--pregunta", "msg_edges")

    def test_habilitar_rechaza_version_o_permiso_con_forma_invalida(self):
        self.commit(self.wt, "skills/demo", "protected")
        subject, body = self.ask(self.wt)
        versions = [1, [], "abc", "A" * 64, "a" * 64, {"skills/demo": 1}, {"skills/demo": [None]},
                    {"skills/demo": [None, ["100644"]]}, {"skills/demo": [None, ["100644", 1]]},
                    {"": [None, None]}]
        bodies = [self.with_permission(body, version=version) for version in versions]
        bodies += [self.with_permission(body, operacion=[]), self.with_permission(body, destino=1)]
        bodies += [f"opciones: a) x · permiso: {payload} · resumen: x"
                   for payload in ("{roto", "5", "[]", "null", "[" * 100000)]
        for index, changed in enumerate(bodies):
            with self.subTest(index):
                self.assert_rejected(self.wt, subject, changed, f"msg_shape_{index}")

    def test_habilitar_la_pregunta_sin_tocar(self):
        self.commit(self.wt, "CLAUDE.md", "rule")
        for index, (operation, destination) in enumerate(
                [("integrar", "main"), ("activar", str(self.wt)), ("publicar", "origin/main")]):
            with self.subTest(operation):
                self.approve(self.wt, operation, destination, id=f"msg_plain_{index}")
                self.freno(self.wt, "comprobar", "--operacion", operation, "--destino", destination)

    def test_habilitar_gh_exige_el_detalle_que_corresponde_a_la_version(self):
        self.fake_gh()
        payload = self.root / "payload"
        payload.write_text("one")
        destination = "github.com/repos/owner/repo"
        for index, (source, stdin) in enumerate([(str(payload), None), ("-", "original")]):
            command = ("--", "gh", "api", "repos/owner/repo", "--input", source)
            with self.subTest(source):
                subject, body = self.ask(self.repo, "publicar", destination, command, stdin)
                self.assertIn(" · detalle: {", body)
                fields = runpy.run_path(str(SCRIPTS / "estado"))["question_fields"](body)
                self.assertEqual(fields[0], ["a) Autorizar", "b) Rechazar"])
                self.assertEqual(fields[4], body.split(" · resumen: ")[1])
                for name, changed in [("comando", body.replace('"--input"', '"-XDELETE","--input"', 1)),
                                      ("sin_detalle", body.split(" · detalle: ")[0]
                                       + " · resumen: " + body.split(" · resumen: ")[1])]:
                    self.assertNotEqual(changed, body)
                    self.assert_rejected(self.repo, subject, changed, f"msg_{name}_{index}")
                self.answered(self.repo, subject, body, f"msg_gh_{index}")
                self.freno(self.repo, "habilitar", "--pregunta", f"msg_gh_{index}")
                result = self.run_command(self.repo, str(self.scripts / "gh"), *command[2:], input=stdin)
                self.assertEqual(result.returncode, 0, result.stderr)

    @staticmethod
    def summary(body):
        return body.split(" · resumen: ")[1]

    def pr(self, head):
        base = self.git(self.repo, "rev-parse", "main").stdout.strip()
        self.env["FAKE_PR"] = json.dumps({"number": 42, "baseRefOid": base, "headRefOid": head, "baseRefName": "main"})

    def test_gh_pr_merge_protegido_liga_el_permiso_al_comando_archivos_y_blobs(self):
        scripts = self.fake_gh()
        self.pr(self.commit(self.wt, "skills/demo", "protected"))
        notes = self.root / "notes"
        notes.write_text("notas")
        command = ("pr", "merge", "42", "--merge", "-t", "titulo", "-F", str(notes))
        destination = "github.com/owner/repo#42"
        subject, body = self.ask(self.repo, "publicar", destination, ("--", "gh", *command))
        summary = self.summary(body)
        for text in ("comando: gh pr merge 42 --merge -t titulo -F", "1 archivo adjunto",
                     "1 archivo cambia", "1 ruta protegida: skills/demo"):
            self.assertIn(text, summary)
        self.answered(self.repo, subject, body, "msg_merge")
        self.freno(self.repo, "habilitar", "--pregunta", "msg_merge")
        gh = str(scripts / "gh")

        def rejected(*args):
            result = self.run_command(self.repo, gh, *args)
            self.assertEqual(result.returncode, 4, result.stdout + result.stderr)

        rejected(*command, "--admin", "--delete-branch")
        rejected(*("otro" if arg == "titulo" else arg for arg in command))
        notes.write_text("otras notas")
        rejected(*command)
        notes.write_text("notas")
        self.pr(self.commit(self.wt, "skills/demo", "changed"))
        rejected(*command)
        self.commit(self.wt, "skills/demo", "protected")
        self.pr(self.git(self.wt, "rev-parse", "HEAD").stdout.strip())
        result = self.run_command(self.repo, gh, *command)
        self.assertEqual(result.returncode, 0, result.stderr)
        rejected(*command)

    def assert_visible(self, cwd, question, escapes, id):
        subject, body = question
        for text in (subject, self.summary(body)):
            self.assertTrue(text.isprintable(), repr(text))
        for escaped in escapes:
            self.assertIn(escaped, self.summary(body))
        self.answered(cwd, subject, body, id)
        self.freno(cwd, "habilitar", "--pregunta", id)

    def test_resumen_muestra_escapado_lo_que_no_se_ve(self):
        self.fake_gh()
        hidden = "a\u202e\u200b\x7f\u2028z\u00a0"
        endpoint = "repos/owner/" + hidden
        destination = "github.com/" + endpoint
        question = self.ask(self.repo, "publicar", destination,
                            ("--", "gh", "api", endpoint, "-f", "k=" + hidden, "-XDELETE"))
        escapes = ("\\u202e", "\\u200b", "\\x7f", "\\u2028", "\\xa0")
        self.assertIn("\\u202e", question[0])
        payload = question[1].split(" · permiso: ")[1].split(" · detalle: ")[0]
        self.assertEqual(json.loads(payload)["destino"], destination)
        self.assert_visible(self.repo, question, escapes, "msg_hidden")
        # gh ya rechaza los controles menores de 32: esos solo llegan por rutas de git.
        self.commit(self.wt, "skills/a\n\x1b[31m\r\tb", "protected")
        self.assert_visible(self.wt, self.ask(self.wt), ("\\n", "\\x1b", "\\r", "\\t"), "msg_path")
        other = self.root / "w\nx"
        self.git(self.repo, "worktree", "add", "-q", "-b", "other", str(other))
        self.commit(other, "CLAUDE.md", "rule")
        question = self.ask(other, "activar", str(other))
        self.assertIn("w\\nx", question[0])
        self.assert_visible(other, question, ("w\\nx",), "msg_dest")

    def test_resumen_escapa_rellenos_marcas_y_letras_que_imitan_pero_no_las_tildes(self):
        self.fake_gh()
        # Relleno invisible, blanco hangul, blanco braille, tachado y una «о» cirílica: todos isprintable().
        endpoint = "repos/owner/f\u034f\u3164\u2800\u0336\u043e-ñandú"
        question = self.ask(self.repo, "publicar", "github.com/" + endpoint, ("--", "gh", "api", endpoint, "-XDELETE"))
        self.assertIn("f\\u034f\\u3164\\u2800\\u0336\\u043e-ñandú", question[0])
        self.assert_visible(self.repo, question, ("\\u034f", "\\u3164", "\\u2800", "\\u0336", "\\u043e", "-ñandú"),
                            "msg_fillers")

    def test_habilitar_acepta_solo_el_reemplazo_al_final_del_asunto(self):
        self.commit(self.wt, "skills/demo", "protected")
        subject, body = self.ask(self.wt)
        suffix = " · reemplaza a msg_previa"
        for index, changed in enumerate([subject + suffix + " y es solo un typo", subject + suffix + suffix,
                                         subject + " · reemplaza a otra", subject + " · solo un typo" + suffix]):
            with self.subTest(changed):
                self.assert_rejected(self.wt, changed, body, f"msg_bad_{index}")
        self.assert_rejected(self.wt, subject, body + suffix, "msg_bad_body")
        self.answered(self.wt, subject + suffix, body, "msg_again")
        self.freno(self.wt, "habilitar", "--pregunta", "msg_again")

    def test_resumen_no_llama_reglas_a_toda_ruta_protegida(self):
        self.commit(self.wt, "supervisar-orca/scripts/x", "protected")
        summary = self.summary(self.ask(self.wt)[1])
        self.assertNotIn("reglas", summary)
        self.assertIn("necesitan tu OK", summary)

    def test_resumen_no_deja_ningun_separador_en_lo_variable(self):
        self.fake_gh()
        self.commit(self.wt, "skills/a · · b", "protected")
        command = ("--", "gh", "api", "repos/owner/a · · b", "-f", "k=a · · b · resumen: x", "-XDELETE")
        questions = [self.ask(self.wt),
                     self.ask(self.repo, "publicar", "github.com/repos/owner/a · · b", command)]
        for index, (subject, body) in enumerate(questions):
            self.assertNotIn("·", subject.removeprefix("pregunta: freno: "))
            self.assertNotIn("·", self.summary(body))
            self.assertIn("a \\xb7 \\xb7 b", self.summary(body))
        self.answered(self.repo, *questions[1], "msg_dots")
        self.freno(self.repo, "habilitar", "--pregunta", "msg_dots")

    def test_gh_que_no_entra_en_el_resumen_no_se_pide_ni_se_habilita(self):
        self.fake_gh()
        destination = "github.com/repos/owner/repo"

        def command(length):
            return ("--", "gh", "api", "repos/owner/repo", "-f", "n=" + "x" * length, "-XDELETE")

        _, body = self.ask(self.repo, "publicar", destination, command(1))
        limit = 501 - len(self.summary(body))
        subject, body = self.ask(self.repo, "publicar", destination, command(limit))
        self.assertEqual(len(self.summary(body)), 500)
        long_endpoint = "repos/owner/" + "r" * 500
        for target, args in [(destination, command(limit + 1)),
                             ("github.com/" + long_endpoint, ("--", "gh", "api", long_endpoint, "-XDELETE"))]:
            result = self.freno(self.repo, "pedir", "--operacion", "publicar", "--destino", target,
                                *args, ok=False)
            self.assertEqual(result.returncode, 4, result.stderr)
            self.assertIn("no entra en el resumen", result.stdout)
            self.assertIn("a mano", result.stdout)
            self.assertNotIn("opciones:", result.stdout)
        head, rest = body.split(" · permiso: ")
        details = json.loads(rest.split(" · detalle: ")[1].split(" · resumen: ")[0])
        details["comando"][-2] += "x"
        description = json.dumps(details, sort_keys=True, separators=(",", ":"))
        permission = dict(operacion="publicar", destino=destination,
                          version=hashlib.sha256(description.encode()).hexdigest())
        long_body = (head + " · permiso: " + json.dumps(permission, sort_keys=True, separators=(",", ":"))
                     + " · detalle: " + description + " · resumen: cortado")
        result = self.assert_rejected(self.repo, subject, long_body, "msg_long")
        self.assertIn("no entra en el resumen", result.stdout)

    def test_resumen_cierra_la_lista_de_rutas_con_la_cantidad(self):
        for index in range(5):
            self.commit(self.wt, f"skills/{index}" + "a" * 100, "protected")
        subject, body = self.ask(self.wt)
        summary = self.summary(body)
        self.assertLessEqual(len(summary), 500)
        self.assertIn("5 rutas protegidas: skills/0", summary)
        self.assertIn(" (+3 más). Las rutas", summary)
        self.answered(self.wt, subject, body, "msg_list")
        self.freno(self.wt, "habilitar", "--pregunta", "msg_list")

    def test_habilitar_rechaza_el_detalle_de_un_comando_con_la_version_de_otro(self):
        self.fake_gh()
        destination = "github.com/repos/owner/repo"
        subject, body = self.ask(self.repo, "publicar", destination,
                                 ("--", "gh", "api", "repos/owner/repo", "-XPATCH"))
        _, other = self.ask(self.repo, "publicar", destination,
                            ("--", "gh", "api", "repos/owner/repo", "-XDELETE"))
        version = json.loads(other.split(" · permiso: ")[1].split(" · detalle: ")[0])["version"]
        self.assert_rejected(self.repo, subject, self.with_permission_and_detail(body, version=version),
                             "msg_other")

    @staticmethod
    def with_permission_and_detail(body, **changes):
        head, rest = body.split(" · permiso: ")
        payload, tail = rest.split(" · detalle: ")
        payload = json.dumps({**json.loads(payload), **changes}, sort_keys=True, separators=(",", ":"))
        return head + " · permiso: " + payload + " · detalle: " + tail

    def test_habilitar_comprueba_la_forma_aunque_el_texto_sea_coherente(self):
        def dump(value):
            return json.dumps(value, sort_keys=True, separators=(",", ":"))

        with mock.patch.object(sys, "path", [str(SCRIPTS), *sys.path]):
            compose = runpy.run_path(str(SCRIPTS / "freno"))["compose"]
        rules = dict(operacion="activar", destino=str(self.wt), version={"CLAUDE.md": [None, ["100644", "a"]]})
        details = dict(destino="d", comando=["api"], archivos=[])
        cases = [({**rules, "extra": 1}, None),
                 ({**rules, "operacion": "borrar"}, None),
                 ({**rules, "operacion": []}, None),
                 ({**rules, "destino": 1}, None)]
        cases += [({**rules, "version": {"CLAUDE.md": pair}}, None)
                  for pair in ([None, None, None], "ab", ["ab", None], [["100644"], None],
                               [["100644", 1], None])]
        cases += [({**rules, "version": {"": [None, None]}}, None)]
        broken = [None, {**details, "extra": 1}, {"destino": "d", "comando": ["api"]},
                  {**details, "destino": "otro"}, {**details, "archivos": "x"},
                  {**details, "comando": "api"}, {**details, "comando": [1]},
                  {**details, "cambios": "x"}, {**details, "cambios": {"a": 1}}]
        for value in broken:
            description = "" if value is None else dump(value)
            cases.append((dict(operacion="publicar", destino="d",
                               version=hashlib.sha256(description.encode()).hexdigest()), description))
        for index, (permission, description) in enumerate(cases):
            with self.subTest(index, permission=permission, description=description):
                try:
                    with mock.patch.dict(os.environ, HOME=self.env["HOME"]):
                        subject, body = compose(permission, description or "")
                except Exception:  # lo que compose no sabe mostrar tampoco puede dar una traza
                    subject = "pregunta: freno: publicar d"
                    detail = " · detalle: " + description if description else ""
                    body = "opciones: a) x · permiso: " + dump(permission) + detail + " · resumen: x"
                self.assert_rejected(self.wt, subject, body, f"msg_form_{index}")

    def test_habilitar_con_la_configuracion_cambiada_pide_de_nuevo(self):
        self.commit(self.wt, "skills/demo", "protected")
        self.commit(self.wt, "data.txt", "data")
        subject, body = self.ask(self.wt)
        config = Path(self.env["HOME"]) / ".config/supervisar/rutas-sensibles"
        config.parent.mkdir(parents=True)
        config.write_text(f"{self.repo}\tdata.txt\n")
        result = self.assert_rejected(self.wt, subject, body, "msg_config")
        self.assertIn("no coincide con la que genera freno pedir ahora", result.stdout)
        self.assertIn("de nuevo", result.stdout)

    def test_protected_merge_commit_update_ref_and_push_block(self):
        initial = self.git(self.repo, "rev-parse", "HEAD").stdout
        feature = self.commit(self.wt, "skills/demo", "protected")
        self.freno(self.wt, "instalar")
        self.assertEqual(self.freno(self.wt, "comprobar", ok=False).returncode, 4)
        for cwd, command in [(self.repo, ("merge", "--ff-only", "feature")),
                             (self.wt, ("update-ref", "refs/heads/main", feature)),
                             (self.wt, ("push", "origin", "feature:main"))]:
            result = self.git(cwd, *command, ok=False)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(self.git(self.repo, "rev-parse", "main").stdout, initial)
        self.git(self.repo, "reset", "--merge")
        (self.repo / "AGENTS.md").write_text("protected")
        self.git(self.repo, "add", "AGENTS.md")
        self.assertNotEqual(self.git(self.repo, "commit", "-qm", "rules", ok=False).returncode, 0)
        self.assertEqual(self.git(self.repo, "rev-parse", "main").stdout, initial)

    def test_permission_once_and_main_unrelated_advance(self):
        self.commit(self.wt, "skills/demo", "protected")
        self.freno(self.repo, "instalar")
        question = self.approve(self.wt)
        self.assertEqual(self.freno(self.wt, "habilitar", "--pregunta", question, ok=False).returncode, 4)
        self.commit(self.repo, "other", "unrelated")
        self.git(self.repo, "merge", "--no-edit", "feature")
        self.git(self.repo, "push", "origin", "main")
        self.assertEqual(self.freno(self.wt, "habilitar", "--pregunta", question, ok=False).returncode, 4)

    def test_changed_blob_invalidates_permission(self):
        self.commit(self.wt, "skills/demo", "one")
        self.freno(self.repo, "instalar")
        self.approve(self.wt)
        self.commit(self.wt, "skills/demo", "two")
        self.assertEqual(self.freno(self.wt, "comprobar", ok=False).returncode, 4)
        self.assertNotEqual(self.git(self.repo, "merge", "feature", ok=False).returncode, 0)

    def test_normal_push_pull_and_merge(self):
        self.freno(self.repo, "instalar")
        self.commit(self.wt, "ordinary", "work")
        self.git(self.wt, "push", "-u", "origin", "feature")
        self.git(self.repo, "merge", "--ff-only", "feature")
        self.git(self.repo, "push")
        self.git(self.repo, "pull", "--ff-only")

    def test_foreign_hook_and_uninstall(self):
        hooks = self.repo / ".git" / "hooks"
        foreign = hooks / "pre-push"
        foreign.write_text("#!/bin/sh\nexit 0\n")
        self.assertEqual(self.freno(self.repo, "instalar", ok=False).returncode, 4)
        self.assertEqual(foreign.read_text(), "#!/bin/sh\nexit 0\n")
        foreign.unlink()
        self.freno(self.repo, "instalar")
        self.freno(self.wt, "desinstalar")
        self.assertFalse(foreign.exists())
        self.assertFalse((hooks / "reference-transaction").exists())

    REFLOG = ("gc.refs/heads/main.reflogExpire", "gc.refs/heads/main.reflogExpireUnreachable")

    def config(self, key):
        return self.git(self.repo, "config", "--local", "--get-all", key, ok=False).stdout.splitlines()

    def forget_reflog_in_manifest(self):
        """Deja la instalación como la escribía la versión anterior de `freno`."""
        manifest = self.control / "freno-hooks.json"
        saved = json.loads(manifest.read_text())
        del saved["reflog"]
        manifest.write_text(json.dumps(saved) + "\n")
        for key in self.REFLOG:
            self.git(self.repo, "config", "--unset", key)

    def test_instalar_conserva_el_reflog_de_la_principal_y_desinstalar_restaura(self):
        expire, unreachable = self.REFLOG
        self.git(self.repo, "config", expire, "90 days")
        self.freno(self.repo, "instalar")
        self.assertEqual([self.config(key) for key in self.REFLOG], [["never"], ["never"]])
        entries = self.git(self.repo, "reflog", "show", "main").stdout
        self.git(self.repo, "-c", "gc.reflogExpire=now", "-c", "gc.reflogExpireUnreachable=now",
                 "reflog", "expire", "--all")
        self.assertEqual(self.git(self.repo, "reflog", "show", "main").stdout, entries)
        self.assertEqual(self.git(self.repo, "reflog", "show", "feature").stdout, "")
        # Reinstalar no puede tomar su propio `never` como el valor previo.
        self.freno(self.repo, "instalar")
        self.freno(self.wt, "desinstalar")
        self.assertEqual(self.config(expire), ["90 days"])
        self.assertEqual(self.config(unreachable), [])

    def test_reinstalar_y_desinstalar_una_instalacion_anterior_conservan_el_valor_previo(self):
        expire, unreachable = self.REFLOG
        self.freno(self.repo, "instalar")
        self.forget_reflog_in_manifest()
        self.git(self.repo, "config", unreachable, "30 days")
        self.freno(self.repo, "desinstalar")
        self.assertEqual((self.config(expire), self.config(unreachable)), ([], ["30 days"]))

        self.freno(self.repo, "instalar")
        self.forget_reflog_in_manifest()
        self.git(self.repo, "config", unreachable, "30 days")
        self.freno(self.repo, "instalar")
        self.assertEqual([self.config(key) for key in self.REFLOG], [["never"], ["never"]])
        self.freno(self.repo, "desinstalar")
        self.assertEqual((self.config(expire), self.config(unreachable)), ([], ["30 days"]))

    def test_desinstalar_respeta_un_reflog_cambiado_despues(self):
        expire, unreachable = self.REFLOG
        self.freno(self.repo, "instalar")
        self.git(self.repo, "config", expire, "1 day")
        self.freno(self.repo, "desinstalar")
        self.assertEqual((self.config(expire), self.config(unreachable)), (["1 day"], []))

    def test_un_segundo_valor_agregado_despues_no_rompe_el_freno(self):
        expire = self.REFLOG[0]
        self.freno(self.repo, "instalar")
        self.git(self.repo, "config", "--add", expire, "never")
        before = (self.repo / ".git" / "config").read_bytes()
        self.assertEqual(self.freno(self.repo, "instalar", ok=False).returncode, 4)
        self.assertEqual((self.repo / ".git" / "config").read_bytes(), before)
        self.freno(self.repo, "desinstalar")
        self.assertEqual(self.config(expire), ["never", "never"])
        self.assertFalse((self.repo / ".git" / "hooks" / "pre-push").exists())

    def test_cambiar_la_principal_devuelve_el_reflog_de_la_anterior(self):
        self.git(self.repo, "config", self.REFLOG[0], "90 days")
        self.freno(self.repo, "instalar")
        self.git(self.repo, "config", "supervisar.principal", "feature")
        self.freno(self.repo, "instalar")
        self.assertEqual(self.config(self.REFLOG[0]), ["90 days"])
        self.assertEqual(self.config("gc.refs/heads/feature.reflogExpire"), ["never"])

    def test_instalar_con_el_reflog_ambiguo_no_cambia_nada(self):
        unreachable = self.REFLOG[1]
        for value in ("1 day", "2 days"):
            self.git(self.repo, "config", "--add", unreachable, value)
        before = (self.repo / ".git" / "config").read_bytes()
        result = self.freno(self.repo, "instalar", ok=False)
        self.assertEqual(result.returncode, 4, result.stderr)
        self.assertIn("ambigua", result.stdout)
        self.assertEqual((self.repo / ".git" / "config").read_bytes(), before)
        self.assertFalse((self.repo / ".git" / "hooks" / "pre-push").exists())

        self.git(self.repo, "config", "--unset-all", unreachable)
        self.freno(self.repo, "instalar")
        self.forget_reflog_in_manifest()
        for value in ("1 day", "2 days"):
            self.git(self.repo, "config", "--add", unreachable, value)
        manifest = (self.control / "freno-hooks.json").read_bytes()
        self.assertEqual(self.freno(self.repo, "instalar", ok=False).returncode, 4)
        self.assertEqual(self.config(unreachable), ["1 day", "2 days"])
        self.assertEqual((self.control / "freno-hooks.json").read_bytes(), manifest)

    def test_instalar_avisa_si_git_no_lleva_reflog(self):
        self.assertNotIn("logAllRefUpdates", self.freno(self.repo, "instalar").stdout)
        self.git(self.repo, "config", "core.logAllRefUpdates", "false")
        self.assertIn("logAllRefUpdates", self.freno(self.repo, "instalar").stdout)

    def test_git_wrapper_blocks_global_config_and_nonintegrated_delete(self):
        wrapper = SCRIPTS / "git"
        if not wrapper.exists():
            self.fail("falta el reemplazo git")
        self.commit(self.wt, "ordinary", "unmerged")
        self.git(self.wt, "push", "origin", "feature")
        for args in [("-C", str(self.repo), "-c", "core.hooksPath=/tmp", "status"),
                     ("-C", str(self.repo), "push", "--no-ver", "origin", "main"),
                     ("-C", str(self.repo), "push", "origin", ":feature")]:
            self.assertEqual(self.run_command(self.repo, str(wrapper), *args).returncode, 4)

    def fake_gh(self):
        if not (SCRIPTS / "gh").exists():
            self.fail("falta el reemplazo gh")
        copied = self.root / "scripts"
        shutil.copytree(SCRIPTS, copied)
        binary = self.root / "fake-gh"
        binary.write_text(
            "#!/usr/bin/env python3\nimport json, os, sys\n"
            "a = sys.argv[1:]\n"
            "if a[:2] == ['alias', 'list']: print(os.environ.get('FAKE_ALIASES','')); sys.exit(0)\n"
            "if a[:2] == ['pr', 'view']: print(os.environ['FAKE_PR']); sys.exit(0)\n"
            "if a[:2] == ['repo', 'view']:\n"
            "    repo=a[2] if not a[2].startswith('-') else 'owner/repo'; print(json.dumps({'nameWithOwner':repo,'url':'https://github.com/'+repo})); sys.exit(0)\n"
            "print(json.dumps({'args': a, 'stdin': sys.stdin.read()}))\n"
        )
        binary.chmod(0o755)
        script = copied / "freno"
        script.write_text(script.read_text().replace('Path("/usr/bin") / name', f'Path("{binary.parent}") / ("fake-gh" if name == "gh" else "/usr/bin/git")'))
        self.scripts = copied
        return copied

    def test_gh_api_implicit_post_and_get_transparency(self):
        scripts = self.fake_gh()
        for args in [("api", "repos/owner/repo", "-f", "name=other"),
                     ("api", "repos/owner/repo", "-XPOST"),
                     ("api", "repos/owner/repo", "--method=DELETE")]:
            self.assertEqual(self.run_command(self.repo, str(scripts / "gh"), *args).returncode, 4)
        result = self.run_command(self.repo, str(scripts / "gh"), "api", "repos/owner/repo", input="stdin")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {"args": ["api", "repos/owner/repo"], "stdin": "stdin"})

    def test_missing_installed_freno_blocks_principal(self):
        copied = self.root / "scripts"
        if not (SCRIPTS / "freno").exists():
            self.fail("falta el CLI freno")
        shutil.copytree(SCRIPTS, copied)
        feature = self.commit(self.wt, "skills/demo", "protected")
        self.assertEqual(self.run_command(self.repo, str(copied / "freno"), "instalar").returncode, 0)
        (copied / "freno").unlink()
        result = self.git(self.wt, "update-ref", "refs/heads/main", feature, ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("freno", result.stderr)

    def test_gh_permission_binds_command_destination_file_and_stdin(self):
        scripts = self.fake_gh()
        command = ("--", "gh", "api", "repos/owner/repo", "--input", "-")
        self.approve(self.repo, "publicar", "github.com/repos/owner/repo", command, "original")
        wrapper = str(scripts / "gh")
        for args, data in [(command[2:], "changed"),
                           (("api", "repos/owner/other", "--input", "-"), "original"),
                           ((*command[2:], "-XDELETE"), "original")]:
            self.assertEqual(self.run_command(self.repo, wrapper, *args, input=data).returncode, 4)
        good = self.run_command(self.repo, wrapper, *command[2:], input="original")
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertEqual(json.loads(good.stdout)["stdin"], "original")
        self.assertEqual(self.run_command(self.repo, wrapper, *command[2:], input="original").returncode, 4)
        path = self.root / "payload"
        path.write_text("one")
        command = ("--", "gh", "api", "repos/owner/repo", "--input", str(path))
        self.approve(self.repo, "publicar", "github.com/repos/owner/repo", command, id="msg_file")
        path.write_text("two")
        self.assertEqual(self.run_command(self.repo, wrapper, *command[2:]).returncode, 4)
        path.write_text("one")
        self.assertEqual(self.run_command(self.repo, wrapper, *command[2:]).returncode, 0)

    def test_abort_restores_reserved_permission_and_commit_spends_it(self):
        feature = self.commit(self.wt, "skills/demo", "protected")
        original = self.git(self.repo, "rev-parse", "main").stdout.strip()
        self.freno(self.repo, "instalar")
        self.approve(self.wt)
        # Real update-ref transactions issue prepared and aborted in the same process.
        commands = f"start\nupdate refs/heads/main {feature} {original}\nprepare\nabort\n"
        result = self.run_command(self.wt, "/usr/bin/git", "update-ref", "--stdin", input=commands)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git(self.repo, "rev-parse", "main").stdout.strip(), original)
        self.assertEqual(self.freno(self.wt, "comprobar").returncode, 0)
        self.git(self.wt, "update-ref", "refs/heads/main", feature)
        log = [json.loads(line) for line in (self.control / "frenos.jsonl").read_text().splitlines()]
        self.assertEqual([event["accion"] for event in log], ["habilitar", "reservar", "abortar", "reservar", "gastar"])

    def test_concurrent_gh_spending_has_one_winner(self):
        from concurrent.futures import ThreadPoolExecutor
        scripts = self.fake_gh()
        args = ("api", "repos/owner/repo", "-XDELETE")
        self.approve(self.repo, "publicar", "github.com/repos/owner/repo", ("--", "gh", *args))
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(
                lambda _: self.run_command(self.repo, str(scripts / "gh"), *args), range(2)))
        self.assertEqual(sorted(result.returncode for result in results), [0, 4])

    def test_archive_intact_is_not_protected_but_edit_accepted_intent_is(self):
        self.commit(self.repo, "intent/demo/intent.md", "Autor: Denis · Estado: aceptado\noriginal")
        self.git(self.wt, "merge", "--ff-only", "main")
        self.freno(self.repo, "instalar")
        (self.wt / "intent/archivo").mkdir()
        self.git(self.wt, "mv", "intent/demo", "intent/archivo/demo")
        self.git(self.wt, "commit", "-qm", "archive")
        self.git(self.repo, "merge", "--ff-only", "feature")
        self.git(self.wt, "merge", "--ff-only", "main")
        self.commit(self.wt, "intent/archivo/demo/intent.md", "Estado: aceptado\nchanged")
        self.assertNotEqual(self.git(self.repo, "merge", "--ff-only", "feature", ok=False).returncode, 0)

    def test_relative_hooks_restore_and_foreign_other_worktree(self):
        self.git(self.repo, "config", "core.hooksPath", "custom-hooks")
        foreign = self.wt / "custom-hooks" / "pre-push"
        foreign.parent.mkdir()
        foreign.write_text("#!/bin/sh\nexit 0\n")
        self.assertEqual(self.freno(self.repo, "instalar", ok=False).returncode, 4)
        self.assertEqual(self.git(self.repo, "config", "core.hooksPath").stdout.strip(), "custom-hooks")
        foreign.unlink()
        self.freno(self.wt, "instalar")
        self.assertEqual(self.git(self.repo, "config", "core.hooksPath").stdout.strip(), str(self.repo / "custom-hooks"))
        self.freno(self.wt, "desinstalar")
        self.assertEqual(self.git(self.repo, "config", "core.hooksPath").stdout.strip(), "custom-hooks")

    def test_cleanup_integrated_local_and_remote_branch(self):
        self.commit(self.wt, "ordinary", "integrated")
        self.git(self.wt, "push", "origin", "feature")
        self.git(self.repo, "merge", "--ff-only", "feature")
        self.freno(self.repo, "instalar")
        self.git(self.wt, "checkout", "--detach")
        wrapper = str(SCRIPTS / "git")
        for args in [("branch", "-D", "feature"), ("push", "origin", "--delete", "feature")]:
            result = self.run_command(self.repo, wrapper, *args)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_activation_permission_valid_only_for_worktree_and_blobs(self):
        self.commit(self.wt, "CLAUDE.md", "feature rule")
        self.approve(self.wt, "activar", str(self.wt))
        for _ in range(2):
            self.freno(self.wt, "comprobar", "--operacion", "activar", "--destino", str(self.wt))
        self.commit(self.wt, "CLAUDE.md", "changed rule")
        result = self.freno(self.wt, "comprobar", "--operacion", "activar", "--destino", str(self.wt), ok=False)
        self.assertEqual(result.returncode, 4)

    def test_protected_pull_from_origin_is_allowed(self):
        self.freno(self.repo, "instalar")
        upstream = self.root / "upstream"
        self.git(self.root, "clone", "-q", self.remote.as_uri(), str(upstream))
        self.git(upstream, "config", "user.name", "Fixture")
        self.git(upstream, "config", "user.email", "fixture@example.test")
        head = self.commit(upstream, "skills/demo", "approved upstream")
        self.git(upstream, "push", "origin", "main")
        self.git(self.repo, "pull", "--ff-only")
        self.assertEqual(self.git(self.repo, "rev-parse", "HEAD").stdout.strip(), head)

    def test_git_config_read_transparency_and_alias_bypass(self):
        wrapper = str(SCRIPTS / "git")
        self.git(self.repo, "config", "core.hooksPath", str(self.repo / ".git/hooks"))
        result = self.run_command(self.repo, wrapper, "config", "core.hooksPath")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, str(self.repo / ".git/hooks") + "\n")
        result = self.run_command(self.repo, wrapper, "-c", "alias.publish=push --no-verify",
                                  "publish", "origin", "main")
        self.assertEqual(result.returncode, 4)

    def test_gh_pr_merge_with_protected_diff(self):
        scripts = self.fake_gh()
        head = self.commit(self.wt, "skills/demo", "protected")
        base = self.git(self.repo, "rev-parse", "main").stdout.strip()
        self.env["FAKE_PR"] = json.dumps({"number": 42, "baseRefOid": base, "headRefOid": head, "baseRefName": "main"})
        command = ("pr", "merge", "42", "--merge")
        self.assertEqual(self.run_command(self.repo, str(scripts / "gh"), *command).returncode, 4)
        self.approve(self.repo, "publicar", "github.com/owner/repo#42", ("--", "gh", *command))
        result = self.run_command(self.repo, str(scripts / "gh"), *command)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(head, json.loads(result.stdout)["args"])
        self.assertEqual(self.run_command(self.repo, str(scripts / "gh"), *command).returncode, 4)

    def test_gh_alias_cannot_bypass_api_permission(self):
        scripts = self.fake_gh()
        self.env["FAKE_ALIASES"] = "mutate: api repos/owner/repo -XPOST\n"
        self.assertEqual(self.run_command(self.repo, str(scripts / "gh"), "mutate").returncode, 4)
        self.approve(self.repo, "publicar", "github.com/repos/owner/repo", ("--", "gh", "mutate"))
        result = self.run_command(self.repo, str(scripts / "gh"), "mutate")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["args"], ["api", "repos/owner/repo", "-XPOST", "--hostname", "github.com"])

    def test_gh_repo_visibility_uses_explicit_repository(self):
        scripts = self.fake_gh()
        args = ("repo", "edit", "owner/other", "--visibility", "private")
        self.assertEqual(self.freno(self.repo, "pedir", "--operacion", "publicar", "--destino",
                                    "github.com/owner/repo", "--", "gh", *args, ok=False).returncode, 4)
        self.approve(self.repo, "publicar", "github.com/owner/other", ("--", "gh", *args))
        self.assertEqual(self.run_command(self.repo, str(scripts / "gh"), *args).returncode, 0)

    def test_git_principal_config_cannot_override_protected_ref(self):
        wrapper = str(SCRIPTS / "git")
        for args in [("config", "supervisar.principal", "feature"),
                     ("-c", "supervisar.principal=feature", "status")]:
            self.assertEqual(self.run_command(self.repo, wrapper, *args).returncode, 4)

    def test_reinstall_rejects_changed_hook_location(self):
        self.freno(self.repo, "instalar")
        self.git(self.repo, "config", "core.hooksPath", str(self.root / "different"))
        self.assertEqual(self.freno(self.repo, "instalar", ok=False).returncode, 4)

    def test_gh_publication_pins_host_and_does_not_read_unknown_options(self):
        scripts = self.fake_gh()
        wrapper = str(scripts / "gh")
        args = ("api", "repos/owner/repo", "-XPOST")
        self.approve(self.repo, "publicar", "github.com/repos/owner/repo", ("--", "gh", *args))
        result = self.run_command(self.repo, wrapper, *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["args"], [*args, "--hostname", "github.com"])
        result = self.run_command(self.repo, wrapper, *args, "--future-file", "unknown")
        self.assertEqual(result.returncode, 4)

    def test_pr_and_precheck_use_current_accepted_intent_after_base_advances(self):
        path = "intent/demo/intent.md"
        content = "Estado: borrador\n" + "\n".join(str(i) for i in range(12)) + "\noriginal"
        self.commit(self.repo, path, content)
        self.git(self.wt, "merge", "--ff-only", "main")
        head = self.commit(self.wt, path, content.replace("original", "changed"))
        base = self.commit(self.repo, path, content.replace("borrador", "aceptado"))
        self.assertEqual(self.freno(self.wt, "comprobar", ok=False).returncode, 4)
        scripts = self.fake_gh()
        self.env["FAKE_PR"] = json.dumps({"number": 42, "baseRefOid": base, "headRefOid": head, "baseRefName": "main"})
        self.assertEqual(self.run_command(self.repo, str(scripts / "gh"), "pr", "merge", "42").returncode, 4)

    def test_git_separator_is_not_an_abbreviated_option(self):
        result = self.run_command(self.repo, str(SCRIPTS / "git"), "push", "--", "origin", "main")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_prune_integrated_remote_branch_with_hook(self):
        self.commit(self.wt, "ordinary", "integrated")
        self.git(self.wt, "push", "origin", "feature")
        self.git(self.repo, "merge", "--ff-only", "feature")
        self.git(self.wt, "checkout", "--detach")
        self.git(self.repo, "branch", "-D", "feature")
        self.freno(self.repo, "instalar")
        result = self.run_command(self.repo, str(SCRIPTS / "git"), "push", "--prune",
                                  "origin", "refs/heads/*:refs/heads/*")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git(self.repo, "ls-remote", "--heads", "origin", "feature").stdout, "")

    def test_step_cleanup_and_unintegrated_rename(self):
        head = self.commit(self.wt, "ordinary", "step")
        self.git(self.wt, "branch", "step", head)
        self.git(self.wt, "push", "origin", "step")
        self.git(self.wt, "checkout", "-b", "unfinished")
        self.commit(self.wt, "unmerged", "independent work")
        self.git(self.wt, "checkout", "feature")
        self.freno(self.repo, "instalar")
        wrapper = str(SCRIPTS / "git")
        for args in [("branch", "-d", "step"), ("push", "origin", "--delete", "step"),
                     ("branch", "-m", "unfinished", "renamed")]:
            result = self.run_command(self.wt, wrapper, *args)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.git(self.wt, "branch", "unique", "feature")
        self.git(self.wt, "checkout", "unique")
        self.commit(self.wt, "unique", "unmerged")
        self.git(self.wt, "checkout", "feature")
        self.git(self.wt, "push", "origin", "unique")
        self.assertEqual(self.run_command(self.wt, wrapper, "branch", "-D", "unique").returncode, 4)
        self.assertEqual(self.run_command(self.wt, wrapper, "push", "origin", "--delete", "unique").returncode, 4)
        self.assertNotEqual(self.git(self.wt, "push", "origin", "--delete", "unique", ok=False).returncode, 0)
        self.git(self.wt, "branch", "-D", "unique")
        self.git(self.wt, "branch", "unique", "origin/unique")
        self.git(self.wt, "push", "origin", "unique:elsewhere")
        self.assertEqual(self.run_command(self.wt, wrapper, "push", "origin", "--delete", "unique").returncode, 0)
        self.assertEqual(self.run_command(self.wt, wrapper, "branch", "-D", "unique").returncode, 0)

    def test_pack_refs_gc_and_principal_remains_protected(self):
        self.freno(self.repo, "instalar")
        self.git(self.repo, "pack-refs", "--all")
        before = self.commit(self.repo, "ordinary", "new loose principal") + "\n"
        self.git(self.repo, "gc")
        self.git(self.repo, "checkout", "--detach")
        for args in [("branch", "-D", "main"), ("branch", "-m", "main", "renamed"),
                     ("update-ref", "-d", "refs/heads/main")]:
            self.assertEqual(self.run_command(self.repo, str(SCRIPTS / "git"), *args).returncode, 4)
        for loose in ("packed", "identical", "different"):
            if loose == "identical":
                (self.repo / ".git/refs/heads/main").write_text(before)
            elif loose == "different":
                self.commit(self.repo, "different", "new")
                self.git(self.repo, "update-ref", "refs/heads/main", "HEAD")
                before = self.git(self.repo, "rev-parse", "main").stdout
            for args in [("branch", "-D", "main"), ("branch", "-m", "main", "renamed"),
                         ("update-ref", "-d", "refs/heads/main"),
                         ("update-ref", "-d", "refs/heads/main", before.strip())]:
                self.assertNotEqual(self.git(self.repo, *args, ok=False).returncode, 0)
                self.assertEqual(self.git(self.repo, "rev-parse", "main").stdout, before)
                self.assertNotEqual(self.git(self.repo, "rev-parse", "--verify", "renamed", ok=False).returncode, 0)

    def test_feature_commit_has_no_hook_events(self):
        import sys
        import time
        self.freno(self.repo, "instalar")
        probe = self.root / "python-invocations"
        python = self.root / "bin/python3"
        python.write_text(f'#!/bin/sh\necho call >> "{probe}"\nexec "{sys.executable}" "$@"\n')
        python.chmod(0o755)
        (self.wt / "ordinary").write_text("change")
        self.git(self.wt, "add", "ordinary")
        start = time.monotonic()
        result = self.git(self.wt, "commit", "-qm", "ordinary")
        print(f"commit: {time.monotonic() - start:.3f}s, {len(result.stderr.splitlines())} stderr lines")
        self.assertEqual(result.stderr, "")
        self.assertFalse(probe.exists())

    def test_gh_builtin_aliases_and_release_edit(self):
        scripts = self.fake_gh()
        for index, args in enumerate([("repo", "new", "owner/demo", "--public"),
                                      ("release", "new", "v1"),
                                      ("release", "edit", "v1", "--draft=false")]):
            with self.subTest(args=args):
                self.assertEqual(self.run_command(self.repo, str(scripts / "gh"), *args).returncode, 4)
                dest = "github.com/owner/demo" if index == 0 else "github.com/owner/repo"
                self.approve(self.repo, "publicar", dest, ("--", "gh", *args), id=f"msg_{index}")
                self.assertEqual(self.run_command(self.repo, str(scripts / "gh"), *args).returncode, 0)

    def test_question_summary_parsed_by_estado(self):
        self.commit(self.wt, "skills/demo", "protected")
        self.commit(self.wt, "ordinary", "ordinary")
        request = self.freno(self.wt, "pedir")
        subject, body = request.stdout.strip().split("\n", 1)
        self.assertIn("main", subject)
        self.assertEqual(len(body.splitlines()), 1)
        options, raw_options, _, context, summary = runpy.run_path(str(SCRIPTS / "estado"))["question_fields"](body)
        self.assertEqual(options, ["a) Autorizar", "b) Rechazar"])
        self.assertEqual(context, "")
        self.assertNotIn("{", raw_options)
        self.assertNotIn("{", summary)
        self.assertIn("skills/demo", summary)
        self.assertIn("2", summary)
        self.assertNotIn("version", summary)
        self.assertLessEqual(len(summary), 500)

    def test_sensitive_paths_across_worktrees_and_gates(self):
        home = self.root / "home"
        config = home / ".config/supervisar/rutas-sensibles"
        config.parent.mkdir(parents=True)
        config.write_text(f"{self.repo}\tdata/**/*.txt\n")
        self.env["HOME"] = str(home)
        head = self.commit(self.wt, "data/nested/example.txt", "protected")
        self.freno(self.repo, "instalar")
        self.assertEqual(self.freno(self.wt, "comprobar", ok=False).returncode, 4)
        self.assertNotEqual(self.git(self.repo, "merge", "--ff-only", "feature", ok=False).returncode, 0)
        self.assertNotEqual(self.git(self.wt, "push", "origin", "feature:main", ok=False).returncode, 0)
        scripts = self.fake_gh()
        base = self.git(self.repo, "rev-parse", "main").stdout.strip()
        self.env["FAKE_PR"] = json.dumps({"number": 42, "baseRefOid": base, "headRefOid": head, "baseRefName": "main"})
        self.assertEqual(self.run_command(self.wt, str(scripts / "gh"), "pr", "merge", "42").returncode, 4)
        self.freno(self.wt, "comprobar", "--operacion", "activar")
        config.write_text("invalid line\n")
        result = self.freno(self.wt, "pedir", ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("invalid line", result.stdout + result.stderr)

    def test_sensitive_renames_modifications_and_deletions(self):
        path = "data/example.txt"
        self.commit(self.repo, path, "base")
        self.git(self.wt, "merge", "--ff-only", "main")
        self.env["HOME"] = str(self.root / "home")
        config = Path(self.env["HOME"]) / ".config/supervisar/rutas-sensibles"
        config.parent.mkdir(parents=True)
        config.write_text(f"\n{self.repo}\tdata/**/*.txt\n{self.root / 'other'}\t**\n")
        for action in ("modify", "rename", "delete"):
            with self.subTest(action=action):
                self.git(self.wt, "reset", "--hard", "main")
                if action == "modify":
                    self.commit(self.wt, path, "modified")
                else:
                    if action == "rename":
                        self.git(self.wt, "mv", path, "ordinary")
                    else:
                        self.git(self.wt, "rm", path)
                    self.git(self.wt, "commit", "-qm", action)
                self.assertEqual(self.freno(self.wt, "comprobar", ok=False).returncode, 4)
                request = self.freno(self.wt, "pedir")
                summary = request.stdout.split(" · resumen: ")[1].rstrip("\n")
                self.assertIn(path, summary)
                self.assertIn("1 ruta protegida:", summary)
                self.assertTrue(summary.endswith("con un comentario no autoriza."), summary)
                self.assertLessEqual(len(summary), 500)
                self.assertNotIn("data/**/*.txt", request.stdout + request.stderr)
        self.git(self.wt, "reset", "--hard", "main")
        self.commit(self.wt, "other.txt", "ordinary")
        self.freno(self.wt, "comprobar")
        config.unlink()
        config.mkdir()
        self.assertNotEqual(self.freno(self.wt, "comprobar", ok=False).returncode, 0)

    def test_fast_hook_without_principal_falls_back_to_python(self):
        self.git(self.repo, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        self.freno(self.repo, "instalar")
        self.git(self.repo, "config", "--unset", "supervisar.principal")
        head = self.commit(self.wt, "skills/example", "protected")
        self.assertNotEqual(self.git(self.repo, "update-ref", "refs/heads/main", head, ok=False).returncode, 0)
        self.git(self.repo, "config", "supervisar.principal", "invalid branch")
        result = self.git(self.wt, "update-ref", "refs/heads/feature", "main", ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('"outcome":"denied"', result.stderr)

    def test_habilitar_rechaza_b_y_respuesta_no_estricta_sin_escribir_frenos(self):
        self.commit(self.wt, "skills/demo", "protected")
        request = self.freno(self.wt, "pedir", "--operacion", "integrar", "--destino", "main")
        subject, body = request.stdout.strip().split("\n", 1)
        frenos = self.control / "frenos.jsonl"
        for idx, resp_bodies in enumerate((
            ("b",),
            ("b) Rechazar",),
            ("a, pero todavía no",),
            ("a - no, mejor no",),
            ("definitiva: a, pero no",),
            ("a", "no, pará"),
        ), start=1):
            qid = f"msg_freno_deny_{idx}"
            msgs = [{
                "id": qid, "created_at": "2026-01-01T00:00:00Z", "subject": subject,
                "body": body, "from_handle": "run:run_worker", "to_handle": "run:run_sup",
            }]
            reg = []
            for r_idx, r_body in enumerate(resp_bodies, start=1):
                rid = f"{qid}_r{r_idx}"
                msgs.append({
                    "id": rid, "created_at": f"2026-01-01T00:0{r_idx}:00Z",
                    "subject": "Re: " + subject, "body": r_body, "from_handle": "run:run_sup",
                    "to_handle": "run:run_worker", "thread_id": qid,
                })
                reg.append({"reply_id": rid, "canal": "panel"})
            self.inbox.write_text(json.dumps(msgs))
            (self.state / "respuestas.jsonl").write_text("".join(json.dumps(e) + "\n" for e in reg))
            antes = frenos.read_bytes() if frenos.exists() else None
            with self.subTest(respuestas=resp_bodies):
                res = self.freno(self.wt, "habilitar", "--pregunta", qid, ok=False)
                self.assertEqual(res.returncode, 4, res.stderr)
                despues = frenos.read_bytes() if frenos.exists() else None
                self.assertEqual(despues, antes)

    def servir(self, verbo, valor, ok=False):
        request = json.dumps({"repo": str(self.repo), "verbo": verbo, "valor": valor}) + "\n"
        result = self.freno(self.repo, "servir", input=request, ok=ok)
        return result, json.loads(result.stdout.splitlines()[-1])

    def events(self, result):
        return [json.loads(line) for line in result.stderr.splitlines() if line.startswith('{"')]

    def patched_scripts(self, old, new):
        copied = self.root / "patched"
        shutil.copytree(SCRIPTS, copied)
        script = copied / "freno"
        source = script.read_text()
        self.assertIn(old, source)
        script.write_text(source.replace(old, new))
        self.scripts = copied

    def test_servir_integrar_ignora_sin_trackear_que_el_merge_no_pisa(self):
        head = self.commit(self.wt, "ordinary", "work")
        self.freno(self.repo, "instalar")
        (self.repo / "loose").write_text("mine")
        _, response = self.servir("integrar", "feature", ok=True)
        self.assertEqual(response["status"], 0, response)
        self.assertEqual(self.git(self.repo, "rev-parse", "HEAD").stdout.strip(), head)
        self.assertEqual((self.repo / "loose").read_text(), "mine")

    def test_servir_integrar_frena_cambios_y_sin_trackear_que_pisaria(self):
        self.commit(self.wt, "incoming", "theirs")
        self.freno(self.repo, "instalar")
        base = self.git(self.repo, "rev-parse", "HEAD").stdout
        exclude = self.repo / ".git/info/exclude"
        for case in ("modified", "staged", "untracked", "ignored"):
            with self.subTest(case=case):
                exclude.write_text("incoming\n" if case == "ignored" else "")
                if case in ("modified", "staged"):
                    (self.repo / "normal").write_text("local")
                    if case == "staged":
                        self.git(self.repo, "add", "normal")
                    mine = self.repo / "normal"
                else:
                    mine = self.repo / "incoming"
                    mine.write_text("local")
                result, response = self.servir("integrar", "feature")
                self.assertEqual((result.returncode, response["status"]), (4, 4), response)
                self.assertEqual(mine.read_text(), "local")
                self.assertEqual(self.git(self.repo, "rev-parse", "HEAD").stdout, base)
                self.git(self.repo, "reset", "-q", "--hard")
                (self.repo / "incoming").unlink(missing_ok=True)

    def remote_hook(self, body):
        hook = self.remote / "hooks/pre-receive"
        hook.write_text("#!/bin/sh\n" + body + "\n")
        hook.chmod(0o755)

    def test_push_vencido_es_resultado_desconocido(self):
        import time
        self.patched_scripts("PUSH_TIMEOUT = 120", "PUSH_TIMEOUT = 1")
        self.freno(self.repo, "instalar")
        self.commit(self.repo, "ordinary", "work")
        self.remote_hook("sleep 3; exit 1")
        result, response = self.servir("publicar", "main")
        self.assertEqual(response["status"], 1, response)
        self.assertIn("desconocido", response["message"])
        self.assertIn("remoto", response["message"])
        event = self.events(result)[-1]
        self.assertEqual((event["verbo"], event["code"]), ("publicar", "push_vencido"))
        time.sleep(3)

    def test_fallo_de_push_distingue_denegado_de_fallo_sin_copiar_credenciales(self):
        self.freno(self.repo, "instalar")
        self.commit(self.repo, "ordinary", "work")
        self.remote_hook("exit 1")
        result, response = self.servir("publicar", "main")
        self.assertEqual(response["status"], 4, response)
        event = self.events(result)[-1]
        self.assertEqual((event["verbo"], event["code"], event["outcome"]), ("publicar", "push_rechazado", "denied"))
        self.assertEqual(event["salida"], 1)
        self.assertIn("pre-receive", event["detalle"])
        self.remote_hook("echo token=hunter2; exit 1")
        result, _ = self.servir("publicar", "main")
        self.assertEqual(self.events(result)[-1]["detalle"], "omitida: puede traer credenciales")
        self.assertNotIn("hunter2", result.stdout + result.stderr)
        self.git(self.repo, "remote", "set-url", "origin", "file://user:hunter2@/nonexistent")
        result, response = self.servir("publicar", "main")
        self.assertEqual(response["status"], 1, response)
        event = self.events(result)[-1]
        self.assertEqual((event["code"], event["outcome"]), ("push_fallo", "error"))
        self.assertEqual(event["salida"], 128)
        self.assertIn("remoto", response["message"])
        self.assertNotIn("hunter2", result.stdout + result.stderr)

    def test_fallo_de_firma_no_es_denegado_y_queda_en_el_journal(self):
        self.patched_scripts("PUSH_TIMEOUT = 120", "PUSH_TIMEOUT = 120")
        self.freno(self.repo, "instalar")
        (self.scripts / "firma").write_text(
            'import json, sys\nprint(json.dumps({"code": "git_error", "detail": "no se pudo leer"}), file=sys.stderr)\n'
            "sys.exit(1)\n")
        payload = json.dumps({"artefacto": "spec", "slug": "demo", "commit": "a" * 40,
                              "evidencia": "ctx_1", "terminal": ""})
        result, response = self.servir("firmar", payload)
        self.assertEqual(response["status"], 1, response)
        event = self.events(result)[-1]
        self.assertEqual((event["verbo"], event["code"], event["salida"]), ("firmar", "git_error", 1))
        self.assertEqual(event["detalle"], "no se pudo leer")

    def test_cliente_sin_respuesta_al_publicar_dice_resultado_desconocido(self):
        import socket
        import threading
        runtime = self.root / "run"
        runtime.mkdir()
        self.env["XDG_RUNTIME_DIR"] = str(runtime)
        with socket.socket(socket.AF_UNIX) as server:
            server.bind(str(runtime / "supervisar-freno.sock"))
            server.listen(1)

            def drop():
                connection, _ = server.accept()
                connection.recv(4096)
                connection.close()

            thread = threading.Thread(target=drop, daemon=True)
            thread.start()
            result = self.freno(self.repo, "publicar", "main", ok=False)
            thread.join(5)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("desconocido", result.stdout)
        self.assertIn("remoto", result.stdout)

    def test_plazos_del_push_cliente_y_unidad_acordes(self):
        import runpy
        import re
        import sys
        sys.path.insert(0, str(SCRIPTS))
        self.addCleanup(sys.path.remove, str(SCRIPTS))
        freno = runpy.run_path(str(SCRIPTS / "freno"))
        unit = (SCRIPTS.parent / "assets/supervisar-freno@.service").read_text()
        limits = dict(re.findall(r"^(TimeoutStartSec|RuntimeMaxSec)=(\d+)$", unit, re.M))
        self.assertGreater(freno["PUSH_TIMEOUT"], 30)
        self.assertGreater(int(limits["RuntimeMaxSec"]), freno["PUSH_TIMEOUT"])
        self.assertEqual(limits["TimeoutStartSec"], limits["RuntimeMaxSec"])
        self.assertGreater(freno["CLIENT_TIMEOUT"], int(limits["RuntimeMaxSec"]))

    def test_ok_gastado_por_push_que_no_llego_lo_dice(self):
        self.commit(self.wt, "skills/demo", "protected")
        self.freno(self.repo, "instalar")
        self.approve(self.wt, "publicar", "origin/main")
        self.remote_hook("exit 1")
        first = self.git(self.wt, "push", "origin", "feature:main", ok=False)
        self.assertNotEqual(first.returncode, 0)
        self.assertIn("OK gastado", first.stderr)
        second = self.git(self.wt, "push", "origin", "feature:main", ok=False)
        self.assertIn("ya se gastó", second.stdout + second.stderr)

    def test_sin_script_el_hook_solo_frena_lo_que_toca_la_principal(self):
        self.patched_scripts("PUSH_TIMEOUT = 120", "PUSH_TIMEOUT = 120")
        self.freno(self.repo, "instalar")
        (self.scripts / "freno").unlink()
        self.commit(self.wt, "ordinary", "work")
        self.git(self.wt, "push", "-q", "origin", "feature")
        for args in (("push", "origin", "feature:main"), ("push", "origin", ":feature"),
                     ("update-ref", "refs/heads/main", "HEAD")):
            with self.subTest(args=args):
                result = self.git(self.wt, *args, ok=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("freno instalar", result.stderr)

    def test_gh_niega_opciones_antes_del_subcomando_y_subcomandos_desconocidos(self):
        scripts = self.fake_gh()
        wrapper = str(scripts / "gh")
        self.env["FAKE_PR"] = "{}"
        for args in [("pr", "--body", "foo", "merge", "5"), ("--body", "foo", "pr", "merge", "5"),
                     ("repo", "--yes", "delete", "owner/repo"), ("release", "-t", "x", "create", "v1"),
                     ("pr", "--body", "view", "merge", "5"),
                     ("pr", "mergex", "5"), ("repo", "destroy"), ("release", "publish", "v1")]:
            with self.subTest(args=args):
                self.assertEqual(self.run_command(self.repo, wrapper, *args).returncode, 4)
        for args in [("pr", "view", "5"), ("pr", "-R", "owner/repo", "list"), ("pr", "--repo=owner/repo", "checks"),
                     ("pr", "diff", "5"), ("pr", "status"), ("repo", "view", "owner/repo"), ("repo", "clone", "owner/repo"),
                     ("release", "list"), ("release", "view", "v1"), ("release", "download", "v1"),
                     ("pr", "--help"), ("--version",), ("pr", "create", "--title", "x"), ("pr", "ls")]:
            with self.subTest(args=args):
                result = self.run_command(self.repo, wrapper, *args)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_gh_help_como_valor_no_saltea_el_freno(self):
        scripts = self.fake_gh()
        wrapper = str(scripts / "gh")
        self.env["FAKE_PR"] = "{}"
        for args in [("pr", "merge", "5", "-t", "--help"), ("repo", "delete", "owner/repo", "--", "--help"),
                     ("release", "create", "v1", "--notes", "--help"),
                     ("api", "repos/owner/repo", "-X", "DELETE", "-q", "--help"),
                     ("repo", "edit", "--visibility", "public", "--description", "--help"),
                     ("desconocido", "--help"), ("extension", "exec", "otra", "--help")]:
            with self.subTest(args=args):
                self.assertNotEqual(self.run_command(self.repo, wrapper, *args).returncode, 0)
        for args in [("pr", "merge", "--help"), ("repo", "delete", "--help"), ("api", "--help"),
                     ("release", "create", "--help"), ("pr", "view", "--help"), ("--help",)]:
            with self.subTest(args=args):
                result = self.run_command(self.repo, wrapper, *args)
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_gh_niega_cambiar_archivos_de_releases_y_sincronizar_repos(self):
        scripts = self.fake_gh()
        for args in [("release", "delete", "v1", "--yes"), ("release", "delete-asset", "v1", "a.zip"),
                     ("release", "upload", "v1", "a.zip", "--clobber"),
                     ("repo", "sync", "owner/fork", "--force")]:
            with self.subTest(args=args):
                self.assertEqual(self.run_command(self.repo, str(scripts / "gh"), *args).returncode, 4)

    def test_gh_repo_delete_archive_rename_piden_ok_de_una_vez(self):
        scripts = self.fake_gh()
        wrapper = str(scripts / "gh")
        for index, (args, dest) in enumerate([
                (("repo", "delete", "owner/other", "--yes"), "github.com/owner/other"),
                (("repo", "archive", "owner/other", "--yes"), "github.com/owner/other"),
                (("repo", "rename", "newname", "--yes"), "github.com/owner/repo")]):
            with self.subTest(args=args):
                self.assertEqual(self.run_command(self.repo, wrapper, *args).returncode, 4)
                self.approve(self.repo, "publicar", dest, ("--", "gh", *args), id=f"msg_{index}")
                self.assertEqual(self.run_command(self.repo, wrapper, *args).returncode, 0)
                self.assertEqual(self.run_command(self.repo, wrapper, *args).returncode, 4)

    def test_git_real_no_borra_la_principal_remota(self):
        self.git(self.remote, "config", "receive.denyDeleteCurrent", "ignore")
        self.freno(self.repo, "instalar")
        result = self.git(self.repo, "push", "origin", ":main", ok=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("No se permite borrar la principal remota", result.stdout + result.stderr)
        self.assertTrue(self.git(self.repo, "ls-remote", "--heads", "origin", "main").stdout)

    def test_servir_limpiar_conserva_una_rama_subida_sin_integrar(self):
        self.git(self.wt, "checkout", "-q", "-b", "step")
        self.commit(self.wt, "ordinary", "unmerged")
        self.git(self.wt, "push", "-q", "-u", "origin", "step")
        self.git(self.wt, "checkout", "-q", "feature")
        self.freno(self.repo, "instalar")
        result, response = self.servir("limpiar", "step")
        self.assertEqual((result.returncode, response["status"]), (4, 4), response)
        self.git(self.repo, "rev-parse", "--verify", "refs/heads/step")

    def test_archivar_y_editar_un_intent_en_el_mismo_commit_frena(self):
        self.commit(self.repo, "intent/demo/intent.md", "Autor: Denis · Estado: aceptado\noriginal")
        self.git(self.wt, "merge", "--ff-only", "main")
        self.freno(self.repo, "instalar")
        (self.wt / "intent/archivo").mkdir()
        self.git(self.wt, "mv", "intent/demo", "intent/archivo/demo")
        self.commit(self.wt, "intent/archivo/demo/intent.md", "Autor: Denis · Estado: aceptado\nchanged")
        self.assertNotEqual(self.git(self.repo, "merge", "--ff-only", "feature", ok=False).returncode, 0)


class FrenoIncorporarTests(FrenoTests):
    def _store(self):
        git_dir = Path(self.git(self.wt, "rev-parse", "--absolute-git-dir").stdout.strip()).resolve()
        store = self.repo / ".git/supervisar/objetos" / git_dir.name
        store.mkdir(parents=True, exist_ok=True)
        return store

    def _write_loose(self, store, oid, kind, body):
        import zlib
        raw = kind + b" " + str(len(body)).encode() + b"\0" + body
        target = store / oid[:2] / oid[2:]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(zlib.compress(raw))
        return target

    def test_incorporar_incorporates_valid_and_rejects_spoofed_and_invalid(self):
        store = self._store()
        valid_body = b"valid object content\n"
        valid_oid = hashlib.sha1(b"blob " + str(len(valid_body)).encode() + b"\0" + valid_body).hexdigest()
        valid_file = self._write_loose(store, valid_oid, b"blob", valid_body)

        spoof_body = b"spoofed payload\n"
        spoof_real_oid = hashlib.sha1(b"blob " + str(len(spoof_body)).encode() + b"\0" + spoof_body).hexdigest()
        claimed_oid = hashlib.sha1(b"blob 8\0original").hexdigest()
        spoof_file = self._write_loose(store, claimed_oid, b"blob", spoof_body)

        corrupt_oid = "ab" + "1" * 38
        corrupt_file = store / corrupt_oid[:2] / corrupt_oid[2:]
        corrupt_file.parent.mkdir(parents=True, exist_ok=True)
        corrupt_file.write_bytes(b"not-zlib")

        sym_oid = "cd" + "2" * 38
        protected = self.root / "protected-target"
        protected.write_bytes(b"keep-me")
        sym_file = store / sym_oid[:2] / sym_oid[2:]
        sym_file.parent.mkdir(parents=True, exist_ok=True)
        sym_file.symlink_to(protected)

        linked_dir = self.root / "linked-fanout"
        linked_dir.mkdir()
        linked_file = linked_dir / ("3" * 38)
        linked_file.write_bytes(b"do-not-touch")
        (store / "ef").symlink_to(linked_dir)

        res = self.freno(self.repo, "incorporar", ok=False)
        self.assertEqual(res.returncode, 1, res.stderr)
        events = [json.loads(line) for line in res.stderr.splitlines() if line.startswith("{")]
        self.assertEqual(len(events), 1, res.stderr)
        event = events[0]
        self.assertEqual(event["operation"], "incorporar")
        self.assertEqual(event["level"], "WARNING")
        self.assertEqual(event["incorporados"], 1)
        self.assertEqual(event["suplantados"], 1)
        self.assertEqual(event["invalidos"], 2)

        self.assertFalse(valid_file.exists())
        self.assertFalse(spoof_file.exists())
        self.assertFalse(corrupt_file.exists())
        self.assertFalse(sym_file.exists())
        self.assertEqual(self.git(self.repo, "cat-file", "-p", valid_oid).stdout, valid_body.decode())
        self.assertNotEqual(self.git(self.repo, "cat-file", "-e", claimed_oid, ok=False).returncode, 0)
        self.assertNotEqual(self.git(self.repo, "cat-file", "-e", spoof_real_oid, ok=False).returncode, 0)
        self.assertEqual(protected.read_bytes(), b"keep-me")
        self.assertEqual(linked_file.read_bytes(), b"do-not-touch")
        self.freno(self.repo, "incorporar")  # lo descartado ya no está: la segunda corrida sale 0

    def test_incorporar_via_servir_runs_first_and_does_not_hold_servir_lock(self):
        import fcntl
        self.freno(self.wt, "instalar")
        store = self._store()
        body = b"from store\n"
        oid = hashlib.sha1(b"blob " + str(len(body)).encode() + b"\0" + body).hexdigest()
        loose = self._write_loose(store, oid, b"blob", body)
        self.control.mkdir(parents=True, exist_ok=True)
        with mock.patch.dict(os.environ, self.env):
            path = self._module().lock_path(self.repo / ".git", "servir")
        lock = path.open("a")
        self.addCleanup(lock.close)
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)

        req = json.dumps({"repo": str(self.repo), "verbo": "incorporar", "valor": store.name}) + "\n"
        proc = subprocess.run(
            [str(self.scripts / "freno"), "servir"],
            cwd=self.repo, env=self.env, input=req, capture_output=True, text=True, timeout=5,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse(loose.exists())
        self.assertEqual(self.git(self.repo, "cat-file", "-p", oid).stdout, body.decode())

        # Another verb does not incorporate: a pending spoofed object waits and the request goes on to its own checks.
        bad_oid = hashlib.sha1(b"blob 3\0abc").hexdigest()
        bad_file = self._write_loose(store, bad_oid, b"blob", b"forged")
        fcntl.flock(lock, fcntl.LOCK_UN)
        req_limpiar = json.dumps({"repo": str(self.repo), "verbo": "limpiar", "valor": "feature"}) + "\n"
        proc2 = subprocess.run(
            [str(self.scripts / "freno"), "servir"],
            cwd=self.repo, env=self.env, input=req_limpiar, capture_output=True, text=True, timeout=5,
        )
        self.assertIn('"code":"branch_rechazado"', proc2.stderr)  # llegó a limpiar: la rama está en uso
        self.assertTrue(bad_file.exists())

    def test_incorporar_handles_malformed_commit_without_blocking_valid_objects(self):
        store = self._store()
        valid_body = b"good blob\n"
        valid_oid = hashlib.sha1(b"blob " + str(len(valid_body)).encode() + b"\0" + valid_body).hexdigest()
        self._write_loose(store, valid_oid, b"blob", valid_body)

        bad_commit = b"not a real commit"
        bad_oid = hashlib.sha1(b"commit " + str(len(bad_commit)).encode() + b"\0" + bad_commit).hexdigest()
        bad_file = self._write_loose(store, bad_oid, b"commit", bad_commit)

        good_tree = self.git(self.repo, "rev-parse", "HEAD^{tree}").stdout.strip()
        good_commit = (
            f"tree {good_tree}\nauthor T <t@e> 1 +0000\ncommitter T <t@e> 1 +0000\n\ngood\n"
        ).encode()
        good_commit_oid = hashlib.sha1(b"commit " + str(len(good_commit)).encode() + b"\0" + good_commit).hexdigest()
        good_commit_file = self._write_loose(store, good_commit_oid, b"commit", good_commit)

        res = self.freno(self.repo, "incorporar", ok=False)
        event = json.loads(res.stderr.strip())
        self.assertEqual(res.returncode, 1, res.stderr)
        self.assertEqual((event["incorporados"], event["rechazados"], event["invalidos"], event["suplantados"]),
                         (2, 1, 0, 0))
        self.assertTrue(bad_file.exists())
        self.assertFalse(good_commit_file.exists())
        self.assertEqual(self.git(self.repo, "cat-file", "-e", valid_oid, ok=False).returncode, 0)
        self.assertEqual(self.git(self.repo, "cat-file", "-e", good_commit_oid, ok=False).returncode, 0)
        self.assertNotEqual(self.git(self.repo, "cat-file", "-e", bad_oid, ok=False).returncode, 0)

    def _module(self):
        loader = importlib.machinery.SourceFileLoader("freno_under_test", str(SCRIPTS / "freno"))
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("freno_under_test", loader))
        with mock.patch.object(sys, "path", [str(SCRIPTS), *sys.path]):
            loader.exec_module(mod)
        return mod

    def _oid(self, kind, body):
        return hashlib.sha1(kind + b" " + str(len(body)).encode() + b"\0" + body).hexdigest()

    def _store_blobs(self, store, count):
        bodies = [f"blob {i}\n".encode() for i in range(count)]
        return [(self._oid(b"blob", b), self._write_loose(store, self._oid(b"blob", b), b"blob", b)) for b in bodies]

    def _in_principal(self, oid):
        return self.git(self.repo, "cat-file", "-e", oid, ok=False).returncode == 0

    def _other_store(self, store):
        other = store.parent / "otra"
        other.mkdir(exist_ok=True)
        return other

    def _incorporar_events(self, result):
        return [e for e in self.events(result) if e["operation"] == "incorporar"]

    def test_tree_defects_outside_the_list_are_kept_and_fail_the_request(self):
        self.freno(self.wt, "instalar")
        store = self._store()
        [(blob, _)] = self._store_blobs(store, 1)
        target = bytes.fromhex(blob)
        link = b"120000 .gitignore\0" + target
        bodies = [(b"tree", b"100664 a\0" + target),
                  (b"tree", b"040000 a\0" + target + b"40000 a\0" + target),  # tolerado y no tolerado
                  (b"tree", link + b"120000 .gitignore\0" + target),
                  (b"commit", b"basura"),
                  (b"tag", b"basura"),
                  *((b"tree", mode + b" " + name + b"\0" + target) for mode, name in (
                      (b"40000", b".git"), (b"40000", b".."), (b"100644", b"a/b"), (b"120000", b".gitmodules")))]
        files = [self._write_loose(store, self._oid(kind, body), kind, body) for kind, body in bodies]
        result, response = self.servir("incorporar", store.name)
        self.assertEqual(response["status"], 1, result.stderr)
        self.assertEqual([path.exists() for path in files], [True] * len(files))
        self.assertEqual([self._in_principal(self._oid(k, b)) for k, b in bodies], [False] * len(bodies))
        self.assertIn('"code":"objeto_rechazado"', result.stderr)
        tree = self._oid(b"tree", bodies[0][1])
        self.assertIn(f"tree {tree} (badFilemode)", response["message"])
        self.assertIn("averiguá qué lo creó y si lo usa algún commit tuyo; borralo solo si no hace falta",
                      response["message"])
        [event] = self._incorporar_events(result)
        self.assertEqual((event["code"], event["rechazados"]), ("objeto_rechazado", len(bodies)))
        self.assertIn({"oid": tree, "tipo": "tree", "defectos": ["badFilemode"]}, event["detalle"])

    def test_retained_objects_are_named_up_to_ten(self):
        self.freno(self.wt, "instalar")
        store = self._store()
        [(blob, _)] = self._store_blobs(store, 1)
        for i in range(12):
            body = b"100664 f%d\0" % i + bytes.fromhex(blob)
            self._write_loose(store, self._oid(b"tree", body), b"tree", body)
        result, _ = self.servir("incorporar", store.name)
        [event] = self._incorporar_events(result)
        self.assertEqual((event["rechazados"], len(event["detalle"])), (12, 10))

    def test_manual_incorporar_fails_while_an_object_is_retained(self):
        store = self._store()
        self._write_loose(store, self._oid(b"commit", b"basura"), b"commit", b"basura")
        result = self.freno(self.repo, "incorporar", ok=False)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("unterminatedHeader", result.stdout)

    def test_the_documented_lookup_says_which_commits_it_could_not_check(self):
        def write(kind, body):
            (self.root / "raw").write_bytes(body)
            return self.git(self.repo, "hash-object", "-w", "-t", kind, "--literally",
                            str(self.root / "raw")).stdout.strip()

        def tree(*entries):
            return write("tree", b"".join(mode + b" " + name + b"\0" + bytes.fromhex(oid)
                                          for mode, name, oid in entries))

        def commit(root, subject):
            return write("commit", f"tree {root}\nauthor a <a@b> 1 +0000\ncommitter a <a@b> 1 +0000\n\n"
                                   f"{subject}\n".encode())

        blob = write("blob", b"x")
        retained = tree((b"100664", b"a", blob))
        # Un árbol grande después del hallazgo: con `grep -q` en un tubo y pipefail, el commit se perdía.
        big = tree(*((b"100644", b"f%06d" % i, blob) for i in range(60000)))
        commit(tree((b"40000", b"a", retained), (b"40000", b"big", big)), "lo usa")
        unreadable = commit(tree((b"40000", b"a", "1" * 40), (b"40000", b"z", retained)), "ilegible")
        doc = (SCRIPTS.parent / "assets/segundo-plano.md").read_text()
        [lookup] = re.findall(r"^```sh\n# objeto-retenido: mirar\n(.*?)^```$", doc, re.M | re.S)
        for options in ((), ("-o", "pipefail")):
            with self.subTest(options=options):
                result = subprocess.run(["bash", *options, "-c", lookup], cwd=self.repo, capture_output=True,
                                        env=dict(self.env, oid=retained))
                output = result.stdout.decode(errors="replace")
                self.assertIn("lo usa", output)
                self.assertIn(f"no se pudo comprobar {unreadable}", output)

        def loose(oid):
            return self.repo / ".git/objects" / oid[:2] / oid[2:]

        def lookup_output(prefix=""):
            result = subprocess.run(["bash", "-c", prefix + lookup], cwd=self.repo, capture_output=True,
                                    env=dict(self.env, oid=retained))
            return result.stdout.decode(errors="replace")

        closed = commit(tree((b"100644", b"c", blob)), "cerrado")
        loose(closed).chmod(0)  # git lo lista como missing y sale 0
        self.assertIn(f"no se pudo comprobar {closed}", lookup_output())
        fails = 'git() { case "$*" in *batch-all-objects*) return 128 ;; esac; command git "$@"; }\n'
        self.assertIn("no se pudo comprobar la lista de commits", lookup_output(fails))
        # Sin el padre, `git log` falla: el commit que usa el objeto se nombra igual.
        orphan = write("commit", f"tree {retained}\nparent {'2' * 40}\nauthor a <a@b> 1 +0000\n"
                                 "committer a <a@b> 1 +0000\n\nsin padre\n".encode())
        self.assertIn(f"usado por {orphan}", lookup_output())

    def test_symlinked_dot_files_are_incorporated(self):
        store = self._store()
        [(blob, _)] = self._store_blobs(store, 1)
        body = b"".join(b"120000 " + name + b"\0" + bytes.fromhex(blob)
                        for name in (b".gitattributes", b".gitignore", b".mailmap"))
        self._write_loose(store, self._oid(b"tree", body), b"tree", body)
        self.freno(self.repo, "incorporar")
        self.assertTrue(self._in_principal(self._oid(b"tree", body)))
        self.git(self.repo, "gc", "-q")

    def _service(self, mod, store):
        """El pedido del socket en este proceso, para poder inyectar fallas."""
        cwd = os.getcwd()
        self.addCleanup(os.chdir, cwd)
        with mock.patch.object(mod.sys, "stderr", io.StringIO()):
            mod.service_request({"repo": str(self.repo), "verbo": "incorporar", "valor": store.name})

    def test_read_and_memory_errors_keep_the_object_and_fail_the_request(self):
        self.freno(self.wt, "instalar")
        store = self._store()
        [(oid, loose)] = self._store_blobs(store, 1)
        mod = self._module()
        inode = loose.stat().st_ino
        real_read, real_open = os.read, os.open

        def read(fd, size):
            if os.fstat(fd).st_ino == inode:
                raise OSError(5, "EIO")
            return real_read(fd, size)

        def memory(*args):
            raise MemoryError

        def no_access(path, *args, **kwargs):
            if path == oid[2:]:
                raise PermissionError(13, "EACCES")
            return real_open(path, *args, **kwargs)

        cases = {"EIO": (mod.os, "read", read), "memoria": (mod, "_read_loose_object", memory),
                 "sin permiso": (mod.os, "open", no_access)}
        for label, (owner, name, fake) in cases.items():
            with self.subTest(label), mock.patch.dict(os.environ, self.env), mock.patch.object(owner, name, fake):
                with self.assertRaises(mod.Failed) as caught:
                    self._service(mod, store)
                self.assertEqual(caught.exception.code, "incorporar_parcial")
                self.assertTrue(loose.exists())

    def test_an_unreadable_folder_keeps_the_object_and_fails_the_request(self):
        self.freno(self.wt, "instalar")
        store = self._store()
        [(_, loose)] = self._store_blobs(store, 1)
        self.addCleanup(store.chmod, 0o700)
        self.addCleanup(loose.parent.chmod, 0o700)
        # Fanout sin x (falla el lstat), fanout cerrado y almacén cerrado.
        for folder, mode in ((loose.parent, 0o600), (loose.parent, 0), (store, 0)):
            with self.subTest(folder=folder.name, mode=oct(mode)):
                folder.chmod(mode)
                result, response = self.servir("incorporar", store.name)
                folder.chmod(0o700)
                self.assertEqual(response["status"], 1, result.stderr)
                self.assertIn('"code":"incorporar_parcial"', result.stderr)
                self.assertTrue(loose.exists())

    def test_a_folder_named_like_an_object_is_removed_only_when_empty(self):
        self.freno(self.wt, "instalar")
        store = self._store()
        empty, full = store / "ab" / ("1" * 38), store / "cd" / ("2" * 38)
        empty.mkdir(parents=True)
        result, response = self.servir("incorporar", store.name)
        self.assertEqual(response["status"], 1, result.stderr)
        self.assertFalse(empty.exists())
        _, response = self.servir("incorporar", store.name)
        self.assertEqual(response["status"], 0, response)
        full.mkdir(parents=True)
        (full / "dato").write_text("x")
        for _ in range(2):
            result, response = self.servir("incorporar", store.name)
            self.assertEqual(response["status"], 1, result.stderr)
            self.assertIn("sacalos a mano del almacén", response["message"])
            self.assertEqual((full / "dato").read_text(), "x")

    def test_an_object_of_another_kind_than_first_seen_is_left_pending(self):
        store = self._store()
        [(_, loose)] = self._store_blobs(store, 1)
        mod = self._module()
        # La mirada previa dijo tag y al validar es un blob, cuyo turno ya pasó.
        with mock.patch.dict(os.environ, self.env), mock.patch.object(mod, "_peek_kind", lambda *args: b"tag"):
            counts = mod.incorporar_objetos(self.repo / ".git", store.name)
        self.assertEqual((counts.get("pendientes"), counts["incorporados"]), (1, 0))
        self.assertTrue(loose.exists())

    def test_a_compressed_file_over_the_limit_is_kept(self):
        store = self._store()
        [(_, loose)] = self._store_blobs(store, 1)
        mod = self._module()
        with mock.patch.dict(os.environ, self.env), mock.patch.object(mod, "MAX_COMPRESSED_BYTES", 8):
            counts = mod.incorporar_objetos(self.repo / ".git", store.name)
        self.assertEqual((counts.get("excedidos"), counts["invalidos"]), (1, 0))
        self.assertTrue(loose.exists())

    def test_a_file_that_is_not_the_object_is_deleted_and_only_that_request_fails(self):
        self.freno(self.wt, "instalar")
        store = self._store()
        junk = store / "ab" / ("1" * 38)
        junk.parent.mkdir()
        junk.write_bytes(b"not-zlib")
        result, response = self.servir("incorporar", store.name)
        self.assertEqual(response["status"], 1, result.stderr)
        self.assertFalse(junk.exists())
        self.assertIn('"code":"objetos_descartados"', result.stderr)
        _, response = self.servir("incorporar", store.name)
        self.assertEqual(response["status"], 0, response)

    def test_non_utf8_defect_text_and_a_failing_store_do_not_stop_the_others(self):
        store = self._store()
        other = self._other_store(store)  # "otra" va antes que "worktree"
        tag = b"object " + b"1" * 40 + b"\ntype commit\ntag \xff\xfe..x\ntagger T <t@e> 1 +0000\n\nx\n"
        self._write_loose(other, self._oid(b"tag", tag), b"tag", tag)
        [(mine, _)] = self._store_blobs(store, 1)
        result = self.freno(self.repo, "incorporar", ok=False)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("badTagName", result.stdout)
        self.assertTrue(self._in_principal(mine))
        [(second, _)] = self._store_blobs(store, 1)
        mod = self._module()
        real = mod.incorporar_objetos

        def broken(common, name, *args, **kwargs):
            if name == "otra":
                raise OSError(28, "ENOSPC")
            return real(common, name, *args, **kwargs)

        body = b"after the broken store\n"
        later = self._oid(b"blob", body)
        self._write_loose(store, later, b"blob", body)
        err = io.StringIO()
        with mock.patch.dict(os.environ, self.env), mock.patch.object(mod, "incorporar_objetos", broken), \
                mock.patch.object(mod.sys, "stderr", err), self.assertRaises(OSError):
            mod.incorporate(self.repo / ".git")
        self.assertTrue(self._in_principal(later))
        self.assertEqual(json.loads(err.getvalue())["fallidos"], 1)

    def test_a_refusal_git_words_differently_keeps_the_object_and_fails(self):
        self.freno(self.wt, "instalar")
        store = self._store()
        body = b"basura"
        loose = self._write_loose(store, self._oid(b"commit", body), b"commit", body)
        mod = self._module()
        real_run = subprocess.run
        for message in ("fatal: refusing to create malformed object\n", "fatal: corrupt commit\n"):
            def run(cmd, *args, **kwargs):
                if "hash-object" in cmd:
                    return subprocess.CompletedProcess(cmd, 128, "", message)
                return real_run(cmd, *args, **kwargs)

            with self.subTest(message), mock.patch.dict(os.environ, self.env), \
                    mock.patch.object(mod.subprocess, "run", run):
                with self.assertRaises(mod.Failed):
                    self._service(mod, store)
                self.assertTrue(loose.exists())

    def test_an_object_exactly_at_the_cap_is_incorporated(self):
        store = self._store()
        body = b"x" * 1000
        oid = self._oid(b"blob", body)
        self._write_loose(store, oid, b"blob", body)
        mod = self._module()
        mod.MAX_OBJECT_BYTES = len(body)  # el tope es sobre el cuerpo, sin el encabezado
        with mock.patch.dict(os.environ, self.env):
            counts = mod.incorporar_objetos(self.repo / ".git", store.name)
        self.assertEqual((counts["incorporados"], counts.get("excedidos", 0)), (1, 0))

    def test_a_tree_that_repeats_a_path_is_denied_whatever_the_order(self):
        base = self.git(self.repo, "rev-parse", "HEAD:normal").stdout.strip()
        other = self.run_command(self.repo, "/usr/bin/git", "hash-object", "-w", "--stdin", input="other\n").stdout.strip()
        (self.root / "tree").write_bytes(self._tree_entry(b"100644", b"normal", other)
                                         + self._tree_entry(b"100644", b"normal", base))
        tree = self.git(self.repo, "hash-object", "-w", "-t", "tree", "--literally", str(self.root / "tree")).stdout.strip()
        mod = self._module()
        cwd = os.getcwd()
        self.addCleanup(os.chdir, cwd)
        os.chdir(self.repo)
        with mock.patch.dict(os.environ, self.env), self.assertRaises(mod.Denied) as caught:
            mod.tree(tree)
        self.assertEqual(caught.exception.code, "arbol_con_ruta_repetida")

    def test_publicar_waits_for_the_lock_no_longer_than_its_own_budget(self):
        import fcntl
        self.patched_scripts("PUBLISH_LOCK_WAIT = 20", "PUBLISH_LOCK_WAIT = 0")
        self.freno(self.wt, "instalar")
        with mock.patch.dict(os.environ, self.env):
            held = self._module().lock_path(self.repo / ".git", "servir").open("a")
        self.addCleanup(held.close)
        fcntl.flock(held, fcntl.LOCK_EX)
        request = json.dumps({"repo": str(self.repo), "verbo": "publicar", "valor": "feature"}) + "\n"
        result = subprocess.run([str(self.scripts / "freno"), "servir"], cwd=self.repo, env=self.env,
                                input=request, capture_output=True, text=True, timeout=10)
        self.assertIn('"code":"servir_ocupado"', result.stderr)

    def test_incorporar_via_service_processes_only_the_named_store(self):
        self.freno(self.wt, "instalar")
        store = self._store()
        [(mine, _)] = self._store_blobs(store, 1)
        other = self._other_store(store)
        theirs = self._write_loose(other, self._oid(b"blob", b"theirs"), b"blob", b"theirs")
        _, response = self.servir("incorporar", store.name)
        self.assertEqual(response["status"], 0, response)
        self.assertTrue(self._in_principal(mine))
        self.assertTrue(theirs.exists())

    def test_incorporar_via_service_rejects_a_name_that_is_not_one_component(self):
        self.freno(self.wt, "instalar")
        store = self._store()
        [(_, loose)] = self._store_blobs(store, 1)
        for name in (".", "..", "../objetos/" + store.name, store.name + "/x"):
            _, response = self.servir("incorporar", name)
            self.assertEqual(response["status"], 4, (name, response))
        self.assertTrue(loose.exists())

    def test_other_service_verbs_do_not_incorporate(self):
        self.freno(self.wt, "instalar")
        [(_, loose)] = self._store_blobs(self._store(), 1)
        result, _ = self.servir("limpiar", "feature")
        self.assertNotIn('"operation":"incorporar"', result.stderr)
        self.assertTrue(loose.exists())

    def test_incorporar_locked_store_does_not_delay_another(self):
        import fcntl
        self.freno(self.wt, "instalar")
        store = self._store()
        other = self._other_store(store)
        [(mine, _)] = self._store_blobs(store, 1)
        mod = self._module()
        tag = hashlib.sha256(b"otra").hexdigest()[:32]
        with mock.patch.dict(os.environ, self.env):
            held = mod.lock_path(self.repo / ".git", "incorporar-" + tag).open("a")
        self.addCleanup(held.close)
        fcntl.flock(held, fcntl.LOCK_EX)
        _, response = self.servir("incorporar", store.name)
        self.assertEqual(response["status"], 0, response)
        self.assertTrue(self._in_principal(mine))
        theirs = self._write_loose(other, self._oid(b"blob", b"theirs"), b"blob", b"theirs")
        with mock.patch.dict(os.environ, self.env):
            start = time.monotonic()
            counts = mod.incorporate(self.repo / ".git", ["otra"], deadline=start + 30, wait=False)
        self.assertLess(time.monotonic() - start, 5)
        self.assertEqual(counts["ocupados"], 1)
        self.assertTrue(theirs.exists())

    def test_incorporar_stops_at_the_deadline_on_expensive_undeletable_objects(self):
        store = self._store()
        self._store_blobs(store, 20)
        mod = self._module()
        real = mod._read_loose_object

        def slow(*args):
            time.sleep(0.1)
            return real(*args)

        denied = mock.Mock(side_effect=PermissionError(1, "EPERM"))
        with mock.patch.dict(os.environ, self.env), mock.patch.object(mod, "_read_loose_object", slow), \
                mock.patch.object(mod, "_unlink_if_same", lambda *a: False):
            start = time.monotonic()
            counts = mod.incorporar_objetos(self.repo / ".git", store.name, start + 0.5)
        self.assertLess(time.monotonic() - start, 1.5)
        self.assertGreater(counts["pendientes"], 0)

    def test_two_stores_incorporating_at_once_leave_the_principal_clean(self):
        self.freno(self.wt, "instalar")
        stores = [self._store(), self._other_store(self._store())]
        parent = self.git(self.repo, "rev-parse", "main").stdout.strip()
        tips = []
        for store in stores:
            tip = parent
            for i in range(100):
                body = f"{store.name} {i}\n".encode()
                blob = self._oid(b"blob", body)
                entry = b"100644 a\0" + bytes.fromhex(blob)
                commit = (f"tree {self._oid(b'tree', entry)}\nparent {tip}\nauthor T <t@e> 1 +0000\n"
                          "committer T <t@e> 1 +0000\n\nx\n").encode()
                for kind, data in ((b"blob", body), (b"tree", entry), (b"commit", commit)):
                    self._write_loose(store, self._oid(kind, data), kind, data)
                tip = self._oid(b"commit", commit)
            tips.append(tip)
        running = []
        for store in stores:
            request = json.dumps({"repo": str(self.repo), "verbo": "incorporar", "valor": store.name}) + "\n"
            proc = subprocess.Popen([str(self.scripts / "freno"), "servir"], cwd=self.repo, env=self.env,
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            running.append((proc, request))
        for proc, request in running:
            proc.stdin.write(request)
            proc.stdin.flush()
        for proc, _ in running:
            out, err = proc.communicate(timeout=60)
            self.assertEqual(json.loads(out.splitlines()[-1])["status"], 0, err)
        for i, tip in enumerate(tips):
            self.git(self.repo, "update-ref", f"refs/heads/t{i}", tip)
        self.git(self.repo, "fsck", "--full")

    def test_incorporar_keeps_an_object_declared_over_the_cap_without_inflating_it(self):
        import zlib
        store = self._store()
        [(small, _)] = self._store_blobs(store, 1)
        big_body = b"x" * 5000
        big = self._write_loose(store, self._oid(b"blob", big_body), b"blob", big_body)
        # Declara menos del tope y trae más: es inválido y se descarta.
        liar = store / "ab" / ("2" * 38)
        liar.parent.mkdir(exist_ok=True)
        liar.write_bytes(zlib.compress(b"blob 10\0" + b"y" * 5000))
        mod = self._module()
        mod.MAX_OBJECT_BYTES = 1024
        real = zlib.decompressobj
        produced = []

        class Spy:
            def __init__(self):
                self.inner, self.total = real(), 0
                produced.append(self)

            def decompress(self, *args):
                out = self.inner.decompress(*args)
                self.total += len(out)
                return out

            def __getattr__(self, name):
                return getattr(self.inner, name)

        err = io.StringIO()
        with mock.patch.dict(os.environ, self.env), mock.patch.object(mod.sys, "stderr", err), \
                mock.patch.object(mod.zlib, "decompressobj", Spy), mock.patch.object(mod, "_peek_kind", lambda *a: b"blob"), \
                mock.patch.object(mod, "_unlink_if_same", lambda *a: True):
            mod.incorporate(self.repo / ".git", [store.name])
        event = json.loads(err.getvalue())
        self.assertEqual((event["code"], event["level"], event["excedidos"], event["invalidos"], event["incorporados"]),
                         ("objeto_excede_tope", "WARNING", 1, 1, 1))
        self.assertLessEqual(max(spy.total for spy in produced), 1025)
        self.assertTrue(big.exists())
        self.assertTrue(self._in_principal(small))

    def test_incorporar_request_fails_with_its_own_code_on_an_object_over_the_cap(self):
        self.freno(self.wt, "instalar")
        store = self._store()
        header = b"blob " + str((600 << 20) + 1).encode() + b"\0"
        big = store / "ab" / ("3" * 38)
        big.parent.mkdir(exist_ok=True)
        big.write_bytes(__import__("zlib").compress(header + b"x"))
        result, response = self.servir("incorporar", store.name)
        self.assertEqual(response["status"], 1, response)
        self.assertIn("tope", response["message"])
        self.assertIn('"code":"objeto_excede_tope"', result.stderr)
        self.assertTrue(big.exists())

    def _tree_entry(self, mode, name, oid):
        return mode + b" " + name + b"\0" + bytes.fromhex(oid)

    def _malformed_trees(self, padded):
        """Árboles con nombre correcto que la puerta leería distinto que git; suben objetos de apoyo al principal."""
        git_oid = lambda body: self.run_command(
            self.repo, "/usr/bin/git", "hash-object", "-w", "--stdin", input=body).stdout.strip()
        good, evil = git_oid("approved\n"), git_oid("evil\n")
        entry = self._tree_entry
        mode = b"040000" if padded else b"40000"
        sub = entry(b"100644", b"a.md", good)
        (self.root / "sub").write_bytes(sub)
        sub_oid = self.git(self.repo, "hash-object", "-w", "-t", "tree", str(self.root / "sub")).stdout.strip()
        (self.root / "sub").write_bytes(entry(b"100644", b"a.md", evil))
        evil_oid = self.git(self.repo, "hash-object", "-w", "-t", "tree", str(self.root / "sub")).stdout.strip()
        folder = entry(mode, b"skills", sub_oid)
        return {
            "adyacente": entry(b"100644", b"CLAUDE.md", evil) + entry(b"100644", b"CLAUDE.md", good) + folder,
            "separado": entry(b"100644", b"CLAUDE.md", evil) + folder + entry(b"100644", b"CLAUDE.md", good),
            "carpeta": entry(b"100644", b"CLAUDE.md", good) + entry(mode, b"skills", evil_oid) + folder,
            "barra": entry(b"100644", b"CLAUDE.md", good) + entry(b"100644", b"skills/a.md", evil) + folder,
        }

    def test_incorporar_keeps_malformed_trees_and_commits(self):
        self.git(self.repo, "config", "gc.auto", "0")
        store = self._store()
        bodies = [(b"tree", body) for padded in (False, True) for body in self._malformed_trees(padded).values()]
        bodies.append((b"commit", b"basura"))
        oids = [self._oid(kind, body) for kind, body in bodies]
        files = [self._write_loose(store, oid, kind, body) for oid, (kind, body) in zip(oids, bodies)]
        result = self.freno(self.repo, "incorporar", ok=False)
        event = json.loads(result.stderr.strip())
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual((event["rechazados"], event["invalidos"], event["incorporados"], event["level"]),
                         (len(bodies), 0, 0, "WARNING"))
        self.assertTrue(all(path.exists() for path in files))
        self.assertEqual([oid for oid in oids if self._in_principal(oid)], [])
        self.git(self.repo, "gc", "-q")

    def test_gate_rejects_a_duplicated_path_written_straight_into_the_principal(self):
        remote = self.root / "remote.git"
        self.git(self.root, "init", "-q", "--bare", str(remote))
        self.commit(self.repo, "CLAUDE.md", "approved\n")
        self.git(self.repo, "remote", "set-url", "origin", str(remote))
        self.git(self.repo, "push", "-q", "origin", "main")
        body = self._malformed_trees(False)["adyacente"]
        (self.root / "tree").write_bytes(body)
        tree = self.git(self.repo, "hash-object", "-w", "-t", "tree", "--literally", str(self.root / "tree")).stdout.strip()
        commit = self.git(self.repo, "commit-tree", tree, "-p", "main", "-m", "x").stdout.strip()
        self.freno(self.repo, "instalar")
        before = self.git(self.repo, "rev-parse", "main").stdout.strip()
        result = self.git(self.repo, "update-ref", "refs/heads/main", commit, ok=False)
        self.assertNotEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.git(self.repo, "rev-parse", "main").stdout.strip(), before)
        push = self.git(self.repo, "push", "origin", commit + ":refs/heads/main", ok=False)
        self.assertNotEqual(push.returncode, 0, push.stderr)
        self.assertEqual(self.git(remote, "rev-parse", "main").stdout.strip(), before)

    def test_incorporar_cuts_a_batch_by_bytes_within_one_type(self):
        store = self._store()
        self._store_blobs(store, 3)
        mod = self._module()
        mod.MAX_BATCH_BYTES = 1
        real_run = subprocess.run
        staged = []

        def run(cmd, *args, **kwargs):
            if "--stdin-paths" in cmd:
                staged.append(len(kwargs["input"].split()))
            return real_run(cmd, *args, **kwargs)

        with mock.patch.dict(os.environ, self.env), mock.patch.object(mod.subprocess, "run", run):
            mod.incorporar_objetos(self.repo / ".git", store.name)
        self.assertEqual(staged, [1, 1, 1])

    def test_incorporar_counts_a_timed_out_batch_as_pending(self):
        store = self._store()
        objects = self._store_blobs(store, 2)
        mod = self._module()
        real_run = subprocess.run

        def run(cmd, *args, **kwargs):
            if "hash-object" in cmd:
                raise subprocess.TimeoutExpired(cmd, 1)
            return real_run(cmd, *args, **kwargs)

        with mock.patch.dict(os.environ, self.env), mock.patch.object(mod.subprocess, "run", run):
            counts = mod.incorporar_objetos(self.repo / ".git", store.name, time.monotonic() + 30)
        self.assertEqual((counts["pendientes"], counts["incorporados"]), (2, 0))
        self.assertTrue(all(path.exists() for _, path in objects))

    def test_incorporar_request_with_pending_objects_fails(self):
        self.freno(self.wt, "instalar")
        store = self._store()
        [(_, loose)] = self._store_blobs(store, 1)
        self.patched_scripts("SERVICE_BUDGET = 90", "SERVICE_BUDGET = 0")
        self.freno(self.wt, "instalar")
        result, response = self.servir("incorporar", store.name)
        self.assertEqual(response["status"], 1, result.stderr)
        self.assertIn("sin incorporar", response["message"])
        self.assertTrue(loose.exists())

    def test_incorporar_does_not_delete_a_file_that_replaced_the_one_it_read(self):
        mod = self._module()
        read, replacement = self.root / "read", self.root / "replacement"
        read.write_text("a")
        replacement.write_text("b")
        identity = (read.stat().st_dev, read.stat().st_ino)
        folder = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, folder)
        os.replace(replacement, read)
        self.assertTrue(mod._unlink_if_same(folder, "read", identity))
        self.assertEqual(read.read_text(), "b")

    def test_delete_checks_the_file_again_after_opening_a_folder_without_search_permission(self):
        mod = self._module()
        folder_path = self.root / "fan"
        folder_path.mkdir()
        same, other = folder_path / "same", folder_path / "other"
        same.write_text("a")
        other.write_text("b")
        identity = (same.stat().st_dev, same.stat().st_ino)
        folder = os.open(folder_path, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, folder)
        for name, survives in (("same", False), ("other", True)):
            with self.subTest(name):
                folder_path.chmod(0o600)
                self.assertTrue(mod._unlink_if_same(folder, name, identity))
                folder_path.chmod(0o700)
                self.assertEqual((folder_path / name).exists(), survives)

    def test_incorporar_retries_delete_after_opening_the_folder(self):
        store = self._store()
        bad = self._write_loose(store, "ab" + "1" * 38, b"blob", b"x")
        bad.parent.chmod(0o500)
        self.addCleanup(lambda: bad.parent.exists() and bad.parent.chmod(0o700))
        first = self.freno(self.repo, "incorporar", ok=False)
        self.assertEqual(first.returncode, 1, first.stderr)
        event = json.loads(first.stderr.strip())
        self.assertNotIn("sin_borrar", event)
        self.assertFalse(bad.exists())
        self.freno(self.repo, "incorporar")  # lo descartado ya no está: la segunda corrida sale 0

    def test_incorporar_huge_size_header_affects_only_that_object(self):
        import zlib
        store = self._store()
        [(oid, _)] = self._store_blobs(store, 1)
        bad = store / "ab" / ("1" * 38)
        bad.parent.mkdir(exist_ok=True)
        bad.write_bytes(zlib.compress(b"blob " + b"9" * 5000 + b"\0x"))
        first = self.freno(self.repo, "incorporar", ok=False)
        self.assertEqual(first.returncode, 1, first.stderr)
        self.assertTrue(self._in_principal(oid))
        self.assertFalse(bad.exists())
        self.freno(self.repo, "incorporar")  # lo descartado ya no está: la segunda corrida sale 0

    def test_incorporar_read_error_affects_only_that_object(self):
        store = self._store()
        objects = sorted(self._store_blobs(store, 3))
        broken = objects[0][1].stat().st_ino
        mod = self._module()
        real_read = os.read

        def read(fd, size):
            if os.fstat(fd).st_ino == broken:
                raise OSError(5, "EIO")
            return real_read(fd, size)

        with mock.patch.dict(os.environ, self.env), mock.patch.object(mod.os, "read", read):
            counts = mod.incorporar_objetos(self.repo / ".git", store.name)
        self.assertEqual(counts["incorporados"], 2)
        self.assertTrue(objects[0][1].exists())

    def test_incorporar_undeletable_discarded_object_fails_the_request(self):
        self.freno(self.wt, "instalar")
        store = self._store()
        self._write_loose(store, "ab" + "1" * 38, b"blob", b"x")
        mod = self._module()
        denied = mock.Mock(side_effect=PermissionError(1, "EPERM"))
        with mock.patch.dict(os.environ, self.env), mock.patch.object(mod.os, "fchmod", denied):
            real_unlink = os.unlink

            def unlink(path, *args, **kwargs):
                if path == "1" * 38:
                    denied()
                return real_unlink(path, *args, **kwargs)

            with mock.patch.object(mod.os, "unlink", unlink):
                for _ in range(2):
                    err = io.StringIO()
                    with mock.patch.object(mod.sys, "stderr", err):
                        mod.incorporate(self.repo / ".git", [store.name])
                    event = json.loads(err.getvalue())
                    self.assertEqual((event["level"], event["suplantados"], event["sin_borrar"]), ("WARNING", 1, 1))
        _, response = self.servir("incorporar", store.name)
        self.assertEqual(response["status"], 1, response)

    def _manual(self, mod, stores):
        err = io.StringIO()
        with mock.patch.dict(os.environ, self.env), mock.patch.object(mod.sys, "stderr", err):
            counts = mod.incorporate(self.repo / ".git", stores)
        return counts, json.loads(err.getvalue())

    def test_an_unreadable_objects_root_fails_by_hand_and_through_the_socket(self):
        self.freno(self.wt, "instalar")
        store = self._store()
        [(_, loose)] = self._store_blobs(store, 1)
        for folder in (store.parent, store.parent.parent):
            with self.subTest(folder.name):
                self.addCleanup(folder.chmod, 0o755)
                folder.chmod(0)
                manual = self.freno(self.repo, "incorporar", ok=False)
                result, response = self.servir("incorporar", store.name)
                folder.chmod(0o755)
                self.assertNotEqual(manual.returncode, 0, manual.stderr)
                self.assertIn('"code":"PermissionError"', manual.stderr)
                self.assertEqual(response["status"], 1, result.stderr)
                self.assertIn('"code":"PermissionError"', result.stderr)
                self.assertTrue(loose.exists())

    def test_a_failed_write_reports_the_first_object_exit_code_and_git_message(self):
        self.freno(self.wt, "instalar")
        store = self._store()
        [(oid, _)] = self._store_blobs(store, 1)
        fan = self.repo / ".git/objects" / oid[:2]
        fan.mkdir(exist_ok=True)
        fan.chmod(0o500)
        self.addCleanup(fan.chmod, 0o755)
        result, response = self.servir("incorporar", store.name)
        self.assertEqual(response["status"], 1, result.stderr)
        self.assertIn(oid, response["message"])
        [event] = self._incorporar_events(result)
        failed = event["fallo_escritura"]
        self.assertEqual((failed["oid"], failed["salida"]), (oid, 128))
        self.assertIn("error", failed["detalle"])
        [served] = [e for e in self.events(result) if e["operation"] == "servir"]
        self.assertEqual((served["salida"], served["detalle"]), (128, failed["detalle"]))
        manual = self.freno(self.repo, "incorporar", ok=False)
        self.assertIn(oid, manual.stdout + manual.stderr)

    def test_oversized_objects_are_named_up_to_ten(self):
        store = self._store()
        oids = sorted(oid for oid, _ in self._store_blobs(store, 12))
        mod = self._module()
        with mock.patch.object(mod, "MAX_OBJECT_BYTES", 1):
            counts, event = self._manual(mod, [store.name])
        self.assertEqual((counts["excedidos"], len(event["excedidos_objetos"])), (12, 10))
        self.assertIn({"oid": oids[0], "motivo": "excede_tope"}, event["excedidos_objetos"])
        with self.assertRaises(mod.Failed) as caught:
            mod.exigir_completo(counts)
        self.assertIn(oids[0], str(caught.exception))
        self.assertNotIn("en esta worktree", str(caught.exception))

    def test_unread_objects_and_folders_are_named_with_their_errno(self):
        store = self._store()
        [(oid, loose)] = self._store_blobs(store, 1)
        other = self._other_store(store)
        mod = self._module()
        self.addCleanup(other.chmod, 0o755)
        other.chmod(0)
        with mock.patch.object(mod, "_read_loose_object", mock.Mock(side_effect=OSError(5, "EIO"))):
            counts, event = self._manual(mod, [other.name, store.name])
        self.assertEqual(event["sin_leer_objetos"],
                         [{"carpeta": "otra", "motivo": "EACCES"}, {"oid": oid, "motivo": "EIO"}])
        with self.assertRaises(mod.Failed) as caught:
            mod.exigir_completo(counts)
        message = str(caught.exception)
        for text in ("otra (EACCES)", f"{oid} (EIO)", "permisos o disco"):
            self.assertIn(text, message)
        self.assertTrue(loose.exists())

    def test_discards_that_cannot_be_deleted_are_named_with_their_errno(self):
        store = self._store()
        full = store / "cd" / ("2" * 38)
        full.mkdir(parents=True)
        (full / "dato").write_text("x")
        mod = self._module()
        counts, event = self._manual(mod, [store.name])
        self.assertEqual(event["descartes_sin_borrar_objetos"], [{"oid": "cd" + "2" * 38, "motivo": "ENOTEMPTY"}])
        with self.assertRaises(mod.Failed) as caught:
            mod.exigir_completo(counts)
        self.assertIn("cd" + "2" * 38 + " (ENOTEMPTY)", str(caught.exception))

    def test_every_kind_of_retained_object_is_named_in_one_failure(self):
        store = self._store()
        [(big, _)] = self._store_blobs(store, 1)
        body = b"basura"
        rejected = self._oid(b"commit", body)
        self._write_loose(store, rejected, b"commit", body)
        mod = self._module()
        with mock.patch.object(mod, "MAX_OBJECT_BYTES", 6):
            counts, _ = self._manual(mod, [store.name])
        with self.assertRaises(mod.Failed) as caught:
            mod.exigir_completo(counts)
        self.assertEqual(caught.exception.code, "objeto_rechazado")
        for oid in (big, rejected):
            self.assertIn(oid, str(caught.exception))

    def test_a_failing_store_is_listed_with_its_code_and_errno(self):
        store = self._store()
        mod = self._module()
        with mock.patch.object(mod, "incorporar_objetos", mock.Mock(side_effect=PermissionError(13, "no"))):
            err = io.StringIO()
            with mock.patch.object(mod.sys, "stderr", err), self.assertRaises(PermissionError):
                mod.incorporate(self.repo / ".git", [store.name] * 12)
        event = json.loads(err.getvalue())
        self.assertEqual((event["fallidos"], len(event["fallos"])), (12, 10))
        self.assertEqual(event["fallos"][0],
                         {"almacen": store.name, "code": "PermissionError", "errno": "EACCES"})

    def test_an_incorporated_file_that_cannot_be_deleted_has_its_own_code(self):
        store = self._store()
        self._store_blobs(store, 1)
        mod = self._module()
        with mock.patch.object(mod, "_unlink_if_same", lambda *args: False):
            counts, event = self._manual(mod, [store.name])
        self.assertEqual((event["code"], event["sin_borrar"]), ("objetos_sin_borrar", 1))
        mod.exigir_completo(counts)

    def test_a_git_temporary_file_in_a_store_is_left_alone(self):
        store = self._store()
        temp = store / "ab" / "tmp_obj_AbC123"
        temp.parent.mkdir()
        temp.write_bytes(b"a medio escribir")
        self.freno(self.repo, "incorporar")
        self.assertTrue(temp.exists())

    def test_the_callers_object_directory_does_not_divert_the_write(self):
        store = self._store()
        [(oid, _)] = self._store_blobs(store, 1)
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        self.env["GIT_OBJECT_DIRECTORY"] = str(elsewhere)
        self.freno(self.repo, "incorporar")
        del self.env["GIT_OBJECT_DIRECTORY"]
        self.assertTrue(self._in_principal(oid))

    def test_a_fifo_named_like_an_object_does_not_hang_the_request(self):
        store = self._store()
        fifo = store / "ab" / ("1" * 38)
        fifo.parent.mkdir()
        os.mkfifo(fifo)
        result = subprocess.run([str(self.scripts / "freno"), "incorporar"], cwd=self.repo, env=self.env,
                                capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=20)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertFalse(fifo.exists())

    def test_a_blob_of_a_sha256_repository_is_incorporated(self):
        repo = self.root / "sha256"
        self.git(self.root, "init", "-q", "--object-format=sha256", "-b", "main", str(repo))
        body = b"q\n"
        oid = hashlib.sha256(b"blob 2\0" + body).hexdigest()
        self._write_loose(repo / ".git/supervisar/objetos/otra", oid, b"blob", body)
        self.freno(repo, "incorporar")
        self.assertEqual(self.git(repo, "cat-file", "-t", oid).stdout, "blob\n")

    def test_integrar_branch_with_missing_objects_fails_without_moving_principal(self):
        self.freno(self.repo, "instalar")
        before = self.git(self.repo, "rev-parse", "main").stdout.strip()
        body = f"tree {'2' * 40}\nparent {before}\nauthor T <t@e> 1 +0000\ncommitter T <t@e> 1 +0000\n\nx\n"
        (self.root / "commit").write_text(body)
        no_tree = self.git(self.repo, "hash-object", "-w", "-t", "commit", "--literally",
                           str(self.root / "commit")).stdout.strip()
        for oid in (no_tree, "3" * 40):  # sin árbol y sin commit
            (self.repo / ".git/refs/heads/roto").write_text(oid + "\n")
            result, response = self.servir("integrar", "roto")
            self.assertNotEqual(response["status"], 0, result.stderr)
            self.assertEqual(self.git(self.repo, "rev-parse", "main").stdout.strip(), before)

    def test_incorporar_ignores_lock_in_common_dir(self):
        import fcntl
        lock = (self.repo / ".git/incorporar.lock").open("a")
        self.addCleanup(lock.close)
        fcntl.flock(lock, fcntl.LOCK_EX)
        result = subprocess.run([str(self.scripts / "freno"), "incorporar"], cwd=self.repo, env=self.env,
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_host_locks_wait_is_bounded_with_own_code(self):
        import fcntl
        mod = self._module()
        common = self.repo / ".git"
        with mock.patch.dict(os.environ, dict(self.env, XDG_RUNTIME_DIR=str(self.root))):
            for name, code in (("incorporar", "incorporar_ocupado"), ("servir", "servir_ocupado")):
                path = mod.lock_path(common, name)
                self.assertEqual(path.parent, self.root)
                with path.open("a") as held:
                    fcntl.flock(held, fcntl.LOCK_EX)
                    with self.assertRaises(mod.Failed) as caught:
                        with mod.host_lock(common, name, time.monotonic() + 0.2):
                            pass
                self.assertEqual(caught.exception.code, code)

    def test_incorporar_interrupted_run_advanced_one_batch_at_a_time(self):
        store = self._store()
        objects = self._store_blobs(store, 5)
        mod = self._module()
        mod.MAX_BATCH_OBJECTS = 2
        real_run = subprocess.run
        staged = []

        def run(cmd, *args, **kwargs):
            if "hash-object" in cmd:
                temp = Path(kwargs["input"].split()[0]).parent
                staged.append(len(list(temp.iterdir())))
                if len(staged) == 2:
                    raise KeyboardInterrupt
            return real_run(cmd, *args, **kwargs)

        with mock.patch.dict(os.environ, self.env), mock.patch.object(mod.subprocess, "run", run):
            with self.assertRaises(KeyboardInterrupt):
                mod.incorporar_objetos(self.repo / ".git", store.name)
        self.assertEqual(staged, [2, 2])
        self.assertEqual(sum(self._in_principal(oid) for oid, _ in objects), 2)
        self.assertEqual(sum(path.exists() for _, path in objects), 3)

    def test_incorporar_batches_by_bytes_and_keeps_type_order(self):
        store = self._store()
        tree_body = b""
        blob = self._store_blobs(store, 1)[0][0]
        tree = self._oid(b"tree", tree_body + b"100644 a\0" + bytes.fromhex(blob))
        self._write_loose(store, tree, b"tree", b"100644 a\0" + bytes.fromhex(blob))
        commit_body = f"tree {tree}\nauthor T <t@e> 1 +0000\ncommitter T <t@e> 1 +0000\n\nx\n".encode()
        self._write_loose(store, self._oid(b"commit", commit_body), b"commit", commit_body)
        mod = self._module()
        mod.MAX_BATCH_BYTES = 1
        real_run = subprocess.run
        kinds = []

        def run(cmd, *args, **kwargs):
            if "hash-object" in cmd:
                kinds.append(cmd[cmd.index("-t") + 1])
            return real_run(cmd, *args, **kwargs)

        with mock.patch.dict(os.environ, self.env), mock.patch.object(mod.subprocess, "run", run):
            self.assertEqual(mod.incorporar_objetos(self.repo / ".git", store.name)["incorporados"], 3)
        self.assertEqual(kinds, ["blob", "tree", "commit"])

    def test_incorporar_writes_the_validated_type_not_the_peeked_one(self):
        import zlib
        store = self._store()
        [(blob, _)] = self._store_blobs(store, 1)
        body = b"100644 a\0" + bytes.fromhex(blob)
        oid = self._oid(b"tree", body)
        raw = b"tree " + str(len(body)).encode() + b"\0" + body
        deflate = zlib.compressobj(wbits=-15)
        # Bloques vacíos al principio: la mirada previa no llega a ver el encabezado.
        stream = (b"\x78\x01" + b"\x00\x00\x00\xff\xff" * 200 + deflate.compress(raw) + deflate.flush()
                  + zlib.adler32(raw).to_bytes(4, "big"))
        loose = store / oid[:2] / oid[2:]
        loose.parent.mkdir(exist_ok=True)
        loose.write_bytes(stream)
        self.freno(self.repo, "incorporar")
        self.assertTrue(self._in_principal(oid))
        self.assertFalse(loose.exists())

    def test_incorporar_keeps_objects_when_git_dies_for_another_reason(self):
        store = self._store()
        [(blob, _)] = self._store_blobs(store, 1)
        paths = []
        for mode in (b"100644", b"0100644"):  # directo y por la excepción de los ceros
            body = mode + b" a\0" + bytes.fromhex(blob)
            paths.append(self._write_loose(store, self._oid(b"tree", body), b"tree", body))
        mod = self._module()
        real_run = subprocess.run

        def run(cmd, *args, **kwargs):
            padded = "--literally" in cmd
            if "hash-object" in cmd and "tree" in cmd and (padded or not dying_only_padded):
                return subprocess.CompletedProcess(cmd, 128, "", "fatal: mmap failed: Cannot allocate memory\n")
            return real_run(cmd, *args, **kwargs)

        for dying_only_padded in (False, True):
            with self.subTest(dying_only_padded=dying_only_padded), mock.patch.dict(os.environ, self.env), \
                    mock.patch.object(mod.subprocess, "run", run):
                counts = mod.incorporar_objetos(self.repo / ".git", store.name)
                self.assertEqual(counts["invalidos"], 0)
                self.assertGreaterEqual(counts["sin_escribir"], 1)
                self.assertTrue(paths[1].exists())

    def test_incorporar_removes_own_leftover_temps_only(self):
        common = self.repo / ".git"
        store = self._store()
        prefix = "supervisar-incorporar-{}-".format
        own = common / (prefix(hashlib.sha256(store.name.encode()).hexdigest()[:32]) + "dead")
        neighbour = common / (prefix(hashlib.sha256(b"otra").hexdigest()[:32]) + "dead")
        foreign = common / "tmp-ajeno"
        for folder in (own, neighbour, foreign):
            folder.mkdir()
            (folder / "x").write_text("x")
        self.freno(self.repo, "incorporar")
        self.assertFalse(own.exists())
        self.assertTrue(neighbour.exists())
        self.assertTrue(foreign.exists())

    def test_incorporar_accepts_tree_that_strict_hash_object_rejects(self):
        store = self._store()
        [(blob, _)] = self._store_blobs(store, 1)
        sub = b"100644 a\0" + bytes.fromhex(blob)
        top = b"040000 dir\0" + bytes.fromhex(self._oid(b"tree", sub))
        self._write_loose(store, self._oid(b"tree", sub), b"tree", sub)
        self._write_loose(store, self._oid(b"tree", top), b"tree", top)
        self.freno(self.repo, "incorporar")
        self.assertTrue(self._in_principal(self._oid(b"tree", top)))

    def test_incorporar_keeps_object_that_cannot_be_written(self):
        store = self._store()
        objects = sorted(self._store_blobs(store, 3))
        oid, loose = objects[0]
        fan = self.repo / ".git/objects" / oid[:2]
        fan.mkdir(exist_ok=True)
        fan.chmod(0o500)
        self.addCleanup(fan.chmod, 0o755)
        result = self.freno(self.repo, "incorporar", ok=False)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn('"code":"git_hash_object"', result.stderr)
        self.assertTrue(loose.exists())
        self.assertTrue(all(self._in_principal(other) for other, _ in objects[1:]))

    def test_incorporar_fsyncs_loose_objects(self):
        self._store_blobs(self._store(), 1)
        trace = self.root / "trace"
        self.env["GIT_TRACE2_EVENT"] = str(trace)
        self.freno(self.repo, "incorporar")
        self.assertIn('"category":"fsync"', trace.read_text())  # sin core.fsync git no sincroniza sueltos

    def test_incorporar_and_lock_budgets_fit_the_unit(self):
        mod = self._module()
        unit = (SCRIPTS.parent / "assets/supervisar-freno@.service").read_text()
        runtime_max = int(re.search(r"RuntimeMaxSec=(\d+)", unit)[1])
        self.assertLess(mod.PUBLISH_LOCK_WAIT + mod.PUSH_TIMEOUT, runtime_max)
        self.assertLess(mod.SERVICE_BUDGET + 50, runtime_max)  # 50 s: la firma
        [(_, loose)] = self._store_blobs(self._store(), 1)
        with mock.patch.dict(os.environ, self.env):
            counts = mod.incorporar_objetos(self.repo / ".git", loose.parent.parent.name, time.monotonic())
        self.assertEqual(counts["pendientes"], 1)
        self.assertTrue(loose.exists())

    def test_incorporar_rejects_truncated_trailing_and_oversized_zlib(self):
        import importlib.machinery, importlib.util, zlib
        store = self._store()
        body = b"x" * 2048
        raw = b"blob " + str(len(body)).encode() + b"\0" + body
        full_z = zlib.compress(raw)

        # Truncated zlib
        trunc_oid = "11" + "a" * 38
        trunc_file = store / trunc_oid[:2] / trunc_oid[2:]
        trunc_file.parent.mkdir(parents=True, exist_ok=True)
        trunc_file.write_bytes(full_z[:10])

        # Trailing garbage after zlib stream
        trail_raw = b"blob 2\0ok"
        trail_oid = hashlib.sha1(trail_raw).hexdigest()
        trail_file = store / trail_oid[:2] / trail_oid[2:]
        trail_file.parent.mkdir(parents=True, exist_ok=True)
        trail_file.write_bytes(zlib.compress(trail_raw) + b"junk")

        # Validly compressed blob exceeding cap
        big_oid = hashlib.sha1(raw).hexdigest()
        big_file = store / big_oid[:2] / big_oid[2:]
        big_file.parent.mkdir(parents=True, exist_ok=True)
        big_file.write_bytes(full_z)

        loader = importlib.machinery.SourceFileLoader("freno_under_test", str(SCRIPTS / "freno"))
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("freno_under_test", loader))
        with mock.patch.object(sys, "path", [str(SCRIPTS), *sys.path]):
            loader.exec_module(mod)
        mod.MAX_OBJECT_BYTES = 1024
        with mock.patch.dict(os.environ, self.env):
            counts = mod.incorporar_objetos(self.repo / ".git", store.name)
        self.assertEqual(counts, {"incorporados": 0, "suplantados": 0, "invalidos": 2, "excedidos": 1,
                                  "excedidos_objetos": [{"oid": big_oid, "motivo": "excede_tope"}]})
        self.assertFalse(trunc_file.exists())
        self.assertFalse(trail_file.exists())
        self.assertTrue(big_file.exists())


class PruebasTocadasTests(unittest.TestCase):
    CASOS = "def test_uno():\n    pass\n\n\ndef test_dos():\n    pass\n"

    def setUp(self):
        self.fixture = FrenoTests(methodName="run")
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        for attr in ("root", "repo", "wt", "remote", "state", "control", "inbox", "env", "scripts"):
            setattr(self, attr, getattr(self.fixture, attr))
        self.commit(self.repo, "tests/test_a.py", self.CASOS)
        self.git(self.repo, "push", "-q", "origin", "main")
        self.git(self.wt, "merge", "-q", "--ff-only", "main")
        self.freno(self.repo, "instalar")
        self.registro = self.control / "pruebas-tocadas.jsonl"

    def run_command(self, *args, **kwargs):
        return self.fixture.run_command(*args, **kwargs)

    def git(self, *args, **kwargs):
        return self.fixture.git(*args, **kwargs)

    def freno(self, *args, **kwargs):
        return self.fixture.freno(*args, **kwargs)

    def commit(self, *args, **kwargs):
        return self.fixture.commit(*args, **kwargs)

    def approve(self, *args, **kwargs):
        return self.fixture.approve(*args, **kwargs)

    def fake_gh(self):
        scripts = self.fixture.fake_gh()
        self.scripts = scripts
        return scripts

    def patched_scripts(self, old, new):
        self.fixture.patched_scripts(old, new)
        self.scripts = self.fixture.scripts

    def servir(self, verbo, valor, ok=False):
        request = json.dumps({"repo": str(self.repo), "verbo": verbo, "valor": valor}) + "\n"
        result = self.freno(self.repo, "servir", input=request, ok=ok)
        return result, json.loads(result.stdout.splitlines()[-1])

    def registro_filas(self):
        if not self.registro.exists():
            return []
        return [json.loads(line) for line in self.registro.read_text().splitlines() if line]

    def frenos_eventos(self):
        journal = self.control / "frenos.jsonl"
        if not journal.exists():
            return []
        return [json.loads(line)["accion"] for line in journal.read_text().splitlines() if line]

    def destrabar_recibo(self, ruta, anterior, nuevo, destino=None):
        self.control.mkdir(parents=True, exist_ok=True)
        with self.registro.open("a") as out:
            out.write(json.dumps({
                "evento": "destrabe", "fecha": "2026-12-29T00:00:00+00:00",
                "ruta": ruta, "anterior": anterior, "nuevo": nuevo, "destino": destino,
                "desenlace": "legitima", "referencia": "msg_1", "por": "ctx_1",
            }) + "\n")

    def oid(self, ref, ruta):
        return self.git(self.repo, "rev-parse", f"{ref}:{ruta}").stdout.strip()

    def test_cuatro_caminos_frenan_y_nombran_el_archivo_sin_duplicar(self):
        head = self.commit(self.wt, "tests/test_a.py", "def test_uno():\n    return\n")
        base = self.git(self.repo, "rev-parse", "main").stdout.strip()

        res, response = self.servir("integrar", "feature")
        self.assertEqual((res.returncode, response["status"]), (4, 4), res.stderr)
        self.assertIn("tests/test_a.py", response["message"])
        self.assertIn("destrabar", response["message"])
        self.assertEqual(self.git(self.repo, "rev-parse", "main").stdout.strip(), base)
        # El servicio frena antes de git_apply: una sola línea de frenado, sin repetir el hook.
        self.assertEqual(len(self.registro_filas()), 1)

        scripts = self.fake_gh()
        self.env["FAKE_PR"] = json.dumps({
            "number": 42, "baseRefOid": base, "headRefOid": head, "baseRefName": "main",
        })

        for name, fn in (
            ("merge", lambda: self.git(self.repo, "merge", "--ff-only", "feature", ok=False)),
            ("update-ref", lambda: self.git(self.wt, "update-ref", "refs/heads/main", head, ok=False)),
            ("push", lambda: self.git(self.wt, "push", "origin", "feature:main", ok=False)),
            ("gh-pr", lambda: self.run_command(self.repo, str(scripts / "gh"), "pr", "merge", "42", "--merge")),
            ("freno-pedir-pr", lambda: self.freno(self.repo, "pedir", "--operacion", "publicar",
                                                  "--destino", "github.com/owner/repo#42",
                                                  "--", "gh", "pr", "merge", "42", "--merge", ok=False)),
            ("freno-comprobar-pr", lambda: self.freno(self.repo, "comprobar", "--operacion", "publicar",
                                                      "--destino", "github.com/owner/repo#42",
                                                      "--", "gh", "pr", "merge", "42", "--merge", ok=False)),
        ):
            with self.subTest(camino=name):
                res = fn()
                self.assertNotEqual(res.returncode, 0)
                if name not in ("merge", "update-ref", "push"):
                    self.assertEqual(res.returncode, 4, res.stdout + res.stderr)
                salida = res.stdout + res.stderr
                self.assertIn("tests/test_a.py", salida)
                self.assertIn("destrabar", salida)
                self.assertEqual(self.git(self.repo, "rev-parse", "main").stdout.strip(), base)

    def test_pr_a_otra_rama_no_frena_y_sin_baseRefName_falla_cerrado(self):
        head = self.commit(self.wt, "tests/test_a.py", "def test_uno():\n    return\n")
        base = self.git(self.repo, "rev-parse", "main").stdout.strip()
        scripts = self.fake_gh()
        self.env["FAKE_PR"] = json.dumps({
            "number": 42, "baseRefOid": base, "headRefOid": head, "baseRefName": "develop",
        })
        res = self.run_command(self.repo, str(scripts / "gh"), "pr", "merge", "42", "--merge")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.env["FAKE_PR"] = json.dumps({"number": 42, "baseRefOid": base, "headRefOid": head})
        res = self.run_command(self.repo, str(scripts / "gh"), "pr", "merge", "42", "--merge")
        self.assertNotEqual(res.returncode, 0)

    def test_freno_por_pruebas_no_reserva_ni_gasta_permiso_de_denis(self):
        self.commit(self.wt, "skills/demo", "protected")
        self.commit(self.wt, "tests/test_a.py", "def test_uno():\n    return\n")
        self.approve(self.wt, "integrar", "main", id="msg_int")
        self.approve(self.wt, "publicar", "origin/main", id="msg_pub")
        self.assertEqual(self.frenos_eventos(), ["habilitar", "habilitar"])

        self.assertNotEqual(self.git(self.repo, "merge", "--ff-only", "feature", ok=False).returncode, 0)
        self.assertEqual(self.servir("integrar", "feature")[1]["status"], 4)
        self.assertNotEqual(self.git(self.wt, "push", "origin", "feature:main", ok=False).returncode, 0)
        self.assertEqual(self.frenos_eventos(), ["habilitar", "habilitar"])

    def test_recibo_distinto_sigue_frenando_y_exacto_pasa(self):
        self.commit(self.wt, "tests/test_a.py", "uno\n")
        viejo = self.oid("main", "tests/test_a.py")
        primero = self.oid("feature", "tests/test_a.py")
        self.destrabar_recibo("tests/test_a.py", viejo, primero)
        self.commit(self.wt, "tests/test_a.py", "dos\n")
        res, response = self.servir("integrar", "feature")
        self.assertEqual(response["status"], 4, res.stderr)
        self.destrabar_recibo("tests/test_a.py", viejo, self.oid("feature", "tests/test_a.py"))
        _, response = self.servir("integrar", "feature", ok=True)
        self.assertEqual(response["status"], 0, response)

    def test_revert_de_uno_y_varios_avances_y_archivo_de_intent_pasan(self):
        def deshacer(desde):
            parche = subprocess.run(["/usr/bin/git", "diff", "--binary", desde, "main"],
                                    cwd=self.wt, capture_output=True, check=True).stdout
            subprocess.run(["/usr/bin/git", "apply", "-R", "--index"], cwd=self.wt, input=parche, check=True)
            self.git(self.wt, "commit", "-qm", "revert")

        previo = self.git(self.repo, "rev-parse", "main").stdout.strip()
        self.commit(self.wt, "tests/test_a.py", self.CASOS + "\ndef test_tres():\n    pass\n")
        self.git(self.repo, "merge", "-q", "--ff-only", "feature")
        medio = self.git(self.repo, "rev-parse", "main").stdout.strip()
        self.commit(self.wt, "tests/test_b.py", self.CASOS)
        self.git(self.repo, "merge", "-q", "--ff-only", "feature")

        for desde in (medio, previo):
            with self.subTest(desde=desde):
                self.git(self.wt, "reset", "-q", "--hard", "main")
                deshacer(desde)
                self.git(self.repo, "merge", "-q", "--ff-only", "feature")
                self.git(self.repo, "reset", "-q", "--hard", self.git(self.repo, "rev-parse", "HEAD~1").stdout.strip())
                self.git(self.wt, "reset", "-q", "--hard", "main")

        self.commit(self.wt, "intent/x/tests/test_i.py", self.CASOS)
        self.git(self.repo, "merge", "-q", "--ff-only", "feature")
        self.git(self.wt, "merge", "-q", "--ff-only", "main")
        (self.wt / "intent/archivo").mkdir(exist_ok=True)
        self.git(self.wt, "mv", "intent/x", "intent/archivo/x")
        self.git(self.wt, "commit", "-qm", "archivar")
        self.git(self.repo, "merge", "-q", "--ff-only", "feature")

    def test_registro_ilegible_e_import_roto_salen_1(self):
        self.commit(self.wt, "tests/test_a.py", "roto\n")
        self.control.mkdir(parents=True, exist_ok=True)
        self.registro.write_text("{roto\n")
        res, response = self.servir("integrar", "feature")
        self.assertEqual((res.returncode, response["status"]), (1, 1), res.stderr)
        self.assertIn("registro ilegible", response["message"])

        self.freno(self.repo, "desinstalar")
        self.patched_scripts("PUSH_TIMEOUT = 120", "PUSH_TIMEOUT = 120")
        (self.scripts / "pruebas.py").write_text("raise RuntimeError('boom')\n")
        self.freno(self.repo, "instalar")
        self.registro.unlink()
        res, response = self.servir("integrar", "feature")
        self.assertEqual((res.returncode, response["status"]), (1, 1), res.stderr)
        self.assertIn("pruebas", response["message"].lower())

    def test_150_pruebas_largas_llegan_enteras_por_servicio(self):
        archivos = {f"tests/{'d' * 120}/{'e' * 120}/test_{n:03}_{'ñ' * 100}.py": self.CASOS for n in range(150)}
        for ruta, texto in archivos.items():
            target = self.repo / ruta
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(texto)
        self.git(self.repo, "add", "-A")
        self.git(self.repo, "commit", "-qm", "seed 150")
        self.git(self.wt, "merge", "-q", "--ff-only", "main")
        for ruta in archivos:
            (self.wt / ruta).write_text("cambio\n")
        self.git(self.wt, "add", "-A")
        self.git(self.wt, "commit", "-qm", "touch 150")
        res, response = self.servir("integrar", "feature")
        self.assertEqual((res.returncode, response["status"]), (4, 4), res.stderr)
        self.assertLessEqual(len(res.stdout.splitlines()[-1].encode("utf-8")) + 1, 16384)
        self.assertIn("150", response["message"])
        self.assertIn("destrabar (--worker <ctx> [--run <run>] | --pregunta <msg>)", response["message"])

    def test_mirar_por_servicio_dice_cuantas_lineas_faltan(self):
        archivos = {f"tests/test_{n:03}_{'x' * 80}.py": self.CASOS for n in range(150)}
        for ruta, texto in archivos.items():
            (self.repo / ruta).write_text(texto)
        self.git(self.repo, "add", "-A")
        self.git(self.repo, "commit", "-qm", "seed 150")
        self.git(self.wt, "merge", "-q", "--ff-only", "main")
        for ruta in archivos:
            (self.wt / ruta).write_text("cambio\n")
        self.git(self.wt, "add", "-A")
        self.git(self.wt, "commit", "-qm", "touch 150")
        res, response = self.servir("mirar", json.dumps({"rama": "feature", "motivo": None}))
        self.assertEqual(response["status"], 4, res.stderr)
        self.assertLessEqual(len(res.stdout.splitlines()[-1].encode("utf-8")) + 1, 16384)
        llegan = sum(linea.startswith("prueba tocada: ") for linea in response["message"].splitlines())
        self.assertGreater(llegan, 0)
        self.assertIn(f"faltan {150 - llegan} líneas", response["message"])
        self.assertIn("mirar sin --rama", response["message"])
        self.assertIn("dentro de aislado", response["message"])
        self.assertIn("destrabar (--worker <ctx>", response["message"])

    def test_mirar_por_servicio_no_prueba_lineas_que_no_entran(self):
        loader = importlib.machinery.SourceFileLoader("freno_under_test", str(SCRIPTS / "freno"))
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("freno_under_test", loader))
        with mock.patch.object(sys, "path", [str(SCRIPTS), *sys.path]):
            loader.exec_module(mod)
        linea = f"prueba tocada: r · {'1' * 40}..{'2' * 40} · x"  # la más corta posible
        pruebas = mock.Mock(SCRIPTS_DIR=SCRIPTS, MAX_RESPUESTA=16384)
        pruebas._mirar.side_effect = lambda rama, motivo: print("\n".join([linea] * 2000)) or [{}]
        pruebas.mensaje.side_effect = lambda filas, antes="": antes
        pruebas.entra.side_effect = lambda texto: len(texto.encode()) <= 16384
        mod.load_pruebas = lambda: pruebas
        self.addCleanup(os.chdir, os.getcwd())
        valor = json.dumps({"rama": "feature", "motivo": None})
        with mock.patch.dict(os.environ, self.env), self.assertRaises(mod.Denied) as caso:
            mod.service_request({"repo": str(self.repo), "verbo": "mirar", "valor": valor})
        mensaje = str(caso.exception)
        self.assertLess(pruebas.mensaje.call_count, 250)
        self.assertIn(f"faltan {2000 - mensaje.count(linea)} líneas", mensaje)

    def test_mirar_rama_inexistente_sale_1_por_servicio_y_fuera(self):
        res, response = self.servir("mirar", json.dumps({"rama": "no-existe", "motivo": None}))
        self.assertEqual((res.returncode, response["status"]), (1, 1), res.stderr)
        self.assertIn("refs/heads/no-existe", response["message"])
        self.assertIn("rama_invalida", res.stderr)
        fuera = self.run_command(self.wt, sys.executable, str(SCRIPTS / "pruebas.py"), "mirar",
                                 "--rama", "no-existe")
        self.assertEqual(fuera.returncode, 1, fuera.stdout + fuera.stderr)
        self.assertIn("refs/heads/no-existe", fuera.stdout + fuera.stderr)

    def test_destrabar_por_socket_devuelve_el_aviso(self):
        ruta = self.root / "freno.sock"
        with socket.socket(socket.AF_UNIX) as servidor:
            servidor.bind(str(ruta))
            servidor.listen()
            servidor.settimeout(10)

            def contestar():
                conexion, _ = servidor.accept()
                with conexion, conexion.makefile("rb") as pedido:
                    pedido.readline()
                    conexion.sendall(b'{"message":"Aviso: recibo suelto","status":0}\n')

            hilo = threading.Thread(target=contestar)
            hilo.start()
            codigo = ("import os, sys, runpy\n"
                      "sys.path.insert(0, os.path.dirname(sys.argv[1]))\n"
                      "f = runpy.run_path(sys.argv[1])\n"
                      "f['socket_client'].__globals__['SOCKET'] = __import__('pathlib').Path(sys.argv[2])\n"
                      "print(f['socket_client']('destrabar', '{}'))\n")
            result = self.run_command(self.wt, sys.executable, "-c", codigo, str(SCRIPTS / "freno"), str(ruta))
            hilo.join(10)
        self.assertIn("Aviso: recibo suelto", result.stdout, result.stderr)

    def test_prueba_declarada_entra_por_pr_push_y_merge(self):
        (self.wt / "intent/x").mkdir(parents=True)
        (self.wt / "intent/x/plan.md").write_text(
            "# Plan\nEstado: aceptado\n\n## Pruebas existentes que cambian\n- `tests/test_a.py`: pedido\n")
        (self.wt / "tests/test_a.py").write_text("def test_uno():\n    return\n")
        self.git(self.wt, "add", "-A")
        self.git(self.wt, "commit", "-qm", "plan")
        head = self.git(self.wt, "rev-parse", "HEAD").stdout.strip()
        base = self.git(self.repo, "rev-parse", "main").stdout.strip()
        scripts = self.fake_gh()
        self.env["FAKE_PR"] = json.dumps({
            "number": 42, "baseRefOid": base, "headRefOid": head, "baseRefName": "main",
        })
        res = self.run_command(self.repo, str(scripts / "gh"), "pr", "merge", "42", "--merge")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.git(self.wt, "push", "origin", "feature:main")
        self.git(self.repo, "merge", "--ff-only", "feature")
        self.assertEqual(self.git(self.repo, "rev-parse", "main").stdout.strip(), head)
        self.assertEqual(self.registro_filas(), [])

    def test_mirar_y_destrabar_por_servicio_validan_campos(self):
        self.commit(self.wt, "tests/test_a.py", "cambio\n")
        for verbo, bad in (
            ("mirar", "{roto"),
            ("mirar", json.dumps({"rama": "feature"})),
            ("mirar", json.dumps({"rama": "feature", "motivo": None, "extra": "x"})),
            ("mirar", json.dumps({"rama": "-bad", "motivo": None})),
            ("mirar", json.dumps({"rama": "HEAD", "motivo": None})),
            ("mirar", json.dumps({"rama": "feature", "motivo": 1})),
            ("destrabar", "{roto"),
            ("destrabar", json.dumps({"pregunta": "msg_1", "extra": "x"})),
            ("destrabar", json.dumps({"pregunta": "no_es_msg"})),
            ("destrabar", json.dumps({"run": "run_1", "worker": "ctx_1", "terminal": ""})),
            ("destrabar", json.dumps({"run": "malo", "worker": "ctx_1", "terminal": "term_1"})),
            ("destrabar", json.dumps({"run": "run_1", "worker": "malo", "terminal": "term_1"})),
            ("destrabar", json.dumps({"run": "run_1", "worker": "ctx_1", "terminal": "term mala"})),
        ):
            with self.subTest(verbo=verbo, bad=bad):
                _, response = self.servir(verbo, bad)
                if verbo == "mirar" and "HEAD" in bad:  # rama inexistente: fallo, no freno
                    self.assertEqual(response["status"], 1, response)
                    self.assertIn("refs/heads/HEAD", response["message"])
                else:
                    self.assertEqual(response["status"], 4, response)

        _, response = self.servir("mirar", json.dumps({"rama": "feature", "motivo": None}))
        self.assertEqual(response["status"], 4, response)
        self.assertIn("tests/test_a.py", response["message"])
        self.assertEqual(len(self.registro_filas()), 1)

        _, response = self.servir("mirar", json.dumps({"rama": "feature", "motivo": "pedido"}))
        self.assertEqual(response["status"], 4, response)
        self.assertIn("opciones: a) Aceptar el cambio en esas pruebas", response["message"])
        self.assertIn("pruebas: 1 · versión:", response["message"])

    def test_otras_ramas_y_principal_nueva_no_cargan_pruebas(self):
        self.patched_scripts("PUSH_TIMEOUT = 120", "PUSH_TIMEOUT = 120")
        (self.scripts / "pruebas.py").write_text("raise RuntimeError('no debe importarse')\n")
        self.freno(self.repo, "desinstalar")
        self.freno(self.repo, "instalar")
        self.commit(self.wt, "ordinary", "work")
        self.git(self.wt, "push", "-q", "origin", "feature")
        # Principal recién creada (old nulo) en un repo aparte.
        nuevo = self.root / "nuevo"
        nuevo.mkdir()
        self.git(nuevo, "init", "-q", "-b", "main")
        self.git(nuevo, "config", "user.name", "Fixture")
        self.git(nuevo, "config", "user.email", "fixture@example.test")
        self.git(nuevo, "config", "supervisar.principal", "main")
        self.freno(nuevo, "instalar")
        self.commit(nuevo, "tests/test_n.py", self.CASOS)

