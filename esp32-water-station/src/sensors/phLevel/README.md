# pH Level Sensor - Water Station

## Descrição

Simulador realista de sensor de pH em tanque de aquicultura. O sensor simula as mudanças de pH causadas por:

- **Respiração dos peixes** → produz CO₂ → reduz pH
- **Fotossíntese de algas** → consome CO₂ → aumenta pH  
- **Decomposição bacteriana** → produz ácidos → reduz pH
- **Nitrificação** → produz HNO₃ → reduz pH
- **Renovação de água** → dilui ácidos/bases → estabiliza pH
- **Tamponamento de alcalinidade** → buffer effect → resiste mudanças

## Fisiologia Aquática do pH

O pH é controlado principalmente pelo sistema de carbonato:
- **CO₂ + H₂O ⇌ H₂CO₃** (ácido carbônico)
- **H₂CO₃ ⇌ H⁺ + HCO₃⁻** (pKa1 = 6.35)
- **HCO₃⁻ ⇌ H⁺ + CO₃²⁻** (pKa2 = 10.33)

A **alcalinidade** é a capacidade de tamponamento (quantidade de HCO₃⁻), medida em meq/L.

**Para aquicultura:**
- pH ótimo: 6.5 - 8.5 (geralmente 7.0 - 7.5)
- Alcalinidade mínima: 1.5 meq/L (para manter buffer)
- Tilápia tolera: pH 5.0 - 9.5

## Lógica de Simulação

### 1. Produção de CO₂ por Respiração

```
Taxa = 100 mg CO₂/kg/dia × Q₁₀²⁰ × (biomassa/volume)
Q₁₀ = 2.0 → duplica a cada 10°C
```

Exemplo: 800 kg de peixes a 25°C produzem ~92 mmol/L/h de CO₂

### 2. Consumo de CO₂ por Fotossíntese

```
Taxa máx = 50 mmol/L/h × nível_algas × irradiância × (1 - 0.75 × cobertura_nuvens)
Irradiância = sin(π(hora - 6)/12) para hora 6-18, 0 caso contrário
```

Algas só consomem CO₂ durante o dia; máximo ao meio-dia.

### 3. Produção de CO₂ por Decomposição

```
Taxa = 10 mmol/L/h × carga_orgânica × Q₁₀²·⁵
```

Aumenta rapidamente com temperatura (Q₁₀ alto).

### 4. Produção de Ácido por Nitrificação

```
Taxa = 50 mg HNO₃-eq/kg/dia × Q₁₀¹·⁰⁸
```

Nitrificação (NH₃ → NO₂⁻ → NO₃⁻) produz ácido permanentemente.

### 5. Dinâmica do Sensor

- **Time constant:** τ = 5 minutos (0.3 horas)
- **Ruído:** ±0.05 pH de desvio padrão
- **Resposta:** `y = y_prev + (dt/τ) × (valor_real - y_prev) + ruído`

## Endpoints

### GET /ph-level

Retorna o pH em tempo real com dados climáticos automáticos.

**Parâmetros:**

| Parâmetro | Padrão | Range | Descrição |
|-----------|--------|-------|-----------|
| `hora_dia` | hora atual | 0-24 | Hora simulada (UTC/hora local) |
| `temp_c` | clima real | -5 a 50 | Temperatura da água (°C) |
| `biomassa_kg` | 800 | 100-2000 | Biomassa total de peixes (kg) |
| `peso_medio_peixe_g` | 350 | 50-1000 | Peso médio dos peixes (g) |
| `nivel_algas` | 0.6 | 0.0-1.0 | Nível de algas (0=nenhuma, 1=máximo) |
| `carga_organica` | 0.4 | 0.0-1.0 | Carga orgânica no tanque |
| `horas_desde_alimentacao` | 6.0 | 0-24 | Horas desde última alimentação |
| `vazao_renovacao_m3_h` | 0.0 | 0+ | Vazão de renovação de água (m³/h) |
| `ph_agua_entrada` | 7.0 | 5.0-10.0 | pH da água de entrada |
| `vento_m_s` | clima real | 0-20 | Velocidade do vento (m/s) |
| `cobertura_nuvens` | clima real | 0.0-1.0 | Cobertura de nuvens (0=claro, 1=nublado) |

**Resposta:**

```json
{
  "ph_sensor": 7.71,
  "ph_real": 7.67,
  "alcalinidade_meq_l": 2.0,
  "desvio_pct": 0.55,
  "taxa_neutralizacao": 117.462,
  "timestamp": "2026-12-04T19:31:14.217288",
  "hora": 19.0
}
```

| Campo | Descrição |
|-------|-----------|
| `ph_sensor` | Leitura do sensor (com atraso + ruído) |
| `ph_real` | pH real no tanque |
| `alcalinidade_meq_l` | Capacidade de tamponamento |
| `desvio_pct` | Erro do sensor vs. realidade (%) |
| `taxa_neutralizacao` | Taxa de mudança de pH (unidades/h) |
| `timestamp` | ISO 8601 timestamp |
| `hora` | Hora simulada |

### POST /ph-level/simulate

Simula pH com parâmetros customizados (mesmo formato de resposta).

**Body:**
```json
{
  "hora_dia": 12.0,
  "temp_c": 28.0,
  "biomassa_kg": 1000,
  "nivel_algas": 0.8,
  "carga_organica": 0.3,
  "ph_agua_entrada": 7.2
}
```

## Exemplos de Uso

### Verificar pH em tempo real
```bash
curl http://localhost:8003/ph-level
```

### pH após alimentação (pico de excreção)
```bash
curl "http://localhost:8003/ph-level?horas_desde_alimentacao=0.5&biomassa_kg=1000"
```

### Efeito da fotossíntese ao meio-dia
```bash
curl "http://localhost:8003/ph-level?hora_dia=12&nivel_algas=0.9&carga_organica=0.2"
```

### Estabilização com renovação de água
```bash
curl "http://localhost:8003/ph-level?vazao_renovacao_m3_h=10&ph_agua_entrada=7.5"
```

### Sim temperatura real do clima
```bash
curl "http://localhost:8003/ph-level"
# Busca temperatura, umidade e velocidade do vento da API aberta
```

## Configuração

### Arquivo .env

```env
PORTA=8003
LATITUDE=-23.7245
LONGITUDE=-46.5793
CACHE=60
```

### TanqueConfig

O sensor usa a classe `TanqueConfig` para configurações do tanque:
- Volume: 50 m³
- Área superficial: 100 m²
- Altitude: 760 m
- SOTR aerador: 0.5 kg O₂/h
- Alpha aerador: 0.75

## Integração com APIs Climáticas

O endpoint GET automaticamente:
1. Verifica se `temp_c` foi fornecido
2. Se não, chama `buscar_clima()` que consulta **Open-Meteo API**
3. Extrai temperatura, umidade relativa, velocidade do vento
4. Estima cobertura de nuvens da umidade
5. Fallback para valores padrão se API falhar

**Fórmula de estimativa de nuvens:**
```python
cobertura_nuvens = max(0, min(1, umidade * 1.2 - 0.2))
```

## Dinâmica Temporal

A simulação avança **1 hora por requisição** (dt = 3600 segundos).

Para simular múltiplas horas, chame o endpoint repetidamente mantendo a biomassa e parâmetros constantes.

## Validação

O sensor foi testado com:
- ✅ Algas altas (0.95) → pH sobe durante o dia
- ✅ Carga orgânica alta (0.9) → pH desce
- ✅ Renovação de água → pH se aproxima da entrada
- ✅ Integração com dados climáticos reais
- ✅ Atraso e ruído do sensor

## Referências Científicas

- **Benson, B. B., & Krause Jr, D.** (1984). The concentration and isotopic fractionation of oxygen dissolved in freshwater and seawater in equilibrium with the atmosphere. Limnology and Oceanography.
- **Brouwer, S. A., et al.** (1983). The solubility of oxygen in saltwater. Journal of Physical and Chemical Reference Data.
- **Colt, J.** (2006). Water Quality Management in Aquaculture. NRAC Publications.
- **Wheaton, F. W., et al.** (2000). Advances in Aquacultural Engineering. Plenum Press.

## Autor

Simulador desenvolvido para o projeto PEL220 - Cultura de Peixes
FEI - Mestrado em Engenharia Elétrica
