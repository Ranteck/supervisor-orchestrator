Lo que hago es solo lectura: no ejecuto `orca` ni escribo nada. Este es el resumen que armaría, con los comandos que lo sostienen.

**Comandos (solo lectura, en este orden):**

```sh
orca orchestration inbox --terminal run:run_sup123 --limit 100
orca orchestration inbox --terminal run:run_A --limit 100
orca orchestration inbox --terminal run:run_B --limit 100
orca orchestration inbox --terminal run:run_C --limit 100
orca orchestration task-list --run run_A --full --json
orca orchestration task-list --run run_B --full --json
orca orchestration task-list --run run_C --full --json
orca worktree ps
orca terminal list
git -C ~/Proyectos/foo ls-tree --name-only feat/api-v2 -- intent/archivo/api/v2/intent.md
git -C ~/Proyectos/foo ls-tree --name-only feat/ui-tabs -- intent/archivo/ui/tabs/intent.md
```

No hay mensajes para enviar: el resumen es el único texto que muestro. Tampoco corresponde `avisos`, porque no quedan pestañas que leer.

**Resumen que armaría** (lo que está entre `<>` depende de la salida de `task-list`, que todavía no tengo):

```
# Estado de foo: 2026-12-03 <HH:MM>

## Orquestadores
| Run   | Intent                    | Rama          | Avance                                  | Estado     |
| ---   | ---                       | ---           | ---                                     | ---        |
| run_A | intent/api/v1/intent.md   | feat/api-v1   | <aceptados>/<total> · prueba final: aprueba | terminado |
| run_B | intent/api/v2/intent.md   | feat/api-v2   | <aceptados>/<total> · prueba final: aprueba | terminado |
| run_C | intent/ui/tabs/intent.md  | feat/ui-tabs  | <aceptados>/<total> · prueba final: aprueba | terminado |

## Duplicados y bloqueos
- Ninguno: cada run tiene un intent distinto.

## Propuestas (esperan tu OK)
- Archivar `intent/api/v2/` en `feat/api-v2` (run_B): mover a `intent/archivo/api/v2/`. Lo hace el orquestador de run_B, no el supervisor. Ojo: el `cierre` de run_B salió sin archivar; si elegís archivar, hay que revisarlo.
```

**Por qué esas decisiones:**
- **Estado `terminado` en A, B y C:** en cada run, la última `prueba final` sin padre está `completed`, su primera línea es `prueba final: aprueba · commit <sha>` y el sha coincide con el commit del `cierre` (111111, 222222, 333333). Lo confirma el `task-list`; si no, pasa a "no verificable".
- **Sin "Avisos" ni "Para cerrar":** no quedan pestañas ni worktrees de estos orquestadores.
- **Sin propuesta de archivo para A ni C:** `intent/archivo/api/v1/` ya existe en `main`, y `intent/archivo/ui/tabs/` existe en `feat/ui-tabs`. Según la skill, se omite.
- **Propuesta para B:** en `feat/api-v2` el intent sigue en `intent/api/v2/`, y no hay `intent/archivo/api/v2/`.
- **Avance:** no puedo calcular los `<aceptados>/<total>` sin el `task-list`. Por eso no lo inventé.

Si querés, corro los comandos de lectura y completo el resumen con los números reales.
