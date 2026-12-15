#!/usr/bin/env python3
"""ESP32 Motor Commander (simulado): MQTT -> HTTP /execute -> /status -> MQTT.

Dependencia: paho-mqtt (ja presente na imagem original, se instalada).
Topicos de comando e confirmacao do FIWARE IoT Agent JSON permanecem intactos.
O atributo observado e publicado em /json/<apikey>/<device_id>/attrs como {"s": "..."}.
"""

import json
import logging
import os
import re
import urllib.error
import urllib.request
from urllib.parse import urlsplit, urlunsplit

import paho.mqtt.client as mqtt


logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(message)s",
)
LOG = logging.getLogger("esp32-actuators")

APIKEY = os.getenv("APIKEY", "pel220")
MQTT_HOST = os.getenv("MQTT_HOST", "mosquitto")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_KEEPALIVE = int(os.getenv("MQTT_KEEPALIVE", "60"))
HTTP_TIMEOUT = float(os.getenv("HTTP_TIMEOUT", "5"))
CONTROL_TOKEN = os.getenv("CONTROL_TOKEN", "")


# Preserva os comandos existentes, incluindo off e closed.
ACTUATORS = {
    os.getenv("AERATOR_DEVICE_ID", "aerator001"): {
        "name": "aerator", "commands": ("on", "off"),
        "execute": os.getenv("AERATOR_URL", "http://aerator-controller:5001/execute"),
        "kind": "relay",
    },
    os.getenv("PUMP_DEVICE_ID", "pump001"): {
        "name": "pump", "commands": ("on", "off"),
        "execute": os.getenv("PUMP_URL", "http://water-pump-controller:5002/execute"),
        "kind": "relay",
    },
    os.getenv("FEEDER_DEVICE_ID", "feeder001"): {
        "name": "feeder", "commands": ("open", "closed"),
        "execute": os.getenv("FEEDER_URL", "http://feeder-controller:5003/execute"),
        "kind": "feeder",
    },
}


def status_url(execute_url):
    """/execute e /status no mesmo host, sem depender da porta do host Docker."""
    url = urlsplit(execute_url)
    path = url.path.rstrip("/")
    if path.endswith("/execute"):
        path = path[:-len("/execute")] + "/status"
    else:
        path = "/status"
    return urlunsplit((url.scheme, url.netloc, path, "", ""))


def http_json(method, url, body=None):
    headers = {"Accept": "application/json"}
    if CONTROL_TOKEN:
        headers["X-Control-Token"] = CONTROL_TOKEN
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode("utf-8")
    request = urllib.request.Request(url, method=method, data=data, headers=headers)
    with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as response:
        raw = response.read().decode("utf-8")
        result = json.loads(raw) if raw.strip() else {}
        if not isinstance(result, dict):
            raise ValueError(f"Resposta JSON invalida de {url}")
        return result


def parse_command(payload, allowed):
    """Aceita protocolo JSON IoT Agent e variantes texto usadas pelo MQTT."""
    text = payload.decode("utf-8", "replace").strip()
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        value = text

    if isinstance(value, dict):
        if isinstance(value.get("command"), str):
            command = value["command"].lower().strip()
            return (command, value.get("value", "")) if command in allowed else (None, None)
        for command in allowed:
            if command in value:
                return command, value[command]
        return None, None

    if isinstance(value, str):
        # O IoT Agent pode enviar "on", "on|<valor>" ou "on=<valor>".
        match = re.match(r"^([a-zA-Z]+)(?:[|=](.*))?$", value)
        if match and match.group(1).lower() in allowed:
            return match.group(1).lower(), match.group(2) or ""
    return None, None


def observed_relay(status):
    """Nunca assume que o comando recebido seja o estado real."""
    value = status.get("relay")
    if isinstance(value, bool):
        return "ON" if value else "OFF"
    if isinstance(value, str) and value.strip().lower() in ("on", "off"):
        return value.strip().upper()
    # Outros controladores podem expor state explicitamente.
    value = status.get("state")
    if isinstance(value, str) and value.strip().lower() in ("on", "off"):
        return value.strip().upper()
    raise ValueError("/status sem relay ou state ON/OFF verificavel")


def observed_feeder(status, previous=None):
    """Preferir estado explicito; usar evento de alimentacao observado quando houver.

    'open' e comando de dosagem no feeder, nao evidencia de porta aberta.
    """
    for field in ("state", "gate", "door", "position", "relay"):
        value = status.get(field)
        if isinstance(value, bool):
            return "OPEN" if value else "CLOSED"
        if isinstance(value, str):
            normalized = value.strip().upper()
            if normalized in ("OPEN", "OPENED", "CLOSED", "CLOSE", "IDLE", "FEEDING", "DISPENSING"):
                return {"OPENED": "OPEN", "CLOSE": "CLOSED", "DISPENSING": "FEEDING"}.get(
                    normalized, normalized
                )
    event = status.get("lastFeed")
    prior_event = (previous or {}).get("lastFeed")
    # Um GET anterior bem-sucedido e indispensavel para distinguir um evento
    # novo de uma alimentacao antiga mantida em /status.
    if previous is not None and isinstance(event, dict) and event != prior_event:
        if event.get("eventType") == "feed_dispensed_simulated":
            grams = event.get("feedGrams", event.get("grams"))
            if event.get("timestamp") and grams is not None:
                return "FEED_DISPENSED"
    raise ValueError("/status do feeder sem estado explicito nem novo lastFeed confirmado")


def observed_state(device, current, previous=None):
    if device["kind"] == "relay":
        return observed_relay(current)
    return observed_feeder(current, previous)


def publish(client, topic, data):
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    result = client.publish(topic, payload, qos=1, retain=False)
    if result.rc != mqtt.MQTT_ERR_SUCCESS:
        LOG.error("Falha ao enfileirar MQTT %s (rc=%s)", topic, result.rc)
        return False
    return True


def process_command(client, device_id, device, command, value):
    command_topic = f"/json/{APIKEY}/{device_id}/cmdexe"
    attrs_topic = f"/json/{APIKEY}/{device_id}/attrs"
    previous = None
    # Captura evento previo para nao confundir alimentacao antiga com a nova.
    if device["kind"] == "feeder":
        try:
            previous = http_json("GET", status_url(device["execute"]))
        except (OSError, ValueError) as error:
            LOG.warning("Feeder: nao foi possivel ler estado anterior: %s", error)

    try:
        response = http_json("POST", device["execute"], {
            "command": command,
            "value": value,
            "deviceId": device_id,
            "source": "motor-commander",
        })
        # HTTP 200 sozinho nao comprova a execucao; exigir sucesso explicito.
        if response.get("ok") is not True and response.get("success") is not True:
            raise ValueError(f"Controlador recusou comando: {response}")
        result = "OK - command executed"
    except (OSError, ValueError) as error:
        LOG.error("Actuator %s failed: %s", device["name"], error)
        result = "ERROR - actuator unavailable"

    # Preserva a confirmacao de comando ja usada pelo IoT Agent e Orion.
    acked = publish(client, command_topic, {command: result})
    LOG.info("Command %s/%s => %s; published %s (queued=%s)",
             device_id, command, result, command_topic, acked)

    if result != "OK - command executed":
        return

    try:
        current = http_json("GET", status_url(device["execute"]))
        state = observed_state(device, current, previous)
    except (OSError, ValueError) as error:
        LOG.warning("Sem estado observado para %s apos %s: %s", device_id, command, error)
        return  # Nao inventar estado com base no comando nem publicar telemetria falsa.

    if publish(client, attrs_topic, {"s": state}):
        LOG.info("Observed state %s=%s; published %s", device_id, state, attrs_topic)


def on_connect(client, userdata, flags, rc, properties=None):
    # paho 1.x usa rc int; paho 2.x pode fornecer ReasonCode.
    if rc != 0:
        LOG.error("MQTT connection refused: %s", rc)
        return
    LOG.info("Connected to MQTT %s:%s", MQTT_HOST, MQTT_PORT)
    for device_id in ACTUATORS:
        topic = f"/{APIKEY}/{device_id}/cmd"
        client.subscribe(topic, qos=1)
        LOG.info("Listening %s", topic)


def on_message(client, userdata, msg):
    try:
        # /<apikey>/<deviceId>/cmd
        parts = msg.topic.strip("/").split("/")
        if len(parts) != 3 or parts[0] != APIKEY or parts[2] != "cmd":
            return
        device_id = parts[1]
        device = ACTUATORS.get(device_id)
        if not device:
            return
        command, value = parse_command(msg.payload, device["commands"])
        if not command:
            LOG.warning("Unknown command for %s: %r", device_id, msg.payload[:200])
            return
        process_command(client, device_id, device, command, value)
    except Exception:
        LOG.exception("Unexpected error processing MQTT command")


def main():
    # Compatibilidade entre paho-mqtt 1.x e 2.x.
    if hasattr(mqtt, "CallbackAPIVersion"):
        client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=os.getenv("DEVICE_ID", "motor001"),
        )
    else:
        client = mqtt.Client(client_id=os.getenv("DEVICE_ID", "motor001"))
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(MQTT_HOST, MQTT_PORT, keepalive=MQTT_KEEPALIVE)
    client.loop_forever(retry_first_connection=True)


if __name__ == "__main__":
    main()
