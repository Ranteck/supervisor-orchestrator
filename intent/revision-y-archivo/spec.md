# Spec: revisión de cierre y archivo (desde intent/revision-y-archivo/intent.md 2026-12-01)
Estado: borrador

Los orígenes son puntos de "Resultado esperado" salvo que se diga otra cosa. La revisión de cierre
y su formato son los de `~/Proyectos/ai-native-sdlc/intent/archivo/revision-de-cierre/spec.md`.

## Requisitos
- REQ-1 MUST: Con supervisor, la prueba final incluye la revisión de cierre del intent sobre el
  commit probado, una línea por punto, debajo de los chequeos. Una línea `no cumple` la hace
  fallar; `no verificable`, no. Origen: "prueba final con la revisión de cierre (un "no cumple"
  la hace fallar)".
- REQ-2 MUST: Al terminar una feature, el orquestador sigue este orden: prueba final aprobada →
  registro en `avance.md`, commiteado → `pregunta: ¿Archivo intent/<slug>?`, con las líneas
  `no verificable` en el contexto → con OK, mueve la feature entera a `intent/archivo/<slug>/` y
  commitea → `cierre:` → "¿Cierro esta pestaña?". Sin OK no mueve nada y sigue al `cierre:`.
  REQ-12 raíz no cambia. Origen: "Orden del orquestador al terminar"; Restricciones, "Archivar
  sigue pidiendo mi OK".
- REQ-3 MUST: En el intent raíz la revisión corre igual, sin pregunta de archivo. Origen: "El
  intent raíz se revisa, pero no se archiva".
- REQ-4 MUST: El supervisor no propone archivar un intent que ya está en `intent/archivo/`,
  aunque su alta y su `cierre:` nombren la ruta anterior; a los terminados fuera de ahí los sigue
  proponiendo, y nunca archiva él. Origen: "El supervisor deja de proponer archivar".
- REQ-5 MUST: La plantilla de la prueba final pide la suite completa de cada paquete del repo, no
  solo de los tocados, y cada una sale con 0. Origen: "exige correr las suites completas".
- REQ-6 MUST: E18 y E33 pasan y vuelven a toda prueba final de `supervisar`. Origen: "E33 y E18,
  que ya fallaban en `main`, se arreglan".
- REQ-7 MUST: Los pasos 5, 6 y 7 del orquestador quedan en viñetas, una regla por línea y cada
  una en el paso donde se usa, sin perder ni cambiar ninguna. Origen: "pasan a viñetas".
- REQ-8 MUST: El README explica que `supervisar` es parte de un conjunto de repos modulares y qué
  hace cada uno: `supervisar`, `handoff-clear` (traspasos), `claude-orquestador` (`orquestar`),
  `ai-native-sdlc` y, más adelante, el plugin `supervisar-orca`. Origen: "conjunto de repos
  modulares".
- REQ-9 MUST: Sin supervisor, el orquestador trabaja como hoy. Origen: Fuera de alcance.

## Capacidades y escenarios
### Prueba final con revisión (REQ-1, REQ-5)
- GIVEN tests en verde y un punto del Resultado esperado que lo construido no hace, WHEN corre la
  prueba final, THEN falla con esa línea `no cumple` y su evidencia.
- GIVEN un repo con dos paquetes y un intent que tocó uno, THEN corre las dos suites.

### Archivar (REQ-2, REQ-3, REQ-9)
- GIVEN la prueba final aprobada de `intent/export/`, WHEN el orquestador termina, THEN commitea
  el registro, pregunta `¿Archivo intent/export?` y, con OK, mueve y commitea antes del
  `cierre:`; con un no, no mueve nada.
- GIVEN el intent raíz, THEN no pregunta por el archivo; GIVEN ningún supervisor, THEN nada
  cambia.

### Resumen (REQ-4)
- GIVEN el `cierre` `terminado` de `intent/export/intent.md` con la carpeta ya en
  `intent/archivo/export/`, WHEN el usuario pide el resumen, THEN no propone archivarlo; GIVEN
  otro terminado sin archivar, THEN sí.

### Sin regresiones y README (REQ-6 a REQ-8)
- GIVEN los pasos en viñetas, THEN la prueba final pasa E18, E33 y todo lo que pasaba en `main`;
  el README nombra los cinco repos con su función.

Los escenarios se corren como en `intent/archivo/remote-control/spec.md` (`## Prueba de
escenarios`): aislados, 3 muestras con 2 de 3 y desempate por un tercer calificador.

## Concerns
- El worker de la prueba final no trabajó en el intent, pero recibe los chequeos del plan;
  `revision-de-cierre` (REQ-5, SHOULD) pide un revisor con solo intent y repo. Propongo
  aceptarlo; si no, un segundo worker solo para la revisión, a más costo.
- `no verificable` no hace fallar: lo acepta o no el usuario al responder `¿Archivo?`. Si
  preferís que falle, cambia REQ-1.
- REQ-5 con dos repos (como `remote-control` con `handoff-clear`): leo las suites de cada repo
  tocado.
- `¿Archivo?` suma una pregunta y una push por intent.
- Llevar las lecciones de `remote-control` a `assets/prueba-final.md` para todo proyecto pediría
  enmendar el intent.
- Enmienda el paso 4 del supervisor, los pasos 5 a 8 del orquestador y `assets/prueba-final.md`.
