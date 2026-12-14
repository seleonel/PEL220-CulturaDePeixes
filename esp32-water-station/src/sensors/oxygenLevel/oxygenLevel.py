import json
import os
import math
import threading
import random
import sys
import urllib.request
import urllib.error
from dataclasses import dataclass
from typing import Optional
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from contextlib import asynccontextmanager

# Support both relative imports (uvicorn) and direct script execution
try:
    from ..shared.tanqueConfig import TanqueConfig
    from ..shared.provedor_dados_climaticos import buscar_clima
except ImportError:
    # Fallback para execução direta do script
    sys.path.insert(0, str(Path(__file__).parent.parent))
    from shared.tanqueConfig import TanqueConfig
    from shared.provedor_dados_climaticos import buscar_clima

load_dotenv()

# ============================================================================
# API Response Models (Pydantic)
# ============================================================================

class OxygenLevelResponse(BaseModel):
    """Resposta do endpoint de nível de oxigênio"""
    od_sensor_mg_l: float
    od_real_mg_l: float
    od_saturacao_mg_l: float
    saturacao_pct: float
    balanco_mg_l_h: float
    timestamp: str
    hora: float


class TanqueSensorRequest(BaseModel):
    """Parâmetros de entrada para simulação do sensor"""
    hora_dia: float = 12.0
    temp_c: float = 26.0
    biomassa_kg: float = 800.0
    peso_medio_peixe_g: float = 350.0
    aerador_ligado: bool = False
    nivel_algas: float = 0.6
    carga_organica: float = 0.4
    horas_desde_alimentacao: float = 6.0
    vazao_renovacao_m3_h: float = 0.0
    od_agua_entrada_mg_l: float = 7.0
    vento_m_s: float = 1.5
    cobertura_nuvens: float = 0.1


# ============================================================================
# Simulador de Sensor de Oxigênio Dissolvido
# ============================================================================

class SimuladorSensorOD:
    """
    Simula um sensor de oxigênio dissolvido (OD) em um tanque de aquicultura.
    
    Leva em consideração:
    - Fotossíntese do fitoplâncton
    - Reaeração natural e mecânica
    - Renovação de água
    - Respiração dos peixes
    - Consumo por algas e decomposição bacteriana
    - Dinâmica do sensor (atraso + ruído)
    """

    def __init__(self, config: TanqueConfig, od_inicial_mg_l: float = 6.5):
        self.cfg = config
        self.od_real = od_inicial_mg_l
        self.od_lido = od_inicial_mg_l

    def calcular_od_saturacao(self, temp_c: float) -> float:
        """
        Calcula o OD de saturação (mg/L) para água doce (salinidade = 0)
        ajustado pela temperatura (equação de Benson & Krause) e altitude.
        """
        tk = temp_c + 273.15
        ln_od = (
            -139.34411
            + (1.575701e5 / tk)
            - (6.642308e7 / (tk**2))
            + (1.243800e10 / (tk**3))
            - (8.621949e11 / (tk**4))
        )
        od_nivel_mar = math.exp(ln_od)

        # Correção barométrica pela altitude
        fator_altitude = math.exp(-self.cfg.altitude_m / 8434.5)
        return od_nivel_mar * fator_altitude

    def calcular_irradiancia_solar(self, hora_dia: float, cobertura_nuvens: float) -> float:
        """
        Estima irradiância solar relativa (0.0 a 1.0) com base na hora (0-24)
        e nebulosidade (0.0 = céu limpo, 1.0 = totalmente nublado).
        """
        if hora_dia < 6.0 or hora_dia > 18.0:
            return 0.0
        sol_base = math.sin(math.pi * (hora_dia - 6.0) / 12.0)
        fator_nuvens = 1.0 - (0.75 * max(0.0, min(1.0, cobertura_nuvens)))
        return sol_base * fator_nuvens

    def step(
        self,
        dt_segundos: float,
        hora_dia: float,
        temp_c: float,
        biomassa_kg: float,
        peso_medio_peixe_g: float,
        aerador_ligado: bool,
        nivel_algas: float = 0.5,
        carga_organica: float = 0.4,
        horas_desde_alimentacao: float = 6.0,
        vazao_renovacao_m3_h: float = 0.0,
        od_agua_entrada_mg_l: float = 7.0,
        vento_m_s: float = 1.5,
        cobertura_nuvens: float = 0.1,
    ) -> dict:
        """
        Avança a simulação em 'dt_segundos' e retorna os dados do tanque e a leitura do sensor.
        Todas as taxas internas são calculadas em mg/(L * hora) e convertidas para dt_segundos.
        """
        dt_horas = dt_segundos / 3600.0
        od_sat = self.calcular_od_saturacao(temp_c)
        fator_temp = 1.024 ** (temp_c - 20.0)

        # 1. ENTRADA: Fotossíntese do fitoplâncton (mg/L/h)
        luz = self.calcular_irradiancia_solar(hora_dia, cobertura_nuvens)
        taxa_fotossintese = 1.8 * nivel_algas * luz * (1.015 ** (temp_c - 25.0))

        # 2. ENTRADA / SAÍDA: Troca gasosa natural com a atmosfera (reaeração superficial)
        profundidade_m = self.cfg.volume_m3 / self.cfg.area_superficial_m2
        kl_m_h = (0.02 + 0.015 * (vento_m_s ** 1.5)) * fator_temp
        kla_natural = kl_m_h / profundidade_m
        taxa_atmosfera = kla_natural * (od_sat - self.od_real)

        # 3. ENTRADA: Aeração mecânica (mg/L/h)
        taxa_aerador = 0.0
        if aerador_ligado and od_sat > self.od_real:
            aotr_max_mg_l_h = (
                (self.cfg.sotr_aerador_kg_h * 1000.0 / self.cfg.volume_m3)
                * self.cfg.alpha_aerador
                * fator_temp
            )
            taxa_aerador = aotr_max_mg_l_h * ((od_sat - self.od_real) / od_sat)

        # 4. ENTRADA / SAÍDA: Renovação de água
        taxa_renovacao = (vazao_renovacao_m3_h / self.cfg.volume_m3) * (
            od_agua_entrada_mg_l - self.od_real
        )

        # 5. SAÍDA: Respiração das tilápias (mg/L/h)
        consumo_base_mg_kg_h = 180.0 * ((peso_medio_peixe_g / 250.0) ** -0.2) * (1.06 ** (temp_c - 25.0))
        
        # Pico metabólico pós-alimentação
        fator_digestao = 1.0
        if 0.0 <= horas_desde_alimentacao <= 5.0:
            fator_digestao += 0.45 * math.exp(-((horas_desde_alimentacao - 1.5) ** 2) / 2.0)

        # Estresse hipóxico
        fator_hipoxia = min(1.0, max(0.2, self.od_real / 2.5))

        consumo_peixes = (
            (biomassa_kg * consumo_base_mg_kg_h * fator_digestao * fator_hipoxia)
            / (self.cfg.volume_m3 * 1000.0)
        )

        # 6. SAÍDA: Respiração das algas
        consumo_algas = 0.35 * nivel_algas * fator_temp

        # 7. SAÍDA: Decomposição bacteriana / sedimento (DBO)
        consumo_bacterias = 0.25 * carga_organica * (1.05 ** (temp_c - 25.0))

        # Balanço de massa
        d_od_dt = (
            taxa_fotossintese
            + taxa_atmosfera
            + taxa_aerador
            + taxa_renovacao
            - consumo_peixes
            - consumo_algas
            - consumo_bacterias
        )

        self.od_real = max(0.0, self.od_real + d_od_dt * dt_horas)

        # 8. Comportamento físico do sensor (atraso de resposta + ruído gaussiano)
        alfa_filtro = 1.0 - math.exp(-dt_segundos / max(0.1, self.cfg.inercia_sensor_s))
        self.od_lido += alfa_filtro * (self.od_real - self.od_lido)
        leitura_final = max(0.0, self.od_lido + random.gauss(0.0, self.cfg.ruido_sensor_mg_l))

        return {
            "hora": round(hora_dia, 2),
            "od_sensor_mg_l": round(leitura_final, 2),
            "od_real_mg_l": round(self.od_real, 2),
            "od_saturacao_mg_l": round(od_sat, 2),
            "saturacao_pct": round((leitura_final / od_sat) * 100.0, 1),
            "balanco_mg_l_h": round(d_od_dt, 3),
        }


# O estado do sensor e compartilhado entre endpoints e emissor periodico.
_step_lock = threading.RLock()
_original_step = SimuladorSensorOD.step

def _synchronized_step(self, *args, **kwargs):
    with _step_lock:
        return _original_step(self, *args, **kwargs)

SimuladorSensorOD.step = _synchronized_step

ESP32_URL = os.getenv("ESP32_URL", "http://esp32-waterstation:8080/telemetry")
SENSOR_ID = os.getenv("SENSOR_ID", "oxygen001")
TANK_ID = os.getenv("TANK_ID", "T001")
SEND_INTERVAL = max(1.0, float(os.getenv("SEND_INTERVAL", "5")))
SEND_TIMEOUT = float(os.getenv("SEND_TIMEOUT", "3"))
_stop_sender = threading.Event()


def enviar_medicoes():
    while not _stop_sender.is_set():
        try:
            # Reutiliza o endpoint original e sua logica de calculo.
            # Nota: cada leitura avanca 3600 s de tempo SIMULADO.
            leitura = get_oxygen_level()
            payload = {
                "sensor": "oxygen",
                "sensorId": SENSOR_ID,
                "tankId": TANK_ID,
                "value": leitura.od_sensor_mg_l,
            }
            request = urllib.request.Request(
                ESP32_URL,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=SEND_TIMEOUT) as response:
                print("[oxygen] ESP32 HTTP", response.status, payload, flush=True)
        except Exception as error:
            print("[oxygen] Falha na leitura ou envio; tentando novamente:", error, flush=True)
        _stop_sender.wait(SEND_INTERVAL)


@asynccontextmanager
async def lifespan(app):
    _stop_sender.clear()
    worker = threading.Thread(target=enviar_medicoes, daemon=True)
    worker.start()
    try:
        yield
    finally:
        _stop_sender.set()
        worker.join(timeout=SEND_TIMEOUT + 1)


# ============================================================================
# FastAPI Application e Endpoints
# ============================================================================

app = FastAPI(
    title="Water Station - Oxygen Level Sensor",
    description="API para monitoramento de oxigênio dissolvido em tanques de aquicultura",
    version="1.0.0",
    lifespan=lifespan,
)

# Instância global do sensor (pode ser gerenciada melhor com dependency injection)
_sensor: Optional[SimuladorSensorOD] = None


def get_sensor() -> SimuladorSensorOD:
    """Retorna a instância global do sensor, criando se necessário"""
    global _sensor
    if _sensor is None:
        config = TanqueConfig()
        _sensor = SimuladorSensorOD(config, od_inicial_mg_l=6.5)
    return _sensor


@app.get("/", tags=["Health"])
def health_check():
    """Verifica se a API está funcionando"""
    return {
        "status": "ok",
        "service": "Water Station - Oxygen Level Sensor",
        "version": "1.0.0"
    }


@app.get("/oxygen-level", response_model=OxygenLevelResponse, tags=["Sensors"])
def get_oxygen_level(
    hora_dia: Optional[float] = None,
    temp_c: Optional[float] = None,
    biomassa_kg: float = 800.0,
    peso_medio_peixe_g: float = 350.0,
    aerador_ligado: bool = False,
    nivel_algas: float = 0.6,
    carga_organica: float = 0.4,
    horas_desde_alimentacao: float = 6.0,
    vazao_renovacao_m3_h: float = 0.0,
    od_agua_entrada_mg_l: float = 7.0,
    vento_m_s: Optional[float] = None,
    cobertura_nuvens: Optional[float] = None,
):
    """
    Retorna o nível de oxigênio dissolvido (OD) em tempo real.
    
    Se temperatura ou hora não forem fornecidas, busca dados climáticos em tempo real.
    
    **Parâmetros:**
    - `hora_dia`: Hora do dia (0-24) - usa hora atual se não fornecido
    - `temp_c`: Temperatura da água em °C - usa clima real se não fornecido
    - `biomassa_kg`: Biomassa total de peixes em kg (default: 800)
    - `peso_medio_peixe_g`: Peso médio dos peixes em gramas (default: 350)
    - `aerador_ligado`: Se o aerador está ligado (true/false)
    - `nivel_algas`: Nível de algas (0.0 a 1.0)
    - `carga_organica`: Carga orgânica no tanque (0.0 a 1.0)
    - `horas_desde_alimentacao`: Horas desde a última alimentação
    - `vazao_renovacao_m3_h`: Vazão de renovação de água (m³/h)
    - `od_agua_entrada_mg_l`: OD da água de entrada (mg/L)
    - `vento_m_s`: Velocidade do vento (m/s) - usa clima real se não fornecido
    - `cobertura_nuvens`: Cobertura de nuvens (0.0 a 1.0) - usa clima real se não fornecido
    
    **Retorno:**
    - `od_sensor_mg_l`: Leitura do sensor (mg/L)
    - `od_real_mg_l`: OD real no tanque (mg/L)
    - `od_saturacao_mg_l`: OD de saturação (mg/L)
    - `saturacao_pct`: Percentual de saturação
    - `balanco_mg_l_h`: Balanço de consumo/produção (mg/L/h)
    - `timestamp`: Timestamp da leitura
    - `hora`: Hora simulada
    """
    try:
        # Se temperatura não foi fornecida, busca do clima real
        if temp_c is None:
            try:
                clima = buscar_clima()
                temp_c = float(clima.get("temperature", 26.0))
            except Exception:
                temp_c = 26.0  # Fallback
        
        # Se hora não foi fornecida, usa hora atual
        if hora_dia is None:
            hora_dia = float(datetime.now().hour)
        
        # Se vento não foi fornecido, busca do clima real
        if vento_m_s is None:
            try:
                clima = buscar_clima()
                # Converter de m/s para valores típicos
                vento_m_s = float(clima.get("windSpeed", 1.5))
            except Exception:
                vento_m_s = 1.5  # Fallback
        
        # Se cobertura de nuvens não foi fornecida, estima do clima real
        if cobertura_nuvens is None:
            try:
                clima = buscar_clima()
                # Estimar cobertura de nuvens da umidade relativa
                umidade = float(clima.get("relativeHumidity", 0.5))
                cobertura_nuvens = max(0.0, min(1.0, umidade * 1.2 - 0.2))
            except Exception:
                cobertura_nuvens = 0.1  # Fallback
        
        sensor = get_sensor()
        resultado = sensor.step(
            dt_segundos=3600,  # 1 hora por requisição
            hora_dia=hora_dia,
            temp_c=temp_c,
            biomassa_kg=biomassa_kg,
            peso_medio_peixe_g=peso_medio_peixe_g,
            aerador_ligado=aerador_ligado,
            nivel_algas=nivel_algas,
            carga_organica=carga_organica,
            horas_desde_alimentacao=horas_desde_alimentacao,
            vazao_renovacao_m3_h=vazao_renovacao_m3_h,
            od_agua_entrada_mg_l=od_agua_entrada_mg_l,
            vento_m_s=vento_m_s,
            cobertura_nuvens=cobertura_nuvens,
        )
        
        return OxygenLevelResponse(
            od_sensor_mg_l=resultado["od_sensor_mg_l"],
            od_real_mg_l=resultado["od_real_mg_l"],
            od_saturacao_mg_l=resultado["od_saturacao_mg_l"],
            saturacao_pct=resultado["saturacao_pct"],
            balanco_mg_l_h=resultado["balanco_mg_l_h"],
            timestamp=datetime.now().isoformat(),
            hora=resultado["hora"],
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao calcular nível de oxigênio: {str(e)}")


@app.post("/oxygen-level", response_model=OxygenLevelResponse, tags=["Sensors"])
def calculate_oxygen_level_post(request: TanqueSensorRequest):
    """
    Calcula o nível de oxigênio dissolvido com parâmetros no corpo da requisição.
    
    Útil para requisições com muitos parâmetros ou quando você quer enviar dados estruturados.
    """
    try:
        sensor = get_sensor()
        resultado = sensor.step(
            dt_segundos=3600,
            hora_dia=request.hora_dia,
            temp_c=request.temp_c,
            biomassa_kg=request.biomassa_kg,
            peso_medio_peixe_g=request.peso_medio_peixe_g,
            aerador_ligado=request.aerador_ligado,
            nivel_algas=request.nivel_algas,
            carga_organica=request.carga_organica,
            horas_desde_alimentacao=request.horas_desde_alimentacao,
            vazao_renovacao_m3_h=request.vazao_renovacao_m3_h,
            od_agua_entrada_mg_l=request.od_agua_entrada_mg_l,
            vento_m_s=request.vento_m_s,
            cobertura_nuvens=request.cobertura_nuvens,
        )
        
        return OxygenLevelResponse(
            od_sensor_mg_l=resultado["od_sensor_mg_l"],
            od_real_mg_l=resultado["od_real_mg_l"],
            od_saturacao_mg_l=resultado["od_saturacao_mg_l"],
            saturacao_pct=resultado["saturacao_pct"],
            balanco_mg_l_h=resultado["balanco_mg_l_h"],
            timestamp=datetime.now().isoformat(),
            hora=resultado["hora"],
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao calcular nível de oxigênio: {str(e)}")


@app.get("/oxygen-level/simulation/24h", tags=["Sensors"])
def simulate_24h():
    """
    Simula 24 horas completas de leitura do sensor de oxigênio.
    Retorna um array com leituras a cada hora.
    """
    try:
        config = TanqueConfig()
        sensor = SimuladorSensorOD(config, od_inicial_mg_l=6.0)
        
        resultados = []
        for minuto in range(0, 24 * 60, 60):
            hora = minuto / 60.0
            temp_agua = 26.0 + 2.5 * math.sin(math.pi * (hora - 9.0) / 12.0)
            ligar_aerador = (hora < 6.5 or hora > 21.0) or (sensor.od_lido < 4.5)
            horas_pos_racao = min((hora - 8.0) % 24, (hora - 16.0) % 24)

            resultado = sensor.step(
                dt_segundos=3600,
                hora_dia=hora,
                temp_c=temp_agua,
                biomassa_kg=800.0,
                peso_medio_peixe_g=350.0,
                aerador_ligado=ligar_aerador,
                nivel_algas=0.6,
                carga_organica=0.4,
                horas_desde_alimentacao=horas_pos_racao,
            )
            resultados.append({
                **resultado,
                "timestamp": datetime.now().isoformat()
            })
        
        return {
            "simulacao": "24h",
            "total_leituras": len(resultados),
            "dados": resultados
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao simular 24h: {str(e)}")


if __name__ == "__main__":
    import uvicorn
    
    print("🌊 Iniciando Water Station - Oxygen Level Sensor API")
    print("📊 Acesse a documentação em: http://localhost:8000/docs")
    
    uvicorn.run(app, host="0.0.0.0", port=8000)
