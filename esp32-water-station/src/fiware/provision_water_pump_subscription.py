"""Create one Orion subscription for WaterStation waterLevel updates."""
import json
import os
import time
import urllib.error
import urllib.request

ORION = os.getenv('ORION', 'http://orion:1026').rstrip('/')
headers = {'Content-Type': 'application/json', 'fiware-service': os.getenv('SERVICE', 'piscicultura'),
           'fiware-servicepath': os.getenv('SERVICEPATH', '/tanque01')}
description = 'WaterPump P001 automatic level controller'
body = {
    'description': description,
    'subject': {'entities': [{'id': 'urn:ngsi-ld:WaterStation:WS001', 'type': 'WaterStation'}],
                'condition': {'attrs': ['waterLevel']}},
    'notification': {'http': {'url': 'http://water-pump-controller:5002/notify'},
                     'attrs': ['waterLevel'], 'attrsFormat': 'keyValues'}
}

def call(method, path, payload=None):
    request = urllib.request.Request(ORION + path, method=method, headers=headers,
        data=json.dumps(payload).encode() if payload else None)
    with urllib.request.urlopen(request, timeout=5) as response:
        return response.status, response.read().decode()

for _ in range(45):
    try:
        _, content = call('GET', '/v2/subscriptions?limit=100')
        if any(sub.get('description') == description for sub in json.loads(content)):
            print('WaterPump subscription already exists', flush=True)
            break
        status, _ = call('POST', '/v2/subscriptions', body)
        print('WaterPump subscription created:', status, flush=True)
        break
    except (OSError, urllib.error.HTTPError) as error:
        print('Waiting for Orion:', error, flush=True)
        time.sleep(2)
else:
    raise SystemExit('Could not create WaterPump subscription')
