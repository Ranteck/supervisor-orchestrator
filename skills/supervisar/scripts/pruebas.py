#!/usr/bin/env python3
"""Pruebas existentes que un cambio toca en la principal (tests-tocados).

CLI desde un worktree del repositorio:
- mirar [--rama RAMA]: compara la principal con el resultado de integrar RAMA (por defecto
  HEAD) e imprime cada prueba tocada como declarada, con recibo o frenada. Con --rama anota
  lo frenado; sin ella no escribe nada.
- mirar --rama RAMA --pregunta MOTIVO: anota el grupo frenado y arma la pregunta sin enviarla.
- destrabar (--worker CTX [--run RUN] | --pregunta MSG): registra el contenido revisado o autorizado.
- cuenta: frenados agrupados por (ruta, contenido anterior) y su desenlace.

El hook de freno usa revisar, frenar y mensaje; el camino de PR, revisar con `historia`; el servicio
de freno, además, _mirar, pregunta, destrabar_worker y destrabar_pregunta. Estado: pruebas-tocadas.jsonl, en la carpeta
de control del repositorio (eventos frenado y destrabe). Las reglas están en
intent/tests-tocados/decisiones/1-contrato.md.

Salida 0 pasa, 4 frena, 1 no se pudo comprobar (tampoco permite).
"""
from collections import Counter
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
    # Por scripts/gh y scripts/git freno corre con runpy y deja acá sus clases.
    compartido = sys.modules.get("supervisar_freno")
    if compartido and Path(compartido.__file__).resolve() == SCRIPTS_DIR / "freno":
        return compartido
    return _cargar_script("supervisar_freno", "freno")


freno = _cargar_freno()

# La misma que PRUEBA de tests/ci.py, que no viaja con el plugin.
PRUEBA = re.compile(r"(test_.+|.+([._-]test|\.spec))\.(py|sh|bash|[cm]?[jt]s|[jt]sx|go|rs|rb)")
CARPETAS = {"test", "tests", "__tests__"}
EXCLUSIONES = "tests/ci-exclusiones.txt"
SALTEO = re.compile(
    rb"@\s*(unittest\.)?(skip|skipIf|skipUnless|expectedFailure)\b"
    rb"|\b(skipTest|SkipTest|importorskip)\b"
    rb"|=\s*unittest\.(skip|skipIf|skipUnless|expectedFailure)\s*\("
    rb"|\bpytest\.(mark\.)?(skip|skipif|xfail)\b"
    rb"|\b(it|test|describe|suite|context)(\.\w+)*\.(skip|only|todo|fixme|skipIf|runIf)\b"
    rb"|\b(xit|xtest|xdescribe)\s*\("
    rb"|^\s*(fit|fdescribe)\s*\(\s*['\"`]"
    rb"|\b[tbf]\.(Skip|Skipf|SkipNow)\s*\("
    rb"|#\[\s*(cfg_attr\([^\]]*,\s*)?ignore\b"
    rb"|^\s*//\s*(go:build|\+build)\s+ignore\b")
SECCION = "## Pruebas existentes que cambian"
# Código en línea (se saltea entero) o una marca de comentario HTML, lo que empiece antes.
CODIGO_O_COMENTARIO = re.compile(r"(?<![`\\])(`+)(?!`).*?(?<!`)\1(?!`)|<!--|-->")
DECLARADA = re.compile(r"- `([^`]+)`:\s*\S")
REGISTRO = "pruebas-tocadas.jsonl"
MAX_REGISTRO = 16 * 1024 * 1024
MAX_RESPUESTA = 16384
MAX_NOMBRADAS = 20
CAMPOS = {
    "frenado": {"evento", "fecha", "ruta", "anterior", "nuevo", "destino", "punta"},
    "destrabe": {"evento", "fecha", "ruta", "anterior", "nuevo", "destino", "desenlace", "referencia", "por"},
}
DESENLACES = {"legitima", "pregunta"}


def _evento(nivel: str, operacion: str, codigo: str, **campos) -> None:
    print(freno.canonical({"event": "pruebas", "level": nivel, "operation": operacion, "code": codigo,
                           "pid": os.getpid(), "ts": datetime.now(timezone.utc).isoformat(), **campos}),
          file=sys.stderr)


def _causa(error: Exception) -> str:
    # De un OSError o de git no va el mensaje entero: puede traer rutas o credenciales.
    if isinstance(error, control.ControlError):
        return f"{error.operation}: {error.code}: {error}"
    if isinstance(error, OSError) and error.strerror:
        return f"{type(error).__name__}: {error.strerror}"
    return type(error).__name__


@contextmanager
def _comprobando(que: str, *, rechazar=False):
    """Todo lo que no se pudo comprobar sale como freno.Failed: frena y dice por qué.

    Un freno.Denied también, salvo con `rechazar=True`, que lo deja pasar como rechazo (salida 4).
    """
    # Con `git replace` se vería otro contenido que el que entra. Va por entorno para alcanzar
    # también las lecturas de freno y firma.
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


def _git(*args, entrada: bytes | None = None) -> bytes:
    if entrada is None:
        result = freno.git_result(*args)
    else:
        result = subprocess.run([freno.real("git"), *args], input=entrada, capture_output=True, timeout=120)
    if result.returncode:
        raise freno.Failed("No se pudo comprobar Git: " + args[0], "git_" + args[0],
                           result.returncode, freno.safe_output(result.stderr))
    return result.stdout


def _blob(entrada) -> bytes:
    return _git("cat-file", "blob", entrada[1])


def _lineas(datos: bytes) -> list[bytes]:
    return datos.removesuffix(b"\n").split(b"\n") if datos else []


def es_prueba(ruta: str) -> bool:
    partes = PurePosixPath(ruta).parts
    if ruta.endswith(".md"):
        return bool(CARPETAS.intersection(partes[:-1])) and partes[-1].startswith("escenarios")
    return bool(PRUEBA.fullmatch(partes[-1]) or CARPETAS.intersection(partes[:-1]))


def _gana_exclusion(antes, despues) -> bool:
    def filas(entrada):
        lineas = _lineas(_blob(entrada)) if entrada else []
        return Counter(linea for linea in lineas if linea.strip() and not linea.lstrip().startswith(b"#"))
    return bool(filas(despues) - filas(antes))


def _afloja(antes, despues) -> bool:
    """Perdió o cambió líneas, o ganó una marca de salteo."""
    if antes[1] == despues[1] and antes[0].startswith("100") and despues[0].startswith("100"):
        return False
    if not (antes[0].startswith("100") and despues[0].startswith("100")):
        return True
    viejas, nuevas = _lineas(_blob(antes)), _lineas(_blob(despues))
    resto = iter(nuevas)
    if not all(linea in resto for linea in viejas):
        return True
    return any(SALTEO.search(linea) for linea in Counter(nuevas) - Counter(viejas))


def _tocadas(anterior: str, nuevo: str, viejo: dict, actual: dict) -> list[dict]:
    filas, borradas = [], []
    for ruta in sorted(viejo.keys() | actual.keys()):
        antes, despues = viejo.get(ruta), actual.get(ruta)
        if antes == despues:
            continue
        if ruta == EXCLUSIONES:
            tocada = despues is not None and _gana_exclusion(antes, despues)
        elif antes is None or not es_prueba(ruta) or freno.archived(ruta, viejo, actual):
            continue
        elif despues is None:
            borradas.append(ruta)
            tocada = True
        else:
            tocada = _afloja(antes, despues)
        if tocada:
            filas.append({"ruta": ruta, "anterior": antes and antes[1], "nuevo": despues and despues[1],
                          "destino": None})
    if borradas:
        partes = iter(_git("diff-tree", "-r", "-z", "-M", "-l0", "--name-status", anterior, nuevo).split(b"\0"))
        renombres = {}
        for estado in partes:
            if not estado:
                continue
            ruta = os.fsdecode(next(partes))
            if estado.startswith(b"R"):
                renombres[ruta] = os.fsdecode(next(partes))
        for fila in filas:
            destino = renombres.get(fila["ruta"])
            if fila["ruta"] in borradas and destino:
                fila.update(nuevo=actual[destino][1], destino=destino)
    return filas


def _es_revert(principal: str, anterior: str, viejo: dict, actual: dict) -> bool:
    """El cambio neto, sin intent/, es el inverso exacto del que hay entre dos estados del reflog."""
    def afuera(ruta):
        # Las pruebas bajo intent/ se comparan igual: si no, un revert taparía que se borró una.
        return ruta.startswith("intent/") and not es_prueba(ruta)

    claves = {ruta for ruta in viejo.keys() | actual.keys()
              if viejo.get(ruta) != actual.get(ruta) and not afuera(ruta)}
    if not claves:
        return False
    estados = _git("log", "-g", "--format=%T", f"refs/heads/{principal}", "--").decode().split()
    if not estados:
        return False
    base = _git("rev-parse", "--verify", anterior + "^{tree}").decode().strip()
    entrada = "".join(f"{base} {estado}\n" for estado in estados).encode()
    salida = iter(_git("diff-tree", "--stdin", "-r", "-z", "--no-renames", entrada=entrada).split(b"\0"))
    # Cada estado como su diferencia contra el anterior: uno solo alcanza para comparar todos.
    deltas = []
    for parte in salida:
        while parte and not parte.startswith(b":"):
            _, parte = parte.split(b"\n", 1)
            deltas.append({})
        if parte:
            _, modo, _, oid, _ = parte.decode().split()
            ruta = os.fsdecode(next(salida))
            deltas[-1][ruta] = None if modo == "000000" else [modo, oid]
    if len(deltas) != len(estados):
        raise ValueError("diff-tree incompleto")
    posteriores = set()
    # Del más nuevo al más viejo: cuando aparece el estado de antes, el de después ya se vio.
    for delta in deltas:
        resto = frozenset((ruta, entrada and tuple(entrada)) for ruta, entrada in delta.items()
                          if ruta not in claves and not afuera(ruta))
        if all(ruta in delta and delta[ruta] == actual.get(ruta) for ruta in claves):
            if resto in posteriores:
                return True
        elif not claves.intersection(delta):
            posteriores.add(resto)
    return False


def _entrada(commit: str, ruta: str):
    fila = _git("ls-tree", "-z", commit, "--", ruta).split(b"\0")[0]
    if not fila:
        return None
    modo, tipo, oid = fila.split(b"\t", 1)[0].decode().split()
    return [modo, oid] if tipo == "blob" else None


def _sin_comentarios(linea: str, comentario: bool) -> tuple[str, bool]:
    """La línea sin lo comentado y si el comentario sigue abierto; el código en línea no abre ni cierra."""
    visible, desde = "", 0
    for marca in CODIGO_O_COMENTARIO.finditer(linea):
        if not comentario and marca[0] == "<!--":
            visible += linea[desde:marca.start()]
            comentario = True
        elif comentario and marca[0] == "-->":
            desde, comentario = marca.end(), False
    return visible if comentario else visible + linea[desde:], comentario


def _leer_plan(entrada, ruta: str, firma) -> tuple[dict, set] | None:
    """Cabecera y rutas declaradas de un plan; None si es ilegible o no está aceptado."""
    if entrada is None or entrada[0] not in {"100644", "100755"}:
        return None
    crudo = _blob(entrada)
    try:
        campos = firma._cabecera_campos(crudo, ruta)
    except firma.FirmaError:
        return None
    if not campos or not campos.get("Estado", "").casefold().startswith("aceptad"):
        return None
    rutas, dentro, cerca, comentario = set(), False, "", False
    for linea in crudo.decode("utf-8").split("\n"):
        # Cercas como en firma._sin_preguntas_abiertas; acá los comentarios se recortan antes de abrirlas.
        if cerca:
            cierre = re.match(r"^ {0,3}(`+|~+)\s*$", linea)
            if cierre and cierre[1].startswith(cerca):
                cerca = ""
            continue
        linea, comentario = _sin_comentarios(linea, comentario)
        apertura = firma._FENCE_OPEN_RE.match(linea)
        if apertura and not (apertura[1][0] == "`" and "`" in apertura[2]):
            cerca = apertura[1]
        elif linea.startswith(("# ", "## ")):
            dentro = linea.rstrip() == SECCION
        elif dentro and (match := DECLARADA.match(linea)):
            rutas.add(match[1])
    return campos, rutas


def _aceptacion(ruta: str, historia: list[str], firma) -> set:
    """Rutas declaradas en el último commit que pasó el plan a aceptado."""
    filas = _git("log", "--topo-order", "--full-history", "--format=%H %P", *historia, "--", ruta)
    for fila in filas.decode().splitlines():
        commit, *padres = fila.split()
        aprobado = _leer_plan(_entrada(commit, ruta), ruta, firma)
        if aprobado and not any(_leer_plan(_entrada(padre, ruta), ruta, firma) for padre in padres):
            return aprobado[1]
    return set()


def _carpetas(changed) -> set[str]:
    """Carpetas de intent que cambian; la raíz cuenta solo por sus propios artefactos."""
    carpetas = set()
    for ruta in changed:
        partes = ruta.split("/")
        if partes[0] != "intent":
            continue
        if len(partes) > 2 and partes[1] != "archivo":
            carpetas.add("intent/" + partes[1])
        elif len(partes) == 2 and re.fullmatch(r"intent\.md|spec\.md|plan.*\.md", partes[1]):
            carpetas.add("intent")
    return carpetas


def _declaradas(nuevo: str, historia: list[str], viejo: dict, actual: dict) -> set:
    carpetas = _carpetas(r for r in viejo.keys() | actual.keys() if viejo.get(r) != actual.get(r))
    planes = [ruta for ruta in actual
              if (p := PurePosixPath(ruta)).parent.as_posix() in carpetas and p.match("plan*.md")]
    if not planes:
        return set()
    firma = _cargar_script("supervisar_firma", "firma")
    root = Path.cwd()
    sup_dir = control.carpeta(root)
    declaradas = set()
    nivel = None
    for ruta in sorted(planes):
        plan = _leer_plan(actual[ruta], ruta, firma)
        if plan is None:
            continue
        campos, rutas = plan
        if campos.get("Firmó") == "orquestador":
            carpeta = PurePosixPath(ruta).parent
            slug = sup_dir.parent.parent.name if carpeta.as_posix() == "intent" else carpeta.name
            cadena = {art: (carpeta / f"{art}.md").as_posix() for art in ("intent", "spec")} | {"plan": ruta}
            try:
                firma._verificar_cadena_firmas(root, sup_dir, slug, cadena, firma.ARTEFACTOS,
                                               ref=nuevo, leer_disco=False)
            except firma.FirmaError as error:
                # Ausente o vencida no declara; no haber podido mirarla frena.
                if error.exit_code != 4 or error.code == "invalid_firmas_file":
                    raise freno.Failed(f"No se pudo comprobar la firma de {ruta}: {error}", error.code) from error
                _evento("WARNING", "verificar firma", error.code, ruta=ruta, detalle=str(error))
                continue
            declaradas |= rutas
        else:
            if nivel is None:
                valor, origen, aviso = firma.nivel_mod._leer_nivel(sup_dir)
                nivel = (valor == "foco" and origen != "invalido", origen, aviso)
            es_foco, origen, aviso = nivel
            if not es_foco:
                _evento("WARNING" if origen == "invalido" else "INFO", "verificar plan",
                        aviso or "plan_sin_firma", ruta=ruta, origen=origen)
                continue
            declaradas |= rutas & _aceptacion(ruta, historia, firma)
    return declaradas


def _carpeta_control() -> Path:
    return control.carpeta_control(control.carpeta(Path.cwd()).parent)


def _texto(valor) -> bool:
    return isinstance(valor, str) and bool(valor)


def _fila_valida(fila) -> bool:
    if not isinstance(fila, dict) or set(fila) != CAMPOS.get(fila.get("evento") if isinstance(
            fila.get("evento"), str) else None):
        return False
    if not _texto(fila["fecha"]) or not _texto(fila["ruta"]):
        return False
    if not all(v is None or isinstance(v, str) and freno.OCTET.fullmatch(v)
               for v in (fila["anterior"], fila["nuevo"])):
        return False
    if fila["destino"] is not None and not _texto(fila["destino"]):
        return False
    if fila["evento"] == "frenado":
        return isinstance(fila["punta"], str) and bool(freno.OCTET.fullmatch(fila["punta"]))
    return fila["desenlace"] in DESENLACES and _texto(fila["referencia"]) and _texto(fila["por"])


def _leer_registro() -> list[dict]:
    crudo, error = control._leer_archivo_regular(_carpeta_control() / REGISTRO, MAX_REGISTRO)
    if error == "missing":
        return []
    if error is not None:
        raise freno.Failed(f"registro ilegible: no se pudo leer {REGISTRO}", "registro_ilegible", detalle=error)
    filas = []
    for numero, linea in enumerate(crudo.split(b"\n"), 1):
        if not linea:
            continue
        try:
            fila = json.loads(linea.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            fila = None
        if not _fila_valida(fila):
            raise freno.Failed(f"registro ilegible: línea {numero} de {REGISTRO}", "registro_ilegible")
        filas.append(fila)
    return filas


def _clave(fila: dict) -> tuple:
    return fila["ruta"], fila["anterior"], fila["nuevo"], fila["destino"]


def _recibos() -> set:
    return {_clave(fila) for fila in _leer_registro() if fila["evento"] == "destrabe"}


def _examinar(anterior: str, nuevo: str, historia: list[str] | None = None) -> list[dict]:
    """Todas las pruebas tocadas, cada una con su `estado`."""
    with _comprobando("No se pudo comprobar las pruebas tocadas"):
        principal = freno.principal()
        viejo, actual = freno.tree(anterior), freno.tree(nuevo)
        filas = _tocadas(anterior, nuevo, viejo, actual)
        # Sin pruebas tocadas no se leen reflog, planes, firmas ni registro.
        if not filas:
            return []
        if _es_revert(principal, anterior, viejo, actual):
            _evento("INFO", "revisar", "revert", pruebas=len(filas))
            return []
        declaradas = _declaradas(nuevo, historia or [nuevo], viejo, actual)
        recibos = None
        for fila in filas:
            if fila["ruta"] in declaradas:
                fila["estado"] = "declarada"
                continue
            recibos = _recibos() if recibos is None else recibos
            fila["estado"] = "con recibo" if _clave(fila) in recibos else "frenada"
    return filas


def _sin_recibo(filas: list[dict]) -> list[dict]:
    return [{k: v for k, v in fila.items() if k != "estado"} for fila in filas if fila["estado"] == "frenada"]


def revisar(anterior: str, nuevo: str, historia: list[str] | None = None) -> list[dict]:
    """Pruebas tocadas sin declarar y sin recibo; lista vacía deja pasar. Solo lectura.

    `historia` hace falta cuando `nuevo` es un árbol y no un commit (mirar y el merge de un PR).
    """
    return _sin_recibo(_examinar(anterior, nuevo, historia))


def _punta(anterior: str, nuevo: str) -> str:
    commit, *padres = _git("rev-list", "--parents", "-n", "1", nuevo, "--").decode().split()
    if len(padres) > 1 and padres[0] == _git("rev-parse", "--verify", anterior + "^{commit}").decode().strip():
        return padres[1]
    return commit


def _anotar(filas: list[dict], punta: str) -> None:
    fecha = datetime.now(timezone.utc).isoformat()
    try:
        directorio = _carpeta_control()
        for fila in filas:
            control.agregar(directorio, REGISTRO, {"evento": "frenado", "fecha": fecha, **fila, "punta": punta},
                            escapar=True)
    except (OSError, ValueError, control.ControlError) as error:
        print(f"Aviso: no se pudo anotar el freno en {REGISTRO}", file=sys.stderr)
        _evento("WARNING", "anotar", "registro_sin_escribir", causa=_causa(error))


def frenar(anterior: str, nuevo: str) -> list[dict]:
    """revisar y un `frenado` por prueba; la lista vuelve aunque no se pueda anotar."""
    filas = revisar(anterior, nuevo)
    if filas:
        with _comprobando("No se pudo comprobar la punta frenada"):
            punta = _punta(anterior, nuevo)
        _anotar(filas, punta)
    return filas


def _visible(ruta: str) -> str:
    return ruta if ruta.isprintable() else json.dumps(ruta)


def _en_aislamiento() -> bool:
    return Path("/run/supervisar/scripts").is_dir()


def _comando(*args) -> str:
    return " ".join([str(SCRIPTS_DIR / "pruebas.py"), *args])


PREGUNTAR = ("mirar", "--rama", "<rama>", "--pregunta", "'<motivo>'")


def entra(texto: str) -> bool:
    # serve y socket_client cortan la respuesta JSON (ensure_ascii=True) a 16 KB.
    return len(freno.canonical({"status": 4, "message": texto}).encode("utf-8")) + 1 <= MAX_RESPUESTA


def _lista(titulo: str, lineas: list[str], antes: str = "", despues: str = "") -> str:
    """El total y las líneas que entren en una respuesta del servicio, entre `antes` y `despues`."""
    for cuantas in range(len(lineas), -1, -1):
        resto = [f"… y {len(lineas) - cuantas} más"] if cuantas < len(lineas) else []
        texto = antes + "\n".join([f"{titulo}: {len(lineas)}", *lineas[:cuantas], *resto])
        if entra(texto + despues):
            break
    return texto


def mensaje(lista: list[dict], antes: str = "") -> str:
    cabecera = f"Pruebas existentes tocadas sin declarar ni destrabar: {len(lista)}"
    pie = [
        "No cuenta lo agregado al plan tras aprobarlo ni, en segundo plano, un plan sin firma.",
        "Restaurá las que ningún pedido justifique; si quedó un merge pendiente, git reset --merge.",
        f"Para el resto, corré primero {_comando('mirar', '--rama', '<rama>')}; "
        "otro agente las lee (sin plan, tarea revisión de pruebas <rama>) y después:",
        f"{_comando('destrabar')} (--worker <ctx> [--run <run>] | --pregunta <msg>)",
        f"Si solo Denis puede autorizarlo, {_comando(*PREGUNTAR)} arma la pregunta.",
    ]
    for cuantas in range(min(len(lista), MAX_NOMBRADAS), -1, -1):
        lineas = [cabecera] + [f"- {_visible(fila['ruta'])}" for fila in lista[:cuantas]]
        if cuantas < len(lista):
            lineas.append(f"… y {len(lista) - cuantas} más (todas con pruebas.py mirar)")
        lineas += pie
        texto = antes + "\n".join(lineas)
        if entra(texto):
            return texto
    return antes + "\n".join([cabecera, *pie])


def existe_rama(rama: str) -> bool:
    # show-ref pide la referencia exacta: rev-parse aceptaría `@`, `HEAD~0` o `main~0`.
    return freno.git_result("show-ref", "--verify", "--quiet", "refs/heads/" + rama).returncode == 0


def _mirar(rama: str | None, motivo: str | None = None) -> list[dict]:
    with _comprobando("No se pudo comparar con la principal"):
        principal = freno.principal()
        base = _git("rev-parse", "--verify", f"refs/heads/{principal}^{{commit}}").decode().strip()
        if rama and not existe_rama(rama):
            raise freno.Failed(f"No existe la rama refs/heads/{rama}: indicá el nombre de una rama", "rama_invalida")
        ref = f"refs/heads/{rama}" if rama else "HEAD"
        head = _git("rev-parse", "--verify", ref + "^{commit}").decode().strip()
        try:
            arbol = freno.merge_tree(base, head)
        except freno.Failed:
            raise
        except freno.Denied as error:
            # git merge-tree sale 1 solo con conflictos.
            if error.code != "git_merge-tree":
                raise
            raise freno.Failed(f"La rama {rama or 'HEAD'} tiene conflictos con {principal}: traé {principal} a la "
                               "rama, resolvelos y volvé a correr mirar", "conflicto") from error
    filas = _examinar(base, arbol, [base, head])
    if motivo is None:
        for fila in filas:
            cero = "0" * len(head)
            nuevo = fila["nuevo"] or cero
            if fila["destino"]:
                nuevo += ":" + _visible(fila["destino"])
            print(f"prueba tocada: {_visible(fila['ruta'])} · {fila['anterior'] or cero}..{nuevo} · {fila['estado']}")
    frenadas = _sin_recibo(filas)
    if frenadas and rama:
        _anotar(frenadas, head)
    return frenadas


def _guardar(filas: list[dict], por: str, desenlace: str) -> None:
    fecha = datetime.now(timezone.utc).isoformat()
    recibos = _recibos()
    directorio = _carpeta_control()
    for fila in filas:
        clave = _clave(fila)
        if clave not in recibos:
            try:
                control.agregar(directorio, REGISTRO, {"evento": "destrabe", "fecha": fecha, **fila,
                                                       "por": por, "desenlace": desenlace}, escapar=True)
            except (OSError, ValueError, control.ControlError) as error:
                raise freno.Failed(f"No se pudo guardar el recibo en {REGISTRO}: {_causa(error)}",
                                   "recibo_sin_escribir") from error
            recibos.add(clave)


def _ruta(texto: str) -> str:
    ruta = json.loads(texto) if texto.startswith('"') and texto.endswith('"') and "\\" in texto else texto
    if (not _texto(ruta) or _visible(ruta) != texto or "\0" in ruta
            or any(parte in {"", ".", ".."} for parte in ruta.split("/"))):
        raise ValueError("ruta inválida")
    return ruta


def _leer_linea(linea: str, largo: int) -> tuple[dict, str, str]:
    if re.search(r"→|->|\bno\s+(?:cumple|verificable)\b", linea, re.IGNORECASE):
        raise ValueError("veredicto en el destrabe")
    cambio, veredicto, referencia = linea.removeprefix("prueba tocada: ").rsplit(" · ", 2)
    patron = rf"(.+) · ([0-9a-f]{{{largo}}})\.\.([0-9a-f]{{{largo}}})(?::(.+))?"
    coincidencia = re.fullmatch(patron, cambio)
    if (not linea.startswith("prueba tocada: ") or veredicto not in {"legítima", "sin motivo"}
            or not referencia.strip() or not coincidencia):
        raise ValueError("formato inválido")
    ruta, anterior, nuevo, destino = coincidencia.groups()
    fila = {"ruta": _ruta(ruta), "anterior": None if freno.null_oid(anterior) else anterior,
            "nuevo": None if freno.null_oid(nuevo) else nuevo, "destino": _ruta(destino) if destino else None}
    return fila, veredicto, referencia


def _referencia(texto: str, arbol: dict, mensajes: set) -> bool:
    if re.fullmatch(r"msg_[\w-]+", texto):
        return texto in mensajes
    ruta, _, req = texto.rpartition(" ")
    if not ruta or not re.fullmatch(r"REQ-[0-9]+", req):
        return False
    normal = _ruta(ruta)
    if not (normal.startswith("intent/") and normal.endswith(".md")):
        return False
    entrada = arbol.get(normal)
    return bool(entrada and entrada[0] in {"100644", "100755"}
                and re.search(rb"\b" + req.encode() + rb"\b", _blob(entrada)))


def _leer_reporte(cuerpo: str, final: bool, fecha, mail: list[dict], parsear_fecha) -> tuple[list, list, set]:
    cabecera, _, resto = cuerpo.partition("\n")
    prefijo = "prueba final: aprueba · commit " if final else "revisión de pruebas: commit "
    sha = cabecera.removeprefix(prefijo)
    if not cabecera.startswith(prefijo) or not freno.OCTET.fullmatch(sha) or freno.null_oid(sha):
        raise freno.Denied("Falta la primera línea con el commit completo: " + prefijo, "commit_invalido")
    if fecha is None:
        raise freno.Denied("Falta la fecha de despacho del revisor", "sin_fecha")
    if _git("rev-parse", "--verify", sha + "^{commit}").decode().strip() != sha:
        raise freno.Denied("El objeto revisado no es un commit", "commit_invalido")
    if int(_git("show", "-s", "--format=%ct", sha, "--")) > fecha.timestamp():
        raise freno.Denied("El commit es posterior al despacho del revisor", "commit_posterior")
    arbol = freno.tree(sha)
    mensajes = set()
    for m in mail:
        if m.get("type") == "worker_done":
            continue
        creado, _ = parsear_fecha(m.get("created_at"))
        if creado is not None and creado <= fecha and isinstance(m.get("id"), str):
            mensajes.add(m["id"])
    legitimas, restaurar, rutas, invalidas = [], [], set(), []
    for linea in resto.splitlines():
        # Una frase que solo la nombra no es una línea; con marcas adelante sí cuenta, y es inválida.
        if not re.sub(r"^(?:[\s*>_`•-]|\d+[.)])+", "", linea).startswith("prueba tocada:"):
            continue
        try:
            fila, veredicto, referencia = _leer_linea(linea, len(sha))
            ruta, _, nuevo, destino = _clave(fila)
            entrada = arbol.get(destino or ruta)
            if (entrada and entrada[1]) != nuevo:
                invalidas.append(f"{linea} (el contenido nuevo no es el del commit revisado; "
                                 "puede faltar traer la principal a la rama)")
                continue
            if (ruta in rutas or (destino and (destino in rutas or ruta in arbol or not entrada))
                    or not (es_prueba(ruta) or ruta == EXCLUSIONES)):
                raise ValueError("ruta distinta")
            rutas.add(ruta)
            if destino:
                rutas.add(destino)
            if veredicto == "sin motivo":
                restaurar.append(linea)
            elif _referencia(referencia, arbol, mensajes):
                legitimas.append(dict(fila, referencia=referencia))
            else:
                raise ValueError("referencia inválida")
        except (TypeError, ValueError):
            invalidas.append(linea)
    if invalidas:
        raise freno.Denied(_lista("Líneas inválidas", invalidas), "linea_invalida")
    if not rutas:
        raise freno.Denied("Faltan líneas de prueba tocada:", "sin_lineas")
    return legitimas, restaurar, rutas


def _orca(estado, comando, *args):
    try:
        datos, _ = estado._orca_result(("orchestration", comando, *args), "orca orchestration " + comando,
                                       missing_run=False)
        return datos
    except estado.ReadError as error:
        raise freno.Failed(str(error), error.code) from error


def run_actual() -> str:
    estado = control._cargar_estado()
    return _orca(estado, "run-current").get("runId")


def _recibos_sueltos(legitimas: list[dict]) -> list[str]:
    anotados = {(f["ruta"], f["anterior"]) for f in _leer_registro() if f["evento"] == "frenado"}
    return [_visible(f["ruta"]) for f in legitimas if (f["ruta"], f["anterior"]) not in anotados]


def destrabar_worker(run: str, worker: str, terminal: str) -> str:
    """Anota los recibos del revisor; devuelve el aviso de los que no tienen un freno anotado, o ""."""
    firma = _cargar_script("supervisar_firma", "firma")
    if not (_texto(run) and firma._RUN_RE.fullmatch(run) and _texto(worker) and firma._CTX_RE.fullmatch(worker)
            and _texto(terminal) and terminal.strip()):
        raise freno.Denied("Falta run, worker o terminal de quien pide", "datos_invalidos")
    with _comprobando("No se pudo comprobar el revisor", rechazar=True):
        try:
            mail = firma._orca_inbox()
            mensajes = [m for m in mail if m.get("type") == "worker_done"
                        and firma._payload_dict(m.get("payload")).get("dispatchId") == worker]
            if len(mensajes) != 1:
                raise freno.Denied("Se esperaba un worker_done del revisor", "informe_invalido")
            cuerpo = mensajes[0]["body"]
            final = cuerpo.startswith("prueba final:")
            detalle = _orca(firma.estado, "worker-show", "--dispatch", worker, "--full")
            dispatch = detalle.get("dispatch") or {}
            if (not isinstance(dispatch, dict) or dispatch.get("id") != worker
                    or dispatch.get("runId") != run):
                raise freno.Denied("El despacho no coincide con el revisor y run", "otro_despacho")
            fecha, _ = firma.medidas.parsear_fecha(dispatch.get("dispatchedAt"))
            legitimas, restaurar, rutas = _leer_reporte(cuerpo, final, fecha, mail, firma.medidas.parsear_fecha)
            titulos = ["prueba final"]
            if not final:
                ramas = _git("for-each-ref", "--format=%(refname:short)", "refs/heads/").decode().splitlines()
                titulos = ["revisión de pruebas " + rama for rama in ramas]
            firma.verificar_revisor(run, worker, titulos, rutas, [terminal], mail,
                                    ruta_principal=min(rutas), slug="", artefacto="pruebas")
        except firma.FirmaError as error:
            rechazo = freno.Denied if error.exit_code == 4 else freno.Failed
            raise rechazo(str(error), error.code) from error
        sueltos = _recibos_sueltos(legitimas)
        _guardar(legitimas, worker, "legitima")
        titulo_aviso = "Aviso: el recibo se guardó, pero no corresponde a ningún freno anotado"
        aviso = ""
        if sueltos:
            # No se rechaza: el freno pudo no anotarse, y sería un freno sin salida.
            _evento("WARNING", "destrabar", "recibo_sin_freno", pruebas=len(sueltos))
            aviso = _lista(titulo_aviso, sueltos)
        if restaurar:
            # Se reserva el aviso sin líneas para que entre después de las pruebas.
            minimo = f"\n{titulo_aviso}: {len(sueltos)}\n… y {len(sueltos)} más" if sueltos else ""
            texto = _lista("Pruebas sin motivo", [linea + " · restaurala" for linea in restaurar], despues=minimo)
            if sueltos:
                texto = _lista(titulo_aviso, sueltos, antes=texto + "\n")
            raise freno.Denied(texto, "sin_motivo")
    return aviso


OPCIONES = "opciones: a) Aceptar el cambio en esas pruebas · b) Restaurarlas"


def _huella(filas: list[dict]) -> str:
    claves = sorted(map(_clave, filas), key=freno.canonical)
    return freno.digest(freno.canonical(claves).encode())


def pregunta(rama: str, motivo: str, filas: list[dict]) -> tuple[str, str]:
    cantidad = len(filas)
    contexto = freno.visible(rama)
    pruebas = freno.plural(cantidad, "prueba que ya existía", "pruebas que ya existían")
    asunto = f"pregunta: ¿Aceptás el cambio en {pruebas} de {contexto}?"
    motivo = " ".join(freno.visible(motivo).split())
    rutas = [freno.visible(f["ruta"] + (":" + f["destino"] if f["destino"] else ""))
             for f in filas[:MAX_NOMBRADAS]]
    for n in range(len(rutas), -1, -1):
        mas = f" (+{cantidad - n} más)" if n < cantidad else ""
        resumen = f"{motivo}. Archivos ({cantidad}): " + ", ".join(rutas[:n]) + mas + freno.SOLO_OPCION
        if len(resumen) <= 500 and motivo:
            return asunto, (f"{OPCIONES} · pruebas: {cantidad} · versión: {_huella(filas)} · contexto: {contexto}"
                            f" · resumen: {resumen}")
    raise freno.Denied("Indicá un motivo que entre en el resumen de 500 caracteres", "resumen_invalido")


def _grupo(version: str) -> list[dict]:
    grupos = {}
    for fila in _leer_registro():
        if fila["evento"] == "frenado":
            grupos.setdefault((fila["punta"], fila["fecha"]), []).append(fila)
    for filas in grupos.values():
        if _huella(filas) == version:
            return [{k: f[k] for k in ("ruta", "anterior", "nuevo", "destino")} for f in filas]
    raise freno.Denied(f"No está el grupo frenado. Corré {_comando(*PREGUNTAR)} y mandá la pregunta nueva",
                       "sin_grupo")


def destrabar_pregunta(msg: str) -> None:
    estado = control._cargar_estado()
    with _comprobando("No se pudo comprobar la pregunta", rechazar=True):
        try:
            mail = estado.inbox()
        except estado.ReadError as error:
            raise freno.Failed(str(error), error.code) from error
        preguntas = [m for m in mail if m["id"] == msg]
        if len(preguntas) != 1 or not re.fullmatch(r"msg_[\w-]+", msg):
            raise freno.Denied("Falta la pregunta", "sin_pregunta")
        pedida = preguntas[0]
        cuerpo = pedida["body"]
        campos = estado.fields(cuerpo)
        filas = _grupo(estado.question_version(cuerpo))
        motivo = campos.get("resumen", "").rpartition(f". Archivos ({len(filas)}): ")[0]
        asunto = re.sub(r" · reemplaza a msg_[\w-]+$", "", pedida["subject"])
        if pregunta(campos.get("contexto", ""), motivo, filas) != (asunto, cuerpo):
            raise freno.Denied("La pregunta no coincide con la de mirar", "pregunta_alterada")
        respuesta = control.respuesta_de_denis(Path.cwd(), msg, mail=mail, estricta=True)
        if respuesta == "b":
            raise freno.Denied("Restaurá las pruebas", "restaurar")
        if respuesta != "a":
            raise freno.Denied("Falta una respuesta exacta de aprobación", "sin_aprobacion")
        _guardar([dict(f, referencia=msg) for f in filas], msg, "pregunta")


def cuenta() -> str:
    with _comprobando("No se pudo contar"):
        filas = _leer_registro()
        grupos: dict[tuple, list[str]] = {}
        desenlaces = {}
        for fila in filas:
            grupo = fila["ruta"], fila["anterior"]
            if fila["evento"] == "frenado":
                grupos.setdefault(grupo, []).append(fila["punta"])
            else:
                desenlaces[grupo] = fila["desenlace"]
        principal = freno.principal() if grupos else None
        total = Counter()
        for grupo, puntas in grupos.items():
            if grupo in desenlaces:
                total[desenlaces[grupo]] += 1
            elif any(freno.exists(punta + "^{commit}") and freno.ancestor(punta, f"refs/heads/{principal}")
                     for punta in puntas):
                total["restaurada"] += 1
            else:
                total["pendiente"] += 1
    return (f"frenados: {len(grupos)} · legítimas: {total['legitima']} · restauradas: {total['restaurada']}"
            f" · preguntas: {total['pregunta']} · pendientes: {total['pendiente']}")


def main(argv=None) -> int:
    parser = freno.Parser(prog="pruebas.py", description=__doc__)
    comandos = parser.add_subparsers(dest="accion", required=True)
    mirar = comandos.add_parser("mirar")
    mirar.add_argument("--rama")
    mirar.add_argument("--pregunta")
    destrabar = comandos.add_parser("destrabar")
    origen = destrabar.add_mutually_exclusive_group(required=True)
    origen.add_argument("--worker")
    origen.add_argument("--pregunta")
    destrabar.add_argument("--run")
    comandos.add_parser("cuenta")
    try:
        args = parser.parse_args(argv)
        if args.accion == "mirar" and args.pregunta is not None and not args.rama:
            raise ValueError("falta rama")
        if args.accion == "destrabar" and args.run is not None and not args.worker:
            raise ValueError("run sin worker")
    except ValueError:
        return freno.report("pruebas", "validar argumentos", "invalid_args", "Argumentos inválidos", 1)
    try:
        if args.accion == "cuenta":
            print(cuenta())
            return freno.report("pruebas", args.accion, "ok", "", 0)
        if args.accion == "destrabar":
            aviso = ""
            if args.worker is not None:
                run = run_actual() if args.run is None else args.run
                terminal = os.environ.get("ORCA_TERMINAL_HANDLE", "").strip()
                if _en_aislamiento():
                    payload = {"run": run if isinstance(run, str) else "", "worker": args.worker,
                               "terminal": terminal}
                    with _comprobando("No se pudo comunicar con el servicio de freno", rechazar=True):
                        aviso = freno.socket_client("destrabar", freno.canonical(payload))
                else:
                    aviso = destrabar_worker(run, args.worker, terminal)
            elif _en_aislamiento():
                with _comprobando("No se pudo comunicar con el servicio de freno", rechazar=True):
                    freno.socket_client("destrabar", freno.canonical({"pregunta": args.pregunta}))
            else:
                destrabar_pregunta(args.pregunta)
            return freno.report("pruebas", args.accion, "ok", aviso, 0)
        if args.rama and _en_aislamiento():
            with _comprobando("No se pudo comunicar con el servicio de freno", rechazar=True):
                freno.socket_client("mirar", freno.canonical({"rama": args.rama, "motivo": args.pregunta}))
            return freno.report("pruebas", args.accion, "ok", "", 0)
        frenadas = _mirar(args.rama, args.pregunta)
        if frenadas:
            texto = mensaje(frenadas) if args.pregunta is None else "\n".join(
                pregunta(args.rama, args.pregunta, frenadas))
            return freno.report("pruebas", args.accion, "pruebas_tocadas", texto, 4,
                                pruebas=len(frenadas))
        return freno.report("pruebas", args.accion, "ok", "", 0)
    except freno.Denied as error:
        return freno.report("pruebas", args.accion, error.code, str(error), error.status, **error.fields)


if __name__ == "__main__":
    sys.exit(main())
