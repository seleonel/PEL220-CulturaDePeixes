# Protocolo e Avaliação Experimental (`docs/experimentos.md`)

Este documento descreve o ambiente de testes, a métrica de desempenho, a linha de base comparativa, os comandos de reprodução e as ameaças à validade da avaliação experimental apresentada na **Seção VI** do artigo.

---

## 1. Pergunta Experimental e Hipótese

* **Pergunta de pesquisa:** *É possível desenvolver um tanque de aquicultura para a tilápia-do-nilo integrado a um sistema IoT com gêmeo digital que opere de forma responsiva e atue diretamente sobre o ambiente para manter condições saudáveis de cultivo?*
* **Critério quantitativo (RNF1):** A latência ponta a ponta entre a leitura na camada de borda e a atualização do contexto no *Orion Context Broker* deve ser **inferior a 1.000 ms (1 s)**.

---

## 2. Ambiente de Execução (Hardware e Software)

Todos os serviços da pilha FIWARE, simuladores de dispositivos de borda e camadas de persistência/visualização foram executados em contêineres Docker isolados em uma mesma rede virtual (`docker-compose.yml`).

### Hardware e Sistema Operacional do Hospedeiro
* **Processador:** AMD Ryzen 5 5700X (3,4 GHz)
* **Memória RAM:** 32 GB (14 GB em uso médio durante o ensaio)
* **GPU:** AMD Radeon RX 6600 XT
* **Sistema Operacional:** GNU/Linux Arch
* **Carga média da CPU durante o experimento:** ~2%

### Versões dos Componentes da Pilha

| Componente | Papel na Arquitetura | Versão |
| :--- | :--- | :---: |
| **Mosquitto** | Broker de mensageria MQTT (camada de borda) | `2.0.18` |
| **IoT Agent JSON** | Tradução MQTT/JSON ↔ NGSI-v2 | `3.7.0` |
| **Orion Context Broker** | Gerenciador central de contexto NGSI-v2 | `4.1.0` |
| **MongoDB** | Armazenamento de estado atual e assinaturas do Orion/IoT Agent | `6.0` |
| **Cygnus** | Conector de persistência histórica orientado a notificações | `3.11.0` |
| **MySQL DB** | Banco de dados relacional para séries temporais históricas | `8.0` |
| **Grafana** | Painel de observabilidade e visualização 2D | `10.4.0` |

---

## 3. Métrica, Protocolo de Coleta e Linha de Base

### Definição da Métrica ($\Delta_{\text{lat}}$)
A latência ponta a ponta entre o envio dos dados pelo nó sensor (`esp32-waterstation`) e a efetiva atualização da entidade `urn:ngsi-ld:WaterStation:WS001` no *Orion Context Broker* é calculada a partir dos carimbos de tempo ISO-8601 registrados na própria entidade:

$$\Delta_{\text{lat}} = \text{dateModified} - \text{média}(\text{TimeInstant})$$

Onde:
* $\text{TimeInstant}$ é o metadado temporal atribuído às leituras dos 4 sensores (`waterTemperature`, `oxygenLevel`, `phLevel`, `salinityLevel`).
* $\text{dateModified}$ é o carimbo de tempo da última modificação confirmada pelo Orion Context Broker.

### Protocolo de Execução
* **Duração do ensaio:** 60 minutos contínuos (1 hora).
* **Intervalo de amostragem:** 1 consulta a cada 5 segundos ($0,2\text{ Hz}$), totalizando **$n = 720$ amostras**.
* **Filtro de integridade:** O script de coleta descarta leituras repetidas (sem alteração em `dateModified` ou `TimeInstant` em relação ao ciclo anterior) para contabilizar apenas atualizações efetivamente processadas.
* **Linha de base:** Projeto de referência **Estufa PEL 220**, avaliado sob o mesmo intervalo de 60 minutos, mesma pilha FIWARE, protocolo MQTT e simulação de nós ESP32 ($n = 719$ amostras válidas).

---

## 4. Resultados Obtidos (Tabela IX do Artigo)

| Configuração | Amostras Válidas ($n$) | Aproveitamento | Mediana (ms) | Percentil 95 — p95 (ms) | Status frente ao RNF1 ($< 1000\text{ ms}$) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Estufa PEL 220 (Linha de Base)** | 719 | 99,86% | **2,0** | **3,0** | Atendido |
| **Tanque Piscicultura (Este Trabalho)** | **720** | **100,0%** | **2,0** | **3,0** | **Atendido** |

### Análise dos Resultados
1. **Estabilidade e disponibilidade:** Todas as 720 amostras coletadas ao longo de 60 minutos apresentaram valores distintos e atualizados de `TimeInstant` e `dateModified`, comprovando 100% de aproveitamento sem perda de pacotes entre o simulador ESP32, o broker Mosquitto, o IoT Agent e o Orion.
2. **Desempenho frente à linha de base:** O sistema igualou exatamente a linha de base da Estufa PEL 220 (**2,0 ms** na mediana e **3,0 ms** no `p95`), mesmo operando com quatro grandezas ambientais simultâneas e três entidades de atuação provisionadas.
3. **Conformidade com requisitos não funcionais:**
   * **RNF1 (Latência < 1 s):** Atendido com folga de três ordens de grandeza (`2,0 ms` na mediana).
   * **RNF3 (Persistência $\ge 30$ dias):** Atendido pela gravação contínua das séries temporais pelo Cygnus no volume persistente do MySQL 8.0.
   * **RNF4 (Escalabilidade de novo tanque em < 1 h):** Atendido pelo provisionamento declarativo via API REST (NGSI-v2) e scripts automatizados de dispositivos e assinaturas.

## 5. Como Reproduzir o Experimento

## 6. Ameaças à Validade e Limitações

1. **Execução em hospedeiro único:** Todos os contêineres operaram na mesma máquina física via rede bridge do Docker, eliminando latências de propagação, jitter e perdas de pacotes típicas de enlaces sem fio (Wi-Fi / LoRa) em tanques reais. Os valores obtidos representam, portanto, uma **linha de base de melhor caso**.
2. **Ausência de ensaio de estresse (*stress test*):** O experimento ocorreu sob carga nominal (2% de uso de CPU), sem injeção deliberada de sobrecarga de memória, retenção de fila no broker ou queda prolongada de rede.
3. **Origem do carimbo temporal (`TimeInstant`):** O metadado `TimeInstant` utilizado no cálculo de $\Delta_{\text{lat}}$ reflete o instante de processamento/publicação no pipeline do simulador e do IoT Agent, não incluindo atrasos de conversão analógico-digital (ADC) de sensores físicos reais.
4. **Controle em malha fechada centralizado (RNF2):** A lógica de decisão automática foi validada no gêmeo digital integrado ao Orion. A execução autônoma local na placa ESP32 durante desconexões superiores a 30 minutos (RNF2) permanece mapeada como trabalho futuro.
