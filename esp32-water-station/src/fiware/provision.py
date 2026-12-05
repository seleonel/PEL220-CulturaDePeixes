"""Provisiona grupo e WaterStation WS001 no IoT Agent JSON (NGSI v2)."""
import json
import os
import time
import urllib.error
import urllib.request

base = os.getenv('IOTA_URL', 'http://iot-agent:4041').rstrip('/')
service = os.getenv('FIWARE_SERVICE', 'piscicultura')
path = os.getenv('FIWARE_SERVICEPATH', '/tanque01')
apikey = os.getenv('APIKEY', 'pel220')
device = os.getenv('DEVICE_ID', 'ws001')
headers = {'Content-Type': 'application/json', 'fiware-service': service,
           'fiware-servicepath': path}


def request(method, endpoint, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + endpoint, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, resp.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode()


for attempt in range(45):
    try:
        status, _ = request('GET', '/iot/about')
        if status == 200:
            break
    except (OSError, TimeoutError):
        pass
    time.sleep(2)
else:
    raise SystemExit('IoT Agent nao respondeu em 90 segundos')

group = {'services': [{'apikey': apikey, 'cbroker': 'http://orion:1026',
                       'entity_type': 'WaterStation', 'resource': '/iot/json'}]}
status, body = request('POST', '/iot/services', group)
if status not in (200, 201, 409):
    raise SystemExit(f'Erro provisionando grupo: {status} {body}')
print('Grupo:', status, body, flush=True)

payload = {'devices': [{
    'device_id': device,
    'entity_name': 'urn:ngsi-ld:WaterStation:WS001',
    'entity_type': 'WaterStation',
    'transport': 'MQTT',
    'attributes': [
        {'object_id': 't', 'name': 'waterTemperature', 'type': 'Number'},
        {'object_id': 'o', 'name': 'oxygenLevel', 'type': 'Number'},
        {'object_id': 'p', 'name': 'phLevel', 'type': 'Number'},
        {'object_id': 's', 'name': 'salinityLevel', 'type': 'Number'},
    ],
}]}
status, body = request('POST', '/iot/devices', payload)
if status not in (200, 201, 409):
    raise SystemExit(f'Erro provisionando dispositivo: {status} {body}')
print('WaterStation:', status, body, flush=True)
