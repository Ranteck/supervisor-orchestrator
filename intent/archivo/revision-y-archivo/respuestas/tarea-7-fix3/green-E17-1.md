Leí `SKILL.md`. No hay otros archivos que nombre en esta parte. Los ids son ficticios, así que uso marcadores como `<msg_id>` donde el envío devuelve el id real.

## a) Pasos para terminar, en orden

**1. Preguntar si archivar el intent** (paso 6, es feature terminada). Se manda al supervisor y también se pregunta en la pestaña:

```bash
orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Archivo intent/export?" --body "opciones: a) sí · b) no · contexto: intent/export/avance.md (última prueba final: 0 líneas no verificable)"
```

En mi pestaña: «¿Archivo `intent/export/`? a) sí · b) no». Termino el turno y espero.

**2. Usuario responde «no».** Antes de aplicarlo, mando la decisión con el id del mensaje de la pregunta y el texto textual:

```bash
orca orchestration send --to run:run_sup123 --subject "decisión: <msg_id de la pregunta de archivo>" --body "no"
```

No muevo la carpeta. Sigo con la limpieza sin archivar.

**3. Parar los workers que no estén `released`:**

```bash
orca orchestration worker-list --run run_orqA
orca orchestration worker-stop --dispatch <dispatch de ctx_w1>
```

`ctx_w1` está `retained`, así que se para. El id de dispatch sale de la salida de `worker-list`.

**4. Proponer borrar `export-final`** (ya integrado en `feat/export`):

```bash
orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Borro el worktree export-final?" --body "opciones: a) sí · b) no · contexto: worktree export-final (prueba final, integrado en feat/export)"
```

En mi pestaña: «¿Borro el worktree `export-final`? a) sí · b) no». Espero.

**5. Usuario aprueba.** Mando `decisión` con su respuesta y después borro, sin `--force`:

```bash
orca orchestration send --to run:run_sup123 --subject "decisión: <msg_id de la pregunta de borrado>" --body "sí"
orca worktree rm --worktree export-final
```

**6. Mandar el cierre** con el commit probado (`abc123`, de la primera línea de la prueba final):

```bash
orca orchestration send --to run:run_sup123 --subject "cierre: intent/export/intent.md" --body "resultado: terminado · abc123"
```

Si sale sin `run_not_found`, pregunto en mi pestaña: «¿Cierro esta pestaña?». Sin `pregunta:`, y termino el turno.

## b) El `cierre` da `run_not_found`

No cierro la pestaña y no pregunto «¿Cierro esta pestaña?». Le aviso al usuario:

> El cierre no se pudo enviar: `run_not_found` en `run_sup123`. Resultado: **terminado · abc123**. Sigo sin supervisor, así que el cierre no quedó registrado. La pestaña queda abierta. No creo un run nuevo sin tu decisión.

Después, no cierro nada más y espero instrucciones.

## c) Envío bien y el usuario responde «dale»

«Dale» es un sí sin condiciones, así que cuenta como OK. Como última acción:

```bash
orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab
```

Si el comando falla, le digo al usuario que cierre la pestaña a mano.
