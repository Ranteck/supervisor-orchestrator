"""Une despachos.jsonl, lo que muestra Orca y el historial de cuotas (decisiones/2-medicion.md)."""

from collections import Counter, defaultdict
import json
import logging
import os
from pathlib import Path
from statistics import median
import sys

sys.path.append(str(Path(__file__).resolve().parents[2] / "supervisar" / "scripts"))

import medidas  # noqa: E402

estado = medidas.estado

_RESULTADOS = {
    "aceptado": "aceptado", "con_arreglo": "con arreglo", "fallido": "fallido",
    "cortado_por_cuota": "cortado por cuota", "en_curso": "en curso",
    "sin_clasificar": "sin clasificar", "sin_registro": "sin registro",
}
_CAMPOS = {"despacho": ("despacho", "tipo"), "espera": ("bolsa",)}
_OPCIONALES = ("run", "tarea", "terminal", "bolsa", "modelo")


def _fecha(valor):
    return medidas.parsear_fecha(valor)[0]


def _lineas(path):
    """(objetos, inválidas); un archivo que no existe no tiene líneas."""
    try:
        crudas = path.read_bytes().splitlines()
    except FileNotFoundError:
        return [], 0
    filas, invalidas = [], 0
    for cruda in crudas:
        if not cruda.strip():
            continue
        try:
            fila = json.loads(cruda)
        except ValueError:
            fila = None
        if isinstance(fila, dict):
            filas.append(fila)
        else:
            invalidas += 1
    return filas, invalidas


def _leer_registro(path):
    filas, invalidas = _lineas(path)
    eventos = {"despacho": [], "espera": []}
    horas = []
    for fila in filas:
        hora = _fecha(fila.get("hora"))
        if hora:
            horas.append(hora)
        nombre = fila.get("evento")
        if not isinstance(nombre, str):
            invalidas += 1
        elif nombre in _CAMPOS:
            if not hora or not all(isinstance(fila.get(c), str) and fila[c] for c in _CAMPOS[nombre]):
                invalidas += 1
                continue
            # `run` es null si no había un run ligado.
            limpia = {"run": None, **{c: fila[c] for c in _CAMPOS[nombre]}}
            limpia.update({c: fila[c] for c in _OPCIONALES if isinstance(fila.get(c), str)})
            eventos[nombre].append({**limpia, "hora": hora})
    return eventos, min(horas, default=None), invalidas


def _leer_historial(carpeta):
    """[(hora, bolsa, hay_ventana_agotada)] de las lecturas buenas."""
    lecturas, invalidas = [], 0
    for path in sorted(carpeta.glob("*.jsonl")):
        filas, malas = _lineas(path)
        invalidas += malas
        for fila in filas:
            hora, bolsa, ventanas = _fecha(fila.get("hora")), fila.get("bolsa"), fila.get("ventanas")
            if not hora or not isinstance(bolsa, str) or not (ventanas is None or isinstance(ventanas, dict)):
                invalidas += 1
            elif ventanas:
                libres = [v.get("libre") for v in ventanas.values() if isinstance(v, dict)]
                lecturas.append((hora, bolsa, any(isinstance(n, (int, float)) and n <= 1 for n in libres)))
    return lecturas, invalidas


def _leer_tipos():
    path = os.environ.get("SUPERVISAR_REPARTO") or Path(__file__).resolve().parents[1] / "assets/reparto.json"
    try:
        tipos = json.loads(Path(path).read_text(encoding="utf-8"))["tipos"]
        return {
            nombre: {"implementa": t["implementa"] is True, "arreglo": t["arreglo"] is True}
            for nombre, t in tipos.items()
        }, None
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        return {}, type(error).__name__


_OBJETIVO_ENLACE = "bot: ir a la pestaña"


def _todos_los_runs():
    """run-list pagina con `nextCursor`, sin el objeto `page` que espera estado.orca_rows."""
    operacion = "orca orchestration run-list"
    runs, vistos, cursor = [], set(), ()
    while True:
        data, request_id = estado._orca_result(
            ("orchestration", "run-list", "--limit", "100", *cursor), operacion, missing_run=False)
        filas = data.get("runs")
        if not isinstance(filas, list) or not all(isinstance(f, dict) and isinstance(f.get("id"), str) for f in filas):
            raise estado.ReadError(operacion, "invalid_rows", "falta una lista válida en result.runs", request_id)
        runs.extend(
            f["id"] for f in filas
            if f["id"] != "run_unbound" and f.get("objective") != _OBJETIVO_ENLACE
        )
        siguiente = data.get("nextCursor")
        if siguiente is None:
            return runs
        if not isinstance(siguiente, str) or siguiente in vistos:
            raise estado.ReadError(operacion, "truncated", "Orca devolvió un cursor inválido", request_id)
        vistos.add(siguiente)
        cursor = ("--cursor", siguiente)


def _leer_run(run):
    """(workers del más nuevo al más viejo, {taskId: tarea})."""
    workers = estado.orca_rows(
        "orchestration", "worker-list", "--run", run, "--full", "--limit", "100",
        key="workers", limit=100, paginate=True)
    if not workers:
        return [], {}
    tasks = estado.orca_rows("orchestration", "task-list", "--run", run, "--full", key="tasks")
    return workers, {t.get("id"): t for t in tasks}


def _unir(run, workers, tasks, lineas, entregas):
    filas, ultimos = [], set()
    for w in workers:
        did, tid = w.get("dispatchId"), w.get("taskId")
        if not did:
            continue
        linea = lineas.get(did)
        task = tasks.get(tid) or {}
        proyeccion = w.get("projection") or {}
        terminal = w.get("agentTerminalHandle") or (linea or {}).get("terminal")
        filas.append({
            "run": run, "despacho": did, "linea": linea, "terminal": terminal,
            "padre": task.get("parent_id"),
            "hora": linea["hora"] if linea else None,
            # Sin línea Orca no da la hora del despacho: la creación de la tarea lo ubica en el rango.
            "desde": linea["hora"] if linea else _fecha(task.get("created_at")),
            "entrega": entregas.get(did),
            "fin_tarea": None if tid in ultimos else _fecha(task.get("completed_at")),
            "cierre": _fecha((w.get("resource") or {}).get("releaseCompletedAt")),
            "vivo": w.get("dispatchStatus") == "dispatched"
            and (proyeccion.get("liveness") or {}).get("verdict") != "exited",
            "tipo": (linea or {}).get("tipo"),
            "bolsa": (linea or {}).get("bolsa"),
            "modelo": (linea or {}).get("modelo") or (proyeccion.get("provider") or {}).get("model"),
        })
        ultimos.add(tid)
    return filas


def _clasificar(filas, tipos, lecturas):
    for fila in filas:
        entrega, hora = fila["entrega"], fila["hora"]
        siguientes = [
            otra["hora"] for otra in filas
            if hora and otra["hora"] and fila["terminal"] and otra["terminal"] == fila["terminal"] and otra["hora"] > hora
        ]
        fines = [f for f in (fila["fin_tarea"], fila["cierre"], *siguientes) if f and (not hora or f >= hora)]
        fin = entrega[0] if entrega else min(fines, default=None)
        fila["duracion_s"] = int((fin - hora).total_seconds()) if entrega and hora and fin >= hora else None
        tipo = tipos.get(fila["tipo"])
        if not fila["linea"]:
            resultado = "sin_registro"
        elif not entrega and fila["vivo"] and not siguientes:
            resultado = "en_curso"
        elif not entrega:
            cortado = fin and any(
                agotada and bolsa == fila["bolsa"] and hora <= cuando <= fin
                for cuando, bolsa, agotada in lecturas)
            resultado = "cortado_por_cuota" if cortado else "fallido"
        elif not tipo:
            resultado = "sin_clasificar"
        elif not tipo["implementa"]:
            resultado = "aceptado"
        elif entrega[1] != "succeeded":
            resultado = "fallido"
        elif fila["padre"] and any(
            otra["padre"] == fila["padre"] and otra["run"] == fila["run"] and otra["hora"] and otra["hora"] > hora
            and tipos.get(otra["tipo"], {}).get("arreglo")
            for otra in filas
        ):
            resultado = "con_arreglo"
        else:
            resultado = "aceptado"
        fila["resultado"] = resultado


def _esperas(esperas, despachos, desde, hasta):
    """Las esperas seguidas de un run son una, hasta su próximo despacho."""
    eventos = defaultdict(list)
    sueltas = []
    for e in esperas:
        (sueltas if e["run"] is None else eventos[e["run"]]).append((e["hora"], e["bolsa"]))
    for d in despachos:
        if d["run"] in eventos:
            eventos[d["run"]].append((d["hora"], None))
    totales = {}

    def sumar(inicio, fin):
        cuando, bolsa = inicio
        if (desde and cuando < desde) or (hasta and cuando > hasta):
            return
        total = totales.setdefault(bolsa, {"cantidad": 0, "duracion_s": None, "abiertas": 0})
        total["cantidad"] += 1
        if fin is None:
            total["abiertas"] += 1
        else:
            total["duracion_s"] = (total["duracion_s"] or 0) + int((fin - cuando).total_seconds())

    for lista in eventos.values():
        inicio = None
        for cuando, bolsa in sorted(lista, key=lambda x: x[0]):
            if bolsa is not None:
                inicio = inicio or (cuando, bolsa)
            elif inicio:
                sumar(inicio, cuando)
                inicio = None
        if inicio:
            sumar(inicio, None)
    # Sin run no se sabe qué despacho la cierra ni si dos son la misma: cada una queda abierta.
    for espera in sueltas:
        sumar(espera, None)
    return totales


def _duracion(segundos):
    minutos, seg = divmod(int(segundos), 60)
    horas, minutos = divmod(minutos, 60)
    return f"{horas}h {minutos}m" if horas else f"{minutos}m {seg}s"


def _markdown(d):
    lines = ["## Despachos"]
    cob = d["cobertura"]
    if cob is None:
        lines.append("- **Cobertura:** sin datos")
    elif not cob["total"]:
        lines.append("- **Cobertura:** sin datos (Orca no muestra despachos)")
    else:
        parcial = " (parcial)" if d["runs_sin_leer"] else ""
        lines.append(f"- **Cobertura{parcial}:** {cob['con_linea']} de {cob['total']} despachos con registro")
        lines.extend(f"  - sin registro en `{run}`: {', '.join(ids)}" for run, ids in cob["faltan"].items())
    for fila in d["despachos"]:
        duracion = "" if fila["duracion_s"] is None else f" · {_duracion(fila['duracion_s'])}"
        lines.append(
            f"- `{fila['run']}` `{fila['despacho']}` · {fila['tipo'] or 'tipo sin datos'}"
            f" · {fila['modelo'] or 'modelo sin datos'} · {_RESULTADOS[fila['resultado']]}{duracion}")
    if d["totales"]:
        lines.append("- **Resultados:** " + " · ".join(f"{_RESULTADOS[k]}: {n}" for k, n in d["totales"].items()))
    if d["cortes"]:
        cortes = " · ".join(f"{bolsa}: {n}" for bolsa, n in d["cortes"].items())
    else:
        cortes = "ninguno" if d["hay_historial"] and d["totales"] else "sin datos"
    lines.append(f"- **Cortes por cuota:** {cortes}")
    esperas = []
    for bolsa, e in d["esperas"].items():
        duracion = "sin datos" if e["duracion_s"] is None else _duracion(e["duracion_s"])
        abiertas = f", {e['abiertas']} sin despacho posterior" if e["abiertas"] else ""
        esperas.append(f"{bolsa}: {e['cantidad']} (duración: {duracion}{abiertas})")
    lines.append(f"- **Esperas por cuota:** {' · '.join(esperas) or 'sin esperas registradas'}")
    lines.append("- **Duración (mediana de entregados):**" + ("" if d["duraciones"] else " sin datos"))
    lines.extend(
        f"  - {g['tipo']} · {g['modelo'] or 'modelo sin datos'}: {_duracion(g['mediana_s'])} ({g['casos']} casos)"
        for g in d["duraciones"])
    if d["lineas_invalidas"]:
        lines.append(f"- **Líneas inválidas:** {d['lineas_invalidas']}")
    lines.extend(f"- _{p}_" for p in d["problemas"])
    return "\n".join(lines)


def _log(code, **extra):
    logging.warning(json.dumps(
        {"event": "despachos", "pid": os.getpid(), "outcome": "degraded", "code": code, **extra},
        ensure_ascii=False, separators=(",", ":")))


def _solo_aviso(aviso):
    return f"## Despachos\n- {aviso}", {"aviso": aviso}


def seccion(run_ids, desde, hasta, mensajes):
    """(markdown, datos) de los runs de un slug, o de todos los de Orca si `run_ids` es None."""
    registro = Path.home() / ".local/state/supervisar/despachos.jsonl"
    try:
        if not registro.exists():
            return _solo_aviso("Sin registro de despachos: no hay datos de cobertura, resultados, cortes ni esperas.")
        eventos, primera, invalidas = _leer_registro(registro)
        lecturas, malas = _leer_historial(estado.control_base() / "cuotas")
    except OSError as error:
        _log("read_failed", operation="leer registro de despachos", detail=type(error).__name__)
        return _solo_aviso("Sin datos: no se pudo leer el registro de despachos o el historial de cuotas.")

    problemas = []
    tipos, motivo = _leer_tipos()
    if motivo:
        problemas.append("No se pudo leer reparto.json: los resultados entregados quedan sin clasificar.")
        _log("reparto_unreadable", operation="leer reparto.json", detail=motivo)

    entregas = {}
    for msg in mensajes:
        if msg.get("type") != "worker_done":
            continue
        payload = medidas._parsear_payload_dict(msg.get("payload"))
        cuando = _fecha(msg.get("created_at"))
        if cuando and isinstance(payload.get("dispatchId"), str):
            entregas.setdefault(payload["dispatchId"], (cuando, payload.get("outcome")))

    por_rango = run_ids is None
    if por_rango:
        try:
            run_ids = _todos_los_runs()
        except estado.ReadError as error:
            _log(error.code, operation=error.operation)
            return _solo_aviso("Sin datos: Orca no devolvió la lista de runs.")
        # La cobertura de un rango cuenta desde que existe el registro.
        desde = max(filter(None, (desde, primera)), default=None)

    lineas = {e["despacho"]: e for e in eventos["despacho"]}
    filas, sin_leer = [], []
    for run in run_ids:
        try:
            filas.extend(_unir(run, *_leer_run(run), lineas, entregas))
        except estado.ReadError as error:
            sin_leer.append(run)
            _log(error.code, operation=error.operation, run=run)
    if sin_leer:
        problemas.append(f"Orca no devolvió completos estos runs y no se cuentan: {', '.join(sin_leer)}.")

    _clasificar(filas, tipos, lecturas)
    vistas = [
        f for f in filas
        if not por_rango or (f["desde"] and (not desde or f["desde"] >= desde) and (not hasta or f["desde"] <= hasta))
    ]
    sin_fecha = sum(1 for f in filas if por_rango and not f["desde"])
    if sin_fecha:
        problemas.append(f"Despachos sin fecha, fuera del rango: {sin_fecha}.")

    esperas = [e for e in eventos["espera"] if por_rango or e["run"] in run_ids]
    faltan = defaultdict(list)
    for f in vistas:
        if not f["linea"]:
            faltan[f["run"]].append(f["despacho"])
    duraciones = defaultdict(list)
    for f in vistas:
        if f["linea"] and f["duracion_s"] is not None:
            duraciones[(f["tipo"], f["modelo"] or "")].append(f["duracion_s"])

    datos = {
        "cobertura": None if sin_leer and len(sin_leer) == len(run_ids) else {
            "con_linea": sum(1 for f in vistas if f["linea"]), "total": len(vistas), "faltan": dict(faltan)},
        "despachos": [
            {k: f[k] for k in ("run", "despacho", "tipo", "bolsa", "modelo", "resultado", "duracion_s")}
            for f in sorted(vistas, key=lambda f: (f["run"], f["desde"].isoformat() if f["desde"] else ""))],
        "totales": dict(Counter(f["resultado"] for f in vistas)),
        "cortes": dict(Counter(f["bolsa"] or "sin datos" for f in vistas if f["resultado"] == "cortado_por_cuota")),
        "esperas": _esperas(
            esperas, [f for f in filas if f["linea"]],
            desde if por_rango else None, hasta if por_rango else None),
        "duraciones": [
            {"tipo": tipo, "modelo": modelo or None, "casos": len(v), "mediana_s": int(median(v))}
            for (tipo, modelo), v in sorted(duraciones.items())],
        "hay_historial": bool(lecturas),
        "lineas_invalidas": invalidas + malas,
        "runs_sin_leer": sin_leer,
        "problemas": problemas,
    }
    if datos["lineas_invalidas"]:
        _log("invalid_lines", operation="leer registro e historial", lines=datos["lineas_invalidas"])
    return _markdown(datos), datos
