# Oxygen Level Sensor API

API FastAPI para monitoramento de oxigênio dissolvido (OD) em tanques de aquicultura com simulação realística dos parâmetros ambientais.

## 📋 Estrutura do Projeto

```
oxygenLevel/
├── oxygenLevel_refactored.py    # API FastAPI (use este!)
├── tanqueConfig.py              # Configuração do tanque
└── README.md                     # Este arquivo
```

## 🚀 Como Usar

### 1. Instalação de Dependências

```bash
pip install fastapi uvicorn python-dotenv pydantic
```

### 2. Iniciar a API

```bash
# Dentro do diretório do projeto
cd esp32-water-station

python -m uvicorn src.sensors.oxygenLevel.oxygenLevel_refactored:app --reload --host 0.0.0.0 --port 8000
```

Ou

```bash
cd src/sensors/oxygenLevel
python oxygenLevel_refactored.py
```

A API estará disponível em: `http://localhost:8000`

### 3. Acessar a Documentação Interativa

Abra seu navegador e acesse:
- **Swagger UI**: http://localhost:8000/docs
- **ReDoc**: http://localhost:8000/redoc

## 📡 Endpoints Disponíveis

### 1. Health Check
```
GET /
```

Verifica se a API está funcionando.

**Resposta:**
```json
{
  "status": "ok",
  "service": "Water Station - Oxygen Level Sensor",
  "version": "1.0.0"
}
```

---

### 2. Obter Nível de Oxigênio (GET)
```
GET /oxygen-level?hora_dia=12.0&temp_c=26.0&aerador_ligado=false&...
```

**Parâmetros de Query (todos opcionais):**
- `hora_dia` (float): Hora do dia (0-24) - Default: 12.0
- `temp_c` (float): Temperatura da água em °C - Default: 26.0
- `biomassa_kg` (float): Biomassa total de peixes em kg - Default: 800.0
- `peso_medio_peixe_g` (float): Peso médio dos peixes em gramas - Default: 350.0
- `aerador_ligado` (bool): Se o aerador está ligado - Default: false
- `nivel_algas` (float): Nível de algas (0.0-1.0) - Default: 0.6
- `carga_organica` (float): Carga orgânica (0.0-1.0) - Default: 0.4
- `horas_desde_alimentacao` (float): Horas desde última alimentação - Default: 6.0
- `vazao_renovacao_m3_h` (float): Vazão de renovação (m³/h) - Default: 0.0
- `od_agua_entrada_mg_l` (float): OD da água de entrada (mg/L) - Default: 7.0
- `vento_m_s` (float): Velocidade do vento (m/s) - Default: 1.5
- `cobertura_nuvens` (float): Cobertura de nuvens (0.0-1.0) - Default: 0.1

**Exemplo:**
```bash
curl "http://localhost:8000/oxygen-level?hora_dia=14&temp_c=28&aerador_ligado=true"
```

**Resposta:**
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

---

### 3. Obter Nível de Oxigênio (POST)
```
POST /oxygen-level
```

Mesmo cálculo do GET, mas enviando os parâmetros no corpo da requisição (útil para muitos parâmetros).

**Body (JSON):**
```json
{
  "hora_dia": 14.0,
  "temp_c": 28.0,
  "biomassa_kg": 800.0,
  "peso_medio_peixe_g": 350.0,
  "aerador_ligado": true,
  "nivel_algas": 0.5,
  "carga_organica": 0.3,
  "horas_desde_alimentacao": 2.5,
  "vazao_renovacao_m3_h": 0.5,
  "od_agua_entrada_mg_l": 7.5,
  "vento_m_s": 2.0,
  "cobertura_nuvens": 0.0
}
```

**Exemplo com cURL:**
```bash
curl -X POST "http://localhost:8000/oxygen-level" \
  -H "Content-Type: application/json" \
  -d '{
    "hora_dia": 14.0,
    "temp_c": 28.0,
    "aerador_ligado": true
  }'
```

---

### 4. Simular 24 Horas Completas
```
GET /oxygen-level/simulation/24h
```

Simula um ciclo completo de 24 horas com:
- Temperatura variando ao longo do dia (mínima às 6h, máxima às 15h)
- Aerador ligando/desligando automaticamente
- Alimentação às 8h e 16h

**Resposta:**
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

## 🔧 Exemplo de Integração em Python

```python
import requests

BASE_URL = "http://localhost:8000"

# 1. Verificar saúde da API
response = requests.get(f"{BASE_URL}/")
print(response.json())

# 2. Obter nível de oxigênio com parâmetros GET
params = {
    "hora_dia": 14.0,
    "temp_c": 28.0,
    "aerador_ligado": True,
    "biomassa_kg": 800.0
}
response = requests.get(f"{BASE_URL}/oxygen-level", params=params)
data = response.json()

print(f"OD Sensor: {data['od_sensor_mg_l']} mg/L")
print(f"OD Real: {data['od_real_mg_l']} mg/L")
print(f"Saturação: {data['saturacao_pct']}%")

# 3. Simular 24 horas
response = requests.get(f"{BASE_URL}/oxygen-level/simulation/24h")
simulacao = response.json()

for leitura in simulacao['dados']:
    print(f"{int(leitura['hora']):02d}:00 - OD: {leitura['od_sensor_mg_l']} mg/L")
```

## 📊 Exemplo com cURL

```bash
# Health check
curl http://localhost:8000/

# Consultar nível de oxigênio
curl "http://localhost:8000/oxygen-level?hora_dia=12&temp_c=26"

# Enviar dados via POST
curl -X POST http://localhost:8000/oxygen-level \
  -H "Content-Type: application/json" \
  -d '{
    "hora_dia": 14,
    "temp_c": 28,
    "aerador_ligado": true
  }'

# Simular 24 horas
curl http://localhost:8000/oxygen-level/simulation/24h | python -m json.tool
```

## 🧮 Modelo de Simulação

O simulador utiliza um modelo realístico de oxigênio dissolvido que considera:

### Entrada de Oxigênio:
1. **Fotossíntese** - Produção de O₂ pelas algas (apenas durante o dia)
2. **Reaeração natural** - Troca gasosa na superfície da água
3. **Aeração mecânica** - Ar injetado pelo aerador
4. **Renovação** - O₂ trazido pela entrada de água

### Consumo de Oxigênio:
1. **Respiração dos peixes** - Consumo metabólico (varia com temperatura, biomassa, pós-alimentação)
2. **Respiração das algas** - Consumo 24h
3. **Decomposição bacteriana** - Respiração heterotrófica do sedimento

### Dinâmica do Sensor:
- Atraso de resposta (filtro de primeira ordem)
- Ruído gaussiano realista

## 📋 Variáveis de Configuração (.env)

Crie um arquivo `.env` na raiz do projeto para personalizar:

```env
VOLUME_M3=50.0
AREA_SUPERFICIAL_M2=35.0
ALTITUDE_M=750.0
SOTR_AERADOR_KG_H=1.2
ALPHA_AERADOR=0.85
INERCIA_SENSOR_S=15.0
RUIDO_SENSOR_MG_L=0.03
```

## ⚠️ Interpretação dos Resultados

| Valor OD (mg/L) | Status | Recomendação |
|---|---|---|
| < 2.5 | ⚠️ Crítico | Ligar aerador imediatamente |
| 2.5 - 4.0 | ⚠️ Baixo | Monitorar, considerar aeração |
| 4.0 - 6.0 | ⚠️ Aceitável | Monitorar continuamente |
| 6.0 - 8.0 | ✅ Ótimo | Condições ideais |
| > 8.0 | ✅ Excelente | Sem problemas |

## 🐛 Troubleshooting

### Erro: "ModuleNotFoundError: No module named 'tanqueConfig'"
Certifique-se de estar executando do diretório correto ou adicione o caminho ao PYTHONPATH:
```bash
export PYTHONPATH="${PYTHONPATH}:/path/to/esp32-water-station/src/sensors/oxygenLevel"
```

### Erro: "Port 8000 already in use"
Use outra porta:
```bash
python -m uvicorn src.sensors.oxygenLevel.oxygenLevel_refactored:app --port 8001
```

### Erro de CORS
Se precisa fazer requisições de um domínio diferente, adicione CORS:
```python
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

## 📝 Notas de Desenvolvimento

- O simulador mantém estado interno entre requisições (OD real e lido)
- Para testes sem estado, crie uma nova instância do `SimuladorSensorOD`
- O endpoint `/simulation/24h` cria uma nova instância, não usa a global

## 📄 Licença

Projeto acadêmico - FEI Mestrado em Engenharia Elétrica
