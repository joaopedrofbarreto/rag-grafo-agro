# Relatório de cobertura do grafo

Gerado em 25/11/2026 por `src/grafo/verificar.py`, consultando o Neo4j.

## Tamanho do grafo

| rótulo | nós |
|---|---|
| UF | 27 |
| RegiaoIntermediaria | 133 |
| RegiaoImediata | 510 |
| Municipio | 5571 |
| Ano | 16 |
| Indicador | 11 |
| Formula | 2 |
| Fonte | 9 |
| Arquivo | 105 |
| Observacao | 863505 |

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

## Testes de completude

Cada teste procura um tipo de problema; zero significa que o grafo passou.

| teste | problemas | resultado |
|---|---|---|
| Observação sem exatamente 1 município, 1 ano e 1 indicador | 0 | passou |
| Status ok sem valor, ou valor sem status ok | 0 | passou |
| Observação com valor sem origem (arquivo ou cálculo) | 0 | passou |
| Indicador × ano sem todos os municípios | 0 | passou |
| Município que não chega a uma UF pela hierarquia | 0 | passou |
| Arquivo sem fonte | 0 | passou |
| Indicador medido sem fonte | 0 | passou |

## Cobertura por indicador

Toda combinação município × ano × indicador tem uma observação. Quando falta o dado, a observação existe sem valor e o `status` diz por quê.

| indicador | unidade | de | ate | total | ausente | entrada_indisponivel | municipio_nao_existia | nao_disponivel | nao_publicado | nao_se_aplica | ok | % ok |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| area | km² | 2010 | 2010 | 5571 | 0 | 0 | 6 | 0 | 0 | 0 | 5565 | 99.89 |
| efetivo_bovino | cabeças | 2010 | 2025 | 89136 | 48 | 0 | 30 | 516 | 0 | 0 | 88542 | 99.33 |
| emissao_enterica_leite | t CH4 | 2010 | 2025 | 89136 | 0 | 0 | 30 | 0 | 5571 | 0 | 83535 | 93.72 |
| emissao_por_litro | g CH4 por litro | 2010 | 2025 | 89136 | 0 | 6211 | 30 | 0 | 0 | 335 | 82560 | 92.62 |
| pib | mil reais | 2010 | 2023 | 77994 | 0 | 0 | 29 | 0 | 0 | 0 | 77965 | 99.96 |
| populacao | pessoas | 2010 | 2025 | 89136 | 0 | 0 | 30 | 0 | 5570 | 0 | 83536 | 93.72 |
| producao_leite | mil litros | 2010 | 2025 | 89136 | 16 | 0 | 30 | 663 | 0 | 0 | 88427 | 99.2 |
| produtividade_leite | litros por vaca por ano | 2010 | 2025 | 89136 | 0 | 1049 | 30 | 0 | 0 | 0 | 88057 | 98.79 |
| vab_agropecuaria | mil reais | 2010 | 2023 | 77994 | 0 | 0 | 29 | 11140 | 0 | 0 | 66825 | 85.68 |
| vab_total | mil reais | 2010 | 2023 | 77994 | 0 | 0 | 29 | 11140 | 0 | 0 | 66825 | 85.68 |
| vacas_ordenhadas | cabeças | 2010 | 2025 | 89136 | 16 | 0 | 30 | 1033 | 0 | 0 | 88057 | 98.79 |

## Exemplos: o que o grafo responde

| pergunta | valor | status | motivo | original | fonte |
|---|---|---|---|---|---|
| Juiz de Fora, produção de leite, 2023 | 21645.0 | ok | nan | 21645 | ibge_ppm_74 |
| São Caetano do Sul, vacas ordenhadas, 2023 | nan | ausente | ausente_da_tabela | nan | ibge_ppm_94 |
| Juiz de Fora, população, 2023 | nan | nao_publicado | nan | nan | nan |
| Juiz de Fora, VAB da agropecuária, 2023 | nan | nao_disponivel | nan | ... | ibge_pib_5938 |
| Boa Esperança do Norte, produção de leite, 2015 | nan | municipio_nao_existia | nan | ... | ibge_ppm_74 |

## Limitações conhecidas

- Boa Esperança do Norte (MT), instalado em 2025, não está na malha municipal da API do IBGE: fica sem vizinhos na semana 4.
- VAB total e da agropecuária de 2022 e 2023: 'não disponível' na tabela 5938 do SIDRA.
- População de 2023: o IBGE não publicou estimativa (status 'nao_publicado'); não foi interpolada.
- SEEG 13 vai até 2024: emissão de 2025 com status 'nao_publicado'.
- Área territorial: só existe a referência de 2010 (tabela 1301).
