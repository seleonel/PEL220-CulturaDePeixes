import json
import os
import random
import urllib.request
from datetime import datetime, timezone
from typing import Any

from dotenv import load_dotenv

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

def log(*args):
    print("[api-clima]", *args, flush=True)

# ---------------------------------------------------------------------------
# 1. Clima externo + cache (mesma lógica do seu script original)
# ---------------------------------------------------------------------------
def buscar_clima() -> dict[str, Any]:
    if MODO != "simulado":
        try:
            with urllib.request.urlopen(URL_API, timeout=5) as resposta:
                atual = json.load(resposta)["current"]
            return {
                "temperature": atual["temperature_2m"],
                "relativeHumidity": round(atual["relative_humidity_2m"] / 100, 2),
                "windSpeed": round(atual["wind_speed_10m"] / 3.6, 1),
                "dateObserved": atual["time"] + ":00Z",
                "source": "open-meteo",
            }
        except Exception as erro:
            log("API indisponível, usando valores simulados:", erro)

    return {
        "temperature": round(random.uniform(16, 30), 1),
        "relativeHumidity": round(random.uniform(0.4, 0.9), 2),
        "windSpeed": round(random.uniform(0, 6), 1),
        "dateObserved": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "simulado",
    }
    