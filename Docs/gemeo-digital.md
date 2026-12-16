# Canvas do Gêmeo Digital — Tanque de Piscicultura (`Tank:T001`)

Este documento especifica o **Gêmeo Digital** do sistema IoT aplicado ao cultivo de tilápia-do-nilo (*Oreochromis niloticus*), conforme os requisitos da norma **ISO/IEC 30173:2023**, a taxonomia de fluxo de dados de **Kritzinger et al. (2018)** e a escala de maturidade de **Ristvej et al. (2026)**.

---

## 1. Entidade-Alvo e Fidelidade da Representação

* **Entidade-alvo física:** Tanque de piscicultura de água doce (`urn:ngsi-ld:Tank:T001`), destinado à criação intensiva de tilápia-do-nilo, instrumentado pela estação de monitoramento `WaterStation:WS001` e pelos atuadores `Aerator:A001`, `WaterPump:P001` e `Feeder:F001`.
* **O que é representado no modelo digital:**
  * Estado físico-químico da água em 4 variáveis críticas: temperatura (`waterTemperature`, em °C), oxigênio dissolvido (`oxygenLevel`, em mg/L), `phLevel`, em pH e salinidade (`salinityLevel`, em ppt).
  * Estado operacional e histórico dos três atuadores (`state`, `on_status` / `open_status`, `on_info` / `open_info`).
  * Visualização bidimensional (2D) do estado do tanque no painel de observabilidade (Grafana) e no cliente de gêmeo digital, associada às regras de decisão para manutenção do bem-estar animal.
* **O que fica de fora (escopo e abstração):**
  * Dinâmica de fluidos computacional (CFD / hidrodinâmica 3D da coluna d'água).
  * Compostos nitrogenados (amônia não ionizada, nitrito e nitrato) e turbidez.
  * Biomassa individual, contagem óptica de peixes ou consumo metabólico individualizado.

---

## 2. Sincronização e Fluxo Bidirecional de Dados

De acordo com **Kritzinger et al. (2018)**, o sistema classifica-se como **Gêmeo Digital** (*Digital Twin*), pois possui fluxo automático de dados nos dois sentidos entre a camada física (simulada) e a representação digital:

| Sentido do Fluxo | Caminho Técnico (Protocolo e Componentes) | Frequência / Gatilho |
| :--- | :--- | :--- |
| **Físico → Digital** | `esp32-waterstation` → Broker MQTT (`Mosquitto` em `/json/pel220/ws001/attrs`) → `IoT Agent JSON` → `Orion Context Broker` (NGSI-v2 `PATCH`) → `Cygnus` → `MySQL` | Periódico: **0,2 Hz** (1 amostra a cada **5 s**) |
| **Digital → Físico** | `Gêmeo Digital / Controlador` → `Orion Context Broker` (NGSI-v2 `PATCH` em atributos de comando `on`/`off` ou `open`/`closed`) → `IoT Agent JSON` → Broker MQTT (`/pel220/<id>/cmd`) → `esp32-motor-commander` | Assíncrono (orientado a eventos e regras com histerese de 5 min) |

### Justificativa da Taxa de Sincronização
A taxa de **1 leitura a cada 5 segundos (0,2 Hz)** é adequada às decisões de controle do tanque porque a massa térmica e química da água apresenta alta inércia (variações significativas de temperatura, salinidade, pH e oxigênio dissolvido ocorrem na escala de minutos). Paralelamente, a latência ponta a ponta entre a publicação no nó e a atualização no Orion possui mediana de **2,0 ms** (`p95 = 3,0 ms`), garantindo que o estado digital reflita o tanque em tempo quase real.

---

## 3. Modos de Operação e Regras de Decisão

O gêmeo digital opera em dois modos selecionáveis pelo operador no painel de supervisão:
1. **Modo Manual:** O operador visualiza os indicadores e aciona diretamente os atuadores via API contextualizada (NGSI-v2), bloqueando interferências da malha automática.
2. **Modo Automático:** O gêmeo avalia continuamente as séries temporais recentes e dispara comandos corretivos quando uma variável permanece fora da faixa saudável da tilápia-do-nilo por **mais de 5 minutos consecutivos** (histerese temporal para evitar acionamentos espúrios por ruído de sensor):

| Variável Monitorada | Condição de Desvio | Persistência Mínima | Atuador Acionado | Comando Enviado | Objetivo Ambiental |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Temperatura da Água ($T_a$)** | $T_a < 26\text{ }^\circ\text{C}$ ou $T_a > 30\text{ }^\circ\text{C}$ | $> 5\text{ min}$ | `WaterPump:P001` | `on` | Renovação térmica da água |
| **Oxigênio Dissolvido ($OD_a$)** | $OD_a < 4,5\text{ mg/L}$ | $> 5\text{ min}$ | `Aerator:A001` | `on` | Elevação da aeração e oxigenação |
| **Salinidade ($S_a$)** | $S_a > 5\text{ ppt}$ | $> 5\text{ min}$ | `WaterPump:P001` | `on` | Diluição da salinidade excessiva |
| **Potencial Hidrogeniônico ($pH_a$)** | $pH_a < 6,5$ ou $pH_a > 8,5$ | $> 5\text{ min}$ | `WaterPump:P001` | `on` | Estabilização do equilíbrio ácido-base |

---

## 4. Como Saber se o Gêmeo Errou (Autodiagnóstico e Confiabilidade)

Para evitar que o gêmeo tome decisões baseadas em dados obsoletos ou atue sobre dispositivos inoperantes, são adotados três mecanismos de verificação de divergência (*desconfiança* do modelo):

1. **Idade do Dado (*Staleness*):** Cada leitura carrega o metadado `TimeInstant` gerado na borda e o atributo `dateModified` no Orion. No painel de observabilidade (pergunta *"Algum dispositivo parou de funcionar?"*), se a diferença entre o relógio atual e o último registro gravado ultrapassar **15 s** (3 ciclos perdidos), o sistema sinaliza alerta; acima de **60 s**, o dispositivo é marcado como inativo/falho e o acionamento automático dependente daquela leitura é inibido.
2. **Confirmação de Comando (*Closed-Loop Feedback*):** Todo comando enviado pelo gêmeo (`on` / `off` ou `open` / `closed`) exige retorno assíncrono do atuador nos atributos `on_status` / `open_status` (`OK` ou `ERROR`) e atualização do atributo `state`. Se o comando permanecer em estado `PENDING` ou divergir de `state` após o tempo limite, registra-se falha de atuação.
3. **Verificação de Resposta Ambiental:** O técnico acompanha no histórico do MySQL/Grafana (perguntas *"Como a água reagiu à bomba de água?"* e *"Como a água reagiu ao aerador?"*) se o acionamento produziu a deriva esperada na variável-alvo. A ausência de resposta física indica falha mecânica do atuador (ex.: bomba obstruída) ou descalibração do sensor.

---

## 5. Verificação Normativa (ISO/IEC 30173:2023)

| Exigência da Norma | Evidência no Sistema | Atende? |
| :--- | :--- | :---: |
| **Representação digital** | Painel 2D no Grafana, modelo lógico de 4 estados físico-químicos, regras de histerese e série histórica em MySQL | **Sim** |
| **De uma entidade-alvo** | Entidade contextualizada `urn:ngsi-ld:Tank:T001` representando um tanque de cultivo de tilápia-do-nilo | **Sim** |
| **Conexões de dados** | Comunicação bidirecional via MQTT (borda) e NGSI-v2/HTTP (Orion Context Broker) | **Sim** |
| **Convergência** | Sincronização contínua de estado entre os simuladores ESP32 (`waterstation` e `motor-commander`) e o Orion | **Sim** |
| **Taxa apropriada** | Amostragem a 0,2 Hz (5 s) com latência mediana de 2,0 ms, compatível com a inércia térmica e química da água | **Sim** |

---

## 6. Nível de Maturidade (Ristvej et al., 2026)

| Nível de Maturidade | Atende? | Evidência Observada no Projeto | O que Falta para Avançar |
| :--- | :---: | :--- | :--- |
| **1. Preparatório / Conceitual** | **Sim** | Modelo de dados NGSI-v2 formalizado (`Tank`, `WaterStation`, `Aerator`, `WaterPump`, `Feeder`) e arquitetura conteinerizada. | — |
| **2. Descritivo** | **Sim** | Telemetria em tempo real (5 s), persistência histórica via Cygnus/MySQL e painéis Grafana respondendo às perguntas de operação. | — |
| **3. Diagnóstico** | **Sim** | Detecção automática de violações de faixa da tilápia (RF2–RF6) e monitoramento de inatividade de sensores/atuadores. | Correlação automática de causa raiz entre múltiplos atuadores simultâneos. |
| **4. Preditivo** | **Parcial** | Uso de janela temporal deslizante de 5 min para filtrar tendências reais de ruídos transitórios antes de atuar. | Incorporar modelos físico-químicos ou de aprendizado de máquina para prever queda de $OD_a$ e picos de amônia antes da violação. |
| **5. Otimização e Autônomo** | **Parcial** | Malha fechada de atuação automática sobre aerador e bomba de água habilitável pelo operador. | Implementar otimização multiobjetivo (custo energético × taxa de conversão alimentar) e fallback autônomo na borda sem rede (RNF2). |
