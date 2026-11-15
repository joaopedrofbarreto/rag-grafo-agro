# Esquema do grafo

Grafo de propriedades no Neo4j, modelado segundo o padrão RDF Data Cube (W3C, 2014):
cada valor estatístico é um nó `Observacao` ligado às suas dimensões (território e
ano), à sua medida (indicador) e à sua origem (arquivo e fonte).

Versão 2 (15/11/2026): toda combinação município × ano × indicador tem uma observação,
inclusive quando falta o dado; entram população, área, PIB e VAB.

## Diagrama

```mermaid
graph LR
    Obs[Observacao] -->|NO_TERRITORIO| Mun[Municipio]
    Obs -->|NO_ANO| Ano[Ano]
    Obs -->|DO_INDICADOR| Ind[Indicador]
    Obs -->|VEM_DE| Arq[Arquivo]
    Arq -->|DA_FONTE| Fon[Fonte]
    Ind -->|PUBLICADO_POR| Fon
    Mun -->|PERTENCE_A| RIm[RegiaoImediata]
    RIm -->|PERTENCE_A| RInt[RegiaoIntermediaria]
    RInt -->|PERTENCE_A| UF[UF]
    Der[Indicador derivado] -->|CALCULADO_POR| For[Formula]
    For -->|USA| Ind
```

## Nós

| Rótulo | Chave única | Propriedades | Origem |
| --- | --- | --- | --- |
| `UF` | `codigo` | `codigo`, `sigla`, `nome` | API de Localidades |
| `RegiaoIntermediaria` | `codigo` | `codigo`, `nome` | API de Localidades |
| `RegiaoImediata` | `codigo` | `codigo`, `nome` | API de Localidades |
| `Municipio` | `codigo` | `codigo`, `nome`, `nome_normalizado`, `uf_sigla` | API de Localidades |
| `Ano` | `valor` | `valor` | Gerado (2010 a 2025) |
| `Indicador` | `codigo` | `codigo`, `nome`, `unidade`, `definicao`, `tipo` (`medido` ou `derivado`) | Definido no projeto |
| `Formula` | `codigo` | `codigo`, `expressao`, `descricao` | Definido no projeto |
| `Fonte` | `codigo` | `codigo`, `instituicao`, `descricao`, `url` | Definido no projeto |
| `Arquivo` | `caminho` | `caminho`, `sha256`, `coletado_em`, `linhas` | `data/raw/manifesto.json` |
| `Observacao` | `id` | `id`, `valor`, `status`, `motivo`, `codigo_original` | Camada silver |

O `id` da observação junta indicador, território e ano, como
`producao_leite|3136702|2024`, o que impede duas observações para o mesmo fato.

## Arestas

| Aresta | De → Para | Significado |
| --- | --- | --- |
| `PERTENCE_A` | `Municipio` → `RegiaoImediata` → `RegiaoIntermediaria` → `UF` | Hierarquia territorial do IBGE |
| `NO_TERRITORIO` | `Observacao` → `Municipio` | Dimensão: onde |
| `NO_ANO` | `Observacao` → `Ano` | Dimensão: quando |
| `DO_INDICADOR` | `Observacao` → `Indicador` | Medida: o que |
| `VEM_DE` | `Observacao` → `Arquivo` | Proveniência: de qual arquivo baixado (também quando o município está ausente dele) |
| `DA_FONTE` | `Arquivo` → `Fonte` | Proveniência: de qual instituição e tabela |
| `PUBLICADO_POR` | `Indicador` → `Fonte` | Quem publica o indicador |
| `CALCULADO_POR` | `Indicador` (derivado) → `Formula` | Como o derivado é calculado |
| `USA` | `Formula` → `Indicador` | Indicadores usados; propriedade `papel` (`numerador` ou `denominador`) |

## Indicadores

| Código | Nome | Unidade | Tipo | Fonte | Anos |
| --- | --- | --- | --- | --- | --- |
| `vacas_ordenhadas` | Vacas ordenhadas | cabeças | medido | IBGE PPM, tabela 94 | 2010–2025 |
| `producao_leite` | Produção de leite | mil litros | medido | IBGE PPM, tabela 74 (categoria 2682) | 2010–2025 |
| `efetivo_bovino` | Efetivo de bovinos | cabeças | medido | IBGE PPM, tabela 3939 (categoria 2670) | 2010–2025 |
| `emissao_enterica_leite` | Emissão de CH4 por fermentação entérica do gado de leite | t CH4 | medido | SEEG 13 | 2010–2024 |
| `populacao` | População residente | pessoas | medido | IBGE: Censo 2010 (1378), estimativas (6579), Censo 2022 (4709) | 2010–2025 (sem 2023) |
| `area` | Área territorial | km² | medido | IBGE, tabela 1301 | 2010 |
| `pib` | PIB a preços correntes | mil reais | medido | IBGE PIB dos Municípios, tabela 5938 | 2010–2023 |
| `vab_total` | Valor adicionado bruto total | mil reais | medido | IBGE, tabela 5938 | 2010–2021 |
| `vab_agropecuaria` | Valor adicionado bruto da agropecuária | mil reais | medido | IBGE, tabela 5938 | 2010–2021 |
| `produtividade_leite` | Produtividade por vaca ordenhada | litros por vaca por ano | derivado | Fórmula | semana 4 |
| `emissao_por_litro` | Emissão entérica por litro de leite | g CH4 por litro | derivado | Fórmula | semana 4 |

## Fórmulas

| Código | Expressão | Observação |
| --- | --- | --- |
| `f_produtividade` | `producao_leite × 1000 / vacas_ordenhadas` | mil litros → litros |
| `f_emissao_por_litro` | `emissao_enterica_leite × 1000 / producao_leite` | t → g e mil litros → litros: t × 10⁶ / (mil L × 10³) |

Um indicador derivado só é calculado quando todos os indicadores da fórmula
existem com `status = "ok"` para o mesmo território e ano; caso contrário,
o sistema se abstém.

## Regras para falta de dado

Toda combinação município × ano × indicador tem uma `Observacao`. Quando não há
valor, a observação existe sem a propriedade `valor`, e o `status` diz por quê.

| Situação | `status` | `codigo_original` | Resposta do sistema |
| --- | --- | --- | --- |
| Valor numérico | `ok` | o número | O valor, com a fonte |
| IBGE `-` (zero absoluto) | `ok` (`valor = 0`) | `-` | Zero, com a fonte |
| IBGE `...` | `nao_disponivel` | `...` | Abstenção: a fonte não tem o valor |
| IBGE `..` | `nao_se_aplica` | `..` | Abstenção: não se aplica |
| IBGE `X` | `sigilo` | `X` | Abstenção: valor sob sigilo |
| Município fora da tabela da fonte | `ausente` | vazio | Abstenção: a fonte não inclui o município |
| Fonte não publicou o ano | `nao_publicado` | vazio | Abstenção: a fonte não publicou esse ano |
| Ano anterior à instalação do município | `municipio_nao_existia` | vazio ou `...` | Abstenção: o município ainda não existia |

Nos buracos da PPM, a propriedade `motivo` traz a explicação encontrada na análise
(`docs/relatorio_buracos.md`): `sem_producao_leite`, `sem_dado_no_ano`,
`ausente_da_tabela` ou `buraco_real`.

## Restrições no Neo4j

Uma restrição de unicidade por rótulo, na chave única da tabela de nós. Ela
impede duplicatas e cria o índice usado nas buscas.

## Verificação

`python -m src.grafo.verificar` roda os testes de completude e gera
`docs/relatorio_cobertura.md`.