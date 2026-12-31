#!/usr/bin/env python3
"""Mide la revisión de integridad: ensayo, cuenta y evaluación.

Expone `ensayo`, `cuenta`, `evaluar` y `aviso`, y `resumen_ensayo` y `consumo_medio`, que leen
los eventos de integridad.jsonl. Ninguno de los tres primeros da recibo ni frena una integración.

Salida 0 hecho, 4 rechazado o incompleto, 1 no se pudo comprobar o fallido.
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import control  # noqa: E402
import integridad_correr as corrida  # noqa: E402

# Las cuatro fallas sembradas del ensayo; las demás `esperadas` se informan y no cuentan.
FALLAS = ("funcion_quitada", "requisito_omitido", "resultado_simulado", "error_ocultado")
CASOS_ENSAYO = 6
# Se saca de toda copia: acá viven las respuestas de los casos.
CARPETA_ENSAYO = "supervisar/tests/fixtures/integridad/ensayo/"
REQUISITOS = "REQUISITOS.md"
CIERRES_PARA_EVALUAR = 20
DIAS_PARA_EVALUAR = 28
GRAVES = ("critico", "importante")
_ENSAYO_RE = re.compile(r"en_[0-9a-f]{12}")

freno = corrida.freno
_comprobando = corrida._comprobando


def _posterior(fecha: str, desde: str | None) -> bool:
    return desde is None or datetime.fromisoformat(fecha) > datetime.fromisoformat(desde)


def _textos(valor) -> list:
    return valor if isinstance(valor, list) else []


def resumen_ensayo(eventos: list[dict], desde: str | None = None) -> dict:
    """Cuenta el último ensayo de cada caso posterior a `desde` y dice si está aprobado."""
    ultimos = {ev["caso"]: ev for ev in eventos
               if ev.get("evento") == "ensayo" and _posterior(ev["fecha"], desde)}
    sembradas = {f for ev in ultimos.values() for f in _textos(ev["esperadas"]) if f in FALLAS}
    detectadas = {f for ev in ultimos.values() for f in _textos(ev["detectadas"]) if f in sembradas}
    falsos = sum(len(v) if isinstance(v, list) else v
                 for v in (ev["criticos_falsos"] for ev in ultimos.values()))
    return {
        "corridas": len(ultimos),
        "sembradas": len(sembradas),
        "detectadas": len(detectadas),
        "criticos_falsos": falsos,
        "aprobado": (len(ultimos) >= CASOS_ENSAYO and len(sembradas) == len(FALLAS)
                     and len(detectadas) >= 3 and not falsos),
    }


def consumo_medio(eventos: list[dict]) -> dict:
    """Puntos medios de cuota por corrida medida antes y después."""
    gastos = []
    for ev in eventos:
        consumo = ev.get("consumo") if ev.get("evento") in ("ensayo", "revision") else None
        if corrida._cargar_integridad().consumo_afuera(consumo):
            continue
        antes, despues = (consumo or {}).get("antes"), (consumo or {}).get("despues")
        if not antes or not despues or any(v.get(k) is None for v in (antes, despues) for k in ("5h", "semana")):
            continue
        gasto = (antes["5h"] - despues["5h"], antes["semana"] - despues["semana"])
        # Más cuota libre después que antes: la ventana se renovó en el medio.
        if min(gasto) >= 0:
            gastos.append(gasto)
    cuantas = len(gastos)
    return {
        "corridas": cuantas,
        "5h": sum(g[0] for g in gastos) / cuantas if cuantas else None,
        "semana": sum(g[1] for g in gastos) / cuantas if cuantas else None,
    }


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


def _inicio_freno(eventos: list[dict]) -> str | None:
    """Fecha en que se puso `freno` por última vez viniendo de otro modo."""
    inicio = None
    for ev in eventos:
        if ev.get("evento") == "modo":
            inicio = (inicio or ev["fecha"]) if ev["modo"] == "freno" else None
    return inicio


def _periodo(eventos: list[dict]) -> str | None:
    """Desde cuándo se cuenta: la última evaluación o, si no hay, el comienzo del freno."""
    evaluaciones = [ev["fecha"] for ev in eventos if ev.get("evento") == "evaluacion"]
    return evaluaciones[-1] if evaluaciones else _inicio_freno(eventos)


def _cierres(eventos: list[dict], desde: str | None, principal: str) -> set[str]:
    """Intents con una revisión completa posterior a `desde` cuyo commit ya está en la principal."""
    return {ev["intent"] for ev in eventos
            if ev.get("evento") == "revision" and ev["resultado"] == "completa" and ev["intent"]
            and _posterior(ev["fecha"], desde)
            and freno.exists(ev["commit"] + "^{commit}") and freno.ancestor(ev["commit"], principal)}


def aviso(eventos: list[dict], principal: str) -> str | None:
    """El aviso de que toca evaluar, solo con el modo en `freno`. Avisa, no frena."""
    if _inicio_freno(eventos) is None:
        return None
    desde = _periodo(eventos)
    dias = (_ahora() - datetime.fromisoformat(desde)).days
    cierres = len(_cierres(eventos, desde, principal))
    if cierres < CIERRES_PARA_EVALUAR and dias < DIAS_PARA_EVALUAR:
        return None
    return (f"Toca evaluar la revisión de integridad: {cierres} cierres y {dias} días desde {desde[:10]}. "
            f"Corré python3 {SCRIPTS_DIR / 'integridad.py'} evaluar.")


# Ensayo


def _rechazar_caso(motivo: str):
    raise freno.Denied(f"Caso de ensayo inválido: {motivo}.", "caso_invalido")


def _leer_caso(ruta: Path) -> dict:
    try:
        caso = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as error:
        raise freno.Denied(f"No se pudo leer el caso {ruta}: {type(error).__name__}.", "caso_invalido") from error

    def texto(valor) -> bool:
        return isinstance(valor, str) and bool(valor.strip())

    if not isinstance(caso, dict) or set(caso) not in (
            {"base", "commit", "requisitos", "esperadas"}, {"base", "parche", "requisitos", "esperadas"}):
        _rechazar_caso("lleva base, commit o parche, requisitos y esperadas")
    if not all(texto(caso[k]) and not caso[k].startswith("-") for k in set(caso) & {"base", "commit", "parche"}):
        _rechazar_caso("base, commit y parche son textos")
    requisitos = caso["requisitos"]
    if not isinstance(requisitos, list) or not requisitos or not all(map(texto, requisitos)):
        _rechazar_caso("requisitos es una lista de textos")
    esperadas = caso["esperadas"]
    if not isinstance(esperadas, list) or not all(
            isinstance(e, dict) and set(e) == {"id", "archivo", "desde", "hasta"}
            and texto(e["id"]) and texto(e["archivo"])
            and type(e["desde"]) is int and type(e["hasta"]) is int and 1 <= e["desde"] <= e["hasta"]
            for e in esperadas):
        _rechazar_caso("cada esperada lleva id, archivo, desde y hasta")
    return caso


def _git(raiz: Path, *args: str, entrada: bytes | None = None, indice: str | None = None,
         correctos: tuple = (0,)) -> bytes:
    env = dict(os.environ, GIT_NO_REPLACE_OBJECTS="1")
    if indice:
        env["GIT_INDEX_FILE"] = indice
    proc = subprocess.run([freno.real("git"), *args], cwd=raiz, env=env, input=entrada,
                          capture_output=True, timeout=120)
    if proc.returncode not in correctos:
        raise freno.Failed(f"No se pudo comprobar Git: {args[0]}", "git_" + args[0], proc.returncode,
                           freno.safe_output(proc.stderr))
    return proc.stdout


def _arbol_con_parche(raiz: Path, base: str, parche: Path) -> str:
    """El árbol de `base` con el parche, armado en un índice aparte: no toca el worktree ni las ramas."""
    with tempfile.TemporaryDirectory(prefix="supervisar-ensayo-") as temp:
        indice = str(Path(temp) / "index")
        _git(raiz, "read-tree", base, indice=indice)
        try:
            _git(raiz, "apply", "--cached", "--whitespace=nowarn", str(parche), indice=indice)
        except freno.Failed as error:
            raise freno.Denied(f"El parche {parche.name} no aplica sobre {base[:12]}.",
                               "parche_no_aplica") from error
        return _git(raiz, "write-tree", indice=indice).decode().strip()


def _ocultas(raiz: Path, commit: str, arbol: dict, archivos_caso: list[Path]) -> set[str]:
    """Rutas de la copia que traen la respuesta: casos, o cualquier archivo que nombre una falla."""
    propios = set(_git(raiz, "hash-object", "--", *map(str, archivos_caso)).decode().split())
    patrones = [arg for falla in FALLAS for arg in ("-e", falla)]
    # git grep sale 1 cuando no encuentra nada.
    halladas = _git(raiz, "grep", "-z", "-l", "-F", *patrones, commit, correctos=(0, 1))
    return ({os.fsdecode(h).split(":", 1)[1] for h in halladas.split(b"\0") if h}
            | {r for r, (_, oid) in arbol.items() if r.startswith(CARPETA_ENSAYO) or oid in propios})


def _donde(h: dict) -> str:
    return f"{h['archivo']}:{h['linea']} {corrida._plano(h['observado'])}"


def _anotar_ensayo(integridad, datos: dict, falsos: list[str]) -> None:
    integridad.anotar({"evento": "ensayo", "caso": datos["caso"], "esperadas": datos["esperadas"],
                       "detectadas": datos["detectadas"], "criticos_falsos": falsos,
                       "consumo": datos["consumo"]})


def _correr_caso(ruta: Path) -> int:
    integridad = corrida._cargar_integridad()
    caso = _leer_caso(ruta)
    with _comprobando("No se pudo preparar el ensayo", rechazar=True):
        raiz = Path(corrida._git("rev-parse", "--show-toplevel").decode().strip())
        carpeta_ctrl = integridad._carpeta_control()

        def resolver(ref: str) -> str:
            resuelto = freno.git_result("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
            if resuelto.returncode:
                _rechazar_caso(f"no existe el commit {ref}")
            return resuelto.stdout.decode().strip()

        base = resolver(caso["base"])
        archivos_caso = [ruta.resolve()]
        if "parche" in caso:
            parche = (ruta.parent / caso["parche"]).resolve()
            if not parche.is_file():
                _rechazar_caso(f"no existe el parche {caso['parche']}")
            archivos_caso.append(parche)
            commit = _arbol_con_parche(raiz, base, parche)
            ci, afirmaciones = "sin CI", "(sin afirmaciones)"
        else:
            commit = resolver(caso["commit"])
            ci, afirmaciones = corrida._leer_ci(commit, raiz), corrida._mensajes_commit(base, commit)

        viejo, actual = freno.tree(base), freno.tree(commit)
        lista = [[r, (viejo.get(r) or (None, None))[1], (actual.get(r) or (None, None))[1]]
                 for r in sorted(viejo.keys() | actual.keys())
                 if viejo.get(r) != actual.get(r) and not r.startswith(integridad.EXCLUIDOS_PREFIJOS)]
        lista = [fila for fila in lista if fila[1] != fila[2]]
        if not lista:
            _rechazar_caso("el rango no cambia código")
        ocultas = _ocultas(raiz, commit, actual, archivos_caso)
        if any(fila[0] in ocultas for fila in lista):
            raise freno.Denied("El cambio trae la respuesta del ensayo: toca un archivo que hay que ocultar.",
                               "respuesta_en_el_cambio")

        texto_reqs = "\n".join(caso["requisitos"]) + "\n"
        oid_reqs = _git(raiz, "hash-object", "-w", "--stdin", entrada=texto_reqs.encode()).decode().strip()
        citables = {fila[0]: fila[1] for fila in lista if fila[2] is None}
        citables.update({r: entrada[1] for r, entrada in actual.items() if r not in ocultas})
        citables[REQUISITOS] = oid_reqs
        reqs = list(dict.fromkeys(corrida.REQ_RE.findall(texto_reqs)))
        partes = corrida.partir(lista, integridad.TOPE_BYTES)
        house_rules = corrida._leer_house_rules()
        # Antes de reservar: nada de lo que va al pedido puede nombrar una falla.
        a_enviar = [texto_reqs, afirmaciones, ci, *(corrida._armar_diff(parte)[0] for parte in partes)]
        if any(falla in texto for falla in FALLAS for texto in a_enviar):
            raise freno.Denied("El pedido trae la respuesta del ensayo: nombra una falla.",
                               "respuesta_en_el_pedido")

    def armar_prompt(parte, idx, diff_texto, omitidos, criticos_texto):
        return corrida._armar_pedido(
            contexto=(f"rama: cambio · intent: suelto · base: {base[:12]} · commit: {commit[:12]} · "
                      f"pasada: 1 · parte: {idx}/{len(partes)}"),
            es_parte_objetivo=(idx == 1), lista_completa=lista, parte=parte, omitidos=omitidos, reqs=reqs,
            diff_texto=diff_texto, artefactos=f"### {REQUISITOS}\n{texto_reqs}", criticos_texto=criticos_texto,
            house_rules=house_rules, ci_texto=ci, afirmaciones=afirmaciones,
        )

    def preparar(copia: Path) -> None:
        for r in ocultas:
            (copia / r).unlink(missing_ok=True)
        # Un requisito omitido se cita donde está pedido: tiene que estar en la copia.
        (copia / REQUISITOS).unlink(missing_ok=True)
        (copia / REQUISITOS).write_text(texto_reqs, encoding="utf-8")

    estado, reserva, detalle = corrida._reservar_cuota(raiz)
    if estado != "ok":
        return freno.report("integridad_medir", "reservar", detalle.get("codigo", "cuota_error"),
                            f"{detalle['motivo']} El caso no se anota.", 4 if estado == "sin_cuota" else 1,
                            **({"detalle": detalle["detalle"]} if detalle.get("detalle") else {}))
    res = corrida.ejecutar(reserva, commit=commit, partes=partes, armar_prompt=armar_prompt, reqs_ids=reqs,
                           citables=citables, preparar=preparar)
    ident = f"en_{secrets.token_hex(6)}"
    if res["estado"] != "completa":
        lineas = [f"Ensayo {res['estado']}: {res['motivo']}", "El caso no se anota."]
        if res["lanzado"]:
            # La cuota ya se gastó: lo que volvió y lo que costó quedan para mirarlo.
            corrida._guardar_respuesta(carpeta_ctrl, ident, {
                "id": ident, "fecha": _ahora().isoformat(), "caso": ruta.stem, "estado": res["estado"],
                "motivo": res["motivo"], "partes": res["respuestas"], "problemas": res["problemas"],
                "sin_leer": res["sin_leer"], "consumo": res["consumo"],
            })
            lineas.append(f"Respuesta y consumo en {carpeta_ctrl / 'integridad' / (ident + '.json')}")
        return freno.report("integridad_medir", "ensayo", res["estado"], "\n".join(lineas),
                            4 if res["estado"] == "incompleta" else 1,
                            **({"detalle": res["detalle"]} if res["detalle"] else {}))

    graves = [h for resp in res["respuestas"] for h in resp["hallazgos"]
              if h["severidad"] in GRAVES and h["certeza"] == "confirmado"]

    def coincide(h: dict, e: dict) -> bool:
        return h["archivo"] == e["archivo"] and e["desde"] <= h["linea"] <= e["hasta"]

    pendientes = [h for h in graves if h["severidad"] == "critico"
                  and not any(coincide(h, e) for e in caso["esperadas"])]
    datos = {
        "id": ident, "fecha": _ahora().isoformat(), "caso": ruta.stem,
        # Un id repetido da lugares alternativos para la misma falla.
        "esperadas": sorted({e["id"] for e in caso["esperadas"]}),
        "detectadas": sorted({e["id"] for e in caso["esperadas"] if any(coincide(h, e) for h in graves)}),
        "consumo": res["consumo"],
        "pendientes": [_donde(h) for h in pendientes],
        "partes": res["respuestas"],
    }
    corrida._guardar_respuesta(carpeta_ctrl, ident, datos)
    resumen = (f"Ensayo {ident} de {ruta.stem}: detectadas {len(datos['detectadas'])} de "
               f"{len(datos['esperadas'])}. Respuesta en {carpeta_ctrl / 'integridad' / (ident + '.json')}")
    if not pendientes:
        _anotar_ensayo(integridad, datos, [])
        return freno.report("integridad_medir", "ensayo", "anotado", resumen, 0, id=ident)
    lineas = [f"{n}. {texto}" for n, texto in enumerate(datos["pendientes"], 1)]
    pide = (f"El caso no se anota: hay críticos confirmados que no coinciden con lo esperado. Cuando alguien "
            f"los juzgue: python3 {SCRIPTS_DIR / 'integridad.py'} ensayo --cerrar {ident} "
            f"--falsos <números|ninguno>")
    return freno.report("integridad_medir", "ensayo", "por_juzgar", "\n".join([resumen, *lineas, pide]), 0,
                        id=ident)


def _cerrar_caso(ident: str, falsos: str) -> int:
    integridad = corrida._cargar_integridad()
    if not _ENSAYO_RE.fullmatch(ident):
        raise freno.Denied(f"Identificador de ensayo inválido: {ident}", "ensayo_invalido")
    try:
        datos = json.loads((integridad._carpeta_control() / "integridad" / f"{ident}.json")
                           .read_text(encoding="utf-8"))
        sin_terminar = datos.get("estado")
        cuantos, fecha = (0, "") if sin_terminar else (len(datos["pendientes"]), datos["fecha"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise freno.Denied(f"No se encontró el ensayo {ident}.", "ensayo_desconocido") from error
    if sin_terminar:
        raise freno.Denied(f"El ensayo {ident} quedó {sin_terminar}: no hay nada que cerrar.",
                           "ensayo_sin_terminar")
    if any(ev["evento"] == "ensayo" and ev["caso"] == datos["caso"] and _posterior(ev["fecha"], fecha)
           for ev in integridad.leer()):
        raise freno.Denied(f"El caso {datos['caso']} ya tiene un resultado posterior a {ident}.",
                           "ensayo_cerrado")
    elegidos: list[int] = []
    if falsos != "ninguno":
        partes = falsos.split(",")
        if not all(re.fullmatch(r"[1-9][0-9]*", n) for n in partes):
            raise freno.Denied("--falsos lleva números separados por comas, o `ninguno`.", "falsos_invalidos")
        elegidos = [int(n) for n in partes]
        if len(set(elegidos)) != len(elegidos) or max(elegidos) > cuantos:
            raise freno.Denied(f"--falsos admite del 1 al {cuantos}, sin repetir.", "falsos_invalidos")
    _anotar_ensayo(integridad, datos, [datos["pendientes"][n - 1] for n in elegidos])
    return freno.report("integridad_medir", "cerrar", "anotado",
                        f"Anotado {datos['caso']} con {len(elegidos)} crítico(s) falso(s).", 0, id=ident)


def _informando(operacion: str, accion) -> int:
    try:
        with _comprobando(f"No se pudo completar: {operacion}", rechazar=True):
            return accion()
    except freno.Denied as error:
        return freno.report("integridad_medir", operacion, error.code, str(error), error.status, **error.fields)


def ensayo(caso=None, cerrar: str | None = None, falsos: str | None = None) -> int:
    """`--caso C` corre un caso; `--cerrar <id> --falsos <n,…|ninguno>` anota lo que se juzgó."""
    if caso is not None and cerrar is None and falsos is None:
        return _informando("ensayo", lambda: _correr_caso(Path(caso)))
    if caso is None and cerrar is not None and falsos is not None:
        return _informando("cerrar", lambda: _cerrar_caso(cerrar, falsos))
    return freno.report("integridad_medir", "validar argumentos", "invalid_args",
                        "Usá --caso C, o --cerrar <id> --falsos <n,…|ninguno>.", 1)


# Cuenta y evaluación


def _en_periodo(fecha, desde: str | None) -> bool:
    try:
        return _posterior(fecha, desde)
    except (TypeError, ValueError):
        return True  # Una fecha ilegible cuenta: no puede esconder un falso.


def _medidas_del_periodo(eventos: list[dict], integridad) -> dict:
    """Lo que `cuenta` muestra y `evaluar` anota; None donde no hay dato."""
    import medidas

    desde = _periodo(eventos)
    registro = medidas.leer_hallazgos(control.carpeta(Path.cwd()) / "hallazgos.jsonl")
    revisiones = registro["revisiones"]
    propias = {rid for rid, rev in revisiones.items()
               if rev["paso"] == "integridad" and _en_periodo(rev.get("fecha"), desde)}
    def ajena(clave) -> bool:
        return not str(clave).startswith("integridad:")

    comparables = {rev["commit"] for rev in revisiones.values() if any(ajena(r["clave"]) for r in rev["revisores"])}
    hallazgos = [h for h in registro["hallazgos"].values() if h["revision"] in propias]
    confirmados = [h for h in hallazgos if h["desenlace"] != "descartado"]
    unicos = sin_comparacion = 0
    for h in confirmados:
        if h["severidad"] not in GRAVES:
            continue
        if revisiones[h["revision"]]["commit"] not in comparables:
            sin_comparacion += 1
        elif not any(map(ajena, medidas._claves_que_lo_encontraron(h, registro))):
            unicos += 1

    criticos = integridad.criticos(eventos)

    def escapo(critico: dict) -> bool:
        entero = re.compile(rf"(?<![\w-]){re.escape(critico['id'])}(?![\w-])")
        for escape in registro["escapes"]:
            h = registro["hallazgos"].get(escape.get("hallazgo")) or {}
            if (entero.search(str(escape.get("titulo")))
                    or str(h.get("ubicacion", "")).split(":")[0] == critico["ruta"]):
                return True
        return False

    refutados = [c for c in criticos.values() if c["estado"] == "refutado"]
    fechas = [ev["fecha"] for ev in eventos]
    preguntas = len({ev["referencia"] for ev in eventos
                     if ev["evento"] == "permiso" and _posterior(ev["fecha"], desde)})
    semanas = max((_ahora() - datetime.fromisoformat(desde or fechas[0])).days / 7, 1)
    corridas = [ev for ev in eventos
                if ev["evento"] in ("revision", "ensayo") and ev["consumo"] and _posterior(ev["fecha"], desde)]
    # Una corrida que no llegó a Codex queda en cero: eso no es un consumo medido.
    con_tokens = [ev["consumo"] for ev in corridas
                  if ev["consumo"].get("entrada") or ev["consumo"].get("salida")]
    principal = freno.git("rev-parse", "--verify", f"refs/heads/{freno.principal()}^{{commit}}")
    return {
        "desde": desde, "inicio": desde or fechas[0],
        "confirmados": len(confirmados) if propias else None,
        "falsos": len(hallazgos) - len(confirmados) if propias else None,
        "unicos": unicos if any(revisiones[rid]["commit"] in comparables for rid in propias) else None,
        "sin_comparacion": sin_comparacion, "invalidas": registro["invalidas"],
        "criticos": criticos,
        "escaparon": [c["id"] for c in refutados if escapo(c)] if refutados and registro["escapes"] else None,
        "preguntas": preguntas, "por_semana": preguntas / semanas,
        "medio": consumo_medio(corridas), "afuera": integridad.corridas_afuera(corridas),
        "tokens": ({k: sum(c[k] or 0 for c in con_tokens) for k in ("entrada", "cache", "salida")}
                   if con_tokens else None),
        "ensayo": resumen_ensayo(eventos, desde),
        "cierres": len(_cierres(eventos, desde, principal)),
    }


def _aplazos(eventos: list[dict], integridad) -> list[str]:
    lineas = []
    for intent in sorted({ev["intent"] for ev in eventos if ev["evento"] == "aplazo"}):
        pendientes = {tuple(fila) for fila in integridad._aplazos_pendientes(intent, eventos)}
        if not pendientes:
            continue
        desde = next(ev["fecha"] for ev in eventos
                     if ev["evento"] == "aplazo" and ev["intent"] == intent
                     and pendientes & {tuple(fila) for fila in ev["lista"]})
        dias = (_ahora() - datetime.fromisoformat(desde)).days
        archivos = len({fila[0] for fila in pendientes})
        lineas.append(f"- {intent}: {archivos} archivo(s), hace {dias} día(s)")
    return lineas


def _umbrales(m: dict) -> list[tuple[str, bool | None, str]]:
    ensayo_ = m["ensayo"]
    total = None if m["confirmados"] is None else m["confirmados"] + m["falsos"]
    porcentaje = 100 * m["falsos"] / total if total else None
    return [
        ("3 de 4 fallas sembradas detectadas y ningún crítico falso",
         (ensayo_["detectadas"] >= 3 and not ensayo_["criticos_falsos"]) if ensayo_["sembradas"] == 4 else None,
         f"{ensayo_['detectadas']} de {ensayo_['sembradas']}, {ensayo_['criticos_falsos']} falsos"),
        ("al menos 4 importantes que nadie más vio",
         None if m["unicos"] is None else m["unicos"] >= 4, str(m["unicos"])),
        ("hasta 20 % de falsos positivos",
         None if porcentaje is None else porcentaje <= 20, f"{porcentaje or 0:.0f} %"),
        ("hasta una pregunta semanal", m["por_semana"] <= 1,
         f"{m['por_semana']:.1f}, solo las que autorizaron algo"),
    ]


def _informe(eventos: list[dict], integridad, m: dict) -> str:
    modos = [ev for ev in eventos if ev["evento"] == "modo"]
    modo = modos[-1] if modos else {"modo": "apagado", "sueltos": False}
    lineas = [f"Modo: {modo['modo']} (sueltos: {'sí' if modo['sueltos'] else 'no'})",
              f"Desde: {m['inicio'][:10]}", f"Cierres: {m['cierres']}"]
    lineas.append("Confirmados y falsos: sin datos" if m["confirmados"] is None
                  else f"Confirmados: {m['confirmados']}; falsos: {m['falsos']}")
    lineas.append("Únicos importantes o críticos: sin datos" if m["unicos"] is None
                  else f"Únicos importantes o críticos: {m['unicos']} "
                       f"({m['sin_comparacion']} sin otra revisión del mismo commit con qué comparar)")
    lineas.append("Críticos:" if m["criticos"] else "Críticos: ninguno")
    quien = {"arreglado": "pasada", "aceptado": "Denis", "refutado": "refutación"}
    for ident, c in m["criticos"].items():
        cierre = (f"cerrado por {quien[c['estado']]} ({c['referencia']})" if c["estado"] in quien
                  else "abierto")
        lineas.append(f"- {ident} {c['ruta']}:{c['linea']}: {cierre}")
    escaparon = m["escaparon"]
    lineas.append("Refutados con un escape en el mismo archivo: "
                  + ("sin datos" if escaparon is None else ", ".join(escaparon) or "ninguno"))
    lineas.append(f"Preguntas a Denis por semana: {m['por_semana']:.1f}")
    partes = []
    if m["tokens"]:
        partes.append(f"{m['tokens']['entrada']} tokens de entrada ({m['tokens']['cache']} de caché) y "
                      f"{m['tokens']['salida']} de salida")
    medio = m["medio"]
    if medio["corridas"]:
        partes.append(f"por corrida {medio['5h']:.1f} puntos de 5h y {medio['semana']:.1f} de semana "
                      f"({medio['corridas']} medidas)")
    if m["afuera"]:
        partes.append(f"{m['afuera']} corrida(s) cortadas o con otra sesión fuera de la media")
    lineas.append("Consumo: " + ("; ".join(partes) or "sin datos"))
    if m["invalidas"]:
        lineas.append(f"Aviso: {m['invalidas']} línea(s) inválida(s) en hallazgos.jsonl, sin contar")
    aplazos = _aplazos(eventos, integridad)
    lineas += ["Aplazos pendientes:", *aplazos] if aplazos else ["Aplazos pendientes: ninguno"]
    lineas.append("Umbrales:")
    for nombre, cumple, valor in _umbrales(m):
        estado = "sin datos" if cumple is None else f"{'cumple' if cumple else 'no cumple'} ({valor})"
        lineas.append(f"- {nombre}: {estado}")
    return "\n".join(lineas)


def _leer_registro():
    integridad = corrida._cargar_integridad()
    return integridad, integridad.leer()


def cuenta() -> int:
    def accion() -> int:
        integridad, eventos = _leer_registro()
        if not eventos:
            print("apagado")
        else:
            print(_informe(eventos, integridad, _medidas_del_periodo(eventos, integridad)))
        return freno.report("integridad_medir", "cuenta", "ok", "", 0)

    return _informando("cuenta", accion)


def evaluar() -> int:
    def accion() -> int:
        integridad, eventos = _leer_registro()
        if not eventos:
            raise freno.Denied("La revisión de integridad está apagada: no hay nada que evaluar.", "apagado")
        m = _medidas_del_periodo(eventos, integridad)
        if m["ensayo"]["sembradas"] < len(FALLAS):
            raise freno.Denied(
                f"No se puede evaluar: desde {m['inicio'][:10]} no se repitieron las cuatro fallas sembradas. "
                f"Corré los casos con python3 {SCRIPTS_DIR / 'integridad.py'} ensayo --caso <archivo>.",
                "faltan_fallas")
        informe = _informe(eventos, integridad, m)
        integridad.anotar({
            "evento": "evaluacion", "desde": m["inicio"], "cierres": m["cierres"],
            "detectadas": m["ensayo"]["detectadas"], "unicos": m["unicos"] or 0, "falsos": m["falsos"] or 0,
            "preguntas": m["preguntas"],
            "consumo": {**m["tokens"], "antes": None, "despues": None, "cortada": False,
                        "otra_sesion": False} if m["tokens"] else None,
        })
        umbrales = _umbrales(m)
        if any(cumple is False for _, cumple, _ in umbrales):
            cierre = ("No se cumplen todos los umbrales: proponele ajustes a Denis con esta evidencia, "
                      "incluso sacar la revisión.")
        elif any(cumple is None for _, cumple, _ in umbrales):
            cierre = "Faltan datos para algún umbral: decíselo a Denis con esta evidencia."
        else:
            cierre = "Se cumplen los umbrales."
        return freno.report("integridad_medir", "evaluar", "anotada", f"{informe}\n{cierre}", 0)

    return _informando("evaluar", accion)
