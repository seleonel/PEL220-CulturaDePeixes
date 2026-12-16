"""Tanque T001: estado físico independente dos sensores e do Orion.

Simulação educacional, NÃO calibrada para operação real com animais.
Avança por relógio monotônico real, consulta SOMENTE /status dos controladores
para efeitos executados e aceita um evento de ração após execução.
"""
from __future__ import annotations

import json
import logging
import math
import os
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import urlopen, Request
from urllib.parse import quote

LOG = logging.getLogger("tank-physics")
PORT = int(os.getenv("PORT", "8080"))
TICK_SECONDS = float(os.getenv("PHYSICS_TICK_SECONDS", "1"))
TIME_SCALE = float(os.getenv("PHYSICS_TIME_SCALE", "1"))
STATUS_TIMEOUT = float(os.getenv("STATUS_TIMEOUT", "1.5"))
AERATOR_URL = os.getenv("AERATOR_STATUS_URL", "http://aerator-controller:5001/status")
PUMP_URL = os.getenv("PUMP_STATUS_URL", "http://water-pump-controller:5002/status")
FEEDER_URL = os.getenv("FEEDER_STATUS_URL", "http://feeder-controller:5003/status")
FEED_TOKEN = os.getenv("PHYSICS_FEED_TOKEN", "")
MAX_STATUS_AGE = float(os.getenv("MAX_STATUS_AGE_SECONDS", "12"))
# Todas as taxas são pedagógicas, não calibradas para um cultivo real.
# Para água doce, 0,5 PSU também é plausível; o valor inicial é um cenário configurável.
INITIAL_SALINITY = float(os.getenv("INITIAL_SALINITY", "3.0"))
INFLOW_SALINITY = float(os.getenv("INFLOW_SALINITY", "0.6"))
ION_INPUT_PSU_H = float(os.getenv("ION_INPUT_PSU_H", "0.025"))
WATER_EXCHANGE_M3_H = float(os.getenv("WATER_EXCHANGE_M3_H", "2.0"))
AIR_MEAN_C = float(os.getenv("AIR_MEAN_C", "27.0"))
AIR_AMPLITUDE_C = float(os.getenv("AIR_AMPLITUDE_C", "5.0"))
TEMP_RELAXATION_H = float(os.getenv("TEMP_RELAXATION_H", "0.24"))
INITIAL_HOUR = float(os.getenv("INITIAL_HOUR", "12.0"))
for label, value in (("INITIAL_SALINITY", INITIAL_SALINITY), ("INFLOW_SALINITY", INFLOW_SALINITY),
                     ("ION_INPUT_PSU_H", ION_INPUT_PSU_H), ("WATER_EXCHANGE_M3_H", WATER_EXCHANGE_M3_H),
                     ("AIR_MEAN_C", AIR_MEAN_C), ("AIR_AMPLITUDE_C", AIR_AMPLITUDE_C),
                     ("TEMP_RELAXATION_H", TEMP_RELAXATION_H), ("INITIAL_HOUR", INITIAL_HOUR)):
    if not math.isfinite(value):
        raise ValueError(f"{label} deve ser finito")
if not (0 <= INITIAL_SALINITY <= 35 and 0 <= INFLOW_SALINITY <= 35 and
        0 <= ION_INPUT_PSU_H <= 1 and 0 <= WATER_EXCHANGE_M3_H <= 50 and
        0 < TEMP_RELAXATION_H <= 2 and 0 <= AIR_AMPLITUDE_C <= 15 and 0 <= INITIAL_HOUR < 24):
    raise ValueError("Parâmetros físicos fora dos limites")


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


class MundoFisico:
    def __init__(self):
        self.lock = threading.RLock()
        self.t_s = 0.0
        self.volume_m3 = 50.0
        self.waterTemperature = float(os.getenv("INITIAL_TEMPERATURE", "28.0"))
        self.oxygenLevel = float(os.getenv("INITIAL_OXYGEN", "5.8"))
        self.phLevel = float(os.getenv("INITIAL_PH", "7.3"))
        self.salinityLevel = INITIAL_SALINITY
        self.organic_load = 0.25  # carga normalizada por alimentação
        self.aerator = False
        self.pump = False
        self.actuators_updated = None
        self.last_feed = None
        self.feed_events = set()
        self.last_tick = time.monotonic()

    def feed(self, event):
        if not isinstance(event, dict) or event.get("eventType") != "feed_dispensed_simulated":
            raise ValueError("eventType inválido")
        if event.get("tankId") != "T001" or event.get("source") != "motor-commander":
            raise ValueError("evento não pertence ao tanque T001")
        grams = event.get("feedGrams")
        if type(grams) not in (int, float) or not math.isfinite(grams) or not 0 < grams <= 1000:
            raise ValueError("feedGrams deve estar entre 0 e 1000")
        key = (event.get("deviceId"), event.get("timestamp"))
        if not all(isinstance(x, str) and x for x in key):
            raise ValueError("deviceId e timestamp obrigatórios")
        with self.lock:
            if key in self.feed_events:
                return False
            self.feed_events.add(key)
            if len(self.feed_events) > 1024:
                self.feed_events.clear()
                self.feed_events.add(key)
            self.organic_load = clamp(self.organic_load + grams / 1000.0, 0, 3)
            self.last_feed = {"timestamp": event["timestamp"], "grams": grams}
            return True

    def step(self, dt_s: float):
        """Integrador com passos curtos (até 10 s simulados) para estabilidade."""
        if dt_s < 0 or not math.isfinite(dt_s):
            raise ValueError("dt_s inválido")
        with self.lock:
            remaining = dt_s
            while remaining > 0:
                dt = min(10.0, remaining)
                self._step_small(dt)
                remaining -= dt

    def _step_small(self, dt):
        """Passo conjunto; todas as grandezas dependem do mesmo estado anterior.

        Temperatura afeta saturação e consumo de O2 e dinâmica do pH;
        salinidade afeta solubilidade do O2; bomba troca calor, sal e O2;
        aeração altera O2/pH; alimentação altera DBO, O2, pH e sais.
        """
        hours = dt / 3600.0
        self.t_s += dt
        hour = (INITIAL_HOUR + self.t_s / 3600.0) % 24
        daylight = max(0.0, math.sin(math.pi * (hour - 6.0) / 12.0))
        air = AIR_MEAN_C + AIR_AMPLITUDE_C * math.sin(2 * math.pi * (hour - 9.0) / 24)
        thermal_target = air + 1.8 * daylight  # ganho solar simplificado
        old_t = self.waterTemperature
        old_o2 = self.oxygenLevel
        old_ph = self.phLevel
        old_sal = self.salinityLevel
        old_volume = self.volume_m3
        exchange = WATER_EXCHANGE_M3_H / old_volume if self.pump else 0.0
        evap_m3_h = 0.0015 * old_volume * (0.4 + 0.9 * daylight)

        # Evaporação retira água sem retirar sal; bomba reabastece e troca água.
        # Evita perda permanente de volume após ficar sem bomba.
        if self.pump:
            self.volume_m3 = min(50.0, old_volume + (WATER_EXCHANGE_M3_H - evap_m3_h) * hours)
        else:
            self.volume_m3 = max(40.0, old_volume - evap_m3_h * hours)
        salt_concentration = evap_m3_h / old_volume * old_sal
        salt_exchange = exchange * (INFLOW_SALINITY - old_sal)
        salt_organic = 0.002 * self.organic_load
        sal_rate = salt_concentration + salt_exchange + ION_INPUT_PSU_H + salt_organic

        # Recupera tanto durante aquecimento quanto durante resfriamento;
        # a bomba aproxima a água da temperatura da fonte (26 C).
        temp_rate = TEMP_RELAXATION_H * (thermal_target - old_t) + exchange * (26.0 - old_t)
        new_t = clamp(old_t + temp_rate * hours, 5.0, 40.0)
        new_sal = clamp(old_sal + sal_rate * hours, 0.0, 35.0)

        # Saturação reduz com temperatura e salinidade; função aproximada.
        sat_fresh = clamp(14.62 - 0.3898 * new_t + 0.006969 * new_t**2
                          - 0.00005897 * new_t**3, 4.0, 15.0)
        saturation = max(2.0, sat_fresh * (1.0 - 0.0055 * new_sal))
        thermal_metabolism = clamp(1.06 ** (new_t - 25.0), 0.35, 3.0)
        reaeration = 0.12 * (saturation - old_o2)
        mechanical_aeration = (2.2 * max(0.0, saturation - old_o2) / saturation
                               if self.aerator else 0.0)
        photosynthesis = 0.25 * daylight
        respiration = (0.18 + 0.22 * self.organic_load) * thermal_metabolism
        oxygen_rate = (reaeration + mechanical_aeration + photosynthesis
                       + exchange * (7.4 - old_o2) - respiration)

        # Fotossíntese consome CO2 (pH sobe); respiração/decomposição liberam CO2.
        # O termo de relaxamento representa a alcalinidade tampão do tanque.
        ph_rate = (0.035 * (7.3 - old_ph) + 0.035 * daylight
                   - 0.027 * self.organic_load * thermal_metabolism
                   + (0.020 if self.aerator else 0.0)
                   + exchange * (7.2 - old_ph))
        self.waterTemperature = new_t
        self.oxygenLevel = clamp(old_o2 + oxygen_rate * hours, 0.0, 20.0)
        self.phLevel = clamp(old_ph + ph_rate * hours, 5.0, 10.0)
        self.salinityLevel = new_sal
        self.organic_load = clamp(self.organic_load * math.exp(-dt / (6 * 3600)), 0.0, 3.0)

    def snapshot(self):
        with self.lock:
            return {
                "tankId": "T001", "timeSimulatedSeconds": round(self.t_s, 2),
                "dateObserved": datetime.now(timezone.utc).isoformat(),
                "independente_dos_sensores": True,
                "waterTemperature": round(self.waterTemperature, 4),
                "oxygenLevel": round(self.oxygenLevel, 4),
                "phLevel": round(self.phLevel, 4),
                "salinityLevel": round(self.salinityLevel, 5),
                "waterLevel": round(self.volume_m3 / 50.0 * 100, 3),
                "volumeM3": round(self.volume_m3, 4),
                "organicLoad": round(self.organic_load, 4),
                "oxygenSaturationMgL": round(max(2.0, (14.62 - 0.3898 * self.waterTemperature + 0.006969 * self.waterTemperature**2 - 0.00005897 * self.waterTemperature**3) * (1 - 0.0055 * self.salinityLevel)), 3),
                "actuators": {"aerator": self.aerator, "waterPump": self.pump},
                "actuatorsStatusAgeSeconds": (round(time.monotonic() - self.actuators_updated, 1)
                                                if self.actuators_updated is not None else None),
                "lastFeed": self.last_feed,
            }


def get_status(url):
    with urlopen(url, timeout=STATUS_TIMEOUT) as response:
        status = json.load(response)
    if not isinstance(status, dict) or "relay" not in status or status["relay"] not in ("on", "off"):
        raise ValueError("/status sem campo relay")
    return status["relay"] == "on"


def atualizar_atuadores(mundo):
    # Só usar estados executados/observados, jamais comando desejado no Orion.
    good = True
    for name, url in (("aerator", AERATOR_URL), ("pump", PUMP_URL)):
        try:
            active = get_status(url)
        except (OSError, ValueError) as exc:
            LOG.warning("Sem /status válido de %s, efeito desativado: %s", name, exc)
            active = False
            good = False
        with mundo.lock:
            setattr(mundo, name, active)
    # Não marcar consulta parcial como 100% fresca.
    with mundo.lock:
        if good:
            mundo.actuators_updated = time.monotonic()
    # O feeder registra um evento por dose entregue; polling é somente leitura.
    # Evita obrigar o serviço de execução a emitir um segundo comando.
    try:
        with urlopen(FEEDER_URL, timeout=STATUS_TIMEOUT) as response:
            feed = json.load(response).get("lastFeed")
        if feed:
            mundo.feed(feed)
    except (OSError, ValueError, TypeError) as exc:
        LOG.warning("Feeder /status indisponível ou inválido: %s", exc)


def loop(mundo, stop):
    while not stop.is_set():
        atualizar_atuadores(mundo)
        now = time.monotonic()
        with mundo.lock:
            elapsed = min(30.0, max(0, now - mundo.last_tick))
            mundo.last_tick = now
            if mundo.actuators_updated is None or now - mundo.actuators_updated > MAX_STATUS_AGE:
                mundo.aerator = mundo.pump = False
        mundo.step(elapsed * TIME_SCALE)
        stop.wait(TICK_SECONDS)


def server(mundo):
    class Handler(BaseHTTPRequestHandler):
        def write(self, status, body):
            raw = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if self.path in ("/estado", "/api/estado"):
                return self.write(200, mundo.snapshot())
            if self.path == "/health":
                return self.write(200, {"ok": True, "independente_dos_sensores": True})
            return self.write(404, {"error": "not_found"})

        def do_POST(self):
            if self.path != "/events/feed":
                return self.write(404, {"error": "not_found"})
            if not FEED_TOKEN:
                return self.write(503, {"error": "PHYSICS_FEED_TOKEN obrigatório"})
            import hmac
            if not hmac.compare_digest(self.headers.get("X-Physics-Token", ""), FEED_TOKEN):
                return self.write(401, {"error": "unauthorized"})
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 8192:
                    raise ValueError("tamanho inválido")
                event = json.loads(self.rfile.read(size))
                added = mundo.feed(event)
                return self.write(200, {"accepted": added})
            except (ValueError, TypeError, UnicodeDecodeError):
                return self.write(422, {"error": "invalid_feed_event"})

        def log_message(self, fmt, *args):
            LOG.info(fmt, *args)

    return ThreadingHTTPServer(("0.0.0.0", PORT), Handler)


def main():
    if TICK_SECONDS <= 0 or not 0 < TIME_SCALE <= 60 or STATUS_TIMEOUT <= 0:
        raise ValueError("PHYSICS_TICK_SECONDS, PHYSICS_TIME_SCALE ou STATUS_TIMEOUT inválido")
    logging.basicConfig(level=logging.INFO)
    mundo = MundoFisico()
    stop = threading.Event()
    worker = threading.Thread(target=loop, args=(mundo, stop), daemon=True)
    worker.start()
    try:
        with server(mundo) as http:
            LOG.info("Tanque físico independente T001 na porta %s", PORT)
            http.serve_forever()
    finally:
        stop.set()
        worker.join(timeout=3)


if __name__ == "__main__":
    main()
