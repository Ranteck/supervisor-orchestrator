# Estado de <proyecto>: <AAAA-MM-DD HH:MM>

## Orquestadores
| Run | Intent | Rama | Avance | Estado |
| --- | --- | --- | --- | --- |
| <run> | <ruta> | <rama> | <aceptados>/<total> · <n> bloqueados · prueba final: falla · sin plan · no verificable | vivo · posible traspaso · sin sesiones y sin cierre · terminado · sin verificar · no verificable · abandonado |

## Preguntas abiertas
- `<msg_id>` (<run>): <pregunta>

## Conflictos
- `<msg_id>` (<run>): en el supervisor "<a>", en la pestaña "<b>". ¿Cuál vale?

## Duplicados y bloqueos
- <runs> sobre <el mismo intent, o la misma rama>
- <run>: <qué lo bloquea>

## Avisos
- `<pestaña>` (<intent>): <aviso>
- `<pestaña>` (<intent>): no se pudo leer
- <run> (<intent>): avisos sin leer (posible traspaso)

## Para cerrar (un OK corre el lote, releyendo cada pestaña; una con aviso nuevo pide otro OK)
- pestaña `<handle>` de <run>, cerrado: `orca terminal close --terminal <handle> --tab`
- worktree `<nombre>` (<rama>), sin sesiones: `orca worktree rm --worktree <selector>`

## Propuestas (esperan tu OK)
- <acción concreta>

<!-- Las secciones vacías no se muestran. Cada posible traspaso figura en Estado de
Orquestadores y en Avisos, con el mismo run e intent. -->
