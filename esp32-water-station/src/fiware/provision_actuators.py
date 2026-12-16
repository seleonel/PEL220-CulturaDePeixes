#!/usr/bin/env python3
"""Provisiona 3 atuadores no FIWARE IoT Agent JSON, com state observado.

Idempotente: inspeciona dispositivos existentes; PUT acrescenta apenas o
mapeamento s -> state sem remover comandos ou outros atributos. Nao altera ws001.
Utiliza somente biblioteca padrao (python:3.12-slim).
"""

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request


IOTA_URL = os.getenv("IOTA_URL", "http://iot-agent:4041").rstrip("/")
SERVICE = os.getenv("FIWARE_SERVICE", "piscicultura")
SERVICEPATH = os.getenv("FIWARE_SERVICEPATH", "/tanque01")
APIKEY = os.getenv("APIKEY", "pel220")
RESOURCE = os.getenv("IOTA_RESOURCE", "/iot/json")
CBROKER = os.getenv("CBROKER_URL", "http://orion:1026")
TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "8"))
STATE_ATTRIBUTE = {"object_id": "s", "name": "state", "type": "Text"}

SPECS = (
    {"device_id": "aerator001", "entity_name": "urn:ngsi-ld:Aerator:A001",
     "entity_type": "Aerator", "commands": ("on", "off")},
    {"device_id": "pump001", "entity_name": "urn:ngsi-ld:WaterPump:P001",
     "entity_type": "WaterPump", "commands": ("on", "off")},
    {"device_id": "feeder001", "entity_name": "urn:ngsi-ld:Feeder:F001",
     "entity_type": "Feeder", "commands": ("open", "closed")},
)


class ApiError(RuntimeError):
    pass


def request(method, path, payload=None, params=None):
    url = IOTA_URL + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    headers = {
        "fiware-service": SERVICE,
        "fiware-servicepath": SERVICEPATH,
        "Accept": "application/json",
    }
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as res:
            body = res.read()
            return res.status, json.loads(body) if body.strip() else {}
    except urllib.error.HTTPError as error:
        body = error.read().decode("utf-8", "replace")
        raise ApiError(f"{method} {path}: HTTP {error.code}: {body[:750]}") from error
    except (OSError, ValueError) as error:
        raise ApiError(f"{method} {path}: {error}") from error


def all_devices():
    """Paginar registros para detectar duplicacao antes de qualquer modificacao."""
    devices = []
    offset = 0
    limit = 100
    seen_pages = set()
    while True:
        _, result = request("GET", "/iot/devices", params={"limit": limit, "offset": offset})
        rows = result.get("devices", [])
        if not isinstance(rows, list):
            raise ApiError("Resposta /iot/devices invalida")
        page_keys = tuple((d.get("device_id"), d.get("entity_name")) for d in rows)
        if page_keys in seen_pages and rows:
            raise ApiError("Paginacao do IoT Agent nao progrediu; abortando para evitar duplicacao")
        seen_pages.add(page_keys)
        devices.extend(rows)
        count = result.get("count")
        if not rows or (isinstance(count, int) and len(devices) >= count) or len(rows) < limit:
            break
        offset += len(rows)
    return devices


def validate_identity(device, spec):
    expected = {"entity_name": spec["entity_name"], "entity_type": spec["entity_type"],
                "transport": "MQTT"}
    for field, value in expected.items():
        if device.get(field) != value:
            raise ApiError(f"{spec['device_id']}: {field} incompativel: {device.get(field)!r}; esperado {value!r}")
    for field, value in (("apikey", APIKEY), ("service", SERVICE), ("service_path", SERVICEPATH)):
        if device.get(field) not in (None, value):
            raise ApiError(f"{spec['device_id']}: {field} incompativel; nao modificar cadastro")


def mapped_attributes(attrs):
    by_name = [a for a in attrs if a.get("name") == "state"]
    by_object = [a for a in attrs if a.get("object_id") == "s"]
    if len(by_name) > 1 or len(by_object) > 1:
        raise ApiError("Atributos state/s repetidos; necessario corrigir manualmente")
    if by_name or by_object:
        if by_name != by_object or any(
            a.get(k) != v for k, v in STATE_ATTRIBUTE.items() for a in by_name
        ):
            raise ApiError("Conflito de mapeamento state/s com atributo existente")
        return list(attrs), False
    return [*attrs, STATE_ATTRIBUTE.copy()], True


def required_commands(spec):
    return [{"name": name, "type": "command"} for name in spec["commands"]]


def ensure_commands(existing, spec):
    commands = [dict(c) for c in existing]
    names = [c.get("name") for c in commands]
    if len(names) != len(set(names)):
        raise ApiError(f"{spec['device_id']}: comandos repetidos no cadastro")
    changed = False
    for command in required_commands(spec):
        if command["name"] in names:
            current = commands[names.index(command["name"])]
            if current.get("type") != "command":
                raise ApiError(f"{spec['device_id']}: comando {command['name']} tem tipo incompativel")
        else:
            commands.append(command)
            names.append(command["name"])
            changed = True
    return commands, changed


def update_body(device, attrs, commands):
    # PUT e uma atualizacao do dispositivo existente, sem DELETE. Preservar
    # campos configuraveis em vez de enviar apenas attributes (e perder commands).
    writable = (
        "device_id", "apikey", "entity_name", "entity_type", "transport", "protocol",
        "endpoint", "timezone", "timestamp", "resource", "expression",
        "attributes", "lazy", "commands", "static_attributes", "internal_attributes",
        "payloadType", "ngsiVersion", "autoprovision", "explicitAttrs",
    )
    payload = {key: device[key] for key in writable if key in device}
    payload["attributes"] = attrs
    payload["commands"] = commands
    return payload


def verify(spec):
    path = "/iot/devices/" + urllib.parse.quote(spec["device_id"], safe="")
    _, result = request("GET", path)
    device = result.get("device", result)
    if not isinstance(device, dict):
        raise ApiError(f"Resposta de verificacao invalida para {spec['device_id']}")
    validate_identity(device, spec)
    attrs, changed = mapped_attributes(device.get("attributes") or [])
    commands, commands_changed = ensure_commands(device.get("commands") or [], spec)
    if changed or commands_changed:
        raise ApiError(f"{spec['device_id']}: state ou comandos ausentes apos atualizacao")
    return device


def ensure_group():
    # Nao altera grupo preexistente da WaterStation. O grupo compartilha a
    # APIKEY pel220 e resource /iot/json entre sensores e atuadores.
    _, result = request("GET", "/iot/services")
    groups = result.get("services", [])
    if not isinstance(groups, list):
        raise ApiError("Resposta /iot/services invalida")
    matches = [group for group in groups if group.get("apikey") == APIKEY]
    if len(matches) > 1:
        raise ApiError("Mais de um grupo IoT Agent com esta APIKEY")
    if matches:
        if matches[0].get("resource") not in (None, RESOURCE):
            raise ApiError("Grupo existente usa resource diferente de /iot/json")
        print("Grupo MQTT existente preservado")
        return
    request("POST", "/iot/services", {"services": [{
        "apikey": APIKEY, "cbroker": CBROKER,
        "entity_type": "Thing", "resource": RESOURCE,
    }]})
    print("Grupo MQTT criado")


def ensure_device(spec, devices):
    device_id = spec["device_id"]
    found = [d for d in devices if d.get("device_id") == device_id]
    collision = [d for d in devices if d.get("entity_name") == spec["entity_name"]
                 and d.get("device_id") != device_id]
    if len(found) > 1 or collision:
        raise ApiError(f"Cadastro duplicado/inconsistente para {device_id}; nenhuma alteracao efetuada")
    if not found:
        new_device = {
            "device_id": device_id, "apikey": APIKEY,
            "entity_name": spec["entity_name"], "entity_type": spec["entity_type"],
            "transport": "MQTT", "attributes": [STATE_ATTRIBUTE.copy()],
            "commands": required_commands(spec),
        }
        request("POST", "/iot/devices", {"devices": [new_device]})
        verify(spec)
        print(f"{device_id}: criado com state e comandos {', '.join(spec['commands'])}")
        return

    # GET individual pode incluir dados adicionais omitidos pela listagem.
    path = "/iot/devices/" + urllib.parse.quote(device_id, safe="")
    _, result = request("GET", path)
    original = result.get("device", result)
    validate_identity(original, spec)
    attrs, attrs_changed = mapped_attributes(original.get("attributes") or [])
    commands, commands_changed = ensure_commands(original.get("commands") or [], spec)
    if not (attrs_changed or commands_changed):
        print(f"{device_id}: cadastro ja atualizado; sem POST/PUT")
        return

    payload = update_body(original, attrs, commands)
    request("PUT", path, payload)
    current = verify(spec)
    for command in original.get("commands") or []:
        if command not in (current.get("commands") or []):
            raise ApiError(f"{device_id}: um comando anterior nao foi preservado")
    print(f"{device_id}: atualizado in-place com state; comandos preservados")


def main():
    # Conferir conflitos de todos os 3 dispositivos ANTES de realizar PUT/POST.
    devices = all_devices()
    for spec in SPECS:
        found = [d for d in devices if d.get("device_id") == spec["device_id"]]
        collision = [d for d in devices if d.get("entity_name") == spec["entity_name"]
                     and d.get("device_id") != spec["device_id"]]
        if len(found) > 1 or collision:
            raise ApiError(f"Dispositivo/entidade duplicado para {spec['device_id']}; abortando")
        if found:
            validate_identity(found[0], spec)
    ensure_group()
    for spec in SPECS:
        ensure_device(spec, devices)
    print("Provisionamento concluido (WaterStation nao alterada)")


if __name__ == "__main__":
    try:
        main()
    except ApiError as error:
        print(f"ERRO: {error}", file=sys.stderr)
        sys.exit(1)
