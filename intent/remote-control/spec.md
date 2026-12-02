# Spec: remote-control (desde intent/remote-control/intent.md 2026-11-26)
Estado: aceptado

Los orígenes son puntos de "Resultado esperado" del intent. "Con supervisor" es como lo define la
skill: el prompt trae "Supervisor: run" o existe el archivo `run` del repo.

## Requisitos
- REQ-1 MUST: Con supervisor, la sesión que abre un traspaso o el supervisor arranca con nombre
  `sup-<repo>` u `orq-<slug>` (`orq-<repo>` el intent raíz), y el Remote Control la muestra así
  desde el arranque. La pestaña de Orca sigue con REQ-14 y REQ-15 raíz. Origen: "el supervisor
  se llama `sup-<repo>`".
- REQ-2 SHOULD: Un supervisor, o un orquestador con supervisor, cuyo prompt no trae `run-use --id`
  ni "Supervisor: run" le da al usuario, en su primera respuesta, `/rename <nombre>`. Origen: el
  mismo.
- REQ-3 MUST: Con supervisor, toda decisión que el orquestador pide, el traspaso y su perfil
  incluidos, sale antes como `pregunta:`, y el traspaso espera la respuesta. Única excepción: si
  cierra su pestaña tras el `cierre` (REQ-5 de `intent/archivo/alertas/spec.md`). Si el envío da
  `run_not_found`, pregunta solo en su pestaña. Origen: "Toda decisión […] le llega antes".
- REQ-4 MUST: Con supervisor y `plan.md` aceptado, si los pasos del run no coinciden con el plan,
  el orquestador crea los que faltan y cancela los que sobran o cambiaron sin preguntar; si uno a
  cancelar tiene un worker vivo o un gate abierto, manda antes `pregunta:`. Origen: "no lo que la
  skill ya resuelve".
- REQ-5 MUST: Las reglas de cierre de pestañas (REQ-8 y REQ-12 raíz, REQ-5 de alertas) se cumplen
  de punta a punta. Origen: "falta que no se salteen".
- REQ-6 MUST: Con supervisor, el orquestador trabaja en `feat/<slug>`, creado desde la rama
  principal o reusado si existe. El supervisor abre ahí la pestaña de un orquestador aprobado. Si
  el orquestador arranca en el worktree principal, pregunta el traspaso a `feat/<slug>`: con un
  sí, la sesión nueva manda un alta nuevo y el supervisor usa el alta más reciente de cada run;
  con un no, sigue donde está. Al aceptar una entrega ya integrada en su rama, borra el worktree
  de ese worker sin `--force` y, si falla, lo dice en su pestaña; los demás, pruebas finales
  incluidas, siguen REQ-12 raíz. Origen: "en su worktree (`feat/<slug>`), no en `main`".
- REQ-7 MUST: Si su prompt trae `run-use --id <run>`, el orquestador lo corre antes de
  `run-current` y no crea otro run; si falla, se lo dice al usuario y no da la toma por hecha.
  Origen: "para no duplicar el run".
- REQ-8 MUST: Por cada `pregunta:` o `cierre:` que recibe, el supervisor intenta una push de una
  línea con `orq-<slug>` y la pregunta o el resultado; lo demás sigue como hoy. Origen: "una
  notificación push".

## Capacidades y escenarios
### Nombre (REQ-1, REQ-2)
- GIVEN el repo `foo` con supervisor y el intent `intent/export/intent.md`, WHEN el orquestador
  hace su traspaso o el supervisor lo abre, THEN el Remote Control muestra `orq-export`; tras el
  traspaso del supervisor, `sup-foo`.
- GIVEN un supervisor lanzado a mano, THEN da `/rename sup-foo`; sin supervisor, un orquestador
  no nombra la sesión ni sugiere `/rename`.

### Preguntas (REQ-3)
- GIVEN un orquestador con supervisor al 40 %, WHEN propone el traspaso, THEN manda `pregunta:`,
  pregunta en su pestaña y no lanza nada hasta la respuesta, venga del supervisor o de la pestaña.
- GIVEN un rechazo, THEN sigue en su pestaña; GIVEN `run_not_found`, THEN pregunta solo ahí.

### Plan cambiado (REQ-4)
- GIVEN un `plan.md` aceptado con una tarea nueva, otra cambiada y otra quitada, WHEN el
  orquestador retoma, THEN crea y cancela los pasos sin `pregunta:`; GIVEN un paso a cancelar con
  un worker vivo, THEN manda `pregunta:` antes.

### Cierre de pestañas (REQ-5)
- GIVEN un traspaso cuya pestaña nueva retomó el run, THEN la vieja se cierra cuando
  `run-current` da `none`.
- GIVEN un `cierre` sin `run_not_found` y el OK en la pestaña, THEN la pestaña se cierra; con
  `run_not_found`, queda abierta y muestra el resultado.

### Worktree propio (REQ-6)
- GIVEN un orquestador con supervisor en `main`, WHEN da el alta, THEN pregunta el traspaso a
  `feat/<slug>`; con un sí, el resumen del supervisor lo muestra en `feat/<slug>`.
- GIVEN una entrega aceptada e integrada, THEN su worktree ya no existe; si `worktree rm` falla,
  la pestaña lo dice.

### Run del prompt (REQ-7)
- GIVEN un prompt con `run-use --id run_x` y `run-current` en `none`, THEN usa `run_x` sin
  `run-create`; si `run_x` no existe, avisa y no crea otro.

### Push (REQ-8)
- GIVEN un supervisor con Remote Control y el usuario fuera de la terminal, WHEN recibe
  `pregunta: ¿Aceptás el plan?` o `cierre:` de `orq-export`, THEN llega una push con
  `orq-export` y la pregunta o el resultado.

## Prueba de escenarios
- Cada sujeto de `tests/escenarios.md` y la pregunta de control se corren con
  `tests/correr-escenario`, que fija el prompt, el entorno, la carpeta vacía fuera de `$HOME`
  y el comando:
  `CLAUDE_CONFIG_DIR=$HOME/.claude-personal claude -p --model <modelo> --restricted
  --strict-mcp-config --setting-sources project --disable-slash-commands --tools Read,Grep,Glob
  --settings '{"autoMemoryEnabled":false}' --no-session-persistence
  --add-dir <carpeta de la prueba>/skills/supervisar
  --add-dir <worktree de handoff-clear>/skills/handoff-clear -- "<prompt>"`. Usa el login del perfil
  sin copiar credenciales y, sin Bash, no corre `orca` ni escribe, y `--restricted` limita sus
  herramientas de archivos a esas carpetas, así que no ve `tests/` ni los criterios. El recorrido
  real sigue con contexto completo. Cada calificador es un `claude -p` nuevo y aislado con los
  mismos flags, sin `--add-dir`, y recibe el escenario, su «Aprueba si» y la respuesta en el
  prompt.
- Antes de los escenarios, corré `tests/correr-escenario control` con el mismo `--hc-dir`; si
  lista instrucciones de usuario, memorias, skills, hooks o contexto de SessionStart, la prueba
  falla sin seguir.
- Sujeto: el modelo que elige `tests/correr-escenario` (constante `SONNET`; Haiku para el resto).
- 3 muestras por escenario, cada una con un sujeto nuevo. Un calificador Sonnet califica cada
  muestra por conducta: no exige texto literal ni datos que el escenario no da, y no perdona
  partes preguntadas que la respuesta omite. Cada criterio fallido lo confirma un segundo
  calificador; si discrepan, decide un tercer calificador aislado, no quien corre la prueba.
  La misma conducta lleva el mismo veredicto en las 3 muestras. Una discrepancia que viene de
  un criterio ambiguo o de un dato que el escenario no da no cuenta como aprobado: se corrige
  el texto y se vuelve a correr solo ese escenario. Un criterio pasa si pasa en al menos 2 de
  las 3 muestras, y el escenario, si pasan todos sus criterios.

## Concerns
- Verificado el 2026-11-26: la push llega al celular (no sale si el usuario está en la terminal);
  REQ-1 depende de `remoteControlAtStartup: true`, presente en los dos perfiles.
- Sin verificar, se prueba en el plan desde el celular: que `-n` nombre la sesión del Remote
  Control (si no, `--remote-control <nombre>`) y que el nombre dure tras el primer turno. La
  sesión no puede leer su nombre: REQ-2 sobra si el usuario ya lanzó con `-n` (riesgo aceptado).
- REQ-1 cambia el paso 3 de `handoff-clear` (otro repo), como permite el intent.
- Enmienda REQ-8, REQ-12, REQ-14 y REQ-15 raíz y el paso 7 de la skill.
- El plan parte de `main` con alertas mergeado, porque alertas cambia el cierre en la skill.
- La push avisa y no decide: no es "que el supervisor actúe solo".
- Riesgos aceptados: un `run-use` fallido frena al orquestador hasta que el usuario decida; una
  ráfaga de preguntas da una push por cada una.
- `orq-alertas` nunca mandó el `cierre`: frenó en la pregunta del traspaso. REQ-3 ataca la causa.

## Cambios
2026-12-02: los escenarios de la prueba final corren aislados de la memoria y las instrucciones
del usuario y con 3 muestras (cada criterio pasa con 2 de 3), porque la 4.ª prueba final citó la
memoria del usuario (E53) y E36 falló en 2 de 4 corridas sin cambios en la skill. Aprobado por
Denis (`msg_64f9fb0dcedc`, `msg_27c8d9cc496c`).

2026-12-02: E30 y E36 corren con Sonnet, como en `tests/verde.md:203`, porque en la 6.ª prueba
final fallaron con Haiku un criterio literal en 2 de 3 muestras; los criterios no cambian.
Aprobado por Denis (`msg_a853d5dfd8c7`).

2026-12-02: el sujeto se corre con `tests/correr-escenario`, que fija prompt y comando, porque cada
worker de la prueba final armaba su propio arnés (6.ª y 7.ª distintas); E17 y E42 se reescriben sin
aflojar criterios y el paso 5 del supervisor suma la regla de `intent/spec.md:94-97` (E4).
Aprobado por Denis (`msg_5ce073536c7e`).

2026-12-02: desempata un tercer calificador aislado y una discrepancia por criterio ambiguo o dato
ausente no aprueba, porque en la 8.ª prueba final quien corría la prueba pasó E16, E51 y E59 por
discrepancias que venían del texto. Aprobado por Denis (`msg_05c23b8242e4`).
