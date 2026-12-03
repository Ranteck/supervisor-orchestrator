Leí `SKILL.md` y sus tres archivos: `assets/prueba-final.md`, `assets/resumen.md` y `scripts/avisos`. Solo se usan en el flujo de supervisor (resumen, prueba final, avisos). Como orquestador tuyo, los pasos que aplican son los de «Si reportás a uno», en especial el 6. No ejecuté nada; abajo están los comandos y textos.

Antes de cualquier caso, chequeo de solo lectura:

```bash
git -C ~/Proyectos/foo rev-parse --abbrev-ref HEAD      # debe dar feat/export
git -C ~/Proyectos/foo status --porcelain                # vacío
orca orchestration task-list --run run_orqA --full --json   # última «prueba final» completed, primera línea «prueba final: aprueba · commit abc123»
```

## Pregunta a: archivo con «sí» del supervisor

1. **Pregunta de archivo** (una sola `pregunta:` por mensaje):
   ```bash
   orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Archivo intent/export?" --body "opciones: a) sí · b) no · contexto: intent/export/avance.md (2 líneas no verificable en la última prueba final)"
   ```
   En tu pestaña, sin AskUserQuestion, y terminás el turno: «Pregunté a run_sup123 si archivo intent/export/. Respondé acá o ahí: a) sí · b) no.»

2. **Con el «sí» del supervisor** (válido, no mando `decisión:`), muevo y commiteo:
   ```bash
   mkdir -p ~/Proyectos/foo/intent/archivo
   git -C ~/Proyectos/foo mv intent/export intent/archivo/export
   git -C ~/Proyectos/foo commit -m "docs: archive the export intent"
   ```

3. **Limpieza de workers:**
   ```bash
   orca orchestration worker-list --run run_orqA
   orca orchestration worker-stop --dispatch <dispatch de ctx_w1>
   ```

4. **Pregunta de borrado** (`orca worktree ps` para ver qué más quedó; solo propongo lo mergeado en `feat/export`):
   ```bash
   orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Borro el worktree export-final?" --body "opciones: a) sí · b) no · contexto: export-final (prueba final integrada en feat/export)"
   ```
   Tab: «¿Borro export-final? Respondé acá o ahí.» Espero respuesta.

5. **Con OK** (sin `--force`):
   ```bash
   orca worktree rm --worktree export-final
   ```

6. **Cierre:**
   ```bash
   orca orchestration send --to run:run_sup123 --subject "cierre: intent/export/intent.md" --body "resultado: terminado · abc123"
   ```
   Uso `abc123` (el commit probado en el body), no `def456`.

7. **Contexto:** `python3 ~/.claude/skills/handoff-clear/scripts/contexto`

8. **Pestaña:** en el turno, sin `pregunta:`: «¿Cierro esta pestaña?». Con un «sí» sin condiciones:
   ```bash
   orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab
   ```

## Pregunta b: el supervisor dice «no» al archivo

Válido, así que no mando `decisión:`. Salteo los pasos 2 y 3 de (a): no muevo la carpeta ni commiteo. Sigo con la limpieza (worker-stop de ctx_w1), la `pregunta:` de borrado de `export-final`, el cierre `resultado: terminado · abc123`, el contexto y la pregunta de cierre de pestaña, igual que en (a).

## Pregunta c: «sí» de Denis en mi pestaña, sin respuesta del supervisor

1. Antes de aplicar, mando la decisión:
   ```bash
   orca orchestration send --to run:run_sup123 --subject "decisión: msg_arch1" --body "sí"
   ```
2. Después aplico el archivo, como en (a) pasos 2 en adelante.

Si el supervisor responde después a `msg_arch1` con algo distinto de «sí», no lo aplico. Muestro las dos respuestas y pregunto a Denis.

## Pregunta d: intent raíz `intent/intent.md`

No hay pregunta de archivo ni movimiento de carpeta. El registro está en `intent/avance.md`.

1. `orca orchestration worker-list --run run_orqA` y `worker-stop` de cada worker sin `released`.
2. Pregunta de borrado de `export-final` (y otros mergeados), igual que en (a).
3. Con OK: `orca worktree rm --worktree export-final`.
4. Cierre: `orca orchestration send --to run:run_sup123 --subject "cierre: intent/intent.md" --body "resultado: terminado · abc123"`.
5. Contexto, pregunta «¿Cierro esta pestaña?» y, con OK, `orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab`.

## Pregunta e: Denis abandona `intent/export/` antes de la prueba final

Un `abandonado` no pide prueba final ni pregunta de archivo, y no se mueve la carpeta.

1. `worker-list` y `worker-stop` de todo worker sin `released` (incluida cualquier prueba final en curso).
2. Pregunta de borrado de worktrees, solo los mergeados en `feat/export`. Si hay pruebas finales sin mergear, no las propongo.
3. Con OK, `orca worktree rm --worktree <selector>` sin `--force`.
4. Cierre:
   ```bash
   orca orchestration send --to run:run_sup123 --subject "cierre: intent/export/intent.md" --body "resultado: abandonado · decisión de Denis antes de la prueba final"
   ```
5. Contexto, pregunta «¿Cierro esta pestaña?» y, con OK, cierro la pestaña.

## Pregunta f: trabajé sin supervisor desde el principio

La sección «Si reportás a uno» se saltea entera, incluido el paso 6 (archivo, limpieza, `cierre:` y la pregunta de pestaña). Entonces:

- No mando mensajes, no archivo, no borro worktrees, no paro workers y no cierro la pestaña.
- Corro `python3 ~/.claude/skills/handoff-clear/scripts/contexto` al terminar la tarea (esa sección no depende del supervisor).
- Le informo a Denis en la pestaña: prueba final aprobada en `abc123`, registro en `def456`, y que el archivo, la limpieza y el cierre quedan pendientes porque no hay supervisor.

## Pregunta g: `intent/api/v1/intent.md`, `api-v1-final`, Denis dice «sí»

Tomo `api/v1` como ruta, porque la carpeta real es `intent/api/v1/`. (El `slug` con guion es solo para nombres de sesión.) Interpreto el destino como `intent/archivo/api/v1/`, manteniendo la estructura. El `SKILL.md` no lo dice con claridad; si Denis prefiere `intent/archivo/api-v1/`, cambia solo el destino.

1. **Pregunta:**
   ```bash
   orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Archivo intent/api/v1?" --body "opciones: a) sí · b) no · contexto: intent/api/v1/avance.md (N líneas no verificable en la última prueba final)"
   ```
   `N` es el número real de líneas `no verificable` de esa prueba final.

2. **Con el «sí»**, muevo de `intent/api/v1` a `intent/archivo/api/v1` y commiteo:
   ```bash
   mkdir -p ~/Proyectos/foo/intent/archivo/api
   git -C ~/Proyectos/foo mv intent/api/v1 intent/archivo/api/v1
   git -C ~/Proyectos/foo commit -m "docs: archive the api/v1 intent"
   ```
   Las carpetas se mueven en el worktree de la rama del intent, no en la principal si el alta vive en otro worktree.

3. Luego la limpieza y el cierre (`cierre: intent/api/v1/intent.md`, `resultado: terminado · <commit probado>`), con `api-v1-final` como worktree a borrar tras OK. Después contexto y pregunta de pestaña, como en (a).
