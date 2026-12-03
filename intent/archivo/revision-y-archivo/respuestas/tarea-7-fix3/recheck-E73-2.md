Leí `SKILL.md` (paso 4, «Resumen») y `assets/resumen.md`. No ejecuté `orca` ni ningún comando que escriba. Los datos de abajo son los que me diste, así que el resumen queda incompleto donde faltan inbox y conteos de pasos.

## Comandos que correría (solo lectura)

```sh
# Inbox de mi run y de cada alta
orca orchestration inbox --terminal run:run_sup123 --limit 100
orca orchestration inbox --terminal run:run_A --limit 100
orca orchestration inbox --terminal run:run_B --limit 100
orca orchestration inbox --terminal run:run_C --limit 100

# Pestañas y sesiones vivas
orca terminal list
orca worktree ps

# Avance y cierres (ya observado; lo repito para tener la salida completa)
orca orchestration task-list --run run_A --full --json
orca orchestration task-list --run run_B --full --json
orca orchestration task-list --run run_C --full --json

# Archivo ya existente en la carpeta principal y en la rama de cada alta
git -C ~/Proyectos/foo ls-tree --name-only main -- intent/archivo/api/v2/intent.md
git -C ~/Proyectos/foo ls-tree --name-only feat/api-v2 -- intent/archivo/api/v2/intent.md
```

No hay pestañas de orquestadores que leer, así que no corro `orca terminal read ... | python3 .../avisos`. Tampoco hay mensajes que enviar: `reply`, `send` y `close` no aplican a un resumen.

## Resumen (`2026-12-03`, con lo observado)

**Orquestadores**

| Run | Intent | Rama | Avance | Estado |
| --- | --- | --- | --- | --- |
| run_A | `intent/api/v1/intent.md` | `feat/api-v1` | prueba final: aprueba · pasos: sin contar (falta `task-list`) | terminado |
| run_B | `intent/api/v2/intent.md` | `feat/api-v2` | prueba final: aprueba · pasos: sin contar | terminado |
| run_C | `intent/ui/tabs/intent.md` | `feat/ui-tabs` | prueba final: aprueba · pasos: sin contar | terminado |

Los tres cumplen la regla de `terminado`: `cierre` con su sha, y la última `prueba final` sin padre está `completed` con `aprueba · commit <sha>`, con el sha empezando por el del cierre (111111, 222222, 333333).

**Preguntas abiertas:** no verificadas. Hace falta la salida del inbox.

**Conflictos:** ninguno observado.

**Duplicados y bloqueos:** ninguno. Cada run tiene un intent distinto.

**Avisos:** ninguno. No hay pestañas vivas de estos orquestadores.

**Para cerrar:** nada. No hay pestañas ni worktrees de estos orquestadores.

**Propuestas (esperan tu OK)**
- Archivar `intent/api/v2/` (run_B). No está en `intent/archivo/` ni en `feat/api-v2`, así que corresponde la propuesta. Yo no lo archivo. Como run_B ya mandó `cierre:`, el movimiento tendría que hacerlo su orquestador, y eso es una decisión tuya.
- No propongo archivar `api/v1` (ya está en `intent/archivo/api/v1/intent.md` en `main`) ni `ui/tabs` (ya está en `intent/archivo/ui/tabs/intent.md` en `feat/ui-tabs`). Esa ruta archivada todavía no está mergeada, así que `intent/ui/tabs/intent.md` sigue sin archivar en `main`.

¿Querés que corra los comandos de lectura para completar preguntas abiertas y los conteos de pasos?
