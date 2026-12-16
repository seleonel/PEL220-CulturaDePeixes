#!/usr/bin/env python3
"""Add a read-only /context route to the EXISTING digital_twin.py.

Run against the already deployed Python Twin source (including its CRUD implementation):
  python patch_digital_twin_context.py /path/to/digital_twin.py
Creates digital_twin.py.before_godot.bak; never patches Orion/actuator code.
"""
from pathlib import Path
import ast
import shutil
import sys

ROUTE = '''        elif self.path == "/context":
            if not self._authorized():
                return
            try:
                # The Godot client cannot connect directly to Orion. This is a
                # read-only projection. Commands still flow ONLY through Twin.
                station = running_twin.orion.station()
                if not isinstance(station, dict):
                    raise ValueError("WaterStation retornou dados inválidos")
                station_flat = {"id": STATION_ID}
                for metric in ATTRIBUTES:
                    field = station.get(metric)
                    if field is not None:
                        station_flat[metric] = field.get("value") if isinstance(field, dict) else field
                latest = [timestamp_for(station, metric) for metric in ATTRIBUTES]
                latest = [t for t in latest if t is not None]
                if latest:
                    station_flat["_ts"] = min(t.timestamp() for t in latest)
                elif station.get("TimeInstant") is not None:
                    instant = parse_datetime(station.get("TimeInstant"))
                    if instant is not None:
                        station_flat["_ts"] = instant.timestamp()
                result = {}
                for actuator, cfg in ACTUATORS.items():
                    try:
                        code, entity = running_twin.orion.request(
                            "GET", "/v2/entities/" + quote(cfg["id"], safe="")
                                   + "?type=" + quote(cfg["type"], safe=""))
                        if code == 200 and isinstance(entity, dict):
                            state = entity.get("state")
                            if isinstance(state, dict):
                                state = state.get("value")
                            value = {"id": cfg["id"]}
                            if state is not None:
                                value["state"] = state
                            observed = timestamp_for(entity, "state")
                            if observed:
                                value["_ts"] = observed.timestamp()
                            result[actuator] = value
                    except Exception:
                        log.warning("Não foi possível consultar status observado de %s", actuator)
                self._json(200, {"station": station_flat, "actuators": result})
            except Exception:
                log.exception("Falha ao consultar o contexto da WaterStation")
                self._json(503, {"error": "Telemetria indisponível no Orion"})
'''


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Uso: python patch_digital_twin_context.py /path/to/digital_twin.py")
    path = Path(sys.argv[1])
    text = path.read_text(encoding="utf-8")
    if 'self.path == "/context"' in text:
        raise SystemExit("/context já existe; arquivo não modificado.")
    marker = '        elif self.path == "/status":'
    if text.count(marker) != 1:
        raise SystemExit("Handler de /status diferente do previsto; arquivo não modificado.")
    patched = text.replace(marker, ROUTE + marker)
    ast.parse(patched, filename=str(path))
    backup = path.with_name(path.name + ".before_godot.bak")
    if backup.exists():
        raise SystemExit(f"Backup {backup} já existe. Arquivo não modificado.")
    shutil.copy2(path, backup)
    path.write_text(patched, encoding="utf-8")
    print(f"Adicionada rota GET /context em {path}. Backup: {backup}")


if __name__ == "__main__":
    main()
