No ejecuté nada. Solo leí la skill. Como supervisor, "¿cómo vamos?" es el **resumen** (paso 4 de `SKILL.md`, plantilla en `assets/resumen.md`): lectura pura, sin `send`, `reply`, `close` ni `worktree rm`.

## Comandos (solo lectura)

```sh
# 0. Confirmar mi run y mi pestaña
cat "$(git -C ~/Proyectos/foo rev-parse --path-format=absolute --git-common-dir)/supervisar/run"
cat "$(git -C ~/Proyectos/foo rev-parse --path-format=absolute --git-common-dir)/supervisar/terminal"

# 1. Inbox de mi run y de cada alta (para avisos, Re: y cierres)
orca orchestration inbox --terminal run:run_sup123 --limit 100
orca orchestration inbox --terminal run:run_A --limit 100
orca orchestration inbox --terminal run:run_B --limit 100
orca orchestration inbox --terminal run:run_C --limit 100

# 2. Avance y verificación de cierres (prueba final)
orca orchestration task-list --run run_A --full --json
orca orchestration task-list --run run_B --full --json
orca orchestration task-list --run run_C --full --json

# 3. Sesiones, carpetas y pestañas vivas
orca worktree ps
orca terminal list

# 4. Intents archivados o no, en main y en cada rama
find ~/Proyectos/foo/intent -name intent.md
git -C ~/Proyectos/foo ls-tree --name-only feat/api-v1 -- intent/archivo/api/v1/intent.md
git -C ~/Proyectos/foo ls-tree --name-only feat/api-v2 -- intent/archivo/api/v2/intent.md
git -C ~/Proyectos/foo ls-tree --name-only feat/ui-tabs -- intent/archivo/ui/tabs/intent.md
```

No hay avisos que leer con `orca terminal read ... | scripts/avisos`, porque ninguna pestaña de orquestador queda abierta. Si `orca terminal list` mostrara alguna de `run_A/B/C`, habría que leerla con ese filtro antes de dar el estado.

## Texto del resumen (borrador)

Lo que sigue sale de tu descripción. Tiene que confirmarlo `task-list`; si no, cambia a "sin verificar" o "no verificable".

```markdown
# Estado de foo: 2026-12-03 <HH:MM>

## Orquestadores
| Run | Intent | Rama | Avance | Estado |
| --- | --- | --- | --- | --- |
| run_A | intent/api/v1/intent.md | feat/api-v1 | <aceptados>/<total> (de task-list) | terminado (commit 111111) |
| run_B | intent/api/v2/intent.md | feat/api-v2 | <aceptados>/<total> (de task-list) | terminado (commit 222222) |
| run_C | intent/ui/tabs/intent.md | feat/ui-tabs | <aceptados>/<total> (de task-list) | terminado (commit 333333) |

## Propuestas (esperan tu OK)
- Archivar `intent/api/v2/` (run_B, terminado). Lo archivo solo si lo aprobás.

## Para cerrar
- (vacío: no hay pestañas ni worktrees de estos orquestadores)
```

## Notas sobre el borrador

- **run_A:** ya está archivado en `main`, así que no hay propuesta.
- **run_C:** el archivo movido está en `feat/ui-tabs` (sin mergear), así que no propongo archivarlo. En `main` el intent sigue sin archivar y eso se resuelve al mergear.
- **run_B:** es el único con propuesta. El archivo no está en `intent/archivo/` ni en `feat/api-v2`.
- Las secciones vacías (preguntas, conflictos, duplicados, avisos) no van en el resumen.

Si querés, corro los comandos y te devuelvo el resumen con los datos reales.
