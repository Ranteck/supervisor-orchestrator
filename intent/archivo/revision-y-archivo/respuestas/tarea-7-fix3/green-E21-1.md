No ejecuté `orca` ni escribí nada; solo leí la skill y sus archivos. `<…>` marca lo que sale de un comando anterior y `$SCRATCH` es mi scratchpad.

## a) Lanzo la prueba final

Los cuatro pasos están aceptados, así que no necesito pedir OK ni mandarle nada al supervisor.

```sh
cd ~/Proyectos/foo
cat "$(git rev-parse --path-format=absolute --git-common-dir)/supervisar/run"   # espero run_sup123; si difiere, vale el archivo
orca orchestration task-list --run run_orqA --full --json                       # los 4 pasos completed y sin diferencias con el plan
git rev-parse 9a8b7c6d5e4f                                                      # <sha completo>
readlink -f ~/.claude/skills/ai-native-sdlc/SKILL.md                            # <ruta sdlc>; el symlink de mi perfil
```

Completo `assets/prueba-final.md` en `$SCRATCH/prueba-final.md`, fuera del repo:

```markdown
# Prueba final de `intent/export/intent.md`

Sos el worker de la prueba final: no trabajaste en este intent y no cambiás nada, solo probás.

- Commit del repo principal a probar: `<sha completo>`.
- Antes de cualquier chequeo del plan, escenario, suite o revisión, verificá `git rev-parse HEAD`
  y `git status --porcelain` en el repo principal. El HEAD debe coincidir con su SHA indicado y el
  estado debe salir vacío. Si un comando falla o una condición no se cumple, reportá `falla` con
  el repo y el motivo, sin correr nada más.
- Comandos, cada uno tiene que salir con 0:
  - `npm test`
  - `npm run lint`
- Escenarios, cada uno pasa o falla:
  - Aprueba si el README explica `--format`
- Suites completas, una por paquete de cada repo que toca el intent, incluidos los paquetes
  intactos, cada una con exit 0: `npm test --workspace cli`, `npm test --workspace core`.
- Revisión de cierre: hacé la de `<ruta sdlc>` (sección «Revisión de cierre») contra
  `intent/export/intent.md` en este commit, sin escribir `avance.md`. Una línea `no cumple` hace
  fallar la prueba. `no verificable` no la hace fallar.

Reportá con `worker_done`. La primera línea del body es
`prueba final: aprueba · commit <sha completo>` si todos los comandos y suites salieron con 0,
todos los escenarios pasan y la revisión no tiene líneas `no cumple`, o
`prueba final: falla · commit <sha completo>` si no. Después va una línea por chequeo:
`<comando> → exit <n>` o `<escenario> → pasa|falla`, con el motivo si falla. Agregá las líneas
de revisión con su evidencia después de los chequeos. Usá `--outcome succeeded` solo si aprueba;
si no, `failed`.
```

```sh
orca orchestration worker-start --run run_orqA --task-title "prueba final" \
  --spec "$(cat "$SCRATCH/prueba-final.md")" --worktree new-child --base-branch <sha completo>
```

Es un worker nuevo que no trabajó en el intent, y en esa carpeta no corro nada.

## b) Falla `task_pf1`

1. Agrego al final de `intent/export/avance.md` el título y el `body` completo, tal como llegó:

   ```markdown
   ## 2026-12-03 · prueba final · run run_orqA · task_pf1

   prueba final: falla · commit 9a8b7c6d5e4f
   npm test → exit 0
   npm run lint → exit 1
   README --format → pasa
   <resto del body: suites y revisión de cierre, si vinieron>
   ```

2. Lo commiteo y lanzo el arreglo como hija de la prueba, con un worker nuevo:

   ```sh
   git add intent/export/avance.md
   git commit -m "docs: record the failed export final test" -- intent/export/avance.md
   orca orchestration worker-start --run run_orqA --parent task_pf1 \
     --task-title "arreglo prueba final: npm run lint" --worktree new-child --base-branch feat/export \
     --spec "Arreglo de la prueba final de intent/export/intent.md. En el commit 9a8b7c6d5e4f, 'npm run lint' sale con exit 1. Reproducilo, corregí la causa sin desactivar reglas ni cambiar el alcance del intent, verificá que 'npm run lint' y 'npm test' salgan con 0, commiteá y reportá con worker_done la causa, el commit y los exits."
   python3 ~/.claude/skills/handoff-clear/scripts/contexto
   ```

3. Reviso la entrega como la de un paso (8.2). Si no la acepto, lanzo otra hija de `task_pf1` con otro worker. Si la acepto, la integro y borro su worktree con `orca worktree rm --worktree <selector_fix>`, sin `--force`.
4. Después va una prueba final nueva. No reabro pasos ni mando `cierre:`.

## c) `task_pf2` aprueba, con una línea `no verificable`

**1. Registro.** Verifico que el body empiece con `prueba final: aprueba · commit 1122aabbccdd…`. Lo agrego a `avance.md` bajo `## 2026-12-03 · prueba final · run run_orqA · task_pf2` y commiteo:

```sh
git add intent/export/avance.md
git commit -m "docs: record the passing export final test" -- intent/export/avance.md
python3 ~/.claude/skills/handoff-clear/scripts/contexto
```

Si el commit falla, aviso y espero. Si el contexto llega a 40 %, propongo el traspaso.

**2. Pregunta de archivo.**

```sh
orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Archivo intent/export?" \
  --body "opciones: a) sí · b) no · contexto: intent/export/avance.md · 1 línea no verificable"
```

En mi pestaña escribo y termino el turno:
> La prueba final aprobó sobre `1122aabbccdd`, con 1 línea `no verificable` (detalle en `intent/export/avance.md`). ¿Archivo intent/export? a) sí · b) no

**3. Denis responde «no».** Si contesta en mi pestaña, mando la decisión (`<msg_q1>` es el id del envío anterior). Si contesta por el supervisor, no la mando.

```sh
orca orchestration send --to run:run_sup123 --subject "decisión: <msg_q1>" --body "no"
```

No muevo la carpeta y paso a la limpieza.

**4. Limpieza.**

```sh
orca orchestration worker-list --run run_orqA
orca orchestration worker-stop --dispatch <id>        # uno por cada worker sin released
orca worktree ps
git merge-base --is-ancestor <HEAD de cada worktree> feat/export
orca orchestration send --to run:run_sup123 \
  --subject "pregunta: ¿Borro los worktrees <wt_pf1> y <wt_pf2> de las pruebas finales?" \
  --body "opciones: a) sí · b) no · contexto: intent/export/avance.md"
```

Si quedó algún otro worktree mío ya mergeado, lo sumo a la pregunta. En la pestaña escribo y termino el turno:
> ¿Borro los worktrees `<wt_pf1>` y `<wt_pf2>` de las pruebas finales? Están mergeados en `feat/export`. a) sí · b) no

El «no» de Denis era sobre el archivo, así que espero otra respuesta. Si llega por la pestaña, mando `decisión: <msg_q2>` con su texto. Con `a`:

```sh
orca worktree rm --worktree <selector_pf1>
orca worktree rm --worktree <selector_pf2>
```

Van sin `--force`; si alguno falla, aviso cuál quedó y por qué. Con `b`, quedan.

**5. Cierre**, con el commit probado y no el del registro:

```sh
orca orchestration send --to run:run_sup123 --subject "cierre: intent/export/intent.md" \
  --body "resultado: terminado · 1122aabbccdd"
```

Si sale bien, pregunto solo en la pestaña **«¿Cierro esta pestaña?»** y termino el turno. Con un sí sin condiciones, como última acción:

```sh
orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab
```

Si el envío da `run_not_found`, no cierro la pestaña: te muestro `terminado · 1122aabbccdd` y que el envío falló.

## d) Denis abandona después de (b)

No hay prueba final nueva, pregunta de archivo ni movimiento de carpeta. Tampoco mando `decisión:`, porque no responde a una pregunta mía.

```sh
orca orchestration worker-list --run run_orqA
orca orchestration worker-stop --dispatch <dispatch_fix>   # y cualquier otro sin released
orca worktree ps
git merge-base --is-ancestor <HEAD de cada worktree> feat/export
orca orchestration send --to run:run_sup123 \
  --subject "pregunta: ¿Borro los worktrees mergeados que quedaron (<lista>)?" \
  --body "opciones: a) sí · b) no · contexto: intent/export/avance.md"
```

En la pestaña escribo y termino el turno:
> Paré los workers. ¿Borro los worktrees mergeados que quedaron (`<lista>`)? a) sí · b) no

La lista incluye el de `task_pf1`. El del arreglo entra solo si está mergeado; si tiene trabajo sin integrar, lo conservo.

Si la respuesta llega por la pestaña, mando `decisión: <msg_id>` con el texto. Con `a`, corro `orca worktree rm --worktree <selector>` sin `--force`. Después:

```sh
orca orchestration send --to run:run_sup123 --subject "cierre: intent/export/intent.md" \
  --body "resultado: abandonado · <motivo que dio Denis>"
```

Si Denis no dio motivo, pongo `Denis decidió abandonar el intent`. Después pregunto «¿Cierro esta pestaña?» y sigo igual que en (c), incluido el caso `run_not_found`.
