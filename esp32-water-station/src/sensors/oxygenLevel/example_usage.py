"""
Exemplo de uso da API Oxygen Level Sensor

Este script demonstra como consumir os endpoints da API
"""

import requests
import json
from typing import Dict

BASE_URL = "http://localhost:8000"


def health_check():
    """Verifica se a API está rodando"""
    print("\n" + "="*60)
    print("1️⃣  HEALTH CHECK")
    print("="*60)
    
    response = requests.get(f"{BASE_URL}/")
    print(f"Status: {response.status_code}")
    print(f"Resposta: {json.dumps(response.json(), indent=2)}")


def get_oxygen_level_simple():
    """Obtém o nível de oxigênio com parâmetros padrão"""
    print("\n" + "="*60)
    print("2️⃣  CONSULTAR OD - Parâmetros Padrão")
    print("="*60)
    
    response = requests.get(f"{BASE_URL}/oxygen-level")
    data = response.json()
    
    print(f"Status: {response.status_code}")
    print(f"\n📊 Nível de Oxigênio:")
    print(f"   • OD Sensor: {data['od_sensor_mg_l']} mg/L")
    print(f"   • OD Real: {data['od_real_mg_l']} mg/L")
    print(f"   • OD Saturação: {data['od_saturacao_mg_l']} mg/L")
    print(f"   • Saturação: {data['saturacao_pct']}%")
    print(f"   • Balanço: {data['balanco_mg_l_h']} mg/(L·h)")
    print(f"   • Hora: {data['hora']}:00")
    print(f"   • Timestamp: {data['timestamp']}")


def get_oxygen_level_custom():
    """Obtém o nível de oxigênio com parâmetros customizados"""
    print("\n" + "="*60)
    print("3️⃣  CONSULTAR OD - Parâmetros Customizados")
    print("="*60)
    
    params = {
        "hora_dia": 14.0,           # 14h da tarde
        "temp_c": 28.0,              # 28°C
        "biomassa_kg": 800.0,        # 800kg de peixes
        "peso_medio_peixe_g": 350.0, # 350g por peixe
        "aerador_ligado": True,      # Aerador ligado
        "nivel_algas": 0.5,          # Nível de algas médio
        "carga_organica": 0.3,       # Pouca matéria orgânica
        "horas_desde_alimentacao": 2.5,  # 2.5h após alimentação
        "vazao_renovacao_m3_h": 0.5, # Renovação de água
        "od_agua_entrada_mg_l": 7.5, # Água com bom OD
        "vento_m_s": 2.0,            # Vento moderado
        "cobertura_nuvens": 0.0      # Céu limpo
    }
    
    print(f"Parâmetros enviados:")
    for key, value in params.items():
        print(f"   • {key}: {value}")
    
    response = requests.get(f"{BASE_URL}/oxygen-level", params=params)
    data = response.json()
    
    print(f"\n✅ Status: {response.status_code}")
    print(f"\n📊 Nível de Oxigênio:")
    print(f"   • OD Sensor: {data['od_sensor_mg_l']} mg/L")
    print(f"   • OD Real: {data['od_real_mg_l']} mg/L")
    print(f"   • OD Saturação: {data['od_saturacao_mg_l']} mg/L")
    print(f"   • Saturação: {data['saturacao_pct']}%")
    print(f"   • Balanço: {data['balanco_mg_l_h']} mg/(L·h)")


def get_oxygen_level_post():
    """Envia parâmetros via POST"""
    print("\n" + "="*60)
    print("4️⃣  CONSULTAR OD - Via POST (JSON Body)")
    print("="*60)
    
    payload = {
        "hora_dia": 20.0,
        "temp_c": 25.0,
        "biomassa_kg": 600.0,
        "peso_medio_peixe_g": 350.0,
        "aerador_ligado": False,
        "nivel_algas": 0.7,
        "carga_organica": 0.5,
        "horas_desde_alimentacao": 4.0,
    }
    
    print(f"Payload:")
    print(json.dumps(payload, indent=2))
    
    response = requests.post(f"{BASE_URL}/oxygen-level", json=payload)
    data = response.json()
    
    print(f"\n✅ Status: {response.status_code}")
    print(f"\n📊 Resultado:")
    print(f"   • OD Sensor: {data['od_sensor_mg_l']} mg/L")
    print(f"   • Saturação: {data['saturacao_pct']}%")
    
    # Verificar se há risco
    if data['od_sensor_mg_l'] < 2.5:
        print(f"   ⚠️  ALERTA: OD crítico! Ligar aerador imediatamente!")
    elif data['od_sensor_mg_l'] < 4.0:
        print(f"   ⚠️  AVISO: OD baixo! Considerar ligar aerador.")
    elif data['od_sensor_mg_l'] >= 6.0:
        print(f"   ✅ OD ótimo!")


def simulate_24h():
    """Simula um ciclo de 24 horas"""
    print("\n" + "="*60)
    print("5️⃣  SIMULAR 24 HORAS")
    print("="*60)
    
    response = requests.get(f"{BASE_URL}/oxygen-level/simulation/24h")
    data = response.json()
    
    print(f"Status: {response.status_code}")
    print(f"Total de leituras: {data['total_leituras']}\n")
    
    print("Hora | OD Sensor | OD Real | OD Sat | % Sat | Balanço")
    print("-" * 65)
    
    od_min = float('inf')
    od_max = 0
    od_min_hora = 0
    od_max_hora = 0
    
    for leitura in data['dados']:
        hora = int(leitura['hora'])
        od_sensor = leitura['od_sensor_mg_l']
        od_real = leitura['od_real_mg_l']
        od_sat = leitura['od_saturacao_mg_l']
        pct_sat = leitura['saturacao_pct']
        balanco = leitura['balanco_mg_l_h']
        
        # Status visual
        if od_sensor < 4.0:
            status = "⚠️ "
        elif od_sensor >= 6.0:
            status = "✅"
        else:
            status = "⚡"
        
        print(
            f"{hora:02d}:00 {status} | "
            f"{od_sensor:5.2f}    | "
            f"{od_real:5.2f}   | "
            f"{od_sat:5.2f} | "
            f"{pct_sat:5.1f}% | "
            f"{balanco:+6.3f}"
        )
        
        # Rastrear mín/máx
        if od_sensor < od_min:
            od_min = od_sensor
            od_min_hora = hora
        if od_sensor > od_max:
            od_max = od_sensor
            od_max_hora = hora
    
    print("-" * 65)
    print(f"\n📈 Estatísticas do Dia:")
    print(f"   • OD Mínimo: {od_min:.2f} mg/L às {od_min_hora:02d}:00")
    print(f"   • OD Máximo: {od_max:.2f} mg/L às {od_max_hora:02d}:00")
    print(f"   • Variação: {od_max - od_min:.2f} mg/L")


def scenario_critical_od():
    """Simula um cenário crítico de baixo OD"""
    print("\n" + "="*60)
    print("6️⃣  CENÁRIO CRÍTICO - Baixo OD (Sem Aerador)")
    print("="*60)
    
    # Condições que causam baixo OD
    params = {
        "hora_dia": 2.0,              # Madrugada (sem fotossíntese)
        "temp_c": 30.0,               # Temperatura alta (↑ consumo)
        "biomassa_kg": 1000.0,        # Muitos peixes
        "peso_medio_peixe_g": 350.0,
        "aerador_ligado": False,      # Aerador DESLIGADO
        "nivel_algas": 0.8,           # Muitas algas (↑ consumo noite)
        "carga_organica": 0.9,        # Tanque sujo
        "horas_desde_alimentacao": 1.0, # Logo após alimentação
        "vazao_renovacao_m3_h": 0.0,  # Sem renovação
        "od_agua_entrada_mg_l": 5.0,  # Água com baixo OD
        "vento_m_s": 0.0,             # Sem vento
        "cobertura_nuvens": 1.0       # Nublado
    }
    
    response = requests.get(f"{BASE_URL}/oxygen-level", params=params)
    data = response.json()
    
    print(f"Condições:")
    print(f"   • Hora: 02:00 (madrugada)")
    print(f"   • Temperatura: 30°C (alta)")
    print(f"   • Biomassa: 1000 kg (muita)")
    print(f"   • Aerador: DESLIGADO")
    print(f"   • Carga orgânica: 0.9 (alta)")
    print(f"   • Pós-alimentação: 1h\n")
    
    print(f"📊 Resultado:")
    print(f"   • OD Sensor: {data['od_sensor_mg_l']} mg/L")
    print(f"   • OD Real: {data['od_real_mg_l']} mg/L")
    print(f"   • OD Saturação: {data['od_saturacao_mg_l']} mg/L")
    print(f"   • Saturação: {data['saturacao_pct']}%")
    print(f"   • Balanço: {data['balanco_mg_l_h']} mg/(L·h)\n")
    
    if data['od_sensor_mg_l'] < 2.5:
        print(f"🚨 CRÍTICO! OD {data['od_sensor_mg_l']} mg/L")
        print(f"   Ações recomendadas:")
        print(f"   1️⃣  Ligar aerador IMEDIATAMENTE")
        print(f"   2️⃣  Aumentar renovação de água")
        print(f"   3️⃣  Verificar estado sanitário do tanque")
        print(f"   4️⃣  Monitorar continuamente")
    else:
        print(f"⚠️  OD baixo mas ainda seguro. Continue monitorando.")


def scenario_optimal_conditions():
    """Simula condições ótimas"""
    print("\n" + "="*60)
    print("7️⃣  CENÁRIO ÓTIMO - Condições Perfeitas")
    print("="*60)
    
    params = {
        "hora_dia": 15.0,            # Tarde (sol forte)
        "temp_c": 26.0,              # Temperatura ideal
        "biomassa_kg": 600.0,        # Quantidade moderada
        "peso_medio_peixe_g": 350.0,
        "aerador_ligado": True,      # Aerador ligado
        "nivel_algas": 0.4,          # Pouca alga
        "carga_organica": 0.2,       # Tanque limpo
        "horas_desde_alimentacao": 0.5,
        "vazao_renovacao_m3_h": 1.0, # Boa renovação
        "od_agua_entrada_mg_l": 8.0, # Água com excelente OD
        "vento_m_s": 3.0,            # Vento bom
        "cobertura_nuvens": 0.0      # Céu limpo
    }
    
    response = requests.get(f"{BASE_URL}/oxygen-level", params=params)
    data = response.json()
    
    print(f"Condições:")
    print(f"   • Hora: 15:00 (tarde)")
    print(f"   • Temperatura: 26°C (ideal)")
    print(f"   • Aerador: LIGADO")
    print(f"   • Renovação: 1.0 m³/h (boa)")
    print(f"   • Tanque limpo e organizado\n")
    
    print(f"📊 Resultado:")
    print(f"   • OD Sensor: {data['od_sensor_mg_l']} mg/L")
    print(f"   • OD Real: {data['od_real_mg_l']} mg/L")
    print(f"   • Saturação: {data['saturacao_pct']}%")
    print(f"   • Balanço: {data['balanco_mg_l_h']} mg/(L·h)\n")
    
    print(f"✅ PERFEITO! Condições ideais para os peixes.")
    print(f"   • OD: {data['od_sensor_mg_l']} mg/L (excelente)")
    print(f"   • Manter estas condições regularmente")


if __name__ == "__main__":
    print("\n" + "🌊" * 30)
    print("EXEMPLOS DE USO - OXYGEN LEVEL SENSOR API")
    print("🌊" * 30)
    
    try:
        # Executar todos os exemplos
        health_check()
        get_oxygen_level_simple()
        get_oxygen_level_custom()
        get_oxygen_level_post()
        simulate_24h()
        scenario_critical_od()
        scenario_optimal_conditions()
        
        print("\n" + "="*60)
        print("✅ Todos os exemplos executados com sucesso!")
        print("="*60)
        
    except requests.exceptions.ConnectionError:
        print("\n❌ ERRO: Não foi possível conectar à API")
        print("Certifique-se de que a API está rodando:")
        print("   python -m uvicorn src.sensors.oxygenLevel.oxygenLevel_refactored:app --reload")
    except Exception as e:
        print(f"\n❌ ERRO: {str(e)}")
