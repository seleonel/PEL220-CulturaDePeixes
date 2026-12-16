"""Idempotent Orion NGSI-v2 history subscriptions for sensors and actuators."""
import json
import os
import time
import urllib.error
import urllib.request

BASE = os.getenv('ORION_URL', 'http://orion:1026').rstrip('/')
CYGNUS = os.getenv('CYGNUS_NOTIFY_URL', 'http://cygnus:5050/notify')
HEADERS = {'fiware-service': os.getenv('FIWARE_SERVICE', 'piscicultura'),
           'fiware-servicepath': os.getenv('FIWARE_SERVICEPATH', '/tanque01')}

SPECS = [
    ('Historico WaterStation WS001 para Cygnus',
     [{'id': 'urn:ngsi-ld:WaterStation:WS001', 'type': 'WaterStation'}],
     ['waterTemperature', 'oxygenLevel', 'phLevel', 'salinityLevel']),
    ('Historico dos atuadores para Cygnus',
     [{'id': 'urn:ngsi-ld:Aerator:A001', 'type': 'Aerator'},
      {'id': 'urn:ngsi-ld:WaterPump:P001', 'type': 'WaterPump'},
      {'id': 'urn:ngsi-ld:Feeder:F001', 'type': 'Feeder'}],
     ['state', 'on_status', 'on_info', 'off_status', 'off_info',
      'open_status', 'open_info', 'closed_status', 'closed_info']),
]


def call(method, path, body=None):
    headers = dict(HEADERS)
    if body is not None:
        headers['Content-Type'] = 'application/json'
    req = urllib.request.Request(BASE + path, method=method, headers=headers,
        data=json.dumps(body).encode() if body is not None else None)
    with urllib.request.urlopen(req, timeout=6) as resp:
        raw = resp.read().decode()
        return resp.status, json.loads(raw) if raw.strip() else {}


def wait_for_orion():
    # /v2/entities is a known valid endpoint in this deployment. Do not
    # probe /version: a 404 there is not evidence Orion is unavailable.
    for attempt in range(45):
        try:
            status, _ = call('GET', '/v2/entities')
            if status == 200:
                return
        except (OSError, urllib.error.HTTPError) as exc:
            print(f'Waiting for Orion ({attempt + 1}/45): {exc}', flush=True)
        time.sleep(2)
    raise SystemExit('Orion did not respond to GET /v2/entities after 90 seconds')


def subscriptions():
    result = []
    offset = 0
    while True:
        status, page = call('GET', f'/v2/subscriptions?limit=100&offset={offset}')
        if status != 200 or not isinstance(page, list):
            raise RuntimeError('Unexpected subscriptions response')
        result.extend(page)
        if len(page) < 100:
            return result
        offset += 100


def spec_body(description, entities, attrs):
    return {'description': description,
            'subject': {'entities': entities, 'condition': {'attrs': attrs}},
            'notification': {'http': {'url': CYGNUS}, 'attrs': attrs,
                             'attrsFormat': 'normalized'}}


def equivalent(existing, expected):
    a, b = existing.get('subject', {}), expected['subject']
    x, y = existing.get('notification', {}), expected['notification']
    return (set((e.get('id'), e.get('type')) for e in a.get('entities', [])) ==
            set((e['id'], e['type']) for e in b['entities']) and
            set(a.get('condition', {}).get('attrs', [])) == set(b['condition']['attrs']) and
            set(x.get('attrs', [])) == set(y['attrs']) and
            x.get('attrsFormat') == 'normalized' and
            x.get('http', {}).get('url') == CYGNUS)


def main():
    wait_for_orion()
    for description, entities, attrs in SPECS:
        desired = spec_body(description, entities, attrs)
        found = [s for s in subscriptions() if s.get('description') == description]
        if len(found) > 1:
            raise SystemExit(f'Duplicate subscriptions: {description}')
        if found:
            if not equivalent(found[0], desired) or found[0].get('status') != 'active':
                raise SystemExit(f'Existing subscription incompatible: {description}')
            print(f'Already configured: {description}', flush=True)
            continue
        status, _ = call('POST', '/v2/subscriptions', desired)
        if status != 201:
            raise RuntimeError(f'Create failed: {description}: HTTP {status}')
        print(f'Created: {description}', flush=True)
    print('History subscriptions ready', flush=True)


if __name__ == '__main__':
    main()
