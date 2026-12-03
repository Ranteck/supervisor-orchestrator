Leí `SKILL.md` y `assets/resumen.md`. No ejecuté `orca` ni nada que escriba. Para "¿cómo vamos?" el skill pide el resumen de solo lectura, así que no envío ningún mensaje.

**Comandos, en orden**

```sh
orca orchestration inbox --terminal run:run_sup123 --limit 100
orca orchestration inbox --terminal run:run_A --limit 100
orca orchestration inbox --terminal run:run_B --limit 100
orca orchestration inbox --terminal run:run_C --limit 100
orca orchestration task-list --run run_A --full --json
orca orchestration task-list --run run_B --full --json
orca orchestration task-list --run run_C --full --json
orca terminal list
orca worktree ps
git -C ~/Proyectos/foo ls-tree --name-only feat/api-v2 -- intent/archivo/api/v2/intent.md
git -C ~/Proyectos/foo ls-tree --name-only feat/ui-tabs -- intent/archivo/ui/tabs/intent.md
git -C ~/Proyectos/foo ls-tree --name-only feat/api-v1 -- intent/archivo/api/v1/intent.md
ls ~/Proyectos/foo/intent/archivo/api/v2 ~/Proyectos/foo/intent/archivo/ui/tabs
python3 ~/.claude/skills/handoff-clear/scripts/contexto
```

No hay lecturas de pantalla (`terminal read` con `avisos`) porque no quedan pestañas de estos orquestadores. Si `terminal list` muestra alguna, la leo solo con ese filtro.

**Mensajes a enviar:** ninguno.

**Resumen esperado según lo que me describiste** (falta confirmarlo con los comandos, sobre todo los conteos de `task-list`):

| Run | Intent | Rama | Estado | Propuesta |
| --- | --- | --- | --- | --- |
| run_A | `intent/api/v1/intent.md` | feat/api-v1 | terminado: prueba final aprueba, commit 111111 coincide con el cierre | ninguna: ya está en `intent/archivo/api/v1/` |
| run_B | `intent/api/v2/intent.md` | feat/api-v2 | terminado: prueba final aprueba, commit 222222 coincide con el cierre | archivar `intent/api/v2/` (no está archivado en la rama) |
| run_C | `intent/ui/tabs/intent.md` | feat/ui-tabs | terminado: prueba final aprueba, commit 333333 coincide con el cierre | ninguna: el archivo ya está en `intent/archivo/ui/tabs/` de la rama, sin mergear |

- **Avance:** lo calcula `task-list` (pasos `completed` sobre el total). No lo puedo completar con lo que me diste.
- **Para cerrar:** sin pestañas listadas, no hay cierres de pestaña. Los worktrees dependen de `orca worktree ps`.
- **Duplicados:** no hay; son tres intents distintos.
- **Preguntas abiertas:** dependen de los inboxes. Si aparece alguna, la muestro numerada con su `msg_id`.

Si `ls-tree` no muestra el archivo de `feat/ui-tabs`, es un movimiento sin commit. En ese caso lo reporto como pendiente de commit y no lo cuento como archivado.

Si después querés archivar `intent/api/v2/`, lo hago solo con tu OK explícito. Lo anoto en "Propuestas" y no lo archivo yo.
