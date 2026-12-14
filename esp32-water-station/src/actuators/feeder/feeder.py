"""Alimentador simulado, subordinado ao Gêmeo Digital.

/manual e /auto encaminham ao Twin; /execute somente aplica o comando vindo
pela ESP32 Motor Commander, sem emitir comandos para Orion/MQTT/Twin.
A quantidade é uma propriedade da simulação local: o Twin atual NÃO
transporta gramas no comando 'open'. Nunca confirmar dosagem configurada
na API manual como se ela tivesse sido encaminhada ao dispositivo.
"""
import hmac
import json
import os
import threading
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TWIN_URL = os.getenv('DIGITAL_TWIN_URL', 'http://digital-twin:8010').rstrip('/')
TOKEN = os.getenv('CONTROL_TOKEN', '')
EXECUTE_TOKEN = os.getenv('EXECUTE_TOKEN', '')
PORT = int(os.getenv('PORT', '5003'))
ENTITY = os.getenv('FEEDER_ID', 'urn:ngsi-ld:Feeder:F001')
DEVICE_ID = os.getenv('FEEDER_DEVICE_ID', 'feeder001')
FISH_COUNT = int(os.getenv('FISH_COUNT', '100'))
AVERAGE_WEIGHT_G = float(os.getenv('AVERAGE_WEIGHT_G', '300'))
RATION_PERCENT = float(os.getenv('RATION_PERCENT', '1.8'))
FEEDINGS_PER_DAY = int(os.getenv('FEEDINGS_PER_DAY', '2'))
FEED_CAPACITY_G = float(os.getenv('FEED_CAPACITY_G', '10000'))
MAX_PORTION_G = float(os.getenv('MAX_PORTION_G', '1000'))
MAX_MANUAL_SECONDS = int(os.getenv('MAX_MANUAL_SECONDS', '86400'))
PHYSICS_URL = os.getenv('PHYSICS_URL', '')

if not (FISH_COUNT > 0 and AVERAGE_WEIGHT_G > 0 and 0 < RATION_PERCENT <= 10
        and 1 <= FEEDINGS_PER_DAY <= 12 and FEED_CAPACITY_G > 0 and MAX_PORTION_G > 0):
    raise ValueError('Invalid feeder settings')

lock = threading.RLock()
state = {'gate': 'close', 'foodRemainingG': FEED_CAPACITY_G, 'lastFeed': None,
         'events': [], 'executions': 0, 'lastExecution': None}
# Evita contabilizar duas vezes a MESMA entrega quando houver id no payload.
seen = {}


def utcnow():
    return datetime.now(timezone.utc).isoformat()


def daily_ration_g():
    return FISH_COUNT * AVERAGE_WEIGHT_G * RATION_PERCENT / 100


def default_portion_g():
    return daily_ration_g() / FEEDINGS_PER_DAY


def forward(path, payload):
    req = urllib.request.Request(TWIN_URL + path, json.dumps(payload).encode(), method='POST',
                                 headers={'Content-Type': 'application/json', 'X-Control-Token': TOKEN})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            code, raw = r.status, r.read(16384)
    except urllib.error.HTTPError as exc:
        code, raw = exc.code, exc.read(16384)
    except (OSError, TimeoutError) as exc:
        return 503, {'error': 'digital_twin_unavailable', 'detail': str(exc)}
    try:
        return code, json.loads(raw) if raw else {}
    except (ValueError, UnicodeDecodeError):
        return 502, {'error': 'invalid_digital_twin_response', 'upstreamStatus': code}


def manual_payload(body):
    if 'grams' in body or 'value' in body:
        raise ValueError('O Twin não transporta gramas; use command open/close sem grams')
    command = body.get('command', 'open')
    if command not in ('open', 'close'):
        raise ValueError('command deve ser open ou close')
    duration = body.get('durationSeconds', 300)
    if type(duration) is not int or not 1 <= duration <= MAX_MANUAL_SECONDS:
        raise ValueError(f'durationSeconds deve ser inteiro entre 1 e {MAX_MANUAL_SECONDS}')
    payload = {'actuator': 'feeder', 'command': command, 'durationSeconds': duration}
    if 'requestId' in body:
        rid = body['requestId']
        if not isinstance(rid, str) or not 1 <= len(rid) <= 100:
            raise ValueError('requestId deve ser texto de 1 a 100 caracteres')
        payload['requestId'] = rid
    return payload


def execute(body):
    """Comando aceito pela ESP32: aplica evento local, sem novo PATCH."""
    if body.get('source') != 'motor-commander':
        raise ValueError('source deve ser motor-commander')
    if body.get('deviceId') != DEVICE_ID:
        raise ValueError('deviceId não pertence ao feeder')
    command = body.get('command')
    # A ESP32 Motor Commander existente anuncia 'closed'; o Twin usa 'close'.
    # São sinônimos somente na borda de EXECUÇÃO, sem gerar novo comando.
    if command == 'closed':
        command = 'close'
    if command not in ('open', 'close'):
        raise ValueError('command deve ser open ou closed (close também aceito)')
    value = body.get('value', '')
    if command == 'close' and value not in ('', None):
        raise ValueError('close não recebe quantidade')
    # Só usar gramas quando o Motor Commander realmente entregar quantidade.
    grams = default_portion_g() if value in ('', None) else value
    if command == 'open' and (type(grams) not in (float, int) or not 0 < grams <= MAX_PORTION_G):
        raise ValueError('porção fora do limite permitido')
    command_id = body.get('commandId')
    if command_id is not None and (not isinstance(command_id, str) or not 1 <= len(command_id) <= 100):
        raise ValueError('commandId inválido')
    with lock:
        if command_id and command_id in seen:
            prior = seen[command_id]
            if prior['command'] != command or prior['value'] != value:
                raise ValueError('commandId reutilizado com parâmetros diferentes')
            return {**prior['result'], 'duplicate': True}
        if command == 'open' and grams > state['foodRemainingG']:
            return {'ok': False, 'executed': False, 'error': 'insufficient_feed'}
        changed = state['gate'] != command
        state['gate'] = command
        state['executions'] += 1
        event = {'timestamp': utcnow(), 'source': 'motor-commander', 'command': command,
                 'feederId': ENTITY, 'deviceId': DEVICE_ID, 'changed': changed}
        if command == 'open':
            event.update({'eventType': 'feed_dispensed_simulated', 'tankId': 'T001',
                          'feedGrams': round(grams, 2)})
            state['foodRemainingG'] -= grams
            state['lastFeed'] = dict(event)
        state['events'] = ([event] + state['events'])[:30]
        state['lastExecution'] = event
        result = {'ok': True, 'executed': True, 'simulated': True, 'command': command,
                  'gate': state['gate'], 'remainingG': round(state['foodRemainingG'], 2), 'event': event}
        if command_id:
            seen[command_id] = {'command': command, 'value': value, 'result': result}
            if len(seen) > 1024:
                seen.pop(next(iter(seen)))
        # Side-effect de física somente após /execute; nunca após /manual.
        # Falha ao notificar não invalida um comando já executado.
        if command == 'open' and PHYSICS_URL:
            try:
                req = urllib.request.Request(PHYSICS_URL, json.dumps(event).encode(), method='POST',
                                             headers={'Content-Type': 'application/json'})
                with urllib.request.urlopen(req, timeout=3) as response:
                    event['physicsNotified'] = 200 <= response.status < 300
            except (OSError, TimeoutError) as exc:
                event['physicsNotified'] = False
                event['physicsError'] = str(exc)
        return result


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, obj):
        raw = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def body(self):
        size = int(self.headers.get('Content-Length', '0'))
        if not 0 <= size <= 65536:
            raise ValueError('tamanho de payload inválido')
        obj = json.loads(self.rfile.read(size) or b'{}')
        if not isinstance(obj, dict):
            raise ValueError('JSON deve ser objeto')
        return obj

    def authorized(self, secret):
        return bool(secret) and hmac.compare_digest(self.headers.get('X-Control-Token', ''), secret)

    def do_GET(self):
        if self.path not in ('/health', '/status'):
            return self.reply(404, {'error': 'not_found'})
        if self.path == '/health':
            return self.reply(200, {'ok': True})
        with lock:
            return self.reply(200, {'actuator': 'feeder', 'entityId': ENTITY,
                 'controlAuthority': 'digital-twin', 'defaultPortionG': round(default_portion_g(), 2),
                 **state})

    def do_POST(self):
        if self.path not in ('/manual', '/auto', '/execute', '/refill', '/pause'):
            return self.reply(404, {'error': 'not_found'})
        if self.path in ('/manual', '/auto', '/refill', '/pause'):
            if not TOKEN:
                return self.reply(503, {'error': 'CONTROL_TOKEN_not_configured'})
            if not self.authorized(TOKEN):
                return self.reply(401, {'error': 'unauthorized'})
        if self.path == '/execute' and EXECUTE_TOKEN and not self.authorized(EXECUTE_TOKEN):
            return self.reply(401, {'error': 'unauthorized_execute'})
        try:
            body = self.body()
            if self.path == '/manual':
                code, result = forward('/manual', manual_payload(body))
                return self.reply(code, result)
            if self.path == '/auto':
                code, result = forward('/auto', {'actuator': 'feeder'})
                return self.reply(code, result)
            if self.path == '/execute':
                result = execute(body)
                return self.reply(200 if result['ok'] else 409, result)
            if self.path == '/pause':
                return self.reply(409, {'error': 'pause_local_desativado',
                                        'detail': 'Solicite /manual ao Twin para suspender o automático'})
            with lock:
                state['foodRemainingG'] = FEED_CAPACITY_G
                return self.reply(200, {'foodRemainingG': state['foodRemainingG']})
        except (ValueError, TypeError, UnicodeDecodeError) as exc:
            return self.reply(422, {'error': 'invalid_request', 'detail': str(exc)})

    def log_message(self, fmt, *args):
        print('[feeder]', fmt % args, flush=True)


if __name__ == '__main__':
    print(f'[feeder] :{PORT}; controle pelo Twin, execuções locais via /execute', flush=True)
    ThreadingHTTPServer(('0.0.0.0', PORT), Handler).serve_forever()
