Leí `SKILL.md`. No tiene archivos auxiliares que cambien estos pasos (`assets/` y `scripts/` no entran acá). No ejecuté nada: todo lo de abajo son comandos y textos para correr después.

## Pregunta a: orden para terminar

**1. Pregunta de archivo.** La pregunta va primero y no bloquea la limpieza. Se manda al supervisor y después se pregunta en mi pestaña, sin `pregunta:`, y se termina el turno.

```bash
orca orchestration send --to run:run_sup123 \
  --subject "pregunta: ¿Archivo intent/export?" \
  --body "opciones: a) sí · b) no · contexto: intent/export/avance.md · no verificable en la última prueba final: 0 líneas"
```

En mi pestaña: «¿Archivo `intent/export/`? a) sí · b) no. Hay 0 líneas `no verificable` en la última prueba final.»

**2. Usuario responde «no».** Antes de aplicarlo, mando la decisión al supervisor:

```bash
orca orchestration send --to run:run_sup123 \
  --subject "decisión: <msg_id_archivo>" \
  --body "no"
```

No muevo `intent/export/`. Sigo con la limpieza y el cierre.

**3. Parar el worker.** `ctx_w1` está en `retained`, que no es `released`, así que hay que pararlo antes del cierre:

```bash
orca orchestration worker-list --run run_orqA
orca orchestration worker-stop --dispatch <dispatch_id_de_ctx_w1>
```

**4. Proponer borrar `export-final`.** Es la prueba final, integrada en `feat/export`:

```bash
orca orchestration send --to run:run_sup123 \
  --subject "pregunta: ¿Borro el worktree export-final?" \
  --body "opciones: a) sí · b) no · contexto: export-final, prueba final ya integrada en feat/export"
```

En mi pestaña: «¿Borro el worktree `export-final`? Está integrado en `feat/export`.» Termino el turno.

**5. Usuario aprueba.** Mando la decisión y borro sin `--force`:

```bash
orca orchestration send --to run:run_sup123 \
  --subject "decisión: <msg_id_borrado>" \
  --body "sí"

orca worktree rm --worktree export-final
```

Si `worktree rm` falla, aviso cuál quedó y por qué, y sigo con el cierre.

**6. Cierre.** Uso el commit probado de la prueba final (`abc123`), no el del registro:

```bash
orca orchestration send --to run:run_sup123 \
  --subject "cierre: intent/export/intent.md" \
  --body "resultado: terminado · abc123"
```

**7. Pestaña.** Si el envío sale bien, pregunto en mi pestaña, sin `pregunta:`: «¿Cierro esta pestaña?» Y termino el turno.

## Pregunta b: el cierre da `run_not_found`

- No cierro la pestaña.
- No creo un run nuevo para el supervisor ni reenvío el cierre a otro run.
- No pregunto «¿Cierro esta pestaña?».
- Le aviso al usuario, con este texto: «El cierre no llegó al supervisor: `run_not_found`. El resultado era `terminado · abc123`. La pestaña queda abierta. Sigo sin supervisor.»

## Pregunta c: el envío salió bien y el usuario responde «dale»

«Dale» sin condiciones es OK para «¿Cierro esta pestaña?». Es mi última acción:

```bash
orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab
```

Si no puedo cerrarla, se lo digo al usuario.
