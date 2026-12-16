# Descrição de arquitetura do tanque de piscicultura — segundo a ISO/IEC/IEEE 42010


## 1. Entidade de interesse

O sistema de monitoramento, automação e observabilidade de um tanque de piscicultura destinado ao cultivo de Tilápia-do-Nilo.

O sistema compreende:
* Sensores de temperatura, pH, salinidade e oxigênio dissolvido;
* Atuadores de alimentação, aeração e renovação da água;
* Comunicação MQTT;
* Plataforma FIWARE;
* Armazenamento histórico e disponibilização em _dashboards_ operacionais;


Fora do escopo: 
* Compra de insumos;
* Gestão financeira da produção;
* Rede elétrica; 
* Reconhecimento e gestão de peixes dentro do tanque (isso é, tempo de engorda, população por m³ etc);

## 2. Interessados e preocupações

| ID | Interessado | Preocupação |
|---|---|---|
| P1 | Piscicultor | Saber antecipadamente se a água apresenta condições inadequadas para a criação dos peixes |
| P2 | Piscicultor | Saber quando é necessário alimentar os peixes, renovar a água ou realizar alguma intervenção |
| P3 | Técnico de aquicultura | Saber se os dados dos sensores são confiáveis e se os parâmetros utilizados são adequados à espécie cultivada. |
| P4 | Técnico de manutenção | Trocar um sensor ou o nó sem parar o resto e sem reprogramar a plataforma |
| P5 | Integrador | Adicionar novos sensores, atuadores ou tanques sem precisar modificar toda a arquitetura |
| P6 | Todos | O que acontece com o tanque quando a internet ou a rede local cai? |
| P7 | Piscicultor e integrador | Quem pode consultar as informações e quem pode comandar os atuadores remotamente? |
| P8 | Piscicultor | Quanto custa manter o sistema funcionando, considerando energia, conectividade e manutenção? |


## 3. Pontos de vista adotados
<!--


| Ponto de vista | Pergunta que responde | Quem pergunta |
| :--- | :--- | :--- |
| **Fundamental** | O que é IoT? Este sistema ou componente é IoT? Quais as características essenciais? | arquitetos, especialistas de domínio, donos do sistema |
| **Negócio** | Como as capacidades IoT geram valor e novos modelos de negócio? | gestores e donos do sistema |
| **Uso** | Como usuários (humanos e digitais) interagem com o sistema — e o sistema com a entidade física? | arquitetos e gerentes de projeto |
| **Funcional** | Que funções abstratas o sistema precisa implementar? | arquitetos e especialistas em normas |
| **Confiança** | Como projetar e comprovar segurança, privacidade, confiabilidade, segurança física e manutenibilidade? | engenheiros e gestores de segurança e privacidade |
| **Construção** | Que padrões de projeto usar para construir o sistema e seus componentes? | arquitetos e projetistas |

-->

| Ponto de vista (ISO/IEC 30141) | Preocupações que responde | Tipos de modelo usados |
|---|---|---|
| Uso | P1, P2, P8 | tabela de casos de uso com frequência e prazo |
| Funcional | P1, P3, P5 | diagrama de componentes por domínio; fluxos de dados |
| Construção (implantação) | P4, P6 | diagrama de implantação: nós, redes, portas |
| Confiança (*trustworthiness*) | P6, P7 | análise dos pilares de confiança (safety, segurança da informação, confiabilidade e privacidade) e cadeia de disponibilidade |

## 4. Vista de uso

| Caso de uso | Ator | Frequência | Prazo aceitável |
|---|---|---|---|
Acompanhar as condições da água no painel |	Piscicultor	| Algumas vezes ao dia	| Segundos
Receber alertas de oxigênio baixo, pH inadequado ou temperatura fora dos limites |	Piscicultor |	Quando acontece	| Segundos 
Consultar o histórico das condições da água	| Piscicultor, técnico em aquicultura |	Diária ou semanal |	Segundos
Verificar o estado dos equipamentos (bombas, aerador e alimentador)	| Piscicultor |	Algumas vezes ao dia |	Segundos
Verificar histórico/status de acionamento do alimentador automático |	Piscicultor	| Quando acontece |	Minutos
Comandar bomba e aerador remotamente |	Piscicultor |	Eventual |	Segundos
Analisar as condições do cultivo e identificar tendências |	Técnico em aquicultura |	Semanal	 | Minutos
Identificar falhas de sensores e dispositivos |	Técnico de manutenção |	Quando acontece |	Minutos
Consultar o estado de conectividade e funcionamento do sistema |	Técnico de manutenção, integrador	| Eventual ou quando acontece |	Minutos

## 5. Vista funcional
<!--
o que o sistema faz em termos de capacidades lógicas, independentemente da tecnologia ou do hardware onde será executado.
-->

```mermaid

flowchart BT
    subgraph PED["Entidade Física (PED)"]
        tanque["Tanque de piscicultura:<br/>água e Tilápias-do-Nilo"]
    end

    subgraph SCD["Sensoriamento e Controle (SCD)"]
        sensor["Leitura de parâmetros da água:<br/>temperatura, pH, salinidade e oxigênio"]
        atuador["Atuação e contingência local:<br/>bomba de água, aerador e alimentador"]
        mediador["Mediação de protocolos e<br/>padronização de mensagens"]
    end

    subgraph OMD["Operação e Gestão (OMD)"]
        prov["Provisionamento e registro<br/>de dispositivos e entidades"]
    end

    subgraph ASD["Aplicação e Serviço (ASD)"]
        contexto["Gerenciamento de contexto<br/>e estado atual"]
        historico["Persistência de séries temporais<br/>e histórico"]
        regras["Regras de automação,<br/>adaptação e alertas"]
        painel["Visualização operacional<br/>e análise de tendências"]
    end

    subgraph RAID["Acesso e Intercâmbio de Recursos (RAID)"]
        api["Interface de interoperabilidade<br/>para sistemas externos"]
    end

    subgraph UD["Usuário (UD)"]
        piscicultor["Piscicultor / Técnico em aquicultura"]
    end

    %% Interação física com o tanque (PED <-> SCD)
    tanque <-->|coleta físico-química| sensor
    tanque <-->|renovação, aeração e arraçoamento| atuador
    sensor <-->|contingência local de emergência| atuador

    %% Comunicação na borda e ingestão (SCD <-> ASD)
    sensor -->|telemetria| mediador
    mediador -->|comando e confirmação| atuador
    mediador <-->|atualização e despacho| contexto

    %% Processamento, histórico e visualização (ASD)
    contexto -->|notificação de estado| historico
    contexto <-->|subscrição e comando| regras
    historico -->|consulta histórica| painel
    contexto -->|estado atual| painel

    %% Gestão, acesso e usuário
    prov -.-> mediador
    prov -.-> contexto
    contexto --- api
    historico --- api
    painel -->|monitoramento e alertas| piscicultor
    piscicultor -.->|comando remoto manual| regras

```

## 6. Vista de implantação
<!--
Descreve onde e como os componentes de software são instalados e distribuídos na infraestrutura física e computacional.
-->
![Arquitetura proposta do sistema](figuras/ArquiteturaTanquePiscicultura.svg)

## 7. Vista de confiança

* **Segurança física (*safety*):** A regra local de contingência entre os nós ESP32 (`WaterStation` e `Motor Commander`) não depende da rede Docker para atuar em emergências de oxigênio dissolvido ou temperatura (garantindo operação offline por no mínimo 30 minutos); valores ou comandos fora dos limites seguros são recusados na borda e no controlador; caso o `Controlador` pare ou perca comunicação, os atuadores (`Aerator`, `WaterPump` e `Feeder`) retornam ao modo automático local para evitar estresse ou mortalidade das tilápias.
* **Segurança da informação:** Os endpoints de comando e configuração do gêmeo digital (`digital-twin`, porta `8010`) e dos controladores de atuadores (`5001` a `5003`) exigem autenticação via cabeçalho HTTP `X-Control-Token` validado por comparação em tempo constante (`hmac.compare_digest`) contra a variável de ambiente `CONTROL_TOKEN` (definida fora do controle de versão em `.env`), bloqueando acionamentos remotos não autorizados (HTTP `401`/`503`) e atendendo à preocupação **P7**. Na camada de mensageria e contexto, o broker `Mosquitto` e o `Orion Context Broker` operam em rede Docker interna isolada para o ambiente de simulação; para implantação em produção, a arquitetura prevê autenticação individual por dispositivo no broker MQTT, listas de controle de acesso (ACL) por tópico, proteção da API NGSI-v2 por proxy/PEP e cifragem TLS (`8883`/`443`).

* **Confiabilidade:** A disponibilidade da cadeia ponta a ponta (`WaterStation` $\rightarrow$ `MQTT/IoT Agent` $\rightarrow$ `Orion/MongoDB` $\rightarrow$ `Cygnus/MySQL` $\rightarrow$ `Grafana`) é menor que a de cada componente isolado, sendo os nós de borda no tanque (sensores e ESP32) os elos mais críticos; o desacoplamento via MQTT e a persistência dupla garantem que falhas no painel ou no histórico não interrompam a malha de controle.
* **Privacidade:** Sem coleta de dados pessoais nesta versão, pois o monitoramento se restringe a variáveis físico-químicas da água e ao estado dos atuadores; a inclusão futura de câmeras para monitoramento visual do cardume ou rastreamento de operadores alteraria esse escopo e exigiria controles de anonimização e acesso.

## 8. Correspondências entre as vistas

Regra: cada componente funcional roda em exatamente um nó de implantação, e cada fluxo da vista funcional atravessa pelo menos um enlace da vista de implantação.

| Componente (vista funcional) | Domínio | Onde roda (vista de implantação) |
| :--- | :--- | :--- |
| Leitura de parâmetros da água: temperatura, pH, salinidade e oxigênio | SCD | ESP32 (`C:WaterStation WS001` no Tanque T001) |
| Atuação e contingência local: bomba de água, aerador e alimentador | SCD | ESP32 (`C:Motor Commander` no Tanque T001) |
| Mediação de protocolos e padronização de mensagens | SCD | Rede Docker, contêiner `C:MQTT+iot_agent` (`Mosquitto` + `IoT Agent JSON`) |
| Gerenciamento de contexto e estado atual | ASD | Rede Docker, contêineres `C:Orion Context Broker` e `C:MongoDB` |
| Persistência de séries temporais e histórico | ASD | Rede Docker, contêineres `C:Fiware Cygnus` e `C:MySQL` |
| Regras de automação, adaptação e alertas | ASD | Rede Docker, contêiner `C:Controlador` |
| Visualização operacional e análise de tendências | ASD | Rede Docker, contêiner `C:Grafana` |
| Provisionamento e registro de dispositivos e entidades | OMD | Rede Docker, script de inicialização (execução única no `Orion` e `IoT Agent`) |
| Interface de interoperabilidade para sistemas externos | RAID | Rede Docker, endpoint HTTP/REST exposto pelo `C:Orion Context Broker` (API NGSI-v2) |

## 9. Decisões e justificativas

| Decisão | Alternativas descartadas | Porquê (benefício e compromisso assumido) | Preocupações |
| :--- | :--- | :--- | :--- |
| **Separação na borda em dois nós ESP32 (`WaterStation` e `Motor Commander`) com enlace direto de contingência** | Nó único concentrando sensores e atuadores; ou atuação dependente exclusivamente do servidor central | Isola a leitura físico-química do acionamento de potência e mantém o aerador/bomba operando em emergência se a rede cair. *Compromisso:* exige sincronização direta entre os dois nós e maior custo inicial de hardware. | P4, P6, P8 |
| **Uso de MQTT (`Mosquitto`) + `IoT Agent JSON` para ingestão e comandos** | Requisições HTTP diretas dos ESP32 para o Orion; ou protocolos proprietários fechados | Reduz consumo de energia e banda nos ESP32 e desacopla os dispositivos físicos da plataforma, permitindo trocar sensores sem parar o sistema. *Compromisso:* adiciona um componente intermediário de tradução na pilha Docker. | P4, P5, P6, P8 |
| **`Orion Context Broker` + `MongoDB` para gerenciamento do estado atual** | Banco relacional único para estado atual e histórico; ou *polling* direto entre controlador e sensores | Centraliza o estado em tempo real das entidades e dispara notificações imediatas via subscrição quando um parâmetro sai da faixa da Tilápia-do-Nilo. *Compromisso:* requer maior memória RAM no servidor para manter o broker e o banco NoSQL. | P1, P2, P3, P4, P5 |
| **Persistência histórica assíncrona com `FIWARE Cygnus` + `MySQL`** | Manter apenas o último valor no MongoDB; ou gravação síncrona bloqueante na malha de controle | Armazena séries temporais completas para auditoria técnica e análise de tendências sem adicionar latência à malha de atuação. *Compromisso:* exige política futura de expurgo/retenção de dados em disco. | P1, P3, P5, P8 |
| **`Controlador` dedicado para regras de adaptação automática** | Regras fixas apenas no firmware do ESP32; ou intervenção 100% manual do piscicultor | Centraliza os limiares biológicos da espécie e coordena ações compostas (`WaterPump`, `Aerator`, `Feeder`) com retorno de execução. *Compromisso:* cria dependência da rede local para regras complexas, mitigada pela contingência na borda. | P1, P2, P3 |
| **Observabilidade via painéis e alertas no `Grafana`** | Consulta direta via SQL ao banco; ou interface web customizada desenvolvida do zero | Elimina custo de desenvolvimento de *front-end*, entrega visualização em tempo real/histórica e oferece controle nativo de usuários e permissões. *Compromisso:* limita a customização de comandos manuais diretamente na tela sem plugins adicionais. | P1, P2, P7, P8 |
| **Implantação em contêineres Docker em rede local isolada** | Instalação nativa no sistema operacional; ou hospedagem 100% dependente de nuvem pública paga | Garante reprodutibilidade, isolamento de rede para segurança interna e custo zero de tráfego em nuvem. *Compromisso:* exige manutenção local do servidor e dificulta alertas externos sem um gateway dedicado. | P4, P6, P7, P8 |

## 10. Questões em aberto

* **Evolução da simulação para ambiente físico:** Quais adaptações de hardware (isolamento galvânico, drivers de relé/contatora para a bomba `WaterPump` e o aerador `Aerator`) e calibração de sensores submersos serão necessárias ao migrar dos nós simulados para um tanque real?
* **Retenção e expurgo de dados históricos:** Qual política de retenção ou agregação deve ser aplicada no `MySQL` (via `Cygnus`) para evitar o crescimento ilimitado do banco à medida que novos tanques forem adicionados?
* **Acesso externo e envio de alertas:** Como notificar o piscicultor fora da propriedade em situações críticas (ex.: falha de comunicação do `WaterStation` ou queda brusca de oxigênio) sem expor diretamente o servidor local (gateway Docker) à internet pública?
* **Autonomia energética na borda:** Em caso de queda de energia elétrica na propriedade, qual o dimensionamento mínimo de bateria ou nobreak necessário para manter o `Motor Commander` e o `Aerator` operando em modo de contingência?
