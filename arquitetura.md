# Descrição de arquitetura do tanque de piscicultura — segundo a ISO/IEC/IEEE 42010


## 1. Entidade de interesse

O sistema de monitoramento, automação e observabilidade de um tanque de piscicultura destinado ao cultivo de Tilápia-do-Nilo.

O sistema compreende:
* Sensores de temperatura, pH, salinidade, oxigênio dissolvido e nível da água;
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
        tanque["Tanque de piscicultura (WaterTank):<br/>água e Tilápias-do-Nilo"]
    end

    subgraph SCD["Sensoriamento e Controle (SCD)"]
        ws["Leitura de parâmetros da água (WaterStation):<br/>temperatura, pH, salinidade e oxigênio"]
        mc["Atuação e contingência local (Motor Commander):<br/>bomba de água, aerador e alimentador"]
        agente["Conversão MQTT ↔ NGSI (IoT Agent JSON)"]
    end

    subgraph OMD["Operação e Gestão (OMD)"]
        prov["Provisionamento de entidades"]
    end

    subgraph ASD["Aplicação e Serviço (ASD)"]
        orion["Gerenciamento de contexto atual<br/>(Orion Context Broker e MongoDB)"]
        historico["Persistência histórica<br/>(Cygnus e MySQL)"]
        controlador["Automação e regras de adaptação<br/>(Controlador)"]
        painel["Observabilidade e painéis<br/>(Grafana)"]
    end

    subgraph RAID["Acesso e Intercâmbio de Recursos (RAID)"]
        api["API NGSI-v2 para escalabilidade<br/>e sistemas externos"]
    end

    subgraph UD["Usuário (UD)"]
        piscicultor["Piscicultor / Pesquisador"]
    end

    %% Interação física com o tanque (PED <-> SCD)
    tanque <-->|coleta físico-química| ws
    tanque <-->|renovação, aeração e arraçoamento| mc
    ws <-->|contingência local| mc

    %% Comunicação na borda e ingestão (SCD <-> ASD)
    ws -->|MQTT| agente
    agente -->|comando e resultado| mc
    agente <-->|NGSI-v2| orion

    %% Processamento, histórico e visualização (ASD)
    orion -->|subscrição| historico
    orion <-->|subscrição e comando| controlador
    historico -->|consulta SQL| painel

    %% Gestão, acesso e usuário
    prov -.-> agente
    orion --- api
    painel -->|monitoramento| piscicultor
```

## 6. Vista de implantação
<!--
Descreve onde e como os componentes de software são instalados e distribuídos na infraestrutura física e computacional.
-->
![Arquitetura proposta do sistema](figuras/ArquiteturaTanquePiscicultura.svg)

## 7. Vista de confiança

* **Segurança física (*safety*):** A regra local de contingência entre os nós ESP32 (`WaterStation` e `Motor Commander`) não depende da rede Docker para atuar em emergências de oxigênio dissolvido ou temperatura; valores ou comandos fora dos limites seguros são recusados na borda e no controlador; caso o `Controlador` pare ou perca comunicação, os atuadores (`Aerator`, `WaterPump` e `Feeder`) retornam ao modo automático local para evitar estresse ou mortalidade das tilápias.
* **Segurança da informação:** Na etapa atual de simulação acadêmica, o broker MQTT e a API do `Orion` operam em rede Docker isolada para facilitar os testes e a integração; em ambiente de produção, o sistema adota autenticação por dispositivo no `Mosquitto`, listas de controle de acesso (ACL) para tópicos de comando, restrição de acesso ao `Orion Context Broker` e criptografia TLS.
* **Confiabilidade:** A disponibilidade da cadeia ponta a ponta (`WaterStation` -> `MQTT/IoT Agent` -> `Orion/MongoDB` -> `Cygnus/MySQL` -> `Grafana`) é menor que a de cada componente isolado, sendo os nós de borda no tanque (sensores e ESP32) os elos mais críticos; o desacoplamento via MQTT e a persistência dupla garantem que falhas no painel ou no histórico não interrompam a malha de controle.
* **Privacidade:** Sem coleta de dados pessoais nesta versão, pois o monitoramento se restringe a variáveis físico-químicas da água e ao estado dos atuadores; a inclusão futura de câmeras para monitoramento visual do cardume ou rastreamento de operadores alteraria esse escopo e exigiria controles de anonimização e acesso.


## 8. Correspondências entre as vistas

Regra: cada componente funcional roda em exatamente um nó de implantação, e cada fluxo da vista funcional atravessa pelo menos um enlace da vista de implantação.

| Componente (vista funcional) | Domínio | Onde roda (vista de implantação) |
| :--- | :--- | :--- |
| Leitura de parâmetros da água (`WaterStation`): temperatura, pH, salinidade, oxigênio e nível | SCD | ESP32 (`C:WaterStation WS001` no Tanque T001) |
| Atuação e contingência local (`Motor Commander`): bomba de água, aerador e alimentador | SCD | ESP32 (`C:Motor Commander` no Tanque T001) |
| Conversão MQTT ↔ NGSI (`IoT Agent JSON`) | SCD | Rede Docker, contêiner `C:MQTT+iot_agent` |
| Gerenciamento de contexto atual (`Orion Context Broker` e `MongoDB`) e API NGSI-v2 | ASD, RAID | Rede Docker, contêineres `C:Orion Context Broker` e `C:MongoDB` |
| Persistência histórica (`Cygnus` e `MySQL`) | ASD | Rede Docker, contêineres `C:Fiware Cygnus` e `C:MySQL` |
| Automação e regras de adaptação (`Controlador`) | ASD | Rede Docker, contêiner `C:Controlador` |
| Observabilidade e painéis (`Grafana`) | ASD | Rede Docker, contêiner `C:Grafana` |
| Provisionamento de entidades | OMD | Rede Docker, execução única na inicialização do ambiente |

## 9. Decisões e justificativas

| Decisão | Alternativas descartadas | Porquê | Preocupações |
| :--- | :--- | :--- | :--- |
| **Separação na borda em dois nós ESP32 (`WaterStation` e `Motor Commander`) com comunicação direta de contingência** | Nó único concentrando sensores e atuadores; ou atuação exclusivamente dependente da nuvem/servidor | Isola a coleta físico-química do acionamento de potência dos motores e garante que, se a rede local ou o servidor cair, a regra local de emergência acione o aerador ou a bomba de água sem perda do lote de tilápias. | P4, P6, P8 |
| **Uso de MQTT (Mosquitto) + IoT Agent JSON para ingestão e comandos** | Requisições HTTP diretas dos ESP32 para o Orion; ou protocolos proprietários fechados | O MQTT é leve, consome pouca energia e banda nos microcontroladores ESP32, desacopla a frequência de leitura dos sensores do processamento central e permite substituir dispositivos sem parar a plataforma. | P4, P5, P6, P8 |
| **Orion Context Broker + MongoDB para gerenciamento do estado atual** | Banco relacional único para estado atual e histórico; ou polling direto entre controlador e sensores | Centraliza o estado em tempo real de todas as entidades (`WaterTank`, `WaterStation`, `Aerator`, `WaterPump`, `Feeder`) com suporte nativo a subscrições e notificações instantâneas quando um parâmetro sai da faixa ideal da Tilápia-do-Nilo. | P1, P2, P3, P5 |
| **Persistência histórica assíncrona com FIWARE Cygnus + MySQL** | Manter apenas o último valor no MongoDB; ou gravação síncrona bloqueante na malha de controle | Permite armazenar séries temporais completas de temperatura, pH, salinidade, oxigênio e nível para auditoria técnica e análise da curva de cultivo sem atrasar o tempo de resposta dos atuadores. | P1, P3 |
| **Controlador dedicado para regras de adaptação automática** | Regras fixas apenas no firmware do ESP32; ou intervenção 100% manual do piscicultor | Permite ajustar centralizadamente os limiares da espécie e coordenar ações compostas (ex.: renovar água com `WaterPump`, oxigenar com `Aerator` e acionar `Feeder`) com retorno de execução (`Command result`). | P1, P2, P3 |
| **Observabilidade via painéis e alertas no Grafana** | Consulta direta via linha de comando/SQL ao banco; ou interface web customizada desenvolvida do zero | Reduz o custo e o tempo de desenvolvimento, entrega visualização intuitiva em tempo real e histórica para o piscicultor e oferece controle nativo de autenticação e perfis de visualização. | P1, P2, P7, P8 |
| **Implantação em contêineres Docker/Podman em rede local isolada** | Instalação nativa diretamente no sistema operacional; ou hospedagem 100% dependente de nuvem paga | Garante portabilidade, isolamento de rede para segurança dos serviços internos (Orion, MongoDB, MySQL), reinicialização independente de falhas e eliminação de custos recorrentes de nuvem e tráfego externo. | P4, P6, P7, P8 |

## 10. Questões em aberto

* **Evolução da simulação para ambiente físico:** Quais adaptações de hardware (isolamento galvânico, drivers de relé/contatora para a bomba `WaterPump` e o aerador `Aerator`) e calibração de sensores submersos serão necessárias ao migrar dos nós simulados para um tanque real?
* **Retenção e expurgo de dados históricos:** Qual política de retenção ou agregação deve ser aplicada no `MySQL` (via `Cygnus`) para evitar o crescimento ilimitado do banco à medida que novos tanques forem adicionados?
* **Acesso externo e envio de alertas:** Como notificar o piscicultor fora da propriedade em situações críticas (ex.: falha de comunicação do `WaterStation` ou queda brusca de oxigênio) sem expor diretamente o servidor local (gateway Docker) à internet pública?
* **Autonomia energética na borda:** Em caso de queda de energia elétrica na propriedade, qual o dimensionamento mínimo de bateria ou nobreak necessário para manter o `Motor Commander` e o `Aerator` operando em modo de contingência?
