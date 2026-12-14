"""ESP32 Motor Commander simulada em container.

Recebe comandos do FIWARE IoT Agent JSON por MQTT, encaminha para os
atuadores via HTTP POST /execute e devolve resultado em /cmdexe.
Os atuadores devem implementar /execute (nao /manual, que geraria loop).
"""
import json
import logging
import os
import signal
import threading
import time
from urllib import request, error

import paho.mqtt.client as mqtt

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
log = logging.getLogger('motor-commander')

APIKEY = os.getenv('APIKEY', 'pel220')
BROKER = os.getenv('MQTT_HOST', 'mosquitto')
PORT = int(os.getenv('MQTT_PORT', '1883'))
DEVICE_ID = os.getenv('DEVICE_ID', 'motor001')
HTTP_TIMEOUT = float(os.getenv('ACTUATOR_TIMEOUT', '5'))
EXECUTE_TOKEN = os.getenv('EXECUTE_TOKEN', '')  # Opcional; igual ao dos controladores.

# IoT Agent MQTT command protocol: /<apikey>/<device_id>/cmd
COMMAND_TOPIC = f'/{APIKEY}/{DEVICE_ID}/cmd'
RESULT_TOPIC = f'/json/{APIKEY}/{DEVICE_ID}/cmdexe'

# Para cada atuador, use um device_id distinto no IoT Agent.
# Este gateway escuta os tres device IDs, caso estejam provisionados.
ACTUATORS = {
    os.getenv('AERATOR_DEVICE_ID', 'aerator001'): {
        'name': 'aerator', 'url': os.getenv('AERATOR_URL', 'http://aerator-controller:5001/execute'),
        'commands': {'on', 'off'}},
    os.getenv('PUMP_DEVICE_ID', 'pump001'): {
        'name': 'waterPump', 'url': os.getenv('PUMP_URL', 'http://water-pump-controller:5002/execute'),
        'commands': {'on', 'off'}},
    os.getenv('FEEDER_DEVICE_ID', 'feeder001'): {
        'name': 'feeder', 'url': os.getenv('FEEDER_URL', 'http://feeder-controller:5003/execute'),
        'commands': {'open', 'close', 'closed'}},
}
stop = threading.Event()


def execute(device_id, command, value):
    actuator = ACTUATORS[device_id]
    if command not in actuator['commands']:
        return 'ERROR - unsupported command'
    body = json.dumps({'command': command, 'value': value,
                       'deviceId': device_id, 'source': 'motor-commander'}).encode()
    req = request.Request(actuator['url'], data=body, method='POST',
                          headers={'Content-Type': 'application/json',
                                   **({'X-Control-Token': EXECUTE_TOKEN} if EXECUTE_TOKEN else {})})
    try:
        with request.urlopen(req, timeout=HTTP_TIMEOUT) as response:
            result = json.load(response)
            if response.status // 100 != 2 or not result.get('ok', False):
                return 'ERROR - actuator rejected command'
            return 'OK - command executed'
    except (error.URLError, TimeoutError, ValueError) as exc:
        log.error('Actuator %s failed: %s', actuator['name'], exc)
        return 'ERROR - actuator unavailable'


def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code != 0:
        log.error('MQTT connection rejected: %s', reason_code)
        return
    for device_id in ACTUATORS:
        topic = f'/{APIKEY}/{device_id}/cmd'
        client.subscribe(topic, qos=1)
        log.info('Listening %s', topic)


def on_message(client, userdata, message):
    parts = message.topic.strip('/').split('/')
    if len(parts) != 3 or parts[0] != APIKEY or parts[2] != 'cmd':
        return
    device_id = parts[1]
    if device_id not in ACTUATORS:
        return
    try:
        commands = json.loads(message.payload.decode('utf-8'))
        if not isinstance(commands, dict):
            raise ValueError('Expected JSON object')
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
        log.warning('Invalid command payload on %s', message.topic)
        return
    for command, value in commands.items():
        result = execute(device_id, command, value)
        topic = f'/json/{APIKEY}/{device_id}/cmdexe'
        payload = json.dumps({command: result})
        info = client.publish(topic, payload, qos=1)
        log.info('Command %s/%s => %s; published %s (rc=%s)',
                 device_id, command, result, topic, info.rc)


def main():
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                         client_id=f'motor-commander-{DEVICE_ID}')
    client.on_connect = on_connect
    client.on_message = on_message
    client.reconnect_delay_set(min_delay=1, max_delay=30)
    client.connect_async(BROKER, PORT, keepalive=60)
    client.loop_start()
    def shutdown(*_):
        stop.set()
    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    try:
        while not stop.wait(1):
            pass
    finally:
        client.disconnect()
        client.loop_stop()


if __name__ == '__main__':
    main()
