"""Provisionamento idempotente da WaterStation WS001 no FIWARE IoT Agent JSON.
Nao apaga cadastros nem altera diretamente o MongoDB.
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
DEVICE_ID = os.getenv('DEVICE_ID', 'ws001')
ENTITY_ID = f'urn:ngsi-ld:WaterStation:{DEVICE_ID.upper()}'
HEADERS = {'Content-Type': 'application/json', 'fiware-service': SERVICE,
           'fiware-servicepath': PATH}
ATTRS = [
    {'object_id': 't', 'name': 'waterTemperature', 'type': 'Number'},
    {'object_id': 'o', 'name': 'oxygenLevel', 'type': 'Number'},
    {'object_id': 'p', 'name': 'phLevel', 'type': 'Number'},
    {'object_id': 's', 'name': 'salinityLevel', 'type': 'Number'},
]


def call(method, path, body=None):
    data = json.dumps(body).encode('utf-8') if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, headers=HEADERS, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            raw = resp.read().decode('utf-8')
            return resp.status, json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode('utf-8')
        try:
            parsed = json.loads(raw)
        except ValueError:
            parsed = {'message': raw}
        return exc.code, parsed


def fail(message):
    raise SystemExit(message)


def wait_for_agent():
    for _ in range(45):
        try:
            status, _ = call('GET', '/iot/about')
            if status == 200:
                return
        except (OSError, TimeoutError):
            pass
        time.sleep(2)
    fail('IoT Agent indisponivel apos 90 segundos')


def ensure_group():
    status, response = call('GET', '/iot/services')
    if status != 200:
        fail(f'Erro consultando grupos: HTTP {status} {response}')
    groups = response.get('services', [])
    matching = [g for g in groups if g.get('apikey') == APIKEY]
    if len(matching) > 1:
        fail('Mais de um grupo com a APIKEY informada; corrija manualmente')
    if matching:
        g = matching[0]
        if g.get('resource') != '/iot/json' or g.get('entity_type') != 'WaterStation':
            fail(f'Grupo existente incompativel: {g}')
        print('Grupo ja provisionado corretamente', flush=True)
        return
    payload = {'services': [{'apikey': APIKEY, 'cbroker': 'http://orion:1026',
                             'entity_type': 'WaterStation', 'resource': '/iot/json'}]}
    status, response = call('POST', '/iot/services', payload)
    if status not in (200, 201):
        fail(f'Falha criando grupo: HTTP {status} {response}')
    print('Grupo criado', flush=True)


def ensure_device():
    status, response = call('GET', '/iot/devices')
    if status != 200:
        fail(f'Erro consultando dispositivos: HTTP {status} {response}')
    devices = [d for d in response.get('devices', []) if d.get('device_id') == DEVICE_ID]
    if len(devices) > 1:
        fail('Duplicidade ws001 detectada. Pare esp32-sensors e remova somente WaterStation:ws001 antes de executar novamente.')
    if devices:
        d = devices[0]
        actual = {(a.get('object_id'), a.get('name'), a.get('type'))
                  for a in d.get('attributes', [])}
        expected = {(a['object_id'], a['name'], a['type']) for a in ATTRS}
        if (d.get('entity_name') != ENTITY_ID or d.get('entity_type') != 'WaterStation'
                or d.get('transport') != 'MQTT' or actual != expected
                or d.get('apikey') not in (None, APIKEY)):
            fail(f'Cadastro existente incompativel: {d}')
        print(f'Dispositivo {DEVICE_ID} ja cadastrado corretamente; nenhuma alteracao', flush=True)
        return
    payload = {'devices': [{'device_id': DEVICE_ID, 'apikey': APIKEY,
                            'entity_name': ENTITY_ID, 'entity_type': 'WaterStation',
                            'transport': 'MQTT', 'attributes': ATTRS}]}
    status, response = call('POST', '/iot/devices', payload)
    if status not in (200, 201):
        fail(f'Falha criando dispositivo: HTTP {status} {response}')
    print(f'Dispositivo {DEVICE_ID} criado corretamente', flush=True)


if __name__ == '__main__':
    wait_for_agent()
    ensure_group()
    ensure_device()
    print('Provisionamento concluido com sucesso', flush=True)
