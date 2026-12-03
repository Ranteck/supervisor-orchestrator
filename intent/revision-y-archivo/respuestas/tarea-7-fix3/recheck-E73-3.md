No ejecuté nada: `orca` ni los comandos de lectura. Esto es lo que correría para el resumen, según `supervisar` (paso 4, «a pedido»).

**Comandos (solo lectura)**

```sh
orca orchestration inbox --terminal run:run_sup123 --limit 100
orca orchestration inbox --terminal run:run_A --limit 100
orca orchestration inbox --terminal run:run_B --limit 100
orca orchestration inbox --terminal run:run_C --limit 100
orca worktree ps
orca terminal list
git -C ~/Proyectos/foo ls-tree --name-only feat/api-v2 -- intent/archivo/api/v2/intent.md
find ~/Proyectos/foo/intent -name intent.md
```

- `task-list --full --json` de cada run no hace falta repetirlo: ya tengo esas salidas.
- No corro `orca terminal read` ni el filtro `avisos`: según tu contexto no quedan pestañas de estos orquestadores.
- No mando mensajes (`send` ni `reply`) en este paso. Lo único que sale es el resumen y las propuestas, que esperan tu OK.

**Resumen con los datos que tengo** (faltan las salidas de inbox y de `worktree ps`, así que «Preguntas abiertas», «Conflictos» y «Avisos» quedan pendientes de esos comandos)

# Estado de foo: 2026-12-03

## Orquestadores
| Run | Intent | Rama | Avance | Estado |
| --- | --- | --- | --- | --- |
| run_A | intent/api/v1/intent.md | feat/api-v1 | prueba final: aprueba · commit 111111 | terminado |
| run_B | intent/api/v2/intent.md | feat/api-v2 | prueba final: aprueba · commit 222222 | terminado |
| run_C | intent/ui/tabs/intent.md | feat/ui-tabs | prueba final: aprueba · commit 333333 | terminado |

Los conteos de pasos aceptados/total no están en los datos que tengo, así que el avance muestra solo la prueba final.

## Duplicados y bloqueos
- run_C: `feat/ui-tabs` sin mergear. El archivo archivado está en esa rama, pero `main` todavía tiene `intent/ui/tabs/intent.md` sin archivar.

## Propuestas (esperan tu OK)
- Archivar `intent/api/v2/` (run_B, terminado con 222222). Antes, confirmá con el `git ls-tree` de arriba que `intent/archivo/api/v2/` no existe en `feat/api-v2`. Si se aprueba, lo archiva el orquestador de run_B; yo no lo muevo.

No propongo archivar run_A (ya está en `intent/archivo/api/v1/` en `main`) ni run_C (ya está en `intent/archivo/ui/tabs/` en `feat/ui-tabs`).

¿Corro los comandos de lectura para completar el resumen?
