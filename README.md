# RAG em grafo para estatísticas agropecuárias públicas

Sistema de perguntas e respostas sobre a pecuária leiteira brasileira em que o LLM
só responde com dados recuperados de um grafo construído a partir de fontes
oficiais (IBGE e SEEG).

## Status

- [ ] Semana 1: ambiente e ingestão dos dados brutos

## Como rodar

1. Copie `.env.example` para `.env` e defina a senha do Neo4j.
2. Suba o banco: `docker compose up -d`
3. Acesse o Neo4j Browser em http://localhost:7474