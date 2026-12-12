# Spec: supervisar (desde intent.md 2026-11-12)
Estado: aceptado

## Requisitos
- REQ-1 MUST: Un orquestador con supervisor se da de alta con un solo mensaje: intent, proyecto,
  rama y su dirección. Origen: Resultado esperado, "le van diciendo todo".
- REQ-2 MUST: Cada orquestador tiene una dirección propia que lo despierta al recibir un mensaje
  y que no cambia con sus traspasos. Origen: Resultado esperado, "Puedo responder desde el
  supervisor o directamente en la pestaña".
- REQ-3 MUST: Una pregunta que necesita decisión del usuario se hace en la pestaña y se manda al
  supervisor. Se responde en cualquiera de los dos: la respuesta llega al orquestador, y la dada
  en la pestaña llega al supervisor citando la pregunta. Al terminar, cierra su pestaña sin
  preguntar (cambiado 2026-12-12). Origen: Resultado esperado,
  "en los dos casos la decisión le llega al supervisor".
- REQ-4 MUST: Los orquestadores mandan solo alta, pregunta, decisión y cierre (terminó o
  abandonó); no reportan progreso. Origen: Restricciones, "alcanza con mensajes, checkpoints y
  resúmenes".
- REQ-5 MUST: A pedido, el supervisor resume: orquestadores vivos y su intent, preguntas
  abiertas, bloqueos y duplicados (mismo intent, o mismo proyecto y rama). Antes de dar una
  pregunta por abierta, verifica que no se haya respondido en la pestaña. Origen: Resultado
  esperado, "me da un resumen".
- REQ-6 MUST: Ante una idea nueva, el supervisor dice si va a un intent existente o a uno nuevo y
  propone el paso siguiente. Pide OK para lanzar o redirigir orquestadores. Si las reglas ya
  resuelven una `pregunta:` de un orquestador con instrucciones viejas, verifica que siga
  abierta y le responde por Orca sin push ni mostrársela al usuario. Origen: Resultado esperado,
  Cambios 2026-12-12.
- REQ-7 MUST: El supervisor no lleva estado propio: lo reconstruye de los mensajes, `intent/` y
  las sesiones vivas, y al hacer traspaso conserva su dirección. Origen: Resultado esperado,
  "conserva la dirección".
- REQ-8 MUST: Con supervisor, el orquestador avisa en su pestaña y hace el traspaso con el perfil
  del alta, sin pedir OK. Si arranca en la carpeta principal fuera de `feat/<slug>`, se muda
  a esa rama tras verificar el destino. Si la verificación falla, sigue en la principal. Si
  hace falta una decisión del usuario, manda una `pregunta:`.
  La pestaña nueva retoma el run y manda su `alta:`. La vieja se cierra cuando la nueva
  confirma que tomó el trabajo; si falla la toma, queda abierta y avisa. Origen: Resultado
  esperado, "la pestaña anterior no queda viva", Cambios 2026-12-12.
- REQ-9 MUST: Sin supervisor activo, el orquestador trabaja como hoy y no crea uno. Hay uno por
  proyecto: un repo con todos sus worktrees. Si encuentra más de uno vivo en el mismo proyecto, le
  pregunta al usuario. Origen: Resultado esperado, "no es el único canal"; Cambios 2026-11-13.
- REQ-10 MUST: Si el alta o quien pide el traspaso fija el perfil, `handoff-clear` lo usa tal cual.
  Si falta, usa el de la sesión actual (`claude-personal` si `CLAUDE_CONFIG_DIR` termina en
  `.claude-personal`, si no `claude`) y avisa cuál usa sin preguntar. Si falla la toma, deja la
  pestaña vieja abierta y avisa. Conserva los avisos charlados y, si hay supervisor, su dirección.
  Aplica los parámetros genéricos que recibe (nombre de sesión, carpeta y pestaña que sigue).
  Origen: Restricciones, "sin texto repetido entre skills", Cambios 2026-12-12.
- REQ-11 SHOULD: Desde el 30 %, el supervisor propone el traspaso y espera aprobación. Desde
  el 40 %, el orquestador con supervisor lo hace según REQ-8; sin supervisor sigue el flujo de
  `handoff-clear` con el perfil de REQ-10. Origen: Restricciones, "Hago handoff cerca del 30 % en el
  supervisor y del 40 % en un orquestador", Cambios 2026-12-12.
- REQ-12 MUST: Al aceptar la entrega ya integrada de un worker con worktree propio, el
  orquestador lo borra sin `--force` (si falla, avisa en su pestaña y sigue). Con la prueba final
  aprobada, archiva la feature si la revisión cumple o el usuario aceptó lo pendiente. Al
  terminar o abandonar, para los workers que siguen abiertos y borra sin forzar ni pedir OK los
  worktrees y ramas locales que creó y quedaron mergeados y limpios, incluidos los de pruebas
  finales.
  Si un worktree mergeado tiene cambios pendientes, manda una `pregunta:`. Después de la
  limpieza manda el `cierre:` y cierra su pestaña como última acción. Si el envío devuelve
  `run_not_found`, la deja abierta y muestra el resultado y el fallo. Origen: Resultado esperado,
  "la pestaña anterior no queda viva", Cambios 2026-12-12.
- REQ-13 MUST: El resumen del supervisor lista lo que sobra (pestañas de orquestadores cerrados
  que siguen abiertas y worktrees de intents terminados) y ejecuta "Para cerrar" sin esperar OK.
  Muestra como dato las features terminadas sin archivar; las archiva su orquestador.
  Comprueba que ninguna alta activa use la pestaña y relee sus avisos antes de cerrarla. Si hay
  un aviso nuevo o falla la lectura, la deja abierta, lo informa y sigue. Si la lectura vuelve
  a fallar, indica que se cierre a mano. Borra un worktree sin `--force` solo si su pestaña ya
  cerró y el worktree está sin sesiones, mergeado y limpio. Si falla el borrado, lo informa y
  sigue.
  Origen: Resultado esperado, Cambios 2026-12-12.
- REQ-14 SHOULD: Al arrancar, de cero o por traspaso, el supervisor nombra su pestaña de Orca
  `sup-<repo>`, para que el usuario filtre los supervisores por ese prefijo; además, la sesión
  arranca con nombre `sup-<repo>` para el Remote Control en los traspasos y, si arrancó a mano
  (sin `run-use --id`), incluye `/rename sup-<repo>` en su primera respuesta (enmendado
  2026-12-01 por remote-control, aprobado por Denis). Origen: Problema, "me
  termino volviendo loco saltando entre chat y chat" (agregado 2026-11-24, aprobado por Denis).
- REQ-15 SHOULD: Con supervisor, el orquestador nombra su pestaña de Orca `orq-<slug>` (la ruta
  del intent entre `intent/` y `/intent.md`, con `-` en vez de `/`; `orq-<repo>` para el intent
  raíz) después de que su alta salga sin `run_not_found`, o al retomar su run en un traspaso;
  además, la sesión abierta por el supervisor o por traspaso arranca con nombre `orq-<slug>` para
  el Remote Control y, si arrancó a mano (sin `run-use --id` ni "Supervisor: run"), incluye
  `/rename orq-<slug>` en su primera respuesta. Sin supervisor no la renombra ni sugiere
  `/rename` (enmendado 2026-12-01 por remote-control, aprobado por Denis). Origen: Problema, "Por cada intent o idea termino con 4 o 5 chats
  tipo orquestador" (agregado 2026-11-24, aprobado por Denis).
- REQ-16 SHOULD: Cada vez que el supervisor muestra una pregunta, cierra con la lista numerada de
  todas las abiertas (de la más vieja a la más nueva, con su `msg_id`, orquestador y opciones) y
  acepta respuestas juntas ("1a 2b"); antes de mandar cada una verifica que siga abierta.
  Origen: Resultado esperado, "centraliza las preguntas que necesitan una decisión mía"
  (agregado 2026-12-01, aprobado por Denis).

## Capacidades y escenarios
### Alta y traspaso (REQ-1, REQ-2, REQ-8)
- GIVEN un supervisor activo
- WHEN arranca un orquestador y, más tarde, cerca del 40 % de contexto, hace traspaso
- THEN el supervisor recibe un alta al arrancar y otro al retomar. El orquestador hace el
  traspaso con el perfil del alta sin pedir OK, la nueva toma la misma dirección y la vieja se cierra

### Pregunta respondida en la pestaña (REQ-3, REQ-5)
- GIVEN una pregunta mandada al supervisor
- WHEN el usuario la responde en la pestaña del orquestador
- THEN el supervisor recibe la decisión y no la muestra como abierta

### Idea nueva (REQ-6)
- GIVEN un intent abierto sobre el mismo tema
- WHEN el usuario le cuenta la idea al supervisor
- THEN el supervisor propone sumarla a ese intent y espera aprobación

### Supervisor sin contexto (REQ-7)
- GIVEN un supervisor haciendo traspaso
- WHEN un orquestador le escribe durante el cambio
- THEN el supervisor nuevo recibe el mensaje

### Umbral de contexto (REQ-11)
- GIVEN un supervisor al 31 % de contexto
- WHEN termina de atender un mensaje
- THEN propone el traspaso y no lo hace hasta que el usuario acepte

### Sin supervisor (REQ-9, REQ-10)
- GIVEN ningún supervisor activo
- WHEN un orquestador hace traspaso
- THEN todo es igual que hoy

### Cierre (REQ-12, REQ-13)
- GIVEN un orquestador que termina su intent con un worker abierto y un worktree mergeado y limpio
- WHEN manda el cierre
- THEN antes paró el worker y borró el worktree, y después cierra su pestaña sin pedir OK. Si
  queda una pestaña abierta, el supervisor la procesa en "Para cerrar" tras releer sus avisos

### Pestaña del supervisor (REQ-14)
- GIVEN el repo `foo`
- WHEN arranca un supervisor, de cero o por traspaso
- THEN su pestaña de Orca se llama `sup-foo`

### Pestaña del orquestador (REQ-15)
- GIVEN un supervisor activo y el intent `intent/export/intent.md`
- WHEN el orquestador manda su alta y sale sin `run_not_found`, o retoma su run en un traspaso
- THEN su pestaña de Orca se llama `orq-export`

### Preguntas abiertas (REQ-16)
- GIVEN una pregunta mostrada y sin responder
- WHEN llega otra pregunta
- THEN el supervisor muestra la nueva y cierra con las dos numeradas; "1a 2b" responde las dos

## Concerns
- Sin probar: que la pestaña nueva tome la dirección de un orquestador vivo sin forzar; se
  verifica en el plan.
- Probado el 2026-11-12: `ask` solo funciona en workers; las preguntas van como mensaje con
  respuesta.
- Cada mensaje cuesta un turno del supervisor, que es el que más rápido se llena: de ahí REQ-4,
  REQ-7 y REQ-8.
- Una decisión dada en la pestaña y no avisada: REQ-5 lo mitiga, no lo garantiza.
- Un orquestador que muere sin cierre se detecta cruzando altas con sesiones vivas.
- Abierto: cómo cargan la skill Codex y Antigravity.
- Sin verificar: cuánto guarda Orca los mensajes.

## Cambios
2026-12-12: REQ-3, REQ-6, REQ-8 y REQ-11 a REQ-13 aplican las reglas de `21c7e96` para resolver
preguntas viejas, traspasar y limpiar sin pedir OK en cada caso.
Denis: "Also, tell it when there is any tab to be closed, just close it."

2026-12-12: REQ-10 y REQ-11 usan el perfil de la sesión si no hay uno fijado. REQ-13 informa las
features terminadas sin archivar sin pedir OK. Denis: "Just do it by yourself. Don't ask me."
