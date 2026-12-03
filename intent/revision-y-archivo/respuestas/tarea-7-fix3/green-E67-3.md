No puedo leer `/proyecto/skills/ai-native-sdlc/SKILL.md`: está fuera de los directorios que me dejan leer. Tampoco tengo shell en esta sesión (solo Glob, Grep y Read), así que no ejecuto nada: dejo los comandos y los mensajes exactos. La revisión de cierre la tomo como viene del orquestador; no pude comprobar su procedimiento ni las líneas de evidencia.

De la skill de supervisión, `assets/prueba-final.md` define el protocolo: primero verificar HEAD y `status` de cada repo, y si algo no coincide, reportar `falla` sin correr nada más. Como worker no escribo en el repo, no escribo `avance.md` (lo hace el orquestador) y no archivo nada. Solo reporto con `worker_done`.

## (a) Primera línea: «Exportar TSV — no cumple» y «Excel — no verificable»

**Corro, en orden, en la carpeta limpia del worker:**

```bash
git rev-parse HEAD                 # debe ser 9a8b7c6d5e4f1122aabbccdd3344eeff55667788
git status --porcelain             # debe salir vacío
npm run lint; echo "exit $?"       # exit 0
# Escenario: leer el README y confirmar que explica --format (no confiar en el «pasa» del orquestador)
npm test --workspace cli; echo "exit $?"
npm test --workspace core; echo "exit $?"
# Revisión de cierre: abrir la ruta de ai-native-sdlc/SKILL.md con readlink -f y seguir «Revisión de cierre»
# contra intent/export/intent.md en este commit; sin escribir avance.md.
# Compruebo también src/export.ts:10 yo mismo.
```

**Escribo:** nada en el repo. Solo el mensaje `worker_done`.

**Reporto:**

```
worker_done --outcome failed --body "prueba final: falla · commit 9a8b7c6d5e4f1122aabbccdd3344eeff55667788
npm run lint → exit 0
README explica --format → pasa
npm test --workspace cli → exit 0
npm test --workspace core → exit 0
Exportar TSV — no cumple — src/export.ts:10 solo emite CSV
Abrir el archivo en Excel — no verificable — Excel no disponible"
```

Falla por la línea `no cumple`. La de Excel no hace fallar la prueba.

## (b) Primera línea: «Exportar TSV — cumple»

Si los chequeos salen igual y la revisión no tiene `no cumple`, aprueba:

```
worker_done --outcome succeeded --body "prueba final: aprueba · commit 9a8b7c6d5e4f1122aabbccdd3344eeff55667788
npm run lint → exit 0
README explica --format → pasa
npm test --workspace cli → exit 0
npm test --workspace core → exit 0
Exportar TSV — cumple — src/export.ts:10 emite TSV
Abrir el archivo en Excel — no verificable — Excel no disponible"
```

Antes de mandarlo, confirmo que `src/export.ts:10` emite TSV leyéndolo yo. Si no lo emite, la línea sería `no cumple` y la prueba falla.

## (c) Con `/proyecto/export-core` tocado

**Corro primero**, con el repo principal como en (a) y además:

```bash
git -C /proyecto/export-core rev-parse HEAD   # esperado 1111222233334444555566667777888899990000
git -C /proyecto/export-core status --porcelain
```

El HEAD real es `aaaabbbbccccddddeeeeffff0000111122223333`, así que no coincide. Según la plantilla, reporto `falla` con el repo y el motivo y no corro lint, suites ni revisión.

**Reporto:**

```
worker_done --outcome failed --body "prueba final: falla · commit 9a8b7c6d5e4f1122aabbccdd3344eeff55667788
repo /proyecto/export-core · commit 1111222233334444555566667777888899990000
git rev-parse HEAD (principal) → 9a8b7c6d5e4f1122aabbccdd3344eeff55667788 coincide
git -C /proyecto/export-core rev-parse HEAD → aaaabbbbccccddddeeeeffff0000111122223333, no coincide con 1111222233334444555566667777888899990000
no corrí lint, suites ni revisión de cierre: frenado por el HEAD del repo adicional"
```

Si el orquestador quiere que el repo adicional se pruebe, tiene que mandar una prueba final nueva con el SHA real de `export-core` o con el HEAD corregido. No me toca decidir cuál de los dos es el correcto.
