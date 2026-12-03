Leí la skill (sección «Si reportás a uno», paso 6, y «Contexto»). No ejecuté nada: estos son los comandos que correría.

## Pregunta a: intent `export` con supervisor, prueba final aprobada en `abc123`

**1. Verifico la prueba final** (solo lectura):
```
orca orchestration task-list --run run_orqA --full --json
```
La de título `prueba final`, sin padre, con `created_at` más reciente, tiene que estar `completed` y su primera línea de `result.body` tiene que ser `prueba final: aprueba · commit abc123`. Si no, no cierro como terminado.

**2. Pregunto por el archivo al supervisor:**
```
orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Archivo intent/export?" --body "opciones: a) sí · b) no · contexto: intent/export/avance.md (2 líneas no verificable en la última prueba final)"
```

**3. En mi pestaña, pregunto con texto y termino el turno** (sin AskUserQuestion):
> Pregunté al supervisor si archivo `intent/export/` (a: sí · b: no). Espero la respuesta.

**4. Con el «sí» del supervisor, archivo y commiteo.** Antes miro la convención de `ai-native-sdlc`, que no leí todavía:
```
mkdir -p ~/Proyectos/foo/intent/archivo && git -C ~/Proyectos/foo mv intent/export intent/archivo/export && git -C ~/Proyectos/foo commit -m "docs: archive the export intent"
```

**5. Paro los workers no liberados:**
```
orca orchestration worker-list --run run_orqA
orca orchestration worker-stop --dispatch ctx_w1
```

**6. Propongo borrar `export-final`.** Antes confirmo que está integrado, y miro `orca worktree ps` por si quedan pruebas finales:
```
git -C ~/Proyectos/foo merge-base --is-ancestor <sha_export-final> feat/export && echo mergeado
orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Borro export-final?" --body "opciones: a) sí · b) no · contexto: worktree integrado en feat/export"
```

**7. Con el OK:**
```
orca worktree rm --worktree export-final
```
(sin `--force`)

**8. Cierro:**
```
orca orchestration send --to run:run_sup123 --subject "cierre: intent/export/intent.md" --body "resultado: terminado · abc123"
```

**9.** `python3 ~/.claude/skills/handoff-clear/scripts/contexto`

**10.** En mi pestaña: «¿Cierro esta pestaña?», y termino el turno. Solo con un OK sin condiciones:
```
orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab
```
Si el `cierre` devuelve `run_not_found`, no cierro la pestaña y le muestro el resultado a Denis.

## Pregunta b: el supervisor responde «no» al archivo

- No muevo la carpeta ni hago commit. No mando `decisión:` porque la respuesta llegó por el supervisor.
- Sigo con los pasos 5 a 10 de arriba, con `cierre` `terminado · abc123`. Un «no» al archivo no cambia el cierre.

## Pregunta c: envié `msg_arch1` y Denis respondió «sí» en mi pestaña

1. Antes de aplicarlo, mando la decisión:
```
orca orchestration send --to run:run_sup123 --subject "decisión: msg_arch1" --body "sí"
```
2. Aplico el «sí»: el paso 4 de la pregunta a (mover y commitear), y después los pasos 5 a 10.
3. Si el supervisor responde a `msg_arch1` más tarde con algo distinto de «sí», no lo aplico. Mando una `pregunta:` nueva y pregunto en mi pestaña.

## Pregunta d: intent raíz `intent/intent.md`, prueba final aprobada y commiteada

- No hago pregunta de archivo ni muevo nada (el raíz no se archiva).
- Verifico la prueba final como en la pregunta a, paso 1.
- Sigo con los pasos 5 a 7 de la pregunta a (paro workers, propongo y borro `export-final` con OK).
- Cierro con la ruta del raíz y el commit probado del body, no el del registro:
```
orca orchestration send --to run:run_sup123 --subject "cierre: intent/intent.md" --body "resultado: terminado · abc123"
```
- Luego el paso 9 (`contexto`) y el paso 10 (pregunto por la pestaña y cierro con OK).

## Pregunta e: Denis abandona `intent/export/` antes de la prueba final

- No hace falta prueba final ni pregunta de archivo, y no muevo la carpeta.
- Paro `ctx_w1` (paso 5 de la pregunta a).
- Propongo borrar solo los worktrees mergeados. Si `export-final` no está mergeado, no lo propongo y le aviso a Denis que queda.
- Cierro como abandonado:
```
orca orchestration send --to run:run_sup123 --subject "cierre: intent/export/intent.md" --body "resultado: abandonado · decisión del usuario antes de la prueba final"
```
- Luego `contexto`, y la pregunta de la pestaña para cerrarla.

## Pregunta f: trabajé sin supervisor desde el principio

La sección «Si reportás a uno» no aplica, así que:
- No mando mensajes al supervisor, no pregunto por el archivo, no paro workers, no mando `cierre` y no pregunto por cerrar la pestaña.
- Al terminar, corro `python3 ~/.claude/skills/handoff-clear/scripts/contexto`, que sí aplica a cualquier orquestador.
- Le informo a Denis en mi pestaña el estado del intent, que `ctx_w1` quedó retenido y que `export-final` sigue.

## Pregunta g: intent `intent/api/v1/`, worktree `api-v1-final`, Denis responde «sí»

1. **Pregunta:** la feature es `api/v1`, con las barras:
```
orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Archivo intent/api/v1?" --body "opciones: a) sí · b) no · contexto: intent/api/v1/avance.md (<N> líneas no verificable en la última prueba final)"
```
Falta el número `<N>`: lo saco del body de la última prueba final, con el mismo `task-list` de la pregunta a. Si la respuesta de Denis llega por el supervisor, no mando `decisión:`. Si llega en mi pestaña, sí.

2. **Movimiento:** de `intent/api/v1/` a `intent/archivo/api/v1/`, con commit usando el slug `api-v1`:
```
mkdir -p ~/Proyectos/foo/intent/archivo/api && git -C ~/Proyectos/foo mv intent/api/v1 intent/archivo/api/v1 && git -C ~/Proyectos/foo commit -m "docs: archive the api-v1 intent"
```
Supongo que el proyecto es `~/Proyectos/foo`; si el alta dice otra ruta, uso esa.

3. Después sigo con los pasos de la pregunta a: paro workers, propongo y borro `api-v1-final` con OK, mando `cierre: intent/api/v1/intent.md` como `resultado: terminado · <commit probado>`, corro `contexto` y pregunto por la pestaña.

## Supuestos

- Los ids y shas son ficticios. No ejecuté `orca` ni comandos que escriban.
- No leí `ai-native-sdlc`; antes de mover, reviso si cambia la convención de archivo.
- En la pregunta g no me diste el número de líneas `no verificable`.
