"""Semana 4, passo 5: bacias leiteiras e hubs (versão 2: hotspots de Getis-Ord).

A versão 1 (Louvain sobre a rede inteira) dividia o Brasil em ~27 blocos enormes, que
cruzavam até 7 UFs e mudavam de um ano para outro: eram macrorregiões, não bacias.
Bacia leiteira é uma concentração de produção. Por isso, agora:
  1. Getis-Ord Gi* (Ord e Getis, 1995): para cada município, um escore z que diz se ele
     e os vizinhos produzem, juntos, muito mais leite do que a média do país. z > 1,96 é
     um hotspot (95% de confiança);
  2. Louvain ponderado no GDS, só na rede de hotspots: separa as bacias, inclusive
     dentro das faixas contínuas de hotspots (na v2, com WCC, o cinturão do Sul virava
     um bloco só de mais de 200 municípios);
  3. PageRank ponderado no GDS, dentro de cada bacia: o mais central é o hub.
     Peso da fronteira = sqrt(leite_a × leite_b).
Grupos com menos de MIN_MUNICIPIOS hotspots não viram bacia.

Uso: python -m src.grafo.bacias
"""
import os

import numpy as np
import pandas as pd
from dotenv import load_dotenv
from neo4j import GraphDatabase

from src.grafo.carga import lotes, para_registros
from src.ingestao.comum import DATA_RAW, RAIZ

SILVER = RAIZ / "data" / "silver" / "observacoes.csv"
VIZINHANCA = RAIZ / "data" / "silver" / "vizinhanca.csv"
SAIDA = RAIZ / "data" / "silver" / "bacias.csv"
ANOS = [2010, 2015, 2020, 2025]
Z_CRITICO = 1.96          # 95% de confiança
MIN_MUNICIPIOS = 3
METODO = ("Hotspots de Getis-Ord Gi* (z > 1,96) sobre a produção de leite com vizinhança "
          "FAZ_FRONTEIRA; bacia = comunidade de Louvain ponderado dentro da rede de hotspots; "
          "hub = maior PageRank ponderado da bacia, peso = sqrt(leite_a × leite_b)")

PROJETAR = """
    MATCH (a:Municipio)-[:FAZ_FRONTEIRA]->(b:Municipio)
    WHERE a.codigo IN $hot AND b.codigo IN $hot
    MATCH (oa:Observacao {id: 'producao_leite|' + a.codigo + '|' + toString($ano)})
    MATCH (ob:Observacao {id: 'producao_leite|' + b.codigo + '|' + toString($ano)})
    WITH gds.graph.project($nome, a, b,
           {relationshipProperties: {peso: sqrt(oa.valor * ob.valor)}},
           {undirectedRelationshipTypes: ['*']}) AS g
    RETURN g.nodeCount AS nos, g.relationshipCount AS arestas
"""
COMUNIDADES = """
    CALL gds.louvain.stream($nome, {relationshipWeightProperty: 'peso', concurrency: 1})
    YIELD nodeId, communityId
    RETURN gds.util.asNode(nodeId).codigo AS cod, communityId AS componente
"""
PAGERANK = """
    CALL gds.pageRank.stream($nome, {relationshipWeightProperty: 'peso'}) YIELD nodeId, score
    RETURN gds.util.asNode(nodeId).codigo AS cod, score AS pagerank
"""
APAGAR_PROJECAO = "CALL gds.graph.drop($nome, false) YIELD graphName RETURN graphName"
GRAVAR_Z = """
    UNWIND $linhas AS l
    MATCH (o:Observacao {id: l.id})
    SET o.hotspot_z = l.z, o.hotspot = l.hotspot
"""
GRAVAR_BACIAS = """
    UNWIND $bacias AS b
    MERGE (x:BaciaLeiteira {id: b.id})
      SET x.ano = b.ano, x.nome = b.nome, x.leite_total = b.leite_total,
          x.participacao_brasil = b.participacao_brasil, x.n_municipios = b.n_municipios,
          x.ufs = b.ufs, x.z_medio = b.z_medio, x.metodo = $metodo
    WITH x, b
    MATCH (h:Municipio {codigo: b.hub})
    MERGE (x)-[:TEM_HUB]->(h)
"""
GRAVAR_MEMBROS = """
    UNWIND $membros AS m
    MATCH (mu:Municipio {codigo: m.cod})
    MATCH (x:BaciaLeiteira {id: m.bacia})
    MERGE (mu)-[r:PERTENCE_A_BACIA]->(x)
      SET r.ano = m.ano, r.pagerank = m.pagerank, r.rank_na_bacia = m.rank_na_bacia,
          r.e_hub = m.e_hub, r.hotspot_z = m.z
"""


def ler_contexto():
    obs = pd.read_csv(SILVER, usecols=["cod", "ano", "indicador", "valor", "status"], dtype={"cod": str})
    leite = obs[(obs["indicador"] == "producao_leite") & obs["status"].isin(["valor", "zero"])]
    cad = (pd.read_csv(DATA_RAW / "localidades" / "municipios.csv", dtype=str)
           [["municipio_id", "municipio_nome", "uf_sigla"]]
           .rename(columns={"municipio_id": "cod", "municipio_nome": "nome", "uf_sigla": "uf"}))
    viz = pd.read_csv(VIZINHANCA, dtype={"cod_a": str, "cod_b": str})
    return leite[["cod", "ano", "valor"]], cad, viz


def gi_estrela(x: pd.Series, viz: pd.DataFrame) -> pd.Series:
    """Getis-Ord Gi* com vizinhança binária que inclui o próprio município.
    x: produção de leite por município (índice = código)."""
    pares = pd.concat([viz[["cod_a", "cod_b"]],
                       viz[["cod_b", "cod_a"]].set_axis(["cod_a", "cod_b"], axis=1)])
    pares = pares[pares["cod_a"].isin(x.index) & pares["cod_b"].isin(x.index)]
    soma_vizinhos = (pares.assign(v=pares["cod_b"].map(x))
                     .groupby("cod_a")["v"].sum().reindex(x.index, fill_value=0))
    grau = pares.groupby("cod_a").size().reindex(x.index, fill_value=0)

    n, media = len(x), x.mean()
    s = np.sqrt((x ** 2).mean() - media ** 2)
    w = grau + 1                                   # vizinhos + o próprio município
    soma_local = soma_vizinhos + x                 # leite do município e dos vizinhos
    return (soma_local - media * w) / (s * np.sqrt((n * w - w ** 2) / (n - 1)))


def analisar_ano(s, ano, leite, cad, viz):
    x = leite[leite["ano"] == ano].set_index("cod")["valor"]
    z = gi_estrela(x, viz).rename("z").reset_index()
    z["hotspot"] = z["z"] > Z_CRITICO
    z["ano"] = ano
    z["id"] = "producao_leite|" + z["cod"] + "|" + str(ano)
    hot = z.loc[z["hotspot"], "cod"].tolist()

    nome = f"bacias_{ano}"
    s.run(APAGAR_PROJECAO, nome=nome)
    proj = s.run(PROJETAR, nome=nome, ano=ano, hot=hot).single()
    comp = pd.DataFrame(s.run(COMUNIDADES, nome=nome).data())
    pr = pd.DataFrame(s.run(PAGERANK, nome=nome).data())
    s.run(APAGAR_PROJECAO, nome=nome)

    m = (comp.merge(pr, on="cod").merge(cad, on="cod")
         .merge(x.rename("leite").reset_index(), on="cod").merge(z[["cod", "z"]], on="cod"))
    tamanho = m.groupby("componente")["cod"].transform("size")
    m = m[tamanho >= MIN_MUNICIPIOS].copy()
    m["rank_na_bacia"] = (m.groupby("componente")["pagerank"]
                          .rank(ascending=False, method="first").astype(int))
    m["e_hub"] = m["rank_na_bacia"] == 1
    m["ano"] = ano
    m["bacia"] = f"bacia|{ano}|" + m["componente"].astype(str)

    hubs = m[m["e_hub"]].set_index("componente")
    bacias = (m.groupby("componente")
              .agg(leite_total=("leite", "sum"), n_municipios=("cod", "size"),
                   z_medio=("z", "mean"), ufs=("uf", lambda u: ", ".join(sorted(set(u)))))
              .reset_index())
    bacias["participacao_brasil"] = bacias["leite_total"] / x.sum()
    bacias["hub"] = bacias["componente"].map(hubs["cod"])
    bacias["nome"] = ("Bacia de " + bacias["componente"].map(hubs["nome"])
                      + " (" + bacias["componente"].map(hubs["uf"]) + ")")
    bacias["ano"] = ano
    bacias["id"] = f"bacia|{ano}|" + bacias["componente"].astype(str)
    bacias = bacias.sort_values("leite_total", ascending=False)

    print(f"\n=== {ano}: {len(hot)} municípios hotspot (z > {Z_CRITICO}); rede de bacias com "
          f"{proj['nos']} municípios e {proj['arestas']} ligações")
    print(f"Bacias (≥ {MIN_MUNICIPIOS} municípios): {len(bacias)}, somando "
          f"{bacias['participacao_brasil'].sum():.1%} do leite do país")
    print(bacias.head(12).assign(
        leite_bi=lambda d: (d["leite_total"] / 1e6).round(2),
        part=lambda d: (100 * d["participacao_brasil"]).round(1),
    )[["nome", "n_municipios", "leite_bi", "part", "ufs"]].to_string(index=False))

    jf = z[z["cod"] == "3136702"]
    em_bacia = m[m["cod"] == "3136702"]
    situacao = (f"na {bacias.set_index('id').loc[em_bacia['bacia'].iloc[0], 'nome']}"
                if len(em_bacia) else "fora de bacia")
    print(f"Juiz de Fora: z = {jf['z'].iloc[0]:.2f}, {situacao}")
    return z, bacias, m


def gravar(s, ano, z, bacias, membros):
    for lote in lotes(para_registros(z[["id", "z", "hotspot"]])):
        s.run(GRAVAR_Z, linhas=lote)
    s.run("MATCH (x:BaciaLeiteira {ano: $ano}) DETACH DELETE x", ano=ano)   # refaz o ano do zero
    s.run(GRAVAR_BACIAS, metodo=METODO, bacias=para_registros(
        bacias[["id", "ano", "nome", "leite_total", "participacao_brasil",
                "n_municipios", "ufs", "z_medio", "hub"]]))
    for lote in lotes(para_registros(
            membros[["cod", "bacia", "ano", "pagerank", "rank_na_bacia", "e_hub", "z"]])):
        s.run(GRAVAR_MEMBROS, membros=lote)


def main():
    leite, cad, viz = ler_contexto()
    load_dotenv(RAIZ / ".env")
    driver = GraphDatabase.driver(
        os.environ["NEO4J_URI"], auth=(os.environ["NEO4J_USER"], os.environ["NEO4J_PASSWORD"])
    )
    todas = []
    with driver.session() as s:
        s.run("CREATE CONSTRAINT bacialeiteira_id IF NOT EXISTS "
              "FOR (n:BaciaLeiteira) REQUIRE n.id IS UNIQUE")
        s.run("MATCH (x:BaciaLeiteira) DETACH DELETE x")     # remove as bacias da versão 1 (Louvain)
        for ano in ANOS:
            z, bacias, membros = analisar_ano(s, ano, leite, cad, viz)
            gravar(s, ano, z, bacias, membros)
            todas.append(bacias)
        n_bacias = s.run("MATCH (x:BaciaLeiteira) RETURN count(x) AS n").single()["n"]
        n_membros = s.run("MATCH ()-[r:PERTENCE_A_BACIA]->() RETURN count(r) AS n").single()["n"]
    driver.close()

    pd.concat(todas).to_csv(SAIDA, index=False, encoding="utf-8")
    print(f"\nNo grafo: {n_bacias} bacias e {n_membros} ligações PERTENCE_A_BACIA. "
          f"Salvo em {SAIDA.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()