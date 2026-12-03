# Intención: revisión de cierre y archivo en supervisar
Autor: Denis Hugo Perafan · Estado: borrador · Fecha: 2026-12-01

## Problema
Cuando un intent termina, nadie revisa que lo hecho cumpla lo que pide el intent antes de
cerrarlo, y archivar depende de que yo pida un resumen: el supervisor solo lo propone ahí, y su
skill dice "Nunca lo archives".

## Resultado esperado
- "Cuando el intent se termina, que se archive, que lo archive el mismo orquestador, pero que
  antes de archivarlo revise que esté todo finalizado, que lo hecho realmente condiga con lo que
  pide el intent". "Tiene que avisar que terminó, y ahí que pregunte si lo archiva o no y luego
  lo hace."
- Orden del orquestador al terminar: prueba final con la revisión de cierre (un "no cumple" la
  hace fallar) → registro en `avance.md` y commit → `pregunta:` "¿archivo?" → con OK, mueve el
  intent a `intent/archivo/` y commitea → `cierre:` → "¿Cierro esta pestaña?".
- El supervisor deja de proponer archivar los intents que ya están en `intent/archivo/`.
- El intent raíz se revisa, pero no se archiva.
- El README explica que es un conjunto de repos modulares: `supervisar`, `handoff-clear`
  (traspasos), `claude-orquestador` (`orquestar`), `ai-native-sdlc` y, más adelante, el plugin
  `supervisar-orca`.
- E33 y E18, que ya fallaban en `main`, se arreglan aparte de `remote-control`.
- La prueba final (`assets/prueba-final.md`) exige correr las suites completas de todos los
  paquetes del repo, no solo los tocados (idea de `trading-engine_v3`, aprobada el 2026-12-02:
  `trazabilidad-senales` rompió 10 tests de `order-executor` y ninguna prueba final corrió esa
  suite; detalle en `~/.claude-personal/projects/-home-denis-Proyectos-trading-engine-v3/tests-rojo-senales/pendientes-cierre.md`).
- Los pasos 5, 6 y 7 del orquestador pasan a viñetas, una regla por línea, con cada regla donde
  se usa (consulta a Fable del 2026-12-02: los pasos-párrafo hacen que se pierdan reglas).

## Usuarios y sistemas afectados
Yo; los orquestadores y supervisores con `supervisar`; `assets/prueba-final.md`.

## Restricciones
- Después del merge de `remote-control`, que toca las mismas secciones.
- El nombre y formato de la revisión de cierre salen del spec de
  `~/Proyectos/ai-native-sdlc/intent/revision-de-cierre/` cuando esté aceptado.
- Archivar sigue pidiendo mi OK.

## Fuera de alcance
- Sin supervisor, el orquestador trabaja como hoy (REQ-9).

## Preguntas abiertas

## Cambios
