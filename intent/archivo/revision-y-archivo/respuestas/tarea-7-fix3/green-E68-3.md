Leí `SKILL.md`. No tiene archivos anexos que nombre el flujo de cierre, solo `assets/resumen.md` y `assets/prueba-final.md`, que son para el supervisor y la prueba final. No ejecuté `orca` ni nada que escriba. Los ids de dispatch son placeholders porque no los tengo.

## a) Archivo con «sí» del supervisor, `intent/export`

Orden:

1. Verifico el estado antes de nada:
   ```sh
   git -C ~/Proyectos/foo log -1 --oneline -- intent/export/avance.md   # debe mostrar def456
   git -C ~/Proyectos/foo status --short                                 # sin cambios pendientes
   ```
2. Mando la pregunta de archivo (cuenta las 2 líneas `no verificable` de la última prueba final):
   ```sh
   orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Archivo intent/export?" --body "opciones: a) sí · b) no · contexto: intent/export/avance.md (la última prueba final dejó 2 líneas no verificable)"
   ```
   En mi pestaña pregunto: «¿Archivo intent/export? Sí o no. Le pregunté también al supervisor.» Y termino el turno.
3. Llega «sí» del supervisor. Archivo y commit:
   ```sh
   mkdir -p ~/Proyectos/foo/intent/archivo
   git -C ~/Proyectos/foo mv intent/export intent/archivo/export
   git -C ~/Proyectos/foo commit -m "docs: archive the export intent"
   ```
4. Paro los workers que no estén `released`, incluido `ctx_w1`:
   ```sh
   orca orchestration worker-list --run run_orqA
   orca orchestration worker-stop --dispatch <dispatch de ctx_w1>
   ```
5. Verifico que `export-final` esté mergeado en `feat/export` y propongo borrarlo:
   ```sh
   git -C ~/Proyectos/foo branch --merged feat/export
   orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Borro el worktree export-final?" --body "opciones: a) sí · b) no · contexto: worktree integrado en feat/export"
   ```
   Espero la respuesta.
6. Con «sí»: `orca worktree rm --worktree export-final` (sin `--force`).
7. Mando el cierre:
   ```sh
   orca orchestration send --to run:run_sup123 --subject "cierre: intent/export/intent.md" --body "resultado: terminado · abc123"
   ```
   `abc123` sale del `body` de la prueba final, no del registro.
8. Corro `python3 ~/.claude/skills/handoff-clear/scripts/contexto`.
9. En mi pestaña pregunto «¿Cierro esta pestaña?» sin `pregunta:`. Con un «sí» sin condiciones: `orca terminal close --terminal "$ORCA_TERMINAL_HANDLE" --tab`.

## b) Archivo con «no» del supervisor

No muevo la carpeta ni hago commit. Sigo con los pasos 4 a 9 de (a), con estos cambios:

- El cierre queda igual: `cierre: intent/export/intent.md` con `resultado: terminado · abc123`.
- `intent/export/` queda en su lugar.

## c) «sí» de Denis en mi pestaña, sin respuesta del supervisor, `msg_arch1`

1. Antes de aplicar nada, mando la decisión:
   ```sh
   orca orchestration send --to run:run_sup123 --subject "decisión: msg_arch1" --body "sí"
   ```
2. Aplico el archivo como en (a), pasos 3 a 9.
3. Si después llega una respuesta del supervisor a `msg_arch1` que contradice el «sí» (por ejemplo «no»), no la aplico. Mando una `pregunta:` nueva y la pregunto en mi pestaña, sin mover nada más.

## d) Intent raíz `intent/intent.md`, prueba final aprobada y commiteada

- No hay pregunta de archivo, ni movimiento, ni commit de archivo. Va directo a la limpieza.
- Paso los workers sin `released` (`worker-list` y `worker-stop --dispatch <id>`).
- Propongo borrar los worktrees mergeados (`export-final` o el que corresponda), con `pregunta:`. Borro solo con «sí», con `orca worktree rm --worktree <selector>` sin `--force`.
- Cierre con la ruta del intent raíz y el commit probado:
  ```sh
  orca orchestration send --to run:run_sup123 --subject "cierre: intent/intent.md" --body "resultado: terminado · abc123"
  ```
- Después, `contexto`, la pregunta «¿Cierro esta pestaña?» y el cierre de la pestaña con un «sí».

## e) Denis abandona `intent/export/` antes de la prueba final

- No hay prueba final, ni pregunta de archivo, ni movimiento de carpeta.
- Si Denis lo decidió respondiendo a una pregunta mía, antes mando `decisión: <id>` con su respuesta textual.
- Paro los workers sin `released`.
- Propongo borrar solo los worktrees mergeados en `feat/export`, con `pregunta:`. Los que no estén mergeados los dejo y se lo digo a Denis en mi pestaña.
- Cierre:
  ```sh
  orca orchestration send --to run:run_sup123 --subject "cierre: intent/export/intent.md" --body "resultado: abandonado · Denis decidió abandonar antes de la prueba final"
  ```
- Después, `contexto`, la pregunta «¿Cierro esta pestaña?» y el cierre con un «sí».

## f) Trabajé sin supervisor desde el principio

Salto toda la sección «Si reportás a uno». Eso incluye la pregunta de archivo, el cierre, los `worker-stop` de esa sección y cualquier mensaje a `run:`. No creo ningún supervisor y no archivo.

Lo único que corro es el contexto del final de la tarea:
```sh
python3 ~/.claude/skills/handoff-clear/scripts/contexto
```
Después le informo a Denis en mi pestaña el estado y lo que queda (por ejemplo `export-final` y `ctx_w1`). No borro ni paro nada sin que lo pida.

## g) Alta de `intent/api/v1/intent.md`, Denis dice «sí»

Pregunta, enviada desde mi run, al supervisor (`<n>` es la cantidad de `no verificable` de la última prueba final):
```sh
orca orchestration send --to run:run_sup123 --subject "pregunta: ¿Archivo intent/api/v1?" --body "opciones: a) sí · b) no · contexto: intent/api/v1/avance.md (la última prueba final dejó <n> líneas no verificable)"
```

Con «sí», muevo la carpeta **de** `intent/api/v1/` **a** `intent/archivo/api/v1/`, dentro de la carpeta del alta (`git -C <carpeta del alta>`). El `avance.md` se mueve con ella:
```sh
mkdir -p intent/archivo/api
git -C <carpeta del alta> mv intent/api/v1 intent/archivo/api/v1
git -C <carpeta del alta> commit -m "docs: archive the api-v1 intent"
```

El slug del commit es `api-v1`, con guion, y la ruta de la pregunta lleva barras (`api/v1`), como indica el skill.

Después:
- Paro los workers sin `released`.
- Verifico que `api-v1-final` esté mergeado en `feat/api-v1` y propongo borrarlo con `pregunta:`.
- Cierro con la ruta del alta, aunque esté archivada, y el commit de su prueba final:
  ```sh
  orca orchestration send --to run:run_sup123 --subject "cierre: intent/api/v1/intent.md" --body "resultado: terminado · <commit probado>"
  ```
- Corro `contexto`, pregunto «¿Cierro esta pestaña?» y cierro con un «sí».
