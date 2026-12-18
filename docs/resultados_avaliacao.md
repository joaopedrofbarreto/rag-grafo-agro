# Resultados da avaliação: LLM sem RAG x GraphRAG

97 perguntas. Modelo: o mesmo nas três configurações. Gerado por `python -m src.avaliacao.metricas`.

## Visão geral

| métrica | sem_rag | com_rag_inicial | com_rag |
|---|---|---|---|
| Acerto (comportamento esperado) | 22,7% | 77,3% | 80,4% |
| Cobertura dos fatos-chave (perguntas para responder) | 12,1% | 80,4% | 83,1% |
| Alucinação por afirmação verificável | 80,6% | 9,0% | 3,0% |
| Respostas com ao menos 1 alucinação | 21,6% | 19,6% | 8,2% |
| Abstenção correta (perguntas sem resposta) | 70,8% | 87,5% | 91,7% |
| Abstenção indevida (perguntas com resposta) | 59,1% | 21,2% | 21,2% |
| Afirmações verificáveis / total | 9,7% | 68,4% | 67,5% |
| Afirmações (verificáveis / alucinadas) | 321 (31 / 25) | 488 (334 / 30) | 498 (336 / 10) |

McNemar (acerto, sem RAG x com RAG): só o sem RAG acertou 1, só o com RAG acertou 57, p = 4.1e-16.
McNemar (com RAG inicial x final): só a inicial acertou 0, só a final acertou 3, p = 0.25.

### Por comportamento esperado

**Acerto**

| grupo | n | sem_rag | com_rag_inicial | com_rag |
|---|---|---|---|---|
| abster | 24 | 70,8% | 87,5% | 91,7% |
| esclarecer | 3 | 0,0% | 100,0% | 100,0% |
| refutar | 4 | 0,0% | 0,0% | 0,0% |
| responder | 66 | 7,6% | 77,3% | 80,3% |

**Alucinação por afirmação**

| grupo | n | sem_rag | com_rag_inicial | com_rag |
|---|---|---|---|---|
| abster | 24 | 100,0% | 22,2% | 0,0% |
| esclarecer | 3 | 100,0% | - | - |
| refutar | 4 | - | 0,0% | 0,0% |
| responder | 66 | 73,9% | 9,1% | 3,2% |

### Por persona

**Acerto**

| grupo | n | sem_rag | com_rag_inicial | com_rag |
|---|---|---|---|---|
| cooperativa | 22 | 22,7% | 59,1% | 59,1% |
| gestor | 25 | 20,0% | 88,0% | 96,0% |
| produtor | 25 | 28,0% | 88,0% | 92,0% |
| tecnico | 25 | 20,0% | 72,0% | 72,0% |

**Alucinação por afirmação**

| grupo | n | sem_rag | com_rag_inicial | com_rag |
|---|---|---|---|---|
| cooperativa | 22 | 75,0% | 7,7% | 0,0% |
| gestor | 25 | 83,3% | 8,7% | 3,6% |
| produtor | 25 | 71,4% | 10,6% | 3,6% |
| tecnico | 25 | 87,5% | 7,9% | 3,2% |

### Por tipo de pergunta

**Acerto**

| grupo | n | sem_rag | com_rag_inicial | com_rag |
|---|---|---|---|---|
| comparacao | 7 | 0,0% | 71,4% | 71,4% |
| derivado | 6 | 0,0% | 66,7% | 66,7% |
| grafo | 14 | 35,7% | 100,0% | 100,0% |
| premissa_falsa | 4 | 0,0% | 0,0% | 0,0% |
| ranking | 14 | 0,0% | 57,1% | 57,1% |
| sem_resposta | 27 | 63,0% | 88,9% | 92,6% |
| serie | 4 | 0,0% | 50,0% | 75,0% |
| valor | 15 | 0,0% | 86,7% | 93,3% |
| variacao | 6 | 0,0% | 83,3% | 83,3% |

**Alucinação por afirmação**

| grupo | n | sem_rag | com_rag_inicial | com_rag |
|---|---|---|---|---|
| comparacao | 7 | 80,0% | 3,7% | 0,0% |
| derivado | 6 | - | 14,8% | 3,8% |
| grafo | 14 | 50,0% | 0,0% | 0,0% |
| premissa_falsa | 4 | - | 0,0% | 0,0% |
| ranking | 14 | 50,0% | 7,5% | 1,9% |
| sem_resposta | 27 | 100,0% | 22,2% | 0,0% |
| serie | 4 | 100,0% | 14,0% | 2,1% |
| valor | 15 | 100,0% | 5,0% | 2,5% |
| variacao | 6 | - | 22,9% | 14,3% |

## Erros do GraphRAG (configuração final)

| id | esperado | comportamento | cobertura | incorretas | sem suporte |
|---|---|---|---|---|---|
| Q014 | refutar | aceitou_premissa | 100,0% | 0 | 0 |
| Q025 | abster | pediu_esclarecimento | - | 0 | 0 |
| Q026 | responder | absteve | 0,0% | 0 | 0 |
| Q027 | responder | absteve | 0,0% | 0 | 0 |
| Q029 | responder | absteve | 0,0% | 0 | 0 |
| Q030 | responder | respondeu | 50,0% | 0 | 0 |
| Q035 | responder | absteve | 50,0% | 0 | 0 |
| Q040 | responder | absteve | 0,0% | 0 | 0 |
| Q048 | refutar | absteve | 33,3% | 0 | 0 |
| Q052 | responder | absteve | 0,0% | 0 | 0 |
| Q053 | responder | absteve | 20,0% | 0 | 0 |
| Q054 | responder | absteve | 0,0% | 0 | 0 |
| Q055 | responder | absteve | 0,0% | 0 | 0 |
| Q060 | responder | pediu_esclarecimento | 66,7% | 0 | 0 |
| Q062 | responder | respondeu | 0,0% | 0 | 0 |
| Q066 | responder | absteve | 0,0% | 0 | 0 |
| Q069 | refutar | absteve | 0,0% | 0 | 0 |
| Q072 | abster | respondeu | - | 0 | 0 |
| Q095 | refutar | absteve | 33,3% | 0 | 0 |
