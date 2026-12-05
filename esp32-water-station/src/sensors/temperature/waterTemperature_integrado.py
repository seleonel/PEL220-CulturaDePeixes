import math
import os
import sys
import time
import threading
import urllib.error
import urllib.request
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, Optional
from pathlib import Path

# Usa o provedor compartilhado quando disponivel; fallback autonomo no Docker.
try:
    from shared.provedor_dados_climaticos import buscar_clima
except ImportError:
    import json
    import random
    import urllib.request

    def buscar_clima():
        if os.getenv("MODO", "api") != "simulado":
            try:
                lat = os.getenv("LATITUDE", "-23.7245")
                lon = os.getenv("LONGITUDE", "-46.5793")
                url = ("https://api.open-meteo.com/v1/forecast"
                       f"?latitude={lat}&longitude={lon}"
                       "&current=temperature_2m,relative_humidity_2m,wind_speed_10m&timezone=UTC")
                with urllib.request.urlopen(url, timeout=5) as response:
                    current = json.load(response)["current"]
                return {
                    "temperature": current["temperature_2m"],
                    "relativeHumidity": current["relative_humidity_2m"] / 100,
                    "windSpeed": current["wind_speed_10m"] / 3.6,
                    "dateObserved": current["time"] + ":00Z",
                    "source": "open-meteo",
                }
            except Exception as error:
                print("[temperature] Clima indisponivel:", error, flush=True)
        return {
            "temperature": round(random.uniform(16, 30), 1),
            "relativeHumidity": round(random.uniform(0.4, 0.9), 2),
            "windSpeed": round(random.uniform(0, 6), 1),
            "dateObserved": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "source": "simulado",
        }

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
import uvicorn

load_dotenv()

PORTA = int(os.getenv("PORTA", "3010"))
LATITUDE = float(os.getenv("LATITUDE", "-23.7245"))  # FEI, São Bernardo do Campo
LONGITUDE = float(os.getenv("LONGITUDE", "-46.5793"))
CACHE = float(os.getenv("CACHE", "60"))  # tempo em segundos entre consultas à API externa
MODO = os.getenv("MODO", "api")

URL_API = (
    "https://api.open-meteo.com/v1/forecast"
    f"?latitude={LATITUDE}&longitude={LONGITUDE}"
    "&current=temperature_2m,relative_humidity_2m,wind_speed_10m&timezone=UTC"
)

_cache = {"quando": 0.0, "dados": None}
_ultima_atualizacao_tanque = 0.0


def log(*args):
    print("[api-tilapias]", *args, flush=True)


# ---------------------------------------------------------------------------
# 1. Clima externo + cache (mesma lógica do seu script original)
# ---------------------------------------------------------------------------
# def buscar_clima() -> dict[str, Any]:
#     if MODO != "simulado":
#         try:
#             with urllib.request.urlopen(URL_API, timeout=5) as resposta:
#                 atual = json.load(resposta)["current"]
#             return {
#                 "temperature": atual["temperature_2m"],
#                 "relativeHumidity": round(atual["relative_humidity_2m"] / 100, 2),
#                 "windSpeed": round(atual["wind_speed_10m"] / 3.6, 1),
#                 "dateObserved": atual["time"] + ":00Z",
#                 "source": "open-meteo",
#             }
#         except Exception as erro:
#             log("API indisponível, usando valores simulados:", erro)

#     return {
#         "temperature": round(random.uniform(16, 30), 1),
#         "relativeHumidity": round(random.uniform(0.4, 0.9), 2),
#         "windSpeed": round(random.uniform(0, 6), 1),
#         "dateObserved": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
#         "source": "simulado",
#     }


def clima_atual() -> dict[str, Any]:
    if _cache["dados"] is None or time.time() - _cache["quando"] > CACHE:
        _cache["dados"], _cache["quando"] = buscar_clima(), time.time()
        log("clima atualizado:", _cache["dados"])
    return _cache["dados"]


# ---------------------------------------------------------------------------
# 2. Simulador térmico do tanque de tilápias (50 m³)
# ---------------------------------------------------------------------------
class SimuladorTemperaturaTanque:
    def __init__(
        self,
        volume_m3: float = 50.0,
        temperatura_inicial: float = 26.0,
        fator_inercia: float = 0.08,
        peso_evaporacao: float = 0.25,
    ):
        self.volume_m3 = volume_m3
        self.temperatura_agua = temperatura_inicial
        self.fator_inercia = fator_inercia
        self.peso_evaporacao = peso_evaporacao

    @staticmethod
    def calcular_bulbo_umido(temp_c: float, umidade_relativa_pct: float) -> float:
        rh = max(1.0, min(100.0, umidade_relativa_pct))
        tw = (
            temp_c * math.atan(0.151977 * (rh + 8.313659) ** 0.5)
            + math.atan(temp_c + rh)
            - math.atan(rh - 1.676331)
            + 0.00391838 * (rh ** 1.5) * math.atan(0.023101 * rh)
            - 4.686035
        )
        return tw

    def atualizar(self, temp_ar_c: float, umidade_relativa_pct: float) -> float:
        bulbo_umido = self.calcular_bulbo_umido(temp_ar_c, umidade_relativa_pct)
        fator_umidade = max(0.0, min(1.0, umidade_relativa_pct / 100.0))
        peso_bulbo = self.peso_evaporacao * (1.0 - fator_umidade)

        temp_equilibrio = (
            temp_ar_c * (1.0 - peso_bulbo)
            + bulbo_umido * peso_bulbo
        )
        self.temperatura_agua += self.fator_inercia * (temp_equilibrio - self.temperatura_agua)
        return round(self.temperatura_agua, 2)


_sensor_lock = threading.Lock()
simulador = SimuladorTemperaturaTanque(
    volume_m3=50.0,
    temperatura_inicial=26.0,
    fator_inercia=0.08,
    peso_evaporacao=0.25,
)


def obter_estado_tanque() -> dict[str, Any]:
    """Atualiza a simulação do tanque usando o clima atual e devolve os dados."""
    global _ultima_atualizacao_tanque
    clima = clima_atual()
    temp_ar = float(clima["temperature"])
    umidade_pct = float(clima["relativeHumidity"]) * 100.0

    # Evita aplicar o passo de inércia várias vezes no mesmo segundo
    agora = time.time()
    if agora - _ultima_atualizacao_tanque >= 1.0:
        temp_agua = simulador.atualizar(temp_ar, umidade_pct)
        _ultima_atualizacao_tanque = agora
    else:
        temp_agua = round(simulador.temperatura_agua, 2)

    return {
        "tankId": "urn:ngsi-ld:FishTank:Tilapia50m3",
        "volumeM3": simulador.volume_m3,
        "waterTemperature": temp_agua,
        "airTemperatureUsed": temp_ar,
        "relativeHumidityUsedPct": round(umidade_pct, 1),
        "weatherSource": clima["source"],
        "dateObserved": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


# ---------------------------------------------------------------------------
# 3. Tradução NGSI v2 (para manter compatibilidade com o Orion)
# ---------------------------------------------------------------------------
TIPOS = {
    "temperature": "Number",
    "relativeHumidity": "Number",
    "windSpeed": "Number",
    "dateObserved": "DateTime",
    "source": "Text",
}


class ConsultaNGSI(BaseModel):
    entities: list[dict[str, Any]] = []
    attrs: Optional[list[str]] = None


def responder_consulta(consulta: ConsultaNGSI) -> list[dict[str, Any]]:
    dados = clima_atual()
    pedidos = consulta.attrs or list(TIPOS)
    resposta = []
    for entidade in consulta.entities:
        e: dict[str, Any] = {
            "id": entidade["id"],
            "type": entidade.get("type", "WeatherObserved"),
        }
        for atributo in pedidos:
            if atributo in dados:
                e[atributo] = {
                    "type": TIPOS[atributo],
                    "value": dados[atributo],
                    "metadata": {},
                }
        resposta.append(e)
    return resposta


# ---------------------------------------------------------------------------
# Publicacao continua: sensor -> gateway ESP32 (HTTP POST)
# ---------------------------------------------------------------------------
ESP32_URL = os.getenv("ESP32_URL", "http://esp32-waterstation:8080/telemetry")
SENSOR_ID = os.getenv("SENSOR_ID", "temperature001")
TANK_ID = os.getenv("TANK_ID", "T001")
SEND_INTERVAL = max(1.0, float(os.getenv("SEND_INTERVAL", "5")))
SEND_TIMEOUT = float(os.getenv("SEND_TIMEOUT", "3"))
_stop_sender = threading.Event()


def enviar_medicao_continuamente():
    while not _stop_sender.is_set():
        try:
            estado = obter_estado_tanque()
            payload = {
                "sensor": "temperature",
                "sensorId": SENSOR_ID,
                "tankId": TANK_ID,
                "value": estado["waterTemperature"],
            }
            request = urllib.request.Request(
                ESP32_URL,
                data=__import__("json").dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=SEND_TIMEOUT) as response:
                if response.status != 202:
                    log("ESP32 respondeu com status", response.status)
                else:
                    log("Enviado para ESP32:", payload)
        except (OSError, urllib.error.URLError, ValueError) as error:
            log("Falha no envio para ESP32; nova tentativa no proximo ciclo:", error)
        _stop_sender.wait(SEND_INTERVAL)


@asynccontextmanager
async def lifespan(app):
    _stop_sender.clear()
    worker = threading.Thread(target=enviar_medicao_continuamente, daemon=True)
    worker.start()
    try:
        yield
    finally:
        _stop_sender.set()
        worker.join(timeout=SEND_TIMEOUT + 1)


# ---------------------------------------------------------------------------
# 4. Aplicação FastAPI e Endpoints
# ---------------------------------------------------------------------------
app = FastAPI(
    title="API simulador de temperatura da água de um tanque de Tilápias",
    description="Retorna dados climáticos locais e temperatura simulada do tanque de 50 m³.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/clima")
def get_clima():
    """Endpoint 1: retorna temperatura, umidade do ar, vento e origem dos dados."""
    return clima_atual()


@app.get("/tanque")
def get_tanque():
    """Endpoint 2: retorna a temperatura simulada da água do tanque de tilápias."""
    return obter_estado_tanque()


@app.post("/op/query")
@app.post("/{caminho:path}/op/query")
async def post_ngsi_query(consulta: ConsultaNGSI, request: Request):
    """Mantém o endpoint NGSI v2 para o Orion Context Broker."""
    log(
        "Orion perguntou:",
        consulta.attrs,
        "de",
        [e.get("id") for e in consulta.entities],
        "| query:",
        str(request.query_params),
    )
    return responder_consulta(consulta)


@app.get("/health")
def health():
    return {"status": "ok", "modo": MODO, "clima": clima_atual()}


@app.exception_handler(404)
async def not_found_handler(request: Request, exc):
    return JSONResponse(
        status_code=404,
        content={
            "error": "NotFound",
            "description": "Endpoints disponíveis: GET /clima, GET /tanque, GET /health, POST .../op/query",
        },
    )


if __name__ == "__main__":
    log(f"Servidor FastAPI em http://0.0.0.0:{PORTA} | lat {LATITUDE} lon {LONGITUDE} | modo {MODO}")
    uvicorn.run(app, host="0.0.0.0", port=PORTA)