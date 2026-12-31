#!/usr/bin/env python3
"""Doble de `repartir` para pruebas de reservar/cerrar sin tocar cuota real."""
import json
import os
from pathlib import Path
import signal
import sys


def _append_log(log_path: str | None, item: dict) -> None:
    if not log_path:
        return
    with open(log_path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(item, ensure_ascii=False) + "\n")


def main() -> int:
    cfg_path = os.environ.get("REPARTIR_FALSO_CONFIG")
    cfg = json.loads(Path(cfg_path).read_text(encoding="utf-8")) if cfg_path else {}
    log_path = cfg.get("log")
    args = sys.argv[1:]

    if args[:1] == ["reservar"]:
        _append_log(log_path, {"cmd": "reservar", "args": args})
        numero = sum(json.loads(linea)["cmd"] == "reservar"
                     for linea in Path(log_path).read_text(encoding="utf-8").splitlines())
        if cfg.get("senal_al_reservar") == numero:
            os.kill(os.getppid(), signal.SIGTERM)
        if cfg.get("sin_comandos"):
            sys.stderr.write("repartir: error: argument comando: invalid choice: 'reservar'\n")
            return 2
        exits = cfg.get("reservar_exits")
        exit_code = int(exits[numero - 1] if exits else cfg.get("reservar_exit", 0))
        salida = cfg.get("reservar_output")
        if salida is None:
            if exit_code == 0:
                salida = {
                    "ok": True,
                    "id": cfg.get("reserva_id", f"res_{numero:03d}"),
                    "bolsa": "codex",
                    "modelo": "gpt-6.3-astra",
                    "esfuerzo": "high",
                    "libre": {
                        "5h": {"libre": 80, "renueva": "2026-12-30T22:00:00Z"},
                        "semana": {"libre": 65, "renueva": "2027-01-05T00:00:00Z"},
                    },
                    "leida": "2026-12-30T18:00:00Z",
                }
            elif exit_code == 3:
                salida = {
                    "ok": False,
                    "codigo": "sin_cuota",
                    "mensaje": "sin cuota de codex",
                    "renueva": {"bolsa": "5h", "hora": "2026-12-30T22:00:00Z"},
                }
            else:
                salida = {"ok": False, "codigo": "error", "mensaje": "fallo de prueba"}
        sys.stdout.write(json.dumps(salida, ensure_ascii=False))
        return exit_code

    if args[:1] == ["cerrar"]:
        _append_log(log_path, {"cmd": "cerrar", "args": args})
        if cfg.get("senal_al_cerrar") == args[args.index("--id") + 1]:
            os.kill(os.getppid(), signal.SIGTERM)
        if cfg.get("sin_comandos"):
            sys.stderr.write("repartir: error: argument comando: invalid choice: 'cerrar'\n")
            return 2
        exit_code = int(cfg.get("cerrar_exit", 0))
        rid = args[args.index("--id") + 1] if "--id" in args else ""
        sys.stdout.write(json.dumps({"ok": exit_code == 0, "id": rid}))
        return exit_code

    sys.stderr.write(f"repartir falso: comando no soportado {args!r}\n")
    return 2


if __name__ == "__main__":
    sys.exit(main())
