# Atuadores integrados ao Gêmeo Digital (tanque T001)

Arquivos principais:

- `actuators/aerator/aerator.py`: API de aerador (porta 5001).
- `actuators/waterPump/waterPump.py`: API de bomba (porta 5002).
- `actuators/feeder/feeder.py`: API de alimentador (porta 5003).

Arquivos auxiliares incluídos para integração:

- `digital-twin/`: versão anteriormente fornecida do Twin, mantida sem alterações.
- `docker-compose.yml`: Compose baseado no arquivo do usuário, acrescido do `digital-twin`, sem os dois jobs que recriavam subscrições automáticas legadas. Expõe as portas dos controladores somente em `127.0.0.1`.
- `actuators/shared/esp32_actuators/esp32_actuators.py`: compatibilidade pontual: aceita `close` e `closed` no alimentador; permite token de execução opcional.
- `tests/test_actuator_integration.py`: testes de contrato HTTP com Twin simulado.

## Comportamento

1. `POST /manual` exige `X-Control-Token` igual ao `CONTROL_TOKEN`, encaminha `actuator`, `command`, `durationSeconds` (inteiro, padrão 300) e `requestId` (opcional) ao Twin (`http://digital-twin:8010/manual`). **Não existe fallback ao Orion**. Erros do Twin são propagados e indisponibilidade retorna 503.
2. `POST /auto` exige o mesmo token, encaminha `actuator` ao Twin (`/auto`) e não avalia regras localmente.
3. `POST /execute` recebe `{ "command": "on", "value": "", "deviceId": "aerator001", "source": "motor-commander" }` (ou os comandos/dispositivo correspondentes). Valida a origem declarada e atualiza estado simulado localmente. Retorna `{ "ok": true, "executed": true, "simulated": true, ... }` sem acionar Orion, Twin ou MQTT. Não é comprovação física.
4. `POST /notify` nos controllers antigos do aerador e bomba é somente leitura e responde 200, evitando comandos automáticos paralelos.
5. O alimentador não possui scheduler autônomo. `POST /pause` retorna 409 (evita pausa local inconsistente); `POST /refill` repõe estoque simulado local.

## Exemplo (com portas locais do Compose)

```sh
export CONTROL_TOKEN='substitua-pelo-token-configurado-no-.env'
curl -i -X POST http://localhost:5001/manual \
  -H "X-Control-Token: $CONTROL_TOKEN" -H 'Content-Type: application/json' \
  -d '{"command":"off","durationSeconds":300,"requestId":"teste-001"}'
curl -i -X POST http://localhost:5001/auto \
  -H "X-Control-Token: $CONTROL_TOKEN" -H 'Content-Type: application/json' -d '{}'
curl -s http://localhost:5001/status
```

Manual aceita aerador e bomba `on/off`, alimentador `open/close`. O alimentador NÃO aceita `grams` em `/manual`, pois a API atual do Twin não possui campo de quantidade; `open` executado pela ESP32 usa porção configurada localmente por padrão, ou `value` numérico caso fornecido pelo Motor Commander. A dosagem não é deduplicável de maneira robusta quando o MQTT é reenviado sem `commandId`; mensagens MQTT atuais não carregam esse ID. O código local deduplica somente quando `commandId` é fornecido. Uma confirmação `ok` representa somente o serviço simulado.

## Instalação

- Copie os três scripts para os diretórios `actuators/` existentes. Os Dockerfiles legados devem copiar os mesmos nomes de scripts; não foram disponibilizados nesta entrega.
- Use `digital-twin/` e o `docker-compose.yml` fornecidos como ponto de partida caso ainda não tenha instalado a versão recente do Twin. Aplique também a pequena alteração no `esp32_actuators.py` para suportar `close` (o original permite apenas `closed`). O Compose entregue já configura `EXECUTE_TOKEN` nos quatro serviços (ESP32 e três controladores), reutilizando `CONTROL_TOKEN`. Se optar por não usar o Compose, configure o mesmo `EXECUTE_TOKEN` nos quatro; sem ele, `/execute` aceita chamadas de qualquer cliente que alcance a porta/rede Docker. Restrinja acesso a essa rede.
- Mantenha `CONTROL_TOKEN` configurado tanto no Twin quanto nos três controladores; não exponha nem versione o valor. As portas dos controladores estão vinculadas a loopback no Compose disponibilizado; o Twin não tem porta publicada.
- Desative no Orion as subscriptions antigas já existentes, após identificar seus IDs reais, que apontam para `aerator-controller` e `water-pump-controller`. Remover os jobs Compose impede recriação, **mas não apaga subscriptions já gravadas no Orion**. Evite outras aplicações que ainda publiquem comandos a ele.
- Confirme no IoT Agent que Aerator/Pump/Feeder e os atributos de comando `on/off/open/close` foram provisionados. `provision.py` não foi alterado por falta da versão efetiva desse arquivo.
- Execute `docker compose config` e `docker compose up -d --build` no ambiente com Docker; verifique logs de `digital-twin`, `esp32-actuators` e dos três controladores. Nenhum teste real de containers, MQTT ou Orion foi realizado aqui.

## Testes locais

```sh
python3 -m unittest discover -s tests -v
python3 -m unittest discover -s digital-twin/tests -v  # requer pymongo
```

**Limites:** estados dos atuadores ficam em memória (perdidos após reinício). O Twin guarda override no Mongo; esses dados são separados. O endpoint de execução não oferece garantia de idempotência distribuída/entrega exatamente uma vez. O módulo feeder calcula ração simulada, não substitui segurança nem confirmação física. O Twin atual não valida oxigênio antes do comando manual de alimentação, nem inclui um campo para dosagem em gramas.
