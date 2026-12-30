#!/usr/bin/env python3
"""Puerta y registro de la revisión de integridad (Codex con Astra High).

Estado: integridad.jsonl, en la carpeta de control del repositorio.
Las reglas están en intent/revision-integridad/decisiones/.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import control  # noqa: E402


def _cargar_script(nombre: str, archivo: str):
    loader = importlib.machinery.SourceFileLoader(nombre, str(SCRIPTS_DIR / archivo))
    modulo = importlib.util.module_from_spec(importlib.util.spec_from_loader(nombre, loader))
    loader.exec_module(modulo)
    return modulo


def _cargar_freno():
    # En el hook freno es __main__: una segunda copia tendría otra clase Denied, que su gate
    # no atraparía.
    main = sys.modules.get("__main__")
    archivo = getattr(main, "__file__", None)
    if archivo and Path(archivo).resolve() == SCRIPTS_DIR / "freno":
        return main
    return _cargar_script("supervisar_freno", "freno")


freno = _cargar_freno()

TOPE_BYTES = 400_000
REGISTRO = "integridad.jsonl"
MAX_REGISTRO = 16 * 1024 * 1024
EXCLUIDOS_PREFIJOS = ("intent/", "docs/", "graphify-out/")

MODOS = {"apagado", "ensayo", "freno"}
RESULTADOS = {"completa", "incompleta", "fallida", "sin_cuota"}
ESTADOS_CRITICO = {"abierto", "arreglado", "aceptado", "refutado"}
PERMISOS = {"aceptar", "saltear"}
CAMPOS_CONSUMO = {"entrada", "cache", "salida", "antes", "despues", "cortada", "otra_sesion"}
CAMPOS_VENTANA = {"5h", "semana"}

CAMPOS = {
    "modo": {"evento", "fecha", "modo", "sueltos", "referencia"},
    "aplazo": {"evento", "fecha", "intent", "lista", "bytes", "por"},
    "revision": {
        "evento", "fecha", "id", "intent", "base", "commit", "lista",
        "requisitos", "pasada", "partes", "resultado", "motivo", "consumo",
    },
    "critico": {
        "evento", "fecha", "id", "revision", "intent", "ruta", "linea",
        "titulo", "estado", "referencia",
    },
    "replica": {"evento", "fecha", "critico", "worker", "evidencia"},
    "permiso": {"evento", "fecha", "que", "huella", "critico", "referencia"},
    "sin_revision": {"evento", "fecha", "lista", "motivo"},
    "ensayo": {"evento", "fecha", "caso", "esperadas", "detectadas", "criticos_falsos", "consumo"},
    "evaluacion": {
        "evento", "fecha", "desde", "cierres", "detectadas", "unicos",
        "falsos", "preguntas", "consumo",
    },
}

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_MSG_RE = re.compile(r"^msg_[\w-]+$")
_REV_RE = re.compile(r"^i_[\w-]+$")
_CRIT_RE = re.compile(r"^k_[\w-]+$")
_CTX_RE = re.compile(r"^ctx_[\w-]+$")


def _causa(error: Exception) -> str:
    if isinstance(error, control.ControlError):
        return f"{error.operation}: {error.code}: {error}"
    if isinstance(error, OSError) and error.strerror:
        return f"{type(error).__name__}: {error.strerror}"
    return type(error).__name__


@contextmanager
def _comprobando(que: str, *, rechazar: bool = False):
    """Asegura GIT_NO_REPLACE_OBJECTS=1 y traduce fallos a freno.Failed."""
    previo = os.environ.get("GIT_NO_REPLACE_OBJECTS")
    os.environ["GIT_NO_REPLACE_OBJECTS"] = "1"
    try:
        yield
    except freno.Failed:
        raise
    except freno.Denied as error:
        if rechazar:
            raise
        raise freno.Failed(f"{que}: {error}", error.code, **error.fields) from error
    except control.ControlError as error:
        raise freno.Failed(f"{que}: {_causa(error)}", error.code) from error
    except (OSError, ValueError, KeyError, TypeError, IndexError, subprocess.SubprocessError) as error:
        raise freno.Failed(f"{que}: {_causa(error)}", type(error).__name__) from error
    finally:
        if previo is None:
            del os.environ["GIT_NO_REPLACE_OBJECTS"]
        else:
            os.environ["GIT_NO_REPLACE_OBJECTS"] = previo


def _carpeta_control() -> Path:
    return control.carpeta_control(control.carpeta(Path.cwd()).parent)


def _texto(valor) -> bool:
    return isinstance(valor, str) and bool(valor)


def _entero(valor, minimo: int = 0) -> bool:
    return type(valor) is int and valor >= minimo


def _numero_o_nulo(valor) -> bool:
    return valor is None or (type(valor) in (int, float) and valor >= 0)


def _oid(valor) -> bool:
    return isinstance(valor, str) and bool(freno.OCTET.fullmatch(valor))


def _oid_o_nulo(valor) -> bool:
    return valor is None or _oid(valor)


def _ruta_valida(valor) -> bool:
    return (_texto(valor) and "\0" not in valor
            and not any(parte in {"", ".", ".."} for parte in valor.split("/")))


def _lista_valida(valor) -> bool:
    if not isinstance(valor, list):
        return False
    for fila in valor:
        if (not isinstance(fila, list) or len(fila) != 3
                or not _ruta_valida(fila[0])
                or not _oid_o_nulo(fila[1])
                or not _oid_o_nulo(fila[2])):
            return False
    return True


def _ventana_valida(valor) -> bool:
    if valor is None:
        return True
    return (isinstance(valor, dict) and set(valor) == CAMPOS_VENTANA
            and all(_numero_o_nulo(valor[k]) for k in CAMPOS_VENTANA))


def _consumo_valido(valor) -> bool:
    if valor is None:
        return True
    return (isinstance(valor, dict) and set(valor) == CAMPOS_CONSUMO
            and all(valor[k] is None or _entero(valor[k]) for k in ("entrada", "cache", "salida"))
            and _ventana_valida(valor["antes"])
            and _ventana_valida(valor["despues"])
            and type(valor["cortada"]) is bool
            and type(valor["otra_sesion"]) is bool)


def _esperadas_validas(valor) -> bool:
    return _entero(valor) or (isinstance(valor, list) and all(_texto(x) for x in valor))


def _evento_valido(fila) -> bool:
    if not isinstance(fila, dict):
        return False
    tipo = fila.get("evento")
    if not isinstance(tipo, str) or tipo not in CAMPOS or set(fila) != CAMPOS[tipo]:
        return False
    if not _texto(fila["fecha"]):
        return False
    if tipo == "modo":
        return (fila["modo"] in MODOS and type(fila["sueltos"]) is bool
                and isinstance(fila["referencia"], str) and bool(_MSG_RE.fullmatch(fila["referencia"])))
    if tipo == "aplazo":
        return (_texto(fila["intent"]) and _lista_valida(fila["lista"])
                and _entero(fila["bytes"]) and _texto(fila["por"]))
    if tipo == "revision":
        return (isinstance(fila["id"], str) and bool(_REV_RE.fullmatch(fila["id"]))
                and (fila["intent"] is None or _texto(fila["intent"]))
                and _oid(fila["base"]) and _oid(fila["commit"])
                and _lista_valida(fila["lista"])
                and isinstance(fila["requisitos"], str) and bool(_HEX64_RE.fullmatch(fila["requisitos"]))
                and _entero(fila["pasada"], 1) and _entero(fila["partes"], 0)
                and fila["resultado"] in RESULTADOS
                and (fila["motivo"] is None or isinstance(fila["motivo"], str))
                and _consumo_valido(fila["consumo"]))
    if tipo == "critico":
        return (isinstance(fila["id"], str) and bool(_CRIT_RE.fullmatch(fila["id"]))
                and isinstance(fila["revision"], str) and bool(_REV_RE.fullmatch(fila["revision"]))
                and (fila["intent"] is None or _texto(fila["intent"]))
                and _ruta_valida(fila["ruta"])
                and (fila["linea"] is None or _entero(fila["linea"]))
                and _texto(fila["titulo"])
                and fila["estado"] in ESTADOS_CRITICO
                and (fila["referencia"] is None or isinstance(fila["referencia"], str)))
    if tipo == "replica":
        return (isinstance(fila["critico"], str) and bool(_CRIT_RE.fullmatch(fila["critico"]))
                and isinstance(fila["worker"], str) and bool(_CTX_RE.fullmatch(fila["worker"]))
                and _texto(fila["evidencia"]))
    if tipo == "permiso":
        return (fila["que"] in PERMISOS
                and isinstance(fila["huella"], str) and bool(_HEX64_RE.fullmatch(fila["huella"]))
                and (fila["critico"] is None
                     or (isinstance(fila["critico"], str) and bool(_CRIT_RE.fullmatch(fila["critico"]))))
                and _texto(fila["referencia"]))
    if tipo == "sin_revision":
        return _lista_valida(fila["lista"]) and _texto(fila["motivo"])
    if tipo == "ensayo":
        return (_texto(fila["caso"]) and _esperadas_validas(fila["esperadas"])
                and _esperadas_validas(fila["detectadas"])
                and _esperadas_validas(fila["criticos_falsos"])
                and _consumo_valido(fila["consumo"]))
    if tipo == "evaluacion":
        return (_texto(fila["desde"])
                and all(_entero(fila[k]) for k in ("cierres", "detectadas", "unicos", "falsos", "preguntas"))
                and _consumo_valido(fila["consumo"]))
    return False


def _lista_canonica(lista: list) -> list[list]:
    return sorted([list(fila) for fila in lista], key=lambda f: (f[0], f[1] or "", f[2] or ""))


def huella(lista: list) -> str:
    """SHA-256 de la lista canónica de cambios."""
    return freno.digest(freno.canonical(_lista_canonica(lista)).encode("utf-8"))


def leer() -> list[dict]:
    """Devuelve los eventos de integridad.jsonl en orden; una línea inválida lanza freno.Failed."""
    crudo, error = control._leer_archivo_regular(_carpeta_control() / REGISTRO, MAX_REGISTRO)
    if error == "missing":
        return []
    if error is not None:
        raise freno.Failed(f"registro ilegible: no se pudo leer {REGISTRO}", "registro_ilegible", detalle=error)
    eventos: list[dict] = []
    for numero, linea in enumerate(crudo.split(b"\n"), 1):
        if not linea:
            continue
        try:
            fila = json.loads(linea.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            fila = None
        if not _evento_valido(fila):
            raise freno.Failed(f"registro ilegible: línea {numero} de {REGISTRO}", "registro_ilegible")
        eventos.append(fila)
    return eventos


def anotar(evento: dict) -> None:
    """Agrega fecha, valida el evento contra la decisión 2 y lo escribe en integridad.jsonl."""
    if not isinstance(evento, dict):
        raise ValueError("el evento debe ser un diccionario")
    fila = dict(evento)
    if "fecha" not in fila:
        fila["fecha"] = datetime.now(timezone.utc).isoformat()
    if not _evento_valido(fila):
        raise ValueError(f"evento inválido para {REGISTRO}: {fila.get('evento')!r}")
    control.agregar(_carpeta_control(), REGISTRO, fila, escapar=True)


def _fuera_de_alcance(ruta: str) -> bool:
    return ruta.startswith(EXCLUIDOS_PREFIJOS)


def _alcance_con_arboles(viejo: dict, actual: dict) -> dict:
    cambiadas = {
        ruta: [viejo.get(ruta), actual.get(ruta)]
        for ruta in sorted(viejo.keys() | actual.keys())
        if viejo.get(ruta) != actual.get(ruta)
    }
    candidatas: set[str] = set()
    for ruta in cambiadas:
        partes = ruta.split("/")
        if len(partes) > 2 and partes[0] == "intent" and partes[1] != "archivo":
            candidatas.add(f"intent/{partes[1]}")
    intents_activos = sorted(
        carpeta for carpeta in candidatas
        if freno.accepted(viejo.get(f"{carpeta}/intent.md"))
        or freno.accepted(actual.get(f"{carpeta}/intent.md"))
    )
    if intents_activos:
        elegidas = {ruta for ruta in cambiadas if not _fuera_de_alcance(ruta)}
    else:
        protegidas = freno.protected_paths(cambiadas, viejo, actual)
        elegidas = {ruta for ruta in protegidas if not _fuera_de_alcance(ruta)}
    lista: list[list] = []
    for ruta in sorted(elegidas):
        antes, despues = cambiadas[ruta]
        oid_antes = antes[1] if antes is not None else None
        oid_despues = despues[1] if despues is not None else None
        if oid_antes == oid_despues:
            continue
        lista.append([ruta, oid_antes, oid_despues])
    return {"lista": lista, "suelto": not intents_activos, "intents": intents_activos}


def alcance(anterior: str, nuevo: str) -> dict:
    """Calcula la lista ordenada en alcance, si es suelto y los intents activos tocados."""
    with _comprobando("No se pudo calcular el alcance de integridad"):
        viejo, actual = freno.tree(anterior), freno.tree(nuevo)
        return _alcance_con_arboles(viejo, actual)


def _aplazos_pendientes(intent: str, eventos: list[dict]) -> list[list]:
    """Filas aplazadas y aún no cubiertas por una revisión completa posterior de ese intent."""
    pendientes: list[list] = []
    for ev in eventos:
        tipo = ev.get("evento")
        if tipo == "aplazo" and ev["intent"] == intent:
            pendientes.extend([list(fila) for fila in ev["lista"]])
        elif tipo == "revision" and ev["resultado"] == "completa" and ev["intent"] == intent:
            cubiertas = {fila[0] for fila in ev["lista"]}
            pendientes = [fila for fila in pendientes if fila[0] not in cubiertas]
    return pendientes


def _fusionar_listas(pendientes: list[list], entrante: list[list]) -> list[list]:
    """Fusión por ruta: anterior del aplazo más viejo y nuevo de lo entrante (o último aplazo)."""
    anteriores: dict[str, str | None] = {}
    nuevos: dict[str, str | None] = {}
    for ruta, ant, nue in pendientes:
        if ruta not in anteriores:
            anteriores[ruta] = ant
        nuevos[ruta] = nue
    for ruta, ant, nue in entrante:
        if ruta not in anteriores:
            anteriores[ruta] = ant
        nuevos[ruta] = nue
    resultado: list[list] = []
    for ruta in sorted(anteriores):
        ant, nue = anteriores[ruta], nuevos[ruta]
        if ant == nue:
            continue
        resultado.append([ruta, ant, nue])
    return resultado


def a_revisar(anterior: str, nuevo: str, intent: str | None = None,
              eventos: list[dict] | None = None) -> list[list]:
    """Alcance fusionado con lo aplazado y pendiente del intent correspondiente."""
    with _comprobando("No se pudo calcular la lista a revisar"):
        viejo, actual = freno.tree(anterior), freno.tree(nuevo)
        alc = _alcance_con_arboles(viejo, actual)
        if intent is None:
            if len(alc["intents"]) == 1:
                intent = alc["intents"][0]
            else:
                return _lista_canonica(alc["lista"])
        ev_lista = leer() if eventos is None else eventos
        pendientes = _aplazos_pendientes(intent, ev_lista)
        if not pendientes:
            return _lista_canonica(alc["lista"])
        return _fusionar_listas(pendientes, alc["lista"])


def requisitos(commit: str, intents) -> str:
    """Huella de los blobs de intent.md, spec.md, plan*.md y decisiones/** de los intents."""
    with _comprobando("No se pudo calcular la huella de requisitos"):
        arbol = freno.tree(commit)
        carpetas = sorted({carpeta.rstrip("/") for carpeta in intents if carpeta})
        filas: list[list[str]] = []
        for ruta, entrada in arbol.items():
            posix = PurePosixPath(ruta)
            padre = posix.parent.as_posix()
            for carpeta in carpetas:
                if (ruta in (f"{carpeta}/intent.md", f"{carpeta}/spec.md")
                        or (padre == carpeta and posix.match("plan*.md"))
                        or ruta.startswith(f"{carpeta}/decisiones/")):
                    filas.append([ruta, entrada[1]])
                    break
        filas.sort(key=lambda item: item[0])
        return freno.digest(freno.canonical(filas).encode("utf-8"))


def _leer_blob(oid: str) -> bytes:
    resultado = freno.git_result("cat-file", "blob", oid)
    if resultado.returncode:
        raise freno.Failed(f"No se pudo leer el blob {oid}", "git_cat-file",
                           resultado.returncode, freno.safe_output(resultado.stderr))
    return resultado.stdout


def _normalizar_cabecera_diff(salida: bytes, ruta: str, anterior: str | None, nuevo: str | None) -> bytes:
    etiqueta_a = b"/dev/null" if anterior is None else b"a/" + ruta.encode("utf-8", "surrogateescape")
    etiqueta_b = b"/dev/null" if nuevo is None else b"b/" + ruta.encode("utf-8", "surrogateescape")
    ruta_b = ruta.encode("utf-8", "surrogateescape")
    lineas = salida.splitlines(keepends=True)
    resultado: list[bytes] = []
    en_cabecera = True
    for linea in lineas:
        if en_cabecera:
            if linea.startswith(b"diff --git "):
                resultado.append(b"diff --git a/" + ruta_b + b" b/" + ruta_b + b"\n")
                continue
            if linea.startswith(b"--- "):
                resultado.append(b"--- " + etiqueta_a + b"\n")
                continue
            if linea.startswith(b"+++ "):
                resultado.append(b"+++ " + etiqueta_b + b"\n")
                en_cabecera = False
                continue
            if linea.startswith(b"Binary files ") and linea.rstrip(b"\r\n").endswith(b" differ"):
                resultado.append(b"Binary files " + etiqueta_a + b" and " + etiqueta_b + b" differ\n")
                en_cabecera = False
                continue
        resultado.append(linea)
    return b"".join(resultado)


def diff(fila) -> bytes:
    """Diff unificado entre los dos blobs de [ruta, anterior, nuevo], sin driver externo."""
    ruta, anterior, nuevo = fila
    if anterior == nuevo:
        return b""
    with _comprobando("No se pudo calcular el diff"):
        with tempfile.TemporaryDirectory(prefix="integridad-diff-") as temp:
            carpeta = Path(temp)
            if anterior is None:
                origen = "/dev/null"
            else:
                archivo_a = carpeta / "a"
                archivo_a.write_bytes(_leer_blob(anterior))
                origen = str(archivo_a)
            if nuevo is None:
                destino = "/dev/null"
            else:
                archivo_b = carpeta / "b"
                archivo_b.write_bytes(_leer_blob(nuevo))
                destino = str(archivo_b)
            comando = [
                freno.real("git"), "-c", "core.quotepath=false",
                "diff", "--no-index", "--no-ext-diff", "--no-textconv",
                "--no-color", "-U3", "--", origen, destino,
            ]
            proc = subprocess.run(
                comando, stdin=subprocess.DEVNULL, capture_output=True, timeout=60,
                env=dict(os.environ, GIT_NO_REPLACE_OBJECTS="1"),
            )
            if proc.returncode not in (0, 1):
                raise freno.Failed("No se pudo comprobar Git: diff", "git_diff",
                                   proc.returncode, freno.safe_output(proc.stderr))
            return _normalizar_cabecera_diff(proc.stdout, ruta, anterior, nuevo)


def tamano(lista: list) -> int:
    """Suma de len(diff(fila)), contando una sola vez cada contenido nuevo repetido."""
    vistos: set[str] = set()
    total = 0
    for fila in lista:
        nuevo = fila[2]
        if nuevo is not None:
            if nuevo in vistos:
                continue
            vistos.add(nuevo)
        total += len(diff(fila))
    return total


def criticos(eventos: list[dict]) -> dict[str, dict]:
    """Devuelve el último evento critico de cada id."""
    resultado: dict[str, dict] = {}
    for ev in eventos:
        if ev.get("evento") == "critico":
            resultado[ev["id"]] = ev
    return resultado
