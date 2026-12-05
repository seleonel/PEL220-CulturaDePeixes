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

class PHLevelResponse(BaseModel):
    """Resposta do endpoint de nível de pH"""
    ph_sensor: float
    ph_real: float
    alcalinidade_meq_l: float
    desvio_pct: float
    taxa_neutralizacao: float
    timestamp: str
    hora: float


class PHSensorRequest(BaseModel):
    """Parâmetros de entrada para simulação do sensor de pH"""
    hora_dia: float = 12.0
    temp_c: float = 26.0
    biomassa_kg: float = 800.0
    peso_medio_peixe_g: float = 350.0
    nivel_algas: float = 0.6
    horas_desde_alimentacao: float = 6.0
    vazao_renovacao_m3_h: float = 0.0
    ph_agua_entrada: float = 7.0
    alcalinidade_meq_l: float = 2.0


# ============================================================================
# Simulador de Sensor de pH
# ============================================================================

class SimuladorSensorPH:
    """
    Simula um sensor de pH em um tanque de aquicultura.
    
    Leva em consideração:
    - Respiração dos peixes (produz CO2 → reduz pH)
    - Fotossíntese de algas (consome CO2 → aumenta pH)
    - Decomposição bacteriana (produz ácidos → reduz pH)
    - Nitrificação (produz HNO3 → reduz pH)
    - Renovação de água (dilui ácidos/bases)
    - Tamponamento da alcalinidade (buffer effect)
    - Dinâmica do sensor (atraso + ruído)
    
    pH é uma medida de acidez/basicidade (escala 0-14).
    Para aquicultura, pH ótimo é 6.5-8.5 (geralmente ~7.0-7.5)
    """

    def __init__(self, config: TanqueConfig, ph_inicial: float = 7.0, alcalinidade_meq_l: float = 2.0):
        self.cfg = config
        self.ph_real = ph_inicial
        self.ph_lido = ph_inicial
        self.alcalinidade_meq_l = alcalinidade_meq_l
        self.aco2_mmol_l = self._ph_alcalinidade_para_aco2(ph_inicial, alcalinidade_meq_l)

    def _ph_alcalinidade_para_aco2(self, ph: float, alcalinidade_meq_l: float) -> float:
        """
        Converte pH e alcalinidade para concentração de CO2 ativo (mmol/L).
        Sistema de tamponamento carbonato:
        - Alcalinidade ≈ [HCO3-] + 2*[CO3-2]
        - pH controla a distribuição entre CO2, HCO3- e CO3-2
        
        Fórmula simplificada baseada em equilíbrio de carbonatos.
        """
        # Constantes de dissociação a ~25°C
        ka1 = 4.3e-7  # H2CO3 ↔ H+ + HCO3-
        ka2 = 4.7e-11  # HCO3- ↔ H+ + CO3-2
        
        h = 10 ** (-ph)
        
        # Fração de cada espécie
        alpha0 = h**2 / (h**2 + h*ka1 + ka1*ka2)
        alpha1 = h*ka1 / (h**2 + h*ka1 + ka1*ka2)
        alpha2 = ka1*ka2 / (h**2 + h*ka1 + ka1*ka2)
        
        # [HCO3-] ≈ alcalinidade (simplificado)
        # [CO2 ativo] = [H2CO3] ≈ alcalinidade * alpha0 / alpha1
        if alpha1 > 1e-10:
            aco2 = (alcalinidade_meq_l * 1000.0) * (alpha0 / alpha1)
        else:
            aco2 = 50.0  # Valor padrão se cálculo falhar
        
        return max(1.0, min(100.0, aco2))  # Limita entre 1-100 mmol/L

    def _aco2_para_ph(self, aco2_mmol_l: float, alcalinidade_meq_l: float) -> float:
        """
        Calcula pH a partir de CO2 ativo e alcalinidade.
        Usa a equação de Henderson-Hasselbalch adaptada para sistema de carbonatos.
        """
        ka1 = 4.3e-7
        
        # Simplificação: pH ≈ pKa1 + log([HCO3-] / [H2CO3])
        # Onde [H2CO3] ∝ aco2 e [HCO3-] ∝ alcalinidade
        pka1 = -math.log10(ka1)
        
        if aco2_mmol_l > 0.1:
            ph = pka1 + math.log10((alcalinidade_meq_l * 1000.0) / aco2_mmol_l)
        else:
            ph = 8.3  # pH básico quando não há CO2
        
        return max(5.0, min(10.0, ph))  # Limita pH a 5-10

    def calcular_producao_co2_respiracao(self, biomassa_kg: float, temp_c: float) -> float:
        """
        Calcula a taxa de produção de CO2 pela respiração dos peixes (mmol/L/h).
        Taxa base: ~100 mg CO2/kg/dia a 25°C
        Q10 ≈ 2.0 (duplica a cada 10°C)
        """
        taxa_base_mg_kg_dia = 100.0 * (2.0 ** ((temp_c - 25.0) / 10.0))
        
        # Converter mg CO2/kg/dia para mmol/L/h
        # PM CO2 = 44 g/mol = 44000 mg/mol
        # 1 mmol/L = 1 mol em 1000L
        mmol_por_mg = 1.0 / 44.0
        taxa_horaria_mmol_kg = (taxa_base_mg_kg_dia / 24.0) * mmol_por_mg
        
        # Total = taxa por kg × biomassa / volume
        taxa_total = (taxa_horaria_mmol_kg * biomassa_kg / self.cfg.volume_m3) * 1000.0
        
        return taxa_total

    def calcular_consumo_co2_fotossintese(self, hora_dia: float, nivel_algas: float, cobertura_nuvens: float) -> float:
        """
        Calcula a taxa de consumo de CO2 pela fotossíntese de algas (mmol/L/h).
        Consumo máximo: ~50 mmol/L/h em condições ideais.
        Reduz com a hora do dia (noite = zero) e cobertura de nuvens.
        """
        # Irradiância relativa
        if hora_dia < 6.0 or hora_dia > 18.0:
            irradiancia = 0.0
        else:
            irradiancia = math.sin(math.pi * (hora_dia - 6.0) / 12.0)
        
        # Fator de nebulosidade
        fator_nuvens = 1.0 - (0.75 * max(0.0, min(1.0, cobertura_nuvens)))
        
        # Taxa máxima reduzida pelo nível de algas e luz
        taxa_max_mmol_l_h = 50.0 * nivel_algas
        taxa_atual = taxa_max_mmol_l_h * irradiancia * fator_nuvens
        
        return taxa_atual

    def calcular_producao_co2_decomposicao(self, carga_organica: float, temp_c: float) -> float:
        """
        Calcula a taxa de produção de CO2 pela decomposição bacteriana (mmol/L/h).
        Taxa base proporcional à carga orgânica.
        Q10 ≈ 2.5
        """
        taxa_base_mmol_l_h = 10.0 * carga_organica
        fator_temp = 2.5 ** ((temp_c - 25.0) / 10.0)
        
        return taxa_base_mmol_l_h * fator_temp

    def calcular_producao_acido_nitrificacao(self, biomassa_kg: float, temp_c: float) -> float:
        """
        Calcula a taxa de produção de ácido pela nitrificação (redução de pH equivalente em mmol H+/L/h).
        A nitrificação (NH3 → NO3-) produz ácido (HNO3).
        Taxa base: ~50 mg HNO3-eq/kg/dia
        """
        taxa_base_mg_kg_dia = 50.0 * (1.08 ** (temp_c - 25.0))
        
        # Converter para mmol/L/h (PM HNO3 ≈ 63, mas contamos apenas H+)
        mmol_por_mg = 1.0 / 63.0
        taxa_horaria_mmol = (taxa_base_mg_kg_dia / 24.0) * mmol_por_mg * biomassa_kg / self.cfg.volume_m3 * 1000.0
        
        return taxa_horaria_mmol

    def calcular_neutralizacao_por_alcalinidade(self, h_adicionado_mmol_l, alcalinidade_meq_l: float) -> float:
        """
        Calcula a neutralização de ácido pela alcalinidade (buffer effect).
        Alcalinidade neutraliza até sua capacidade.
        1 meq/L ≈ 1 mmol/L de capacidade de neutralização.
        """
        # Capacidade de neutralização disponível
        capacidade = alcalinidade_meq_l * 1000.0  # em mmol/L
        
        # Fração neutralizada (0.0 a 1.0)
        if h_adicionado_mmol_l > 0.1:
            fracao_neutralizada = min(1.0, capacidade / h_adicionado_mmol_l)
        else:
            fracao_neutralizada = 1.0
        
        return fracao_neutralizada

    def step(
        self,
        dt_segundos: float,
        hora_dia: float,
        temp_c: float,
        biomassa_kg: float,
        peso_medio_peixe_g: float,
        nivel_algas: float = 0.6,
        carga_organica: float = 0.4,
        horas_desde_alimentacao: float = 6.0,
        vazao_renovacao_m3_h: float = 0.0,
        ph_agua_entrada: float = 7.0,
        vento_m_s: float = 1.5,
        cobertura_nuvens: float = 0.1,
    ) -> dict:
        """
        Avança a simulação em 'dt_segundos' e retorna os dados de pH.
        
        Mecanismos:
        1. Produção de CO2 pela respiração (reduz pH)
        2. Consumo de CO2 pela fotossíntese (aumenta pH)
        3. Produção de CO2 pela decomposição (reduz pH)
        4. Produção de ácido pela nitrificação (reduz pH)
        5. Renovação de água (dilui ácidos/bases)
        6. Tamponamento pela alcalinidade (buffer)
        """
        dt_horas = dt_segundos / 3600.0

        # ===== CÁLCULO DE TAXAS DE MUDANÇA DE CO2 =====
        
        # 1. Respiração dos peixes (aumenta CO2)
        taxa_respiracao = self.calcular_producao_co2_respiracao(biomassa_kg, temp_c)
        
        # 2. Fotossíntese de algas (reduz CO2)
        taxa_fotossintese = self.calcular_consumo_co2_fotossintese(hora_dia, nivel_algas, cobertura_nuvens)
        
        # 3. Decomposição (aumenta CO2)
        taxa_decomposicao = self.calcular_producao_co2_decomposicao(carga_organica, temp_c)
        
        # 4. Nitrificação (produz ácido, equivalente a aumento de CO2 ativo)
        taxa_nitrificacao = self.calcular_producao_acido_nitrificacao(biomassa_kg, temp_c)
        
        # ===== BALANÇO DE CO2 E RENOVAÇÃO =====
        
        # Taxa líquida de mudança de CO2 (mmol/L/h)
        taxa_liquida_co2 = taxa_respiracao - taxa_fotossintese + taxa_decomposicao + taxa_nitrificacao
        
        # Efeito da renovação de água (dilui CO2 e restaura pH)
        if vazao_renovacao_m3_h > 0.0:
            # Taxa de renovação por hora
            fracao_renovacao = vazao_renovacao_m3_h / self.cfg.volume_m3
            
            # Calcula pH da água de entrada
            ph_entrada = ph_agua_entrada
            aco2_entrada = self._ph_alcalinidade_para_aco2(ph_entrada, 2.0)
            
            # Dilui CO2 e pH em direção ao da água de entrada
            taxa_liquida_co2 -= fracao_renovacao * (self.aco2_mmol_l - aco2_entrada)
        
        # Atualiza CO2 ativo
        self.aco2_mmol_l += taxa_liquida_co2 * dt_horas
        self.aco2_mmol_l = max(1.0, min(100.0, self.aco2_mmol_l))
        
        # ===== CÁLCULO DO pH =====
        
        # pH real baseado no CO2 ativo e alcalinidade
        self.ph_real = self._aco2_para_ph(self.aco2_mmol_l, self.alcalinidade_meq_l)
        
        # ===== DINÂMICA DO SENSOR =====
        
        # Atraso do sensor (time constant de ~5 minutos = 0.3 horas)
        tau_sensor_horas = 0.3
        alpha_sensor = min(1.0, dt_horas / tau_sensor_horas)
        self.ph_lido = self.ph_lido + alpha_sensor * (self.ph_real - self.ph_lido)
        
        # Ruído do sensor (± 0.1 pH)
        ruido = random.gauss(0.0, 0.05)
        self.ph_lido += ruido
        self.ph_lido = max(5.0, min(10.0, self.ph_lido))
        
        # ===== DESVIO DO SENSOR =====
        
        desvio_pct = abs((self.ph_lido - self.ph_real) / self.ph_real * 100.0) if self.ph_real > 0 else 0.0
        
        # ===== TAXA DE NEUTRALIZAÇÃO =====
        
        # Taxa de mudança do pH (unidades pH por hora)
        taxa_neutralizacao = taxa_liquida_co2 / 10.0  # Escala simplificada
        
        return {
            "ph_sensor": round(self.ph_lido, 2),
            "ph_real": round(self.ph_real, 2),
            "alcalinidade_meq_l": round(self.alcalinidade_meq_l, 3),
            "desvio_pct": round(desvio_pct, 2),
            "taxa_neutralizacao": round(taxa_neutralizacao, 3),
            "hora": round(hora_dia, 1),
        }


# ============================================================================
# Instância Global do Sensor
# ============================================================================

sensor_instance = None


def get_sensor() -> SimuladorSensorPH:
    """Obtém ou cria a instância global do sensor"""
    global sensor_instance
    if sensor_instance is None:
        config = TanqueConfig()
        sensor_instance = SimuladorSensorPH(config, ph_inicial=7.0, alcalinidade_meq_l=2.0)
    return sensor_instance


# Sincroniza os passos do simulador entre requisicoes e publicacao.
_ph_lock = threading.RLock()
_original_step = SimuladorSensorPH.step

def _safe_step(self, *args, **kwargs):
    with _ph_lock:
        return _original_step(self, *args, **kwargs)

SimuladorSensorPH.step = _safe_step

ESP32_URL = os.getenv("ESP32_URL", "http://esp32-waterstation:8080/telemetry")
SENSOR_ID = os.getenv("SENSOR_ID", "ph001")
TANK_ID = os.getenv("TANK_ID", "T001")
SEND_INTERVAL = max(1.0, float(os.getenv("SEND_INTERVAL", "5")))
SEND_TIMEOUT = float(os.getenv("SEND_TIMEOUT", "3"))
_stop = threading.Event()


def enviar_medicoes():
    while not _stop.is_set():
        try:
            leitura = get_ph_level()
            payload = {"sensor": "ph", "sensorId": SENSOR_ID,
                       "tankId": TANK_ID, "value": leitura.ph_sensor}
            request = urllib.request.Request(
                ESP32_URL, data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(request, timeout=SEND_TIMEOUT) as response:
                print("[ph] ESP32 HTTP", response.status, payload, flush=True)
        except Exception as error:
            print("[ph] Erro na leitura/envio; proximo ciclo:", error, flush=True)
        _stop.wait(SEND_INTERVAL)


@asynccontextmanager
async def lifespan(app):
    _stop.clear()
    worker = threading.Thread(target=enviar_medicoes, daemon=True)
    worker.start()
    try:
        yield
    finally:
        _stop.set()
        worker.join(timeout=SEND_TIMEOUT + 1)


# ============================================================================
# FastAPI App
# ============================================================================

app = FastAPI(
    title="Water Station - pH Level Sensor API",
    description="API de simulação de sensor de pH em tanque de aquicultura",
    version="1.0.0",
    lifespan=lifespan,
)

# Inicializa o sensor na startup
_ = get_sensor()
print("🌊 Iniciando Water Station - pH Level Sensor API")
print("📊 Acesse a documentação em: http://localhost:8003/docs")


@app.get("/", tags=["Info"])
def read_root():
    """Informações sobre a API"""
    return {
        "name": "Water Station - pH Level Sensor",
        "version": "1.0.0",
        "endpoints": {
            "GET /ph-level": "Retorna nível de pH em tempo real",
            "POST /ph-level/simulate": "Simula mudança de pH com parâmetros customizados",
        },
    }


@app.get("/ph-level", response_model=PHLevelResponse, tags=["Sensors"])
def get_ph_level(
    hora_dia: Optional[float] = None,
    temp_c: Optional[float] = None,
    biomassa_kg: float = 800.0,
    peso_medio_peixe_g: float = 350.0,
    nivel_algas: float = 0.6,
    carga_organica: float = 0.4,
    horas_desde_alimentacao: float = 6.0,
    vazao_renovacao_m3_h: float = 0.0,
    ph_agua_entrada: float = 7.0,
    vento_m_s: Optional[float] = None,
    cobertura_nuvens: Optional[float] = None,
):
    """
    Retorna o nível de pH em tempo real.
    
    Se temperatura ou hora não forem fornecidas, busca dados climáticos em tempo real.
    
    **Parâmetros:**
    - `hora_dia`: Hora do dia (0-24) - usa hora atual se não fornecido
    - `temp_c`: Temperatura da água em °C - usa clima real se não fornecido
    - `biomassa_kg`: Biomassa total de peixes em kg (default: 800)
    - `peso_medio_peixe_g`: Peso médio dos peixes em gramas (default: 350)
    - `nivel_algas`: Nível de algas (0.0 a 1.0) - afeta consumo de CO2
    - `carga_organica`: Carga orgânica no tanque (0.0 a 1.0) - afeta decomposição
    - `horas_desde_alimentacao`: Horas desde a última alimentação
    - `vazao_renovacao_m3_h`: Vazão de renovação de água (m³/h)
    - `ph_agua_entrada`: pH da água de entrada (default: 7.0)
    - `vento_m_s`: Velocidade do vento (m/s) - usa clima real se não fornecido
    - `cobertura_nuvens`: Cobertura de nuvens (0.0 a 1.0) - usa clima real se não fornecido
    
    **Retorno:**
    - `ph_sensor`: Leitura do sensor de pH
    - `ph_real`: pH real no tanque
    - `alcalinidade_meq_l`: Alcalinidade (buffer capacity)
    - `desvio_pct`: Desvio da leitura vs. real (%)
    - `taxa_neutralizacao`: Taxa de mudança de pH (unidades/h)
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
                vento_m_s = float(clima.get("windSpeed", 1.5))
            except Exception:
                vento_m_s = 1.5  # Fallback
        
        # Se cobertura de nuvens não foi fornecida, estima do clima real
        if cobertura_nuvens is None:
            try:
                clima = buscar_clima()
                umidade = float(clima.get("relativeHumidity", 0.5))
                cobertura_nuvens = max(0.0, min(1.0, umidade * 1.2 - 0.2))
            except Exception:
                cobertura_nuvens = 0.1  # Fallback
        
        sensor = get_sensor()
        resultado = sensor.step(
            dt_segundos=3600,
            hora_dia=hora_dia,
            temp_c=temp_c,
            biomassa_kg=biomassa_kg,
            peso_medio_peixe_g=peso_medio_peixe_g,
            nivel_algas=nivel_algas,
            carga_organica=carga_organica,
            horas_desde_alimentacao=horas_desde_alimentacao,
            vazao_renovacao_m3_h=vazao_renovacao_m3_h,
            ph_agua_entrada=ph_agua_entrada,
            vento_m_s=vento_m_s,
            cobertura_nuvens=cobertura_nuvens,
        )
        
        return PHLevelResponse(
            ph_sensor=resultado["ph_sensor"],
            ph_real=resultado["ph_real"],
            alcalinidade_meq_l=resultado["alcalinidade_meq_l"],
            desvio_pct=resultado["desvio_pct"],
            taxa_neutralizacao=resultado["taxa_neutralizacao"],
            timestamp=datetime.now().isoformat(),
            hora=resultado["hora"],
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao calcular pH: {str(e)}")


@app.post("/ph-level/simulate", response_model=PHLevelResponse, tags=["Sensors"])
def simulate_ph_level(request: PHSensorRequest):
    """
    Simula a mudança de pH com parâmetros customizados.
    
    Use este endpoint para testar diferentes cenários de operação do tanque.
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
            carga_organica=0.4,
            horas_desde_alimentacao=request.horas_desde_alimentacao,
            vazao_renovacao_m3_h=request.vazao_renovacao_m3_h,
            ph_agua_entrada=request.ph_agua_entrada,
        )
        
        return PHLevelResponse(
            ph_sensor=resultado["ph_sensor"],
            ph_real=resultado["ph_real"],
            alcalinidade_meq_l=resultado["alcalinidade_meq_l"],
            desvio_pct=resultado["desvio_pct"],
            taxa_neutralizacao=resultado["taxa_neutralizacao"],
            timestamp=datetime.now().isoformat(),
            hora=resultado["hora"],
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao simular pH: {str(e)}")


@app.get("/health", tags=["Monitoring"])
def health_check():
    """Health check endpoint"""
    return {
        "status": "healthy",
        "timestamp": datetime.now().isoformat(),
    }


if __name__ == "__main__":
    import uvicorn
    
    PORT = 8003
    print(f"🌊 Iniciando servidor pH Level em http://localhost:{PORT}")
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=PORT,
        reload=False,
        log_level="info",
    )
