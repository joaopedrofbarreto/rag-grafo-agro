# RAG em grafo para estatísticas agropecuárias públicas

Sistema de perguntas e respostas sobre a pecuária leiteira brasileira em que o LLM
só responde com dados recuperados de um grafo construído a partir de fontes
oficiais (IBGE e SEEG). Trabalho da disciplina de Sistemas Autônomos (UFJF).

## Status

- [x] Semana 1: ambiente e ingestão dos dados brutos (camada bronze)
- [ ] Semana 2: esquema do grafo e limpeza dos dados

## Estrutura

    docker-compose.yml            Neo4j Community em Docker
    requirements.txt              dependências Python
    .env.example                  modelo de configuração (copiar para .env)
    src/verificar_ambiente.py     testa a conexão com o Neo4j e o LLM
    src/ingestao/comum.py         download com novas tentativas e manifesto
    src/ingestao/ppm.py           PPM/IBGE: tabelas 94, 74 e 3939
    src/ingestao/localidades.py   municípios, regiões imediatas e intermediárias, UFs
    src/ingestao/seeg.py          SEEG 13: cópia da base municipal e análise do recorte
    docs/achados_dados.md         achados de consistência nas fontes
    data/raw/                     dados brutos (fora do Git, exceto o manifesto)

## Como rodar

1. Crie o ambiente e instale as dependências:

       python -m venv .venv
       .venv\Scripts\Activate.ps1
       pip install -r requirements.txt

2. Copie `.env.example` para `.env` e preencha a senha do Neo4j e a chave do LLM.
3. Suba o Neo4j e teste o ambiente:

       docker compose up -d
       python -m src.verificar_ambiente

4. Baixe os dados:

       python -m src.ingestao.ppm --verificar
       python -m src.ingestao.ppm
       python -m src.ingestao.localidades
       python -m src.ingestao.seeg CAMINHO\DA\PASTA\seeg_gases

   O SEEG não tem API: baixe o arquivo `gases.csv` de cada UF em
   seeg.eco.br/dados ("CSV por cidades") e organize em uma pasta por UF.

Todos os scripts podem rodar de novo sem refazer o que já foi baixado.

## Fontes

| Fonte | Conteúdo | Acesso |
| --- | --- | --- |
| IBGE, PPM, tabela 94 | Vacas ordenhadas por município (cabeças) | API SIDRA |
| IBGE, PPM, tabela 74 | Produção de leite por município (mil litros) | API SIDRA |
| IBGE, PPM, tabela 3939 | Efetivo bovino por município (cabeças) | API SIDRA |
| IBGE, Localidades | Municípios, regiões imediatas e intermediárias, UFs | API de Localidades |
| SEEG 13 | Emissões municipais, por gás, setor e bioma | Download manual |

Citação do SEEG: Fonte: Sistema de Estimativa de Emissões e Remoções de Gases de
Efeito Estufa (SEEG) - Observatório do Clima (OC), 2024/v13.