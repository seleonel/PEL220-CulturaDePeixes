import json
import os
import threading
import urllib.request
from contextlib import asynccontextmanager
import math
import random
import sys
from dataclasses import dataclass
from typing import Optional
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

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

class SalinityLevelResponse(BaseModel):
    """Resposta do endpoint de nível de salinidade"""
    salinidade_sensor_psu: float
    salinidade_real_psu: float
    osmolalidade_osm_kg: float
    desvio_pct: float
    balanco_psu_h: float
    timestamp: str
    hora: float


class SalinitySensorRequest(BaseModel):
    """Parâmetros de entrada para simulação do sensor de salinidade"""
    hora_dia: float = 12.0
    temp_c: float = 26.0
    biomassa_kg: float = 800.0
    peso_medio_peixe_g: float = 350.0
    nivel_algas: float = 0.6
    horas_desde_alimentacao: float = 6.0
    vazao_renovacao_m3_h: float = 0.0
    salinidade_agua_entrada_psu: float = 0.0
    taxa_evaporacao_pct_dia: float = 2.0


# ============================================================================
# Simulador de Sensor de Salinidade
# ============================================================================

class SimuladorSensorSalinidade:
    """
    Simula um sensor de salinidade em um tanque de aquicultura.
    
    Leva em consideração:
    - Mudanças de salinidade por evaporação
    - Mudanças por renovação de água (entrada/saída)
    - Excreção de peixes (ácido úrico, íons)
    - Consumo e liberação por algas
    - Absorção de minerais do sedimento
    - Dinâmica do sensor (atraso + ruído)
    
    Salinidade é medida em PSU (Practical Salinity Units)
    Osmolalidade é a concentração efetiva de soluto (osmoles/kg)
    """

    def __init__(self, config: TanqueConfig, salinidade_inicial_psu: float = 0.5):
        self.cfg = config
        self.salinidade_real = salinidade_inicial_psu
        self.salinidade_lida = salinidade_inicial_psu

    def calcular_osmolalidade(self, salinidade_psu: float) -> float:
        """
        Calcula osmolalidade (osmoles/kg) a partir de salinidade (PSU).
        Relação empírica: Osm ≈ 0.288 * PSU
        """
        return salinidade_psu * 0.288

    def calcular_evaporacao(self, hora_dia: float, taxa_evaporacao_pct_dia: float) -> float:
        """
        Calcula a taxa de evaporação horária.
        Maior evaporação durante o dia (sol).
        Taxa base em % do volume por dia.
        """
        # Maior evaporação entre 9h e 17h (sol forte)
        if 9.0 <= hora_dia <= 17.0:
            fator_horario = 1.0 + 0.5 * math.sin(math.pi * (hora_dia - 9.0) / 8.0)
        else:
            fator_horario = 0.3  # Noite: 30% da taxa base
        
        # Taxa horária = taxa diária / 24 * fator
        taxa_horaria_pct = (taxa_evaporacao_pct_dia / 100.0 / 24.0) * fator_horario
        return taxa_horaria_pct

    def calcular_excrecao_peixes(self, biomassa_kg: float, temp_c: float, 
                                 horas_desde_alimentacao: float) -> float:
        """
        Calcula a salinidade adicionada pela excreção dos peixes (mg/L/h).
        A excreção aumenta após alimentação e com temperatura maior.
        
        Peixes excretam principalmente ammonia (NH3), que se dissolve como sal.
        Taxa base: ~200 mg/kg/dia de excreção nitrogenada
        """
        taxa_excrecao_base_mg_kg_dia = 200.0 * (1.08 ** (temp_c - 25.0))
        
        # Pico de excreção pós-alimentação
        fator_alimentacao = 1.0
        if 0.0 <= horas_desde_alimentacao <= 4.0:
            fator_alimentacao += 0.6 * math.exp(-((horas_desde_alimentacao - 1.0) ** 2) / 1.5)
        
        # Converter de mg/kg/dia para aumento de salinidade (PSU/h)
        # Aproximação: 100 mg/L de excreção ≈ 0.05 PSU
        psu_por_100mg_l = 0.05
        taxa_horaria_mg_kg = (taxa_excrecao_base_mg_kg_dia / 24.0) * fator_alimentacao
        salinidade_adicionada = (biomassa_kg * taxa_horaria_mg_kg / self.cfg.volume_m3) * psu_por_100mg_l / 100.0
        
        return salinidade_adicionada

    def calcular_absorcao_algas(self, nivel_algas: float, temp_c: float) -> float:
        """
        Calcula a absorção de minerais pelas algas.
        Algas consomem principalmente nitrogênio e fosforo (reduzindo salinidade).
        Taxa base: ~50 mg/kg/dia de absorção
        """
        taxa_absorcao_base = 50.0 * nivel_algas * (1.05 ** (temp_c - 25.0))
        
        # Converter para PSU/h
        psu_por_100mg_l = 0.05
        taxa_horaria = (taxa_absorcao_base / 24.0 / 1000.0) * psu_por_100mg_l
        
        return -taxa_horaria  # Negativo porque reduz salinidade

    def step(
        self,
        dt_segundos: float,
        hora_dia: float,
        temp_c: float,
        biomassa_kg: float,
        peso_medio_peixe_g: float,
        nivel_algas: float = 0.6,
        horas_desde_alimentacao: float = 6.0,
        vazao_renovacao_m3_h: float = 0.0,
        salinidade_agua_entrada_psu: float = 0.0,
        taxa_evaporacao_pct_dia: float = 2.0,
    ) -> dict:
        """
        Avança a simulação em 'dt_segundos' e retorna os dados de salinidade.
        
        Mecanismos:
        1. Evaporação (concentra a salinidade)
        2. Renovação de água (dilui ou concentra)
        3. Excreção de peixes (adiciona salinidade)
        4. Absorção por algas (reduz salinidade)
        5. Absorção de minerais (contribui pouco)
        """
        dt_horas = dt_segundos / 3600.0
        
        # 1. Evaporação (concentra a salinidade)
        taxa_evaporacao = self.calcular_evaporacao(hora_dia, taxa_evaporacao_pct_dia)
        # A evaporação concentra a solução, aumentando PSU
        salinidade_por_evaporacao = self.salinidade_real * taxa_evaporacao
        
        # 2. Renovação de água (entrada/saída)
        # Saída: remove água com salinidade atual
        salinidade_por_saida = -self.salinidade_real * (vazao_renovacao_m3_h / self.cfg.volume_m3)
        # Entrada: adiciona água com salinidade de entrada
        salinidade_por_entrada = salinidade_agua_entrada_psu * (vazao_renovacao_m3_h / self.cfg.volume_m3)
        
        taxa_renovacao = salinidade_por_entrada + salinidade_por_saida
        
        # 3. Excreção dos peixes (adiciona salinidade)
        taxa_excrecao = self.calcular_excrecao_peixes(biomassa_kg, temp_c, horas_desde_alimentacao)
        
        # 4. Absorção por algas (reduz salinidade)
        taxa_absorcao_algas = self.calcular_absorcao_algas(nivel_algas, temp_c)
        
        # 5. Absorção de minerais do sedimento (pequena contribuição)
        taxa_sedimento = 0.001 * (1.03 ** (temp_c - 25.0))  # Muito lenta
        
        # Balanço de massa
        d_sal_dt = (
            salinidade_por_evaporacao
            + taxa_renovacao
            + taxa_excrecao
            + taxa_absorcao_algas
            + taxa_sedimento
        )
        
        # Atualizar salinidade real (nunca negativa, máximo 35 PSU)
        self.salinidade_real = max(0.0, min(35.0, self.salinidade_real + d_sal_dt * dt_horas))
        
        # Dinâmica do sensor (atraso de resposta + ruído gaussiano)
        # Sensor responde mais lentamente: ~30s de T90
        inercia_sensor_s = 30.0
        alfa_filtro = 1.0 - math.exp(-dt_segundos / max(0.1, inercia_sensor_s))
        self.salinidade_lida += alfa_filtro * (self.salinidade_real - self.salinidade_lida)
        ruido_sensor = 0.05  # ±0.05 PSU de ruído
        leitura_final = max(0.0, self.salinidade_lida + random.gauss(0.0, ruido_sensor))
        
        # Osmolalidade correspondente
        osmolalidade = self.calcular_osmolalidade(leitura_final)
        
        # Desvio percentual (quanto a leitura difere do valor real)
        desvio_pct = ((leitura_final - self.salinidade_real) / max(0.1, self.salinidade_real)) * 100.0
        
        return {
            "hora": round(hora_dia, 2),
            "salinidade_sensor_psu": round(leitura_final, 3),
            "salinidade_real_psu": round(self.salinidade_real, 3),
            "osmolalidade_osm_kg": round(osmolalidade, 4),
            "desvio_pct": round(desvio_pct, 2),
            "balanco_psu_h": round(d_sal_dt, 5),
        }


# Evita passos simultaneos no mesmo estado fisico do sensor.
_salinity_lock = threading.RLock()
_original_step = SimuladorSensorSalinidade.step

def _safe_step(self, *args, **kwargs):
    with _salinity_lock:
        return _original_step(self, *args, **kwargs)

SimuladorSensorSalinidade.step = _safe_step

ESP32_URL = os.getenv("ESP32_URL", "http://esp32-waterstation:8080/telemetry")
SENSOR_ID = os.getenv("SENSOR_ID", "salinity001")
TANK_ID = os.getenv("TANK_ID", "T001")
SEND_INTERVAL = max(1.0, float(os.getenv("SEND_INTERVAL", "5")))
SEND_TIMEOUT = float(os.getenv("SEND_TIMEOUT", "3"))
_stop_sender = threading.Event()


def enviar_medicoes():
    while not _stop_sender.is_set():
        try:
            # Reaproveita o calculo original. Cada chamada avanca 3600 s simulados.
            leitura = get_salinity_level()
            payload = {
                "sensor": "salinity",
                "sensorId": SENSOR_ID,
                "tankId": TANK_ID,
                "value": leitura.salinidade_sensor_psu,
            }
            request = urllib.request.Request(
                ESP32_URL,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(request, timeout=SEND_TIMEOUT) as response:
                print("[salinity] ESP32 HTTP", response.status, payload, flush=True)
        except Exception as error:
            print("[salinity] Falha na leitura/envio; nova tentativa:", error, flush=True)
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
    title="Water Station - Salinity Level Sensor",
    description="API para monitoramento de salinidade em tanques de aquicultura",
    version="1.0.0",
    lifespan=lifespan,
)

# Instância global do sensor
_sensor: Optional[SimuladorSensorSalinidade] = None


def get_sensor() -> SimuladorSensorSalinidade:
    """Retorna a instância global do sensor, criando se necessário"""
    global _sensor
    if _sensor is None:
        config = TanqueConfig()
        _sensor = SimuladorSensorSalinidade(config, salinidade_inicial_psu=0.5)
    return _sensor


@app.get("/", tags=["Health"])
def health_check():
    """Verifica se a API está funcionando"""
    return {
        "status": "ok",
        "service": "Water Station - Salinity Level Sensor",
        "version": "1.0.0"
    }


@app.get("/salinity-level", response_model=SalinityLevelResponse, tags=["Sensors"])
def get_salinity_level(
    hora_dia: Optional[float] = None,
    temp_c: Optional[float] = None,
    biomassa_kg: float = 800.0,
    peso_medio_peixe_g: float = 350.0,
    nivel_algas: float = 0.6,
    horas_desde_alimentacao: float = 6.0,
    vazao_renovacao_m3_h: float = 0.0,
    salinidade_agua_entrada_psu: float = 0.0,
    taxa_evaporacao_pct_dia: float = 2.0,
):
    """
    Retorna o nível de salinidade em tempo real.
    
    Se temperatura ou hora não forem fornecidas, busca dados climáticos em tempo real.
    
    **Parâmetros:**
    - `hora_dia`: Hora do dia (0-24) - usa hora atual se não fornecido
    - `temp_c`: Temperatura da água em °C - usa clima real se não fornecido
    - `biomassa_kg`: Biomassa total de peixes em kg (default: 800)
    - `peso_medio_peixe_g`: Peso médio dos peixes em gramas (default: 350)
    - `nivel_algas`: Nível de algas (0.0 a 1.0)
    - `horas_desde_alimentacao`: Horas desde a última alimentação
    - `vazao_renovacao_m3_h`: Vazão de renovação de água (m³/h)
    - `salinidade_agua_entrada_psu`: Salinidade da água de entrada (PSU)
    - `taxa_evaporacao_pct_dia`: Taxa de evaporação (% do volume/dia)
    
    **Retorno:**
    - `salinidade_sensor_psu`: Leitura do sensor (PSU)
    - `salinidade_real_psu`: Salinidade real no tanque (PSU)
    - `osmolalidade_osm_kg`: Osmolalidade (osmoles/kg)
    - `desvio_pct`: Desvio da leitura vs. real (%)
    - `balanco_psu_h`: Balanço de consumo/produção (PSU/h)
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
        
        sensor = get_sensor()
        resultado = sensor.step(
            dt_segundos=3600,
            hora_dia=hora_dia,
            temp_c=temp_c,
            biomassa_kg=biomassa_kg,
            peso_medio_peixe_g=peso_medio_peixe_g,
            nivel_algas=nivel_algas,
            horas_desde_alimentacao=horas_desde_alimentacao,
            vazao_renovacao_m3_h=vazao_renovacao_m3_h,
            salinidade_agua_entrada_psu=salinidade_agua_entrada_psu,
            taxa_evaporacao_pct_dia=taxa_evaporacao_pct_dia,
        )
        
        return SalinityLevelResponse(
            salinidade_sensor_psu=resultado["salinidade_sensor_psu"],
            salinidade_real_psu=resultado["salinidade_real_psu"],
            osmolalidade_osm_kg=resultado["osmolalidade_osm_kg"],
            desvio_pct=resultado["desvio_pct"],
            balanco_psu_h=resultado["balanco_psu_h"],
            timestamp=datetime.now().isoformat(),
            hora=resultado["hora"],
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao calcular salinidade: {str(e)}")


@app.post("/salinity-level", response_model=SalinityLevelResponse, tags=["Sensors"])
def calculate_salinity_level_post(request: SalinitySensorRequest):
    """
    Calcula o nível de salinidade com parâmetros no corpo da requisição.
    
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
            nivel_algas=request.nivel_algas,
            horas_desde_alimentacao=request.horas_desde_alimentacao,
            vazao_renovacao_m3_h=request.vazao_renovacao_m3_h,
            salinidade_agua_entrada_psu=request.salinidade_agua_entrada_psu,
            taxa_evaporacao_pct_dia=request.taxa_evaporacao_pct_dia,
        )
        
        return SalinityLevelResponse(
            salinidade_sensor_psu=resultado["salinidade_sensor_psu"],
            salinidade_real_psu=resultado["salinidade_real_psu"],
            osmolalidade_osm_kg=resultado["osmolalidade_osm_kg"],
            desvio_pct=resultado["desvio_pct"],
            balanco_psu_h=resultado["balanco_psu_h"],
            timestamp=datetime.now().isoformat(),
            hora=resultado["hora"],
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao calcular salinidade: {str(e)}")


@app.get("/salinity-level/simulation/24h", tags=["Sensors"])
def simulate_24h():
    """
    Simula 24 horas completas de leitura do sensor de salinidade.
    Retorna um array com leituras a cada hora.
    
    Simulação com:
    - Temperatura variando ao longo do dia
    - Evaporação variando com irradiância solar
    - Alimentação às 8h e 16h
    """
    try:
        config = TanqueConfig()
        sensor = SimuladorSensorSalinidade(config, salinidade_inicial_psu=0.5)
        
        resultados = []
        for minuto in range(0, 24 * 60, 60):
            hora = minuto / 60.0
            temp_agua = 26.0 + 2.5 * math.sin(math.pi * (hora - 9.0) / 12.0)
            horas_pos_racao = min((hora - 8.0) % 24, (hora - 16.0) % 24)
            
            resultado = sensor.step(
                dt_segundos=3600,
                hora_dia=hora,
                temp_c=temp_agua,
                biomassa_kg=800.0,
                peso_medio_peixe_g=350.0,
                nivel_algas=0.6,
                horas_desde_alimentacao=horas_pos_racao,
                taxa_evaporacao_pct_dia=2.0,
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
    
    print("Iniciando Water Station - Salinity Level Sensor API")
    print("Acesse a documentação em: http://localhost:8001/docs")
    
    uvicorn.run(app, host="0.0.0.0", port=8001)