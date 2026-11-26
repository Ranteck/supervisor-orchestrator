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
