"""Create Orion subscription for oxygen notifications to aerator controller."""
import json
import os
import time
import urllib.request
import urllib.error

base = os.getenv('ORION', 'http://orion:1026').rstrip('/')
headers = {'Content-Type': 'application/json', 'fiware-service': os.getenv('SERVICE', 'piscicultura'),
           'fiware-servicepath': os.getenv('SERVICEPATH', '/tanque01')}
body = {
    'description': 'Controle automatico do aerador por oxigenio',
    'subject': {'entities': [{'id': 'urn:ngsi-ld:WaterStation:WS001', 'type': 'WaterStation'}],
                'condition': {'attrs': ['oxygenLevel']}},
    'notification': {'http': {'url': 'http://aerator-controller:5001/notify'},
                     'attrs': ['oxygenLevel'], 'attrsFormat': 'keyValues'}
}

def call(method, path, data=None):
    req = urllib.request.Request(base + path, headers=headers, method=method,
                                 data=json.dumps(data).encode() if data else None)
    with urllib.request.urlopen(req, timeout=5) as response:
        return response.status, response.read().decode()

for _ in range(30):
    try:
        _, content = call('GET', '/v2/subscriptions?limit=100')
        existing = json.loads(content)
        if any(item.get('description') == body['description'] for item in existing):
            print('Aerator subscription already exists', flush=True)
            break
        status, _ = call('POST', '/v2/subscriptions', body)
        print('Aerator subscription created:', status, flush=True)
        break
    except (OSError, urllib.error.HTTPError) as error:
        print('Waiting for Orion:', error, flush=True)
        time.sleep(2)
else:
    raise SystemExit('Could not create aerator subscription')
