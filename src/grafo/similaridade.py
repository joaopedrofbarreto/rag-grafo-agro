"""Semana 4, passo 6: similaridade entre municípios (SEMELHANTE_A).

Perfil de 6 características por município (leite e emissão em 2024, VAB em 2021):
  escala         = log10(produção de leite)
  produtividade  = log10(litros por vaca por ano)          (sem valores atípicos)
  emissao_litro  = log10(g de CH4 por litro)               (sem valores atípicos)
  especializacao = vacas ordenhadas / efetivo bovino
  crescimento    = crescimento anual do leite entre 2019 e 2024
  peso_agro      = VAB da agropecuária / VAB total
Cada característica é padronizada (z-score). O KNN do GDS liga cada município aos
K de perfil mais próximo (distância euclidiana), com semente fixa (reprodutível).

Uso: python -m src.grafo.similaridade
"""
import os

import numpy as np
import pandas as pd
from dotenv import load_dotenv
from neo4j import GraphDatabase

from src.grafo.carga import lotes, para_registros
from src.ingestao.comum import DATA_RAW, RAIZ

SILVER = RAIZ / "data" / "silver" / "observacoes.csv"
DERIVADOS = RAIZ / "data" / "silver" / "derivados.csv"
SAIDA = RAIZ / "data" / "silver" / "similaridade.csv"
ANO, ANO_BASE_CRESCIMENTO, ANO_VAB = 2024, 2019, 2021
K = 5
CARACTERISTICAS = ["escala", "produtividade", "emissao_litro", "especializacao", "crescimento", "peso_agro"]
METODO = (f"KNN do GDS (euclidiana, k={K}) sobre o perfil padronizado: {', '.join(CARACTERISTICAS)}; "
          f"leite e emissão de {ANO}, crescimento {ANO_BASE_CRESCIMENTO}-{ANO}, VAB de {ANO_VAB}")

PROJETAR = """
    MATCH (m:Municipio) WHERE m.perfil IS NOT NULL
    WITH gds.graph.project($nome, m, null,
           {sourceNodeProperties: {perfil: m.perfil}, targetNodeProperties: null}) AS g
    RETURN g.nodeCount AS nos
"""
KNN = """
    CALL gds.knn.stream($nome, {
        nodeProperties: {perfil: 'EUCLIDEAN'}, topK: $k,
        randomSeed: 42, concurrency: 1, sampleRate: 1.0, deltaThreshold: 0.0
    })
    YIELD node1, node2, similarity
    RETURN gds.util.asNode(node1).codigo AS cod_a, gds.util.asNode(node2).codigo AS cod_b,
           similarity AS similaridade
"""
APAGAR_PROJECAO = "CALL gds.graph.drop($nome, false) YIELD graphName RETURN graphName"


def montar_perfis() -> pd.DataFrame:
    obs = pd.read_csv(SILVER, usecols=["cod", "ano", "indicador", "valor", "status"], dtype={"cod": str})
    obs = obs[obs["status"].isin(["valor", "zero"])]
    v = obs.pivot_table(index="cod", columns=["indicador", "ano"], values="valor", aggfunc="first")

    der = pd.read_csv(DERIVADOS, usecols=["cod", "ano", "indicador", "valor", "status", "atipico"],
                      dtype={"cod": str})
    der = der[(der["ano"] == ANO) & (der["status"] == "ok") & ~der["atipico"]]
    d = der.pivot_table(index="cod", columns="indicador", values="valor", aggfunc="first")

    p = pd.DataFrame(index=v.index)
    leite, leite_base = v[("producao_leite", ANO)], v[("producao_leite", ANO_BASE_CRESCIMENTO)]
    p["leite"] = leite
    p["escala"] = np.log10(leite.where(leite > 0))
    p["produtividade"] = np.log10(d["produtividade_leite"].reindex(p.index))
    p["emissao_litro"] = np.log10(d["emissao_por_litro"].reindex(p.index).where(lambda x: x > 0))
    efetivo = v[("efetivo_bovino", ANO)]
    p["especializacao"] = (v[("vacas_ordenhadas", ANO)] / efetivo.where(efetivo > 0)).clip(0, 1)
    p["crescimento"] = ((leite / leite_base.where(leite_base > 0)) ** (1 / (ANO - ANO_BASE_CRESCIMENTO)) - 1).clip(-0.5, 0.5)
    vab_total = v[("vab_total", ANO_VAB)]
    p["peso_agro"] = v[("vab_agropecuaria", ANO_VAB)] / vab_total.where(vab_total > 0)

    completos = p.dropna(subset=CARACTERISTICAS).copy()
    z = (completos[CARACTERISTICAS] - completos[CARACTERISTICAS].mean()) / completos[CARACTERISTICAS].std()
    completos["perfil"] = z.round(6).values.tolist()
    print(f"Municípios com perfil completo: {len(completos)} de {len(p)}")
    print("Faltas por característica:\n" + p[CARACTERISTICAS].isna().sum().to_string())
    return completos.reset_index()


def explicar(perfis, sim, cad, cod):
    nomes = cad.set_index("cod")["nome"]
    colunas = ["leite", "produtividade", "emissao_litro", "especializacao", "crescimento", "peso_agro"]
    brutos = perfis.set_index("cod")[colunas].copy()
    brutos["produtividade"] = 10 ** brutos["produtividade"]      # volta da escala log para ler
    brutos["emissao_litro"] = 10 ** brutos["emissao_litro"]
    alvo = sim[sim["cod_a"] == cod].sort_values("rank")
    tabela = brutos.loc[[cod, *alvo["cod_b"]]].round(3)
    tabela.insert(0, "similaridade", [1.0, *alvo["similaridade"].round(3)])
    tabela.insert(0, "nome", tabela.index.map(nomes))
    print(f"\nPerfis parecidos com {nomes[cod]}:")
    print(tabela.to_string(index=False))


def main():
    perfis = montar_perfis()
    cad = (pd.read_csv(DATA_RAW / "localidades" / "municipios.csv", dtype=str)
           [["municipio_id", "municipio_nome"]].rename(columns={"municipio_id": "cod", "municipio_nome": "nome"}))

    load_dotenv(RAIZ / ".env")
    driver = GraphDatabase.driver(
        os.environ["NEO4J_URI"], auth=(os.environ["NEO4J_USER"], os.environ["NEO4J_PASSWORD"])
    )
    with driver.session() as s:
        s.run("MATCH (m:Municipio) REMOVE m.perfil")             # limpa perfis de execuções anteriores
        registros = para_registros(perfis[["cod", "perfil", *CARACTERISTICAS, "leite"]])
        for lote in lotes(registros):
            s.run("""
                UNWIND $linhas AS l
                MATCH (m:Municipio {codigo: l.cod})
                SET m.perfil = l.perfil, m.perfil_ano = $ano,
                    m.perfil_leite = l.leite, m.perfil_produtividade = 10 ^ l.produtividade,
                    m.perfil_emissao_litro = 10 ^ l.emissao_litro, m.perfil_especializacao = l.especializacao,
                    m.perfil_crescimento = l.crescimento, m.perfil_peso_agro = l.peso_agro
            """, linhas=lote, ano=ANO)

        nome = "similaridade"
        s.run(APAGAR_PROJECAO, nome=nome)
        print(f"Projeção: {s.run(PROJETAR, nome=nome).single()['nos']} municípios")
        sim = pd.DataFrame(s.run(KNN, nome=nome, k=K).data())
        s.run(APAGAR_PROJECAO, nome=nome)

        sim["rank"] = sim.groupby("cod_a")["similaridade"].rank(ascending=False, method="first").astype(int)
        s.run("MATCH ()-[r:SEMELHANTE_A]->() DELETE r")
        for lote in lotes(para_registros(sim)):
            s.run("""
                UNWIND $linhas AS l
                MATCH (a:Municipio {codigo: l.cod_a})
                MATCH (b:Municipio {codigo: l.cod_b})
                MERGE (a)-[r:SEMELHANTE_A]->(b)
                SET r.similaridade = l.similaridade, r.rank = l.rank, r.ano_perfil = $ano, r.metodo = $metodo
            """, linhas=lote, ano=ANO, metodo=METODO)
        gravadas = s.run("MATCH ()-[r:SEMELHANTE_A]->() RETURN count(r) AS n").single()["n"]
    driver.close()

    sim.to_csv(SAIDA, index=False, encoding="utf-8")
    print(f"\nSEMELHANTE_A no grafo: {gravadas} | calculadas: {len(sim)} -> "
          f"{'OK' if gravadas == len(sim) else 'ATENÇÃO: diferente do calculado!'}")
    print(f"Similaridade: mediana {sim['similaridade'].median():.3f}, "
          f"p5 {sim['similaridade'].quantile(.05):.3f}, p95 {sim['similaridade'].quantile(.95):.3f}")
    explicar(perfis, sim, cad, "3136702")   # Juiz de Fora
    explicar(perfis, sim, cad, "4104907")   # Castro (PR)


if __name__ == "__main__":
    main()