#!/usr/bin/env python3
"""Puerta y registro de la revisión de integridad (Codex con Astra High).

Estado: integridad.jsonl, en la carpeta de control del repositorio.
Las reglas están en intent/archivo/revision-integridad/decisiones/.
"""
from datetime import datetime, timezone
from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import subprocess
import sys
import tempfile
from types import SimpleNamespace

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import control  # noqa: E402
import pruebas  # noqa: E402

freno = pruebas.freno
_causa = pruebas._causa
_comprobando = pruebas._comprobando

TOPE_BYTES = 240_000
REGISTRO = "integridad.jsonl"
MAX_REGISTRO = 16 * 1024 * 1024
MAX_RESPUESTA = 16384
MAX_NOMBRADAS = 20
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

MOTIVOS_TEXTO = {
    "sin_revision": "sin revisión",
    "cambio_contenido": "cambió después de la revisión",
    "salio_de_lista": "estaba en la lista revisada y ya no entra",
    "requisitos_cambiaron": "cambiaron los requisitos después de la revisión",
    "critico_abierto": "crítico abierto",
    "aplazo_pendiente": "aplazo pendiente",
}


def _evento(nivel: str, operacion: str, codigo: str, **campos) -> None:
    print(freno.canonical({"event": "integridad", "level": nivel, "operation": operacion, "code": codigo,
                           "pid": os.getpid(), "ts": datetime.now(timezone.utc).isoformat(), **campos}),
          file=sys.stderr)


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
        raise freno.Failed(f"registro ilegible: no se pudo leer {REGISTRO} ({_carpeta_control() / REGISTRO})",
                           "registro_ilegible", detalle=error)
    eventos: list[dict] = []
    for numero, linea in enumerate(crudo.split(b"\n"), 1):
        if not linea:
            continue
        try:
            fila = json.loads(linea.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            fila = None
        if not _evento_valido(fila):
            raise freno.Failed(f"registro ilegible: línea {numero} de {REGISTRO} ({_carpeta_control() / REGISTRO})",
                               "registro_ilegible")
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


def _cierres_sin_alta(viejo: dict, actual: dict) -> set[str]:
    """Carpetas de los intents creados y archivados en el mismo avance: nunca estuvieron activos en la principal."""
    cierres = set()
    for ruta, entrada in actual.items():
        partes = ruta.split("/")
        if (len(partes) != 4 or partes[:2] != ["intent", "archivo"] or partes[3] != "intent.md" or ruta in viejo
                or freno.accepted(viejo.get(f"intent/{partes[2]}/intent.md")) or not freno.accepted(entrada)):
            continue
        # El mismo archivo movido dentro de archivo/ es una migración.
        if any(otra.startswith("intent/archivo/") and anterior == entrada and otra not in actual
               for otra, anterior in viejo.items()):
            continue
        cierres.add(f"intent/{partes[2]}")
    return cierres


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
        {carpeta for carpeta in candidatas
         if freno.accepted(viejo.get(f"{carpeta}/intent.md"))
         or freno.accepted(actual.get(f"{carpeta}/intent.md"))}
        | _cierres_sin_alta(viejo, actual)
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


def _sin_ida_y_vuelta(filas: list[list]) -> list[list]:
    """Sin las rutas cuyos aplazos vuelven al contenido de partida: ninguna revisión las traería."""
    primero, ultimo = {}, {}
    for ruta, anterior, nuevo in filas:
        primero.setdefault(ruta, anterior)
        ultimo[ruta] = nuevo
    return [fila for fila in filas if primero[fila[0]] != ultimo[fila[0]]]


def _vueltas_atras(filas: list[list], commit: str | None) -> set[str]:
    """Rutas aplazadas que en `commit` tienen otra vez su primer contenido; ninguna si el commit no está."""
    if not filas or not commit or not freno.exists(commit + "^{tree}"):
        return set()
    arbol = freno.tree(commit)
    primero: dict[str, str | None] = {}
    for ruta, anterior, _ in filas:
        primero.setdefault(ruta, anterior)
    return {ruta for ruta, anterior in primero.items() if arbol.get(ruta, (None, None))[1] == anterior}


def _aplazos_pendientes(intent: str, eventos: list[dict], *, todas: bool = False) -> list[list]:
    """Filas aplazadas y aún no cubiertas por una revisión completa o saltear posterior de ese intent.

    Con `todas` suma, de cada ruta que va y vuelve, solo su última fila: la vuelta que se aplazó puede entrar.
    """
    pendientes: list[list] = []
    for ev in eventos:
        tipo = ev.get("evento")
        if tipo == "aplazo" and ev["intent"] == intent:
            pendientes.extend([list(fila) for fila in ev["lista"]])
        elif tipo == "revision" and ev["resultado"] == "completa" and ev["intent"] == intent:
            cubiertas = {fila[0] for fila in ev["lista"]}
            pendientes = [fila for fila in pendientes if fila[0] not in cubiertas]
            # Borrada o revertida: sale de la lista fusionada y esta revisión no la pudo traer.
            vueltas = _vueltas_atras(pendientes, ev.get("commit"))
            pendientes = [fila for fila in pendientes if fila[0] not in vueltas]
        elif (tipo == "permiso" and ev["que"] == "saltear" and pendientes
              and ev["huella"] == huella(_sin_ida_y_vuelta(pendientes))):
            pendientes = []
    netas = _sin_ida_y_vuelta(pendientes)
    if not todas:
        return netas
    rutas_netas = {fila[0] for fila in netas}
    ultima = {fila[0]: fila for fila in pendientes}
    return [fila for fila in pendientes if fila[0] in rutas_netas or fila is ultima[fila[0]]]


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


def _archivado(carpeta: str, viejo: dict, actual: dict) -> bool:
    # No usamos freno.archived: exige intent.md idéntico y dejaría pasar ediciones o borrados.
    intent_md = f"{carpeta}/intent.md"
    return ((freno.accepted(viejo.get(intent_md)) and intent_md not in actual)
            or carpeta in _cierres_sin_alta(viejo, actual))


def _es_requisito(ruta: str, carpeta: str) -> bool:
    posix = PurePosixPath(ruta)
    padre = posix.parent.as_posix()
    return (ruta in (f"{carpeta}/intent.md", f"{carpeta}/spec.md")
            or (padre == carpeta and posix.match("plan*.md"))
            or ruta.startswith(f"{carpeta}/decisiones/"))


def requisitos(commit: str, intents) -> str:
    """Huella de los blobs de intent.md, spec.md, plan*.md y decisiones/** de los intents."""
    with _comprobando("No se pudo calcular la huella de requisitos"):
        arbol = freno.tree(commit)
        carpetas = sorted({carpeta.rstrip("/") for carpeta in intents if carpeta})
        origenes: dict[str, str] = {}
        for carpeta in carpetas:
            origen = carpeta
            if f"{carpeta}/intent.md" not in arbol:
                partes = carpeta.split("/")
                if len(partes) == 2 and partes[0] == "intent" and partes[1] != "archivo":
                    alterna = f"intent/archivo/{partes[1]}"
                    if any(ruta.startswith(f"{alterna}/") for ruta in arbol):
                        origen = alterna
            origenes[carpeta] = origen
        filas: list[list[str]] = []
        for ruta, entrada in arbol.items():
            for carpeta, origen in origenes.items():
                if _es_requisito(ruta, origen):
                    normalizada = f"{carpeta}{ruta[len(origen):]}" if origen != carpeta else ruta
                    filas.append([normalizada, entrada[1]])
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


def repetidas(lista: list) -> dict[str, str]:
    """{ruta que no hace falta leer: ruta que ya la cubre}. La usan `tamano`, `partir` y el pedido.

    Se omite el mismo par (anterior, nuevo) ya leído, y un archivo nuevo cuyo contenido ya se leyó.
    """
    pares: dict[tuple, str] = {}
    contenidos: dict[str, str] = {}
    omitidas: dict[str, str] = {}
    # Las altas al final: solo así el resultado no depende del orden de las rutas.
    for ruta, anterior, nuevo in sorted(lista, key=lambda f: (f[1] is None, f[0])):
        cubre = pares.get((anterior, nuevo))
        if cubre is None and anterior is None:
            cubre = contenidos.get(nuevo)
        if cubre is not None:
            omitidas[ruta] = cubre
            continue
        pares[(anterior, nuevo)] = ruta
        if nuevo is not None:
            contenidos.setdefault(nuevo, ruta)
    return omitidas


def tamano(lista: list) -> int:
    """Suma de len(diff(fila)) de las filas que se leen."""
    omitidas = repetidas(lista)
    return sum(len(diff(fila)) for fila in lista if fila[0] not in omitidas)


def criticos(eventos: list[dict]) -> dict[str, dict]:
    """Devuelve el último evento critico de cada id."""
    resultado: dict[str, dict] = {}
    for ev in eventos:
        if ev.get("evento") == "critico":
            resultado[ev["id"]] = ev
    return resultado


def critico_del_cambio(critico: dict, rutas: set[str], eventos: list[dict]) -> bool:
    """Un crítico sin intent es de un cambio si entra su ruta o alguna de las que miró su revisión."""
    return critico["ruta"] in rutas or any(
        ev["evento"] == "revision" and ev["id"] == critico["revision"]
        and any(fila[0] in rutas for fila in ev["lista"])
        for ev in eventos)


def _commits_de_revision(eventos: list[dict]) -> dict[str, str]:
    return {ev["id"]: ev["commit"] for ev in eventos if ev["evento"] == "revision"}


def desciende(commit: str | None, origen: str | None) -> bool | None:
    """Si `commit` es `origen` o desciende de él; None si alguno no es un commit que exista."""
    if not all(x and freno.exists(x + "^{commit}") for x in (commit, origen)):
        return None
    return freno.ancestor(origen, commit)


def tiene(commit: str | None, ruta: str, origen: str | None) -> bool | None:
    """Si `commit` (commit o árbol) desciende de `origen` o tiene su contenido en `ruta`; None si alguno no existe.

    Todo descendiente da verdadero, aunque ya haya arreglado el defecto. El contenido cubre una rama
    rebasada o un squash, que conservan el archivo sin la historia.
    """
    if not (commit and freno.exists(commit + "^{tree}") and origen and freno.exists(origen + "^{commit}")):
        return None
    return (desciende(commit, origen) is True
            or freno.tree(commit).get(ruta, [None, None])[1] == freno.tree(origen).get(ruta, [None, None])[1])


def abierto_en(critico: dict, commit: str, eventos: list[dict]) -> bool:
    """Si el crítico sigue abierto en `commit`. Depende de la historia, no solo del contenido.

    De un suelto `arreglado`, cuenta un cierre que ya está en la historia de `commit` y se hizo teniendo el
    defecto: el de otra rama que nunca lo tuvo no cuenta aunque ya haya entrado.
    """
    if critico["estado"] == "abierto":
        return True
    if critico["estado"] != "arreglado" or critico["intent"] is not None:
        return False
    commits = _commits_de_revision(eventos)
    origen, ruta = commits.get(critico["revision"]), critico["ruta"]
    if not tiene(commit, ruta, origen):
        return False
    # Todos los cierres, no solo el último: otra rama que lo arregla no lo reabre para la que ya lo había hecho.
    for ev in eventos:
        if ev["evento"] == "critico" and ev["id"] == critico["id"] and ev["estado"] == "arreglado":
            cierre = commits.get(ev["referencia"])
            suyo = tiene(cierre, ruta, origen)
            if suyo is None or (suyo and desciende(commit, cierre) is True):
                return False
    return True


def cerrado_desde_otra_historia(critico: dict, eventos: list[dict]) -> bool:
    if critico["estado"] != "arreglado" or critico["intent"] is not None:
        return False
    commits = _commits_de_revision(eventos)
    return tiene(commits.get(critico["referencia"]), critico["ruta"], commits.get(critico["revision"])) is False


def sueltos_abiertos(alc: dict, rutas: set[str], arbol: str, eventos: list[dict],
                     commit: str | None = None) -> list[dict]:
    """Críticos sin intent que frenan lo que entra.

    Se miran en el commit de cada recibo que cubre `arbol` (basta uno que no deje ninguno), porque lo que
    entra puede no tener historia; sin recibo, en `arbol`. Con `commit` suma los abiertos ahí.
    """
    candidatos = [c for c in criticos(eventos).values()
                  if c["intent"] is None and c["estado"] in ("abierto", "arreglado")
                  and critico_del_cambio(c, rutas, eventos)]
    if all(c["estado"] == "abierto" for c in candidatos):
        return sorted(candidatos, key=lambda c: c["id"])
    cubren = _recibos(alc, requisitos(arbol, alc["intents"]), eventos) if alc["lista"] else []
    por_recibo = [[c for c in candidatos if abierto_en(c, visto, eventos)] for visto in cubren or [arbol]]
    abiertos = por_recibo[-1] if all(por_recibo) else []
    if commit is not None:
        abiertos += [c for c in candidatos if c not in abiertos and abierto_en(c, commit, eventos)]
    return sorted(abiertos, key=lambda c: c["id"])


def consumo_afuera(consumo: dict | None) -> bool:
    """Una corrida cortada o con otra sesión de Codex no mide lo que cuesta una revisión."""
    return bool(consumo and (consumo.get("cortada") or consumo.get("otra_sesion")))


def corridas_afuera(eventos: list[dict]) -> int:
    return sum(consumo_afuera(ev.get("consumo")) for ev in eventos
               if ev.get("evento") in ("ensayo", "revision"))


def _puede_ser_modo(linea: bytes, fila) -> bool:
    return fila.get("evento") == "modo" if isinstance(fila, dict) else b'"modo"' in linea


def _leer_con_tolerancia() -> tuple[list[dict], dict | None, int | None, bool]:
    """(eventos válidos, último modo legible, primera línea inválida, si alguna inválida puede ser un modo)."""
    crudo, error = control._leer_archivo_regular(_carpeta_control() / REGISTRO, MAX_REGISTRO)
    if error == "missing":
        return [], None, None, False
    if error is not None:
        raise freno.Failed(f"registro ilegible: no se pudo leer {REGISTRO} ({_carpeta_control() / REGISTRO})",
                           "registro_ilegible", detalle=error)
    eventos: list[dict] = []
    modo_actual: dict | None = None
    linea_invalida: int | None = None
    modo_dudoso = False
    for numero, linea in enumerate(crudo.split(b"\n"), 1):
        if not linea:
            continue
        try:
            fila = json.loads(linea.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            fila = None
        if not _evento_valido(fila):
            if linea_invalida is None:
                linea_invalida = numero
            modo_dudoso = modo_dudoso or _puede_ser_modo(linea, fila)
            continue
        eventos.append(fila)
        if fila["evento"] == "modo":
            modo_actual = fila
    return eventos, modo_actual, linea_invalida, modo_dudoso


def _modo_o_salir() -> tuple[list[dict], dict] | None:
    """Devuelve (eventos, modo_actual) si corresponde comprobar, o None si está apagado o se tolera."""
    eventos, modo_actual, linea_invalida, modo_dudoso = _leer_con_tolerancia()
    if linea_invalida is not None:
        modo = "apagado" if modo_actual is None else modo_actual["modo"]
        if modo != "freno" and not (modo_actual is None and modo_dudoso):
            print(f"Aviso: línea {linea_invalida} inválida en {_carpeta_control() / REGISTRO}; "
                  f"modo {modo} deja pasar", file=sys.stderr)
            _evento("WARNING", "leer", "registro_invalido", modo=modo, linea=linea_invalida)
            return None
        raise freno.Failed(f"registro ilegible: línea {linea_invalida} de {REGISTRO} "
                           f"({_carpeta_control() / REGISTRO})", "registro_ilegible")
    if modo_actual is None or modo_actual["modo"] == "apagado":
        return None
    return eventos, modo_actual


def _a_revisar_con_alcance(alc: dict, intent: str | None, eventos: list[dict]) -> list[list]:
    if intent is None:
        return _lista_canonica(alc["lista"])
    pendientes = _aplazos_pendientes(intent, eventos)
    if not pendientes:
        return _lista_canonica(alc["lista"])
    return _fusionar_listas(pendientes, alc["lista"])


def _tiene_saltear(alc: dict, eventos: list[dict]) -> bool:
    huellas = {huella(alc["lista"])} if alc["lista"] else set()
    for intent in alc["intents"]:
        huellas.add(huella(_a_revisar_con_alcance(alc, intent, eventos)))
    return any(ev["evento"] == "permiso" and ev["que"] == "saltear" and ev["huella"] in huellas
               for ev in eventos)


def _recibos(alc: dict, reqs: str, eventos: list[dict]) -> list[str]:
    """Commits de las completas cuyo recibo cubre lo que entra: misma lista que a_revisar antes y mismos requisitos."""
    intents = alc["intents"] or [None]
    return [ev["commit"] for idx, ev in enumerate(eventos)
            if ev["evento"] == "revision" and ev["resultado"] == "completa"
            and ev["intent"] in intents and ev["requisitos"] == reqs
            and ev["lista"] == _lista_canonica(_a_revisar_con_alcance(alc, ev["intent"], eventos[:idx]))]


def _faltas_de_revision(alc: dict, reqs: str, eventos: list[dict]) -> list[dict]:
    candidatos_intent: list[str | None] = [None] if not alc["intents"] else list(alc["intents"])
    esperadas = {ic: _lista_canonica(_a_revisar_con_alcance(alc, ic, eventos)) for ic in candidatos_intent}

    if _recibos(alc, reqs, eventos):
        return []

    # Sin recibo exacto, elegimos la revisión completa más cercana que comparta alguna ruta.
    mejor_reqs = None
    mejor_clave = None
    hubo_con_otros_reqs = False
    for idx, ev in enumerate(eventos):
        if ev["evento"] != "revision" or ev["resultado"] != "completa":
            continue
        if ev["intent"] not in esperadas:
            continue
        esperada = esperadas[ev["intent"]]
        rutas_esp = {f[0] for f in esperada}
        rutas_rev = {f[0] for f in ev["lista"]}
        if not (rutas_esp & rutas_rev):
            continue
        if ev["requisitos"] != reqs:
            hubo_con_otros_reqs = True
            continue
        esp_map = {f[0]: tuple(f) for f in esperada}
        rev_map = {f[0]: tuple(f) for f in ev["lista"]}
        diferentes = sum(1 for r in (esp_map.keys() | rev_map.keys()) if esp_map.get(r) != rev_map.get(r))
        clave = (diferentes, -idx)
        if mejor_clave is None or clave < mejor_clave:
            mejor_clave = clave
            mejor_reqs = (ev, esperada)

    if mejor_reqs is not None:
        ev, esperada = mejor_reqs
        esp_map = {f[0]: tuple(f) for f in esperada}
        rev_map = {f[0]: tuple(f) for f in ev["lista"]}
        faltas: list[dict] = []
        for ruta in sorted(esp_map.keys() | rev_map.keys()):
            if ruta in esp_map and ruta not in rev_map:
                faltas.append({"ruta": ruta, "motivo": "sin_revision", "intent": ev["intent"]})
            elif ruta in rev_map and ruta not in esp_map:
                faltas.append({"ruta": ruta, "motivo": "salio_de_lista", "intent": ev["intent"]})
            elif esp_map[ruta] != rev_map[ruta]:
                faltas.append({"ruta": ruta, "motivo": "cambio_contenido", "intent": ev["intent"]})
        return faltas

    intent_ref = candidatos_intent[0] if len(candidatos_intent) == 1 else None
    motivo = "requisitos_cambiaron" if hubo_con_otros_reqs else "sin_revision"
    base_lista = esperadas[candidatos_intent[0]] if len(candidatos_intent) == 1 else _lista_canonica(alc["lista"])
    return [{"ruta": fila[0], "motivo": motivo, "intent": intent_ref} for fila in base_lista]


def _examinar(anterior: str, nuevo: str, eventos: list[dict]) -> tuple[dict, list[dict]]:
    with _comprobando("No se pudo comprobar la revisión de integridad"):
        principal = freno.principal()
        viejo, actual = freno.tree(anterior), freno.tree(nuevo)
        alc = _alcance_con_arboles(viejo, actual)
        if not alc["lista"] and not alc["intents"]:
            return alc, []
        if pruebas._es_revert(principal, anterior, viejo, actual):
            _evento("INFO", "revisar", "revert", archivos=len(alc["lista"]))
            return alc, []
        salteada = _tiene_saltear(alc, eventos)
        if salteada:
            _evento("INFO", "revisar", "salteada", archivos=len(alc["lista"]))

        faltas: list[dict] = []
        criticos_vistos: set[tuple[str, str | None]] = set()
        crts = criticos(eventos)
        abiertos = [c for c in crts.values() if c["estado"] == "abierto"]
        archivados: set[str] = set()

        for carpeta in alc["intents"]:
            if _archivado(carpeta, viejo, actual):
                archivados.add(carpeta)
                # Sin mirar `salteada`: un saltear anterior a un aplazo no lo cubre.
                for fila in _aplazos_pendientes(carpeta, eventos):
                    faltas.append({"ruta": fila[0], "motivo": "aplazo_pendiente", "intent": carpeta})
                for c in abiertos:
                    if c["intent"] == carpeta:
                        criticos_vistos.add((c["id"], carpeta))
                        faltas.append({"ruta": c["ruta"], "motivo": "critico_abierto",
                                       "critico": c["id"], "intent": carpeta})

        rutas_entrantes = {fila[0] for fila in alc["lista"]}
        for c in abiertos:
            if c["intent"] is not None:
                if alc["lista"] and c["intent"] in alc["intents"] and (c["id"], c["intent"]) not in criticos_vistos:
                    criticos_vistos.add((c["id"], c["intent"]))
                    faltas.append({"ruta": c["ruta"], "motivo": "critico_abierto",
                                   "critico": c["id"], "intent": c["intent"]})

        # Sin mirar `salteada`: saltear no suple un crítico.
        for c in sueltos_abiertos(alc, rutas_entrantes, nuevo, eventos):
            faltas.append({"ruta": c["ruta"], "motivo": "critico_abierto",
                           "critico": c["id"], "intent": None})

        if alc["lista"] and not salteada:
            aplazadas_exactas = {
                tuple(fila)
                for carpeta in alc["intents"]
                if carpeta not in archivados
                for fila in _aplazos_pendientes(carpeta, eventos, todas=True)
            }
            if not all(tuple(fila) in aplazadas_exactas for fila in alc["lista"]):
                reqs = requisitos(nuevo, alc["intents"])
                faltas.extend(_faltas_de_revision(alc, reqs, eventos))

        return alc, faltas


def revisar(anterior: str, nuevo: str, *, puerta=False, anotar_faltas=False) -> list[dict]:
    """Mirar muestra todas las faltas. Una puerta solo devuelve las que frenan."""
    estado = _modo_o_salir()
    if estado is None:
        return []
    eventos, modo_actual = estado
    alc, faltas = _examinar(anterior, nuevo, eventos)
    if not puerta or not faltas:
        return faltas
    if modo_actual["modo"] == "ensayo" or (alc["suelto"] and not modo_actual["sueltos"]):
        if anotar_faltas:
            _anotar_sin_revision(alc["lista"], faltas)
        return []
    return faltas


def _anotar_sin_revision(lista: list[list], faltas: list[dict]) -> None:
    motivos = sorted({f["motivo"] for f in faltas})
    motivo = ", ".join(motivos) if motivos else "sin_revision"
    try:
        anotar({"evento": "sin_revision", "lista": lista, "motivo": motivo})
    except (OSError, ValueError, control.ControlError) as error:
        print(f"Aviso: no se pudo anotar sin_revision en {REGISTRO}", file=sys.stderr)
        _evento("WARNING", "anotar", "registro_sin_escribir", causa=_causa(error))


def frenar(anterior: str, nuevo: str) -> list[dict]:
    """Con freno devuelve lo que falta; en ensayo o sueltos=False anota sin_revision y devuelve vacío."""
    return revisar(anterior, nuevo, puerta=True, anotar_faltas=True)


def _visible(ruta: str) -> str:
    return ruta if ruta.isprintable() else json.dumps(ruta)


def _entra(texto: str) -> bool:
    return len(freno.canonical({"status": 4, "message": texto}).encode("utf-8")) + 1 <= MAX_RESPUESTA


def _linea_falta(falta: dict) -> str:
    detalle = MOTIVOS_TEXTO.get(falta.get("motivo"), str(falta.get("motivo", "")))
    extras = []
    if falta.get("critico"):
        extras.append(falta["critico"])
    if falta.get("intent"):
        extras.append(falta["intent"])
    if extras:
        detalle = f"{detalle} ({', '.join(extras)})"
    return f"- {_visible(falta['ruta'])}: {detalle}"


def mensaje(faltas: list[dict], rama: str = "<rama>") -> str:
    """Qué falta y los comandos que destraban la revisión de integridad."""
    if rama != "<rama>":
        rama = shlex.quote(rama)
    cabecera = f"Revisión de integridad pendiente: {len(faltas)}"
    cli = f"python3 {SCRIPTS_DIR / 'integridad.py'}"
    if any(f.get("motivo") == "critico_abierto" for f in faltas):
        pie = [
            f"Para un crítico abierto: arreglalo y corré {cli} correr --rama {rama}; "
            f"si es falso, {cli} refutar --critico <k> --worker <ctx>; "
            f"o pedile a Denis {cli} pedir aceptar <k>",
            f"Sin cuota, podés pedir saltearla: {cli} pedir saltear --rama {rama}",
        ]
    else:
        pie = [
            f"Para destrabar, corré: {cli} correr --rama {rama}",
            f"Sin cuota, podés pedir saltearla: {cli} pedir saltear --rama {rama}",
        ]
    for cuantas in range(min(len(faltas), MAX_NOMBRADAS), -1, -1):
        lineas = [cabecera] + [_linea_falta(f) for f in faltas[:cuantas]]
        if cuantas < len(faltas):
            lineas.append(f"… y {len(faltas) - cuantas} más (todas con integridad.py mirar --rama {rama})")
        lineas += pie
        texto = "\n".join(lineas)
        if _entra(texto):
            return texto
    return "\n".join([cabecera, *pie])


def _existe_rama(rama: str) -> bool:
    return freno.git_result("show-ref", "--verify", "--quiet", "refs/heads/" + rama).returncode == 0


def _merge_de_rama(rama: str | None) -> tuple[str, str]:
    principal = freno.principal()
    base = freno.git("rev-parse", "--verify", f"refs/heads/{principal}^{{commit}}")
    if rama is not None and not _existe_rama(rama):
        raise freno.Failed(f"No existe la rama refs/heads/{rama}: indicá el nombre de una rama", "rama_invalida")
    ref = f"refs/heads/{rama}" if rama is not None else "HEAD"
    head = freno.git("rev-parse", "--verify", f"{ref}^{{commit}}")
    try:
        arbol = freno.merge_tree(base, head)
    except freno.Failed:
        raise
    except freno.Denied as error:
        if error.code != "git_merge-tree":
            raise
        raise freno.Failed(f"La rama {rama or 'HEAD'} tiene conflictos con {principal}: traé {principal} a la "
                           "rama, resolvelos y volvé a intentar", "conflicto") from error
    return base, arbol


def _normalizar_intent(texto: str) -> str:
    limpio = texto.strip().rstrip("/")
    if not limpio or "\0" in limpio:
        raise ValueError("intent inválido")
    partes = limpio.split("/")
    # La ruta que usa el `alta:`.
    if len(partes) == 3 and partes[0] == "intent" and partes[2] == "intent.md":
        partes = partes[:2]
    if len(partes) == 1:
        slug = partes[0]
    elif len(partes) == 2 and partes[0] == "intent":
        slug = partes[1]
    else:
        raise ValueError("intent inválido")
    if slug in {"", ".", "..", "archivo"}:
        raise ValueError("intent inválido")
    return f"intent/{slug}"


def _aplazar(rama: str, intent_arg: str) -> int:
    try:
        intent = _normalizar_intent(intent_arg)
    except ValueError as error:
        raise freno.Denied(f"Intent inválido: {intent_arg}", "intent_invalido") from error
    with _comprobando("No se pudo aplazar la revisión de integridad", rechazar=True):
        base, arbol = _merge_de_rama(rama)
        viejo, actual = freno.tree(base), freno.tree(arbol)
        intent_md = f"{intent}/intent.md"
        if not (freno.accepted(viejo.get(intent_md)) or freno.accepted(actual.get(intent_md))):
            raise freno.Denied(f"El intent {intent} no está activo (intent.md no aceptado)", "intent_inactivo")
        if _archivado(intent, viejo, actual):
            raise freno.Denied(f"No se puede aplazar mientras se archiva {intent}", "archivando_intent")
        alc = _alcance_con_arboles(viejo, actual)
        if intent not in alc["intents"]:
            raise freno.Denied(
                f"La entrega tiene que tocar la carpeta {intent}/ para aplazarlo",
                "intent_no_tocado",
            )
        eventos = leer()
        fusionada = _a_revisar_con_alcance(alc, intent, eventos)
        total = tamano(fusionada)
        if total > TOPE_BYTES:
            raise freno.Denied(
                f"Lo aplazado más esta entrega ({total} bytes) supera el tope de {TOPE_BYTES} bytes; "
                f"corré python3 {SCRIPTS_DIR / 'integridad.py'} correr --rama {rama}",
                "supera_tope",
            )
        if not alc["lista"]:
            print(f"Nada para aplazar en {rama}")
            return 0
        por = os.environ.get("ORCA_TERMINAL_HANDLE", "").strip() or "cli"
        anotar({
            "evento": "aplazo",
            "intent": intent,
            "lista": alc["lista"],
            "bytes": tamano(alc["lista"]),
            "por": por,
        })
    print(f"Aplazado {len(alc['lista'])} archivo(s) en {intent} (acumulado: {total} / {TOPE_BYTES} bytes)")
    return 0


CAMPOS_SERVICIO = {
    "mirar": {"rama"},
    "aplazar": {"rama", "intent"},
    "estado": {"rama"},
    "correr": {"rama"},
    "refutar": {"critico", "worker", "run", "terminal"},
    "habilitar": {"pregunta"},
    "cuenta": set(),
    "modo": {"que", "modo"},
    "aceptar": {"que", "critico"},
    "saltear": {"que", "rama"},
}


def _validar_pedido(valor):
    invalido = freno.Denied("Pedido de integridad inválido", "pedido_invalido")
    try:
        datos = json.loads(valor)
    except ValueError as error:
        raise invalido from error
    if not isinstance(datos, dict):
        raise invalido
    for campo, dato in datos.items():
        if campo == "sueltos":
            if type(dato) is not bool:
                raise invalido
            continue
        if (not isinstance(dato, str) or not dato or len(dato) > 1024 or dato.startswith("-")
                or not dato.isprintable() or re.search(r"\s", dato)):
            raise invalido
    accion = datos.get("accion")
    if accion in ("ensayo", "evaluar"):
        raise freno.Denied("Esta acción requiere foco", "solo_foco")
    que = datos.get("que")
    if accion == "pedir":
        if que not in ("modo", "aceptar", "saltear"):
            raise invalido
    elif accion not in ("mirar", "aplazar", "estado", "correr", "refutar", "habilitar", "cuenta"):
        raise invalido
    obligatorios = CAMPOS_SERVICIO[que if accion == "pedir" else accion] | {"accion"}
    opcionales = set()
    if accion == "correr":
        opcionales = {"intent", "pedido"}
    if accion == "pedir" and que == "modo":
        opcionales = {"sueltos"}
    if not obligatorios <= datos.keys() <= obligatorios | opcionales:
        raise invalido
    if "modo" in datos and datos["modo"] not in MODOS:
        raise invalido
    if "rama" in datos and freno.git_result("check-ref-format", "refs/heads/" + datos["rama"]).returncode:
        raise invalido
    if "intent" in datos:
        try:
            if _normalizar_intent(datos["intent"]).split("/")[-1].startswith("-"):
                raise invalido
        except ValueError as error:
            raise invalido from error
    for campo, patron in (("pedido", _MSG_RE), ("pregunta", _MSG_RE), ("critico", _CRIT_RE),
                          ("worker", _CTX_RE), ("run", re.compile(r"run_[\w-]+"))):
        if campo in datos and not patron.fullmatch(datos[campo]):
            raise invalido
    if "terminal" in datos and not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", datos["terminal"]):
        raise invalido
    return SimpleNamespace(**datos)


def _unidad(rama):
    clave = freno.canonical([str(_carpeta_control()), rama])
    return "supervisar-integridad-" + freno.digest(clave.encode()) + ".service"


def _fallo_unidad(motivo: str, codigo: str, res):
    import integridad_correr
    dicho = integridad_correr._stderr(res.stderr)
    return freno.Failed(integridad_correr._con_stderr(motivo, dicho), codigo, res.returncode, dicho)


def _activa(unidad):
    res = subprocess.run(["systemctl", "--user", "show", "--property=ActiveState", "--value", unidad],
                         capture_output=True, text=True, timeout=10)
    if res.returncode:
        raise _fallo_unidad("No se pudo consultar la unidad de integridad", "estado_unidad", res)
    return res.stdout.strip() in ("active", "activating", "deactivating", "reloading")


def _en_curso(rama):
    import integridad_correr
    return integridad_correr.en_curso(_carpeta_control(), rama)


def _lanzar(args):
    if not _existe_rama(args.rama):
        raise freno.Denied("La rama no existe", "rama_invalida")
    unidad = _unidad(args.rama)
    seguir = shlex.join(["python3", str(SCRIPTS_DIR / "integridad.py"), "estado", "--rama", args.rama])
    if _en_curso(args.rama):
        raise freno.Denied(f"Ya hay una revisión corriendo. Consultá {seguir}", "corrida_en_curso")
    commit = freno.git("rev-parse", "--verify", "refs/heads/" + args.rama)
    import integridad_correr
    plazo = (integridad_correr.MAX_PARTES * integridad_correr.CODEX_TIMEOUT
             + integridad_correr.MARGEN_PREPARAR)
    orden = ["systemd-run", "--user", "--collect", "--unit=" + unidad, f"--property=RuntimeMaxSec={plazo}",
             "--property=Type=exec", "--property=StandardOutput=journal", "--property=StandardError=journal",
             "--working-directory=" + str(Path.cwd()), "--setenv=PATH",
             "--expand-environment=no", "--", "/usr/bin/python3", str(SCRIPTS_DIR / "integridad.py"),
             "correr", "--rama", args.rama]
    for campo in ("intent", "pedido"):
        if hasattr(args, campo):
            orden.extend(["--" + campo, getattr(args, campo)])
    inicio = datetime.now(timezone.utc)
    res = subprocess.run(orden, stdin=subprocess.DEVNULL, capture_output=True, timeout=30)
    if res.returncode:
        if _activa(unidad):
            raise freno.Denied(f"Ya hay una revisión corriendo. Consultá {seguir}", "corrida_en_curso")
        raise _fallo_unidad("No se pudo lanzar la revisión de integridad", "unidad_fallida", res)
    # --collect libera el nombre incluso si se corta. Guardamos el inicio, nunca un veredicto.
    carpeta = _carpeta_control()
    carpeta.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=carpeta) as temp:
        marca = Path(temp) / "inicio"
        marca.write_text(commit + " " + inicio.isoformat())
        marca.replace(carpeta / (unidad + ".inicio"))
    return f"Revisión en marcha. Consultá {seguir} o journalctl --user -u {unidad}"


def _resultado(revision: dict) -> str:
    resultado = revision["resultado"]
    return resultado if resultado == "completa" else f"{resultado}: {revision['motivo']}"


def _estado(rama):
    unidad = _unidad(rama)
    marca = _carpeta_control() / (unidad + ".inicio")
    if _en_curso(rama) or (marca.exists() and _activa(unidad)):
        return f"Revisión de {rama} corriendo."
    if not _existe_rama(rama):
        raise freno.Denied("La rama no existe", "rama_invalida")
    commit = freno.git("rev-parse", "--verify", "refs/heads/" + rama)
    ultima = next((e for e in reversed(leer()) if e["evento"] == "revision" and e["commit"] == commit), None)
    try:
        punta, inicio = marca.read_text().split()
    except FileNotFoundError:
        punta = inicio = None
    try:
        revisado, recibo, cuando = (_carpeta_control() / (unidad + ".revisado")).read_text().split()
    except FileNotFoundError:
        revisado = None
    # Ese `correr` no anota nada: sin su marca parecería que la unidad murió.
    if (revisado == commit and (punta != commit or cuando >= inicio)
            and (not ultima or ultima["fecha"] <= cuando)):
        return f"{commit} ya estaba revisado en {recibo}."
    if punta == commit and (not ultima or ultima["fecha"] < inicio):
        texto = f"La unidad de {rama} terminó sin resultado nuevo para {commit}. Revisá journalctl --user -u {unidad}."
        if ultima:
            texto += f" Última revisión anterior: {ultima['id']} ({_resultado(ultima)})."
        return texto
    if not ultima:
        return f"La revisión nunca corrió para {rama} en {commit}."
    return f"Terminó {ultima['id']} en {commit}: {_resultado(ultima)}."


def _acortar(texto):
    if _entra(texto):
        return texto
    aviso = "\n… respuesta acortada por el límite del servicio"
    fin = min(len(texto), MAX_RESPUESTA)
    while not _entra(texto[:fin] + aviso):
        fin //= 2
    return texto[:fin] + aviso


def servir(valor):
    args = _validar_pedido(valor)
    with _comprobando("No se pudo atender el pedido de integridad", rechazar=True):
        if args.accion == "correr":
            return _acortar(_lanzar(args))
        salida = io.StringIO()
        with redirect_stdout(salida):
            status = _ejecutar(args)
        texto = _acortar(salida.getvalue().rstrip("\n"))
        if status:
            error = freno.Denied if status == 4 else freno.Failed
            raise error(texto, "integridad_" + args.accion)
        return texto


def main(argv=None) -> int:
    parser = freno.Parser(prog="integridad.py", description=__doc__)
    comandos = parser.add_subparsers(dest="accion", required=True)
    p_alcance = comandos.add_parser("alcance")
    p_alcance.add_argument("--anterior")
    p_alcance.add_argument("--nuevo")
    p_alcance.add_argument("--rama")
    p_aplazar = comandos.add_parser("aplazar")
    p_aplazar.add_argument("--rama", required=True)
    p_aplazar.add_argument("--intent", required=True)
    for accion in ("mirar", "estado"):
        comandos.add_parser(accion).add_argument("--rama", required=True)
    p_correr = comandos.add_parser("correr")
    p_correr.add_argument("--rama", required=True)
    p_correr.add_argument("--intent")
    p_correr.add_argument("--pedido")
    p_refutar = comandos.add_parser("refutar")
    p_refutar.add_argument("--critico", required=True)
    p_refutar.add_argument("--worker", required=True)
    p_refutar.add_argument("--run")
    p_pedir = comandos.add_parser("pedir")
    pedir_sub = p_pedir.add_subparsers(dest="que", required=True)
    p_pedir_modo = pedir_sub.add_parser("modo")
    p_pedir_modo.add_argument("modo", choices=sorted(MODOS))
    p_pedir_modo.add_argument("--sueltos", action="store_true")
    p_pedir_aceptar = pedir_sub.add_parser("aceptar")
    p_pedir_aceptar.add_argument("critico")
    p_pedir_saltear = pedir_sub.add_parser("saltear")
    p_pedir_saltear.add_argument("--rama", required=True)
    p_habilitar = comandos.add_parser("habilitar")
    p_habilitar.add_argument("--pregunta", required=True)
    p_ensayo = comandos.add_parser("ensayo")
    p_ensayo.add_argument("--caso")
    p_ensayo.add_argument("--cerrar")
    p_ensayo.add_argument("--falsos")
    comandos.add_parser("cuenta")
    comandos.add_parser("evaluar")
    try:
        args = parser.parse_args(argv)
    except ValueError:
        return freno.report("integridad", "validar argumentos", "invalid_args", "Argumentos inválidos", 1)
    try:
        if pruebas._en_aislamiento() and args.accion != "alcance":
            if args.accion in ("ensayo", "evaluar"):
                raise freno.Denied("Esta acción requiere foco", "solo_foco")
            with _comprobando("No se pudo comunicar con el servicio de freno", rechazar=True):
                datos = {k: v for k, v in vars(args).items() if v is not None}
                if args.accion == "refutar":
                    datos["run"] = pruebas.run_actual() if args.run is None else args.run
                    datos["terminal"] = os.environ.get("ORCA_TERMINAL_HANDLE", "").strip()
                texto = freno.socket_client("integridad", freno.canonical(datos))
                return freno.report("integridad", args.accion, "ok", texto, 0)
        return _ejecutar(args)
    except freno.Denied as error:
        return freno.report("integridad", args.accion, error.code, str(error), error.status, **error.fields)


def _ejecutar(args):
    try:
        if args.accion == "estado":
            with _comprobando("No se pudo comprobar el estado", rechazar=True):
                texto = _estado(args.rama)
            return freno.report("integridad", args.accion, "ok", texto, 0)
        if args.accion == "alcance":
            with _comprobando("No se pudo calcular el alcance"):
                if args.rama:
                    anterior, nuevo = _merge_de_rama(args.rama)
                else:
                    principal = freno.principal()
                    anterior = args.anterior or f"refs/heads/{principal}"
                    nuevo = args.nuevo or "HEAD"
                resultado = alcance(anterior, nuevo)
            print(json.dumps(resultado, ensure_ascii=False))
            return freno.report("integridad", args.accion, "ok", "", 0)
        if args.accion == "aplazar":
            status = _aplazar(args.rama, args.intent)
            return freno.report("integridad", args.accion, "ok", "", status)
        if args.accion == "mirar":
            with _comprobando("No se pudo mirar la rama"):
                base, arbol = _merge_de_rama(args.rama)
            faltas = revisar(base, arbol)
            if faltas:
                return freno.report("integridad", args.accion, "sin_revision",
                                    mensaje(faltas, rama=args.rama), 4, archivos=len(faltas))
            return freno.report("integridad", args.accion, "ok", "", 0)
        if args.accion == "correr":
            try:
                import integridad_correr
            except Exception as error:
                return freno.report("integridad", args.accion, "correr_import_error",
                                    f"No se pudo cargar integridad_correr: {type(error).__name__}", 1)
            return integridad_correr.correr(args.rama, intent=args.intent, pedido=args.pedido)
        if args.accion in ("refutar", "pedir", "habilitar"):
            try:
                import integridad_permisos
            except Exception as error:
                return freno.report("integridad", args.accion, "permisos_import_error",
                                    f"No se pudo cargar integridad_permisos: {type(error).__name__}", 1)
            if args.accion == "refutar":
                texto = integridad_permisos.refutar(
                    args.critico, args.worker, run=args.run, terminal=getattr(args, "terminal", None))
                return freno.report("integridad", args.accion, "ok", texto, 0)
            if args.accion == "pedir":
                asunto, cuerpo = integridad_permisos.pedir(
                    args.que,
                    modo=getattr(args, "modo", None),
                    sueltos=getattr(args, "sueltos", False),
                    critico=getattr(args, "critico", None),
                    rama=getattr(args, "rama", None),
                )
                return freno.report("integridad", args.accion, "ok", f"{asunto}\n{cuerpo}", 0)
            if args.accion == "habilitar":
                texto = integridad_permisos.habilitar(args.pregunta)
                return freno.report("integridad", args.accion, "ok", texto, 0)
        if args.accion in ("ensayo", "cuenta", "evaluar"):
            try:
                import integridad_medir
            except Exception as error:
                return freno.report("integridad", args.accion, "medir_import_error",
                                    f"No se pudo cargar integridad_medir: {type(error).__name__}", 1)
            if args.accion == "ensayo":
                return integridad_medir.ensayo(args.caso, cerrar=args.cerrar, falsos=args.falsos)
            return getattr(integridad_medir, args.accion)()
    except freno.Denied as error:
        return freno.report("integridad", args.accion, error.code, str(error), error.status, **error.fields)
    return 1


if __name__ == "__main__":
    sys.exit(main())
