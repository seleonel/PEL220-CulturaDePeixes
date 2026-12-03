# 🌊 Water Station - Oxygen Level Sensor API

Sua API FastAPI está pronta para usar! Aqui está um resumo completo:

## 📂 Arquivos Criados/Modificados

```
esp32-water-station/
├── requirements.txt                              ✅ NOVO
├── src/sensors/oxygenLevel/
│   ├── oxygenLevel_refactored.py                ✅ NOVO (use este!)
│   ├── tanqueConfig.py                          ✓ Já existia
│   ├── example_usage.py                         ✅ NOVO
│   └── README.md                                ✅ NOVO
```

## 🚀 Quick Start

### 1. Instalar Dependências
```bash
pip install -r requirements.txt
```

### 2. Iniciar a API
```bash
# Opção 1: Pelo arquivo principal
python -m uvicorn src.sensors.oxygenLevel.oxygenLevel_refactored:app --reload

# Opção 2: Direto do arquivo
cd src/sensors/oxygenLevel
python oxygenLevel_refactored.py
```

### 3. Testar a API
Abra seu navegador em: **http://localhost:8000/docs**

Você verá uma interface interativa Swagger onde pode testar todos os endpoints!

## 📡 Endpoints Disponíveis

### 1. ✅ Health Check
```
GET /
```
Verifica se a API está funcionando

### 2. 🔬 Consultar Oxigênio (GET)
```
GET /oxygen-level
```
Parâmetros via query string (URL)

**Exemplo:**
```
http://localhost:8000/oxygen-level?hora_dia=14&temp_c=28&aerador_ligado=true
```

### 3. 🔬 Consultar Oxigênio (POST)
```
POST /oxygen-level
```
Parâmetros via JSON no corpo da requisição

**Exemplo:**
```json
{
  "hora_dia": 14,
  "temp_c": 28,
  "aerador_ligado": true
}
```

### 4. 📈 Simular 24 Horas
```
GET /oxygen-level/simulation/24h
```
Retorna 24 leituras completas do dia com ciclo realístico

## 💻 Testando com cURL

```bash
# Health check
curl http://localhost:8000/

# Consultar OD simples
curl "http://localhost:8000/oxygen-level"

# Consultar OD com parâmetros
curl "http://localhost:8000/oxygen-level?hora_dia=14&temp_c=28&aerador_ligado=true"

# Via POST
curl -X POST http://localhost:8000/oxygen-level \
  -H "Content-Type: application/json" \
  -d '{"hora_dia": 14, "temp_c": 28, "aerador_ligado": true}'

# Simular 24h
curl http://localhost:8000/oxygen-level/simulation/24h | python -m json.tool
```

## 🐍 Testando em Python

```python
import requests

# Health check
r = requests.get('http://localhost:8000/')
print(r.json())

# Consultar OD
r = requests.get('http://localhost:8000/oxygen-level?hora_dia=14&temp_c=28')
data = r.json()
print(f"OD: {data['od_sensor_mg_l']} mg/L")
print(f"Saturação: {data['saturacao_pct']}%")

# Via POST
payload = {"hora_dia": 14, "temp_c": 28, "aerador_ligado": True}
r = requests.post('http://localhost:8000/oxygen-level', json=payload)
print(r.json())
```

## 🧪 Executar Exemplos Completos

```bash
python src/sensors/oxygenLevel/example_usage.py
```

Isso executará 7 exemplos diferentes:
1. ✅ Health Check
2. ✅ Consultar OD - Parâmetros Padrão
3. ✅ Consultar OD - Parâmetros Customizados
4. ✅ Consultar OD - Via POST
5. ✅ Simular 24 Horas
6. ✅ Cenário Crítico (Baixo OD)
7. ✅ Cenário Ótimo (Condições Perfeitas)

## 📊 Resposta Padrão

Quando você consulta um endpoint de oxigênio, recebe:

```json
{
  "od_sensor_mg_l": 7.45,
  "od_real_mg_l": 7.50,
  "od_saturacao_mg_l": 8.12,
  "saturacao_pct": 91.8,
  "balanco_mg_l_h": 0.125,
  "timestamp": "2026-12-03T19:30:00.123456",
  "hora": 14.0
}
```

| Campo | Significado |
|---|---|
| `od_sensor_mg_l` | O que o sensor está lendo (com ruído) |
| `od_real_mg_l` | OD real no tanque |
| `od_saturacao_mg_l` | Máximo teórico de OD naquela temperatura |
| `saturacao_pct` | % da saturação |
| `balanco_mg_l_h` | Quanto OD está sendo consumido/produzido por hora |
| `timestamp` | Quando a leitura foi feita |
| `hora` | Hora simulada |

## ⚠️ Interpretação do OD

| OD (mg/L) | Status | Ação |
|---|---|---|
| < 2.5 | 🚨 Crítico | Ligar aerador IMEDIATAMENTE |
| 2.5-4.0 | ⚠️ Baixo | Monitorar, considerar aeração |
| 4.0-6.0 | ⚡ Aceitável | Monitorar continuamente |
| 6.0-8.0 | ✅ Ótimo | Condições ideais |
| > 8.0 | ✅ Excelente | Sem problemas |

## 🔧 Arquitetura da API

```
oxygenLevel_refactored.py
├── Models (Pydantic)
│   ├── OxygenLevelResponse
│   └── TanqueSensorRequest
│
├── Simulador
│   └── SimuladorSensorOD
│       ├── calcular_od_saturacao()
│       ├── calcular_irradiancia_solar()
│       └── step() [motor principal]
│
└── Endpoints FastAPI
    ├── GET /
    ├── GET /oxygen-level
    ├── POST /oxygen-level
    └── GET /oxygen-level/simulation/24h
```

## 🧮 Modelo Físico-Químico

O simulador leva em conta:

**Produção de OD:**
- 🌞 Fotossíntese (algas)
- 💨 Reaeração natural (vento, superfície)
- 🔄 Aeração mecânica (aerador)
- 💧 Renovação de água (entrada)

**Consumo de OD:**
- 🐟 Respiração dos peixes
- 🌱 Respiração das algas (noite)
- 🦠 Decomposição bacteriana

## 📝 Variáveis de Ambiente (.env)

Crie um arquivo `.env` para customizar:

```env
VOLUME_M3=50.0
AREA_SUPERFICIAL_M2=35.0
ALTITUDE_M=750.0
SOTR_AERADOR_KG_H=1.2
ALPHA_AERADOR=0.85
INERCIA_SENSOR_S=15.0
RUIDO_SENSOR_MG_L=0.03
```

## 🐛 Troubleshooting

### "Port 8000 already in use"
```bash
python -m uvicorn src.sensors.oxygenLevel.oxygenLevel_refactored:app --port 8001
```

### "Module not found: tanqueConfig"
Certifique-se que está no diretório correto ou:
```bash
export PYTHONPATH="${PYTHONPATH}:$(pwd)/src/sensors/oxygenLevel"
```

### "No module named fastapi"
```bash
pip install -r requirements.txt
```

## 📚 Documentação Completa

Veja [README.md](./README.md) para documentação detalhada.

## 🎯 Próximos Passos

1. ✅ Instalar dependências: `pip install -r requirements.txt`
2. ✅ Iniciar API: `python -m uvicorn src.sensors.oxygenLevel.oxygenLevel_refactored:app --reload`
3. ✅ Acessar docs: http://localhost:8000/docs
4. ✅ Testar exemplos: `python src/sensors/oxygenLevel/example_usage.py`
5. ✅ Integrar com seu frontend/app

## 📄 Estrutura de Resposta do Endpoint de 24h

```json
{
  "simulacao": "24h",
  "total_leituras": 24,
  "dados": [
    {
      "hora": 0.0,
      "od_sensor_mg_l": 6.50,
      "od_real_mg_l": 6.52,
      "od_saturacao_mg_l": 8.95,
      "saturacao_pct": 72.8,
      "balanco_mg_l_h": -0.125,
      "timestamp": "2026-12-03T19:30:00.123456"
    },
    ...
  ]
}
```

---

**Pronto para usar! 🚀**

Qualquer dúvida, consulte o `README.md` ou os exemplos em `example_usage.py`.
