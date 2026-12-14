"""Representação física comparativa do tanque T001.

ATENÇÃO: este módulo NÃO produz uma verdade física independente. Ele calcula
uma referência sintética a partir das medições já existentes no Orion, com
pequenas diferenças controladas. Nenhuma mensagem é enviada aos sensores,
IoT Agent ou Orion; a arquitetura de aquisição permanece inalterada.
"""
from __future__ import annotations

import json
import logging
import math
import os
import random
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote

LOG = logging.getLogger("tank-physics")
ORION_URL = os.getenv("ORION_URL", "http://orion:1026").rstrip("/")
FIWARE_SERVICE = os.getenv("FIWARE_SERVICE", "piscicultura")
FIWARE_SERVICEPATH = os.getenv("FIWARE_SERVICEPATH", "/tanque01")
STATION_ID = os.getenv("STATION_ID", "urn:ngsi-ld:WaterStation:WS001")
STATION_TYPE = os.getenv("STATION_TYPE", "WaterStation")
POLL_SECONDS = float(os.getenv("POLL_SECONDS", "5"))
MAX_AGE_SECONDS = float(os.getenv("MAX_AGE_SECONDS", "30"))
PORT = int(os.getenv("PORT", "8080"))
SEED = os.getenv("PHYSICS_SEED", "tanque-T001")
# Sinal positivo = referência física ligeiramente superior à leitura.
# Salinidade é proporcional: sua unidade não é assumida pelo módulo.
OFFSETS = {
    "waterTemperature": (float(os.getenv("OFFSET_TEMPERATURE", "0.20")), "absoluto"),
    "oxygenLevel": (float(os.getenv("OFFSET_OXYGEN", "-0.12")), "absoluto"),
    "phLevel": (float(os.getenv("OFFSET_PH", "0.03")), "absoluto"),
    "salinityLevel": (float(os.getenv("OFFSET_SALINITY_RATIO", "0.01")), "relativo"),
    "waterLevel": (float(os.getenv("OFFSET_WATER_LEVEL", "0.30")), "absoluto"),
}
LIMITES = {"waterTemperature": (-2., 45.), "oxygenLevel": (0., 30.),
           "phLevel": (0., 14.), "salinityLevel": (0., None),
           "waterLevel": (0., 100.)}  # waterLevel é opcional; validação percentual se fornecido.
RELATIVE_FLOOR = float(os.getenv("SALINITY_OFFSET_FLOOR", "0.001"))
JITTER = float(os.getenv("OFFSET_JITTER", "0.15"))
if not (POLL_SECONDS > 0 and MAX_AGE_SECONDS > 0 and 0 <= JITTER < 1 and RELATIVE_FLOOR > 0):
    raise ValueError("POLL_SECONDS, MAX_AGE_SECONDS, JITTER ou RELATIVE_FLOOR inválido")
if any(not math.isfinite(v) or v == 0 for v, _ in OFFSETS.values()):
    raise ValueError("Todos os offsets devem ser finitos e diferentes de zero")


def numero(valor):
    """Aceita Orion keyValues ou atributos NGSI-v2, rejeita NaN, bool, texto."""
    if isinstance(valor, dict):
        valor = valor.get("value")
    if type(valor) not in (float, int):
        return None
    n = float(valor)
    return n if math.isfinite(n) else None


def consulta_orion():
    url = f"{ORION_URL}/v2/entities/{quote(STATION_ID, safe='')}?type={quote(STATION_TYPE)}"
    req = urllib.request.Request(url, headers={
        "fiware-service": FIWARE_SERVICE,
        "fiware-servicepath": FIWARE_SERVICEPATH,
        "Accept": "application/json",
    })
    with urllib.request.urlopen(req, timeout=4) as response:
        entity = json.load(response)
    if not isinstance(entity, dict) or entity.get("id") != STATION_ID:
        raise ValueError("Resposta do Orion não corresponde à WaterStation configurada")
    return entity


def limitado(metric, valor):
    menor, maior = LIMITES[metric]
    return max(menor, min(maior, valor)) if maior is not None else max(menor, valor)


def referencia_fisica(metric: str, sensor: float, rng: random.Random) -> float:
    """Diferença delimitada por ±JITTER em torno de um offset configurado.

    Mantém diferença não nula mesmo nos limites físicos (ex.: OD=0).
    A restrição de waterLevel (0..100) assume porcentagem; configure/remova
    essa métrica se a origem usar outra unidade.
    """
    offset, modalidade = OFFSETS[metric]
    delta = (math.copysign(max(abs(sensor) * abs(offset), RELATIVE_FLOOR), offset)
             if modalidade == "relativo" else offset)
    delta *= rng.uniform(1 - JITTER, 1 + JITTER)
    candidato = limitado(metric, sensor + delta)
    # Se saturação eliminou a diferença, use o outro sentido, ainda pequeno.
    if math.isclose(candidato, sensor, rel_tol=0, abs_tol=1e-10):
        candidato = limitado(metric, sensor - delta)
    return candidato


class MundoFisico:
    def __init__(self, seed: str = SEED):
        self.lock = threading.RLock()
        self.rng = random.Random(seed)
        self.last_good_monotonic = None
        self.last_good_utc = None
        self.comparacoes = {}
        self.error = "Sem leitura inicial do Orion"

    def atualizar(self, entidade: dict):
        novas = {}
        for metrica in OFFSETS:
            sensor = numero(entidade.get(metrica))
            if sensor is None:
                continue
            lo, hi = LIMITES[metrica]
            # Dados impossíveis são ignorados, não ajustados silenciosamente.
            if sensor < lo or (hi is not None and sensor > hi):
                continue
            with self.lock:
                fisico = referencia_fisica(metrica, sensor, self.rng)
            novas[metrica] = {
                "sensor": sensor,
                "fisico": round(fisico, 6),
                "diferenca": round(fisico - sensor, 6),
                "unidade": {"waterTemperature": "°C", "oxygenLevel": "mg/L", "phLevel": "pH",
                            "salinityLevel": "mesma unidade do sensor", "waterLevel": "% (se origem for percentual)"}[metrica],
            }
        if not novas:
            raise ValueError("Orion não forneceu atributos numéricos válidos")
        with self.lock:
            self.comparacoes = novas
            self.last_good_monotonic = time.monotonic()
            self.last_good_utc = datetime.now(timezone.utc).isoformat()
            self.error = None

    def erro(self, exc: Exception):
        with self.lock:
            self.error = f"{type(exc).__name__}: {str(exc)[:160]}"

    def estado(self):
        with self.lock:
            idade = (time.monotonic() - self.last_good_monotonic
                     if self.last_good_monotonic is not None else None)
            valido = idade is not None and idade <= MAX_AGE_SECONDS
            return {
                "tanque": "T001", "origem": "Orion/WaterStation", "modo": "referencia_sintetica_calibrada",
                "independente_dos_sensores": False,
                "fresco": valido,
                "idadeSegundos": round(idade, 2) if idade is not None else None,
                "ultimaAtualizacaoUTC": self.last_good_utc,
                "comparacao": dict(self.comparacoes), "erro": self.error,
            }


def servidor(mundo: MundoFisico):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path not in ("/estado", "/comparacao", "/health"):
                return self.responder(404, {"erro": "Rota inexistente"})
            estado = mundo.estado()
            if self.path == "/health":
                return self.responder(200 if estado["fresco"] else 503,
                                      {"ok": estado["fresco"], "erro": estado["erro"]})
            return self.responder(200 if estado["fresco"] else 503, estado)

        def responder(self, status, body):
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, fmt, *args):
            LOG.info("%s - %s", self.address_string(), fmt % args)
    return ThreadingHTTPServer(("0.0.0.0", PORT), Handler)


def atualizar_em_loop(mundo: MundoFisico, stop: threading.Event):
    while not stop.is_set():
        try:
            mundo.atualizar(consulta_orion())
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            mundo.erro(exc)
            LOG.warning("Não foi possível consultar Orion: %s", exc)
        stop.wait(POLL_SECONDS)


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    mundo = MundoFisico()
    stop = threading.Event()
    worker = threading.Thread(target=atualizar_em_loop, args=(mundo, stop), daemon=True)
    worker.start()
    with servidor(mundo) as server:
        try:
            LOG.info("Referência física em :%s, somente leitura", PORT)
            server.serve_forever()
        finally:
            stop.set()
            worker.join(timeout=5)


if __name__ == "__main__":
    main()
