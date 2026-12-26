# Estado de <proyecto>: <AAAA-MM-DD HH:MM>

## Preguntas abiertas
1. `<msg_id>` (<orquestador>) · <pregunta> · <opciones>

## Conflictos
- `<msg_id>` (<orquestador>) · <pregunta> · supervisor: <a> · pestaña: <b>. ¿Cuál vale?

## Orquestadores
| Run | Intent | Rama | Avance | Estado |
| --- | --- | --- | --- | --- |
| <run> | <ruta> | <rama> | <aceptados>/<total> · <n> bloqueados · prueba final: falla · sin plan · no verificable | vivo · posible traspaso · sin sesiones y sin cierre · terminado · sin verificar · no verificable · abandonado |

## Sesiones
- `<run>` (<intent>) · pestaña <viva o ausente> · en `<carpeta>`: `<perfil> --resume <sesión> --effort <high|medium> --autocompact 500k`
- `<run>` (<intent>) · pestaña <viva o ausente> · en `<carpeta>`: `orca orchestration run-use --id <run>` · sin sesión

## Orquestadores suspendidos
- `<run>` (<intent>) · pestaña registrada ausente · en `<worktree>` · <perfil y sesión, o sin sesión> · <qué espera> · Te toca · `<msg_id>` · avisado <AAAA-MM-DD HH:MM> UTC

## Orquestadores caídos
- `<run>` (<intent>) · pestaña registrada ausente · en `<worktree>` · <perfil y sesión, o sin sesión> · <qué espera> · Te toca · `<msg_id>` · avisado <AAAA-MM-DD HH:MM> UTC
  - `<msg_id>` (<orquestador>) · <pregunta> · <opciones> · respuesta: <otro texto>

## Orquestadores dormidos
- `<run>` (<intent>) · pestaña `<handle>` dormida · en `<worktree>` · <perfil y sesión, o sin sesión> · <qué espera> · Te toca · `<msg_id>` · avisado <AAAA-MM-DD HH:MM> UTC

## En espera
- `<run>` (<intent>) · <qué espera, o «No avisó qué espera»> · Te toca · `<msg_id>`

## Sin arrancar
- `intent/<feature>/` · <aceptado, sin orquestador · borrador, sin aceptar · `Estado:` ausente o no reconocido · archivo ilegible · carpeta ilegible>

## Duplicados y bloqueos
- <runs> sobre <el mismo intent, o la misma rama>
- <run>: <qué lo bloquea>

## Avisos
- `<pestaña>` (<intent>): <aviso>
- `<pestaña>` (<intent>): no se pudo leer
- <run> (<intent>): avisos sin leer (posible traspaso)

## Para cerrar
- pestaña `<handle>` de <run>, cerrado: `orca terminal close --terminal <handle> --tab`
- worktree `<nombre>` (<rama>), sin sesiones: `orca worktree rm --worktree <selector>`

## Terminadas sin archivar
- `intent/<feature>/` · la archiva su orquestador

<!-- «Te toca», el `msg_id`, «respuesta» y «avisado» salen solo cuando corresponden. Las secciones vacías no se muestran. Cada posible traspaso figura en Estado de
Orquestadores y en Avisos, con el mismo run e intent. -->
