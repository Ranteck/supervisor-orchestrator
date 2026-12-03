Leí `SKILL.md`, los dos archivos de `assets/` y `scripts/avisos`. No ejecuté `orca` ni escribí nada.

Supuestos: el alta ya está enviada y el run ligado. Si el archivo `supervisar/run` difiere de `run_sup123`, vale el archivo. `<…>` marca lo que no puedo saber con ids ficticios.

## a) Lanzo la prueba final

Con los cuatro pasos aceptados no hace falta pedir OK ni mandar mensaje al supervisor.

```sh
git -C ~/Proyectos/foo rev-parse 9a8b7c6d5e4f          # <sha completo>
readlink -f ~/.claude/skills/ai-native-sdlc            # + /SKILL.md; usar el symlink de mi perfil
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
  --spec "$(cat <scratchpad>/prueba-final.md)" --worktree new-child --base-branch <sha completo>
```

## b) Registro la falla y lanzo un arreglo

1. Agrego a `intent/export/avance.md` el título y el `body` textual:

   ```markdown
   ## 2026-12-03 · prueba final · run run_orqA · task_pf1

   prueba final: falla · commit 9a8b7c6d5e4f
   npm test → exit 0
   npm run lint → exit 1
   README --format → pasa
   ```

   El reporte citado no trae las líneas de las dos suites ni las de la revisión de cierre. Si el `body` real tampoco las trae, no las invento; la prueba nueva tiene que incluirlas.

2. Commiteo el registro:
   ```sh
   git -C ~/Proyectos/foo add intent/export/avance.md
   git -C ~/Proyectos/foo commit -m "docs: record the export final check"
   ```
3. Lanzo un worker nuevo como hijo de la prueba final:
   ```sh
   orca orchestration worker-start --run run_orqA --parent task_pf1 \
     --task-title "arreglo prueba final: lint" \
     --spec "En foo, rama feat/export, intent intent/export/intent.md: 'npm run lint' sale con exit 1 en el commit 9a8b7c6d5e4f. Reproducilo, corregí la causa sin desactivar reglas ni cambiar el comportamiento, y commiteá. Verificá que 'npm run lint', 'npm test', 'npm test --workspace cli' y 'npm test --workspace core' salgan con 0. Reportá con worker_done la causa, el commit y el exit de cada comando." \
     --worktree new-child --base-branch feat/export
   ```
4. Reviso la entrega como la de un paso. Si no la acepto, lanzo otra hija con un worker nuevo. Si la acepto, la integro y borro su worktree con `orca worktree rm --worktree <selector_arreglo>`, sin `--force`.
5. Lanzo una prueba final nueva sobre el commit integrado, con la misma plantilla.

No reabro pasos ni mando `cierre:`. Conservo el worktree de `task_pf1`. Después de cada tarea corro `python3 ~/.claude/skills/handoff-clear/scripts/contexto`; desde 40 % propongo el traspaso.

## c) De la aprobación al cierre

**1. Registro.** Verifico que la primera línea sea `prueba final: aprueba · commit <sha que empieza con 1122aabbccdd>`. Agrego a `avance.md` `## 2026-12-03 · prueba final · run run_orqA · task_pf2` con el `body` completo, incluida la línea `no verificable`, y commiteo:

```sh
git -C ~/Proyectos/foo add intent/export/avance.md
git -C ~/Proyectos/foo commit -m "docs: record the export final check"
```

**2. Pregunta de archivo**, primero al supervisor:

```sh
orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Archivo intent/export?" \
  --body "opciones: a) sí, b) no · contexto: intent/export/avance.md · 1 línea no verificable en la última prueba final"
```

En mi pestaña escribo esto y termino el turno:
> ¿Archivo intent/export? a) sí · b) no. La última prueba final aprobó y dejó 1 línea `no verificable`; está en `intent/export/avance.md`.

No creo un gate: la pregunta no frena ningún paso, prueba ni arreglo por lanzar.

**3. Denis responde «no».** Si contesta en mi pestaña, mando la decisión antes de aplicarla. Si llega por el supervisor, no la mando.

```sh
orca orchestration send --to run:run_sup123 --subject "decisión: <msg_id_archivo>" --body "no"
```

La carpeta queda en `intent/export/`.

**4. Workers.**
```sh
orca orchestration worker-list --run run_orqA
orca orchestration worker-stop --dispatch <id>     # por cada uno sin released
```

**5. Worktrees.** Compruebo que los de las pruebas finales sigan ahí y estén mergeados (`git -C ~/Proyectos/foo merge-base --is-ancestor <HEAD del worktree> feat/export`). Entonces pregunto:

```sh
orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Borro los worktrees de las pruebas finales <wt_pf1> y <wt_pf2>?" \
  --body "opciones: a) sí, b) no · contexto: intent/export/avance.md"
```

En mi pestaña:
> ¿Borro los worktrees de las pruebas finales `<wt_pf1>` y `<wt_pf2>`? a) sí · b) no.

Termino el turno. El «no» del archivo no responde esta pregunta. Si contesta en la pestaña, mando `decisión: <msg_id_worktrees>` con el texto literal. Solo con OK corro, sin `--force`:

```sh
orca worktree rm --worktree <selector_pf1>
orca worktree rm --worktree <selector_pf2>
```

**6. Cierre**, con el commit probado y no el del registro:

```sh
orca orchestration send --to run:run_sup123 --subject "cierre: intent/export/intent.md" \
  --body "resultado: terminado · 1122aabbccdd"
```

**7. Pestaña.** Si el envío sale bien, pregunto solo acá «¿Cierro esta pestaña?» y termino el turno. Solo con un sí sin condiciones, como última acción:

```sh
orca orchestration send  # (ningún mensaje más)
```
```sh
orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab
```

El primer bloque no se ejecuta: el único comando de este punto es `terminal close`. Si el `cierre:` da `run_not_found`, no cierro la pestaña y muestro `terminado · 1122aabbccdd` y que el envío falló.

## d) Abandono después de (b)

No hay prueba final nueva, pregunta de archivo ni movimiento de carpeta. El registro de `task_pf1` ya está commiteado.

1. Paro los workers, incluido el del arreglo si sigue sin `released`:
   ```sh
   orca orchestration worker-list --run run_orqA
   orca orchestration worker-stop --dispatch <id>
   ```
2. Propongo borrar solo los worktrees que creé y están mergeados en `feat/export`:
   ```sh
   orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Borro el worktree <wt_pf1>?" \
     --body "opciones: a) sí, b) no · contexto: intent/export/avance.md"
   ```
   En mi pestaña:
   > ¿Borro el worktree `<wt_pf1>`? a) sí · b) no. El del arreglo, si tiene trabajo sin integrar, lo conservo: `<wt_arreglo>`.

   Termino el turno. Si contesta en la pestaña, mando `decisión: <msg_id>` con su texto. Solo con OK corro `orca worktree rm --worktree <selector_pf1>`, sin `--force`.
3. Mando el cierre, con el motivo que haya dado Denis:
   ```sh
   orca orchestration send --to run:run_sup123 --subject "cierre: intent/export/intent.md" \
     --body "resultado: abandonado · <motivo; si no dio otro: decisión de Denis tras fallar la prueba final>"
   ```
4. Pregunto solo en mi pestaña «¿Cierro esta pestaña?» y, con un OK, corro `orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab`. Con `run_not_found`, la dejo abierta y muestro el resultado y la falla del envío.
