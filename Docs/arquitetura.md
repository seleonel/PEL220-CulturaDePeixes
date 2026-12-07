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
| Confiança (*trustworthiness*) | P6, P7 | modelo de ameaças STRIDE (Aula 10); disponibilidade da cadeia (Aula 6) |

## 4. Vista de uso

| Caso de uso | Ator | Frequência | Prazo aceitável |
|---|---|---|---|
Acompanhar as condições da água no painel |	Piscicultor	| Algumas vezes ao dia	| Segundos
Receber alertas de oxigênio baixo, pH inadequado ou temperatura fora dos limites |	Piscicultor |	Quando acontece	| Segundos 
Consultar o histórico das condições da água	| Piscicultor, técnico em aquicultura |	Diária ou semanal |	Segundos
Verificar o estado dos equipamentos (bombas, aerador e alimentador)	| Piscicultor |	Algumas vezes ao dia |	Segundos
Receber alerta de baixo nível de ração no alimentador |	Piscicultor	| Quando acontece |	Minutos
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
        ws["Leitura de parâmetros da água (WaterStation):<br/>temperatura, pH, salinidade, oxigênio e nível"]
        mc["Atuação e contingência local (Motor Commander):<br/>bomba de água, aerador e alimentador"]
        agente["Conversão MQTT ↔ NGSI (IoT Agent JSON)"]
    end

    subgraph OMD["Operação e Gestão (OMD)"]
        prov["Provisionamento de entidades<br/>"]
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



## 8. Correspondências entre as vistas

## 9. Decisões e justificativas

## 10. Questões em aberto