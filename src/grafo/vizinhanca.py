"""Semana 4, passo 3: vizinhança entre municípios (FAZ_FRONTEIRA).

A partir da malha municipal do IBGE, liga cada par de municípios que divide fronteira,
com o comprimento aproximado da fronteira em km.

A malha de qualidade intermediária é simplificada: dois vizinhos podem ficar com um fio
de distância. Por isso cada contorno é engordado em TOLERANCIA graus (~50 m) antes de
testar o contato, e só conta como vizinho quem divide pelo menos MIN_FRONTEIRA_KM
(encostar só pela ponta não é fronteira).

Uso: python -m src.grafo.vizinhanca
"""
import json
import math
import os

import numpy as np
import pandas as pd
from dotenv import load_dotenv
from neo4j import GraphDatabase
from shapely.geometry import shape
import shapely
from shapely.strtree import STRtree

from src.grafo.carga import lotes, para_registros
from src.ingestao.comum import DATA_RAW, RAIZ
from src.qualidade.buracos import carregar_municipios

MALHA = DATA_RAW / "malha" / "municipios_intermediaria.geojson"
SAIDA = RAIZ / "data" / "silver" / "vizinhanca.csv"
TOLERANCIA = 0.0005      # graus, ~50 m
MIN_FRONTEIRA_KM = 0.2


def comprimento_km(geom) -> float:
    """Comprimento de uma linha em graus convertido para km, numa projeção local
    centrada na própria linha (boa aproximação para trechos de fronteira)."""
    if geom.is_empty:
        return 0.0
    c = geom.centroid
    escala_x = 111.32 * math.cos(math.radians(c.y))   # km por grau de longitude nessa latitude
    escala_y = 110.57                                  # km por grau de latitude
    local = shapely.transform(
        geom,
        lambda xy: np.column_stack([(xy[:, 0] - c.x) * escala_x, (xy[:, 1] - c.y) * escala_y]),
    )
    return local.length


def ler_malha():
    geo = json.loads(MALHA.read_text(encoding="utf-8"))
    cods = [str(f["properties"]["codarea"]) for f in geo["features"]]
    geoms = [shape(f["geometry"]) for f in geo["features"]]
    invalidas = sum(not g.is_valid for g in geoms)
    geoms = [g if g.is_valid else g.buffer(0) for g in geoms]   # buffer(0) conserta polígono inválido
    print(f"Malha: {len(geoms)} municípios ({invalidas} geometrias consertadas)")
    return cods, geoms


def calcular_vizinhos(cods, geoms) -> pd.DataFrame:
    arvore = STRtree(geoms)                                   # índice espacial: busca rápida por proximidade
    engordadas = [g.buffer(TOLERANCIA) for g in geoms]
    origem, destino = arvore.query(engordadas, predicate="intersects")
    pares = [(a, b) for a, b in zip(origem, destino) if a < b]
    print(f"Pares candidatos: {len(pares)}")

    linhas = []
    for n, (a, b) in enumerate(pares, start=1):
        borda = geoms[a].boundary.intersection(engordadas[b])  # trecho do contorno de A colado em B
        km = comprimento_km(borda)
        if km >= MIN_FRONTEIRA_KM:
            linhas.append((cods[a], cods[b], round(km, 2)))
        if n % 5000 == 0:
            print(f"  {n}/{len(pares)} pares analisados")
    return pd.DataFrame(linhas, columns=["cod_a", "cod_b", "fronteira_km"])


def resumir(viz: pd.DataFrame, ref: pd.DataFrame) -> None:
    nomes = ref.set_index("cod")["nome"]
    grau = pd.concat([viz["cod_a"], viz["cod_b"]]).value_counts()
    sem_vizinho = ref[~ref["cod"].isin(grau.index)]

    print(f"\nFronteiras: {len(viz)}; vizinhos por município: média {grau.mean():.1f}, "
          f"mediana {grau.median():.0f}, máximo {grau.max()} ({nomes[grau.idxmax()]})")
    print(f"Municípios sem vizinho: {len(sem_vizinho)} -> {list(sem_vizinho['nome'])}")

    jf = viz[(viz["cod_a"] == "3136702") | (viz["cod_b"] == "3136702")].copy()
    jf["vizinho"] = jf["cod_a"].where(jf["cod_b"] == "3136702", jf["cod_b"]).map(nomes)
    print("\nVizinhos de Juiz de Fora:")
    print(jf.sort_values("fronteira_km", ascending=False)[["vizinho", "fronteira_km"]].to_string(index=False))


def carregar(viz: pd.DataFrame) -> None:
    load_dotenv(RAIZ / ".env")
    driver = GraphDatabase.driver(
        os.environ["NEO4J_URI"], auth=(os.environ["NEO4J_USER"], os.environ["NEO4J_PASSWORD"])
    )
    with driver.session() as s:
        for lote in lotes(para_registros(viz)):
            s.run("""
                UNWIND $linhas AS l
                MATCH (a:Municipio {codigo: l.cod_a})
                MATCH (b:Municipio {codigo: l.cod_b})
                MERGE (a)-[r:FAZ_FRONTEIRA]->(b)
                SET r.fronteira_km = l.fronteira_km
            """, linhas=lote)
        gravadas = s.run("MATCH ()-[r:FAZ_FRONTEIRA]->() RETURN count(r) AS n").single()["n"]
    driver.close()
    situacao = "OK" if gravadas == len(viz) else "ATENÇÃO: diferente do calculado!"
    print(f"\nFronteiras no grafo: {gravadas} | calculadas: {len(viz)} -> {situacao}")


def main() -> None:
    cods, geoms = ler_malha()
    viz = calcular_vizinhos(cods, geoms)
    viz.to_csv(SAIDA, index=False, encoding="utf-8")
    resumir(viz, carregar_municipios())
    print(f"\nSalvo em {SAIDA.relative_to(RAIZ)}. Carregando no grafo:")
    carregar(viz)


if __name__ == "__main__":
    main()