# Achados nos dados

Registro do que foi encontrado nas fontes durante a coleta. Cada achado diz o
que foi observado, onde, e o que precisa ser feito com ele.

## 1. PPM: municípios ausentes na tabela 3939 (efetivo bovino)

- **Observado:** a tabela 3939 retorna 5.568 municípios por ano; as tabelas 94 e 74 retornam 5.570.
- **Ausentes na 3939:** Arraial do Cabo - RJ (3300258) e Águas de São Pedro - SP (3500600).
- **Na tabela 94:** esses dois aparecem com valor "..." (não disponível).
- **Conclusão:** as tabelas representam a falta de dado de formas diferentes
  (linha com "..." ou linha omitida).
- **Ação:** padronizar na limpeza (semana 2).

## 2. PPM: códigos especiais no lugar de números

- **Observado:** a coluna "Valor" traz, além de números, os códigos do IBGE
  "-" (zero), ".." (não se aplica), "..." (não disponível) e "X" (sigilo).
- **Ação:** na limpeza, converter "-" para 0 e os demais para ausente,
  guardando o código original para a proveniência (semana 2).

## 3. Localidades: mesmo nome para níveis diferentes do território

- **Observado:** "Juiz de Fora" é o nome do município (3136702), da região
  imediata (310027) e da região intermediária (3106).
- **Conclusão:** o nome sozinho é ambíguo; só o código do IBGE identifica de forma única.
- **Ação:** no grafo, identificar cada nó pelo código (semana 2). Na ligação de
  entidades, tratar nomes que batem com mais de um nível (semana 4).

## 4. Localidades × PPM: município do cadastro territorial ausente na PPM

- **Observado:** a API de Localidades retorna 5.571 municípios; a PPM 2025 tem 5.570.
- **Ausente na PPM:** São Caetano do Sul - SP (3548807).
- **Verificado:** ausente da tabela 94 em todos os anos de 2010 a 2025.
- **Hipótese:** São Caetano do Sul é um município antigo e totalmente urbano,
  sem área rural; a PPM provavelmente não o inclui por não haver atividade
  agropecuária. Falta confirmar a regra na documentação da PPM.
- **Conclusão:** um município pode existir no território e não existir na
  pesquisa. Isso é diferente de aparecer com "..." (achado 1).
- **Ação:** o município entra no grafo, mas sem observações de pecuária.
  Na consulta, responder "a PPM não tem dados para este município", e não
  "zero vacas" (semanas 3 e 5).

## 5. SEEG: pasta "NA" (Não Alocado)

- **Observado:** além das 27 UFs, a base "CSV por cidades" tem uma pasta "NA".
- **Confirmado na documentação do SEEG** ("Seeg 13 Municípios - leia antes"):
  "NA" significa "Não Alocado", emissões que não são atribuídas a um estado,
  município ou bioma.
- **Ação:** não usada no projeto, que trabalha com municípios. Mencionar ao
  explicar por que a soma dos municípios não fecha com o total nacional.

## 6. SEEG: estrutura e regras da base municipal

- **Fonte:** documento "Seeg 13 Municípios - leia antes" (versão 13, dez/2025).
- **Organização:** uma pasta por UF, com cinco arquivos: `gases.csv` (cada gás
  na sua unidade) e `ar2`, `ar4`, `ar5`, `ar6` (CO2e em GWP e GTP, pelos
  relatórios 2, 4, 5 e 6 do IPCC). O projeto usa o `gases.csv`.
- **Formato:** CSV em UTF-8, separado por vírgula, decimal com ponto; uma coluna
  por ano (1970 a 2024).
- **Município × bioma:** os dados são agregados por município e bioma; um
  município em dois biomas pode ter mais de uma linha. Somar os biomas para
  obter o total do município.
- **Sinal:** remoções têm sinal negativo (campo "Emissões/Remoções/Bunker").
- **NCI:** emissões e remoções "Não Contabilizadas no Inventário" vêm separadas.
  Decidir se entram (proposta: não, para manter comparabilidade com o inventário).
- **Série histórica:** nacional de 1970 a 2024 para a agropecuária, mas a
  alocação em municípios nem sempre cobre toda a série. Anos sem dado
  municipal devem gerar abstenção, não zero.
- **Citação exigida:** "Fonte: Sistema de Estimativa de Emissões e Remoções de
  Gases de Efeito Estufa (SEEG) - Observatório do Clima (OC), 2024/v13".

## 7. SEEG: municípios identificados por nome, sem código IBGE

- **Observado:** a coluna "Cidade" traz o nome com a UF, como
  "Brasília de Minas (MG)", e nenhum código IBGE.
- **Conclusão:** para ligar o SEEG à PPM e à malha territorial, é preciso
  casar nomes com códigos, tratando acentos, grafias e homônimos entre UFs.
- **Ação:** casamento nome → código na limpeza (semana 2), registrando os
  casos que não casarem.

## 8. SEEG: zeros antes da criação do município

- **Observado:** Catuti (MG) e Cônego Marinho (MG) têm 0,0 nos primeiros anos
  da série e valores depois.
- **Hipótese:** os dois municípios foram criados nos anos 1990; o zero antes
  disso indicaria "o município não existia", e não "emissão zero".
- **Ação:** como o projeto usa 2010 a 2024, o efeito é pequeno, mas o caso
  mostra que zero e ausência podem se confundir. Confirmar com a data de
  criação dos municípios se for usar séries antigas.

## 9. SEEG: fermentação entérica separada por animal (resposta da semana 1)

- **Observado:** na fermentação entérica (CH4), a coluna "Produto ou sistema"
  separa 9 tipos: asinino, bubalino, caprino, equino, gado de corte,
  gado de leite, muar, ovino e suínos.
- **Cada tipo tem 6.517 linhas**, uma por combinação de município e bioma
  (5.570 municípios; os que ficam em mais de um bioma têm mais de uma linha).
- **A pasta NA não tem fermentação entérica:** toda a emissão está alocada
  em municípios.
- **Conclusão:** a emissão do gado de leite existe por município, então a
  emissão por litro de leite é calculável direto (SEEG "Gado de leite" ÷
  PPM tabela 74), sem rateio.
- **Ação:** usar "Gado de leite" como indicador próprio no grafo (semana 2);
  somar os biomas para o total do município.
- **Relatório completo:** `docs/relatorio_seeg_fermentacao_enterica.txt`.

## Achados da semana 4: grafo enriquecido (25/11/2026)

10. **Valores impossíveis na PPM.** Produtividades de até 33.333 L/vaca/ano (Jumirim, 2025), acima da maior média nacional do mundo (Israel, 12.634 kg/vaca em 2023). Mantidos como publicados, marcados como atípicos (35 de produtividade, 58 de emissão por litro).
11. **SEEG × PPM.** Em 321 casos o SEEG estima emissão do gado de leite onde a PPM registra leite zero; em municípios de leite tecnificado a emissão por litro fica baixa demais (Castro 3,5 g/L, Carambeí 2,5 g/L, contra cerca de 27 g/L em Juiz de Fora). O rebanho leiteiro é definido de forma diferente nas duas fontes.
12. **Série revisada.** A soma dos municípios bate com o total Brasil do SIDRA (2023: 35,25 bi L), que difere do comunicado da PPM 2023 (35,4 bi L) por revisão posterior. O gabarito usa a série atual.
13. **A produção de leite está se concentrando.** Os hotspots caíram de 713 municípios (2010) para 585 (2025) com a mesma fatia do leite (~47%); bacias pequenas da Zona da Mata (Leopoldina, Valença) existiam em 2010 e desaparecem depois.
14. **Bacias leiteiras.** O Louvain sobre a rede inteira gerou macrorregiões, não bacias, e foi descartado. O método adotado (hotspots Gi* + Louvain na rede de hotspots + PageRank) encontra 25 a 28 bacias por ano; os 50 maiores produtores de 2025 estão todas dentro delas, e o hub é o mesmo com peso por leite ou por vacas em 23 de 25 bacias.
15. **Nome errado na API do IBGE.** A região intermediária de Juiz de Fora vem como "Juíz de Fora"; reforça a identificação por código.