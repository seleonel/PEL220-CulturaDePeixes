# Modelo de Dados Contextual (FIWARE NGSI-v2)
<!-- Atende as aulas 6 e 7
-->


Este documento especifica o modelo de entidades gerenciado pelo **Orion Context Broker**, seguindo as convenções dos **Smart Data Models** (FIWARE Foundation) e o padrão de escalabilidade `[A-z][A-z]?[0-9]{1,3}` definido para o projeto.

* **Tenant (`fiware-service`):** `piscicultura`
* **Escopo hierárquico (`fiware-servicepath`):** `/tanque01` (isolamento lógico por tanque; todas as requisições REST ao Orion/IoT Agent e tabelas geradas pelo Cygnus utilizam esse prefixo).


## 1. Diagrama de Entidades e Relacionamentos

Os relacionamentos seguem a convenção de navegação do **filho para o pai** (`refWaterTank`), permitindo consultas filtradas por tanque (`q=refWaterTank==urn:ngsi-ld:WaterTank:T001`).

![Diagrama de Entidades e Relacionamentos](figuras/EntidadesTanquePiscicultura.svg)


## 2. Dicionário de Atributos, Tipos, Unidades e Origem

| Entidade | Atributo | Tipo NGSI-v2 | Unidade (`unitCode`) | Origem | Descrição |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **WaterTank** | `species` | `Text` | — | Estático | Espécie cultivada (`Oreochromis niloticus`). |
| **WaterTank** | `capacityLiters` | `Number` | `LTR` (Litros) | Estático | Volume nominal do tanque. |
| **WaterTank** | `location` | `geo:json` | — | Estático | Coordenadas geográficas do tanque. |
| **WaterStation** | `waterTemperature` | `Number` | `CEL` (°C) | Medida (MQTT) | Temperatura instantânea da água. |
| **WaterStation** | `oxygenLevel` | `Number` | `MGM` (mg/L) | Medida (MQTT) | Concentração de oxigênio dissolvido. |
| **WaterStation** | `phLevel` | `Number` | `Q30` (pH) | Medida (MQTT) | Acidez/alcalinidade da água. |
| **WaterStation** | `salinityLevel` | `Number` | `PPT` (ppt) | Medida (MQTT) | Concentração de sais dissolvidos. |
| **WaterStation** | `TimeInstant` | `DateTime` | ISO 8601 | Calculado (IoT Agent) | Carimbo de tempo da última atualização recebida. |
| **WaterStation** | `refWaterTank` | `Relationship` | — | Estático | Vínculo com a entidade pai `WaterTank`. |
| **Aerator / WaterPump / Feeder** | `state` | `Text` | — | Medida (MQTT) | Estado operacional atual (`ON`, `OFF`, `IDLE`). |
| **Aerator / WaterPump / Feeder** | `on` / `off` (ou `open` / `closed`) | `command` | — | Comando | Gatilho de atuação enviado via `PATCH` no Orion. |
| **Aerator / WaterPump / Feeder** | `*_status` / `*_info` | `commandStatus` / `Text` | — | Retorno (`cmdexe`) | Confirmação de execução vinda do `Motor Commander`. |
| **Aerator / WaterPump / Feeder** | `refWaterTank` | `Relationship` | — | Estático | Vínculo com a entidade pai `WaterTank`. |


<!-- | **WaterStation** | `waterLevel` | `Number` | `CMT` (cm) | Medida (MQTT) | Altura da coluna d'água. | -->

## 3. Exemplos de Payload JSON (Formato Normalizado NGSI-v2)
<!--
Disponível, também, nos arquivos de provisão (fiware/provision.py) - WaterStation já feito.

Os demais (Aerator, WaterPump e Feeder) foram inferidos 
-->

### Entidade `WaterTank`
```json
{
  "id": "urn:ngsi-ld:WaterTank:T001",
  "type": "WaterTank",
  "species": { "type": "Text", "value": "Oreochromis niloticus" },
  "capacityLiters": { "type": "Number", "value": 10000, "metadata": { "unitCode": { "type": "Text", "value": "LTR" } } },
  "location": { "type": "geo:json", "value": { "type": "Point", "coordinates": [-46.5792, -23.7258] } }
}
```

### Entidade `WaterStation`
```json
{
  "id": "urn:ngsi-ld:WaterStation:WS001",
  "type": "WaterStation",
  "waterTemperature": { "type": "Number", "value": 27.4, "metadata": { "unitCode": { "type": "Text", "value": "CEL" } } },
  "oxygenLevel": { "type": "Number", "value": 6.1, "metadata": { "unitCode": { "type": "Text", "value": "MGM" } } },
  "phLevel": { "type": "Number", "value": 7.2, "metadata": { "unitCode": { "type": "Text", "value": "Q30" } } },
  "salinityLevel": { "type": "Number", "value": 1.5, "metadata": { "type": "Text", "value": "PPT" } } },
  "refWaterTank": { "type": "Relationship", "value": "urn:ngsi-ld:WaterTank:T001" }
}
```
<!--
  "waterLevel": { "type": "Number", "value": 100.0, "metadata": { "unitCode": { "type": "Text", "value": "CMT" } } },
-->

### Entidade `Aerator` (mesma estrutura para `WaterPump` e `Feeder`)
```json
{
  "id": "urn:ngsi-ld:Aerator:A001",
  "type": "Aerator",
  "state": { "type": "Text", "value": "OFF" },
  "on": { "type": "command", "value": "" },
  "off": { "type": "command", "value": "" },
  "on_status": { "type": "commandStatus", "value": "OK" },
  "refWaterTank": { "type": "Relationship", "value": "urn:ngsi-ld:WaterTank:T001" }
}
```

## 4. Ciclo de Vida das Entidades e Subscrições Históricas
<!--
Lógica disponível no fiware/provision_history.py
-->
* **Quem cria:** Script de inicialização (`fiware/provision.py`) via API REST do Orion (`POST /v2/entities`) e do IoT Agent (`POST /iot/devices`).
* **Quem atualiza:** O `IoT Agent JSON` atualiza continuamente os atributos medidos (`waterTemperature`, `oxygenLevel`, `phLevel`, `salinityLevel`, `state`) e o carimbo `TimeInstant`; o `Controlador` dispara comandos via `PATCH /v2/entities/{id}/attrs`.
* **Quem apaga:** Administrador do sistema ou script de limpeza (`DELETE /v2/entities/{id}`) durante manutenção ou desativação de um tanque.
* **Subscrição Histórica (`fiware/provision_history.py`):** Assina alterações em `waterTemperature`, `oxygenLevel`, `phLevel`, `salinityLevel` (da `WaterStation:WS001`) e `state` (dos atuadores `Aerator:A001`, `WaterPump:P001` e `Feeder:F001`) no escopo `fiware-service: piscicultura` e `fiware-servicepath: /tanque01`, notificando o **FIWARE Cygnus** (`http://cygnus:5050/notify`) para persistência em série temporal no **MySQL** (retenção mínima de 30 dias).

