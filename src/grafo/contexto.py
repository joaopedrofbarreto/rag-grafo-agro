"""Semana 4, passo 7: contexto das observações municipais.

Para cada observação municipal com valor (medidas e derivadas), grava:
  rank_imediata, rank_uf, rank_brasil (1 = maior valor) e os totais de cada ranking;
  percentil_uf e percentil_brasil (0 a 100: % dos municípios com valor menor ou igual);
  variacao_anual (em relação ao ano anterior);
  tendencia_5a (taxa média anual em 5 anos) e tendencia_classe (crescente/estável/decrescente).
Valores atípicos ficam fora dos rankings e percentis (mas têm variação e tendência).

Uso: python -m src.grafo.contexto
"""
import os

import pandas as pd
from dotenv import load_dotenv
from neo4j import GraphDatabase

from src.grafo.carga import lotes, para_registros
from src.ingestao.comum import DATA_RAW, RAIZ

SILVER = RAIZ / "data" / "silver" / "observacoes.csv"
DERIVADOS = RAIZ / "data" / "silver" / "derivados.csv"
SAIDA = RAIZ / "data" / "silver" / "contexto.csv"
LIMIAR_TENDENCIA = 0.01      # ±1% ao ano separa crescente / estável / decrescente
METODO = ("Ranking: 1 = maior valor, sem valores atípicos. Percentil: % dos municípios com valor "
          "menor ou igual. Variação anual: valor / valor do ano anterior - 1. Tendência: "
          "(valor / valor de 5 anos antes)^(1/5) - 1; crescente > +1% ao ano, decrescente < -1%.")
NIVEIS = {"imediata": "regiao_imediata_id", "uf": "uf_id", "brasil": None}


def carregar() -> pd.DataFrame:
    obs = pd.read_csv(SILVER, usecols=["cod", "ano", "indicador", "valor", "status"], dtype={"cod": str})
    obs = obs[obs["status"].isin(["valor", "zero"])].assign(atipico=False)
    der = pd.read_csv(DERIVADOS, usecols=["cod", "ano", "indicador", "valor", "status", "atipico"],
                      dtype={"cod": str})
    der = der[der["status"] == "ok"]
    base = pd.concat([obs, der], ignore_index=True).drop(columns="status")
    cad = pd.read_csv(DATA_RAW / "localidades" / "municipios.csv", dtype=str)
    base = base.merge(cad[["municipio_id", "regiao_imediata_id", "uf_id"]],
                      left_on="cod", right_on="municipio_id").drop(columns="municipio_id")
    base["id"] = base["indicador"] + "|" + base["cod"] + "|" + base["ano"].astype(str)
    return base


def rankings(base: pd.DataFrame) -> pd.DataFrame:
    validos = base[~base["atipico"]].copy()
    for nivel, coluna in NIVEIS.items():
        grupo = ["indicador", "ano"] + ([coluna] if coluna else [])
        g = validos.groupby(grupo)["valor"]
        validos[f"rank_{nivel}"] = g.rank(ascending=False, method="min").astype("Int64")
        validos[f"total_{nivel}"] = g.transform("count").astype("Int64")
        if nivel != "imediata":
            validos[f"percentil_{nivel}"] = (100 * g.rank(pct=True, method="max")).round(1)
    colunas = ["id", "rank_imediata", "total_imediata", "rank_uf", "total_uf", "rank_brasil",
               "total_brasil", "percentil_uf", "percentil_brasil"]
    return base.merge(validos[colunas], on="id", how="left")


def tendencias(base: pd.DataFrame) -> pd.DataFrame:
    chave = ["cod", "indicador", "ano"]
    anterior = base[chave + ["valor"]].assign(ano=lambda d: d["ano"] + 1).rename(columns={"valor": "valor_1a"})
    cinco = base[chave + ["valor"]].assign(ano=lambda d: d["ano"] + 5).rename(columns={"valor": "valor_5a"})
    base = base.merge(anterior, on=chave, how="left").merge(cinco, on=chave, how="left")

    base["variacao_anual"] = (base["valor"] / base["valor_1a"] - 1).where(base["valor_1a"] > 0).round(4)
    ok5 = (base["valor_5a"] > 0) & (base["valor"] > 0)
    base["tendencia_5a"] = ((base["valor"] / base["valor_5a"]) ** (1 / 5) - 1).where(ok5).round(4)
    base["tendencia_classe"] = pd.cut(base["tendencia_5a"], [-float("inf"), -LIMIAR_TENDENCIA,
                                      LIMIAR_TENDENCIA, float("inf")],
                                      labels=["decrescente", "estavel", "crescente"]).astype(object)
    return base


def mostrar(ctx: pd.DataFrame) -> None:
    cad = pd.read_csv(DATA_RAW / "localidades" / "municipios.csv", dtype=str)
    nomes = cad.set_index("municipio_id")["municipio_nome"]

    jf = ctx[(ctx["cod"] == "3136702") & (ctx["ano"] == 2024)].set_index("indicador")
    print("\nJuiz de Fora, 2024:")
    print(jf[["valor", "rank_imediata", "total_imediata", "rank_uf", "total_uf", "rank_brasil",
              "percentil_brasil", "variacao_anual", "tendencia_5a", "tendencia_classe"]].to_string())

    for ind in ["producao_leite", "produtividade_leite"]:
        top = ctx[(ctx["indicador"] == ind) & (ctx["ano"] == 2024) & (ctx["rank_brasil"] <= 5)]
        top = top.sort_values("rank_brasil").assign(nome=lambda d: d["cod"].map(nomes))
        print(f"\nTop 5 do Brasil em {ind}, 2024:")
        print(top[["rank_brasil", "nome", "valor", "tendencia_classe"]].to_string(index=False))

    print("\nPreenchimento das propriedades (observações com valor):")
    print(ctx[["rank_brasil", "percentil_brasil", "variacao_anual", "tendencia_5a"]].notna().sum().to_string())


def gravar(ctx: pd.DataFrame) -> None:
    load_dotenv(RAIZ / ".env")
    driver = GraphDatabase.driver(
        os.environ["NEO4J_URI"], auth=(os.environ["NEO4J_USER"], os.environ["NEO4J_PASSWORD"])
    )
    colunas = ["id", "rank_imediata", "total_imediata", "rank_uf", "total_uf", "rank_brasil",
               "total_brasil", "percentil_uf", "percentil_brasil", "variacao_anual",
               "tendencia_5a", "tendencia_classe"]
    registros = para_registros(ctx[colunas])
    with driver.session() as s:
        for n, lote in enumerate(lotes(registros), start=1):
            s.run("""
                UNWIND $linhas AS l
                MATCH (o:Observacao {id: l.id})
                SET o.rank_imediata = l.rank_imediata, o.total_imediata = l.total_imediata,
                    o.rank_uf = l.rank_uf, o.total_uf = l.total_uf,
                    o.rank_brasil = l.rank_brasil, o.total_brasil = l.total_brasil,
                    o.percentil_uf = l.percentil_uf, o.percentil_brasil = l.percentil_brasil,
                    o.variacao_anual = l.variacao_anual, o.tendencia_5a = l.tendencia_5a,
                    o.tendencia_classe = l.tendencia_classe
            """, linhas=lote)
            if n % 10 == 0:
                print(f"  {min(n * len(lote), len(registros))}/{len(registros)}")
        s.run("MATCH (i:Indicador) SET i.ordem_ranking = '1 = maior valor', i.metodo_contexto = $m", m=METODO)
        gravadas = s.run("MATCH (o:Observacao) WHERE o.percentil_brasil IS NOT NULL "
                         "RETURN count(o) AS n").single()["n"]
    driver.close()
    esperadas = int(ctx["percentil_brasil"].notna().sum())
    print(f"\nObservações com percentil no grafo: {gravadas} | calculadas: {esperadas} -> "
          f"{'OK' if gravadas == esperadas else 'ATENÇÃO: diferente do calculado!'}")


def main():
    ctx = tendencias(rankings(carregar()))
    mostrar(ctx)
    ctx.to_csv(SAIDA, index=False, encoding="utf-8")
    print(f"\nSalvo em {SAIDA.relative_to(RAIZ)}. Gravando no grafo ({len(ctx)} observações):")
    gravar(ctx)


if __name__ == "__main__":
    main()