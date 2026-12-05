"""WaterStation WS001: gateway logico ESP32 simulado em Python.

Sensores Docker enviam POST /telemetry. O gateway mantem o ultimo valor
por sensor e publica um snapshot MQTT no protocolo JSON do FIWARE.
Nao emula GPIO, firmware ou MicroPython.
"""
import json
import logging
import os
import threading
import time
from datetime import datetime, timezone
from typing import Any

import paho.mqtt.client as mqtt
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
log = logging.getLogger('waterstation')

DEVICE_ID = os.getenv('DEVICE_ID', 'ws001')
APIKEY = os.getenv('APIKEY', 'pel220')
MQTT_HOST = os.getenv('MQTT_HOST', 'mosquitto')
MQTT_PORT = int(os.getenv('MQTT_PORT', '1883'))
PUBLISH_INTERVAL = float(os.getenv('PUBLISH_INTERVAL', '5'))
MAX_AGE_SECONDS = float(os.getenv('MAX_AGE_SECONDS', '30'))
TOPIC = f'/json/{APIKEY}/{DEVICE_ID}/attrs'

# Mapeamento provisório: ajuste os atributos no provisionamento do IoT Agent.
SENSORS = {
    'temperature': ('t', 'waterTemperature', 'C', -10.0, 80.0),
    'oxygen': ('o', 'oxygenLevel', 'mg/L', 0.0, 30.0),
    'ph': ('p', 'phLevel', 'pH', 0.0, 14.0),
    'salinity': ('s', 'salinityLevel', 'PSU', 0.0, 50.0),
}

class Measurement(BaseModel):
    sensor: str = Field(description='temperature, oxygen, ph, salinity')
    value: float
    tankId: str = 'T001'
    sensorId: str | None = None

app = FastAPI(title='ESP32 WaterStation WS001 - Simulated Gateway')
lock = threading.Lock()
latest: dict[str, dict[str, Any]] = {}
connected = threading.Event()


def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code == 0:
        connected.set()
        log.info('MQTT connected to %s:%s', MQTT_HOST, MQTT_PORT)
    else:
        connected.clear()
        log.warning('MQTT connect rejected: %s', reason_code)


def on_disconnect(client, userdata, disconnect_flags, reason_code, properties):
    connected.clear()
    log.warning('MQTT disconnected: %s', reason_code)


client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f'{DEVICE_ID}-gateway')
client.on_connect = on_connect
client.on_disconnect = on_disconnect


@app.on_event('startup')
def startup():
    client.connect_async(MQTT_HOST, MQTT_PORT, keepalive=60)
    client.loop_start()
    threading.Thread(target=publisher, daemon=True, name='mqtt-publisher').start()


@app.on_event('shutdown')
def shutdown():
    client.disconnect()
    client.loop_stop()


@app.get('/health')
def health():
    return {'deviceId': DEVICE_ID, 'mqttConnected': connected.is_set(),
            'knownSensors': list(latest)}


@app.get('/telemetry')
def get_telemetry():
    with lock:
        return {'deviceId': DEVICE_ID, 'measurements': dict(latest)}


@app.post('/telemetry', status_code=202)
def receive(data: Measurement):
    name = data.sensor.lower().strip()
    if name not in SENSORS:
        raise HTTPException(422, detail=f'Unknown sensor: {name}')
    _, _, unit, minimum, maximum = SENSORS[name]
    if not minimum <= data.value <= maximum:
        raise HTTPException(422, detail=f'{name} outside valid range')
    if data.tankId != 'T001':
        raise HTTPException(422, detail='This gateway is assigned to tank T001')
    with lock:
        latest[name] = {'value': data.value, 'unit': unit,
                        'sensorId': data.sensorId or name,
                        'receivedAt': datetime.now(timezone.utc).isoformat(),
                        'monotonicAt': time.monotonic()}
    log.info('Received %s=%.3f %s', name, data.value, unit)
    return {'status': 'accepted', 'deviceId': DEVICE_ID, 'sensor': name}


def publisher():
    while True:
        time.sleep(PUBLISH_INTERVAL)
        now = time.monotonic()
        with lock:
            snapshot = {SENSORS[name][0]: record['value']
                        for name, record in latest.items()
                        if now - record['monotonicAt'] <= MAX_AGE_SECONDS}
        if not snapshot:
            log.info('No fresh sensor data to publish')
            continue
        if not connected.is_set():
            log.warning('MQTT offline; snapshot not published')
            continue
        payload = json.dumps(snapshot, separators=(',', ':'))
        info = client.publish(TOPIC, payload, qos=1)
        if info.rc == mqtt.MQTT_ERR_SUCCESS:
            log.info('MQTT -> %s %s', TOPIC, payload)
        else:
            log.error('MQTT publish failed: rc=%s', info.rc)
