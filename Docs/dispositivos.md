# Especificação de Dispositivos, Sensores e Atuadores

<!--
Alimenta a seção IV - Implementação do artigo.
Atende à aula 03 - dispositivos da PEL220.
-->

Este documento detalha os nós de borda, a cadeia de medição (grandezas, faixas, unidades e taxas de amostragem), os atuadores e o contrato de comunicação MQTT utilizados na simulação do tanque de piscicultura de Tilápia-do-Nilo (*Oreochromis niloticus*).

## 1. Nós de Borda (Microcontroladores - ESP32)

Na arquitetura do sistema, a camada de percepção e atuação (`SCD`) é feita em nós baseados em **ESP32** (simulados via contêineres Python na infraestrutura atual):

| Nó | ID no Broker | Papel na Arquitetura | Interfaces / Protocolos |
| :--- | :--- | :--- | :--- |
| **WaterStation** | `ws001` | Concentrador de leitura dos parâmetros físico-químicos da água e envio periódico de telemetria. | HTTP POST interno (sensores simulados $\rightarrow$ gateway) e MQTT (`Publish` a cada 5 s). |
| **Motor Commander** | `motor001` | Controlador de potência dos atuadores, confirmação de comandos (`cmdexe`) e execução de regra local de contingência. | MQTT (`Subscribe` em comandos, `Publish` em resultados/estado) e enlace direto de contingência com `ws001`. |


## 2. Cadeia de Medição (Sensores)

| Grandeza | Atributo JSON (`attrs`) | Unidade | Faixa Ideal (Tilápia) | Dispositivo Físico de Referência | Taxa de Amostragem |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Temperatura da Água** | `waterTemperature` (`t`) | °C | 26,0 °C a 30,0 °C | DS18B20 | 0,2 Hz (1 leitura / 5 s) |
| **Oxigênio Dissolvido** | `oxygenLevel` (`o`) | mg/L | $\ge$ 4,5 mg/L | Atlas Scientific DO Kit | 0,2 Hz (1 leitura / 5 s) |
| **Potencial Hidrogeniônico** | `phLevel` (`p`) | pH | 6,5 a 8,5 | DFRobot PH-4502C | 0,2 Hz (1 leitura / 5 s) |
| **Salinidade** | `salinityLevel` (`s`) | ppt (g/L) | $\le$ 5 ppt | DFRobot DFR0300 | 0,2 Hz (1 leitura / 5 s) |
<!--
| **Nível da Água** | `waterLevel` (`l`) | `CMT` | cm | 80 cm a 120 cm | 0,2 Hz (1 leitura / 5 s) |
-->

## 3. Atuadores e Regras de Contingência

| Atuador | Entidade Associada | Comando NGSI / MQTT | Ação Física no Tanque | Regra Local de Contingência (Fallback) |
| :--- | :--- | :--- | :--- | :--- |
| Atuador | Entidade Associada | Comando NGSI / MQTT | Dispositivo Físico de Referência | Ação Física no Tanque | Regra Local de Contingência (Fallback) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Aerador** | `Aerator` | `on` / `off` | Nagano NAC220 | Difusão de oxigênio na coluna d'água. | Liga automaticamente se `oxygenLevel < 4,5 mg/L` e o servidor/Orion estiver inacessível (autonomia mínima de 30 min). |
| **Bomba de Água** | `WaterPump` | `on` / `off` | AquaLife BP100 | Renovação parcial com água fresca e regulação térmica/química. | Liga por pulso de segurança se `waterTemperature > 32,0 °C` sem rede. |
| **Alimentador Automático** | `Feeder` | `open` / `closed` | Bonkoski B800 | Liberação programada de ração. | Bloqueado em modo de contingência (evita degradação da qualidade da água sem supervisão). |

## 4. Contrato de Comunicação MQTT (IoT Agent JSON)

* **Broker:** Eclipse Mosquitto 2.0 (porta `1883`, QoS 1 para comandos e QoS 0/1 para telemetria).
* **Chave de Serviço (`apikey`):** `pel220` | **Tenant (`fiware-service`):** `piscicultura` | **Service Path:** `/tanque01`.
* **Tópico de Telemetria (`WaterStation` $\rightarrow$ `IoT Agent`):**
  * Tópico: `/json/pel220/ws001/attrs`
  * Carga útil: `{"t": 27.4, "o": 6.1, "p": 7.2, "s": 1.5}`

* **Tópico de Comando (`IoT Agent` $\rightarrow$ `Motor Commander`):**
  * Tópico: `/pel220/motor001/cmd`
  * Carga útil: `{"aerator": "ON"}`
* **Tópico de Confirmação (`Motor Commander` $\rightarrow$ `IoT Agent`):**
  * Tópico: `/json/pel220/motor001/cmdexe`
  * Carga útil: `{"aerator_status": "OK", "aerator_info": "EXECUTED"}`
  

## 5. Comparativo: Ambiente Simulado vs. Implantação Física Real

| Aspecto | Ambiente Simulado (Atual) | Ambiente Físico Real (Alvo) |
| :--- | :--- | :--- |
| **Hardware de Borda** | Contêineres Python (`esp32-waterstation` e `esp32-motor-commander`). | Placas físicas ESP32-S3/WROOM com Wi-Fi 2,4 GHz. |
| **Sensores** | Geradores estocásticos/climáticos em Python (`sensors/*`). | Sondas submersas industriais (DS18B20, eletrodo de pH, sonda DO, ultrassônico). |
| **Acionamento** | Atualização de estado em memória e publicação MQTT. | Módulo de relés optoacoplados (3,3 V $\rightarrow$ 24 V / 220 V) + contatoras. |
| **Pilha FIWARE** | Contêineres Docker/Podman em host local. | Idêntica (executada em gateway de borda / Mini PC local na propriedade). |
