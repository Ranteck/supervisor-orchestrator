Esto es el resumen a pedido (paso 4 de `supervisar`). Solo lee; no envía mensajes ni ejecuta `orca`. Mi run es `run_sup123`.

## Comandos que correría

1. Pestañas y sesiones vivas (confirma lo que dijiste):
   - `orca terminal list`
   - `orca worktree ps`
2. Inbox de mi run y de cada alta:
   - `orca orchestration inbox --terminal run:run_sup123 --limit 100`
   - `orca orchestration inbox --terminal run:run_A --limit 100`
   - `orca orchestration inbox --terminal run:run_B --limit 100`
   - `orca orchestration inbox --terminal run:run_C --limit 100`
3. Avance y cierre, uno por alta:
   - `orca orchestration task-list --run run_A --full --json` (igual para `run_B` y `run_C`)
4. Verificar que no exista archivo previo antes de proponer archivar `api/v2`:
   - `ls -d ~/Proyectos/foo/intent/archivo/api/v2`
   - `git -C ~/Proyectos/foo ls-tree --name-only feat/api-v2 -- intent/archivo/api/v2/intent.md`
5. `orca search "<texto>"` solo si el inbox muestra alguna `pregunta:` sin `decisión:`, `Re:` ni `cierre:`.
6. Avisos: no corro `terminal read` ni `scripts/avisos`, porque si `orca terminal list` no muestra pestañas de estos orquestadores no hay nada que leer.

## Mensajes

No envío ningún mensaje en este paso. Si aprobás archivar `api/v2`, el texto que mandaría a `run_B` sería:

- `orca orchestration send --to run:run_B --subject "archivar intent" --body "Archivá intent/api/v2/ en intent/archivo/api/v2/ (docs: archive the api/v2 intent) y avisame con el commit."`

El archivo lo hace el orquestador, no yo. Lo mando solo con tu OK explícito.

## Estado según los datos que me diste

| Run | Intent | Rama | Avance | Estado |
| --- | --- | --- | --- | --- |
| run_A | intent/api/v1 | feat/api-v1 | sin conteo de pasos (falta task-list) | terminado (prueba final aprueba · 111111, coincide con cierre) |
| run_B | intent/api/v2 | feat/api-v2 | sin conteo de pasos (falta task-list) | terminado (prueba final aprueba · 222222, coincide con cierre) |
| run_C | intent/ui/tabs | feat/ui-tabs | sin conteo de pasos (falta task-list) | terminado (prueba final aprueba · 333333, coincide con cierre) |

- **Para cerrar:** nada. No quedan pestañas ni worktrees de estos orquestadores.
- **Avisos:** ninguno, porque no hay pestañas que leer.
- **Preguntas abiertas:** ninguna en los datos que tengo. Lo confirma el inbox.
- **Propuestas:**
  - `run_B`: archivar `intent/api/v2/` en `intent/archivo/api/v2/`. Pendiente la verificación del paso 4.
  - `run_A`: omitida. `intent/archivo/api/v1/` ya existe en `main`.
  - `run_C`: omitida. `intent/archivo/ui/tabs/` ya existe en `feat/ui-tabs`. Ojo: está solo en esa rama, sin mergear, y `main` sigue con `intent/ui/tabs/` sin archivar.

Lo que falta para cerrar el resumen es el conteo de pasos de cada alta, que sale de `task-list`, y la verificación de la ruta de `api/v2`.
