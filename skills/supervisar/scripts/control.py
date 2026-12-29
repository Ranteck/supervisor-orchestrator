"""Primitivas de estado compartido y lectura segura de respuestas de Denis.

Formato del campo `tanda:` en el cuerpo de una `pregunta:`:
- `tanda: <slug>@<huella12> <k>/<n>` (separado por ` · ` como el resto de campos, antes de `resumen:`).
- `<slug>` identifica la feature; `<huella12>` son los primeros 12 dígitos hexadecimales del SHA-256
  del `intent.md` al abrir la tanda y no cambia después; `1 <= k <= n` numera cada pregunta.
- Una repregunta con `reemplaza a <msg_id>` conserva su `<k>` y reemplaza a la anterior sin duplicar.
- La tanda está completa cuando los `n` números están presentes sin duplicados y contestados, con un
  mismo `n` y sin campos `tanda:` inválidos.

Contratos públicos:
- `carpeta(proyecto) -> Path`: devuelve `<git-common-dir>/supervisar/` resolviendo el repositorio git
  de `proyecto` (compartido entre worktrees y perfiles). Lanza `ControlError` si no es un repo git.
- `agregar(carpeta, archivo, evento, *, escapar=False) -> None`: agrega una línea JSON compacta al archivo relativo
  `archivo` dentro de `carpeta`, creando el directorio si falta y serializando escrituras bajo
  `fcntl.flock(LOCK_EX)` con escritura completa y `os.fsync`. Si falla, trunca al tamaño previo; si
  el archivo no termina en salto de línea, agrega uno antes. Lanza `ControlError` si el evento,
  el nombre o el destino no son válidos. Con `escapar=True` escribe solo ASCII, así entra una ruta que
  no es UTF-8.
- `control_base() -> Path` y `carpeta_control(common) -> Path`: carpeta de control fuera del repo y
  la de un `<git-common-dir>`, según `estado`.
- `respuesta_de_denis(proyecto, msg_id, *, mail=None, estricta=False) -> str | None`: lee el buzón del
  supervisor usando el lector de `estado` y `respuestas.jsonl`. Devuelve la respuesta normalizada
  con `estado.answer_label` (la etiqueta, como `"a"`; el texto tal cual si la pregunta no tiene
  opciones) solo si el `reply` vigente
  figura en `respuestas.jsonl` con canal `panel`, `bot` o `supervisor`. Con `estricta=True` exige
  la etiqueta sola (`a`, `a)`, `a.`), la etiqueta con el texto exacto de su opción (con o sin su
  marca «(recomendada)») o ese texto exacto solo; cualquier respuesta posterior de Denis que no elija
  la misma opción de forma estricta invalida la autorización. Una `definitiva:` resuelve conflictos
  como en `estado`. Ante cualquier duda (pregunta inexistente o de otro proyecto, conflicto sin
  resolver, `reglas`, solo una `decisión:` sin `definitiva:`, `reemplaza a`, `anulada:` o
  `ya resuelta (panel)` aunque haya `definitiva:`, archivo faltante o registro a medias) devuelve
  `None`.
- `respuesta_de_denis_con_fecha(proyecto, msg_id, *, mail=None, estricta=False) -> tuple[str, str] | None`:
  igual que `respuesta_de_denis`, pero devuelve `(etiqueta, created_at)` del mensaje ganador.
"""

import fcntl
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import re
import stat
import subprocess

SCRIPTS_DIR = Path(__file__).resolve().parent
CANALES_DENIS = frozenset({"panel", "bot", "supervisor"})
_MAX_BYTES_RUN = 256
_MAX_BYTES_REGISTRO = 16 * 1024 * 1024
_RUN_RE = re.compile(r"run_[\w-]+")
_DEFINITIVA_RE = re.compile(r"definitiva:\s*(.*)", re.IGNORECASE | re.DOTALL)
_ANULADA_RE = re.compile(r"anulada:", re.IGNORECASE)
_RECOMENDADA_RE = re.compile(r"\(recomendad[oa]\)|\[recomendad[oa]\]", re.IGNORECASE)
_STRICT_LABEL_RE = re.compile(r"^([a-z0-9]+)[.)]?$", re.IGNORECASE)


class ControlError(Exception):
    """Error controlado en operaciones de estado compartido."""

    def __init__(self, operation: str, code: str, message: str):
        super().__init__(message)
        self.operation = operation
        self.code = code


def _cargar_estado():
    """Importa estado, que no tiene extensión .py, sin ejecutar su CLI."""
    estado_path = SCRIPTS_DIR / "estado"
    loader = importlib.machinery.SourceFileLoader("supervisar_estado", str(estado_path))
    spec = importlib.util.spec_from_loader("supervisar_estado", loader)
    modulo = importlib.util.module_from_spec(spec)
    loader.exec_module(modulo)
    return modulo


def _git_common_dir(proyecto: Path) -> Path:
    if not proyecto.is_dir():
        raise ControlError("validar proyecto", "invalid_project", "la carpeta del proyecto no existe")
    try:
        proc = subprocess.run(
            ["git", "-C", str(proyecto), "rev-parse", "--path-format=absolute", "--git-common-dir"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise ControlError("git rev-parse", type(error).__name__, "no se pudo consultar git") from error
    out = proc.stdout.strip()
    if proc.returncode != 0 or not out:
        raise ControlError("git rev-parse", "not_a_git_repo", "la carpeta no pertenece a un repositorio git")
    return Path(out)


def carpeta(proyecto: str | os.PathLike) -> Path:
    """Devuelve `<git-common-dir>/supervisar/` para `proyecto`."""
    return _git_common_dir(Path(proyecto)) / "supervisar"


def control_base() -> Path:
    return _cargar_estado().control_base()


def carpeta_control(common: Path) -> Path:
    return _cargar_estado().control_dir(common)


def agregar(carpeta_dir: str | os.PathLike, archivo: str | os.PathLike, evento: dict, *,
            escapar: bool = False) -> None:
    """Agrega `evento` como línea JSON en `<carpeta_dir>/<archivo>` bajo `fcntl.flock`."""
    if not isinstance(evento, dict):
        raise ControlError("validar evento", "invalid_event", "el evento debe ser un diccionario")
    if isinstance(archivo, str) and (not archivo or "\x00" in archivo):
        raise ControlError("validar archivo", "invalid_file", "nombre de archivo inválido")
    rel = Path(archivo)
    if rel.is_absolute() or not rel.parts or ".." in rel.parts or rel.name in ("", "."):
        raise ControlError("validar archivo", "invalid_file", "nombre de archivo inválido")
    base = Path(carpeta_dir)
    if not str(base).strip():
        raise ControlError("validar carpeta", "invalid_dir", "carpeta inválida")

    datos = (json.dumps(evento, ensure_ascii=escapar, separators=(",", ":")) + "\n").encode("utf-8")
    base.mkdir(parents=True, exist_ok=True)
    objetivo = base / rel
    objetivo.parent.mkdir(parents=True, exist_ok=True)

    fd = os.open(objetivo, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o644)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ControlError("validar archivo", "not_regular_file", "el destino no es un archivo regular")
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            tamano_original = os.fstat(fd).st_size
            payload = datos
            if tamano_original > 0 and os.pread(fd, 1, tamano_original - 1) != b"\n":
                payload = b"\n" + datos
            try:
                view = memoryview(payload)
                while view:
                    written = os.write(fd, view)
                    if written <= 0:
                        raise OSError(f"escritura interrumpida en {objetivo.name}")
                    view = view[written:]
                os.fsync(fd)
            except BaseException:
                # Si falla escritura o fsync, volver al tamaño previo para no dejar media línea.
                try:
                    os.ftruncate(fd, tamano_original)
                except OSError:
                    pass
                raise
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _leer_archivo_regular(objetivo: Path, max_bytes: int) -> tuple[bytes | None, str | None]:
    try:
        with open(objetivo, "rb", opener=lambda name, flags: os.open(name, flags | os.O_NONBLOCK)) as fuente:
            if not stat.S_ISREG(os.fstat(fuente.fileno()).st_mode):
                return None, "not_regular_file"
            crudo = fuente.read(max_bytes + 1)
    except FileNotFoundError:
        return None, "missing"
    except OSError as error:
        return None, type(error).__name__
    if len(crudo) > max_bytes:
        return None, "too_large"
    return crudo, None


def _leer_registro_canales(registro_path: Path) -> tuple[dict[str, str | None], bool]:
    """Lee respuestas.jsonl; devuelve (mapa reply_id -> canal|None si ambiguo, ok)."""
    crudo, err = _leer_archivo_regular(registro_path, _MAX_BYTES_REGISTRO)
    if err == "missing":
        return {}, True
    if err is not None:
        return {}, False
    canales: dict[str, str | None] = {}
    for linea_bytes in crudo.splitlines():
        if not linea_bytes.strip():
            continue
        try:
            dato = json.loads(linea_bytes.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            # Una línea truncada deja ese reply_id sin entrada válida -> fail-closed.
            continue
        if not isinstance(dato, dict):
            continue
        reply_id = dato.get("reply_id")
        canal = dato.get("canal")
        if not isinstance(reply_id, str) or not reply_id.strip() or not isinstance(canal, str):
            continue
        rid = reply_id.strip()
        if rid in canales and canales[rid] != canal:
            canales[rid] = None
        else:
            canales[rid] = canal
    return canales, True


def _etiqueta_estricta(answer: str, options: list[str]) -> str | None:
    """Devuelve la etiqueta solo si `answer` coincide de forma exacta con una opción."""
    texto = answer.strip()
    if not texto or not options:
        return None
    sin_rec = _RECOMENDADA_RE.sub("", texto).strip()
    if not sin_rec:
        return None

    etiquetas_validas: set[str] = set()
    valores_por_etiqueta: dict[str, str] = {}
    etiquetas_por_valor: dict[str, list[str]] = {}
    for option in options:
        label, _, value = option.partition(")")
        norm_label = label.strip().casefold()
        norm_value = value.strip()
        etiquetas_validas.add(norm_label)
        valores_por_etiqueta[norm_label] = norm_value
        etiquetas_por_valor.setdefault(norm_value, []).append(norm_label)

    # Etiqueta sola: "a", "a)", "a." (con o sin marca de recomendada).
    m_label = _STRICT_LABEL_RE.fullmatch(sin_rec)
    if m_label:
        cand = m_label.group(1).casefold()
        if cand in etiquetas_validas:
            return cand

    # Etiqueta con el texto exacto de su opción (con o sin marca de recomendada).
    if ")" in sin_rec:
        pref, _, resto = sin_rec.partition(")")
        cand_label = pref.strip().casefold()
        if cand_label in etiquetas_validas:
            return cand_label if resto.strip() == valores_por_etiqueta[cand_label] else None

    # Texto exacto de una única opción (con o sin marca de recomendada).
    coincidencias = etiquetas_por_valor.get(sin_rec, [])
    return coincidencias[0] if len(coincidencias) == 1 else None


def respuesta_de_denis_con_fecha(
    proyecto: str | os.PathLike,
    msg_id: str,
    *,
    mail: list[dict] | None = None,
    estricta: bool = False,
) -> tuple[str, str] | None:
    """Devuelve `(etiqueta, created_at)` de la respuesta vigente de Denis a `msg_id`, o `None`."""
    if not isinstance(msg_id, str) or not msg_id.strip() or msg_id.strip() != msg_id:
        return None

    try:
        sup_dir = carpeta(proyecto)
    except ControlError:
        return None
    common_dir = sup_dir.parent.resolve()

    run_bytes, run_err = _leer_archivo_regular(sup_dir / "run", _MAX_BYTES_RUN)
    if run_err is not None:
        return None
    try:
        supervisor = run_bytes.decode("utf-8").strip()
    except UnicodeDecodeError:
        return None
    if not _RUN_RE.fullmatch(supervisor):
        return None

    reg_canales, reg_ok = _leer_registro_canales(sup_dir / "respuestas.jsonl")
    if not reg_ok:
        return None

    estado = _cargar_estado()
    if mail is None:
        try:
            mail = estado.inbox()
        except (estado.ReadError, OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
            return None

    messages = [msg for msg in mail if msg["to_handle"] == f"run:{supervisor}"]
    q_msg = next(
        (msg for msg in messages if msg["id"] == msg_id and msg["subject"].startswith("pregunta: ")),
        None,
    )
    if q_msg is None:
        return None

    registrations, _, _, senders, _, _, _, _ = estado.identify(messages)
    run_id = senders.get(msg_id)
    if run_id and run_id in registrations:
        reg_path = registrations[run_id][1]
        if reg_path.is_dir():
            try:
                if _git_common_dir(reg_path).resolve() != common_dir:
                    return None
            except ControlError:
                return None

    # Una pregunta reemplazada no vale aunque tenga una `definitiva:`.
    if msg_id.casefold() in estado._replaced_ids(messages):
        return None

    answer_events = []
    for msg in messages:
        if msg["subject"].startswith("decisión: "):
            target = msg["subject"].removeprefix("decisión: ")
            if target != msg_id:
                continue
            body = msg["body"].strip()
            if body == "ya resuelta (panel)" or _ANULADA_RE.match(body):
                return None
            answer_events.append((msg, True))

    for reply in mail:
        if reply.get("thread_id") == msg_id and reply["subject"].startswith("Re:"):
            answer_events.append((reply, False))

    options, _, _, _, _ = estado.question_fields(q_msg["body"])
    answers_by_label = {}
    final_answer = None
    final_msg = None
    invalida_estricta = False
    final_invalida_despues = False

    for answer, is_decision in sorted(answer_events, key=lambda item: estado.order(item[0])):
        body = answer["body"].strip()
        if not is_decision:
            final_match = _DEFINITIVA_RE.match(body)
            if final_match:
                candidate = final_match.group(1).strip()
                if candidate:
                    final_answer = candidate
                    final_msg = answer
                    final_invalida_despues = False
                    continue
                if estricta:
                    invalida_estricta = True
                    if final_msg is not None:
                        final_invalida_despues = True
                continue
        if estricta:
            label = _etiqueta_estricta(body, options)
            if not is_decision:
                if final_msg is not None:
                    final_label = _etiqueta_estricta(final_answer, options)
                    if label is None or label != final_label:
                        final_invalida_despues = True
                if label is None:
                    invalida_estricta = True
                    continue
                answers_by_label.setdefault(label, (body, answer, is_decision))
            else:
                key = label if label is not None else body
                answers_by_label.setdefault(key, (body, answer, is_decision))
        else:
            label = estado.answer_label(body, options)
            if label is not None or is_decision:
                key = label if label is not None else body
                answers_by_label.setdefault(key, (body, answer, is_decision))

    if final_msg is not None:
        if estricta and final_invalida_despues:
            return None
        if reg_canales.get(final_msg["id"]) not in CANALES_DENIS:
            return None
        normalized = _etiqueta_estricta(final_answer, options) if estricta else estado.answer_label(final_answer, options)
        return (normalized, str(final_msg.get("created_at") or "")) if normalized else None

    if estricta and invalida_estricta:
        return None
    if len(answers_by_label) != 1:
        return None
    _, (body, resp_msg, is_decision) = next(iter(answers_by_label.items()))
    if is_decision or not body:
        return None
    if reg_canales.get(resp_msg["id"]) not in CANALES_DENIS:
        return None
    normalized = _etiqueta_estricta(body, options) if estricta else estado.answer_label(body, options)
    return (normalized, str(resp_msg.get("created_at") or "")) if normalized else None


def respuesta_de_denis(
    proyecto: str | os.PathLike,
    msg_id: str,
    *,
    mail: list[dict] | None = None,
    estricta: bool = False,
) -> str | None:
    """Devuelve la respuesta normalizada y vigente de Denis a `msg_id`, o `None` ante cualquier duda."""
    detalle = respuesta_de_denis_con_fecha(proyecto, msg_id, mail=mail, estricta=estricta)
    return detalle[0] if detalle is not None else None
