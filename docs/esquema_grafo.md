# Esquema do grafo

Grafo de propriedades no Neo4j, modelado segundo o padrão RDF Data Cube (W3C, 2014):
cada valor estatístico é um nó `Observacao` ligado às suas dimensões (território e
ano), à sua medida (indicador) e à sua origem (arquivo e fonte).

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
| `Fonte` | `codigo` | `codigo`, `instituicao`, `descricao`, `url`, `citacao` | Definido no projeto |
| `Arquivo` | `caminho` | `caminho`, `sha256`, `coletado_em`, `linhas` | `data/raw/manifesto.json` |
| `Observacao` | `id` | `id`, `valor`, `status`, `codigo_original` | Camada silver |

O `id` da observação junta indicador, território e ano, como
`producao_leite|3136702|2024`, o que impede duas observações para o mesmo fato.

## Arestas

| Aresta | De → Para | Significado |
| --- | --- | --- |
| `PERTENCE_A` | `Municipio` → `RegiaoImediata` → `RegiaoIntermediaria` → `UF` | Hierarquia territorial do IBGE |
| `NO_TERRITORIO` | `Observacao` → `Municipio` | Dimensão: onde |
| `NO_ANO` | `Observacao` → `Ano` | Dimensão: quando |
| `DO_INDICADOR` | `Observacao` → `Indicador` | Medida: o que |
| `VEM_DE` | `Observacao` → `Arquivo` | Proveniência: de qual arquivo baixado |
| `DA_FONTE` | `Arquivo` → `Fonte` | Proveniência: de qual instituição e tabela |
| `PUBLICADO_POR` | `Indicador` → `Fonte` | Quem publica o indicador |
| `CALCULADO_POR` | `Indicador` (derivado) → `Formula` | Como o derivado é calculado |
| `USA` | `Formula` → `Indicador` | Indicadores usados; propriedade `papel` (`numerador` ou `denominador`) |

## Indicadores

| Código | Nome | Unidade | Tipo | Fonte |
| --- | --- | --- | --- | --- |
| `vacas_ordenhadas` | Vacas ordenhadas | cabeças | medido | IBGE PPM, tabela 94 |
| `producao_leite` | Produção de leite | mil litros | medido | IBGE PPM, tabela 74 (categoria 2682) |
| `efetivo_bovino` | Efetivo de bovinos | cabeças | medido | IBGE PPM, tabela 3939 (categoria 2670) |
| `emissao_enterica_leite` | Emissão de CH4 por fermentação entérica do gado de leite | t CH4 | medido | SEEG 13 |
| `produtividade_leite` | Produtividade por vaca ordenhada | litros por vaca por ano | derivado | Fórmula |
| `emissao_por_litro` | Emissão entérica por litro de leite | g CH4 por litro | derivado | Fórmula |

## Fórmulas

| Código | Expressão | Observação |
| --- | --- | --- |
| `f_produtividade` | `producao_leite × 1000 / vacas_ordenhadas` | mil litros → litros |
| `f_emissao_por_litro` | `emissao_enterica_leite × 1000 / producao_leite` | t → g e mil litros → litros: t × 10⁶ / (mil L × 10³) |

Um indicador derivado só é calculado quando todos os indicadores da fórmula
existem com `status = "ok"` para o mesmo território e ano; caso contrário,
o sistema se abstém.

## Regras para falta de dado

| Situação | No grafo | Resposta do sistema |
| --- | --- | --- |
| Valor numérico | `Observacao` com `valor` e `status = "ok"` | O valor, com a fonte |
| IBGE `-` | `Observacao` com `valor = 0` e `status = "ok"` | Zero, com a fonte |
| IBGE `...` | `Observacao` sem `valor`, `status = "nao_disponivel"` | Abstenção: a fonte não tem o valor |
| IBGE `..` | `Observacao` sem `valor`, `status = "nao_se_aplica"` | Abstenção: não se aplica |
| IBGE `X` | `Observacao` sem `valor`, `status = "sigilo"` | Abstenção: valor sob sigilo |
| Fonte não publica o município ou o ano | Nenhuma `Observacao` | Abstenção: a fonte não cobre este caso |

A propriedade `codigo_original` guarda o texto exatamente como veio da fonte.

## Restrições no Neo4j

Uma restrição de unicidade por rótulo, na chave única da tabela de nós. Ela
impede duplicatas e cria o índice usado nas buscas.