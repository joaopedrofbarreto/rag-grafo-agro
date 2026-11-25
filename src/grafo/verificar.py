"""Semana 3, passo 6: testes de completude do grafo e relatório de cobertura.

Cada teste é uma consulta que procura um tipo de problema e deve devolver zero.
Gera docs/relatorio_cobertura.md.

Uso: python -m src.grafo.verificar
"""
import os
import sys
from datetime import date

import pandas as pd
from dotenv import load_dotenv
from neo4j import GraphDatabase

from src.ingestao.comum import RAIZ
from src.qualidade.buracos import tabela_md

RELATORIO = RAIZ / "docs" / "relatorio_cobertura.md"
ROTULOS = ["UF", "RegiaoIntermediaria", "RegiaoImediata", "Municipio", "Ano",
           "Indicador", "Formula", "Fonte", "Arquivo", "Observacao"]

TESTES = [
    ("Observação sem exatamente 1 município, 1 ano e 1 indicador", """
        MATCH (o:Observacao)
        WITH o, COUNT { (o)-[:NO_TERRITORIO]->(:Municipio) } AS t,
                COUNT { (o)-[:NO_ANO]->(:Ano) } AS a,
                COUNT { (o)-[:DO_INDICADOR]->(:Indicador) } AS i
        WHERE t <> 1 OR a <> 1 OR i <> 1
        RETURN count(o) AS n"""),
    ("Status ok sem valor, ou valor sem status ok", """
        MATCH (o:Observacao)
        WHERE (o.status = 'ok') <> (o.valor IS NOT NULL)
        RETURN count(o) AS n"""),
    # teste 3 (alterado na semana 4): a origem pode ser um arquivo (medido) ou um cálculo (derivado)
    ("Observação com valor sem origem (arquivo ou cálculo)", """
        MATCH (o:Observacao {status: 'ok'})
        WHERE NOT (o)-[:VEM_DE]->(:Arquivo) AND NOT (o)-[:CALCULADA_DE]->(:Observacao)
        RETURN count(o) AS n"""),
    ("Indicador × ano sem todos os municípios", """
        MATCH (m:Municipio) WITH count(m) AS total
        MATCH (o:Observacao)-[:DO_INDICADOR]->(i:Indicador), (o)-[:NO_ANO]->(a:Ano)
        WITH total, i.codigo AS indicador, a.valor AS ano, count(o) AS n
        WHERE n <> total
        RETURN count(*) AS n"""),
    ("Município que não chega a uma UF pela hierarquia", """
        MATCH (m:Municipio)
        WHERE NOT (m)-[:PERTENCE_A]->(:RegiaoImediata)-[:PERTENCE_A]->(:RegiaoIntermediaria)-[:PERTENCE_A]->(:UF)
        RETURN count(m) AS n"""),
    ("Arquivo sem fonte", """
        MATCH (a:Arquivo) WHERE NOT (a)-[:DA_FONTE]->(:Fonte)
        RETURN count(a) AS n"""),
    ("Indicador medido sem fonte", """
        MATCH (i:Indicador {tipo: 'medido'}) WHERE NOT (i)-[:PUBLICADO_POR]->(:Fonte)
        RETURN count(i) AS n"""),
]

COBERTURA = """
    MATCH (o:Observacao)-[:DO_INDICADOR]->(i:Indicador), (o)-[:NO_ANO]->(a:Ano)
    RETURN i.codigo AS indicador, i.unidade AS unidade,
           min(a.valor) AS de, max(a.valor) AS ate, o.status AS status, count(o) AS n
"""

# casos em que o sistema deve se abster, e o grafo diz por quê
EXEMPLOS = [
    ("Juiz de Fora, produção de leite, 2023", "producao_leite|3136702|2023"),
    ("São Caetano do Sul, vacas ordenhadas, 2023", "vacas_ordenhadas|3548807|2023"),
    ("Juiz de Fora, população, 2023", "populacao|3136702|2023"),
    ("Juiz de Fora, VAB da agropecuária, 2023", "vab_agropecuaria|3136702|2023"),
    ("Boa Esperança do Norte, produção de leite, 2015", "producao_leite|5101837|2015"),
]
CONSULTA_EXEMPLO = """
    MATCH (o:Observacao {id: $id})-[:DO_INDICADOR]->(i:Indicador)
    OPTIONAL MATCH (o)-[:VEM_DE]->(:Arquivo)-[:DA_FONTE]->(f:Fonte)
    RETURN o.valor AS valor, i.unidade AS unidade, o.status AS status,
           o.motivo AS motivo, o.codigo_original AS original, f.codigo AS fonte
"""

LIMITACOES = [
    "Boa Esperança do Norte (MT), instalado em 2025, não está na malha municipal da API do IBGE: fica sem vizinhos na semana 4.",
    "VAB total e da agropecuária de 2022 e 2023: 'não disponível' na tabela 5938 do SIDRA.",
    "População de 2023: o IBGE não publicou estimativa (status 'nao_publicado'); não foi interpolada.",
    "SEEG 13 vai até 2024: emissão de 2025 com status 'nao_publicado'.",
    "Área territorial: só existe a referência de 2010 (tabela 1301).",
]


def main():
    load_dotenv(RAIZ / ".env")
    driver = GraphDatabase.driver(
        os.environ["NEO4J_URI"], auth=(os.environ["NEO4J_USER"], os.environ["NEO4J_PASSWORD"])
    )
    with driver.session() as s:
        nos = pd.DataFrame(
            [(r, s.run(f"MATCH (n:{r}) RETURN count(n) AS n").single()["n"]) for r in ROTULOS],
            columns=["rótulo", "nós"],
        )
        arestas = pd.DataFrame(
            s.run("MATCH ()-[r]->() RETURN type(r) AS aresta, count(r) AS n ORDER BY aresta").data()
        )

        print("Testes de completude:")
        testes = []
        for nome, consulta in TESTES:
            n = s.run(consulta).single()["n"]
            testes.append((nome, n, "passou" if n == 0 else "FALHOU"))
            print(f"  [{'ok' if n == 0 else 'FALHOU'}] {nome}: {n}")
        testes = pd.DataFrame(testes, columns=["teste", "problemas", "resultado"])

        bruto = pd.DataFrame(s.run(COBERTURA).data())
        cobertura = (
            bruto.pivot_table(index=["indicador", "unidade"], columns="status", values="n",
                              aggfunc="sum", fill_value=0)
            .join(bruto.groupby(["indicador", "unidade"]).agg(de=("de", "min"), ate=("ate", "max")))
            .reset_index()
        )
        status_cols = [c for c in cobertura.columns if c not in ("indicador", "unidade", "de", "ate")]
        cobertura["total"] = cobertura[status_cols].sum(axis=1)
        cobertura["% ok"] = (100 * cobertura["ok"] / cobertura["total"]).round(2)
        cobertura = cobertura[["indicador", "unidade", "de", "ate", "total", *status_cols, "% ok"]]

        exemplos = []
        for descricao, id_obs in EXEMPLOS:
            r = s.run(CONSULTA_EXEMPLO, id=id_obs).single()
            exemplos.append((descricao, r["valor"], r["status"], r["motivo"], r["original"], r["fonte"]))
        exemplos = pd.DataFrame(exemplos, columns=["pergunta", "valor", "status", "motivo", "original", "fonte"])
    driver.close()

    print("\nCobertura por indicador:")
    print(cobertura.to_string(index=False))
    print("\nExemplos:")
    print(exemplos.to_string(index=False))

    passou = (testes["problemas"] == 0).all()
    RELATORIO.write_text("\n\n".join([
        "# Relatório de cobertura do grafo",
        f"Gerado em {date.today():%d/%m/%Y} por `src/grafo/verificar.py`, consultando o Neo4j.",
        "## Tamanho do grafo",
        tabela_md(nos), tabela_md(arestas),
        "## Testes de completude",
        "Cada teste procura um tipo de problema; zero significa que o grafo passou.",
        tabela_md(testes),
        "## Cobertura por indicador",
        "Toda combinação município × ano × indicador tem uma observação. Quando falta o dado, "
        "a observação existe sem valor e o `status` diz por quê.",
        tabela_md(cobertura),
        "## Exemplos: o que o grafo responde",
        tabela_md(exemplos),
        "## Limitações conhecidas",
        "\n".join(f"- {l}" for l in LIMITACOES),
    ]) + "\n", encoding="utf-8")

    print(f"\n{'TODOS OS TESTES PASSARAM' if passou else 'HÁ TESTES COM FALHA'}")
    print(f"Relatório: {RELATORIO.relative_to(RAIZ)}")
    sys.exit(0 if passou else 1)


if __name__ == "__main__":
    main()