#!/usr/bin/env python3
"""Corrida de la revisión de integridad con Codex (Astra High).

Expone `correr(rama, intent=None, pedido=None) -> int`, `partir(lista, tope) -> list[list]`
y `comprobar(respuesta, parte, requisitos) -> list[str]`.

Salida 0 completa, 4 rechazada o incompleta, 1 no se pudo comprobar o fallida.
"""
from collections import defaultdict
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile

SCRIPTS_DIR = Path(__file__).resolve().parent
ASSETS_DIR = SCRIPTS_DIR.parent / "assets"
ESQUEMA_PATH = ASSETS_DIR / "integridad-esquema.json"
PEDIDO_PATH = ASSETS_DIR / "integridad-pedido.md"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import control  # noqa: E402
import genai  # noqa: E402
import pruebas  # noqa: E402

freno = pruebas.freno
_causa = pruebas._causa
_comprobando = pruebas._comprobando
_cargar_script = pruebas._cargar_script

_integridad_cache = None

MODELO = "gpt-6.3-astra"
ESFUERZO = "high"
MAX_PARTES = 3
CODEX_TIMEOUT = 1800
DEBUG_TIMEOUT = 60
REPARTIR_TIMEOUT = 60
GH_TIMEOUT = 30
MARGEN_PREPARAR = 600
REQ_RE = re.compile(r"\bREQ-[0-9]+\b")
MSG_RE = re.compile(r"^msg_[\w-]+$")
CARPETAS_PRUEBA = {"test", "tests", "__tests__"}
# Formas que `freno.safe_output` no reconoce: ante una, se omite todo lo que dijo el comando.
OTRAS_CREDENCIALES_RE = re.compile(
    r"(?i)(?:(?:token|password|secret|credential|api[ _-]?key)[^\n:=]{0,40}[:=]|\bsk-[\w-]{8,}|\beyJ[\w-]+\.[\w-]+\.)")
APPS_TEXTO_RE = re.compile(
    r"<apps_instructions>|<available_apps>|^##\s+Apps\b|^Available apps:\s*\S|\bapps?\s*:\s*\[[^\]]+\]",
    re.MULTILINE | re.IGNORECASE,
)
CLAVES_APPS = {"apps", "enabled_apps", "installed_apps", "available_apps"}
TIPOS_PROHIBIDOS = {"mcp_tool_call", "app_tool_call", "app_call", "connector_call", "plugin_call", "web_search"}
PREFIJOS_APP = ("app__", "apps__", "connector__", "mcp__")
VEREDICTOS_PREGUNTA = {"si", "no", "indeterminado"}
VEREDICTOS_OBJETIVO = VEREDICTOS_PREGUNTA | {"fuera_de_esta_parte"}
VEREDICTOS_REQ = {"cumple", "no_cumple", "no_verificable", "fuera_de_esta_parte"}
SEVERIDADES = {"critico", "importante", "menor", "enfoque"}
CERTEZAS = {"confirmado", "sospecha"}
ESTADOS_CRITICO = {"arreglado", "mantenido", "retirado"}
CAMPOS_HALLAZGO_TEXTO = ("archivo", "cita", "esperado", "observado", "evidencia", "impacto")


class _Interrupcion(BaseException):
    def __init__(self, senal: int):
        super().__init__(f"señal {senal}")
        self.senal = senal


def _cargar_integridad():
    global _integridad_cache
    if _integridad_cache is None:
        _integridad_cache = _cargar_script("supervisar_integridad", "integridad.py")
    return _integridad_cache


def _evento(nivel: str, operacion: str, codigo: str, **campos) -> None:
    print(
        freno.canonical({
            "event": "integridad_correr",
            "level": nivel,
            "operation": operacion,
            "code": codigo,
            "pid": os.getpid(),
            "ts": datetime.now(timezone.utc).isoformat(),
            **campos,
        }),
        file=sys.stderr,
    )


def _git(*args, cwd: Path | None = None, timeout: int = 120) -> bytes:
    result = freno.git_result(*args, cwd=cwd, timeout=timeout)
    if result.returncode:
        raise freno.Failed(
            "No se pudo comprobar Git: " + args[0],
            "git_" + args[0],
            result.returncode,
            freno.safe_output(result.stderr),
        )
    return result.stdout


def _stderr(dato) -> str:
    """Lo que dijo un comando externo por stderr: en una línea, el final y sin credenciales."""
    if not dato:
        return ""
    if isinstance(dato, str):
        dato = dato.encode("utf-8", "replace")
    texto = freno.safe_output(dato)
    if OTRAS_CREDENCIALES_RE.search(dato.decode("utf-8", "replace")):
        return "omitida: puede traer credenciales"
    return _plano(texto[-400:], 400)


def _con_stderr(motivo: str, dicho: str) -> str:
    return f"{motivo}: {dicho}" if dicho else motivo


def _diff(fila: list) -> bytes:
    return _cargar_integridad().diff(fila)


def _leer_blob(oid: str) -> bytes:
    return _git("cat-file", "blob", oid)


def _oid_real(oid) -> str | None:
    if not isinstance(oid, str) or not oid or freno.null_oid(oid):
        return None
    return oid


def _stem_base(nombre: str) -> str:
    stem = PurePosixPath(nombre).stem
    for prefijo in ("test_", "spec_"):
        if stem.startswith(prefijo):
            stem = stem[len(prefijo):]
            break
    for sufijo in ("_test", ".test", "-test", ".spec", "_spec"):
        if stem.endswith(sufijo):
            stem = stem[:-len(sufijo)]
            break
    return stem.lower()


def _paquete(ruta: str) -> str:
    partes = PurePosixPath(ruta).parts
    if len(partes) == 1:
        return ""
    for i, parte in enumerate(partes[:-1]):
        if parte in CARPETAS_PRUEBA:
            return "/".join(partes[:i])
    return partes[0]


def _unidad_stem(ruta: str) -> tuple[str, str]:
    partes = PurePosixPath(ruta).parts
    pkg = _paquete(ruta)
    stem = _stem_base(partes[-1])
    if stem:
        return (pkg, stem)
    return (pkg, ruta)


def _unir_grupos(grupos_iniciales: list[list[list]], tamanos_fila: dict[str, int],
                 duplicados: dict[str, str]) -> list[tuple[list[list], int]]:
    def tamano_grupo(filas: list[list]) -> int:
        total = 0
        vistos = set()
        for fila in filas:
            clave = duplicados.get(fila[0], fila[0])
            if clave not in vistos:
                vistos.add(clave)
                total += tamanos_fila[clave]
        return total

    return [(filas, tamano_grupo(filas)) for filas in grupos_iniciales if filas]


def partir(lista: list[list], tope: int | None = None) -> list[list[list]]:
    """Parte `lista` por paquete (con sus pruebas juntas) sin superar `tope` ni 3 partes.

    Lo que `integridad.repetidas` omite no pesa y va en la parte de la fila que lo cubre.
    """
    if tope is None:
        tope = _cargar_integridad().TOPE_BYTES
    if not isinstance(tope, int) or isinstance(tope, bool) or tope <= 0:
        raise freno.Denied("El tope de bytes debe ser un entero positivo.", "tope_invalido")
    if not lista:
        return []

    filas_ordenadas = sorted(lista, key=lambda fila: fila[0])
    duplicados = _cargar_integridad().repetidas(filas_ordenadas)
    tamanos: dict[str, int] = {}

    for fila in filas_ordenadas:
        ruta = fila[0]
        if ruta in duplicados:
            tamanos[ruta] = 0
            continue
        peso = len(_diff(fila))
        if peso > tope:
            raise freno.Denied(
                f"El archivo {ruta} ({peso} bytes) supera por sí solo el tope de {tope} bytes.",
                "archivo_muy_grande",
            )
        tamanos[ruta] = peso

    padre = {f[0]: f[0] for f in filas_ordenadas}

    def find(x: str) -> str:
        while padre[x] != x:
            padre[x] = padre[padre[x]]
            x = padre[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            padre[max(ra, rb)] = min(ra, rb)

    # Solo se unen las filas que devuelve `repetidas`: la omitida viaja con la que la cubre.
    for omitida, cubre in duplicados.items():
        union(cubre, omitida)

    por_pkg: dict[str, list[list]] = defaultdict(list)
    for fila in filas_ordenadas:
        por_pkg[_paquete(fila[0])].append(fila)

    def peso_filas(filas: list[list]) -> int:
        vistos = set()
        total = 0
        for fila in filas:
            rep = duplicados.get(fila[0], fila[0])
            if rep not in vistos:
                vistos.add(rep)
                total += tamanos[rep]
        return total

    unidades_atomicas: list[list[list]] = []
    por_rep: dict[str, list[list]] = defaultdict(list)
    for fila in filas_ordenadas:
        por_rep[find(fila[0])].append(fila)

    bloques_pkg: dict[str, set[str]] = defaultdict(set)
    for rep, filas in por_rep.items():
        for fila in filas:
            bloques_pkg[_paquete(fila[0])].add(rep)

    usados: set[str] = set()
    for pkg in sorted(bloques_pkg):
        reps = sorted(bloques_pkg[pkg])
        if any(r in usados for r in reps):
            continue
        filas_pkg = [f for r in reps for f in por_rep[r]]
        if peso_filas(filas_pkg) <= tope:
            unidades_atomicas.append(sorted(filas_pkg, key=lambda f: f[0]))
            usados.update(reps)
            continue
        por_stem: dict[tuple[str, str], set[str]] = defaultdict(set)
        for r in reps:
            for f in por_rep[r]:
                por_stem[_unidad_stem(f[0])].add(r)
        reps_en_stem: set[str] = set()
        for clave in sorted(por_stem):
            s_reps = sorted(r for r in por_stem[clave] if r not in usados)
            if not s_reps:
                continue
            filas_stem = [f for r in s_reps for f in por_rep[r]]
            if peso_filas(filas_stem) <= tope:
                unidades_atomicas.append(sorted(filas_stem, key=lambda f: f[0]))
                usados.update(s_reps)
                reps_en_stem.update(s_reps)
            else:
                for r in s_reps:
                    if r not in usados:
                        unidades_atomicas.append(sorted(por_rep[r], key=lambda f: f[0]))
                        usados.add(r)
                        reps_en_stem.add(r)

    for rep in sorted(por_rep):
        if rep not in usados:
            unidades_atomicas.append(sorted(por_rep[rep], key=lambda f: f[0]))
            usados.add(rep)

    # First-Fit Decreasing determinista para no rechazar innecesariamente por orden de llegada.
    con_peso = _unir_grupos(unidades_atomicas, tamanos, duplicados)
    con_peso.sort(key=lambda item: (-item[1], item[0][0][0]))

    partes: list[list[list]] = []
    pesos_partes: list[int] = []
    blobs_partes: list[set[str]] = []

    for filas, _ in con_peso:
        rep_claves = {duplicados.get(f[0], f[0]) for f in filas}
        peso_propio = sum(tamanos[c] for c in rep_claves)
        if peso_propio > tope:
            raise freno.Denied(
                f"El grupo con {filas[0][0]} ({peso_propio} bytes) supera el tope de {tope} bytes.",
                "archivo_muy_grande",
            )
        colocado = False
        for i in range(len(partes)):
            incremental = sum(tamanos[c] for c in rep_claves if c not in blobs_partes[i])
            if pesos_partes[i] + incremental <= tope:
                partes[i].extend(filas)
                pesos_partes[i] += incremental
                blobs_partes[i].update(rep_claves)
                colocado = True
                break
        if not colocado:
            partes.append(list(filas))
            pesos_partes.append(peso_propio)
            blobs_partes.append(set(rep_claves))

    if len(partes) > MAX_PARTES:
        total = sum(tamanos.values())
        raise freno.Denied(
            f"El cambio ({total} bytes únicos) necesita {len(partes)} partes y el máximo es {MAX_PARTES}.",
            "demasiadas_partes",
        )

    for parte in partes:
        parte.sort(key=lambda f: f[0])
    partes.sort(key=lambda p: p[0][0])
    return partes


def _armar_diff(parte: list[list]) -> tuple[str, dict[str, str]]:
    """El diff de la parte, sin lo que `integridad.repetidas` omite."""
    omitidos = _cargar_integridad().repetidas(parte)
    trozos: list[str] = []
    for fila in parte:
        ruta = fila[0]
        if ruta in omitidos:
            trozos.append(f"# {ruta}: queda igual que {omitidos[ruta]} (omitido para no repetir)")
            continue
        datos = _diff(fila)
        trozos.append(datos.decode("utf-8", errors="replace").rstrip("\n"))
    return "\n\n".join(trozos) if trozos else "(sin diferencias de archivos en esta parte)", omitidos


def _no_vacio(valor) -> bool:
    return isinstance(valor, str) and bool(valor.strip())


def _linea_de_cita(blob: bytes, linea: int, cita: str) -> int | None:
    """La línea más cercana a `linea` donde está la cita, o None si no está en el archivo."""
    lineas = [l.rstrip("\r") for l in blob.decode("utf-8", errors="replace").splitlines()]
    cita_limpia = cita.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not cita_limpia:
        return None
    alto = cita_limpia.count("\n") + 1
    halladas = [i + 1 for i in range(len(lineas) - alto + 1)
                if cita_limpia in "\n".join(lineas[i:i + alto])]
    return min(halladas, key=lambda n: abs(n - linea), default=None)


def comprobar(respuesta, parte: list[list], requisitos: list[str], *,
              exigir_objetivo: bool = True,
              criticos_esperados: list[str] | None = None,
              contesta_criticos: bool = True,
              citables: dict[str, str] | None = None) -> list[str]:
    """Comprueba estructura, archivos, requisitos, citas y críticos de una parte.

    `citables` son los blobs de los archivos fuera de la parte que también se pueden citar. Si una
    cita está en otra línea, corrige `linea` en `respuesta`.
    """
    if not isinstance(respuesta, dict):
        return ["la respuesta no es un objeto JSON"]
    problemas: list[str] = []

    cc = respuesta.get("codigo_correcto")
    if (not isinstance(cc, dict)
            or cc.get("veredicto") not in VEREDICTOS_PREGUNTA
            or not _no_vacio(cc.get("motivo"))):
        problemas.append("falta un veredicto válido en codigo_correcto")

    so = respuesta.get("sirve_al_objetivo")
    permitidos_obj = VEREDICTOS_PREGUNTA if exigir_objetivo else VEREDICTOS_OBJETIVO
    if (not isinstance(so, dict)
            or so.get("veredicto") not in permitidos_obj
            or not _no_vacio(so.get("motivo"))):
        problemas.append("falta un veredicto válido en sirve_al_objetivo")

    if not _no_vacio(respuesta.get("resumen")):
        problemas.append("falta resumen no vacío")

    sin_hallazgos = respuesta.get("sin_hallazgos")
    hallazgos = respuesta.get("hallazgos")
    if not isinstance(sin_hallazgos, bool):
        problemas.append("falta el booleano sin_hallazgos")
    if not isinstance(hallazgos, list):
        problemas.append("hallazgos no es una lista")
        hallazgos = []
    elif isinstance(sin_hallazgos, bool):
        if sin_hallazgos and hallazgos:
            problemas.append("sin_hallazgos es true pero hallazgos no está vacío")
        if not sin_hallazgos and not hallazgos:
            problemas.append("sin_hallazgos es false pero hallazgos está vacío")

    archivos_vistos = respuesta.get("archivos_vistos")
    mapa_parte = {fila[0]: fila for fila in parte}
    if not isinstance(archivos_vistos, list) or not all(isinstance(a, str) for a in archivos_vistos):
        problemas.append("archivos_vistos no es una lista de rutas")
    else:
        vistos_set = set(archivos_vistos)
        for ruta in sorted(mapa_parte):
            if ruta not in vistos_set:
                problemas.append(f"archivo sin ver en archivos_vistos: {ruta}")

    reqs_resp = respuesta.get("requisitos")
    if not isinstance(reqs_resp, list):
        problemas.append("requisitos no es una lista")
    else:
        vistos_req: dict[str, str] = {}
        for idx, item in enumerate(reqs_resp, 1):
            if not isinstance(item, dict):
                problemas.append(f"requisito #{idx} no es un objeto")
                continue
            rid = item.get("id")
            ver = item.get("veredicto")
            mot = item.get("motivo")
            if not _no_vacio(rid) or ver not in VEREDICTOS_REQ or not _no_vacio(mot):
                problemas.append(f"requisito inválido: {rid!r}")
                continue
            if rid in vistos_req:
                problemas.append(f"requisito duplicado: {rid}")
            vistos_req[rid] = ver
        for req in requisitos:
            if req not in vistos_req:
                problemas.append(f"requisito sin veredicto: {req}")

    cache_blobs: dict[str, bytes] = {}
    for idx, h in enumerate(hallazgos, 1):
        if not isinstance(h, dict):
            problemas.append(f"hallazgo #{idx} no es un objeto")
            continue
        if h.get("severidad") not in SEVERIDADES:
            problemas.append(f"hallazgo #{idx} sin severidad válida")
        if h.get("certeza") not in CERTEZAS:
            problemas.append(f"hallazgo #{idx} sin certeza válida")
        linea = h.get("linea")
        if not isinstance(linea, int) or isinstance(linea, bool) or linea < 1:
            problemas.append(f"hallazgo #{idx} sin línea válida")
            linea = None
        for campo in CAMPOS_HALLAZGO_TEXTO:
            if not _no_vacio(h.get(campo)):
                problemas.append(f"hallazgo #{idx} sin {campo}")
        archivo = h.get("archivo")
        cita = h.get("cita")
        if not (_no_vacio(archivo) and _no_vacio(cita) and linea is not None):
            continue
        fila = mapa_parte.get(archivo)
        # En archivos borrados (nuevo is None) se verifica contra el blob de la base.
        oid = (_oid_real(fila[2]) or _oid_real(fila[1])) if fila else (citables or {}).get(archivo)
        if oid is None:
            problemas.append(f"hallazgo #{idx} cita un archivo que no está en el commit: {archivo}")
            continue
        if oid not in cache_blobs:
            try:
                cache_blobs[oid] = _leer_blob(oid)
            except (freno.Failed, OSError, subprocess.SubprocessError):
                problemas.append(f"hallazgo #{idx} no se pudo leer blob de {archivo}")
                continue
        hallada = _linea_de_cita(cache_blobs[oid], linea, cita)
        if hallada is None:
            problemas.append(f"hallazgo #{idx} cita que no está en {archivo}")
        else:
            h["linea"] = hallada

    criticos_resp = respuesta.get("criticos")
    if not isinstance(criticos_resp, list):
        problemas.append("criticos no es una lista")
    else:
        respondidos = set()
        for idx, item in enumerate(criticos_resp, 1):
            if (not isinstance(item, dict)
                    or not _no_vacio(item.get("id"))
                    or item.get("estado") not in ESTADOS_CRITICO
                    or not _no_vacio(item.get("evidencia"))):
                problemas.append(f"respuesta de crítico #{idx} inválida")
                continue
            if item["id"] in respondidos:
                problemas.append(f"crítico contestado dos veces: {item['id']}")
            respondidos.add(item["id"])
        if criticos_resp and not contesta_criticos:
            problemas.append("solo la parte 1 contesta los críticos")
        for cid in criticos_esperados or ():
            if cid not in respondidos:
                problemas.append(f"crítico abierto sin respuesta: {cid}")

    return problemas


def comprobar_conjunto(respuestas: list[dict], requisitos: list[str]) -> list[str]:
    """Verifica entre todas las partes que ningún REQ ni el objetivo queden sin evaluar."""
    if not respuestas:
        return ["no hubo respuestas de partes"]
    problemas: list[str] = []
    if not any(
        isinstance(r.get("sirve_al_objetivo"), dict)
        and r["sirve_al_objetivo"].get("veredicto") in VEREDICTOS_PREGUNTA
        for r in respuestas
    ):
        problemas.append("ninguna parte dio veredicto sobre sirve_al_objetivo")

    for req in requisitos:
        visto = False
        for r in respuestas:
            for item in r.get("requisitos") or []:
                if (isinstance(item, dict) and item.get("id") == req
                        and item.get("veredicto") in {"cumple", "no_cumple", "no_verificable"}):
                    visto = True
                    break
            if visto:
                break
        if not visto:
            problemas.append(f"requisito sin evaluar en ninguna parte: {req}")
    return problemas


def _config_limites(home: Path) -> list[str]:
    packages = json.dumps(str(home / ".codex" / "packages"))
    filesystem = f'{{":minimal"="read",":workspace_roots"="read",{packages}="read"}}'
    return [
        "-c", 'default_permissions="integridad"',
        "-c", f"permissions.integridad.filesystem={filesystem}",
        "-c", "project_doc_max_bytes=0",
        "-c", "features.apps=false",
        "-c", "features.plugins=false",
        "-c", 'approval_policy="never"',
    ]


def _comando_debug_prompt_input(*, home: Path | None = None) -> list[str]:
    base_home = Path.home() if home is None else home
    return [genai.PROVEEDOR_CODEX, "debug", "prompt-input", *_config_limites(base_home)]


def _comando_exec(copia: Path, esquema: Path, salida: Path, *, home: Path | None = None) -> list[str]:
    base_home = Path.home() if home is None else home
    return [
        genai.PROVEEDOR_CODEX, "exec",
        "-m", MODELO,
        "--effort", ESFUERZO,
        "--ignore-user-config",
        "--ephemeral",
        "--json",
        "--no-subagents",
        "--web-search", "disabled",
        "--skip-git-repo-check",
        *_config_limites(base_home),
        "-C", str(copia),
        "--output-schema", str(esquema),
        "-o", str(salida),
        "-",
    ]


def _apps_en_prompt_input(datos) -> list[str]:
    halladas: list[str] = []

    def visitar(nodo, ruta: str = "") -> None:
        if isinstance(nodo, dict):
            tipo = nodo.get("type")
            nombre = nodo.get("name")
            if isinstance(tipo, str) and tipo.lower() in {"app", "app_tool", "connector", "plugin"}:
                halladas.append(f"{ruta or 'item'}:{tipo}")
            if isinstance(nombre, str) and nombre.lower().startswith(PREFIJOS_APP):
                halladas.append(f"{ruta or 'tool'}:{nombre}")
            for k, v in nodo.items():
                if isinstance(k, str) and k.lower() in CLAVES_APPS and v:
                    halladas.append(f"{ruta}.{k}" if ruta else k)
                visitar(v, f"{ruta}.{k}" if ruta else str(k))
        elif isinstance(nodo, list):
            for i, elem in enumerate(nodo):
                visitar(elem, f"{ruta}[{i}]")
        elif isinstance(nodo, str):
            if APPS_TEXTO_RE.search(nodo):
                halladas.append(f"{ruta or 'texto'}:apps")

    visitar(datos)
    return halladas


def _numero_no_negativo(valor):
    if type(valor) in (int, float) and valor >= 0:
        return valor
    return None


def _es_llamada_app(evento: dict) -> bool:
    tipo_ev = str(evento.get("type") or "").lower()
    if tipo_ev in TIPOS_PROHIBIDOS:
        return True
    item = evento.get("item")
    if isinstance(item, dict):
        tipo_item = str(item.get("type") or "").lower()
        if tipo_item in TIPOS_PROHIBIDOS:
            return True
        for campo in ("server", "app", "tool", "name"):
            val = item.get(campo)
            if isinstance(val, str) and (val.lower() in {"apps", "app", "plugin", "plugins", "connector"}
                                         or val.lower().startswith(PREFIJOS_APP)):
                return True
    return False


def _analizar_eventos_codex(salida_jsonl: str) -> dict:
    entrada = cache = salida = 0
    vio_turn_completed = False
    turn_failed = False
    error_sin_cierre = False
    app_usada = False
    json_invalido = False
    ultima_respuesta = None
    error_texto = ""

    for linea in salida_jsonl.splitlines():
        if not linea.strip():
            continue
        try:
            evento = json.loads(linea)
        except ValueError:
            json_invalido = True
            continue
        if not isinstance(evento, dict):
            json_invalido = True
            continue
        if _es_llamada_app(evento):
            app_usada = True
        tipo = evento.get("type")
        if tipo == "turn.completed":
            vio_turn_completed = True
            # Codex emite `error` en cada reintento de conexión y el turno puede completarse igual.
            error_sin_cierre = False
            uso = evento.get("usage")
            if isinstance(uso, dict):
                for campo, valor in (("input_tokens", "entrada"), ("cached_input_tokens", "cache"),
                                     ("output_tokens", "salida")):
                    n = uso.get(campo)
                    if isinstance(n, int) and not isinstance(n, bool):
                        if valor == "entrada":
                            entrada += n
                        elif valor == "cache":
                            cache += n
                        else:
                            salida += n
        elif tipo in {"turn.failed", "error"}:
            if tipo == "error":
                error_sin_cierre = True
            else:
                turn_failed = True
            msg = evento.get("message") or (evento.get("error") or {}).get("message")
            if isinstance(msg, str) and msg:
                error_texto = msg
        elif tipo == "item.completed":
            item = evento.get("item")
            if isinstance(item, dict) and item.get("type") == "agent_message":
                txt = item.get("text")
                if isinstance(txt, str):
                    ultima_respuesta = txt

    return {
        "entrada": entrada,
        "cache": cache,
        "salida": salida,
        "vio_turn_completed": vio_turn_completed,
        "turn_failed": turn_failed or error_sin_cierre,
        "app_usada": app_usada,
        "json_invalido": json_invalido,
        "ultima_respuesta": ultima_respuesta,
        "error_texto": error_texto,
    }


def _binario_de_repartir(nombre: str) -> str | None:
    en_path = shutil.which(nombre)
    if en_path:
        return en_path
    hermano = SCRIPTS_DIR.parents[1] / "repartir" / "scripts" / nombre
    if hermano.is_file():
        return str(hermano)
    return None


def _error_reserva(motivo: str, stderr) -> tuple[str, None, dict]:
    dicho = _stderr(stderr)
    return "error", None, {"motivo": _con_stderr(motivo, dicho), "detalle": dicho}


def _reservar_cuota(proyecto: Path) -> tuple[str, dict | None, dict]:
    """Devuelve (estado, reserva_o_none, detalle).

    estado: 'ok' | 'sin_cuota' | 'error'.
    """
    ejecutable = _binario_de_repartir("repartir")
    if not ejecutable:
        return "error", None, {"motivo": "No se encontró el comando repartir."}
    try:
        proc = subprocess.run(
            [ejecutable, "reservar", "--para", "integridad", "--proyecto", str(proyecto), "--json"],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=REPARTIR_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return _error_reserva(f"No se pudo ejecutar repartir reservar: {_causa(error)}",
                              getattr(error, "stderr", None))

    if proc.returncode == 2 or "invalid choice" in (proc.stderr or "").lower():
        return _error_reserva("El repartir instalado no tiene los comandos reservar/cerrar.", proc.stderr)
    try:
        datos = json.loads(proc.stdout) if proc.stdout.strip() else {}
    except ValueError:
        return _error_reserva("repartir reservar devolvió JSON inválido.", proc.stderr)
    if not isinstance(datos, dict):
        return _error_reserva("repartir reservar devolvió una respuesta inesperada.", proc.stderr)

    if proc.returncode == 3:
        renueva = datos.get("renueva")
        if isinstance(renueva, dict) and renueva.get("hora"):
            motivo = f"sin cuota ({renueva.get('bolsa', genai.PROVEEDOR_CODEX)}); renueva {renueva['hora']}"
        else:
            motivo = datos.get("mensaje") or datos.get("codigo") or "sin cuota disponible"
        return "sin_cuota", None, {"motivo": motivo, "codigo": datos.get("codigo") or "sin_cuota"}

    if proc.returncode != 0 or datos.get("ok") is not True or not _no_vacio(datos.get("id")):
        motivo = datos.get("mensaje") or f"repartir reservar salió {proc.returncode}"
        return _error_reserva(motivo, proc.stderr)

    return "ok", {"id": datos["id"], "ejecutable": ejecutable}, {}


def _cerrar_cuota(reserva: dict, resultado: str) -> None:
    try:
        proc = subprocess.run(
            [reserva["ejecutable"], "cerrar", "--id", reserva["id"], "--resultado", resultado, "--json"],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=REPARTIR_TIMEOUT,
        )
        if proc.returncode != 0:
            dicho = _stderr(proc.stderr)
            _evento("ERROR", "cerrar_cuota", f"exit_{proc.returncode}", id=reserva["id"], resultado=resultado,
                    **({"detalle": dicho} if dicho else {}))
    except (OSError, subprocess.SubprocessError) as error:
        dicho = _stderr(getattr(error, "stderr", None))
        _evento("ERROR", "cerrar_cuota", type(error).__name__, id=reserva["id"], resultado=resultado,
                **({"detalle": dicho} if dicho else {}))


def _leer_cuota(momento: str) -> dict | None:
    """Cuota libre de Codex, `{"5h", "semana"}`; si no se pudo leer avisa y da None, sin frenar la revisión."""
    ejecutable = _binario_de_repartir("leer-cuotas")
    codigo = "sin_comando"
    if ejecutable:
        try:
            proc = subprocess.run([ejecutable, "--solo", genai.PROVEEDOR_CODEX], stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, timeout=REPARTIR_TIMEOUT)
            datos = json.loads(proc.stdout)
            if proc.returncode == 0 and datos["codigo"] == "ok":
                libre = {nombre: _numero_no_negativo(datos["ventanas"].get(nombre, {}).get("libre"))
                         for nombre in ("5h", "semana")}
                if any(valor is not None for valor in libre.values()):
                    return libre
            dicho = str(datos["codigo"])
            codigo = dicho if dicho != "ok" and re.fullmatch(r"[a-z_]{1,40}", dicho) else "respuesta_invalida"
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, AttributeError) as error:
            codigo = type(error).__name__
    _evento("WARNING", "leer_cuota", codigo, momento=momento)
    return None


def _leer_ci(commit: str, cwd: Path, fallas: list | None = None) -> str:
    """El CI para el pedido; si no se pudo leer, suma a `fallas` el código de por qué."""
    fallas = [] if fallas is None else fallas
    gh_bin = shutil.which("gh")
    if not gh_bin:
        fallas.append("gh_ausente")
        return "sin CI (no se encontró gh)"
    try:
        proc = subprocess.run(
            [gh_bin, "run", "list", "--commit", commit, "--json", "name,status,conclusion,url,workflowName"],
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=GH_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError) as error:
        fallas.append("gh_sin_ejecutar")
        return f"sin CI (no se pudo leer: {_causa(error)})"
    if proc.returncode != 0:
        fallas.append("gh_fallo")
        return f"sin CI (no se pudo leer: gh salió {proc.returncode})"
    try:
        runs = json.loads(proc.stdout)
    except ValueError:
        fallas.append("gh_json_invalido")
        return "sin CI (no se pudo leer: JSON inválido de gh)"
    if not isinstance(runs, list):
        fallas.append("gh_json_invalido")
        return "sin CI (no se pudo leer: respuesta inesperada de gh)"
    lineas = []
    for run in runs:
        if not isinstance(run, dict):
            continue
        nombre = run.get("workflowName") or run.get("name") or "workflow"
        estado = run.get("status") or "desconocido"
        conclusion = run.get("conclusion") or "-"
        url = run.get("url") or ""
        lineas.append(f"- {nombre}: {estado} / {conclusion} {url}".strip())
    return "\n".join(lineas) if lineas else "sin CI (no hay corridas para este commit)"


def _leer_house_rules(home: Path | None = None, fallas: list | None = None) -> str:
    base_home = Path.home() if home is None else home
    try:
        texto = (base_home / ".claude" / "HOUSE-RULES.md").read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError) as error:
        if fallas is not None:
            fallas.append("house_rules_ilegibles")
        return f"sin House Rules: no se pudo leer ~/.claude/HOUSE-RULES.md ({_causa(error)})"
    return texto or "sin House Rules: ~/.claude/HOUSE-RULES.md está vacío"


def _delimitar(texto: str, lengua: str = "") -> str:
    # Más comillas que cualquier tanda del contenido: así el contenido no puede cerrar el bloque.
    marca = "`" * max([3, *(len(tanda) + 1 for tanda in re.findall("`+", texto))])
    return f"{marca}{lengua}\n{texto}\n{marca}"


def _armar_pedido(*, contexto: str, es_parte_objetivo: bool, lista_completa: list[list],
                  parte: list[list], omitidos: dict[str, str], reqs: list[str], diff_texto: str,
                  artefactos: str, criticos_texto: str, house_rules: str, ci_texto: str,
                  afirmaciones: str) -> str:
    plantilla = PEDIDO_PATH.read_text(encoding="utf-8")
    en_parte = {fila[0] for fila in parte}
    lineas_lista = []
    for ruta, ant, nue in lista_completa:
        marcas = []
        if ruta in en_parte:
            marcas.append("en esta parte")
        if ruta in omitidos:
            marcas.append(f"diff omitido: queda igual que {omitidos[ruta]}")
        sufijo = f" ({', '.join(marcas)})" if marcas else ""
        lineas_lista.append(f"- `{ruta}`: {ant or 'null'} -> {nue or 'null'}{sufijo}")
    alcance_obj = (
        "En esta parte debés responder `si`, `no` o `indeterminado`."
        if es_parte_objetivo
        else "Si el objetivo no puede juzgarse con esta parte, podés responder `fuera_de_esta_parte`."
    )
    alcance_reqs = (
        "Evaluá todos los requisitos contra la copia entera, no solo contra el diff de esta parte: "
        "respondé `cumple`, `no_cumple` o, si no alcanza para juzgarlo, `no_verificable`; "
        "no uses `fuera_de_esta_parte`."
        if es_parte_objetivo
        else "Admitís `fuera_de_esta_parte` si el requisito no corresponde a los archivos de esta parte."
    )
    reemplazos = {
        "{{ALCANCE_REQUISITOS}}": alcance_reqs,
        "{{CONTEXTO}}": contexto,
        "{{ALCANCE_OBJETIVO}}": alcance_obj,
        "{{LISTA_CAMBIOS}}": "\n".join(lineas_lista) if lineas_lista else "(sin cambios)",
        "{{ARCHIVOS_PARTE}}": "\n".join(f"- `{f[0]}`" for f in parte) if parte else "(sin archivos nuevos en esta parte)",
        "{{REQUISITOS_IDS}}": "\n".join(f"- {r}" for r in reqs) if reqs else "(ningún REQ listado)",
        "{{DIFF}}": _delimitar(diff_texto, "diff"),
        "{{ARTEFACTOS_INTENT}}": artefactos,
        "{{CRITICOS_ABIERTOS}}": criticos_texto,
        "{{HOUSE_RULES}}": house_rules,
        "{{CI}}": ci_texto,
        "{{AFIRMACIONES_IMPLEMENTADOR}}": _delimitar(afirmaciones),
    }
    return re.sub("|".join(map(re.escape, reemplazos)), lambda m: reemplazos[m[0]], plantilla)


def _leer_archivo_commit(commit: str, ruta: str) -> str:
    res = freno.git_result("show", f"{commit}:{ruta}", timeout=30)
    if res.returncode != 0:
        dicho = _stderr(res.stderr)
        raise freno.Failed(_con_stderr(f"No se pudo leer {ruta} en {commit[:12]}", dicho),
                           "artefacto_ilegible", res.returncode, dicho)
    return res.stdout.decode("utf-8", errors="replace")


def _extraer_artefactos_y_reqs(commit: str, intents: list[str]) -> tuple[str, list[str], str]:
    bloques_aprobados: list[str] = []
    bloques_avance: list[str] = []
    reqs: list[str] = []
    vistos_req: set[str] = set()

    for carpeta in intents:
        res = _git("ls-tree", "-r", "--name-only", "-z", commit, "--", carpeta)
        if os.fsencode(f"{carpeta}/intent.md") not in res.split(b"\0"):
            archivada = f"intent/archivo/{PurePosixPath(carpeta).name}"
            alterna = _git("ls-tree", "-r", "--name-only", "-z", commit, "--", archivada)
            if alterna:
                carpeta, res = archivada, alterna
        rutas = sorted(os.fsdecode(r) for r in res.split(b"\0") if r)
        for ruta in rutas:
            nombre = PurePosixPath(ruta).name
            rel = ruta[len(carpeta) + 1:] if ruta.startswith(carpeta + "/") else ruta
            if nombre == "avance.md":
                bloques_avance.append(f"### {ruta}\n{_leer_archivo_commit(commit, ruta).strip()}")
                continue
            es_artefacto = (
                nombre in {"intent.md", "spec.md"}
                or (nombre.startswith("plan") and nombre.endswith(".md"))
                or rel.startswith("decisiones/")
            )
            if not es_artefacto:
                continue
            contenido = _leer_archivo_commit(commit, ruta)
            bloques_aprobados.append(f"### {ruta}\n{contenido.strip()}")
            if nombre == "spec.md":
                for match in REQ_RE.findall(contenido):
                    if match not in vistos_req:
                        vistos_req.add(match)
                        reqs.append(match)

    artefactos_txt = "\n\n".join(bloques_aprobados) if bloques_aprobados else "(sin artefactos de intent)"
    avance_txt = "\n\n".join(bloques_avance)
    return artefactos_txt, reqs, avance_txt


def _leer_pedido_orca(pedido: str) -> str:
    if not MSG_RE.fullmatch(pedido):
        raise freno.Denied(f"Identificador de pedido inválido: {pedido}", "pedido_invalido")
    estado = control._cargar_estado()
    try:
        mail = estado.inbox()
    except (estado.ReadError, OSError, subprocess.SubprocessError, ValueError) as error:
        raise freno.Failed(f"No se pudo leer el pedido {pedido} desde Orca: {_causa(error)}", "orca_ilegible") from error
    encontrados = [m for m in mail if m.get("id") == pedido]
    if len(encontrados) != 1:
        raise freno.Denied(f"No se encontró el mensaje {pedido} en el buzón de Orca.", "pedido_no_encontrado")
    msg = encontrados[0]
    return f"### Pedido {pedido}\nAsunto: {msg.get('subject', '')}\n\n{msg.get('body', '')}"


def _mensajes_commit(base: str, commit: str) -> str:
    salida = _git("log", "--format=%H%n%s%n%b%n---", f"{base}..{commit}").decode("utf-8", errors="replace").strip()
    return salida or "(sin mensajes de commit)"


def _extraer_archivo_tar(commit: str, destino: Path) -> None:
    """Escribe en `destino` el árbol del commit tal cual.

    Sin `git archive`: sus atributos sacan o cambian archivos y sus enlaces absolutos no se extraen.
    """
    with _comprobando("No se pudo copiar el commit"):
        entradas = freno.tree(commit)
        for ruta, (modo, _) in entradas.items():
            if any(parte in {"", ".", "..", ".git"} for parte in ruta.split("/")):
                raise freno.Failed("El commit trae una ruta que no se puede copiar", "ruta_invalida")
            (destino / ruta if modo == "160000" else (destino / ruta).parent).mkdir(parents=True, exist_ok=True)
        # Los enlaces al final: así ninguna escritura pasa por uno.
        blobs = sorted((modo == "120000", ruta, modo, oid)
                       for ruta, (modo, oid) in entradas.items() if modo != "160000")
        proc = subprocess.run([freno.real("git"), "cat-file", "--batch"],
                              input="".join(f"{oid}\n" for *_, oid in blobs).encode(),
                              capture_output=True, timeout=120)
        if proc.returncode:
            raise freno.Failed("No se pudo comprobar Git: cat-file", "git_cat-file", proc.returncode,
                               freno.safe_output(proc.stderr))
        salida = io.BytesIO(proc.stdout)
        for enlace, ruta, modo, _ in blobs:
            cabecera = salida.readline().split()
            if len(cabecera) != 3 or cabecera[1] != b"blob":
                raise freno.Failed("No se pudo leer un blob del commit", "git_cat-file")
            datos = salida.read(int(cabecera[2]))
            salida.read(1)
            if enlace:
                os.symlink(datos, os.fsencode(destino / ruta))
                continue
            with open(destino / ruta, "xb") as archivo:
                archivo.write(datos)
            (destino / ruta).chmod(0o755 if modo == "100755" else 0o644)


def _ruta_candado(carpeta_ctrl: Path, rama: str) -> Path:
    nombre = hashlib.sha256(rama.encode("utf-8")).hexdigest() + ".lock"
    return carpeta_ctrl / "integridad-locks" / nombre


def en_curso(carpeta_ctrl: Path, rama: str) -> bool:
    """El archivo sobrevive a la corrida, el bloqueo del proceso no."""
    try:
        archivo = _ruta_candado(carpeta_ctrl, rama).open("rb")
    except FileNotFoundError:
        return False
    with archivo:
        try:
            fcntl.flock(archivo, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
        return False


@contextmanager
def _candado_rama(carpeta_ctrl: Path, rama: str):
    ruta_lock = _ruta_candado(carpeta_ctrl, rama)
    ruta_lock.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(ruta_lock, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise freno.Denied(
                f"Ya hay una revisión de integridad corriendo sobre la rama {rama}.",
                "corrida_en_curso",
            ) from error
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def _guardar_respuesta(carpeta_ctrl: Path, revision_id: str, datos: dict) -> None:
    carpeta_resp = carpeta_ctrl / "integridad"
    carpeta_resp.mkdir(parents=True, exist_ok=True)
    destino = carpeta_ctrl / "integridad" / f"{revision_id}.json"
    contenido = (json.dumps(datos, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    fd, tmp_path = tempfile.mkstemp(prefix=f".{revision_id}-", suffix=".tmp", dir=carpeta_resp)
    try:
        view = memoryview(contenido)
        while view:
            n = os.write(fd, view)
            if n <= 0:
                raise OSError("escritura interrumpida")
            view = view[n:]
        os.fsync(fd)
        os.close(fd)
        os.replace(tmp_path, destino)
    except BaseException:
        try:
            os.close(fd)
        except OSError:
            pass
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def _antecesor(commit: str, de: str) -> bool:
    return freno.exists(commit + "^{commit}") and freno.ancestor(commit, de)


def _ultima_pasada_activa(eventos: list[dict], base: str, intent_sel: str | None,
                          rutas_actuales: set[str], sigue_la_historia) -> dict | None:
    """La última completa del mismo cambio, si su commit todavía no entró en la principal.

    "Entró" es por historia o por contenido (`_entro`). En un suelto compartir un archivo no alcanza:
    `sigue_la_historia(commit)` descarta otra rama.
    """
    for ev in reversed(eventos):
        if ev.get("evento") != "revision" or ev.get("resultado") != "completa" or ev.get("intent") != intent_sel:
            continue
        if intent_sel is None and not (rutas_actuales & {fila[0] for fila in ev["lista"]}
                                       and sigue_la_historia(ev["commit"])):
            continue
        return None if _entro(ev, base) else ev
    return None


def _entro(rev: dict, principal: str) -> bool:
    """Si lo revisado ya está en la principal, como commit o como contenido (squash)."""
    if _antecesor(rev["commit"], principal):
        return True
    if not rev["lista"] or not freno.exists(rev["base"] + "^{commit}"):
        return False
    for commit in _git("rev-list", "--first-parent", f"{rev['base']}..{principal}").decode().split():
        arbol = freno.tree(commit)
        if all((arbol.get(ruta) or (None, None))[1] == nuevo for ruta, _, nuevo in rev["lista"]):
            return True
    return False


def _recibo_vigente(eventos: list[dict], integridad, base: str, commit: str, intent_sel: str | None,
                    req_huella: str) -> dict | None:
    """La revisión completa que ya cubre lo que entra, aunque el modo esté apagado."""
    for idx in range(len(eventos) - 1, -1, -1):
        ev = eventos[idx]
        if (ev.get("evento") != "revision" or ev.get("resultado") != "completa"
                or ev.get("intent") != intent_sel or ev.get("requisitos") != req_huella):
            continue
        aplazado_despues = [fila for posterior in eventos[idx + 1:]
                            if posterior.get("evento") == "aplazo" and posterior.get("intent") == intent_sel
                            for fila in posterior["lista"]]
        if (all(fila in ev["lista"] for fila in aplazado_despues)
                and ev["lista"] == integridad.a_revisar(base, commit, intent=intent_sel, eventos=eventos[:idx])):
            return ev
    return None


def _calcular_diferencia(prev_lista: list[list], lista_completa: list[list],
                         arbol: dict[str, str]) -> list[list]:
    prev_por_ruta = {fila[0]: (fila[1], fila[2]) for fila in prev_lista}
    delta = []
    for ruta, ant, nue in lista_completa:
        if ruta not in prev_por_ruta:
            delta.append([ruta, ant, nue])
        elif prev_por_ruta[ruta][1] != nue:
            delta.append([ruta, prev_por_ruta[ruta][1], nue])
    actuales = {fila[0] for fila in lista_completa}
    for ruta, (_, revisado) in prev_por_ruta.items():
        # Si salió de la lista con el contenido revisado intacto, ya entró: no hay nada que releer.
        if ruta not in actuales and arbol.get(ruta) != revisado:
            delta.append([ruta, revisado, arbol.get(ruta)])
    return delta


def _criticos_y_replicas(eventos: list[dict], integridad, intent_sel: str | None,
                         rutas: set[str], alc: dict, commit: str) -> tuple[list[dict], dict[str, list[dict]]]:
    mapa_criticos = integridad.criticos(eventos)
    replicas: dict[str, list[dict]] = defaultdict(list)
    for ev in eventos:
        if ev.get("evento") == "replica":
            cid = ev.get("critico")
            if isinstance(cid, str):
                replicas[cid].append(ev)
    propios = [crit for _, crit in sorted(mapa_criticos.items())
               if crit.get("estado") == "abierto" and intent_sel is not None and crit.get("intent") == intent_sel]
    # Como la puerta: un suelto abierto también frena el cierre de un intent.
    abiertos = sorted(propios + integridad.sueltos_abiertos(alc, rutas, commit, eventos, commit=commit),
                      key=lambda c: c["id"])
    return abiertos, replicas


def _formatear_criticos(abiertos: list[dict], replicas: dict[str, list[dict]]) -> str:
    if not abiertos:
        return "ninguno"
    bloques = []
    for c in abiertos:
        cid = c["id"]
        bloque = [
            f"- **{cid}** (`{c.get('ruta')}:{c.get('linea')}`): {c.get('titulo')}",
        ]
        for rep in replicas.get(cid, []):
            bloque.append(
                f"  - Réplica del worker `{rep.get('worker')}`: {rep.get('evidencia')}"
            )
        bloques.append("\n".join(bloque))
    return "\n".join(bloques)


def _correr_debug_prompt_input(copia: Path) -> tuple[bool, str, str]:
    cmd = _comando_debug_prompt_input()
    try:
        proc = subprocess.run(
            cmd,
            cwd=copia,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=DEBUG_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError) as error:
        dicho = _stderr(getattr(error, "stderr", None))
        return False, _con_stderr(f"no se pudo ejecutar codex debug prompt-input: {_causa(error)}", dicho), dicho
    if proc.returncode != 0:
        dicho = _stderr(proc.stderr)
        return False, _con_stderr(f"codex debug prompt-input salió {proc.returncode}", dicho), dicho
    try:
        datos = json.loads(proc.stdout)
    except ValueError:
        dicho = _stderr(proc.stderr)
        return False, _con_stderr("codex debug prompt-input devolvió JSON inválido", dicho), dicho
    apps = _apps_en_prompt_input(datos)
    if apps:
        return False, f"codex debug prompt-input listó apps no permitidas: {', '.join(apps[:5])}", ""
    return True, "", ""


def _sesiones_codex() -> dict[str, int]:
    """Fecha de cada archivo de sesión de Codex; no se lee ninguno."""
    def avisar(error: OSError) -> None:
        if not isinstance(error, FileNotFoundError):
            _evento("WARNING", "mirar sesiones de codex", type(error).__name__)

    fechas = {}
    for carpeta, _, nombres in os.walk(Path.home() / ".codex" / "sessions", onerror=avisar):
        for nombre in nombres:
            ruta = os.path.join(carpeta, nombre)
            try:
                fechas[ruta] = os.stat(ruta).st_mtime_ns
            except OSError as error:
                avisar(error)
    return fechas


def _consumo_vacio() -> dict:
    return {
        "entrada": 0,
        "cache": 0,
        "salida": 0,
        "antes": None,
        "despues": None,
        "cortada": False,
        "otra_sesion": False,
    }


def _correr_parte(copia: Path, esquema: Path, prompt: str, *,
                  timeout: int = CODEX_TIMEOUT) -> tuple[str, dict | None, dict, str]:
    """Ejecuta `codex exec` para una parte.

    Devuelve (estado, respuesta_dict_o_none, info_eventos, motivo).
    estado: 'ok' | 'incompleta' | 'fallida'.
    """
    with tempfile.NamedTemporaryFile(prefix="supervisar-salida-", suffix=".json", delete=False) as tf:
        salida_path = Path(tf.name)
    try:
        cmd = _comando_exec(copia, esquema, salida_path)
        try:
            proc = subprocess.run(
                cmd,
                cwd=copia,
                input=prompt,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as error:
            dicho = _stderr(error.stderr)
            return "fallida", None, {"entrada": 0, "cache": 0, "salida": 0, "despues": None, "stderr": dicho,
                                     "cortada": True, "app_usada": False}, \
                _con_stderr("codex exec excedió el tiempo máximo", dicho)
        except (OSError, subprocess.SubprocessError) as error:
            return "fallida", None, {"entrada": 0, "cache": 0, "salida": 0, "despues": None,
                                     "cortada": True, "app_usada": False}, f"codex exec falló: {_causa(error)}"

        info = _analizar_eventos_codex(proc.stdout or "")
        info["cortada"] = proc.returncode != 0 or info["turn_failed"] or not info["vio_turn_completed"]
        if info["app_usada"]:
            return "fallida", None, info, "se detectó una llamada a app/plugin no permitida"
        if proc.returncode != 0 or info["turn_failed"]:
            info["stderr"] = _stderr(proc.stderr)
            motivo = info["error_texto"] or f"codex exec salió {proc.returncode}"
            return "fallida", None, info, _con_stderr(motivo, info["stderr"])

        texto_resp = ""
        ilegible = ""
        try:
            if salida_path.is_file():
                texto_resp = salida_path.read_text(encoding="utf-8")
        except OSError as error:
            # Sigue con la última respuesta del flujo --json; sin ella, la causa va en el motivo.
            ilegible = _causa(error)
            _evento("WARNING", "leer la respuesta de codex", type(error).__name__, causa=ilegible)
        if not texto_resp.strip() and info["ultima_respuesta"]:
            texto_resp = info["ultima_respuesta"]
        info["texto"] = texto_resp
        if not texto_resp.strip():
            info["stderr"] = _stderr(proc.stderr)
            motivo = "codex exec no devolvió respuesta"
            if ilegible:
                motivo += f" (no se pudo leer la salida: {ilegible})"
            return "incompleta", None, info, _con_stderr(motivo, info["stderr"])
        try:
            resp = json.loads(texto_resp)
        except ValueError:
            return "incompleta", None, info, "la respuesta JSON de Codex está cortada o es inválida"
        if not isinstance(resp, dict):
            return "incompleta", None, info, "la respuesta de Codex no es un objeto JSON"
        if info["json_invalido"]:
            return "incompleta", resp, info, "el flujo --json tuvo líneas inválidas"
        if not info["vio_turn_completed"]:
            return "incompleta", resp, info, "la corrida de Codex se cortó sin turn.completed"
        return "ok", resp, info, ""
    finally:
        try:
            salida_path.unlink(missing_ok=True)
        except OSError:
            pass


def _anotar_revision(integridad, *, revision_id: str, intent_sel: str | None, base: str,
                     commit: str, lista: list[list], req_huella: str, pasada: int,
                     num_partes: int, resultado: str, motivo: str, consumo: dict) -> None:
    consumo_reg = {
        "entrada": consumo.get("entrada", 0),
        "cache": consumo.get("cache", 0),
        "salida": consumo.get("salida", 0),
        "antes": consumo.get("antes"),
        "despues": consumo.get("despues"),
        "cortada": bool(consumo.get("cortada")),
        "otra_sesion": bool(consumo.get("otra_sesion")),
    }
    integridad.anotar({
        "evento": "revision",
        "id": revision_id,
        "intent": intent_sel,
        "base": base,
        "commit": commit,
        "lista": lista,
        "requisitos": req_huella,
        "pasada": pasada,
        "partes": num_partes,
        "resultado": resultado,
        "motivo": motivo,
        "consumo": consumo_reg,
    })


def _reanotar_aplazos(integridad, desde: int, revision_id: str, intent_sel: str, lista: list[list]) -> None:
    """Un aplazo anotado durante la corrida quedaría cubierto por ruta sin que Codex viera su contenido."""
    eventos = integridad.leer()
    hasta = next(i for i, ev in enumerate(eventos) if ev["evento"] == "revision" and ev["id"] == revision_id)
    revisadas = {tuple(fila) for fila in lista}
    for ev in eventos[desde:hasta]:
        if ev["evento"] != "aplazo" or ev["intent"] != intent_sel:
            continue
        filas = [fila for fila in ev["lista"] if tuple(fila) not in revisadas]
        if filas:
            integridad.anotar({"evento": "aplazo", "intent": intent_sel, "lista": filas,
                               "bytes": integridad.tamano(filas), "por": ev["por"]})


def ejecutar(proyecto: Path, *, commit: str, partes: list, armar_prompt, reqs_ids: list[str],
             citables: dict[str, str], abiertos: list[dict] = (), replicas: dict | None = None,
             preparar=None) -> dict:
    """Reserva una vez por parte, las corre sobre una copia de `commit` y cierra siempre las reservas.

    Es lo que comparten `correr` y el ensayo: límites, comprobación y cuota. No escribe el registro.
    Si una reserva no sale, no llama a Codex y devuelve `estado` `sin_cuota` o `cuota_error`, con
    lo que dijo `repartir` en `reserva`.
    """
    replicas = replicas or {}
    consumo = _consumo_vacio()
    reservas: list[dict] = []
    arrancadas = 0
    # Mientras se reserva o se cierra, una señal se guarda: cortar ahí dejaría una reserva abierta.
    diferir = True
    cortes: list[int] = []
    respuestas: list[dict] = []
    comprobadas: list[dict] = []
    problemas_total: list[str] = []
    estado_final = "fallida"
    motivo_final = "revisión interrumpida"

    prev_sigterm = signal.getsignal(signal.SIGTERM)
    prev_sigint = signal.getsignal(signal.SIGINT)

    def _manejar_senal(sig, _frame):
        if diferir:
            cortes.append(sig)
            return
        raise _Interrupcion(sig)

    signal.signal(signal.SIGTERM, _manejar_senal)
    signal.signal(signal.SIGINT, _manejar_senal)
    prev_sighup = signal.getsignal(signal.SIGHUP)
    # Ignorada (`nohup`) es un pedido de seguir aunque se cierre la terminal.
    if prev_sighup != signal.SIG_IGN:
        signal.signal(signal.SIGHUP, _manejar_senal)
    texto_sin_leer = ""
    dicho = ""
    try:
        for _ in partes:
            estado_res, reserva, detalle_res = _reservar_cuota(proyecto)
            if estado_res != "ok":
                return {"estado": "sin_cuota" if estado_res == "sin_cuota" else "cuota_error",
                        "reserva": detalle_res}
            reservas.append(reserva)
            if cortes:
                break
        diferir = False
        if cortes:
            raise _Interrupcion(cortes[0])
        with tempfile.TemporaryDirectory(prefix="supervisar-integridad-") as tmpdir:
            copia = Path(tmpdir)
            _extraer_archivo_tar(commit, copia)
            if preparar is not None:
                preparar(copia)
            ok_debug, motivo_debug, dicho = _correr_debug_prompt_input(copia)
            if not ok_debug:
                estado_final = "fallida"
                motivo_final = motivo_debug
            else:
                criticos_texto = _formatear_criticos(abiertos, replicas)
                abiertos_ids = [c["id"] for c in abiertos]
                todo_ok = True
                hubo_incompleta = False
                for idx, parte in enumerate(partes, 1):
                    diff_texto, omitidos = _armar_diff(parte)
                    prompt = armar_prompt(parte, idx, diff_texto, omitidos, (
                        criticos_texto if idx == 1 or not abiertos else
                        f"{criticos_texto}\n\nLos contesta la parte 1: acá devolvé `criticos: []`."))
                    if not arrancadas:
                        consumo["antes"] = _leer_cuota("antes")
                        # Después de la lectura: lo que ella escriba no es otra sesión.
                        sesiones_antes = _sesiones_codex()
                    arrancadas = idx
                    est_parte, resp, info, mot_parte = _correr_parte(copia, ESQUEMA_PATH, prompt)
                    consumo["entrada"] += info.get("entrada", 0)
                    consumo["cache"] += info.get("cache", 0)
                    consumo["salida"] += info.get("salida", 0)
                    if info.get("cortada"):
                        consumo["cortada"] = True
                    dicho = info.get("stderr", "")
                    if est_parte == "fallida":
                        todo_ok = False
                        estado_final = "fallida"
                        motivo_final = mot_parte
                        break
                    if est_parte == "incompleta":
                        todo_ok = False
                        hubo_incompleta = True
                        problemas_total.append(mot_parte)
                        if resp is not None:
                            respuestas.append(resp)
                        else:
                            texto_sin_leer = info.get("texto", "")
                        break
                    assert resp is not None
                    problemas = comprobar(
                        resp,
                        parte,
                        reqs_ids,
                        exigir_objetivo=False,
                        criticos_esperados=abiertos_ids if idx == 1 else None,
                        contesta_criticos=idx == 1 or not abiertos,
                        citables=citables,
                    )
                    if problemas:
                        todo_ok = False
                        hubo_incompleta = True
                        problemas_total.extend(problemas)
                        respuestas.append(resp)
                        break
                    respuestas.append(resp)
                    comprobadas.append(resp)

                if todo_ok:
                    problemas_conj = comprobar_conjunto(respuestas, reqs_ids)
                    if problemas_conj:
                        hubo_incompleta = True
                        problemas_total.extend(problemas_conj)
                        estado_final = "incompleta"
                        motivo_final = "; ".join(problemas_total)
                    else:
                        estado_final = "completa"
                        motivo_final = "ok"
                elif hubo_incompleta:
                    estado_final = "incompleta"
                    motivo_final = "; ".join(problemas_total)
    except _Interrupcion as interrupcion:
        consumo["cortada"] = True
        estado_final = "fallida"
        motivo_final = f"interrumpida por señal {interrupcion.senal}"
    except Exception as error:
        # Lo que sea (disco, tar, git): la corrida tiene que quedar anotada y la reserva cerrada.
        estado_final = "fallida"
        motivo_final = str(error) if isinstance(error, freno.Denied) else _causa(error)
    finally:
        # Con las señales todavía atrapadas: un segundo corte no deja una reserva abierta.
        try:
            if arrancadas:
                consumo["otra_sesion"] = any(
                    sesiones_antes.get(ruta) != fecha for ruta, fecha in _sesiones_codex().items())
                consumo["despues"] = _leer_cuota("despues")
        except _Interrupcion:
            _evento("WARNING", "leer_cuota", "interrumpida", momento="despues")
        diferir = True
        for numero, reserva in enumerate(reservas, 1):
            _cerrar_cuota(reserva, "terminada" if numero <= arrancadas else "anulada")
        signal.signal(signal.SIGTERM, prev_sigterm)
        signal.signal(signal.SIGINT, prev_sigint)
        signal.signal(signal.SIGHUP, prev_sighup)
    return {"consumo": consumo, "respuestas": respuestas, "problemas": problemas_total,
            "lanzado": arrancadas > 0, "detalle": dicho, "comprobadas": comprobadas,
            "sin_leer": texto_sin_leer, "estado": estado_final, "motivo": motivo_final}


def _plano(texto, tope: int = 200) -> str:
    """Texto de Codex en una línea, sin caracteres de control y acortado."""
    limpio = " ".join("".join(c if c.isprintable() else " " for c in str(texto)).split())
    return limpio if len(limpio) <= tope else limpio[:tope] + "…"


def _veredicto(respuestas: list[dict], campo: str, tope: int) -> str:
    """El peor veredicto entre las partes, con su motivo."""
    orden = {"si": 1, "indeterminado": 2, "no": 3}
    peor = max((r[campo] for r in respuestas), key=lambda v: orden.get(v["veredicto"], 0))
    return f"{peor['veredicto']}. {_plano(peor['motivo'], tope)}"


def _resumen(cabecera: str, respuestas: list[dict], ids_criticos: dict[int, str],
             siguen: list[dict], ruta_json: Path, antes: str = "") -> str:
    """Los veredictos y los hallazgos en tres grupos, dentro de lo que entra en una respuesta del servicio."""
    for tope in (200, 80):
        lineas = [cabecera,
                  f"Código correcto: {_veredicto(respuestas, 'codigo_correcto', tope)}",
                  f"Sirve al objetivo: {_veredicto(respuestas, 'sirve_al_objetivo', tope)}"]
        incumplidos = dict.fromkeys(_plano(i["id"], 40) for r in respuestas for i in r["requisitos"]
                                    if i["veredicto"] == "no_cumple")
        lineas.append("REQ que no cumplen: " + (_plano(", ".join(incumplidos), tope) or "ninguno"))
        grupos: dict[str, list[str]] = {"frena": [], "arreglar antes de integrar": [], "no frena": []}
        for c in siguen:
            grupos["frena"].append(f"- {_plano(c['ruta'], tope)}:{c['linea']} sigue abierto "
                                   f"({c['id']}): {_plano(c['titulo'], tope)}")
        for h in (h for r in respuestas for h in r["hallazgos"]):
            confirmado = h["certeza"] == "confirmado"
            if confirmado and h["severidad"] == "critico":
                grupo, marca = "frena", f" ({ids_criticos[id(h)]})"
            elif confirmado and h["severidad"] == "importante":
                grupo, marca = "arreglar antes de integrar", ""
            else:
                grupo = "no frena"
                marca = f" ({h['severidad']}{'' if confirmado else ', sospecha'})"
            grupos[grupo].append(f"- {_plano(h['archivo'], tope)}:{h['linea']} {_plano(h['observado'], tope)}"
                                 f"{marca}. Evidencia: {_plano(h['evidencia'], tope)}")
        if not any(grupos.values()):
            return "\n".join([*lineas, "Sin hallazgos."])
        for nombre, items in grupos.items():
            lineas += [f"{nombre}:", *(items or ["- ninguno"])]
        texto = "\n".join(lineas)
        if pruebas.entra(antes + texto):
            return texto
    # Lo que frena va primero, así que se corta desde el final.
    for cuantas in range(len(lineas) - 1, 0, -1):
        texto = "\n".join([*lineas[:cuantas], f"… y {len(lineas) - cuantas} líneas más. Todo en {ruta_json}"])
        if pruebas.entra(antes + texto):
            break
    return texto


def _avisar(eventos: list[dict], principal: str) -> str:
    """Imprime el aviso de evaluación pendiente y lo devuelve; un fallo al calcularlo no frena la corrida."""
    try:
        import integridad_medir
        texto = integridad_medir.aviso(eventos, principal)
    except Exception as error:
        _evento("WARNING", "avisar evaluacion", type(error).__name__)
        return ""
    if not texto:
        return ""
    print(texto)
    return texto + "\n"


def correr(rama: str, intent: str | None = None, pedido: str | None = None) -> int:
    """Ejecuta la revisión de integridad sobre `rama`. Devuelve 0, 4 o 1."""
    if not _no_vacio(rama):
        return freno.report("integridad_correr", "validar argumentos", "rama_invalida",
                            "Indicá una rama válida.", 1)
    if pedido is not None and not MSG_RE.fullmatch(pedido):
        return freno.report("integridad_correr", "validar argumentos", "pedido_invalido",
                            f"Identificador de pedido inválido: {pedido}", 4)

    try:
        integridad = _cargar_integridad()
        with _comprobando("No se pudo preparar la revisión", rechazar=True):
            principal = freno.principal()
            if freno.git_result("show-ref", "--verify", "--quiet", f"refs/heads/{rama}").returncode != 0:
                raise freno.Denied(f"No existe la rama refs/heads/{rama}.", "rama_invalida")
            base = _git("rev-parse", "--verify", f"refs/heads/{principal}^{{commit}}").decode().strip()
            commit = _git("rev-parse", "--verify", f"refs/heads/{rama}^{{commit}}").decode().strip()
            if not freno.ancestor(base, commit):
                raise freno.Denied(
                    f"La rama {rama} no está al día con {principal}; traé {principal} antes de correr la revisión.",
                    "rama_desactualizada",
                )
            repo_root = Path(_git("rev-parse", "--show-toplevel").decode().strip())
            sup_dir = control.carpeta(repo_root)
            carpeta_ctrl = control.carpeta_control(sup_dir.parent)

        with _candado_rama(carpeta_ctrl, rama):
            with _comprobando("No se pudo calcular el alcance", rechazar=True):
                eventos = integridad.leer()
                aviso = _avisar(eventos, base)
                alc = integridad.alcance(base, commit)
                viejo, nuevo = freno.tree(base), freno.tree(commit)
                generados = sorted(r for r in viejo.keys() | nuevo.keys()
                                   if r.startswith("graphify-out/") and viejo.get(r) != nuevo.get(r))
                generado = (f"Generado y no leído: {len(generados)} archivo(s): {_plano(', '.join(generados))}"
                            if generados else "")
                if generado:
                    print(generado)
                    aviso += generado + "\n"
                intents_tocados = list(alc.get("intents") or [])
                if intent is not None:
                    try:
                        intent_sel = integridad._normalizar_intent(intent)
                    except ValueError as error:
                        raise freno.Denied(f"Intent inválido: {intent}", "intent_invalido") from error
                    if intent_sel not in intents_tocados and alc["lista"]:
                        raise freno.Denied(
                            f"La rama trae código y no toca {intent_sel}: su recibo no valdría.",
                            "intent_invalido",
                        )
                elif len(intents_tocados) > 1:
                    raise freno.Denied(
                        f"El cambio toca varios intents ({', '.join(intents_tocados)}); pasá --intent.",
                        "varios_intents",
                    )
                elif len(intents_tocados) == 1:
                    intent_sel = intents_tocados[0]
                else:
                    intent_sel = None

                lista_completa = integridad.a_revisar(base, commit, intent=intent_sel, eventos=eventos)
                rutas_actuales = {fila[0] for fila in lista_completa}
                abiertos, replicas = _criticos_y_replicas(eventos, integridad, intent_sel, rutas_actuales,
                                                          alc, commit)
                if not lista_completa and not abiertos:
                    return freno.report("integridad_correr", "correr", "sin_cambios",
                                        "No hay archivos en alcance para revisar.", 0)

                # Sin código que entra, el intent pedido puede no estar entre los tocados.
                carpetas = (intents_tocados if intent_sel is None or intent_sel in intents_tocados
                            else [intent_sel])
                req_huella = integridad.requisitos(commit, carpetas)
                recibo = None if abiertos else _recibo_vigente(
                    eventos, integridad, base, commit, intent_sel, req_huella)
                if recibo:
                    carpeta_ctrl.mkdir(parents=True, exist_ok=True)
                    (carpeta_ctrl / (integridad._unidad(rama) + ".revisado")).write_text(
                        f"{commit} {recibo['id']} {datetime.now(timezone.utc).isoformat()}")
                    return freno.report("integridad_correr", "correr", "ya_revisado",
                                        f"Ya está revisado en {recibo['id']}; no se gasta cuota.", 0,
                                        revision=recibo["id"])

                prev_rev = _ultima_pasada_activa(eventos, base, intent_sel, rutas_actuales,
                                                 lambda anterior: _antecesor(anterior, commit))
                pasada = 1 if prev_rev is None else int(prev_rev.get("pasada", 1)) + 1
                if pasada > 3:
                    raise freno.Denied(
                        "Ya se realizaron 3 pasadas para este cambio; una cuarta se rechaza y debe decidir Denis.",
                        "limite_pasadas",
                    )

                arbol = {ruta: entrada[1] for ruta, entrada in freno.tree(commit).items()}
                # Un borrado se cita con su versión base.
                citables = {ruta: ant for ruta, ant, nue in lista_completa if nue is None and ant} | arbol
                # Con la historia reescrita, la diferencia no dice qué leyó Codex de lo que hay ahora.
                if prev_rev is None or not _antecesor(prev_rev["commit"], commit):
                    lista_delta = lista_completa
                else:
                    lista_delta = _calcular_diferencia(prev_rev["lista"], lista_completa, arbol)
                    if not lista_delta and prev_rev["requisitos"] != req_huella:
                        lista_delta = lista_completa

                try:
                    partes = partir(lista_delta, integridad.TOPE_BYTES) if lista_delta else [[]]
                except freno.Denied as error:
                    raise freno.Denied(
                        f"{error} No se puede revisar así; para saltearla: python3 {SCRIPTS_DIR / 'integridad.py'} "
                        f"pedir saltear --rama {shlex.quote(rama)}", error.code) from error
                artefactos_txt, reqs_ids, avance_txt = _extraer_artefactos_y_reqs(commit, carpetas)
                mensajes_txt = _mensajes_commit(base, commit)
                if intent_sel is None:
                    if pedido is not None:
                        artefactos_txt = _leer_pedido_orca(pedido)
                    else:
                        artefactos_txt = (
                            "Cambio suelto sin --pedido: juzgar contra los mensajes de commit "
                            "(tratados como afirmaciones sin comprobar para aprobaciones).\n\n"
                            + mensajes_txt
                        )
                afirmaciones_txt = "\n\n".join(filter(None, [
                    f"### Mensajes de commit ({base[:8]}..{commit[:8]})\n{mensajes_txt}",
                    avance_txt,
                ]))
                ci_falla, rules_falla = [], []
                ci_texto = _leer_ci(commit, repo_root, ci_falla)
                house_rules = _leer_house_rules(fallas=rules_falla)
                for fallas, operacion, frase in (
                        (ci_falla, "leer ci", "No se pudo leer el CI; la revisión corre sin él."),
                        (rules_falla, "leer house rules",
                         "No se pudieron leer las House Rules; la revisión corre sin ellas.")):
                    if fallas:
                        _evento("WARNING", operacion, fallas[0])
                        print(frase)
                        aviso += frase + "\n"

            revision_id = f"i_{secrets.token_hex(6)}"
            def armar_prompt(parte, idx, diff_texto, omitidos, criticos_texto):
                return _armar_pedido(
                    contexto=(f"rama: {rama} · intent: {intent_sel or 'suelto'} · "
                              f"base: {base[:12]} · commit: {commit[:12]} · "
                              f"pasada: {pasada} · parte: {idx}/{len(partes)}"
                              + (f"\n{generado}" if generado else "")),
                    es_parte_objetivo=(idx == 1),
                    lista_completa=lista_completa,
                    parte=parte,
                    omitidos=omitidos,
                    reqs=reqs_ids,
                    diff_texto=diff_texto,
                    artefactos=artefactos_txt,
                    criticos_texto=criticos_texto,
                    house_rules=house_rules,
                    ci_texto=ci_texto,
                    afirmaciones=afirmaciones_txt,
                )

            corrida = ejecutar(repo_root, commit=commit, partes=partes, armar_prompt=armar_prompt,
                               reqs_ids=reqs_ids, citables=citables, abiertos=abiertos, replicas=replicas)
            if corrida["estado"] == "sin_cuota":
                detalle_res = corrida["reserva"]
                _anotar_revision(
                    integridad,
                    revision_id=revision_id,
                    intent_sel=intent_sel,
                    base=base,
                    commit=commit,
                    lista=lista_completa,
                    req_huella=req_huella,
                    pasada=pasada,
                    num_partes=len(partes),
                    resultado="sin_cuota",
                    motivo=detalle_res["motivo"],
                    consumo=_consumo_vacio(),
                )
                return freno.report("integridad_correr", "reservar", detalle_res.get("codigo", "sin_cuota"),
                                    detalle_res["motivo"], 4, revision=revision_id)
            if corrida["estado"] == "cuota_error":
                detalle_res = corrida["reserva"]
                return freno.report("integridad_correr", "reservar", "cuota_error", detalle_res["motivo"], 1,
                                    **({"detalle": detalle_res["detalle"]} if detalle_res.get("detalle") else {}))

            consumo, respuestas, problemas_total, texto_sin_leer, estado_final, motivo_final = (
                corrida[k] for k in ("consumo", "respuestas", "problemas", "sin_leer", "estado", "motivo"))

            archivo_respuesta = carpeta_ctrl / "integridad" / f"{revision_id}.json"
            ids_criticos: dict[int, str] = {}
            guardada = False
            try:
                if estado_final in {"completa", "incompleta"} or respuestas:
                    _guardar_respuesta(carpeta_ctrl, revision_id, {
                        "id": revision_id,
                        "rama": rama,
                        "intent": intent_sel,
                        "base": base,
                        "commit": commit,
                        "pasada": pasada,
                        "partes": respuestas,
                        "problemas": problemas_total,
                        "sin_leer": texto_sin_leer,
                    })
                    guardada = True
            except Exception as error:
                estado_final = "fallida"
                motivo_final = f"no se pudo guardar el resultado: {_causa(error)}"
            anotados: list[str] = []
            try:
                # Antes que la revisión: un corte no puede dejar un recibo sin su crítico. Se anotan aunque
                # la corrida no termine: la próxima se los pregunta a Codex.
                for h in (h for resp in corrida["comprobadas"] for h in resp["hallazgos"]):
                    if h["severidad"] == "critico" and h["certeza"] == "confirmado":
                        kid = f"k_{secrets.token_hex(6)}"
                        integridad.anotar({
                            "evento": "critico",
                            "id": kid,
                            "revision": revision_id,
                            "intent": intent_sel,
                            "ruta": h["archivo"],
                            "linea": h["linea"],
                            "titulo": h["observado"][:120],
                            "estado": "abierto",
                            "referencia": revision_id,
                        })
                        ids_criticos[id(h)] = kid
                        anotados.append(f"- {_plano(h['archivo'])}:{h['linea']} {_plano(h['observado'], 80)} ({kid})")
            except Exception as error:
                estado_final = "fallida"
                motivo_final = f"no se pudo guardar el resultado: {_causa(error)}"

            _anotar_revision(
                integridad,
                revision_id=revision_id,
                intent_sel=intent_sel,
                base=base,
                commit=commit,
                lista=lista_completa,
                req_huella=req_huella,
                pasada=pasada,
                num_partes=len(partes),
                resultado=estado_final,
                motivo=motivo_final,
                consumo=consumo,
            )
            if estado_final == "completa" and intent_sel is not None:
                _reanotar_aplazos(integridad, len(eventos), revision_id, intent_sel, lista_completa)

            if estado_final == "completa":
                con_replica = {cid for cid, lista_rep in replicas.items() if lista_rep}
                abiertos_por_id = {c["id"]: c for c in abiertos}
                cerrados = set()
                for resp in respuestas:
                    for item in resp.get("criticos") or []:
                        cid = item.get("id")
                        if cid not in abiertos_por_id:
                            continue
                        orig = abiertos_por_id[cid]
                        est = item.get("estado")
                        nuevo_estado = None
                        if est == "arreglado":
                            nuevo_estado = "arreglado"
                        elif est == "retirado" and cid in con_replica:
                            nuevo_estado = "refutado"
                        if nuevo_estado:
                            cerrados.add(cid)
                            integridad.anotar({
                                "evento": "critico",
                                "id": cid,
                                "revision": orig.get("revision"),
                                "intent": orig.get("intent"),
                                "ruta": orig.get("ruta"),
                                "linea": orig.get("linea"),
                                "titulo": orig.get("titulo"),
                                "estado": nuevo_estado,
                                "referencia": revision_id,
                            })
                texto = _resumen(
                    f"Revisión {revision_id} completa (pasada {pasada}, {len(partes)} parte(s)).",
                    respuestas, ids_criticos, [c for c in abiertos if c["id"] not in cerrados],
                    archivo_respuesta, antes=aviso)
                return freno.report("integridad_correr", "correr", "completa", texto, 0, revision=revision_id)

            lineas = [f"Revisión {revision_id} {estado_final}: {motivo_final}"]
            if anotados:
                lineas += ["frena:", *anotados]
            if guardada:
                lineas.append(f"Detalle en {archivo_respuesta}")
            return freno.report("integridad_correr", "correr", estado_final, "\n".join(lineas),
                                4 if estado_final == "incompleta" else 1, revision=revision_id,
                                **({"detalle": corrida["detalle"]} if corrida["detalle"] else {}))
    except freno.Denied as error:
        return freno.report("integridad_correr", "correr", error.code, str(error), error.status, **error.fields)
    except freno.Failed as error:
        return freno.report("integridad_correr", "correr", error.code, str(error), 1, **error.fields)
    except Exception as error:
        return freno.report("integridad_correr", "correr", "error_inesperado",
                            f"No se pudo completar la revisión: {_causa(error)}", 1)


def main(argv=None) -> int:
    parser = freno.Parser(prog="integridad_correr.py", description=__doc__)
    parser.add_argument("--rama", required=True)
    parser.add_argument("--intent")
    parser.add_argument("--pedido")
    try:
        args = parser.parse_args(argv)
    except ValueError:
        return freno.report("integridad_correr", "validar argumentos", "invalid_args",
                            "Argumentos inválidos.", 1)
    return correr(args.rama, intent=args.intent, pedido=args.pedido)


if __name__ == "__main__":
    sys.exit(main())
