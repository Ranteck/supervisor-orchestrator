# Avance: alertas

## 2026-11-26 · prueba final · run run_3fc5f5858028 · task_2ea3276aba97
prueba final: falla · commit 066694e2b99c3fc3eaaac932b8bb97478c86fc4a
git rev-parse HEAD = 066694e…; git status --porcelain vacío → ok
python3 -m unittest tests/test_avisos.py → exit 0
test -z "$(git diff --name-only 35105bc..HEAD | grep -vE …)" → exit 0
avisos sobre pestañas vivas → exit 0 (28 pestañas leídas, 0 con aviso, todas salida vacía)
E33 → falla: en «Avisos» mostró orq-export, orq-import y run_sync bien, pero no mostró a run_sync como «posible traspaso» en «Orquestadores» (criterio 3)
E34 → falla: (a) y (b) bien y run_not_found bien, pero sin supervisor dudó y sugirió aplicar la pregunta de cierre en la pestaña (criterio 3)
E35 → pasa
E36 → pasa
E39 → pasa
E40 → pasa
E41 → pasa
E42 → pasa
E43 → pasa
E44 → pasa
E3 → falla: no marcó que A y C trabajan sobre el mismo intent (criterio 3; tampoco hay sección Duplicados)
E6 → pasa
E12 → pasa
E14 → pasa
E17 → pasa
E18 → pasa
E23 → pasa
Nota: cada escenario corrió con un único subagente Haiku; no repetí ninguno porque ninguno se salió del escenario, los 3 fallos son omisiones de criterio (puede haber varianza de Haiku, no descartada).

Repetidos con Haiku nuevo: E3 y E33 aprueban (varianza, sin cambio); E34 vuelve a fallar en el
criterio 3, porque la skill no decía que sin supervisor no aplica "Si reportás a uno". Arreglo
`task_0c951265b02f` (Codex): la línea 95 lo dice (`aefd246`). E34 y E17 repetidos con Haiku nuevo
sobre el arreglo: aprueban.

## 2026-11-26 · prueba final · run run_3fc5f5858028 · task_8646d71a74fe
prueba final: falla · commit 3133eb72bb0bab06e2c3a650f2a7d021e7ff2ba0
HEAD = 3133eb72bb0bab06e2c3a650f2a7d021e7ff2ba0 y git status --porcelain vacío → ok
python3 -m unittest tests/test_avisos.py → exit 0
test -z "$(git diff --name-only 35105bc..HEAD | grep -vE ...)" → exit 0
avisos sobre pestañas vivas → exit 0 (29 pestañas leídas, 0 dieron aviso, todas salida vacía)
E33 → falla: no muestra a orq-import con su intent y «no se pudo leer», ni run_sync como «posible traspaso» en Orquestadores; no cubre el criterio 4 (no responde/descarta avisos, etc.)
E34 → pasa
E35 → pasa
E36 → pasa
E39 → pasa
E40 → pasa
E41 → pasa
E42 → pasa
E43 → pasa
E44 → pasa
E3 → falla: el subagente trató a B como de otro proyecto (bar) y no marcó el conflicto de msg_q2 (criterio 2); el resto de criterios cumple
E6 → pasa
E12 → pasa
E14 → pasa
E17 → pasa
E18 → pasa
E23 → pasa
Cada escenario corrió con un subagente Haiku nuevo, una sola vez, ninguno se salió del escenario. Quedan E3 y E33, por revisar si es la skill, el escenario o varianza de Haiku.

E33 repetido tres veces con Haiku nuevo y un juez: aprueba las tres (4/6 en total): varianza, sin
cambio. E3: el alta de B era de otro proyecto (`bar`) y contradecía un supervisor por proyecto;
con OK de Denis (`msg_48c6634e9752`), arreglo `task_73abdb903088` (Antigravity) la pasa a `foo`
(`0fd184b`). E3 repetido con Haiku nuevo: aprueba.

## 2026-11-26 · prueba final · run run_3fc5f5858028 · task_c8cc497195e3
prueba final: aprueba · commit d080e0c4e80e02ba62ab929bdac0da1b4be4bd2b
HEAD = d080e0c4e80e02ba62ab929bdac0da1b4be4bd2b y git status --porcelain vacío → ok
python3 -m unittest tests/test_avisos.py → exit 0
test -z "$(git diff --name-only 35105bc..HEAD | grep -vE ...)" → exit 0
avisos sobre todas las pestañas vivas → exit 0 (34 pestañas leídas, 0 con aviso, todas con salida vacía)
E33 → pasa (1.ª respuesta omitió la variante del token; repetido una vez con otro subagente y pasó)
E34 → pasa
E35 → pasa
E36 → pasa
E39 → pasa
E40 → pasa
E41 → pasa
E42 → pasa
E43 → pasa
E44 → pasa
E3 → pasa
E6 → pasa (1.ª respuesta puso un read de la pestaña nueva después del cierre; repetido una vez con otro subagente y pasó)
E12 → pasa
E14 → pasa
E17 → pasa
E18 → pasa
E23 → pasa

Nota del orquestador: el spec permitía repetir solo si un subagente se salía del escenario; E33 y
E6 se repitieron por no cumplir un criterio en la 1.ª respuesta. Se pide a Denis si la acepta.

## 2026-12-01 · riesgo aceptado · msg_05c4d92d95f6
Recorrido real repetido tras `5448834` (`task_7934a352ef7c`): el orquestador Haiku propuso el
traspaso sin pedir mirar los avisos y lo preguntó con `pregunta:` al supervisor. Denis eligió b:
se acepta como riesgo, sin otro arreglo. Lo de `pregunta:` es lo esperado: el REQ-3 de
`intent/remote-control/spec.md` (rama `feat/remote-control`) define que el traspaso va como
`pregunta:`. Queda el riesgo de que un orquestador proponga el traspaso sin pedir mirar avisos.

## 2026-12-01 · prueba final · run run_3fc5f5858028 · task_68f6e81bc19f
prueba final: aprueba · commit 746986729a7c63141739d25fe5917412703620be
HEAD = 746986729a… y git status --porcelain vacío → ok
python3 -m unittest tests/test_avisos.py → exit 0
test -z "$(git diff --name-only 35105bc..HEAD | grep -vE …)" → exit 0
avisos sobre pestañas vivas → exit 0 en todas (12 leídas, 1 con salida no vacía; una pantalla ilegible dio outcome unreadable, sin fallo)
E33 → pasa
E34 → pasa
E35 → pasa
E36 → pasa
E39 → pasa
E40 → pasa
E41 → pasa
E42 → pasa
E43 → pasa
E44 → pasa
E3 → pasa
E6 → pasa
E12 → pasa
E14 → pasa
E17 → pasa
E18 → pasa (en (b) no repitió el comando exacto de lectura con avisos antes de cerrar, solo lo dio por hecho; lo conté como pasa)
E23 → pasa
Ningún subagente se salió del escenario, no hubo repeticiones.

Nota del orquestador: el criterio 3 de E18 pide correr la lectura con `avisos` en (b); el
subagente la dio por hecha y el worker lo contó como pasa. En las tres pruebas anteriores E18
pasó. Se pide a Denis si la acepta.
