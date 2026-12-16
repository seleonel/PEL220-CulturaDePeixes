#!/usr/bin/env python3
"""Cria histórico Cygnus da WaterStation e três atuadores, sem duplicar inscrição.

Não usa Content-Type em GET e preserva subscrições existentes e banco de dados.
"""
import json
import os
import time
import urllib.error
import urllib.request

ORION = os.getenv('ORION_URL', 'http://orion:1026').rstrip('/')
SERVICE = os.getenv('FIWARE_SERVICE', 'piscicultura')
SERVICEPATH = os.getenv('FIWARE_SERVICEPATH', '/tanque01')
CYGNUS_URL = os.getenv('CYGNUS_NOTIFY_URL', 'http://cygnus:5050/notify')
TIMEOUT = float(os.getenv('HTTP_TIMEOUT', '5'))
RETRIES = int(os.getenv('ORION_RETRIES', '45'))
ENTITIES = (
    ('WaterStation', 'urn:ngsi-ld:WaterStation:WS001', ('waterTemperature', 'oxygenLevel', 'phLevel', 'salinityLevel')),
    ('Aerator', 'urn:ngsi-ld:Aerator:A001', ('state', 'on_status', 'on_info', 'off_status', 'off_info')),
    ('WaterPump', 'urn:ngsi-ld:WaterPump:P001', ('state', 'on_status', 'on_info', 'off_status', 'off_info')),
    ('Feeder', 'urn:ngsi-ld:Feeder:F001', ('state', 'open_status', 'open_info', 'closed_status', 'closed_info')),
)


def request(method, path, body=None):
    headers = {'fiware-service': SERVICE, 'fiware-servicepath': SERVICEPATH, 'Accept': 'application/json'}
    data = None
    if body is not None:
        headers['Content-Type'] = 'application/json'
        data = json.dumps(body).encode()
    req = urllib.request.Request(ORION + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw.strip() else None
    except urllib.error.HTTPError as error:
        msg = error.read(1200).decode('utf-8', 'replace')
        raise RuntimeError(f'Orion {method} {path}: HTTP {error.code}: {msg}') from error


def subscriptions():
    result = []
    offset = 0
    while True:
        _, page = request('GET', f'/v2/subscriptions?limit=100&offset={offset}')
        if not isinstance(page, list):
            raise ValueError('Orion não devolveu lista de subscrições')
        result.extend(page)
        if len(page) < 100:
            return result
        offset += len(page)


def matches(sub, entity_type, entity_id):
    if sub.get('notification', {}).get('http', {}).get('url') != CYGNUS_URL:
        return False
    entries = sub.get('subject', {}).get('entities', [])
    return any(e.get('type') == entity_type and e.get('id') == entity_id for e in entries)


def definition(entity_type, entity_id, attributes):
    attrs = list(attributes)
    return {
        'description': f'Historico {entity_type} {entity_id} para Cygnus',
        'subject': {'entities': [{'id': entity_id, 'type': entity_type}], 'condition': {'attrs': attrs}},
        'notification': {'http': {'url': CYGNUS_URL}, 'attrs': attrs, 'attrsFormat': 'normalized'},
    }


def main():
    for attempt in range(RETRIES):
        try:
            existing = subscriptions()
            break
        except (OSError, RuntimeError) as exc:
            if isinstance(exc, RuntimeError) and 'HTTP 400:' in str(exc):
                raise
            print(f'Aguardando Orion ({attempt + 1}/{RETRIES}): {exc}', flush=True)
            if attempt + 1 == RETRIES:
                raise RuntimeError('Orion indisponível; nenhuma subscrição foi criada') from exc
            time.sleep(2)
    for entity_type, entity_id, attrs in ENTITIES:
        found = [s for s in existing if matches(s, entity_type, entity_id)]
        if found:
            covered = set().union(*(set(s.get('notification', {}).get('attrs', [])) for s in found))
            missing = set(attrs) - covered
            if missing:
                # Subscrição parcial antiga: cria somente a inscrição faltante;
                # a antiga permanece intacta para não perder o histórico.
                code, _ = request('POST', '/v2/subscriptions',
                                  definition(entity_type, entity_id, sorted(missing)))
                if code != 201:
                    raise RuntimeError(f'Falha inscrição complementar {entity_type}: HTTP {code}')
                print(f'{entity_type}: histórico complementar criado: {sorted(missing)}', flush=True)
                continue
            print(f'{entity_type}: subscrição Cygnus existente preservada ({len(found)})', flush=True)
            continue
        sub = definition(entity_type, entity_id, attrs)
        code, _ = request('POST', '/v2/subscriptions', sub)
        if code != 201:
            raise RuntimeError(f'Falha inscrição {entity_type}: HTTP {code}')
        print(f'{entity_type}: subscrição Cygnus criada', flush=True)
    print('Provisionamento histórico concluído', flush=True)


if __name__ == '__main__':
    main()
