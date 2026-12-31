#!/usr/bin/env python3
"""Doble de `leer-cuotas --solo codex`: nunca consulta a Codex."""
import json
import os
from pathlib import Path
import sys


def main() -> int:
    cfg = json.loads(Path(os.environ["CUOTA_FALSA_CONFIG"]).read_text(encoding="utf-8"))
    log, codex = Path(cfg["log"]), Path(cfg["codex_log"])
    n = len(log.read_text(encoding="utf-8").splitlines()) if log.is_file() else 0
    execs = codex.read_text(encoding="utf-8").count('"cmd": "exec"') if codex.is_file() else 0
    with log.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"args": sys.argv[1:], "execs": execs}) + "\n")
    if cfg.get("tocar"):
        os.utime(cfg["tocar"], (n, n))
    lecturas = cfg.get("lecturas") or [[80, 65]]
    lectura = lecturas[min(n, len(lecturas) - 1)]
    if isinstance(lectura, str):
        sys.stdout.write(lectura)
        return 1
    ventanas = {nombre: {"libre": libre, "renueva": None} for nombre, libre in zip(("5h", "semana"), lectura)}
    print(json.dumps({"codigo": "ok", "ventanas": ventanas}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
