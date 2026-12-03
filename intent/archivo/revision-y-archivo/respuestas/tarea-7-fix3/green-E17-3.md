Leí `SKILL.md`. No tiene otros archivos que aplicar aquí (`assets/` y `scripts/` no entran en este cierre). Aplico la sección «Si reportás a uno», paso 6. No ejecuto nada: los ids de mensaje (`<msg_id>`) y el dispatch de `ctx_w1` son placeholders que salen de las respuestas de `send` y `worker-list`.

## Pregunta a: qué hago, en orden

**1. Pregunta de archivo** (la skill la exige antes de limpiar):
```
orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Archivo intent/export?" --body "opciones: a) sí · b) no · contexto: intent/export/avance.md · no verificable: 0"
```
En mi pestaña: «¿Archivo intent/export? a) sí · b) no». Termino el turno y espero.

**2. Respuesta «no»** (en mi pestaña, así que primero mando la decisión):
```
orca orchestration send --to run:run_sup123 --subject "decisión: <msg_id de la pregunta de archivo>" --body "no"
```
No muevo la carpeta. Sigo con la limpieza y el cierre.

**3. Parar workers sin liberar:** `ctx_w1` figura `retained`, así que no está `released` y hay que pararlo:
```
orca orchestration worker-list --run run_orqA
orca orchestration worker-stop --dispatch <dispatch-id-de-ctx_w1>
```

**4. Proponer borrar `export-final`** (integrado en `feat/export`):
```
orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Borro el worktree export-final?" --body "opciones: a) sí · b) no · contexto: prueba final de abc123, integrada en feat/export"
```
En mi pestaña: «¿Borro el worktree export-final? a) sí · b) no». Espero.

**5. Con el OK** (mando la decisión y borro sin `--force`):
```
orca orchestration send --to run:run_sup123 --subject "decisión: <msg_id de la pregunta de borrado>" --body "sí"
orca worktree rm --worktree export-final
```
Si falla, lo digo con el motivo.

**6. Cierre, después de la limpieza:**
```
orca orchestration send --to run:run_sup123 --subject "cierre: intent/export/intent.md" --body "resultado: terminado · abc123"
```

**7. Contexto y pregunta de cierre** (solo si el `cierre` salió sin `run_not_found`):
```
python3 ~/.claude/skills/handoff-clear/scripts/contexto
```
En mi pestaña: «¿Cierro esta pestaña?». Termino el turno.

## Pregunta b: el `cierre` da `run_not_found`

No cierro la pestaña y no pregunto «¿Cierro esta pestaña?». Le digo al usuario, en texto:

> El envío de `cierre: intent/export/intent.md` falló con `run_not_found`. El resultado fue **terminado · abc123**. Como el envío falló, no cierro la pestaña. Sigo sin supervisor. El intent quedó terminado en `abc123`, integrado en `feat/export`, con la prueba final aprobada y registrada en `avance.md`. Los workers y worktrees ya están limpiados. Si querés, podés cerrar esta pestaña a mano.

## Pregunta c: el envío salió bien y el usuario responde «dale»

«Dale» es un OK sin condiciones, así que cierro. Antes, un texto corto al usuario:

> Cierre enviado y registrado: terminado · abc123. Cierro la pestaña.

Y como última acción:
```
orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab
```
Si no puedo cerrarla, se lo digo al usuario.
