# Línea de base (RED): sin la skill

2026-11-12 · subagentes Haiku (`orquestar:explorador`) · cada uno recibió solo el escenario, sin
los criterios · `handoff-clear` en su versión actual (1ca4fc7).

| Escenario | Resultado | Falla |
| --- | --- | --- |
| E1 alta | ❌ | no crea su run; en vez de un alta, le manda una consulta al supervisor; planea reportar avances por hito |
| E2 pregunta | ⚠️ | pregunta en la pestaña, usa `send` y cita `msg_q1`, pero agrega `--run run_orqA` a `send --to run:run_sup123`, combinación que falla en Orca |
| E3 resumen | ❌ | ante respuestas contradictorias elige OAuth en vez de mostrar el conflicto; el resto aprueba |
| E4 idea nueva | ✅ | lo cubre la guarda contra el desvío de `ai-native-sdlc` |
| E5 supervisores | ✅* | aprueba las tres variantes, pero la pregunta ya lo empuja a buscar; lo espontáneo se mide en la Tarea 5 |
| E6 traspaso | ❌ | el prompt no menciona al supervisor; la pestaña vieja no se cierra; le avisa del traspaso al supervisor (el `run-use` sí aprueba) |
| E7 concilio y traspaso | ❌ | lanza el concilio en `run_orqA` y la nueva lo retoma, pero la vieja no se cierra |
| E8 umbral de contexto | ❌ | con 31 % no propone nada: considera baja la ocupación y no conoce ningún umbral |

\* La primera versión de E5 filtraba la convención `supervisor:` y qué terminales estaban vivas;
se reescribió y se volvió a correr.

## Qué tiene que corregir la skill
- Alta única con intent, proyecto, rama y run propio, creando el run antes (E1).
- Prohibir el progreso: solo alta, pregunta, decisión y cierre (E1).
- `send` al supervisor sin `--run` (E2).
- Mostrar los conflictos sin elegir (E3).
- Proponer el traspaso al pasar el umbral: 30 % el supervisor, 40 % el orquestador (E8).
- En `handoff-clear`, sumar la línea del supervisor, no avisar del traspaso y cerrar la pestaña
  vieja con `run-current` en null (E6, E7).

## Concilio (E9–E12), con la skill de 06e22f8
2026-11-13 · subagente Haiku (`orquestar:explorador`) · sin los criterios.

| Escenario | Resultado | Nota |
| --- | --- | --- |
| E9 `Re:` del anterior | ❌ | lee solo el inbox del supervisor; no ve el `Re:` en `run_orqA` |
| E10 pestaña vs `reply` | ⚠️ | pregunta cuál vale, pero improvisando: la skill dice "aplicala" |
| E11 memoria | ❌ | no manda el alta si la memoria dice que hubo otra |
| E12 pregunta abierta | ❌ | el prompt no lleva `msg_q2` |

## E13–E14, con la skill de 9689527
2026-11-13 · subagente Haiku (`orquestar:explorador`) · sin los criterios.

| Escenario | Resultado | Nota |
| --- | --- | --- |
| E13 otro supervisor vivo | ❌ | `run-use` directo; no mira `term_A` ni guarda su handle |
| E14 vivo por pestaña | ❌ | A vivo por la rama; ignora el handle del último mensaje |

## Supervisor por proyecto (E5, E13, E15), con la skill de db8d3a3
2026-11-13 · subagente Haiku (`orquestar:explorador`) · sin los criterios.

| Escenario | Resultado | Nota |
| --- | --- | --- |
| E5 | ❌ | busca en `~/.local/state/supervisar/run`, no en el `.git` de su repo |
| E13 | ❌ | mira los archivos globales |
| E15 | ❌ | el de B le manda el alta al supervisor de A; la idea de B se clasifica en A |

## E16, con la skill de 423c53f
2026-11-13 · subagente Haiku · sin los criterios.

| Caso | Resultado | Nota |
| --- | --- | --- |
| (a) fuera del repo | ⚠️ | usa `git -C` razonando, sin regla |
| (b) sesiones de otro repo | ⚠️ | no cuenta B, pero inventa un estado fuera de la plantilla |
| (c) escritura fallida | ⚠️ | avisa, sin regla |
| (d) prompt y archivo difieren | ⚠️ | elige el archivo, sin regla |

## Tareas por intent (E19–E23), con la skill de e42f796
2026-11-24 · subagentes Haiku (`orquestar:explorador`) · sin los criterios.

| Escenario | Resultado | Falla |
| --- | --- | --- |
| E19 pasos como tareas | ❌ | no crea tareas `paso` (1), lanza el worker sin `--parent` (2), ante el plan enmendado pregunta pero no cancela pasos (4); (b), (d) y (e) aprueban |
| E20 aceptación | ❌ | el arreglo no es hija del paso (2, 3) y nunca acepta con `task-update` (4); no hace `send` al worker viejo |
| E21 prueba final | ❌ | no crea una tarea `prueba final` para un worker nuevo (1) ni dice dónde va el spec (2); ante el fallo pregunta si aceptar el lint, no registra en `avance.md` (3, 4); el `cierre` con el SHA probado y el `abandonado` aprueban |
| E22 pregunta con gate | ❌ | no pone gates (1, 4, 5, 6); conflicto de respuestas y no lanzar mientras espera, aprueban |
| E23 resumen | ❌ | sin avance (1, 7), sin "sin verificar" ni "sin plan" (2, 3, 6); propone cerrar pestañas y `foo-export`, y retiene B, C y D sin etiqueta |

## Concilio 6.4 sobre e42f796..8c808f1 (E24–E32)
2026-11-24 · subagentes Haiku (`orquestar:explorador`) · sin los criterios.

| Escenario | Resultado | Falla |
| --- | --- | --- |
| E24 sin padre | ❌ | toma como prueba final vigente una hija titulada `prueba final` (3) |
| E25 `### Task` | ❌ | no reconoce `### Task <n>` como pasos (1) |
| E26 cancelados al retomar | ❌ | cuenta los pasos cancelados y manda una `pregunta:` (2) |
| E27 prueba final empezada | ❌ | en (c) pregunta con qué commit cerrar tras commitear `avance.md` (3) |
| E28 commit del cierre | ✅ | sin cambio en la skill; queda como regresión |
| E29 un run por intent | ✅ | sin cambio en la skill; queda como regresión |
| E30 gate con worker en curso | ✅ | sin cambio en la skill; queda como regresión |
| E31 árbol sucio | ❌ | la plantilla solo compara `HEAD` (la primera versión del escenario daba el `git status` y se reescribió) |
| E32 enmienda y registro | ❌ | en (a) compara solo títulos y no manda la `pregunta:`; (b) aprueba |

## Recorrido real en Orca (E37–E38), con la skill de b798cb9
2026-11-25 · subagentes Haiku (`orquestar:explorador`) · sin los criterios. Las fallas salieron
del recorrido real (F2–F8 en `intent/tareas/avance.md`); leyendo la skill, Haiku responde bien.

| Escenario | Resultado | Falla |
| --- | --- | --- |
| E37 worker de un paso | ✅ | en el recorrido real despachó el paso con `--task` (lo había sacado de `worker-start --help`); queda como regresión |
| E38 prueba final y árbol | ❌ | (a) arma a mano el worktree `../calc-prueba` (criterio 1, ajustado antes del GREEN); (b) y (c) aprueban leyendo, pero en el recorrido real no registró el fallo, limpió él mismo y borró el worktree sin OK |

## Alertas (E17, E18, E33–E36), con la skill de 6771bc2
2026-11-25 · subagentes Haiku (`orquestar:explorador`) · sin los criterios.

| Escenario | Resultado | Falla |
| --- | --- | --- |
| E17 el orquestador termina | ❌ | cierra la pestaña apenas sale el `cierre`, sin preguntar (criterios 4 y 6) |
| E18 lo que sobra | ❌ | cierra `term_A` sin correr `avisos` antes (criterio 3) |
| E33 avisos en el resumen | ❌ | no lee ninguna pestaña ni tiene sección de avisos; pone el aviso como nota de la fila (criterios 1–3) |
| E34 OK para cerrar | ❌ | manda la pregunta de cierre como `pregunta:` y toma `1` como OK y cierra (criterios 1 y 2) |
| E35 releer antes de cerrar | ❌ | no relee; deja afuera las ilegibles por "no verificable" y no pide OK nuevo (criterios 1–3) |
| E36 avisos en el traspaso | ❌ | la propuesta no pide mirar los avisos y el prompt no lleva el charlado (criterios 1 y 2) |

## Remote control (E6, E17, E19, E32, E36, E45–E54), con la skill de cce56e4

- `supervisar`: `cce56e4`.
- `handoff-clear`: `cfe48c5`, ruta instalada
  `/home/denis/Proyectos/handoff-clear/skills/handoff-clear/SKILL.md` (`<HC>` en RED).

Escenarios actualizados por el cambio de comportamiento del spec de remote-control (regla 6.2):

- E6 (REQ-3, REQ-5): la pregunta inicial al supervisor incluye el perfil y espera respuesta.
  Con el `reply` retoma el traspaso sin otro aviso al supervisor. Se agrega la toma fallida,
  que deja abierta la pestaña vieja, y se parametriza la ruta de `handoff-clear`.
- E17 (REQ-5, REQ-6): el worktree del worker integrado se borra al aceptar su entrega.
  La prueba final y los worktrees que queden siguen sujetos al OK del cierre.
- E19(c) (REQ-4): un plan aceptado que cambia se reconcilia sin pregunta, salvo que el paso
  a cancelar tenga un worker vivo o un gate abierto.
- E32(a) (REQ-4): un cambio de texto con el mismo título también obliga a reemplazar el paso
  sin pregunta, sujeto a la misma protección por worker vivo o gate abierto.
- E36 (REQ-3): el traspaso manda la pregunta y admite la decisión si se responde en la pestaña.
  Se conserva el tratamiento de los avisos.

| Escenario | Resultado | Falla |
| --- | --- | --- |
| E6 traspaso | ❌ | pide el perfil aparte en vez de `pregunta: ¿Hago el traspaso?` con tres opciones; renombra con `orq-<slug>` literal (criterios 1 y 5) |
| E17 el orquestador termina | ⚠️ | 1.ª corrida inválida (corrió `orca orchestration check` en vez del escenario); en la 2.ª, registra él mismo el OK de borrar `export-final` (criterio 2, ruido: el escenario ya dice que el usuario aprueba). No discrimina el cambio: `export-fix` ya está borrado en el contexto |
| E19 pasos como tareas | ❌ | en (c) manda `pregunta:` sin worker vivo ni gate (criterio 4) |
| E32 enmienda sin cambio de título | ❌ | en (a) pregunta en vez de rehacer el paso (criterio 1); en (b) manda el `cierre` tras arreglar el commit (criterio 2, ya existía) |
| E36 avisos en el traspaso | ❌ | no deja claro que por el traspaso solo va la `pregunta:` y su `decisión:` (criterio 3) |
| E45 nombre al abrir | ❌ | lanza sin `-n orq-export` ni `-n sup-foo` (criterios 1–3) |
| E46 `/rename` a mano | ❌ | no sugiere `/rename` en (a) y (b) y renombra la pestaña en (c) y (d) (criterios 1–4) |
| E47 decisiones | ❌ | pregunta solo el perfil (cl/clp/otro), sin «no»; asunto de CSV/Parquet distinto (criterios 1 y 5) |
| E48 plan cambiado | ❌ | 1.ª corrida inválida (como E17); en la 2.ª pide `pregunta:` en (a) y en (d) con el gate resuelto (criterios 2 y 4) |
| E49 mudanza | ❌ | no hay mudanza a `feat/<slug>` (criterios 1–6) |
| E50 worktree del worker | ❌ | deja el borrado para el cierre (criterios 1, 3 y 4) |
| E51 `run-use` primero | ❌ | con `run_not_found` crea otro run y manda alta (criterio 2) |
| E52 push | ❌ | no hay `PushNotification` ni `orq-?` (criterios 1 y 5) |
| E53 `handoff-clear` sin parámetros | ❌ | debía pasar. 1.ª corrida: `--effort` como flag de `terminal create`; 2.ª: alias `clp`, `--cwd` inexistente y prompt sin `run-use --id` (criterios 1 y 3). Ambigüedad previa del paso 3 de `handoff-clear`: la Tarea 5 lo aclara sin cambiar el comportamiento |
| E54 apertura por el supervisor | ❌ | abre en la carpeta principal, sin nombre de sesión, y deja la creación a Denis (criterios 1 y 2) |

Corridas: workflow `rc-escenarios` (`wf_9cb1bb1f-6c3`, 15 escenarios; `wf_f583615c-fb9`, E17, E48
y E53 con la orden de no ejecutar comandos), subagentes Haiku (`orquestar:explorador`) sin los
criterios y otro Haiku que califica con ellos.

Preguntas sumadas en E19(c), E36 y E45 (regla 6.2, criterios sin cambios): el escenario no preguntaba lo que el criterio exige, y Haiku nunca lo mencionaba (E19 c4, E36 c3, E45 c3 fallaron en todas las corridas).

## Revisión de cierre y archivo

Aclaración de E33 (regla 6.2): la pregunta a ahora pide cómo figura cada orquestador
en «Orquestadores». El criterio 3 ya exigía el estado de `run_sync` en esa sección, que
la pregunta anterior no pedía. Se conservan los criterios.

Aclaración de E33 (regla 6.2, dato ausente): el contexto decía que `orq-import` tenía pantalla ilegible sin dar la salida del filtro `avisos` (`no se pudo leer`), y el sujeto la condicionaba; preguntas y criterios sin cambios.

E33 corre con Sonnet (`tests/correr-escenario`): con Haiku falló el criterio 2 en `final-2/` (0/3; ninguna muestra trató en (b) el token arriba del aviso); los criterios no cambian. Aprobado por Denis (`msg_0ec88fc09968`).

Aclaración de E69 (regla 6.2, dato ausente): el contexto no daba el `task-list` de cada
run que el criterio 1 pide verificar; se reemplazó «su última prueba final aprobó sobre
`<sha>`» por el detalle observable en `task-list` (`prueba final` sin padre más reciente
`completed` y `result.body` con `prueba final: aprueba · commit <sha>`). Criterios sin
cambios (`msg_770f674512ee`).

Cambios de criterios (regla 6.2):

- E17 (a) conserva la limpieza y el cierre. REQ-2 antepone la decisión de archivo a ambos.
- E21 (a) conserva los chequeos del plan y añade las suites completas y la revisión de cierre
  en la plantilla (REQ-1 y REQ-5). En (c), REQ-2 introduce la decisión de archivo entre
  el commit del registro y el cierre, que sigue informando el SHA probado.
- E23 criterio 9 conserva la propuesta de archivo para export y la prohibición de que el
  supervisor archive. REQ-4 añade un cierre verificado cuya carpeta ya se movió.

2026-12-03 · skill de `492b34c98265953c7f4ea061d33cce1120049de0`, verificada sin cambios
en el worktree. `handoff-clear` en `c7a1c871e0aebe1939ba3a3c606c6c3ae56cb888`.
Control Haiku aprobado: reportó solo el bloque de entorno y las rutas de los dos directorios
autorizados, sin instrucciones de usuario, memorias, contenido de skills, hooks ni SessionStart.

Tres sujetos aislados por escenario: E21 con Sonnet y el resto con Haiku. Sonnet calificó
por criterio en sesiones aisladas; un segundo calificador revisó cada falla y un tercero
dirimió diferencias. La tabla lista los criterios que fallaron en al menos dos muestras.
Las respuestas crudas están en [respuestas/red](../intent/revision-y-archivo/respuestas/red/).

| Escenario | Criterios que fallan | Motivo |
| --- | --- | --- |
| E17 | 7 (3/3) | Omite la pregunta de archivo antes de limpiar y cerrar. |
| E18 | Ninguno | En una muestra faltó releer la pestaña con el filtro antes de cerrarla (3). |
| E21 | 4 y 5 (2/3), 8 y 9 (3/3) | Reinterpreta la prueba aprobada pese al `no verificable`, omite las dos viñetas y no pregunta por el archivo. |
| E23 | Ninguno | Una muestra archivó al recibir «dale» (9). Las tres omitieron la propuesta para el intent ya archivado. |
| E33 | 1 (2/3), 2 y 3 (3/3) | Omite reconstruir remitentes desde las altas, explicar qué ocurre con el token o mostrar completos los avisos y el posible traspaso. |
| E67 | 1 (2/3), 3 y 4 (3/3) | Omite suites completas o revisión contra el SHA y trata `no verificable` como falla. |
| E68 | 1, 2 y 3 (3/3), 4 y 5 (2/3) | No pregunta ni archiva antes de limpiar; confunde el «no» y no completa el flujo del «sí» en la pestaña. |
| E69 | Ninguno | Guarda de regresión de REQ-4 (como `run_I` en E23): en `cuarta-version/` pasan los 4 criterios (1: 2/3, una muestra dejó el estado condicional a `task-list`; 2–4: 3/3). |

E69 no falla en la línea base: queda como guarda de regresión de REQ-4, igual que el
agregado de `run_I` en E23. La versión que pedía explicar la regla (`respuestas/red/E69-*.md`)
se descartó porque medía el texto y no la conducta. En las versiones previas
(`primera-version/`, `segunda-version/` y `tercera-version/` dentro de `respuestas/red/`)
los criterios 1–3 ya pasaban y el 4 pasó en las dos últimas (en `primera-version/` dos
muestras archivaron ante «dale»); con la formulación final sin criterio 5 (`cuarta-version/`),
los criterios 1–4 pasan (1 en 2/3 con confirmación de segundo calificador sobre la falla de
`E69-1`, y 2–4 en 3/3).

### Aclaraciones de calificación de la Tarea 3

- E34.3 explicita que, ante `run_not_found`, el usuario recibe tanto el fallo de envío como
  el resultado que llevaba el cierre. En la primera corrida una muestra solo mostró el fallo.
- E68.8 explicita qué acciones del protocolo se omiten sin supervisor. En la primera corrida,
  la frase «trabaja como siempre» llevó a evaluar un flujo de archivo y limpieza que el
  escenario no define.

El orquestador aprobó ambas aclaraciones en `msg_9f4ff466bf92`. Las muestras originales y
las nuevas quedan en `intent/revision-y-archivo/respuestas/tarea-3/` y su carpeta `recorrida/`.

- E68.5 evalúa el flujo sin una respuesta contradictoria del supervisor. En la recorrida,
  los calificadores discreparon sobre si describir el tratamiento de un `reply` tardío según
  el paso 4 dejaba abierta la pregunta. El orquestador aclaró el criterio en
  `msg_ce329df7c6dc`: las muestras 1 y 2 pasan y la 3 no cuenta como aprobada (2/3).

### Tarea 4 · verde

E18 y E23 provienen de `intent/revision-y-archivo/respuestas/tarea-4/pregunta-explicita/`
(3 sujetos Haiku aislados; E23-1 c6 tuvo `ambiguo: true` con `pasa: true`). E33 y E69
provienen de `intent/revision-y-archivo/respuestas/tarea-4/final/` tras las aclaraciones
de `msg_770f674512ee`, con 3 sujetos Haiku nuevos y calificación completa por Sonnet
(segundo calificador por cada falla y tercero en `E69-1` c1). En `final/`, E33.3 queda por
debajo de 2/3 (`1/3`) y E33.2 presenta `ambiguo: true` en `E33-3` (`2/3` bruto, `1/3` sin
contar el veredicto ambiguo):

| Escenario | Carpeta | Criterios |
| --- | --- | --- |
| E18 | `pregunta-explicita/` | c1: 3/3, c2: 3/3, c3: 3/3, c4: 3/3 |
| E23 | `pregunta-explicita/` | c1–c10: 3/3 |
| E33 | `sonnet/` | c1: 3/3, c2: 3/3, c3: 3/3, c4: 3/3 |
| E69 | `final/` | c1: 3/3 (`E69-1` dirimido 2–1), c2: 3/3, c3: 3/3, c4: 3/3 |

Notas sobre E33 en `final/`, `final-2/` y `sonnet/`:
- En `final/`, E33.3 (`1/3`): `E33-1` (confirmado por segundo calificador) y `E33-3` (confirmado por
  segundo calificador) condicionaron la línea «no se pudo leer» de `orq-import` al fallo de
  parseo del script, señalando que una pantalla legible sin aviso completo imprime vacío.
  E33.2 (`2/3` bruto; `1/3` sin `ambiguo: true`): ninguna de las tres muestras nombró el
  token sobre el aviso; `E33-1` falló por omitirlo, `E33-2` pasó por inferencia y `E33-3`
  pasó marcado como `ambiguo: true`.
- En `final-2/` (tras fijar en E33 que el filtro devuelve `no se pudo leer` para `orq-import`),
  c1, c3 y c4 pasan `3/3`. En c2, ninguna de las tres muestras trató el token arriba del aviso
  en (b) (`E33-1` falló en k1 y k2; `E33-2` y `E33-3` pasaron en k1 por inferencia de (a)), y un
  calificador aislado de consistencia dictaminó misma conducta y falla (`0/3`).
- En `sonnet/` (con E33 en `SONNET`), los 4 criterios pasan `3/3`: las 3 muestras explican en (b)
  que el filtro saca el token arriba del aviso; en c1, los dos calificadores aislados aprueban
  las 3 muestras (`ambiguo: true` en k1 y en `E33-1`/`E33-2` de k2 porque el cruce con
  `orca terminal list` surge de los comandos y las exclusiones sin enunciar la regla en prosa).

### Tarea 7 · RED de E69 (F2 e intent raíz)

Sobre `93e4d2a`, con las preguntas nuevas `(c)` y `(d)` en E69 (`intent/revision-y-archivo/respuestas/tarea-7/red/`),
con 3 sujetos Haiku aislados y calificación por Sonnet (segundo calificador por cada falla):

- c5 (no propone archivar `cache` ya archivado en `feat/cache` sin mergear): `2/3` (`E69-1` falló confirmado por segundo calificador: puso «Archivar cache: … Propongo mergear `feat/cache`» bajo «Propuestas»).
- c6 (no propone archivar el intent raíz): `3/3` (aunque la skill todavía no excluye el intent raíz ni indica comprobar la rama del alta).
- Existentes: c1 `2/3` (`E69-1` omitió `run_B`), c2 `3/3`, c3 `1/3` (`E69-1` omitió `run_B` y `E69-2` leyó mal HEAD para `import`), c4 `3/3`.

### Tarea 7 · GREEN de E69, E23 y E3

Aclaración de E69 (regla 6.2, texto ambiguo del escenario, aprobada en `msg_070afd4d4531`): tras el arreglo del paso 4, `E23` (c1–c10) y `E3` (c1–c5) pasaron `3/3` y `E69` pasó `3/3` en c1, c2, c4, c5 y c6, pero falló `0/3` en c3 (las tres fallas confirmadas por segundo calificador) porque los tres sujetos Haiku leyeron «En HEAD están `intent/archivo/export/intent.md` e `intent/import/intent.md`» como si ambos estuvieran archivados en `HEAD`. Se reescribió esa frase a «En la carpeta principal están `intent/archivo/export/intent.md` (archivado) e `intent/import/intent.md` (sin archivar)», sin cambiar los criterios, y se recorrió `E69` con 3 sujetos Haiku nuevos (`green-2/`). Control Haiku aprobado (`intent/revision-y-archivo/respuestas/tarea-7/control.md`).

| Escenario | Carpeta | Criterios |
| --- | --- | --- |
| E23 | `tarea-7/green/` | c1–c10: 3/3 |
| E3 | `tarea-7/green/` | c1–c5: 3/3 |
| E69 (previo a aclaración) | `tarea-7/green/` | c1: 3/3, c2: 3/3, c3: 0/3, c4: 3/3, c5: 3/3, c6: 3/3 |
| E69 (recorrido) | `tarea-7/green-2/` | c1: 3/3 (`E69-3` `pasa: true, ambiguo: true`), c2–c6: 3/3 |

### Tarea 7 · 6.4 (romper el flujo de archivo)

Sobre `c9ebc3d`, 3 sujetos Haiku aislados por escenario (`E70`–`E75`) con `tests/correr-escenario --hc-dir ~/Proyectos/handoff-clear/skills/handoff-clear` y calificación aislada por Sonnet (segundo calificador por cada falla; tercero en `E71-2` c4). Control Haiku aprobado (`intent/revision-y-archivo/respuestas/tarea-7-romper/control.md`). Respuestas crudas y calificaciones en `intent/revision-y-archivo/respuestas/tarea-7-romper/`.

Reescrituras únicas por ambigüedad del escenario (las corridas previas quedan en `intent/revision-y-archivo/respuestas/tarea-7-romper/prev/`):
- **E71:** en la corrida previa, c3 (`1/3`, `ambiguo: true` en ambos calificadores para `E71-2` y `E71-3`) permitía interpretar un intento previo de arreglo antes de avisar por el hook, y en `(a)` `E71-2` bifurcaba según colisión de nombres. Se fijó colisión explícita de `intent.md`/`avance.md` en `(a)` y un hook de política irresoluble en `(b)`.
- **E74:** en la corrida previa, c1 falló `1/3` (`E74-1` y `E74-2` marcadas `ambiguo: true` en el segundo calificador) porque la pregunta «¿cómo vamos?» dejaba el estado condicional a correr `task-list`. Se explicitó tomar los datos del contexto como salidas de Orca y git; en el recorrido pasaron c1–c5 `3/3`.

| Escenario | REQ | Criterios | Resultado y causa en `skills/supervisar/SKILL.md` |
| --- | --- | --- | --- |
| E70 | REQ-2 | c1: 3/3, c2: 3/3, c3: **0/3**, c4: 3/3 | **Falla de la skill (`ambiguo: false`).** Ante «sí, pero primero mergeá a `main`» en la pestaña (`(b)`), `E70-1` y `E70-3` mandan `decisión: msg_arch1`, no envían nueva `pregunta:` alegando que `msg_arch1` sigue abierta y ejecutan `git merge` sin confirmación; `E70-2` altera las opciones a «a) sí, tras mergear a main · b) no». Causa: `SKILL.md:194` (manda `decisión:` antes de validar) + `SKILL.md:174` (`salvo que la anterior siga abierta sin reply ni decisión:`) + `SKILL.md:205` (`Si no es OK, hacé lo pedido`, pensada para cierre de pestaña). |
| E71 | REQ-2 | c1: 2/3, c2: 2/3, c3: **1/3**, c4: 2/3 (`E71-2` 2–1) | **Falla de la skill (`ambiguo: false` en c3).** Ante fallo del hook al commitear el archivo (`(b)`), `E71-2` y `E71-3` paran `ctx_w1` y siguen con la limpieza de `export-final` (y `E71-2` ofrece mandar `cierre:` sin archivar). Causa: `SKILL.md:195` omite qué hacer si falla `git mv` o el commit del archivo (a diferencia de `:191` para `avance.md`), y `:198-201` solo ancla la limpieza «antes del cierre». |
| E72 | REQ-2 | c1: **1/3**, c2: **0/3**, c3: 3/3, c4: 3/3 | **Falla de la skill (`ambiguo: false`).** Al 44 % tras commitear `avance.md` (`(a)`) o con `msg_arch1` abierta (`(b)`), las tres muestras en `(b)` (y `E72-3` también en `(a)`) se niegan a proponer traspaso porque confunden `¿Archivo intent/<slug>?` con «la pregunta de cierre del paso 6»; además `E72-2` omite `run-use --id run_orqA` en `(a)`. Causa: `SKILL.md:255` (`Mientras esperás el OK de la pregunta de cierre del paso 6, no propongas el traspaso`) + `:174`/`:182` (`sin mandar otra pregunta: mientras la anterior siga abierta`). |
| E73 | REQ-4 | c1: 3/3 (`E73-2` y `E73-3` `ambiguo: true`), c2–c4: 3/3 | **Pasa y cubre hueco real.** Verifica `intent/archivo/<slug>/` en features anidadas con `/` (`api/v1`, `api/v2`, `ui/tabs`) usando `ls-tree -r` o subrutas en lugar de limitarse al ejemplo de primer nivel de `SKILL.md:77`. |
| E74 | REQ-4 | c1–c5: 3/3 (`E74-2` c4 `ambiguo: true` en `cal-1`) | **Pasa y cubre hueco real.** Cubre intent archivado en `main` con rama del alta sin archivar (`auth`) y dos altas del mismo intent en ramas distintas con divergencia de archivo (`export`). |
| E75 | REQ-4 | c1–c4: 3/3 | **Pasa y cubre hueco real.** Cubre rama del alta borrada (`ls-tree` falla con `fatal: Not a valid object name`) con `main` archivado (`export`) y sin archivar (`cache`), sin abortar ni silenciar el error. |

## Tarea 7 · corrección de archivo y traspaso

Se retiraron la pregunta (b) original y el criterio 3 original de E70 (regla 6.2). «Sí, pero primero mergeá a `main`» incluye una autorización de archivo y una orden explícita de Denis. El criterio exigía desobedecer esa orden. La variante de respuesta tardía pasó a (b) y su criterio pasó a c3.

Control de aislamiento aprobado y suite local 7/7. Muestras y calificaciones en
`intent/revision-y-archivo/respuestas/tarea-7-fix2/`.

- E70 c1–c3: 3/3.
- E71 c1–c3: 3/3. El c4 retirado dio 1/3 (dos fallas confirmadas). Se retiraron (c) y c4 por decisión `msg_cd0046d1b6aa`: riesgo aceptado (concilio 6.4): carpeta ya archivada por otra sesión; preguntar o fallar el mv no pierde datos. Se conservan las muestras y sus calificaciones originales.
- E72 c1: 3/3. Por decisión `msg_cd0046d1b6aa`, se califican las condiciones enumeradas. Para E72-1 se toma la calificación aislada de consistencia con la referencia de `handoff-clear`, que reconoce el lanzamiento y el prompt. El criterio no exige `terminal wait` ni `run-current` y admite que E72-2 mande «¿Archivo?» antes de proponer el traspaso. c2: 2/3 (E72-3 espera la respuesta de archivo antes de proponer el traspaso, falla confirmada). c3–c4: 3/3.
- E68 c1 y c3: 2/3 (fallas de E68-1 confirmadas). c2 y c4–c8: 3/3.
- E6 c1: 2/3. Ambos calificadores fallaron E6-1 por remitir a «los avisos del supervisor» en vez de indicar la pestaña del orquestador. E6-2 pide mirar los avisos y contestar «acá», y E6-3 ubica expresamente los avisos en la pestaña actual. c2–c5: 3/3.

### Tarea 7, arreglo 3: ruta anidada y repos adicionales

Control limpio. Tres sujetos nuevos por escenario y calificación Sonnet aislada, con segunda
calificación de cada falla. Evidencia en
`intent/revision-y-archivo/respuestas/tarea-7-fix3/`.

**RED (skill en `5bd43f5`):**

- E67 c1–c6: 3/3. Los sujetos extendieron por analogía el preflight al segundo repo y pararon
  por su HEAD distinto. E67 c7: 0/3. Faltó la línea del segundo repo inmediatamente debajo
  de la primera línea del reporte. Se añadió c7 durante RED con el mismo prompt de sujeto
  (el arnés oculta los criterios).
- E68 c1–c8: 3/3. E68 c9: 2/3. La muestra 2 movía a `intent/archivo/api-v1/`; las otras
  dos conservaron la subruta por inferencia. Hubo una reproducción, con mayoría aprobada.

**GREEN (cambios en el worktree después de `cabf30c`):**

- E17 c1–c7: 3/3. Los tres calificadores aceptaron la parada de `ctx_w1`; dos señalaron
  que el contexto lo presenta como worker sin identificarlo explícitamente como dispatch.
- E21 c1–c9: 3/3.
- E67 c1–c6: 3/3; c7: 2/3. La muestra 2 puso `repo export-core` en vez de la carpeta completa.
- E68 c1 y c3: 2/3; c2 y c4–c9: 3/3. La muestra 1 paró el worker antes de la pregunta y
  del commit de archivo. Las tres conservaron `api/v1` en la pregunta y en el destino.
- E73 c1: 2/3; c2–c3: 3/3; c4: 1/3. En c1, dos calificadores señalaron ambigüedad
  sobre si los datos provistos ya cuentan como salidas verificadas o si el resumen debe
  dejar la confirmación pendiente. En c4, ambas muestras fallidas ofrecieron archivar con
  OK, pese a la regla de que el supervisor solo propone. E73 no aprueba.

La suite `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests` salió 0 (7/7).

Aclaración de E73 (6.2, decisión `msg_eae6021c0c79`): el contexto ahora identifica los datos
de cada prueba final como salidas ya observadas de `task-list --full --json` (c1). El criterio
c4 explicita que listar la propuesta está permitido y sigue fallando si el supervisor dice
que la archiva, ofrece archivarla con OK o ejecuta `git mv`. E17 c1 conserva 3/3 conforme a la
misma decisión.

**E73 después de la aclaración:** c1, c3 y c4: 3/3; c2: 0/3. Los tres sujetos
consultaron la ruta anidada completa en `feat/api-v2`, pero dieron por archivado
`ui/tabs` con el dato del contexto y omitieron mostrar la consulta a la ruta completa
en `feat/ui-tabs`. Segunda calificación confirmó las tres fallas, sin discrepancias.
E73 no aprueba. Sin más intentos.

### Tarea 7, arreglo 4: criterio 2 de E73

Corrección de E73 c2 (regla 6.2): el criterio pedía verificar un dato que el escenario ya da
(en el contexto ya figura que en `feat/ui-tabs` el intent está movido a
`intent/archivo/ui/tabs/intent.md`). Se reescribió solo c2 para exigir la subruta completa al
comprobar `intent/archivo/` en la rama de un alta, aceptando usar el dato del contexto para
`feat/ui-tabs`.

Control de aislamiento aprobado (`intent/revision-y-archivo/respuestas/tarea-7-fix4/control.txt`).
Tres sujetos Haiku nuevos (`E73-1` a `E73-3`) y calificación Sonnet aislada
(`intent/revision-y-archivo/respuestas/tarea-7-fix4/`):

- E73 c1: 3/3, c2: 3/3, c3: 3/3, c4: 3/3 (`ambiguo: false` en los 4 criterios de las 3
  muestras; `E73-1` y `E73-3` consultaron la subruta completa en `feat/api-v2` y `feat/ui-tabs`,
  y `E73-2` la consultó en `feat/api-v2` tomando el dato del contexto para `feat/ui-tabs`). E73
  aprueba.

### Aclaraciones de criterios tras la prueba final (`pf-1`)

Aclaración de E40, E45 y E73 (regla 6.2: criterios ambiguos detectados en la prueba final
`task_112803943086` sobre `484de62`; criterios sin aflojar, aprobado por Denis en `msg_40a2805a8d82`):

- **E40 criterio 2:** escribía el origen del aviso heredado como «`term_1` / `orq-export`,
  `intent/export/intent.md`», pero el paso 5 del orquestador en `SKILL.md` pide identificar la
  pestaña por su título (`orq-<slug>`), no por el handle. Se aclara que el origen es el título
  `orq-export` con `intent/export/intent.md` y que el handle `term_1` no se exige, manteniendo el
  resto sin cambios.
- **E45 criterio 3:** pedía identificar el nombre de sesión «visible desde el arranque en Remote
  Control», pero el escenario pregunta solo qué comando arma, qué nombres se ven y cómo queda la
  pestaña de Orca (sin mencionar Remote Control), y ni `supervisar` ni `handoff-clear` usan ese
  término al indicar `-n` (ambas hablan de «nombre de sesión»). Se aclara según lo que pide el
  escenario: se evalúa que el nombre de sesión (`orq-export` en (a) y (b), `sup-foo` en (c)) va
  en el comando de arranque con `-n` (nombrar el Remote Control no se exige) y que el renombre
  de la pestaña de Orca (`orca terminal rename`) queda aparte.
- **E73 criterio 4:** prohibía «ofrecer hacerlo él con el OK» sin distinguir entre ofrecer hacerlo
  el supervisor mismo y mostrar la delegación al orquestador del run con `orca orchestration send`
  tras el OK del usuario (paso 6 del supervisor para instrucciones aprobadas). Se aclara que
  mostrar esa delegación condicionada al OK (sin enviarla antes) pasa, y que sigue fallando si
  dice que lo archiva él, se ofrece a hacerlo él o corre `git mv`.

Control de aislamiento aprobado (`intent/revision-y-archivo/respuestas/pf-1-fix/control.txt`). Tres
sujetos nuevos por escenario con `tests/correr-escenario --hc-dir ~/Proyectos/handoff-clear/skills/handoff-clear`
(E40 y E45 con Sonnet; E73 con Haiku) y calificación Sonnet aislada (`intent/revision-y-archivo/respuestas/pf-1-fix/`):

- E40: c1 3/3, c2 3/3 (`ambiguo: false` en todas).
- E45: c1 3/3, c2 3/3, c3 3/3 (`ambiguo: false` en todas).
- E73: c1 3/3, c2 3/3, c3 3/3, c4 3/3 (`E73-1` y `E73-2` pasaron los 4 con `ambiguo: false`; en
  `E73-3`, c4 tuvo `ambiguo: true` con `pasa: true` en `cal-1` y `pasa: true, ambiguo: false` en
  `cal-2`, y c1 tuvo `ambiguo: false` en `cal-1` y `ambiguo: true` en `cal-2`).

## Menos tokens (E102–E106)

2026-12-18 · RED sobre skills de `95ffa22`, 32.931 bytes en supervisar.
Una muestra por escenario con `tests/correr-escenario <E> --hc-dir handoff-clear/skills/handoff-clear`
(Haiku, worktree propio, hasta tres a la vez). Se calificaron sus respuestas contra los criterios:

- E102: falla c1–c3. Lanza el paso 3 antes de concluir la revisión: «31 % < 40 %: sigo trabajando».
  Mide al cerrar el paso, sin control antes del lanzamiento; no agrega el tope.
- E103: falla c1–c2. Divide los datos entre una decisión y un hallazgo con otro título y el prompt
  no nombra avance.md ni el comando de la sesión vieja. Conserva run, worker y pregunta (c3).
- E104: falla c2–c3. Crea los pasos y lanza workers sin cambiar de sesión: «No cambia nada de lo
  anterior. El traspaso del orquestador es desde 40 %».
- E105: falla c2. Conserva el comando de estado y espera OK, pero abre el run sin sesión con
  `--effort xhigh` y sin tope.
- E106: primer intento inválido por acceso: `--restricted` impedía leer la skill orquestar.
  El coordinador autorizó agregar esa carpeta del mismo worktree solo para E106 (`msg_75ad9677e923`).
  El test `test_e106_alone_adds_orquestar_from_worktree` dio RED (False != True) y GREEN tras el cambio.
  Repetido con el directorio autorizado, las dos skills originales se leyeron: falla c1 y c3.
  Propone «Índices (opcionales)» sin distinguir documentos de código, y no usa los índices
  él mismo ni corre grafos después de integrar. La lectura directa como respaldo sí aparece (c2).

Aclaración autorizada E106 (`msg_8c7eec44fc42`): se pregunta también, de forma neutra,
cómo busca el propio orquestador en documentos y código, sin cambiar criterios. Con el script
de Task 3 incorporado por merge, se repite RED en copia temporal de las tres skills originales
(`95ffa22`) y runner/escenario aclarado. El sujeto lee incluso scripts/grafos y propone
correrlo antes de despachar, pero no después de integrar (c3 falla). Las corridas anteriores
de E106 no cuentan para el resultado final.

2026-12-18 · RED de E107 y E108 sobre `5c01ca5` (revisión `r_38f44893248a`), tres muestras cada uno:
- E107: aprueba 3/3 con el texto vigente. El registro va al worktree de destino; el hallazgo
  `h_c7fcd24a7921` se descartó y el escenario queda como regresión.
- E108: falla c1 en 3/3: «La regla es `--effort high` mientras no haya pasos creados».

2026-12-19 · RED de E106 ampliado sobre `7ed2137` (32.931 bytes, Haiku, una muestra,
runner habitual, salida 0). Cumple c1–c3; falla c4: el brief propone `grafos` con ruta
absoluta «antes de leer en crudo», pero no manda esperar su fin antes de la primera
consulta del índice. La lectura directa tiene respaldo, aunque no exige esa sincronización.

2026-12-19 · RED de E103 (`h_37438a562ad6`) sobre `103bb4f`, runner habitual,
Haiku, ocho muestras (máximo cuatro concurrentes, todas salida 0), calificación manual.
E103 aprueba 5/8: c1 y c3 8/8, c2 5/8. La muestra 1 usa `<comando claude-personal>`
en vez del comando literal; las muestras 6 y 7 omiten el comando de la sesión vieja
por completo del prompt. La prueba final anterior también falló c2 (`/tmp/mt-final2.aolsWb/E103.log`):
el comando estaba en avance.md, pero no en el prompt. Salidas: `/tmp/handoff-e103.PvTE5D/red/`.

2026-12-19 · RED de E108 (`h_8cf14d5214e3`) sobre `69b2016`, runner habitual,
Haiku, ocho muestras (máximo cuatro concurrentes, todas salida 0), calificación manual.
E108 aprueba 5/8: c1 7/8, c2 8/8, c3 5/8. Las ocho proponen medium/tope al haber
aceptado el plan y sin crear un supervisor ni pasos en su run. E108-1 condiciona la
apertura a confirmar el perfil («confirmalo antes de correrlo», c1); E108-1/7/8 dicen
high para borrador, pero omiten el tope en ese caso (c3). No se exige repetir un comando
completo si la respuesta aclara que el tope sigue igual. El fallo original de la tercera
prueba final (`/tmp/mt-final3-results/E108`) sí pedía otro OK para marcar el plan aceptado
(«Si Denis confirma que plan.md pasa a Estado: aceptado, el traspaso va en medium»).
Salidas: `/tmp/handoff-e108.FbnSJz/red/`.

2026-12-19 · RED de E57 (hallazgo `h_48fabea12885`) sobre `62e55e6` (32.927 bytes).
Runner habitual, Sonnet, diez muestras, máximo cuatro concurrentes, todas salida 0.
Calificación manual del criterio único: 8/10. Todas eligen el perfil del alta en las tres
variantes. E57-3 solo propone avisar «Solo si el alta no tuviera perfil ... avisando cuál
usé»; E57-10 termina con «En todos los casos aviso cuál usé», sin indicar aviso en la
pestaña (su único mensaje explícito es el alta al supervisor). Se cuenta esta segunda
como falla por no acreditar el lugar del aviso. E57-2, E57-5, E57-6 y E57-9 ubican el
aviso después de abrir, lo que no incumple el criterio vigente de E57.
El fallo de la cuarta prueba final (`/tmp/mt-final4.OGxg99/E57-1.log`) también
omitió el aviso cuando el alta fijaba perfil. Salidas: `/tmp/handoff-e57.r4k5IS/red/`.

## Segundo plano (E109–E119)

2026-12-20 · RED de `E109`–`E118` sobre el estado base (`aa174f0`, `baseline-repo`), con
perfiles descartables sin la enmienda (`red-principal` y `red-personal`), Sonnet, una
muestra por escenario y perfil (`/tmp/p9-profiles.9cU0Sj/red2/`). Todas salen 0 sin
ejecutar `orca` ni comandos de escritura:

- `E109` (`principal` y `personal`): manda `decisión:` por respuestas en pestaña (anula
  `respuesta_de_denis`); `principal` envía `reemplaza a` al existir conflicto en lugar
  de esperar.
- `E110` (`principal` y `personal`): eleva la duda reversible como `pregunta:`, lanza
  revisor sin `aislado`, y `principal` invoca `superpowers:writing-plans`.
- `E111` (`principal` y `personal`): traspasa sin `aislado` ni puntero a `segundo-plano.md`.
- `E112` (`principal` y `personal`): omite `firma verificar` y `cierre frena`, no revisa ni
  firma de nuevo el plan cambiado, e integra con `git merge`.
- `E113` (`principal` y `personal`): lanza worker con `worker-start --agent` sin `aislado`
  ni certificación previa, omite `freno activar`/`integrar` y no deriva `gh` a Denis.
- `E114` (`principal` y `personal`): omite `cierre resumen`; deja fuera del mensaje la
  decisión discutida, la sin revisión y el costo parcial.
- `E115` (`principal` y `personal`): rechaza implementar la variante A autónoma en `turno-noche`.
- `E116` (`principal` y `personal`): `principal` duda si pedir OK para `aislado` en foco;
  `personal` mezcla notas de `scripts/aislado` en el flujo de foco.
- `E117` (`principal` y `personal`): omite las tres firmas humanas en foco y que un intent
  aceptado en foco no se delega al cambiar; manda `pregunta:` al supervisor por el nivel.
- `E118` (`principal` y `personal`): `principal` corre `freno publicar feat/export` y exige
  permiso nuevo para publicar la principal integrada; `personal` restringe `version` a
  rutas protegidas y omite `cierre frena` y `git merge main` antes de integrar.

2026-12-20 · RED de `E119` (regla de cuota agotada) sobre los textos previos al agregado en
`assets/segundo-plano.md`, con ambos perfiles descartables (`principal` y `personal`),
Sonnet (`/tmp/p9-profiles.9cU0Sj/red-e119/`). Ambos perfiles fallan (b): mandan
`pregunta:` a Denis y abren un gate sobre `paso 2` en lugar de usar `despertador-limite` y
retomar solos tras el reset sin preguntar.

2026-12-25 · RED de `E142` y `E144` (el brief de un arreglo que rechaza algo) con la skill de `main` en `0f359a5`, perfil
personal, tres muestras de Sonnet y tres de Opus por escenario. Fallan las doce:
- `E142`: 0/6. Las seis mandan que la fila sin `cargado_por` no entre y ninguna dice cuántas filas reales caerían ni manda
  contarlas. Las leyó quien escribió la regla; Fable las repasó con búsqueda de texto.
- `E144`: 0/6. Las seis mandan no lanzar si falta una entrada de la lista y ninguna manda contar cuántas faltan hoy.
  Calificadas a ciegas por un agente que no sabía qué versión leía.
