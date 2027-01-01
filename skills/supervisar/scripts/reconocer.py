"""Reconoce las preguntas y los pedidos a Denis en un texto (decisión 1 de preguntas-al-panel)."""
from dataclasses import dataclass
import re
import unicodedata

_TAPADO = "\x01"
_RE_CERCA = re.compile(r"\s*(?:(?:[-*+]|\d+[.)])\s+)?(`{3,}|~{3,})")
_RE_CITA_DE_BLOQUE = re.compile(r"\s*>")
_RE_CODIGO = re.compile(r"(`+).+?\1")
# Las comillas con apertura y cierre propios pueden seguir en otra línea del mismo párrafo.
_RE_CITAS = tuple(re.compile(patron) for patron in (
    r"«(?:[^«»\n]|\n(?![ \t]*\n))*»",
    r"“(?:[^“”\n]|\n(?![ \t]*\n))*”",
    r"‘[^‘’\n]*’",
    r'"[^"\n]*"',
    r"(?<!\w)'[^'\n]*'(?!\w)",
))
_RE_URL = re.compile(r"(?:https?://|www\.)[^\s<>]*[^\s<>.,;:!?)\]*_}\x01]")
_RE_MARCADOR = re.compile(r"^\s*(?:(?:#{1,6}|[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s+)?)+")
_RE_FIN_DE_FRASE = re.compile(r"[.!?…]+[)\]»\"”'’*_\x01]*(?=\s|$)")
# Un «?» pegado a una letra o un número, aun con «_» en medio, o a «/», «=» o «&», es parte de una ruta o de una
# expresión. El «_» solo no alcanza: también cierra una cursiva o una negrita.
_RE_PREGUNTA = re.compile(r"\?(?!_*[^\W_]|[/=&])")
_RE_MARCAS = re.compile(r"[*`~]+|(?<!\w)_+|_+(?!\w)")
# El grupo marca el pedido negado («no necesito»): solo con el «no» justo antes.
_RE_PEDIDO = re.compile(
    r"(?<!\w)(?:decime|avisame|confirmame|contestame|respondeme"
    r"|(no\s+)?(?:necesito\s+tu|necesito\s+que|falta\s+tu|espero\s+tu|esperando\s+tu))(?!\w)",
    re.IGNORECASE,
)
# Con su tilde y solo donde puede ser una orden: «ayer abrí» no lo es.
_RE_ORDEN = re.compile(
    r"(?:^[^\w\x01]*|[,:.!?]\s*|(?<!\w)y\s+)"
    r"(?:corré|corrélo|corrélos|ejecutá|abrí|entrá\s+(?:a|al|en)|tocá|pegá|hacé\s+clic)(?!\w)",
    re.IGNORECASE,
)
_RE_ID = re.compile(r"(?<![A-Za-z0-9])msg_[\w-]*[A-Za-z0-9]")


@dataclass(frozen=True)
class Frase:
    texto: str
    clave: str
    ids: tuple[str, ...]


def clave(texto: str) -> str:
    texto = _RE_MARCADOR.sub("", unicodedata.normalize("NFC", texto))
    return " ".join(_RE_MARCAS.sub("", texto).split()).casefold()


def codigos(texto: str) -> tuple[str, ...]:
    """El código en línea tal cual: `clave` le saca marcas y mayúsculas que ahí distinguen una ruta."""
    hallados = (m.group()[len(m[1]):-len(m[1])].strip() for m in _RE_CODIGO.finditer(unicodedata.normalize("NFC", texto)))
    return tuple(codigo for codigo in hallados if not _RE_ID.fullmatch(codigo))


def _tapar(coincidencia: re.Match) -> str:
    return re.sub(r"[^\n]", _TAPADO, coincidencia.group())


def _enmascarar(texto: str) -> str:
    """Mismo largo y mismas líneas, con el código, las citas y las URL tapados."""
    lineas = []
    cerca = ""
    for linea in texto.split("\n"):
        marca = _RE_CERCA.match(linea)
        if cerca:
            if marca and marca[1].startswith(cerca) and not linea[marca.end():].strip():
                cerca = ""
        # CommonMark: una cerca de comillas invertidas no lleva otras en su línea.
        elif marca and not (marca[1][0] == "`" and "`" in linea[marca.end():]):
            cerca = marca[1]
        elif not _RE_CITA_DE_BLOQUE.match(linea):
            lineas.append(_RE_CODIGO.sub(_tapar, linea))
            continue
        lineas.append(_TAPADO * len(linea))
    tapado = "\n".join(lineas)
    for patron in (*_RE_CITAS, _RE_URL):
        tapado = patron.sub(_tapar, tapado)
    return tapado


def _tramos(tapada: str):
    """Posiciones (inicio, fin) de cada frase de una línea ya tapada."""
    marcador = _RE_MARCADOR.match(tapada)
    inicio = marcador.end() if marcador else 0
    cortes = [m.start() for m in re.finditer(r"\|", tapada)] if tapada.lstrip().startswith("|") else []
    for fin_de_frase in _RE_FIN_DE_FRASE.finditer(tapada):
        sigue = tapada[fin_de_frase.end():].lstrip()
        # «p. ej. el worktree» no termina en «p.».
        if not (fin_de_frase.group().startswith(".") and sigue[:1].islower()):
            cortes.append(fin_de_frase.end())
    for corte in (*sorted(cortes), len(tapada)):
        if corte > inicio:
            yield inicio, corte
            inicio = corte


def frases(texto: str) -> list[Frase]:
    texto = unicodedata.normalize("NFC", texto)
    encontradas = []
    # shortcut: una pregunta partida en dos líneas se compara solo por la segunda; unir párrafos si
    # la revisión de los siete días encuentra frenos de más por eso.
    for linea, tapada in zip(texto.split("\n"), _enmascarar(texto).split("\n")):
        ids = tuple(_RE_ID.findall(linea))
        for inicio, fin in _tramos(tapada):
            tramo = tapada[inicio:fin]
            limpio = _RE_MARCAS.sub("", tramo).strip("| ")
            if not (_RE_PREGUNTA.search(tramo) or any(not m[1] for m in _RE_PEDIDO.finditer(limpio)) or _RE_ORDEN.search(limpio)):
                continue
            original = linea[inicio:fin].strip().strip("|").strip()
            encontradas.append(Frase(original, clave(original), ids))
    return encontradas
