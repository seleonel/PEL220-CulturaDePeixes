# Arquivo: src/sensors/oxygenLevel/tanqueConfig.py
import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


@dataclass
class TanqueConfig:
    """Configuração do tanque de tilápias"""
    volume_m3: float = float(os.getenv("VOLUME_M3", 50.0))
    area_superficial_m2: float = float(os.getenv("AREA_SUPERFICIAL_M2", 35.0))
    altitude_m: float = float(os.getenv("ALTITUDE_M", 750.0))
    sotr_aerador_kg_h: float = float(os.getenv("SOTR_AERADOR_KG_H", 1.2))
    alpha_aerador: float = float(os.getenv("ALPHA_AERADOR", 0.85))
    inercia_sensor_s: float = float(os.getenv("INERCIA_SENSOR_S", 15.0))
    ruido_sensor_mg_l: float = float(os.getenv("RUIDO_SENSOR_MG_L", 0.03))