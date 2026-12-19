# Intención: supervisar
Autor: Denis Hugo Perafan · Estado: aceptado · Fecha: 2026-11-12

## Problema
Por cada intent o idea termino con 4 o 5 chats tipo orquestador, en parte porque cada handoff
abre otra pestaña y la anterior queda viva. Cada uno tiene su contexto, sus tareas, sus preguntas
y sus decisiones pendientes, y "me termino volviendo loco" saltando entre chat y chat.

## Resultado esperado
Hay un observador (supervisor) y los orquestadores le van diciendo todo, para que pueda coordinar.
Tengo una sesión principal por proyecto desde la cual gestiono su trabajo:
- me da un resumen del estado general;
- centraliza las preguntas que necesitan una decisión mía;
- detecta tareas duplicadas, dependencias, conflictos y bloqueos;
- clasifica una idea nueva: corresponde a un intent existente o necesita uno nuevo;
- hace sin pedir aprobación lo que ya resuelven las reglas y pide mi OK para lanzar o
  redirigir orquestadores.

Puedo responder desde el supervisor o directamente en la pestaña del orquestador; en los dos casos
la decisión le llega al supervisor. El supervisor no es un cuello de botella ni el único canal.
Después de un handoff, la pestaña anterior no queda viva. El supervisor también se queda sin
contexto: cuando hace su propio traspaso, conserva la dirección a la que le escriben los
orquestadores y guarda resúmenes, no el historial completo.

## Usuarios y sistemas afectados
Yo, como único usuario. Orquestadores y supervisor en Claude Code, dentro de Orca; Codex y
Antigravity, solo como workers o concilio. Las skills
`handoff-clear` y `ai-native-sdlc`, que la nueva skill reutiliza.
También los manejo desde el Remote Control de Claude, fuera de la PC, donde solo veo el nombre de
cada sesión.

## Restricciones
- Primero lo que Orca ya trae (runs, mensajes, resumen de worktrees, búsqueda en sesiones, bots,
  plugins). Código propio (CLI, scripts, plugin) solo donde Orca no llega, y sin duplicar su
  estado: lo que Orca ya guarda se relee de ahí, no se copia. El vigía sin IA de
  `intent/supervisar-orca` puede despertar una pestaña por su cuenta: no actúa solo, solo revisa
  que estén haciendo las cosas.
- No se necesita compartir todo el historial: alcanza con mensajes, checkpoints y resúmenes, y
  recuperar más contexto cuando haga falta.
- El estado durable sigue en `intent/` de cada proyecto.
- Mínima y genérica, sin texto repetido entre skills; una skill por tarea.
- Preferentemente, el supervisor corre en un modelo de alta capacidad.
- Las sesiones usan ventana de 1M. Hago handoff cerca del 30 % en el supervisor y en un
  orquestador; no compacto, porque compactar hace que se olvide de las reglas. El que más rápido se llena es el supervisor; un orquestador
  con varios workers, no tanto.

## Fuera de alcance
- Cambiar la skill `orquestar`.
- Que el supervisor actúe por su cuenta fuera de lo que ya resuelven las reglas.
- Detectar conflictos de archivos entre worktrees distintos.

## Cambios
2026-11-12: se suma la frecuencia de handoff (30–50 % de contexto) y que el supervisor es el que
más rápido se llena, porque define cuánto cuesta cada mensaje que recibe. Aprobado por Denis.
2026-11-12: los umbrales pasan de 30–50 % a ~150k (supervisor) y ~250k (orquestador) porque las
ventanas son de 1M y cada turno del supervisor relee todo su contexto. Aprobado por Denis.
2026-11-12: los umbrales vuelven a mi rango (supervisor ~30 %, orquestador ~50 %); con ~15 % y
~25 % viviría cambiando de sesión. Aprobado por Denis.
2026-11-12: el orquestador pasa al 40 %, donde se reporta que empieza a notarse el deterioro con
ventanas de 1M (300k–400k), y se anota que compactar hace olvidar las reglas. Aprobado por Denis.
2026-11-12: orquestadores y supervisor son siempre Claude Code; Codex y Antigravity trabajan solo
como workers o concilio. Se cierra la pregunta de cómo cargarían la skill. Aprobado por Denis.
2026-11-13: un supervisor por proyecto en vez de uno global. Prefiero 3 supervisores antes que 9
chats de orquestadores, y no trabajo en más de 2 proyectos a la vez porque me quedo sin tokens. Se
cierra la pregunta abierta. Aprobado por Denis.
2026-11-26: se suma el Remote Control de Claude como canal, porque fuera de la PC no tengo Orca y no
distinguía supervisor de orquestador: la pestaña decía `sup-supervisar`, pero la sesión no.
Aprobado por Denis.
2026-11-26: se admite, solo para `intent/bot-supervisores`, un script vigía con timer y un bot de
Orca, porque las pestañas quedan abandonadas y los supervisores se pisan sin que nadie lo vea
("puede ser un bus de eventos o algo"). Despertar una pestaña no cuenta como "actuar solo":
"no actúa solo, lo único que revisa que estén haciendo las cosas". Aprobado por Denis.
2026-12-03: la excepción pasa de "script vigía con timer y bot de Orca" en
`intent/bot-supervisores` a "vigía sin IA dentro de un plugin de Orca" en
`intent/supervisar-orca`, como decidió ese intent el 2026-12-01 (sin bot, con el evento de
estado de Orca en vez de un timer). Aprobado por Denis.
2026-12-07: se levanta "Es una skill, no una CLI ni un bus de eventos propio", porque el conjunto
ya es "un entorno entero" y pasa al monorepo `project-supervisor`. Queda el criterio: primero lo
que Orca trae, código propio solo donde no llega y sin duplicar su estado (por eso se descartó una
SQLite propia a favor de un script que relee las fuentes de Orca). Aprobado por Denis.
2026-12-12: el supervisor resuelve las acciones que ya cubren las reglas y me trae las
decisiones pendientes, incluido lanzar o redirigir orquestadores.
Denis: "So it shouldn't reach the supervisor level, these things."
2026-12-19: el orquestador pasa del 40 % al 30 %, porque en la práctica el traspaso al 40 % nunca ocurría:
el resumen automático llegaba antes (`intent/menos-tokens/`). Aprobado por Denis (`msg_8517c72f8274`).
