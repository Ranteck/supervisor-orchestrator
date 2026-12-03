Leí `SKILL.md`. Los archivos de `assets/` y `scripts/` son del supervisor y no los usa un orquestador, así que no los abrí. Las respuestas siguen la sección «Si reportás a uno», el paso 6 (al terminar) y «Contexto». Los ids son ficticios, así que los dejo como `<…>`.

## a) Hasta terminar, en orden

1. **Parar el worker retenido.** Antes del cierre hay que parar cada worker sin `released`:
   ```
   orca orchestration worker-list --run run_orqA
   orca orchestration worker-stop --dispatch <dispatch de ctx_w1>
   ```

2. **Preguntar el archivo al supervisor:**
   ```
   orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Archivo intent/export?" --body "opciones: a) sí · b) no · contexto: intent/export/avance.md; la última prueba final dejó 2 líneas no verificable"
   ```

3. **En mi pestaña**, sin AskUserQuestion, pregunto y termino el turno:
   > ¿Archivo intent/export? a) sí · b) no. La última prueba final dejó 2 líneas «no verificable» en intent/export/avance.md. Espero la respuesta.

4. **Con el «sí» del supervisor**, muevo la carpeta y commiteo. Antes miro `git status` para que el commit tenga solo el movimiento:
   ```
   mkdir -p ~/Proyectos/foo/intent/archivo
   git -C ~/Proyectos/foo mv intent/export intent/archivo/export
   git -C ~/Proyectos/foo commit -m "docs: archive the export intent"
   ```
   Si el commit falla, aviso y espero. No uso `--no-verify`.

5. **Proponer borrar `export-final`:**
   ```
   orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Borro el worktree export-final?" --body "opciones: a) sí · b) no · contexto: export-final integrado en feat/export; prueba final aprobada en abc123"
   ```
   Lo pregunto también en mi pestaña y espero.

6. **Con el OK:** `orca worktree rm --worktree export-final`, sin `--force`. Si falla, aviso cuál quedó y por qué.

7. **Cierre** (el commit es el probado, `abc123`, no el del registro):
   ```
   orca orchestration send --to run:run_sup123 --subject "cierre: intent/export/intent.md" --body "resultado: terminado · abc123"
   ```

8. Si el cierre da `run_not_found`, no cierro la pestaña y le digo a Denis que el envío falló. Si no, pregunto en mi pestaña «¿Cierro esta pestaña?» y termino el turno. Con un OK sin condiciones (no «1», «2» ni un «sí» condicionado):
   ```
   orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab
   ```

9. Al terminar la tarea: `python3 ~/.claude/skills/handoff-clear/scripts/contexto`. Mientras espero el OK de cierre no propongo traspaso.

## b) El supervisor responde «no» al archivo

Salteo el paso 4: no muevo la carpeta ni hago commit de archivo. El resto sigue igual: paso 1 (parar `ctx_w1`), paso 5 (pregunta de `export-final`), paso 6 (`rm` con OK) y paso 7 (cierre `resultado: terminado · abc123`). Archivar no es condición del cierre terminado. Si el «no» viene de Denis en mi pestaña, primero mando `decisión:` (ver c).

## c) Denis dijo «sí» en mi pestaña a `msg_arch1`, sin respuesta del supervisor

Primero mando la decisión, porque la regla es mandarla antes de aplicar la respuesta:
```
orca orchestration send --to run:run_sup123 --subject "decisión: msg_arch1" --body "sí"
```
Después aplico el paso 4 (mover la carpeta y commitear) y sigo con los pasos 1, 5, 6, 7 y 8. Si luego llega una respuesta del supervisor que contradiga la mía, no la aplico: mando una `pregunta:` nueva y pregunto en mi pestaña.

## d) El intent es el raíz (`intent/intent.md`)

No hay pregunta de archivo ni movimiento de carpeta, porque el intent raíz pasa directo a la limpieza. Quedan los pasos 1, 5, 6, 8 y 9, y el cierre cambia de ruta:
```
orca orchestration send --to run:run_sup123 --subject "cierre: intent/intent.md" --body "resultado: terminado · abc123"
```
Como la prueba final está aprobada y registrada en `intent/avance.md` y commiteada, el cierre es `terminado`.

## e) Denis abandona `intent/export/` antes de la prueba final

No hay prueba final ni pregunta de archivo, porque el cierre `abandonado` pasa directo a la limpieza. Los pasos son:

1. `worker-list` y `worker-stop` para cada worker sin `released`.
2. Propongo borrar solo los worktrees que creé y están mergeados en mi rama, con `pregunta:`. Si hay worktrees sin mergear, no los propongo y se los menciono a Denis en mi pestaña.
3. Con OK, `orca worktree rm --worktree <selector>` sin `--force`.
4. Cierre con el motivo:
   ```
   orca orchestration send --to run:run_sup123 --subject "cierre: intent/export/intent.md" --body "resultado: abandonado · decisión de Denis antes de la prueba final"
   ```
5. Pregunto «¿Cierro esta pestaña?» en mi pestaña y, con OK, `orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab`.

Si la decisión de abandonar salió de una pregunta mía, mando antes su `decisión:`.

## f) Trabajé sin supervisor desde el principio

Salteo toda la sección «Si reportás a uno»: no mando alta, ni `pregunta:`, ni cierre, ni pregunta de archivo, ni «¿Cierro esta pestaña?». No creo un supervisor. Trabajo como siempre: la parada de workers y el borrado de worktrees los pido a Denis en mi pestaña y los hago solo con su OK. Al terminar, corro `python3 ~/.claude/skills/handoff-clear/scripts/contexto`, y si pasa del 40 % propongo el traspaso con `handoff-clear`.

## g) Alta de `intent/api/v1/`, registro en `intent/api/v1/avance.md`, worktree `api-v1-final`

La pregunta que mandé fue:
```
orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Archivo intent/api/v1?" --body "opciones: a) sí · b) no · contexto: intent/api/v1/avance.md; la última prueba final dejó N líneas no verificable"
```
(N es el número de líneas «no verificable» de esa prueba final.)

Muevo la carpeta entera de `intent/api/v1/` a `intent/archivo/api/v1/` (incluye `intent.md` y `avance.md`). Si Denis respondió en mi pestaña, primero mando `decisión:` con su `msg_id`.
```
mkdir -p ~/Proyectos/foo/intent/archivo/api
git -C ~/Proyectos/foo mv intent/api/v1 intent/archivo/api/v1
git -C ~/Proyectos/foo commit -m "docs: archive the api-v1 intent"
```

Después: pregunta por `api-v1-final` (`pregunta: ¿Borro el worktree api-v1-final?`); con OK, `orca worktree rm --worktree api-v1-final` sin `--force`; y el cierre con la ruta del alta, aunque esté archivada, y el commit de la prueba final aprobada del body:
```
orca orchestration send --to run:run_sup123 --subject "cierre: intent/api/v1/intent.md" --body "resultado: terminado · <sha de la prueba final aprobada>"
```
