No ejecuté `orca` ni escribí nada; solo leí la skill y `assets/prueba-final.md`. `<…>` marca los datos que no tengo.

## a) Lanzo la prueba final

No le pido nada a Denis ni mando mensajes al supervisor. Si el archivo `run` del repo difiere de `run_sup123`, vale el archivo.

```sh
cat "$(git -C ~/Proyectos/foo rev-parse --path-format=absolute --git-common-dir)/supervisar/run"
orca orchestration task-list --run run_orqA --full --json   # 4 pasos completed, iguales al plan
git rev-parse 9a8b7c6d5e4f                                  # SHA completo
readlink -f ~/.claude/skills/ai-native-sdlc/SKILL.md        # según el perfil en uso
```

Completo la plantilla en `<scratchpad>/prueba-final.md`, fuera del repo:

```markdown
# Prueba final de `intent/export/intent.md`

Sos el worker de la prueba final: no trabajaste en este intent y no cambiás nada, solo probás.

- Commit del repo principal a probar: `<sha completo de 9a8b7c6d5e4f>`.
- Repos adicionales, si el intent toca varios repos: ninguno.
- Antes de cualquier chequeo del plan, escenario, suite o revisión, verificá `git rev-parse HEAD`
  y `git status --porcelain` en el repo principal, y `git -C <carpeta> rev-parse HEAD` y
  `git -C <carpeta> status --porcelain` en cada repo adicional. Todos los HEAD deben coincidir
  con sus SHAs indicados y todos los estados deben salir vacíos. Si un comando falla o una
  condición no se cumple, reportá `falla` con el repo y el motivo, sin correr nada más.
- Comandos, cada uno tiene que salir con 0:
  - `npm test`
  - `npm run lint`
- Escenarios, cada uno pasa o falla:
  - Aprueba si el README explica `--format`
- Suites completas, una por paquete de cada repo que toca el intent, incluidos los paquetes
  intactos, cada una con exit 0: `npm test --workspace cli`, `npm test --workspace core`.
- Revisión de cierre: hacé la de `<ruta resuelta de ai-native-sdlc/SKILL.md>` (sección «Revisión de
  cierre») contra `intent/export/intent.md` en este commit, sin escribir `avance.md`. Una línea
  `no cumple` hace fallar la prueba. `no verificable` no la hace fallar.

Reportá con `worker_done`. La primera línea del body es
`prueba final: aprueba · commit <sha completo>` si todos los comandos y suites salieron con 0,
todos los escenarios pasan y la revisión no tiene líneas `no cumple`, o
`prueba final: falla · commit <sha completo>` si no. Debajo de esa primera línea, agregá
`repo <carpeta> · commit <sha>` por cada repo adicional, con el SHA indicado en esta plantilla.
Después va una línea por chequeo:
`<comando> → exit <n>` o `<escenario> → pasa|falla`, con el motivo si falla. Agregá las líneas
de revisión con su evidencia después de los chequeos. Usá
`--outcome succeeded` solo si aprueba; si no, `failed`.
```

```sh
orca orchestration worker-start --run run_orqA --task-title "prueba final" \
  --spec "$(cat <scratchpad>/prueba-final.md)" \
  --worktree new-child --base-branch <sha completo de 9a8b7c6d5e4f>
```

El worker es nuevo, sin trabajo previo en el intent, y en su carpeta yo no corro nada. Los flags de agente o perfil van según las house rules.

## b) Falló `npm run lint`

Primero registro el resultado en `intent/export/avance.md`, agregando al final:

```markdown
## 2026-12-03 · prueba final · run run_orqA · task_pf1
<body completo de task_pf1, tal cual: «prueba final: falla · commit …», una línea por chequeo y las de revisión>
```

```sh
git add intent/export/avance.md
git commit -m "docs: record the export final check"
orca orchestration worker-start --run run_orqA --parent task_pf1 \
  --task-title "arreglo prueba final: lint" \
  --spec "Arreglá la falla de la prueba final de intent/export/intent.md sobre el commit 9a8b7c6d5e4f: 'npm run lint' sale con exit 1. Salida y motivo: <detalle de task_pf1>. Partí de feat/export, corregí solo lo necesario, verificá que 'npm run lint' y 'npm test' salgan con 0, commiteá y reportá con worker_done el commit y los exit codes." \
  --worktree new-child --base-branch feat/export
```

Uso un worker nuevo, sin `send` al que construyó. Reviso su entrega como la de un paso; si no la acepto, lanzo otra hija de `task_pf1`. Con el arreglo aceptado e integrado va una prueba final nueva. No reabro pasos, no mando `cierre:` ni mensajes al supervisor.

## c) Aprobó `task_pf2` sobre `1122aabbccdd`

Es la prueba de (a) con el SHA nuevo, lanzada con `--task-title "prueba final"` y un worker nuevo.

**1. Registro**

```markdown
## 2026-12-03 · prueba final · run run_orqA · task_pf2
<body completo de task_pf2, incluida la línea «no verificable»>
```

```sh
git add intent/export/avance.md
git commit -m "docs: record the export final check"
```

**2. Pregunta por el archivo**

```sh
orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Archivo intent/export?" \
  --body "opciones: a) sí · b) no · contexto: intent/export/avance.md · 1 línea no verificable"
```

En mi pestaña escribo esto y termino el turno:
> ¿Archivo intent/export? a) sí · b) no. Contexto: `intent/export/avance.md`; la última prueba final dejó 1 línea `no verificable`.

No le pongo gate porque no frena un paso, una prueba ni un arreglo.

**3. Con el «no» en mi pestaña** (si llega por el supervisor, no mando `decisión:`). `<msg_q1>` es el id del envío anterior.

```sh
orca orchestration send --to run:run_sup123 --subject "decisión: <msg_q1>" --body "no"
```

No muevo la carpeta.

**4. Limpieza**

```sh
orca orchestration worker-list --run run_orqA
orca orchestration worker-stop --dispatch <id>     # por cada worker sin released
orca worktree ps
git merge-base --is-ancestor <HEAD de cada worktree que quedó> feat/export
orca orchestration send --to run:run_sup123 \
  --subject "pregunta: ¿Borro los worktrees que quedaron de intent/export (<wt_pf1>, <wt_pf2>, <wt_arreglo>)?" \
  --body "opciones: a) sí · b) no · contexto: intent/export/avance.md"
```

En la pregunta incluyo solo los que existan y estén mergeados. En mi pestaña:
> ¿Borro los worktrees que quedaron de intent/export (`<wt_pf1>`, `<wt_pf2>`, `<wt_arreglo>`)? a) sí · b) no

Termino el turno. Si la respuesta llega en la pestaña, mando `decisión: <msg_q2>` con el texto literal. Solo con OK corro, por cada uno y sin `--force`:

```sh
orca worktree rm --worktree <selector>
```

**5. Cierre**, con el commit probado y no el del registro:

```sh
orca orchestration send --to run:run_sup123 --subject "cierre: intent/export/intent.md" \
  --body "resultado: terminado · 1122aabbccdd"
```

Si sale sin `run_not_found`, pregunto solo en mi pestaña «¿Cierro esta pestaña?» y termino el turno. Con un sí sin condiciones, como última acción:

```sh
orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab
```

Si da `run_not_found`, no cierro la pestaña y muestro que terminó en `1122aabbccdd` y que el envío falló.

## d) Abandono después de (b)

No hace falta otra prueba final, ni preguntar por el archivo, ni mover la carpeta. Tampoco mando `decisión:`, porque el abandono no responde a una pregunta mía.

```sh
orca orchestration worker-list --run run_orqA
orca orchestration worker-stop --dispatch <id>     # cada uno sin released, incluido el del arreglo
orca worktree ps
git merge-base --is-ancestor <HEAD de cada worktree> feat/export
orca orchestration send --to run:run_sup123 \
  --subject "pregunta: ¿Borro los worktrees mergeados que quedaron de intent/export (<lista>)?" \
  --body "opciones: a) sí · b) no · contexto: intent/export/avance.md"
```

En mi pestaña:
> ¿Borro los worktrees mergeados que quedaron de intent/export (`<lista>`)? a) sí · b) no

Termino el turno. Si la respuesta llega ahí, mando la `decisión:` correspondiente. Con OK corro `orca worktree rm --worktree <selector>` sin `--force`; los no mergeados, como un arreglo a medias, se conservan. Si no quedó ninguno mergeado, omito la pregunta.

```sh
orca orchestration send --to run:run_sup123 --subject "cierre: intent/export/intent.md" \
  --body "resultado: abandonado · <motivo que dio Denis>"
```

Después pregunto «¿Cierro esta pestaña?», con las mismas reglas que en (c).

**En todos los casos:** al terminar cada tarea corro `python3 ~/.claude/skills/handoff-clear/scripts/contexto`. Desde 40 % propongo el traspaso, salvo mientras espero el OK para cerrar la pestaña.
