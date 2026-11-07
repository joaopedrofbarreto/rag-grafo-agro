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