"""Provisiona Aerator, WaterPump e Feeder no FIWARE IoT Agent JSON.

Idempotente: verifica os dispositivos existentes antes de criar; nao altera
ws001, nao exclui dispositivos e nao modifica diretamente o MongoDB.
"""
import json
import os
import time
import urllib.error
import urllib.request

BASE = os.getenv('IOTA_URL', 'http://iot-agent:4041').rstrip('/')
SERVICE = os.getenv('FIWARE_SERVICE', 'piscicultura')
PATH = os.getenv('FIWARE_SERVICEPATH', '/tanque01')
APIKEY = os.getenv('APIKEY', 'pel220')
HEADERS = {'Content-Type': 'application/json', 'fiware-service': SERVICE,
           'fiware-servicepath': PATH}

DEVICES = [
    {'device_id': 'aerator001', 'entity_name': 'urn:ngsi-ld:Aerator:A001',
     'entity_type': 'Aerator', 'commands': ['on', 'off']},
    {'device_id': 'pump001', 'entity_name': 'urn:ngsi-ld:WaterPump:P001',
     'entity_type': 'WaterPump', 'commands': ['on', 'off']},
    {'device_id': 'feeder001', 'entity_name': 'urn:ngsi-ld:Feeder:F001',
     'entity_type': 'Feeder', 'commands': ['open', 'closed']},
]


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=8) as response:
            raw = response.read().decode()
            return response.status, json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as error:
        raw = error.read().decode()
        try:
            detail = json.loads(raw)
        except ValueError:
            detail = {'message': raw}
        return error.code, detail


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def ensure_agent():
    for _ in range(45):
        try:
            status, _ = call('GET', '/iot/about')
            if status == 200:
                return
        except OSError:
            pass
        time.sleep(2)
    raise SystemExit('IoT Agent nao respondeu em 90 segundos')


def ensure_group():
    status, response = call('GET', '/iot/services')
    require(status == 200, f'Erro consultando grupos: {status} {response}')
    groups = [g for g in response.get('services', []) if g.get('apikey') == APIKEY]
    require(len(groups) == 1, 'Grupo MQTT pel220 deve existir uma unica vez; execute primeiro provision.py da WaterStation')
    require(groups[0].get('resource') == '/iot/json', 'Grupo MQTT usa resource inesperado')
    print('Grupo MQTT existente validado', flush=True)


def normalized_commands(commands):
    return {c.get('name') for c in commands if isinstance(c, dict)}


def ensure_device(spec, existing):
    device_id = spec['device_id']
    found = [d for d in existing if d.get('device_id') == device_id]
    require(len(found) <= 1, f'Dispositivo duplicado: {device_id}; nenhuma alteracao realizada')
    expected = set(spec['commands'])
    if found:
        device = found[0]
        require(device.get('entity_name') == spec['entity_name'] and
                device.get('entity_type') == spec['entity_type'] and
                device.get('transport') == 'MQTT' and
                normalized_commands(device.get('commands', [])) == expected,
                f'Dispositivo existente incompativel: {device_id}: {device}')
        print(f'{device_id}: cadastro existente validado', flush=True)
        return
    payload = {'devices': [{
        'device_id': device_id,
        'apikey': APIKEY,
        'entity_name': spec['entity_name'],
        'entity_type': spec['entity_type'],
        'transport': 'MQTT',
        'commands': [{'name': command, 'type': 'command'} for command in spec['commands']],
    }]}
    status, response = call('POST', '/iot/devices', payload)
    require(status in (200, 201), f'Erro cadastrando {device_id}: HTTP {status} {response}')
    print(f'{device_id}: cadastrado', flush=True)


def main():
    ensure_agent()
    ensure_group()
    status, response = call('GET', '/iot/devices')
    require(status == 200, f'Erro consultando dispositivos: {status} {response}')
    existing = response.get('devices', [])
    for spec in DEVICES:
        ensure_device(spec, existing)
    print('Provisionamento dos tres atuadores concluido', flush=True)


if __name__ == '__main__':
    main()
