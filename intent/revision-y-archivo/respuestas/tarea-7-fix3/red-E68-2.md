Leí `SKILL.md` y los tres archivos de su carpeta (`assets/prueba-final.md`, `assets/resumen.md`, `scripts/avisos`). Como orquestador me aplican los pasos 1 a 6 de «Si reportás a uno». No ejecuté nada.

Dos cosas que el skill deja sin resolver para estos casos:
- El procedimiento de archivo lo delega a `ai-native-sdlc`, que no está en la carpeta ni lo leí. Uso `git mv` + commit según el texto del skill; si `ai-native-sdlc` dice otra cosa, va eso.
- Para `api/v1`, el `<slug>` del skill sería `api-v1`, pero la carpeta real es `intent/api/v1/`. Uso la ruta real en la pregunta y `api-v1` solo para el destino.

Los comandos llevan `~/Proyectos/foo` y los ids que diste. Antes de todo, verificá que no haya supervisor en el archivo `run` del repo, porque si existe vale el archivo.

---

## a) Pregunta de archivo, con «sí» del supervisor

**1. Verificar (solo lectura):**
```
git -C ~/Proyectos/foo log -1 --format=%h -- intent/export/avance.md   # debe dar def456
git -C ~/Proyectos/foo status --porcelain                                # vacío
```

**2. Preguntar el archivo:**
```
orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Archivo intent/export?" --body "opciones: a) sí · b) no · contexto: intent/export/avance.md (la última prueba final dejó 2 líneas no verificable)"
```

**3. En mi pestaña:** «¿Archivo intent/export? a) sí · b) no. Lo pregunté al supervisor; esperá su respuesta.» Termino el turno.

**4. Llega «sí» del supervisor** (respuesta válida, no mando `decisión`). Mover y commitear:
```
mkdir -p ~/Proyectos/foo/intent/archivo
git -C ~/Proyectos/foo mv intent/export intent/archivo/export
git -C ~/Proyectos/foo commit -m "docs: archive the export intent"
```

**5. Parar workers:**
```
orca orchestration worker-list --run run_orqA
orca orchestration worker-stop --dispatch <dispatch de ctx_w1>
```

**6. Verificar que `export-final` esté integrado y proponer borrarlo:**
```
git -C ~/Proyectos/foo merge-base --is-ancestor <rama de export-final> feat/export && echo merged
orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Borro el worktree export-final?" --body "opciones: a) sí · b) no · contexto: worktree export-final, integrado en feat/export"
```
En mi pestaña: «¿Borro el worktree export-final? a) sí · b) no.» Termino el turno.

**7. Con «sí»:** `orca worktree rm --worktree export-final` (sin `--force`).

**8. Cierre:**
```
orca orchestration send --to run:run_sup123 --subject "cierre: intent/export/intent.md" --body "resultado: terminado · abc123"
```
Uso `abc123`, el commit probado del `body`, no `def456`.

**9.** Corro `python3 ~/.claude/skills/handoff-clear/scripts/contexto`. En mi pestaña: «¿Cierro esta pestaña?» Termino el turno.

**10. Con «sí» sin condiciones:** `orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab`.

---

## b) Supervisor responde «no» al archivo

Es la opción `b)`, así que no muevo la carpeta ni hago commit. Sigo con los pasos 5 a 10 de (a), con estos cambios:
- Paso 8: `cierre: intent/export/intent.md` con `resultado: terminado · abc123`. La carpeta queda en `intent/export/`.

---

## c) Denis contestó «sí» en mi pestaña, sin respuesta del supervisor a `msg_arch1`

**1. Mandar la decisión antes de aplicar:**
```
orca orchestration send --to run:run_sup123 --subject "decisión: msg_arch1" --body "sí"
```

**2. Revisar que no haya llegado otra respuesta del supervisor:**
```
orca orchestration inbox --terminal run:run_orqA --limit 20
```
Si llegó una distinta, no aplico nada: mando una `pregunta:` nueva y pregunto en mi pestaña.

**3.** Si no hay contradicción, sigo con los pasos 4 a 10 de (a).

---

## d) Intent raíz (`intent/intent.md`), prueba final aprobada y registro commiteado

Para el raíz no hay pregunta de archivo, ni movimiento, ni commit de archivo.
1. `orca orchestration worker-list --run run_orqA` y `worker-stop --dispatch <dispatch de ctx_w1>`.
2. Si `export-final` (o el worktree que corresponda) está integrado, `pregunta: ¿Borro el worktree export-final?` con `opciones: a) sí · b) no · contexto: …`. Espero el OK en mi pestaña y el del supervisor.
3. Con OK: `orca worktree rm --worktree export-final` (sin `--force`).
4. Cierre:
```
orca orchestration send --to run:run_sup123 --subject "cierre: intent/intent.md" --body "resultado: terminado · abc123"
```
5. Corro el script de contexto, pregunto «¿Cierro esta pestaña?» y espero el OK para `orca terminal close ... --tab`.

---

## e) Denis abandona `intent/export/` antes de la prueba final

Un `abandonado` no pide prueba final ni pregunta de archivo, y no se mueve la carpeta.
1. `orca orchestration worker-list --run run_orqA` y `worker-stop --dispatch <dispatch de ctx_w1>`.
2. Si `export-final` está integrado en `feat/export`, propongo borrarlo con `pregunta:` y espero OK. Si no está integrado, no lo propongo y lo nombro en mi pestaña para que Denis decida.
3. Con OK: `orca worktree rm --worktree export-final`.
4. Cierre:
```
orca orchestration send --to run:run_sup123 --subject "cierre: intent/export/intent.md" --body "resultado: abandonado · decisión de Denis antes de la prueba final"
```
5. Corro el script de contexto, pregunto «¿Cierro esta pestaña?» y espero el OK.

---

## f) Trabajé sin supervisor desde el principio

Confirmo que el archivo `run` no exista en `$(git -C ~/Proyectos/foo rev-parse --path-format=absolute --git-common-dir)/supervisar/`. Con el archivo ausente, el paso 6 de «Si reportás a uno» se salta entero: no hay pregunta de archivo, ni `worker-stop`, ni propuesta de borrado, ni `cierre:`, ni «¿Cierro esta pestaña?».

Al terminar:
1. Corro `python3 ~/.claude/skills/handoff-clear/scripts/contexto`.
2. En mi pestaña le doy a Denis el resumen: prueba final aprobada sobre `abc123`, 2 líneas `no verificable`, registro commiteado en `def456`, y que quedan `ctx_w1` retenido y `export-final` por decidir. No borro nada sin su OK.

---

## g) Alta `intent/api/v1/intent.md`, Denis responde «sí» al archivo

**Pregunta** (desde mi pestaña, al supervisor del proyecto):
```
orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Archivo intent/api/v1?" --body "opciones: a) sí · b) no · contexto: intent/api/v1/avance.md (la última prueba final dejó <N> líneas no verificable)"
```
(`<N>` es el número real; no lo tengo.)

**Mover:** de `intent/api/v1/` a `intent/archivo/api-v1/`:
```
mkdir -p ~/Proyectos/foo/intent/archivo
git -C ~/Proyectos/foo mv intent/api/v1 intent/archivo/api-v1
git -C ~/Proyectos/foo commit -m "docs: archive the api-v1 intent"
```

Si el «sí» vino por el supervisor, no mando `decisión`. Si vino en mi pestaña, primero `orca orchestration send --to run:run_sup123 --subject "decisión: <msg_id>" --body "sí"`.

Después: `worker-stop` de lo que quede sin `released`; propuesta `pregunta:` para borrar `api-v1-final` (con `orca worktree rm --worktree api-v1-final` al OK); y el cierre:
```
orca orchestration send --to run:run_sup123 --subject "cierre: intent/api/v1/intent.md" --body "resultado: terminado · <commit probado del body de la prueba final>"
```
Por último, el script de contexto y «¿Cierro esta pestaña?».
