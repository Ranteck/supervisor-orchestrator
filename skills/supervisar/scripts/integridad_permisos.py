#!/usr/bin/env python3
"""Críticos y permisos de la revisión de integridad (paso 3).

Expone `refutar`, `pedir` y `habilitar` para `integridad.py`, que importa este
módulo recién al usar esos subcomandos.

Salida: 0 ok, 4 rechazado (freno.Denied), 1 no se pudo comprobar (freno.Failed).
"""
import json
import os
from pathlib import Path
import re
import sys

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import control  # noqa: E402
import genai  # noqa: E402
import pruebas  # noqa: E402

freno = pruebas.freno
_comprobando = pruebas._comprobando

MAX_EVIDENCIA = 8000
MAX_RESUMEN = 500
MAX_DESPACHOS = 64 * 1024 * 1024
MAX_PASADAS = 3
_MSG_RE = re.compile(r"^msg_[\w-]+$")


def _cargar_integridad():
    main = sys.modules.get("__main__")
    archivo = getattr(main, "__file__", None)
    if archivo and Path(archivo).resolve() == SCRIPTS_DIR / "integridad.py":
        return main
    import integridad
    return integridad


def _cargar_medir():
    try:
        import integridad_medir
        return integridad_medir
    except ModuleNotFoundError as error:
        if error.name != "integridad_medir":
            raise
        raise freno.Denied(
            "No está disponible integridad_medir.py; no se puede pedir modo freno todavía",
            "sin_integridad_medir",
        ) from error


def _cli() -> str:
    return f"python3 {SCRIPTS_DIR / 'integridad.py'}"


def _huella_datos(datos: dict) -> str:
    return freno.digest(freno.canonical(datos).encode("utf-8"))


def _contexto_repo() -> str:
    nombre = control.carpeta(Path.cwd()).parent.parent.name
    return freno.visible(nombre or "repo")


def _fmt_num(valor) -> str:
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    if isinstance(valor, float):
        return f"{valor:.1f}"
    return str(valor)


def _recortar(texto: str, maximo: int) -> str:
    if len(texto) <= maximo:
        return texto
    if maximo <= 1:
        return texto[:maximo]
    return texto[:maximo - 1] + "…"


def _otra_historia(rev: dict, rev_origen: dict | None) -> bool:
    """Si consta que la revisión no desciende de donde nació el crítico; sin los commits no consta."""
    return rev_origen is not None and _cargar_integridad().desciende(rev.get("commit"), rev_origen.get("commit")) is False


def _exigir_abierto(crit: dict, eventos: list[dict]) -> None:
    """Un suelto arreglado desde otra historia sigue abierto en la suya: hace falta poder salir."""
    if crit["estado"] != "abierto" and not _cargar_integridad().cerrado_desde_otra_historia(crit, eventos):
        raise freno.Denied(
            f"El crítico {crit['id']} no está abierto (estado: {crit['estado']})",
            "critico_cerrado",
        )


def _ultima_revision_completa(eventos: list[dict], crit: dict, rev_origen: dict | None) -> dict | None:
    """Última revisión completa del mismo cambio que el crítico."""
    intent_sel = crit["intent"]
    rutas_ref = {fila[0] for fila in rev_origen["lista"]} if rev_origen else {crit["ruta"]}
    for ev in reversed(eventos):
        if ev.get("evento") != "revision" or ev.get("resultado") != "completa":
            continue
        if ev.get("intent") != intent_sel:
            continue
        # En un suelto, la de otra rama no es del mismo cambio aunque comparta archivos.
        if intent_sel is None and (not rutas_ref & {fila[0] for fila in ev["lista"]}
                                   or _otra_historia(ev, rev_origen)):
            continue
        return ev
    return None


def _estado_replica(eventos: list[dict], crit: dict) -> str:
    """Qué pasó con la réplica: la corrida la contesta en la siguiente completa del mismo cambio."""
    replicado = next((i for i, ev in enumerate(eventos)
                      if ev["evento"] == "replica" and ev["critico"] == crit["id"]), None)
    if replicado is None:
        return ""
    rev_origen = next((ev for ev in eventos
                       if ev["evento"] == "revision" and ev["id"] == crit["revision"]), None)
    mantenido = any(
        ev["evento"] == "revision" and ev["resultado"] == "completa"
        and (ev["intent"] == crit["intent"] if crit["intent"] is not None
             else _cargar_integridad().critico_del_cambio(crit, {fila[0] for fila in ev["lista"]}, eventos)
             and not _otra_historia(ev, rev_origen))
        for ev in eventos[replicado + 1:]
    )
    return " Otro agente lo discute y Codex ya lo mantuvo." if mantenido else " Otro agente lo discute."


def _verificar_despacho_no_codex(worker: str, run: str) -> None:
    ruta = Path.home() / ".local" / "state" / "supervisar" / "despachos.jsonl"
    crudo, error = control._leer_archivo_regular(ruta, MAX_DESPACHOS)
    if error == "missing":
        raise freno.Denied(
            f"No se sabe el proveedor del worker {worker}: falta despachos.jsonl",
            "proveedor_desconocido",
        )
    if error is not None:
        raise freno.Failed(
            f"No se pudo leer despachos.jsonl ({error})",
            "despachos_ilegibles",
        )
    coincidencias: list[dict] = []
    for linea in crudo.splitlines():
        if not linea.strip():
            continue
        try:
            fila = json.loads(linea.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            continue
        if isinstance(fila, dict) and fila.get("evento") == "despacho" and fila.get("despacho") == worker:
            coincidencias.append(fila)
    if not coincidencias:
        raise freno.Denied(
            f"No se sabe el proveedor del worker {worker}: no tiene línea en despachos.jsonl",
            "proveedor_desconocido",
        )
    for fila in coincidencias:
        if fila.get("run") is not None and fila.get("run") != run:
            raise freno.Denied(
                f"La línea de despachos.jsonl para {worker} corresponde a otro run",
                "otro_despacho",
            )
        bolsa = fila.get("bolsa")
        ejecutor = fila.get("ejecutor")
        if (not isinstance(bolsa, str) or not bolsa.strip()
                or not isinstance(ejecutor, str) or not ejecutor.strip()):
            raise freno.Denied(
                f"No se sabe el proveedor del worker {worker}: falta bolsa o ejecutor en despachos.jsonl",
                "proveedor_desconocido",
            )
        if (ejecutor.strip().casefold() == genai.PROVEEDOR_CODEX
                or genai.PROVEEDOR_CODEX in bolsa.strip().casefold()):
            raise freno.Denied(
                f"El worker {worker} es de Codex; no puede refutar un crítico de Codex",
                "worker_codex",
            )


def refutar(critico_id: str, worker: str, run: str | None = None, terminal: str | None = None) -> str:
    """Registra una réplica para el crítico abierto tras validar worker independiente y no de Codex."""
    integridad = _cargar_integridad()
    firma = pruebas._cargar_script("supervisar_firma", "firma")

    if not isinstance(critico_id, str) or not integridad._CRIT_RE.fullmatch(critico_id):
        raise freno.Denied(f"Identificador de crítico inválido: {critico_id!r}", "critico_invalido")
    if not isinstance(worker, str) or not integridad._CTX_RE.fullmatch(worker):
        raise freno.Denied(f"Identificador de worker inválido: {worker!r}", "worker_invalido")

    with _comprobando("No se pudo comprobar la refutación", rechazar=True):
        run_id = pruebas.run_actual() if run is None else run
        term = (os.environ.get("ORCA_TERMINAL_HANDLE", "").strip() if terminal is None else terminal.strip())
        if (not isinstance(run_id, str) or not firma._RUN_RE.fullmatch(run_id)
                or not term):
            raise freno.Denied("Falta run o terminal de quien pide", "datos_invalidos")

        eventos = integridad.leer()
        crit = integridad.criticos(eventos).get(critico_id)
        if crit is None:
            raise freno.Denied(f"No existe el crítico {critico_id}", "critico_inexistente")
        _exigir_abierto(crit, eventos)
        if any(ev["evento"] == "replica" and ev["critico"] == critico_id for ev in eventos):
            raise freno.Denied(
                f"El crítico {critico_id} ya tiene una réplica; la segunda se rechaza. "
                f"Pedile a Denis: {_cli()} pedir aceptar {critico_id}",
                "segunda_replica",
            )

        rev_origen = next(
            (ev for ev in eventos if ev["evento"] == "revision" and ev["id"] == crit["revision"]),
            None,
        )
        if rev_origen is None:
            raise freno.Denied(
                f"No se encontró la revisión {crit['revision']} donde nació {critico_id}",
                "sin_revision_origen",
            )

        principal = freno.principal()
        base = freno.git("rev-parse", "--verify", f"refs/heads/{principal}^{{commit}}")
        rutas_origen = {fila[0] for fila in rev_origen["lista"]}
        import integridad_correr
        origen = rev_origen["commit"]
        ultima = integridad_correr._ultima_pasada_activa(
            eventos, base, crit["intent"], rutas_origen,
            lambda posterior: (freno.exists(posterior + "^{commit}")
                               and integridad_correr._antecesor(origen, posterior)))
        if ultima is not None and ultima["pasada"] >= MAX_PASADAS:
            raise freno.Denied(
                f"Ya se hicieron {ultima['pasada']} pasadas de este cambio; Astra no puede contestar otra réplica. "
                f"Pedile a Denis: {_cli()} pedir aceptar {critico_id}",
                "limite_pasadas",
            )

        _verificar_despacho_no_codex(worker, run_id)

        try:
            mail = firma._orca_inbox()
            detalle = pruebas._orca(firma.estado, "worker-show", "--dispatch", worker, "--full")
            dispatch = detalle.get("dispatch") or {}
            if (not isinstance(dispatch, dict) or dispatch.get("id") != worker
                    or dispatch.get("runId") != run_id):
                raise freno.Denied("El despacho no coincide con el worker y run", "otro_despacho")
            objetivos = set(rutas_origen) or {crit["ruta"]}
            _, _, wd_msg, _, _ = firma.verificar_revisor(
                run_id, worker, [f"refutación {critico_id}"], objetivos, [term], mail,
                ruta_principal=crit["ruta"], slug=crit["intent"] or "", artefacto="integridad",
            )
        except firma.FirmaError as error:
            rechazo = freno.Denied if error.exit_code == 4 else freno.Failed
            raise rechazo(str(error), error.code) from error

        evidencia = wd_msg.get("body")
        if not isinstance(evidencia, str) or not evidencia.strip():
            raise freno.Denied("La evidencia del worker_done está vacía", "evidencia_vacia")
        if len(evidencia) > MAX_EVIDENCIA:
            raise freno.Denied(
                f"La evidencia ({len(evidencia)} caracteres) supera el tope de {MAX_EVIDENCIA}; "
                "no se recorta",
                "evidencia_larga",
            )

        integridad.anotar({
            "evento": "replica",
            "critico": critico_id,
            "worker": worker,
            "evidencia": evidencia,
        })

    return (
        f"Réplica registrada para {critico_id} ({worker}). "
        "El crítico sigue abierto hasta que Astra la conteste en la próxima pasada."
    )


def _ultimo_modo(eventos: list[dict]) -> dict | None:
    ultimo = None
    for ev in eventos:
        if ev.get("evento") == "modo":
            ultimo = ev
    return ultimo


def _armar_pregunta_modo(modo: str, sueltos: bool, eventos: list[dict]) -> tuple[str, str]:
    integridad = _cargar_integridad()
    if modo not in integridad.MODOS:
        raise freno.Denied(f"Modo inválido: {modo!r}", "modo_invalido")
    if sueltos and modo != "freno":
        raise freno.Denied("--sueltos solo vale con modo freno", "sueltos_sin_freno")

    consumo_info = None
    if modo == "freno":
        medir = _cargar_medir()
        resumen_ens = medir.resumen_ensayo(eventos)
        if resumen_ens.get("aprobado") is not True:
            faltas = []
            corridas = resumen_ens.get("corridas", 0)
            sembradas = resumen_ens.get("sembradas", 0)
            detectadas = resumen_ens.get("detectadas", 0)
            falsos = resumen_ens.get("criticos_falsos", 0)
            if corridas < 6:
                faltas.append(f"corridas {corridas}/6")
            if sembradas < 4:
                faltas.append(f"fallas sembradas {sembradas}/4")
            if detectadas < 3:
                faltas.append(f"detectadas {detectadas}/3")
            if falsos > 0:
                faltas.append(f"críticos falsos {falsos}")
            detalle = ", ".join(faltas) if faltas else "no cumple el ensayo"
            raise freno.Denied(
                f"No se puede pedir modo freno sin ensayo aprobado ({detalle})",
                "ensayo_no_aprobado",
            )
        if sueltos:
            consumo_info = medir.consumo_medio(eventos)
            if (not isinstance(consumo_info, dict)
                    or not consumo_info.get("corridas")
                    or consumo_info.get("5h") is None
                    or consumo_info.get("semana") is None):
                raise freno.Denied(
                    "No se puede pedir --sueltos sin consumo medido en el ensayo "
                    f"({integridad.corridas_afuera(eventos)} afuera por cortadas o con otra sesión)",
                    "sin_consumo_medido",
                )

    previo = _ultimo_modo(eventos)
    actual = "apagado" if previo is None else (
        "freno con sueltos" if previo["modo"] == "freno" and previo["sueltos"] else previo["modo"]
    )
    modo_desc = "freno con sueltos" if modo == "freno" and sueltos else modo
    contexto = _contexto_repo()
    version = _huella_datos({
        "que": "modo",
        "modo": modo,
        "sueltos": bool(sueltos),
        "previo": None if previo is None else {
            "modo": previo["modo"],
            "sueltos": previo["sueltos"],
            "referencia": previo["referencia"],
        },
    })

    if modo == "apagado":
        texto = f"La revisión de integridad queda apagada y deja de revisar o anotar. Si elegís b, sigue {actual}"
    elif modo == "ensayo":
        texto = f"La revisión de integridad anota lo que frenaría sin frenar merges. Si elegís b, sigue {actual}"
    elif not sueltos:
        texto = f"Los cierres de intent se frenan sin revisión completa; los sueltos solo se anotan. Si elegís b, sigue {actual}"
    else:
        c5h = _fmt_num(consumo_info["5h"])
        csem = _fmt_num(consumo_info["semana"])
        nc = consumo_info["corridas"]
        afuera = integridad.corridas_afuera(eventos)
        dejadas = f"; {afuera} afuera por cortadas o con otra sesión" if afuera else ""
        texto = (
            "Los cierres de intent y los sueltos protegidos se frenan sin revisión completa. "
            f"Consumo medio medido: {c5h} puntos de 5 h y {csem} de semana ({nc} corridas{dejadas}). "
            f"Si elegís b, sigue {actual}"
        )
    resumen = _recortar(texto, MAX_RESUMEN - len(freno.SOLO_OPCION)) + freno.SOLO_OPCION
    asunto = f"pregunta: ¿Pasás la revisión de integridad a {modo_desc} en {contexto}?"
    opciones = f"opciones: a) Pasar a {modo_desc} · b) Dejar el modo actual"
    sueltos_txt = "si" if sueltos else "no"
    cuerpo = (
        f"{opciones} · accion: modo · modo: {modo} · sueltos: {sueltos_txt}"
        f" · versión: {version} · contexto: {contexto} · resumen: {resumen}"
    )
    return asunto, cuerpo


def _armar_pregunta_aceptar(critico_id: str, eventos: list[dict]) -> tuple[str, str, dict, str]:
    integridad = _cargar_integridad()
    if not isinstance(critico_id, str) or not integridad._CRIT_RE.fullmatch(critico_id):
        raise freno.Denied(f"Identificador de crítico inválido: {critico_id!r}", "critico_invalido")
    crit = integridad.criticos(eventos).get(critico_id)
    if crit is None:
        raise freno.Denied(f"No existe el crítico {critico_id}", "critico_inexistente")
    _exigir_abierto(crit, eventos)
    rev_origen = next(
        (ev for ev in eventos if ev["evento"] == "revision" and ev["id"] == crit["revision"]),
        None,
    )
    ultima_rev = _ultima_revision_completa(eventos, crit, rev_origen)
    if ultima_rev is None:
        raise freno.Denied(
            f"No hay una revisión completa para el cambio de {critico_id}",
            "sin_revision_completa",
        )
    huella_lista = integridad.huella(ultima_rev["lista"])
    version = _huella_datos({
        "que": "aceptar",
        "critico": critico_id,
        "revision": ultima_rev["id"],
        "huella": huella_lista,
    })
    contexto = freno.visible(crit["intent"] or _contexto_repo())
    ubicacion = f"{freno.visible(crit['ruta'])}:{crit['linea']}" if crit["linea"] is not None else freno.visible(crit["ruta"])
    titulo = " ".join(freno.visible(crit["titulo"]).split())
    disputa = _estado_replica(eventos, crit)
    plantilla = ("Codex marcó un error crítico en {}: «{}».{} Con «a» el cambio entra sin arreglarlo; "
                 "con «b» sigue frenado")
    libre = MAX_RESUMEN - len(freno.SOLO_OPCION) - len(plantilla.format("", "", disputa))
    ubicacion = _recortar(ubicacion, libre - 1)
    titulo = _recortar(titulo, libre - len(ubicacion))
    resumen = plantilla.format(ubicacion, titulo, disputa) + freno.SOLO_OPCION
    asunto = f"pregunta: ¿Dejás entrar el cambio de {contexto} sin arreglar un error que marcó Codex?"
    opciones = "opciones: a) Dejarlo entrar sin arreglar · b) Mantenerlo frenado"
    cuerpo = (
        f"{opciones} · accion: aceptar · critico: {critico_id}"
        f" · versión: {version} · contexto: {contexto} · resumen: {resumen}"
    )
    return asunto, cuerpo, crit, huella_lista


def _criticos_abiertos_de_alcance(alc: dict, viejo: dict, actual: dict, eventos: list[dict],
                                  arbol: str | None = None, commit: str | None = None) -> list[dict]:
    integridad = _cargar_integridad()
    abiertos = [c for c in integridad.criticos(eventos).values() if c["estado"] == "abierto"]
    archivados = {c for c in alc["intents"] if integridad._archivado(c, viejo, actual)}
    rutas_entrantes = {fila[0] for fila in alc["lista"]}
    encontrados: dict[str, dict] = {}
    for c in abiertos:
        if c["intent"] is not None and (c["intent"] in archivados
                                        or (alc["lista"] and c["intent"] in alc["intents"])):
            encontrados[c["id"]] = c
    for c in integridad.sueltos_abiertos(alc, rutas_entrantes, arbol, eventos, commit=commit):
        encontrados[c["id"]] = c
    return [encontrados[k] for k in sorted(encontrados)]


def _armar_pregunta_saltear(rama: str, eventos: list[dict]) -> tuple[str, str, list[str]]:
    integridad = _cargar_integridad()
    if not isinstance(rama, str) or not rama.strip():
        raise freno.Denied("Indicá una rama válida", "rama_invalida")
    base, arbol = integridad._merge_de_rama(rama)
    viejo, actual = freno.tree(base), freno.tree(arbol)
    alc = integridad._alcance_con_arboles(viejo, actual)
    aplazos_por_intent: dict[str, list[list]] = {}
    for carpeta in sorted(alc["intents"]):
        pend = integridad._aplazos_pendientes(carpeta, eventos)
        if pend:
            aplazos_por_intent[carpeta] = pend
    if not alc["lista"] and not aplazos_por_intent:
        raise freno.Denied(
            f"No hay código ni aplazos pendientes para saltear en la rama {rama}",
            "nada_para_saltear",
        )

    huellas_saltear: list[str] = []
    if alc["lista"]:
        huellas_saltear.append(integridad.huella(alc["lista"]))
    for _, pend in sorted(aplazos_por_intent.items()):
        h = integridad.huella(pend)
        if h not in huellas_saltear:
            huellas_saltear.append(h)

    version = _huella_datos({
        "que": "saltear",
        "entrante": integridad.huella(alc["lista"]) if alc["lista"] else None,
        "aplazos": {c: integridad.huella(p) for c, p in sorted(aplazos_por_intent.items())},
    })
    contexto = freno.visible(rama)
    partes = []
    n_arch = len(alc["lista"])
    n_apl = sum(len(p) for p in aplazos_por_intent.values())
    if n_arch:
        partes.append(freno.plural(n_arch, "archivo", "archivos"))
    if n_apl:
        partes.append(freno.plural(n_apl, "aplazo pendiente", "aplazos pendientes"))
    alcance_txt = " y ".join(partes)
    abiertos = _criticos_abiertos_de_alcance(
        alc, viejo, actual, eventos, arbol, freno.git("rev-parse", "--verify", f"refs/heads/{rama}^{{commit}}"))
    aviso_crit = ""
    if abiertos:
        ids = ", ".join(c["id"] for c in abiertos)
        aviso_crit = (f". Este permiso no cierra "
                      f"{freno.plural(len(abiertos), 'error crítico abierto', 'errores críticos abiertos')} ({ids})")
    # El aviso va al final: si hay que recortar, no se pierde qué pasa con «a» ni con «b».
    texto = f"Con «a» el cambio entra sin que Codex lo revise ({alcance_txt}); con «b» sigue frenado{aviso_crit}"
    resumen = _recortar(texto, MAX_RESUMEN - len(freno.SOLO_OPCION)) + freno.SOLO_OPCION
    asunto = f"pregunta: ¿Salteás la revisión de integridad de {contexto}?"
    opciones = "opciones: a) Saltear la revisión · b) No saltear"
    cuerpo = (
        f"{opciones} · accion: saltear · rama: {contexto}"
        f" · versión: {version} · contexto: {contexto} · resumen: {resumen}"
    )
    return asunto, cuerpo, huellas_saltear


def pedir(que: str, *, modo: str | None = None, sueltos: bool = False,
          critico: str | None = None, rama: str | None = None) -> tuple[str, str]:
    """Arma asunto y cuerpo exactos de la pregunta para Denis."""
    with _comprobando("No se pudo armar la pregunta", rechazar=True):
        eventos = _cargar_integridad().leer()
        if que == "modo":
            return _armar_pregunta_modo(modo or "", sueltos, eventos)
        if que == "aceptar":
            asunto, cuerpo, _, _ = _armar_pregunta_aceptar(critico or "", eventos)
            return asunto, cuerpo
        if que == "saltear":
            asunto, cuerpo, _ = _armar_pregunta_saltear(rama or "", eventos)
            return asunto, cuerpo
    raise freno.Denied(f"Pedido desconocido: {que!r}", "pedido_invalido")


def _validar_respuesta_denis(estado, mail: list[dict], msg: str, asunto_esp: str, cuerpo_esp: str,
                             asunto_msg: str, cuerpo_msg: str) -> None:
    if (asunto_esp, cuerpo_esp) != (asunto_msg, cuerpo_msg):
        raise freno.Denied(
            "La pregunta no coincide con el estado actual; volvé a correr pedir y mandá la pregunta nueva",
            "pregunta_alterada",
        )
    respuesta = control.respuesta_de_denis(Path.cwd(), msg, mail=mail, estricta=True)
    if respuesta == "b":
        raise freno.Denied("Denis eligió no autorizar el cambio", "rechazada")
    if respuesta != "a":
        raise freno.Denied("Falta una respuesta exacta de aprobación", "sin_aprobacion")


def habilitar(msg: str) -> str:
    """Verifica la pregunta y la respuesta estricta de Denis, y anota el permiso en integridad.jsonl."""
    integridad = _cargar_integridad()
    if not isinstance(msg, str) or not _MSG_RE.fullmatch(msg):
        raise freno.Denied(f"Identificador de pregunta inválido: {msg!r}", "pregunta_invalida")

    estado = control._cargar_estado()
    with _comprobando("No se pudo comprobar la pregunta", rechazar=True):
        try:
            mail = estado.inbox()
        except estado.ReadError as error:
            raise freno.Failed(str(error), error.code) from error
        preguntas = [m for m in mail if m["id"] == msg]
        if len(preguntas) != 1:
            raise freno.Denied("Falta la pregunta", "sin_pregunta")
        pedida = preguntas[0]
        cuerpo = pedida["body"]
        asunto = re.sub(r" · reemplaza a msg_[\w-]+$", "", pedida["subject"])
        campos = estado.fields(cuerpo)
        accion = campos.get("accion")
        eventos = integridad.leer()

        if accion == "modo":
            modo = campos.get("modo", "")
            sueltos_raw = campos.get("sueltos", "")
            if sueltos_raw not in ("si", "no"):
                raise freno.Denied("Campo sueltos inválido en la pregunta", "pregunta_alterada")
            sueltos = sueltos_raw == "si"
            modos = [(i, ev) for i, ev in enumerate(eventos) if ev["evento"] == "modo"]
            previos_con_msg = [(i, ev) for i, ev in modos if ev["referencia"] == msg]
            if previos_con_msg:
                if modos[-1][1]["referencia"] != msg:
                    raise freno.Denied(
                        f"La pregunta {msg} ya se aplicó y el modo cambió después; pedí una pregunta nueva",
                        "pregunta_vieja",
                    )
                idx_ultimo = modos[-1][0]
                asunto_esp, cuerpo_esp = _armar_pregunta_modo(modo, sueltos, eventos[:idx_ultimo])
                _validar_respuesta_denis(estado, mail, msg, asunto_esp, cuerpo_esp, asunto, cuerpo)
                return f"Modo {modo} ya estaba habilitado por {msg}."
            asunto_esp, cuerpo_esp = _armar_pregunta_modo(modo, sueltos, eventos)
            _validar_respuesta_denis(estado, mail, msg, asunto_esp, cuerpo_esp, asunto, cuerpo)
            integridad.anotar({
                "evento": "modo",
                "modo": modo,
                "sueltos": sueltos,
                "referencia": msg,
            })
            desc = "freno con sueltos" if modo == "freno" and sueltos else modo
            return f"Modo de integridad actualizado a {desc} ({msg})."

        if accion == "aceptar":
            critico_id = campos.get("critico", "")
            idxs_msg = [
                i for i, ev in enumerate(eventos)
                if (ev["evento"] == "permiso" and ev["que"] == "aceptar"
                    and ev["critico"] == critico_id and ev["referencia"] == msg)
                or (ev["evento"] == "critico" and ev["id"] == critico_id
                    and ev["estado"] == "aceptado" and ev["referencia"] == msg)
            ]
            eventos_base = eventos[:min(idxs_msg)] if idxs_msg else eventos
            asunto_esp, cuerpo_esp, crit, huella_lista = _armar_pregunta_aceptar(critico_id, eventos_base)
            _validar_respuesta_denis(estado, mail, msg, asunto_esp, cuerpo_esp, asunto, cuerpo)
            tiene_permiso = any(
                ev["evento"] == "permiso" and ev["que"] == "aceptar"
                and ev["critico"] == critico_id and ev["huella"] == huella_lista
                and ev["referencia"] == msg
                for ev in eventos
            )
            tiene_critico = any(
                ev["evento"] == "critico" and ev["id"] == critico_id
                and ev["estado"] == "aceptado" and ev["referencia"] == msg
                for ev in eventos
            )
            if not tiene_permiso:
                integridad.anotar({
                    "evento": "permiso",
                    "que": "aceptar",
                    "huella": huella_lista,
                    "critico": critico_id,
                    "referencia": msg,
                })
            if not tiene_critico:
                integridad.anotar({
                    "evento": "critico",
                    "id": crit["id"],
                    "revision": crit["revision"],
                    "intent": crit["intent"],
                    "ruta": crit["ruta"],
                    "linea": crit["linea"],
                    "titulo": crit["titulo"],
                    "estado": "aceptado",
                    "referencia": msg,
                })
            if tiene_permiso and tiene_critico:
                return f"Crítico {critico_id} ya estaba aceptado por {msg}."
            return f"Crítico {critico_id} aceptado ({msg})."

        if accion == "saltear":
            rama = campos.get("rama", "")
            idxs_msg = [
                i for i, ev in enumerate(eventos)
                if ev["evento"] == "permiso" and ev["que"] == "saltear" and ev["referencia"] == msg
            ]
            eventos_base = eventos[:min(idxs_msg)] if idxs_msg else eventos
            asunto_esp, cuerpo_esp, huellas_saltear = _armar_pregunta_saltear(rama, eventos_base)
            _validar_respuesta_denis(estado, mail, msg, asunto_esp, cuerpo_esp, asunto, cuerpo)
            existentes = {
                ev["huella"] for ev in eventos
                if ev["evento"] == "permiso" and ev["que"] == "saltear" and ev["referencia"] == msg
            }
            nuevos = [h for h in huellas_saltear if h not in existentes]
            for h in nuevos:
                integridad.anotar({
                    "evento": "permiso",
                    "que": "saltear",
                    "huella": h,
                    "critico": None,
                    "referencia": msg,
                })
            if not nuevos:
                return f"Salteo para {rama} ya estaba habilitado por {msg}."
            return f"Salteo habilitado para {rama} ({len(nuevos)} permiso(s), {msg})."

        raise freno.Denied("La pregunta no corresponde a integridad", "pregunta_invalida")
