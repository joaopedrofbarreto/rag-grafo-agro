# Relatório do grafo enriquecido (semana 4)

Gerado em 25/11/2026 por `src/grafo/verificar_enriquecido.py`, consultando o Neo4j. Os testes do grafo base continuam em `docs/relatorio_cobertura.md` (`src/grafo/verificar.py`).

## Tamanho do grafo

| rótulo | nós |
|---|---|
| Pais | 1 |
| UF | 27 |
| RegiaoIntermediaria | 133 |
| RegiaoImediata | 510 |
| Municipio | 5571 |
| Ano | 16 |
| Indicador | 11 |
| Formula | 2 |
| Metrica | 10 |
| Fonte | 9 |
| Arquivo | 105 |
| Observacao | 863505 |
| ObservacaoRegional | 104005 |
| BaciaLeiteira | 106 |

| aresta | n |
|---|---|
| APLICADA_A | 45 |
| CALCULADA_DE | 356544 |
| CALCULADO_POR | 2 |
| DA_FONTE | 105 |
| DO_INDICADOR | 967510 |
| FAZ_FRONTEIRA | 15998 |
| NO_ANO | 967510 |
| NO_TERRITORIO | 967510 |
| PERTENCE_A | 6241 |
| PERTENCE_A_BACIA | 2629 |
| PUBLICADO_POR | 11 |
| SEMELHANTE_A | 27320 |
| TEM_HUB | 106 |
| USA | 4 |
| VEM_DE | 674076 |

## Testes de consistência

Cada teste procura um tipo de erro; zero significa que o grafo passou.

| teste | problemas | resultado |
|---|---|---|
| Derivada com valor sem exatamente 2 entradas (CALCULADA_DE) | 0 | passou |
| Derivada cujo valor não bate com a fórmula aplicada às entradas | 0 | passou |
| Derivada com valor calculada de entrada sem valor | 0 | passou |
| Observação regional sem exatamente 1 território, 1 ano e 1 indicador | 0 | passou |
| Total regional com cobertura fora de (0, 1] | 0 | passou |
| Total da região imediata diferente da soma dos municípios | 0 | passou |
| Participações de uma região imediata que não somam 1 | 0 | passou |
| Fronteira em laço ou duplicada | 0 | passou |
| Município sem vizinho além dos esperados (ilhas e fora da malha) | 0 | passou |
| Município em mais de uma bacia no mesmo ano | 0 | passou |
| Bacia sem exatamente 1 hub, ou com hub fora da bacia | 0 | passou |
| Hub que não tem a maior centralidade da bacia | 0 | passou |
| Membro de bacia que não é hotspot no ano | 0 | passou |
| Similaridade em laço ou fora de (0, 1] | 0 | passou |
| Município com perfil sem exatamente K parecidos | 0 | passou |
| Observação atípica com posição no ranking | 0 | passou |
| Posição no ranking maior que o total | 0 | passou |
| Indicador e ano cujo 1º do Brasil não é o maior valor | 0 | passou |
| Indicador sem definição ou sem sinônimos | 0 | passou |
| Métrica sem método ou sem localização no grafo | 0 | passou |

## Propriedades

### Estabilidade dos hotspots de leite (Jaccard entre os conjuntos)

| anos | hotspots_1 | hotspots_2 | jaccard |
|---|---|---|---|
| 2010 × 2015 | 713 | 711 | 0.756 |
| 2015 × 2020 | 711 | 666 | 0.702 |
| 2020 × 2025 | 666 | 585 | 0.733 |
| 2010 × 2025 | 713 | 585 | 0.534 |

### Estabilidade das bacias e dos hubs

Jaccard do melhor par: para cada bacia do ano seguinte, a bacia mais parecida do ano anterior.

| anos | bacias | jaccard_mediano_melhor_par | hubs_ja_em_bacia_antes | hubs_que_ja_eram_hub |
|---|---|---|---|---|
| 2010 → 2015 | 28 | 0.449 | 21/28 | 15/28 |
| 2015 → 2020 | 26 | 0.616 | 21/26 | 10/26 |
| 2020 → 2025 | 25 | 0.714 | 23/25 | 17/25 |

### Os maiores produtores estão nas bacias?

50 dos 50 maiores produtores de 2025 estão em alguma bacia.

| rank | municipio | bacia |
|---|---|---|
| 1 | Castro (PR) | Bacia de Castro (PR) |
| 2 | Carambeí (PR) | Bacia de Castro (PR) |
| 3 | Patos de Minas (MG) | Bacia de Patos de Minas (MG) |
| 4 | Patrocínio (MG) | Bacia de Patos de Minas (MG) |
| 5 | Lagoa Formosa (MG) | Bacia de Patos de Minas (MG) |
| 6 | Coromandel (MG) | Bacia de Patos de Minas (MG) |
| 7 | Orizona (GO) | Bacia de Silvânia (GO) |
| 8 | Arapoti (PR) | Bacia de Castro (PR) |
| 9 | Itaíba (PE) | Bacia de Itaíba (PE) |
| 10 | Poço Redondo (SE) | Bacia de Nossa Senhora da Glória (SE) |
| 11 | Morada Nova (CE) | Bacia de Morada Nova (CE) |
| 12 | Carmo do Paranaíba (MG) | Bacia de Patos de Minas (MG) |
| 13 | Rio Paranaíba (MG) | Bacia de Patos de Minas (MG) |
| 14 | Pompéu (MG) | Bacia de Santo Antônio do Monte (MG) |
| 15 | Buíque (PE) | Bacia de Itaíba (PE) |

### Sensibilidade do hub ao peso (leite × vacas ordenhadas)

Em 23 de 25 bacias de 2025 o hub é o mesmo com peso pelo leite ou pelas vacas.

Bacias em que o hub muda:

| bacia | hub_peso_leite | hub_peso_vacas |
|---|---|---|
| Bacia de Bodocó (PE) | Bodocó | Exu |
| Bacia de Itapuranga (GO) | Itapuranga | Goiás |

### Similaridade × geografia

Dos 27320 pares parecidos, 4.2% são vizinhos e 39.7% são da mesma UF: a similaridade não é só geografia.

## Bacias leiteiras de 2025

| bacia | municipios | leite_bi_litros | pct_brasil | ufs | hub |
|---|---|---|---|---|---|
| Bacia de Patos de Minas (MG) | 40 | 2.08 | 5.7 | GO, MG | Patos de Minas (MG) |
| Bacia de Francisco Beltrão (PR) | 47 | 1.47 | 4.0 | PR, SC | Francisco Beltrão (PR) |
| Bacia de Toledo (PR) | 52 | 1.37 | 3.7 | PR | Toledo (PR) |
| Bacia de Castro (PR) | 24 | 1.28 | 3.5 | PR | Castro (PR) |
| Bacia de Itaíba (PE) | 36 | 1.09 | 3.0 | AL, PE | Itaíba (PE) |
| Bacia de Passos (MG) | 37 | 1.08 | 3.0 | MG | Passos (MG) |
| Bacia de Rio Verde (GO) | 35 | 0.97 | 2.7 | GO, MG | Rio Verde (GO) |
| Bacia de Santo Antônio do Monte (MG) | 36 | 0.97 | 2.6 | MG | Santo Antônio do Monte (MG) |
| Bacia de Silvânia (GO) | 30 | 0.87 | 2.4 | GO | Silvânia (GO) |
| Bacia de Concórdia (SC) | 35 | 0.79 | 2.2 | PR, RS, SC | Concórdia (SC) |
| Bacia de Nossa Senhora da Glória (SE) | 22 | 0.77 | 2.1 | AL, BA, SE | Nossa Senhora da Glória (SE) |
| Bacia de Itapiranga (SC) | 27 | 0.76 | 2.1 | RS, SC | Itapiranga (SC) |
| Bacia de Morada Nova (CE) | 28 | 0.74 | 2.0 | CE | Morada Nova (CE) |
| Bacia de Santo Cristo (RS) | 22 | 0.6 | 1.6 | RS | Santo Cristo (RS) |
| Bacia de São João del Rei (MG) | 24 | 0.54 | 1.5 | MG | São João del Rei (MG) |
| Bacia de Ijuí (RS) | 17 | 0.46 | 1.3 | RS | Ijuí (RS) |
| Bacia de Itapuranga (GO) | 20 | 0.43 | 1.2 | GO | Itapuranga (GO) |
| Bacia de Casca (RS) | 12 | 0.29 | 0.8 | RS | Casca (RS) |
| Bacia de Rio Fortuna (SC) | 7 | 0.23 | 0.6 | SC | Rio Fortuna (SC) |
| Bacia de Três Corações (MG) | 9 | 0.15 | 0.4 | MG | Três Corações (MG) |
| Bacia de Bodocó (PE) | 4 | 0.14 | 0.4 | CE, PE | Bodocó (PE) |
| Bacia de Carlos Chagas (MG) | 5 | 0.13 | 0.4 | BA, MG | Carlos Chagas (MG) |
| Bacia de Jaru (RO) | 3 | 0.07 | 0.2 | RO | Jaru (RO) |
| Bacia de Treze Tílias (SC) | 3 | 0.07 | 0.2 | SC | Treze Tílias (SC) |
| Bacia de Vila Lângaro (RS) | 3 | 0.04 | 0.1 | RS | Vila Lângaro (RS) |

## Fichas de exemplo (2024)

### Juiz de Fora (MG), 2024
Região imediata: Juiz de Fora; região intermediária: Juíz de Fora.

- **efetivo_bovino**: 52.363,00 cabeças; 93º de 853 na UF; percentil 82,5 no Brasil; variação anual -1.7%; tendência de 5 anos estavel
- **emissao_enterica_leite**: 624,82 t CH4; 93º de 853 na UF; percentil 91,7 no Brasil; variação anual -1.1%; tendência de 5 anos estavel
- **emissao_por_litro**: 26,76 g CH4 por litro; 477º de 853 na UF; percentil 25,2 no Brasil; variação anual -8.3%; tendência de 5 anos estavel
- **populacao**: 565.764,00 pessoas; 4º de 853 na UF; percentil 99,3 no Brasil; tendência de 5 anos estavel
- **producao_leite**: 23.347,00 mil litros; 100º de 853 na UF; percentil 94,0 no Brasil; variação anual +7.9%; tendência de 5 anos estavel
- **produtividade_leite**: 2.829,25 litros por vaca por ano; 382º de 853 na UF; percentil 78,2 no Brasil; variação anual +5.3%; tendência de 5 anos estavel
- **vacas_ordenhadas**: 8.252,00 cabeças; 80º de 853 na UF; percentil 92,8 no Brasil; variação anual +2.5%; tendência de 5 anos estavel

Bacia leiteira (2020): fora de bacia (z = 0,31).
Vizinhos (14): Belmiro Braga (MG), Ewbank da Câmara (MG), Matias Barbosa (MG), Santa Bárbara do Monte Verde (MG), Chácara (MG), Coronel Pacheco (MG), Pequeri (MG), Lima Duarte (MG), Bias Fortes (MG), Santos Dumont (MG), Piau (MG), Santana do Deserto (MG), Pedro Teixeira (MG), Bicas (MG).
Perfil parecido com: Resende (RJ, 0,78), Pouso Alegre (MG, 0,74), Muriaé (MG, 0,70), Divinópolis (MG, 0,69), Brasília (DF, 0,69).

### Castro (PR), 2024
Região imediata: Ponta Grossa; região intermediária: Ponta Grossa.

- **efetivo_bovino**: 134.820,00 cabeças; 3º de 399 na UF; percentil 93,0 no Brasil; variação anual -5.6%; tendência de 5 anos crescente
- **emissao_enterica_leite**: 1.695,49 t CH4; 3º de 399 na UF; percentil 99,0 no Brasil; variação anual -6.3%; tendência de 5 anos estavel
- **emissao_por_litro**: 3,50 g CH4 por litro; 398º de 399 na UF; percentil 1,3 no Brasil; variação anual -12.2%; tendência de 5 anos decrescente
- **populacao**: 75.291,00 pessoas; 29º de 399 na UF; percentil 91,8 no Brasil; tendência de 5 anos crescente
- **producao_leite**: 484.375,00 mil litros; 1º de 399 na UF; percentil 100,0 no Brasil; variação anual +6.7%; tendência de 5 anos crescente
- **produtividade_leite**: 10.298,62 litros por vaca por ano; 2º de 399 na UF; percentil 99,9 no Brasil; variação anual +21.3%; tendência de 5 anos crescente
- **vacas_ordenhadas**: 47.033,00 cabeças; 1º de 399 na UF; percentil 100,0 no Brasil; variação anual -12.0%; tendência de 5 anos crescente

Bacia leiteira (2020): Bacia de Castro (PR), 1º em centralidade de 23 municípios; hub: Castro (z = 14,94).
Vizinhos (9): Piraí do Sul (PR), Carambeí (PR), Tibagi (PR), Ponta Grossa (PR), Cerro Azul (PR), Doutor Ulysses (PR), Campo Largo (PR), Rio Branco do Sul (PR), Itaperuçu (PR).
Perfil parecido com: Arapoti (PR, 0,49), Carambeí (PR, 0,48), Três Corações (MG, 0,43), Palmeira (PR, 0,42), Alpinópolis (MG, 0,41).

### São Caetano do Sul (SP), 2024
Região imediata: São Paulo; região intermediária: São Paulo.

- **efetivo_bovino**: sem valor (ausente, ausente_da_tabela)
- **emissao_enterica_leite**: 0,00 t CH4; 618º de 645 na UF; percentil 0,6 no Brasil
- **emissao_por_litro**: sem valor (entrada_indisponivel, producao_leite: ausente)
- **populacao**: 172.109,00 pessoas; 47º de 645 na UF; percentil 96,8 no Brasil; tendência de 5 anos crescente
- **producao_leite**: sem valor (ausente, ausente_da_tabela)
- **produtividade_leite**: sem valor (entrada_indisponivel, producao_leite: ausente; vacas_ordenhadas: ausente)
- **vacas_ordenhadas**: sem valor (ausente, ausente_da_tabela)

Bacia leiteira (2020): fora de bacia (z indisponível).
Vizinhos (3): São Paulo (SP), Santo André (SP), São Bernardo do Campo (SP).
Perfil parecido com: sem perfil completo.

