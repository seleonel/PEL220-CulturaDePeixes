"""Aerador: API de encaminhamento ao Twin e execução local da ESP32.

Somente o Gêmeo Digital emite comandos ao Orion. /execute NÃO reenvia
comandos; representa o relé do aerador no ambiente simulado.
"""
import hmac
import json
import os
import threading
import urllib.error
import urllib.request
from collections import deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TWIN_URL = os.getenv('DIGITAL_TWIN_URL', 'http://digital-twin:8010').rstrip('/')
TOKEN = os.getenv('CONTROL_TOKEN', '')
EXECUTE_TOKEN = os.getenv('EXECUTE_TOKEN', '')  # Opcional: configurar também na ESP32.
PORT = int(os.getenv('PORT', '5001'))
DEVICE_ID = os.getenv('AERATOR_DEVICE_ID', 'aerator001')
AERATOR_ID = os.getenv('AERATOR_ID', 'urn:ngsi-ld:Aerator:A001')
MAX_MANUAL_SECONDS = int(os.getenv('MAX_MANUAL_SECONDS', '86400'))
lock = threading.RLock()
state = {'relay': 'off', 'lastOxygen': None, 'executions': 0, 'lastExecution': None}
history = deque(maxlen=30)


def utcnow():
    return datetime.now(timezone.utc).isoformat()


def forward(path, payload):
    """Propaga resultado/erro do Twin; nunca tenta fallback no Orion."""
    request = urllib.request.Request(TWIN_URL + path, data=json.dumps(payload).encode(), method='POST',
                                     headers={'Content-Type': 'application/json', 'X-Control-Token': TOKEN})
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            code, raw = response.status, response.read(16384)
    except urllib.error.HTTPError as exc:
        code, raw = exc.code, exc.read(16384)
    except (OSError, TimeoutError) as exc:
        return 503, {'error': 'digital_twin_unavailable', 'detail': str(exc)}
    try:
        body = json.loads(raw) if raw else {}
    except (ValueError, UnicodeDecodeError):
        return 502, {'error': 'invalid_digital_twin_response', 'upstreamStatus': code}
    return code, body


def manual_payload(body):
    if body.get('command') not in ('on', 'off'):
        raise ValueError('command deve ser on ou off')
    duration = body.get('durationSeconds', 300)
    if type(duration) is not int or not 1 <= duration <= MAX_MANUAL_SECONDS:
        raise ValueError(f'durationSeconds deve ser inteiro entre 1 e {MAX_MANUAL_SECONDS}')
    result = {'actuator': 'aerator', 'command': body['command'], 'durationSeconds': duration}
    if 'requestId' in body:
        rid = body['requestId']
        if not isinstance(rid, str) or not 1 <= len(rid) <= 100:
            raise ValueError('requestId deve ser texto de 1 a 100 caracteres')
        result['requestId'] = rid
    return result


def execute(body):
    """Simula relé; não faz HTTP/MQTT nem registra novo comando no Orion."""
    if body.get('source') != 'motor-commander':
        raise ValueError('source deve ser motor-commander')
    if body.get('deviceId') != DEVICE_ID:
        raise ValueError('deviceId não pertence ao aerador')
    command = body.get('command')
    if command not in ('on', 'off'):
        raise ValueError('command deve ser on ou off')
    with lock:
        changed = state['relay'] != command
        state['relay'] = command
        if changed:
            state['executions'] += 1
        event = {'timestamp': utcnow(), 'command': command, 'deviceId': DEVICE_ID,
                 'source': 'motor-commander', 'changed': changed}
        state['lastExecution'] = event
        history.appendleft(event)
        return {'ok': True, 'executed': True, 'simulated': True, 'command': command,
                'state': state['relay'], 'changed': changed}


class Handler(BaseHTTPRequestHandler):
    def respond(self, status, body):
        raw = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def read_json(self):
        size = int(self.headers.get('Content-Length', '0'))
        if not 0 <= size <= 65536:
            raise ValueError('tamanho de payload inválido')
        body = json.loads(self.rfile.read(size) or b'{}')
        if not isinstance(body, dict):
            raise ValueError('JSON deve ser objeto')
        return body

    def authorized(self, secret):
        return bool(secret) and hmac.compare_digest(self.headers.get('X-Control-Token', ''), secret)

    def do_GET(self):
        if self.path not in ('/health', '/status'):
            return self.respond(404, {'error': 'not_found'})
        if self.path == '/health':
            return self.respond(200, {'ok': True})
        with lock:
            return self.respond(200, {'actuator': 'aerator', 'entityId': AERATOR_ID,
                                      'controlAuthority': 'digital-twin', **state,
                                      'history': list(history)[:10]})

    def do_POST(self):
        if self.path not in ('/notify', '/manual', '/auto', '/execute'):
            return self.respond(404, {'error': 'not_found'})
        if self.path in ('/manual', '/auto'):
            if not TOKEN:
                return self.respond(503, {'error': 'CONTROL_TOKEN_not_configured'})
            if not self.authorized(TOKEN):
                return self.respond(401, {'error': 'unauthorized'})
        if self.path == '/execute' and EXECUTE_TOKEN and not self.authorized(EXECUTE_TOKEN):
            return self.respond(401, {'error': 'unauthorized_execute'})
        try:
            body = self.read_json()
            if self.path == '/manual':
                code, result = forward('/manual', manual_payload(body))
                return self.respond(code, result)
            if self.path == '/auto':
                code, result = forward('/auto', {'actuator': 'aerator'})
                return self.respond(code, result)
            if self.path == '/execute':
                return self.respond(200, execute(body))
            # Notificações legadas: somente observação, sem decisão nem PATCH.
            entities = body.get('data', [])
            if not isinstance(entities, list):
                raise ValueError('data deve ser lista')
            with lock:
                for entity in entities:
                    if not isinstance(entity, dict) or entity.get('id') != 'urn:ngsi-ld:WaterStation:WS001':
                        continue
                    oxygen = entity.get('oxygenLevel')
                    oxygen = oxygen.get('value') if isinstance(oxygen, dict) else oxygen
                    if type(oxygen) in (float, int) and 0 <= oxygen <= 30:
                        state['lastOxygen'] = oxygen
            return self.respond(200, {'received': True, 'controlAuthority': 'digital-twin'})
        except (ValueError, TypeError, UnicodeDecodeError) as exc:
            return self.respond(422 if self.path in ('/manual', '/execute') else 400,
                                {'error': 'invalid_request', 'detail': str(exc)})

    def log_message(self, fmt, *args):
        print('[aerator]', fmt % args, flush=True)


if __name__ == '__main__':
    print(f'[aerator] :{PORT}; controle pelo Twin, /execute só simula relé', flush=True)
    ThreadingHTTPServer(('0.0.0.0', PORT), Handler).serve_forever()
