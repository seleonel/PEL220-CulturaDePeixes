# Godot 4 — Gêmeo digital do tanque de tilápias

Projeto Godot com 12 scripts refinados, a cena `principal.tscn`, `project.godot` e configuração. A interface 3D, o cardume, os três atuadores, as quatro sondas, o editor de regras, os gráficos, os cenários "E se..." e a câmera orbital foram preservados/adaptados.

## Arquitetura (única autoridade de comandos)

`Godot (CRUD + monitoramento + pedido manual) -> API Python Digital Twin -> MongoDB/regras -> FIWARE Orion -> IoT Agent -> ESP32 Workstation -> atuadores`

A estação de sensores, `urn:ngsi-ld:WaterStation:WS001`, fornece os quatro atributos `waterTemperature`, `oxygenLevel`, `salinityLevel`, `phLevel` (e não quatro entidades FIWARE independentes). Os atuadores são `urn:ngsi-ld:Feeder:F001`, `urn:ngsi-ld:WaterPump:P001` e `urn:ngsi-ld:Aerator:A001`. Os IDs de sondas em `catalogo.gd` são apenas IDs visuais que facilitam separar os cartões e objetos 3D. Ajuste os IDs apenas se seu provisionamento real diferir.

`orion.gd` mantém o nome do Autoload por compatibilidade, mas **não** se conecta ao Orion. Ele só aceita caminhos relativos da API Python e fornece o cabeçalho `X-Control-Token`. O nome não significa que Godot tenha autoridade no Orion. `regras.gd` só gerencia definições na API Python e lê seu estado; não avalia regras locais. `gemeo.gd` lê telemetria, solicita `/manual` ou `/auto` ao Python e só mostra um comando como solicitado após sucesso HTTP. O status `accepted_by_orion` não prova que o atuador executou o comando fisicamente. `modelo.gd` simula cenários apenas para visualização (hipóteses demonstrativas de tanque com 50 m³): nunca escreve no Orion.

## Pré-requisitos e configuração

1. Use **Godot 4.x**, abra `project.godot` e execute `principal.tscn`. Autoloads já estão cadastrados nesta cópia. Se integrar ao projeto original, copie `scripts/*.gd`, configure os Autoloads na ordem `Config`, `Orion`, `Gemeo`, `Regras`, `Modelo`, e aponte a cena principal para `principal.gd`.
2. A API Python deve estar rodando com **um único processo/instância de controle**, `CONTROL_TOKEN` configurado, MongoDB e Orion acessíveis do contêiner Python; publique a porta 8010 na rede local ou por túnel autenticado. Se Godot rodar no host, a URL padrão é `http://127.0.0.1:8010`; `http://digital-twin:8010` só é alcançável dentro da rede Docker.
3. Antes de iniciar o Godot nativo, defina `DIGITAL_TWIN_URL` e `DIGITAL_TWIN_TOKEN` nas variáveis de ambiente. O token deve ser o mesmo `CONTROL_TOKEN` configurado no serviço Python. Não coloque o token em `config.json`, no repositório, nem exporte-o para um cliente web distribuído; proteja a API com HTTPS e autenticação/controle de acesso em rede não confiável.
4. Confirme que seu `digital_twin.py` (com CRUD e prioridades/histerese já existente) tem `GET /context`. **O Python anexado não trazia esse endpoint**: aplique a atualização mínima de leitura com `python patch_digital_twin_context.py /caminho/para/digital_twin.py`, depois reinicie o contêiner Python. O utilitário valida sintaxe com `ast.parse` e guarda backup `.before_godot.bak` antes de modificar. Não cria rotas de escrita, não modifica `ACTUATORS` nem a lógica de comando; se a versão do arquivo divergir da estrutura esperada, o utilitário aborta sem alterar. Verifique o diff antes de implantar.
5. Garanta que **nenhum controlador paralelo** continue com subscrições automáticas enviando comandos ao Orion (aerator/water-pump/feeder services, jobs ou outra instância do Twin). O Python deve ser o único writer de comandos. A saída do Orion passa ao IoT Agent, depois à ESP32 Workstation provisionada.

## Contrato HTTP com a API Python

Todas as chamadas do Godot são endereçadas a `DIGITAL_TWIN_URL`, usando `X-Control-Token`:

- `GET /context`: resposta `{"station":{"id":"urn:ngsi-ld:WaterStation:WS001","waterTemperature":28.0,"oxygenLevel":5.8,"salinityLevel":1.0,"phLevel":7.2,"_ts":1730000000},"actuators":{"aerator":{"id":"urn:ngsi-ld:Aerator:A001","state":"OFF","_ts":1730000000}}}`. `_ts` é Unix UTC observado pela origem. A UI considera leitura sem timestamp como indisponível, não como atual. `patch_digital_twin_context.py` monta este endpoint sem alterar os sistemas comandados.
- `GET /rules`, `GET /rules/status`, `POST /rules`, `PUT /rules/{id}`, `PATCH /rules/{id}/enabled`, `DELETE /rules/{id}`: definições e estados persistidos no Python/MongoDB. O formulário edita regras `threshold` com prioridade 1–10, condição, duração e histerese. Regras `periodic` são mostradas mas não editadas pelo formulário.
- `POST /manual` envia `{"actuator":"aerator|water_pump|feeder", "command":"on|off" (ou "open|close" para feeder),"durationSeconds":300,"requestId":"..."}`. Não altera estado visual antes de receber a resposta. O override expira conforme regras Python.
- `POST /auto` com `{"actuator":"aerator|water_pump|feeder"}` devolve controle automático ao Python. `GET /status` informa os overrides (`mode: "manual"`/`"auto"`). A leitura do atuador físico (ON/OFF), quando Orion fornece `state` e timestamp, é mostrada separadamente.

Para testar apenas leitura sem enviar comandos:

```
curl -i -H "X-Control-Token: $CONTROL_TOKEN" http://127.0.0.1:8010/context
curl -i -H "X-Control-Token: $CONTROL_TOKEN" http://127.0.0.1:8010/rules
curl -i -H "X-Control-Token: $CONTROL_TOKEN" http://127.0.0.1:8010/status
```

## Considerações e limites

- A UI 3D preserva a geometria ilustrativa do projeto anterior; não representa a escala volumétrica de 50 m³. Os coeficientes em `modelo.gd` são demonstrativos, não calibrados para aquicultura em operação real. Sensores/atuadores offline não devem ser simulados como confirmados: `modo_demonstracao=false`.
- O arquivo **Python mais antigo**, que também apareceu entre os anexos, só tinha `/health`, `/status`, `/manual`, `/auto` e `/notify`. Use a versão do `digital_twin.py` que **já inclui CRUD de regras/prioridades/histerese**. A ferramenta de patch acima só adiciona a consulta `/context` e não transforma a versão antiga em um motor completo de regras.
- Em algumas implementações IoT Agent, a leitura Orion do atuador contém apenas um comando sem atributo `state` ou sem timestamp. Nessa situação a interface não inventa estado ON/OFF: aparece indisponível; o firmware/IoT Agent deve publicar feedback de `state` com data da observação para monitoramento físico.
- A telemetria do `GET /context` é uma leitura read-only do Orion feita exclusivamente pelo Python, que usa sua credencial FIWARE e pode retornar `503` quando a estação está indisponível. Não habilite comandos ao Orion nas APIs separadas de sensores ou no Godot.
- Validação realizada aqui: referências de scripts, verificação estática de caminhos HTTP, revisão de tipos/estrutura, teste de compilação Python do patch de contexto. **Godot 4 não estava instalado no ambiente; não foi possível executar o editor Godot nem testar a cadeia Docker/Orion/ESP32/atuadores reais.** Execute o projeto no Godot 4 e valide os logs antes de usar em hardware.
