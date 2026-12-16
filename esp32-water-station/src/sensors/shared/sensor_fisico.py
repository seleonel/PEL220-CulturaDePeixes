"""Aquisição simulada: lê o tanque físico e produz leitura ruidosa.

Uma instância por processo/sensor. Nunca usa Orion ou o próprio sensor como
origem do estado físico. Erros de comunicação impedem uma publicação stale.
"""
from __future__ import annotations

import json
import math
import os
import random
import threading
from datetime import datetime, timezone
from urllib.request import Request, urlopen

PHYSICS_URL = os.getenv("PHYSICS_URL", "http://tank-physics:8080/estado")
ESP32_URL = os.getenv("ESP32_URL", "http://esp32-sensors:8080/telemetry")
TANK_ID = os.getenv("TANK_ID", "T001")
SEND_INTERVAL = float(os.getenv("SEND_INTERVAL", "5"))
SEND_TIMEOUT = float(os.getenv("SEND_TIMEOUT", "3"))
PHYSICS_TIMEOUT = float(os.getenv("PHYSICS_TIMEOUT", "3"))

CONFIG = {
    "temperature": ("waterTemperature", "C", 0.10, 0.15, -10.0, 80.0),
    "oxygen": ("oxygenLevel", "mg/L", -0.05, 0.08, 0.0, 30.0),
    "ph": ("phLevel", "pH", 0.02, 0.03, 0.0, 14.0),
    "salinity": ("salinityLevel", "PSU", 0.005, 0.010, 0.0, 35.0),
}


def http_json(url: str, payload: dict | None = None, timeout: float = 3.0):
    req = Request(url, headers={"Accept": "application/json"})
    if payload is not None:
        req = Request(url, data=json.dumps(payload).encode(), method="POST",
                      headers={"Content-Type": "application/json", "Accept": "application/json"})
    with urlopen(req, timeout=timeout) as response:
        if not 200 <= response.status < 300:
            raise OSError(f"HTTP {response.status} {url}")
        return json.load(response)


class SensorFisico:
    def __init__(self, name: str, sensor_id: str | None = None, seed: int | None = None):
        if name not in CONFIG:
            raise ValueError("sensor desconhecido")
        self.name, self.sensor_id = name, sensor_id or os.getenv("SENSOR_ID", f"{name}001")
        self.rng = random.Random(seed)
        self.last = None
        self.lock = threading.Lock()

    def read(self) -> dict:
        metric, unit, bias, std, low, high = CONFIG[self.name]
        state = http_json(PHYSICS_URL, timeout=PHYSICS_TIMEOUT)
        if state.get("tankId") != TANK_ID or state.get("independente_dos_sensores") is not True:
            raise ValueError("estado não corresponde ao tanque físico T001 independente")
        # Uma verdade física única: mesma origem para todas as quatro sondas.
        real = state.get(metric)
        if type(real) not in (float, int) or not math.isfinite(real) or not low <= real <= high:
            raise ValueError("valor físico inválido")
        # Ruído, viés e atraso de leitura: apenas o valor do sensor é perturbado.
        with self.lock:
            measured = max(low, min(high, float(real) + bias + self.rng.gauss(0, std)))
            self.last = {
                "sensor": self.name, "sensorId": self.sensor_id, "tankId": TANK_ID,
                "value": round(measured, 4), "physicalValue": float(real),
                "difference": round(measured - float(real), 4), "unit": unit,
                "observedAt": datetime.now(timezone.utc).isoformat(),
                # Contexto físico da mesma amostra, para métricas derivadas.
                "temperatureC": state.get("waterTemperature"),
                "salinityPSU": state.get("salinityLevel"),
                "oxygenSaturationMgL": state.get("oxygenSaturationMgL"),
            }
            return dict(self.last)

    def send_once(self) -> dict:
        reading = self.read()
        payload = {key: reading[key] for key in ("sensor", "sensorId", "tankId", "value")}
        http_json(ESP32_URL, payload, timeout=SEND_TIMEOUT)
        return reading

    def run(self, stop: threading.Event) -> None:
        if SEND_INTERVAL <= 0 or SEND_TIMEOUT <= 0 or PHYSICS_TIMEOUT <= 0:
            raise ValueError("intervalos/timeout inválidos")
        while not stop.is_set():
            try:
                self.send_once()
            except (OSError, ValueError) as exc:
                print(f"[{self.name}] telemetria não enviada: {exc}", flush=True)
            stop.wait(SEND_INTERVAL)
