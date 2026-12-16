"""Property tests for estado's questions(): same messages, any order or combination (spec descartar-conflictos)."""
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path
import random
import re
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "skills/supervisar/scripts/estado"
loader = SourceFileLoader("estado_mod", str(SCRIPT))
spec = spec_from_loader("estado_mod", loader)
estado = module_from_spec(spec)
loader.exec_module(estado)

SUPERVISOR = "term_sup"
ORCH = "term_orq"
RUN = "run_1"
QID = "msg_q1"
SEED = 20261214
ITERATIONS = 4000

ANSWER_KINDS = [
    ("re", "a) sí"),
    ("re", "a — sí, dale"),
    ("re", "b) no"),
    ("re", "b"),
    ("re", "texto libre"),
    ("re_sup", "a) sí"),
    ("re_sup", "b) no"),
    ("def", "definitiva: b) no"),
    ("def", "Definitiva:   pará"),
    ("def", "definitiva:"),
    ("def", "DEFINITIVA:  "),
    ("dec", "a) Permission granted"),
    ("dec", "b) no"),
    ("dec", "pará"),
    ("dec", "anulada: ya no"),
    ("dec", "  ANULADA:  ya no  "),
    ("dec", "Anulada:x"),
    ("dec", "ya resuelta (panel)"),
]

EXCLUDED_CHOICES = (None, None, "closed", "superseded", "archived", "fallen")

EDGE_CASES = [
    ([], True, False, None),
    ([], False, False, None),
    ([("def", "definitiva:"), ("def", "DEFINITIVA:  ")], True, False, None),
    ([("re", "texto libre")], True, False, None),
    ([("re", "texto libre")], False, False, None),
    ([("re", "a) sí"), ("re_sup", "b) no")], True, False, None),
    ([("re_sup", "b) no"), ("re", "a) sí")], True, False, None),
    ([("re", "a — sí, dale"), ("dec", "pará")], True, False, None),
    ([("dec", "  ANULADA:  ya no  "), ("def", "Definitiva:   pará")], True, False, None),
    ([("dec", "Anulada:x")], True, False, None),
    ([("dec", "ya resuelta (panel)"), ("re", "a) sí"), ("re", "b) no")], True, False, None),
    ([("re", "a) sí"), ("re", "b) no")], True, True, None),
    ([("re", "a) sí"), ("re", "b) no")], True, False, "fallen"),
    ([("def", "definitiva: b) no"), ("def", "Definitiva:   pará")], True, False, None),
]


def stamp(i):
    return f"2026-12-13T10:{i // 60:02d}:{i % 60:02d}Z"


def build(events, with_options, replaced):
    body = "opciones: a) sí · b) no" if with_options else "contexto: algo"
    question = dict(id=QID, subject="pregunta: ¿Seguimos?", body=body, created_at=stamp(0), from_handle=ORCH)
    messages, replies = [question], []
    for i, (kind, text) in enumerate(events, start=1):
        row = dict(id=f"msg_e{i:03d}", created_at=stamp(i), body=text)
        if kind == "dec":
            messages.append(dict(row, subject=f"decisión: {QID}", from_handle=ORCH))
        else:
            replies.append(dict(row, subject="Re: ¿Seguimos?", thread_id=QID,
                                from_handle=SUPERVISOR if kind == "re_sup" else "term_other"))
    if replaced:
        messages.append(dict(id="msg_q2", subject=f"pregunta: ¿Seguimos? (reemplaza a {QID})", body=body,
                             created_at=stamp(999), from_handle=ORCH))
    return messages, replies


def run(messages, replies, excluded):
    alta = dict(from_handle=ORCH)
    registrations = {RUN: ("intent/x/intent.md", None, None, alta)}
    senders = {m["id"]: RUN for m in messages if m["subject"].startswith("pregunta: ")}
    excluded_runs = {RUN: excluded} if excluded else {}
    return estado.questions(messages, replies, registrations, excluded_runs, {}, senders,
                            {ORCH}, "proj", SUPERVISOR)


def expected(events, with_options, replaced, excluded):
    """Oracle written from the spec, not from the code."""
    finals = [re.match(r"definitiva:\s*(.*)", t, re.I | re.S).group(1).strip()
              for k, t in events if k == "def"]
    finals = [f for f in finals if f]
    # Decisión de Fable (concilio-codigo.md): `definitiva:` cierra como `answered` aun tras `anulada:`.
    if finals:
        return "closed", "answered", [finals[-1]]
    dismissed = any(k == "dec" and (t.strip() == "ya resuelta (panel)" or re.match(r"anulada:", t.strip(), re.I))
                    for k, t in events)
    labels = {}
    for kind, text in events:
        if kind in ("def",) or (kind == "dec" and (text.strip() == "ya resuelta (panel)"
                                                   or re.match(r"anulada:", text.strip(), re.I))):
            continue
        label = estado.answer_label(text, ["a) sí", "b) no"] if with_options else [])
        if label is None and kind != "dec":
            continue
        labels.setdefault(label if label is not None else text.strip(), text.strip())
    if replaced or excluded or dismissed:
        return "closed", None, None
    if len(labels) > 1:
        return "conflict", None, list(labels.values())
    if labels:
        return "closed", "answered", list(labels.values())
    return "open", None, None


def where(result):
    opened, conflicts, closed = result
    if any(q["msg_id"] == QID for q in opened):
        return "open", None
    found = [q for q in conflicts if q["msg_id"] == QID]
    if found:
        return "conflict", found[0]
    return ("closed", closed[QID]) if QID in closed else ("missing", None)


class EstadoPropiedadesTest(unittest.TestCase):
    def _assert_matches_spec(self, events, with_options, replaced, excluded, replies_order, label):
        messages, replies = build(events, with_options, replaced)
        # inbox() always returns messages sorted by order(); replies may come in any order.
        ordered_messages = sorted(messages, key=estado.order)
        ordered_replies = replies_order(replies)
        state, row = where(run(ordered_messages, ordered_replies, excluded))
        want_state, want_reason, want_answers = expected(events, with_options, replaced, excluded)
        ctx = f"{label} events={events!r} with_options={with_options} replaced={replaced} excluded={excluded!r}"
        self.assertEqual(state, want_state, f"{ctx} -> got=({state}, {row})")
        if want_state == "closed" and want_reason:
            self.assertEqual(row["reason"], want_reason, f"{ctx} -> row={row}")
            self.assertEqual(sorted(row["answers"]), sorted(want_answers), f"{ctx} -> row={row}")
        if want_state == "conflict":
            self.assertEqual([a["text"] for a in row["answers"]], want_answers, f"{ctx} -> row={row}")

    def test_questions_matches_spec_in_any_order(self):
        rng = random.Random(SEED)
        for idx, (events, with_options, replaced, excluded) in enumerate(EDGE_CASES):
            self._assert_matches_spec(
                events, with_options, replaced, excluded,
                list, f"seed={SEED} edge={idx}",
            )
            self._assert_matches_spec(
                events, with_options, replaced, excluded,
                lambda rs: list(reversed(rs)), f"seed={SEED} edge={idx} (reversed)",
            )

        for iteration in range(ITERATIONS):
            events = [rng.choice(ANSWER_KINDS) for _ in range(rng.randint(0, 6))]
            with_options = rng.choice((False, True))
            replaced = rng.choice((False, True))
            excluded = rng.choice(EXCLUDED_CHOICES)

            def shuffle_replies(rs):
                out = list(rs)
                rng.shuffle(out)
                return out

            self._assert_matches_spec(
                events, with_options, replaced, excluded,
                shuffle_replies, f"seed={SEED} iter={iteration}",
            )

    def test_resumen_preserva_opciones_recomendada_y_contexto(self):
        valid_bodies = [
            "",
            "contexto: intent/x/plan.md",
            "opciones: a) sí · b) no",
            "opciones: a) Esperar (recomendada) · b) Publicar · contexto: intent/prueba/plan.md",
            "opciones: 1) [recomendada] seguir; 2) frenar · contexto: algo",
            "opciones: a (aprobada), b (con cambios: decí cuáles) · contexto: intent/x/plan.md",
            "opciones: a (seguir (Recomendado)), b (esperar)",
            "opciones: a, b, c · nota: urgente · contexto: x",
            "opciones: a) cambiar formato\nb) esperar · contexto: intent/y/plan.md",
            "opciones: sí, mergeo; o no, espero · contexto: texto libre",
            "opciones: a) ver resumen: detalle · b) no · contexto: intent/z/plan.md",
        ]
        summary_edge_cases = [
            "",
            "   ",
            "Una línea simple",
            "Alternativas · opciones: a) Publicar · b) Esperar",
            " · opciones: a) X (recomendado) · b) Y · contexto: otro.md",
            "resumen: anidado · contexto: falso · opciones: 1) uno · 2) dos",
            "texto\ncon\nsaltos\ny · opciones: a) uno",
            "(recomendada) [recomendado] · resumen: otro",
        ]
        tokens = [
            " · ", "\n", " ", "opciones: ", "contexto: ", "resumen: ", "nota: ",
            "a) Publicar", "b) Esperar (recomendada)", "1) seguir [recomendado]",
            "intent/otro/plan.md", "texto", "detalle", ":", "(", ")",
        ]
        rng = random.Random(SEED)
        random_summaries = [
            "".join(rng.choice(tokens) for _ in range(rng.randint(1, 10)))
            for _ in range(250)
        ]

        for body in valid_bodies:
            base = estado.question_fields(body)
            self.assertEqual(base[4], "", f"body={body!r} -> {base!r}")
            for text in (*summary_edge_cases, *random_summaries):
                for separator in (" · ", "\n", "\r\n  "):
                    with_summary = f"{body}{separator}resumen: {text}"
                    got = estado.question_fields(with_summary)
                    self.assertEqual(got[:4], base[:4], f"{with_summary!r} -> {got!r} != {base!r}")
                    self.assertEqual(got[4], text.strip(), f"{with_summary!r} -> {got!r}")

        for text in summary_edge_cases:
            got = estado.question_fields(f"resumen: {text}")
            self.assertEqual(got, ([], "", None, "", text.strip()))
