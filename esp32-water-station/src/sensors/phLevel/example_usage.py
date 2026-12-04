"""
Exemplo de uso do sensor de pH - Water Station

Este script demonstra como usar a API do sensor de pH de forma programática.
"""

import requests
import json
from datetime import datetime, timedelta

BASE_URL = "http://localhost:8003"


def test_basic_ph():
    """Testa o endpoint básico de pH"""
    print("\n=== Teste 1: pH em Tempo Real ===")
    response = requests.get(f"{BASE_URL}/ph-level")
    data = response.json()
    
    print(f"pH Sensor: {data['ph_sensor']}")
    print(f"pH Real: {data['ph_real']}")
    print(f"Alcalinidade: {data['alcalinidade_meq_l']} meq/L")
    print(f"Desvio: {data['desvio_pct']}%")
    print(f"Taxa de Neutralização: {data['taxa_neutralizacao']} unidades/h")
    

def test_low_algae_high_load():
    """Teste: Baixa população de algas + alta carga orgânica → pH desce"""
    print("\n=== Teste 2: Algas Baixas + Carga Orgânica Alta ===")
    print("Esperado: pH desce (respiração + decomposição > fotossíntese)")
    
    response = requests.get(
        f"{BASE_URL}/ph-level",
        params={
            "nivel_algas": 0.1,
            "carga_organica": 0.9,
            "biomassa_kg": 1200,
            "hora_dia": 20,  # Noite (sem fotossíntese)
        }
    )
    data = response.json()
    
    print(f"pH Sensor: {data['ph_sensor']}")
    print(f"pH Real: {data['ph_real']}")
    print(f"Taxa Neutralização: {data['taxa_neutralizacao']}")
    

def test_high_algae_midday():
    """Teste: Alta população de algas + meio-dia → pH sobe"""
    print("\n=== Teste 3: Algas Altas + Meio-dia ===")
    print("Esperado: pH sobe (fotossíntese consome CO2)")
    
    response = requests.get(
        f"{BASE_URL}/ph-level",
        params={
            "nivel_algas": 0.95,
            "carga_organica": 0.1,
            "biomassa_kg": 600,
            "hora_dia": 12,  # Meio-dia (máxima irradiância)
            "cobertura_nuvens": 0.0,  # Céu claro
        }
    )
    data = response.json()
    
    print(f"pH Sensor: {data['ph_sensor']}")
    print(f"pH Real: {data['ph_real']}")
    print(f"Taxa Neutralização: {data['taxa_neutralizacao']}")
    

def test_water_renewal():
    """Teste: Renovação de água → pH se estabiliza"""
    print("\n=== Teste 4: Renovação de Água ===")
    print("Esperado: pH se aproxima do pH da água de entrada")
    
    response = requests.get(
        f"{BASE_URL}/ph-level",
        params={
            "vazao_renovacao_m3_h": 15,  # 30% do volume por hora
            "ph_agua_entrada": 7.5,
            "biomassa_kg": 1000,
            "carga_organica": 0.7,
        }
    )
    data = response.json()
    
    print(f"pH Sensor: {data['ph_sensor']}")
    print(f"pH Real: {data['ph_real']}")
    print(f"pH Esperado → 7.5 (água de entrada)")
    

def test_temperature_effect():
    """Teste: Efeito da temperatura nas taxas metabólicas"""
    print("\n=== Teste 5: Efeito da Temperatura ===")
    print("Esperado: Temperatura maior → metabolismo maior → pH muda mais")
    
    # Temperatura baixa
    print("\nTemperatura: 15°C (baixa metabolismo)")
    response_cold = requests.get(
        f"{BASE_URL}/ph-level",
        params={
            "temp_c": 15.0,
            "biomassa_kg": 800,
            "carga_organica": 0.5,
        }
    )
    data_cold = response_cold.json()
    print(f"pH: {data_cold['ph_real']}, Taxa: {data_cold['taxa_neutralizacao']}")
    
    # Temperatura alta
    print("\nTemperatura: 35°C (alto metabolismo)")
    response_hot = requests.get(
        f"{BASE_URL}/ph-level",
        params={
            "temp_c": 35.0,
            "biomassa_kg": 800,
            "carga_organica": 0.5,
        }
    )
    data_hot = response_hot.json()
    print(f"pH: {data_hot['ph_real']}, Taxa: {data_hot['taxa_neutralizacao']}")
    

def test_post_feeding():
    """Teste: Simulação pós-alimentação"""
    print("\n=== Teste 6: Pós-Alimentação ===")
    print("Esperado: Excreção pico nos peixes → mais ácido")
    
    # Logo após alimentação
    print("\n0.5 horas após alimentação (pico de excreção)")
    response_fed = requests.post(
        f"{BASE_URL}/ph-level/simulate",
        json={
            "hora_dia": 8.0,
            "temp_c": 26.0,
            "biomassa_kg": 1000,
            "nivel_algas": 0.3,
            "horas_desde_alimentacao": 0.5,
            "carga_organica": 0.8,
        }
    )
    data_fed = response_fed.json()
    print(f"pH: {data_fed['ph_real']}")
    
    # 6 horas após alimentação
    print("\n6 horas após alimentação (voltando ao normal)")
    response_fasting = requests.post(
        f"{BASE_URL}/ph-level/simulate",
        json={
            "hora_dia": 14.0,
            "temp_c": 26.0,
            "biomassa_kg": 1000,
            "nivel_algas": 0.3,
            "horas_desde_alimentacao": 6.0,
            "carga_organica": 0.3,
        }
    )
    data_fasting = response_fasting.json()
    print(f"pH: {data_fasting['ph_real']}")
    

def test_circadian_rhythm():
    """Teste: Ritmo circadiano do pH"""
    print("\n=== Teste 7: Ritmo Circadiano ===")
    print("Simulando pH ao longo de um dia (a cada 3 horas)\n")
    
    for hora in range(0, 24, 3):
        response = requests.get(
            f"{BASE_URL}/ph-level",
            params={
                "hora_dia": hora,
                "biomassa_kg": 800,
                "nivel_algas": 0.6,
                "carga_organica": 0.4,
            }
        )
        data = response.json()
        
        periodo = "Noite" if hora < 6 or hora >= 18 else ("Manhã" if hora < 12 else "Tarde")
        print(f"{hora:02d}:00 ({periodo:5s}): pH = {data['ph_real']:.2f}")
    

def test_extreme_scenarios():
    """Teste: Cenários extremos"""
    print("\n=== Teste 8: Cenários Extremos ===")
    
    # Cenário 1: Tanque sem renovação, alta carga
    print("\nCenário A: Sem renovação + Alta carga (crítico)")
    response = requests.get(
        f"{BASE_URL}/ph-level",
        params={
            "vazao_renovacao_m3_h": 0.0,
            "biomassa_kg": 1500,
            "carga_organica": 1.0,
            "nivel_algas": 0.1,
            "temp_c": 32,
        }
    )
    data = response.json()
    print(f"pH: {data['ph_real']} (crítico se < 6.5)")
    
    # Cenário 2: Tanque limpo, bem aerado
    print("\nCenário B: Renovação ativa + Algas abundantes (ótimo)")
    response = requests.get(
        f"{BASE_URL}/ph-level",
        params={
            "vazao_renovacao_m3_h": 20.0,
            "ph_agua_entrada": 7.5,
            "biomassa_kg": 500,
            "carga_organica": 0.1,
            "nivel_algas": 1.0,
            "hora_dia": 12,
            "temp_c": 25,
        }
    )
    data = response.json()
    print(f"pH: {data['ph_real']} (ótimo se 7.0-7.5)")
    

def main():
    """Executa todos os testes"""
    try:
        # Verificar se servidor está rodando
        response = requests.get(f"{BASE_URL}/health")
        if response.status_code != 200:
            print("❌ Servidor pH não está respondendo!")
            return
        
        print("✅ Servidor pH respondendo normalmente")
        print("=" * 60)
        
        # Executar testes
        test_basic_ph()
        test_low_algae_high_load()
        test_high_algae_midday()
        test_water_renewal()
        test_temperature_effect()
        test_post_feeding()
        test_circadian_rhythm()
        test_extreme_scenarios()
        
        print("\n" + "=" * 60)
        print("✅ Todos os testes completados com sucesso!")
        
    except requests.ConnectionError:
        print("❌ Erro: Não conseguiu conectar ao servidor pH!")
        print(f"Certifique-se que o servidor está rodando em {BASE_URL}")
    except Exception as e:
        print(f"❌ Erro: {e}")


if __name__ == "__main__":
    main()
