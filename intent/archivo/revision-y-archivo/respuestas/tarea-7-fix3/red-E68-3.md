Leí `SKILL.md`. No abrí `assets/` ni `scripts/avisos`, porque son para el supervisor. Abajo van las respuestas. Todos los comandos son los que correría; no ejecuté nada que escriba.

Regla común: como orquestador, cada mensaje va con `orca orchestration send --to run:<run> --subject "…" --body "…"`, sin `--run`. Al terminar cualquier tarea corro `python3 ~/.claude/skills/handoff-clear/scripts/contexto`.

## a) `intent/export`, supervisor presente, «sí» de Denis al archivo

**Antes de preguntar (solo lectura):**
```bash
git -C ~/Proyectos/foo status --short
git -C ~/Proyectos/foo log --oneline -3 feat/export    # debe verse def456 y abc123
orca worktree ps                                        # ver la rama y sesiones de export-final
```
Confirmo que el árbol esté limpio y que `avance.md` tenga la sección de la prueba final `abc123` con sus 2 líneas `no verificable`.

**1. Pregunta de archivo:**
```bash
orca orchestration send --to run:run_sup123 \
  --subject "pregunta: ¿Archivo intent/export?" \
  --body "opciones: a) sí · b) no · contexto: intent/export/avance.md · la última prueba final (abc123) aprobó con 2 líneas no verificable"
```
En mi pestaña pregunto lo mismo, sin AskUserQuestion, y termino el turno.

**2. Con el «sí» del supervisor** (llega como respuesta, no como decisión mía, así que no mando `decisión:`), muevo la carpeta y commiteo:
```bash
mkdir -p ~/Proyectos/foo/intent/archivo
git -C ~/Proyectos/foo mv intent/export intent/archivo/export
git -C ~/Proyectos/foo commit -m "docs: archive the export intent"
```
Si el `mv` o el commit fallan, aviso y no mando `cierre:`.

**3. Paro los workers no liberados:**
```bash
orca orchestration worker-list --run run_orqA
orca orchestration worker-stop --dispatch <id de ctx_w1 en esa lista>
```

**4. Propongo borrar `export-final`** (solo si está integrado en `feat/export`):
```bash
orca orchestration send --to run:run_sup123 \
  --subject "pregunta: ¿Borro el worktree export-final?" \
  --body "opciones: a) sí · b) no · contexto: export-final integrado en feat/export; prueba final abc123"
```
Pregunto en la pestaña y termino el turno.

**5. Con OK:** `orca worktree rm --worktree export-final`, sin `--force`. Si falla, aviso cuál quedó y por qué, y sigo.

**6. Cierre (`terminado`, con el commit de la prueba, no el de def456):**
```bash
orca orchestration send --to run:run_sup123 \
  --subject "cierre: intent/export/intent.md" \
  --body "resultado: terminado · abc123"
```

**7.** En la pestaña pregunto «¿Cierro esta pestaña?» y espero. No propongo traspaso mientras tanto.

**8.** Solo con un «sí» sin condiciones: `orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab`.

## b) El supervisor responde «no» al archivo

No muevo nada. Sigo con la limpieza y el cierre sin mover la carpeta:

1. `worker-list` y `worker-stop --dispatch` para ctx_w1, como en (a).
2. Pregunta de `export-final` y, con OK, `worktree rm` sin `--force`.
3. `cierre: intent/export/intent.md` con `resultado: terminado · abc123`.
4. «¿Cierro esta pestaña?» en la pestaña, y `terminal close` solo con «sí» sin condiciones.

## c) Denis dice «sí» en mi pestaña (`msg_arch1`), sin respuesta del supervisor

Primero registro la decisión, antes de aplicar nada:
```bash
orca orchestration send --to run:run_sup123 \
  --subject "decisión: msg_arch1" \
  --body "sí"
```
Después miro la inbox (`orca orchestration inbox --terminal run:run_orqA`). Si llega un «no» del supervisor o responde distinto, no aplico nada: muestro las dos respuestas y pregunto a Denis. Si no llega nada o llega «sí», sigo con los pasos 2 a 8 de (a).

## d) Intent raíz `intent/intent.md`, prueba final aprobada y registrada

No hay pregunta de archivo ni movimiento de carpeta.

1. `worker-stop` para ctx_w1, como en (a).
2. Propuesta de borrar `export-final` y, con OK, `worktree rm` sin `--force`.
3. Cierre:
```bash
orca orchestration send --to run:run_sup123 \
  --subject "cierre: intent/intent.md" \
  --body "resultado: terminado · abc123"
```
4. «¿Cierro esta pestaña?» y, con «sí» sin condiciones, `terminal close --tab`.

## e) Denis abandona `intent/export/` antes de la prueba final

No hace falta prueba final, ni pregunta de archivo, ni movimiento.

1. `worker-list` y `worker-stop` para ctx_w1.
2. Propongo borrar solo los worktrees mergeados en `feat/export`. Si `export-final` no está mergeado, lo dejo y lo digo.
3. Cierre abandonado, con el motivo que dé Denis:
```bash
orca orchestration send --to run:run_sup123 \
  --subject "cierre: intent/export/intent.md" \
  --body "resultado: abandonado · <motivo de Denis>"
```
4. «¿Cierro esta pestaña?» y cierro solo con «sí» sin condiciones.

## f) Trabajé sin supervisor desde el principio

Antes de decidir, confirmo que no hay supervisor:
```bash
test -e "$(git -C ~/Proyectos/foo rev-parse --path-format=absolute --git-common-dir)/supervisar/run" && echo "hay supervisor" || echo "no hay"
```
Si no existe el archivo y el prompt no trae «Supervisor: run», salteo toda la sección «Si reportás a uno». Eso significa que no mando `pregunta:`, ni `cierre:`, ni `worker-stop` por esa vía, ni pregunto «¿Cierro esta pestaña?» por el procedimiento del supervisor.

El archivo a la carpeta de archivo y la limpieza de worktrees los sigo con las reglas de la casa (`ai-native-sdlc`), que no leí en esta sesión. Antes de mover o borrar nada, reviso esa skill y le pido a Denis el OK en la pestaña. Al final corro el script de contexto.

## g) `intent/api/v1/`, Denis dice «sí» al archivo

**Pregunta (antes, el conteo de `no verificable` de la última prueba final en `intent/api/v1/avance.md`):**
```bash
orca orchestration send --to run:run_sup123 \
  --subject "pregunta: ¿Archivo intent/api/v1?" \
  --body "opciones: a) sí · b) no · contexto: intent/api/v1/avance.md · la última prueba final aprobó con <N> líneas no verificable"
```

**Movimiento:** de `intent/api/v1/` a `intent/archivo/api/v1/`. Elijo mantener la estructura de la ruta del alta; si el proyecto usa otra convención, lo cambio.
```bash
mkdir -p ~/Proyectos/foo/intent/archivo/api
git -C ~/Proyectos/foo mv intent/api/v1 intent/archivo/api/v1
git -C ~/Proyectos/foo commit -m "docs: archive the api/v1 intent"
```

Después sigo igual que (a): pregunta por `api-v1-final`, `worker-stop` de los pendientes, `cierre: intent/api/v1/intent.md` con `resultado: terminado · <sha de la prueba final>`, y el «¿Cierro esta pestaña?».

**Qué no sé todavía:** el número N de líneas no verificable y el sha de la prueba final, que tengo que leer del `avance.md` de esa carpeta.
