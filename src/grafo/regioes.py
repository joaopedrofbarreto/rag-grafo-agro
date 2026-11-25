"""Semana 4, passo 2: totais regionais e participação de cada município.

Para cada indicador medido, ano e nível territorial (região imediata, região
intermediária, UF e Brasil):
  - soma as observações municipais com valor -> nó ObservacaoRegional, com a cobertura
    (quantos dos municípios existentes tinham dado);
  - calcula a participação de cada município no total de cada nível -> propriedades
    part_imediata, part_intermediaria, part_uf e part_brasil na Observacao municipal;
  - calcula os derivados regionais (produtividade e emissão por litro) a partir dos totais.

Uso: python -m src.grafo.regioes
"""
import os

import pandas as pd
from dotenv import load_dotenv
from neo4j import GraphDatabase

from src.grafo.carga import LOTE, lotes, para_registros
from src.grafo.derivados import DERIVADOS
from src.ingestao.comum import DATA_RAW, RAIZ

SILVER = RAIZ / "data" / "silver" / "observacoes.csv"
SAIDA = RAIZ / "data" / "silver" / "regionais.csv"
COM_VALOR = {"valor", "zero"}

# nível -> (coluna do cadastro com o código, rótulo do nó no grafo)
NIVEIS = {
    "imediata": ("regiao_imediata_id", "RegiaoImediata"),
    "intermediaria": ("regiao_intermediaria_id", "RegiaoIntermediaria"),
    "uf": ("uf_id", "UF"),
    "brasil": ("pais_id", "Pais"),
}
COLUNAS_NIVEL = [c for c, _ in NIVEIS.values()]


def preparar() -> pd.DataFrame:
    """Silver + a hierarquia de cada município (inclusive o Brasil)."""
    obs = pd.read_csv(SILVER, dtype={"cod": str, "valor_bruto": str, "motivo": str})
    cad = pd.read_csv(DATA_RAW / "localidades" / "municipios.csv", dtype=str).assign(pais_id="BR")
    obs = obs.merge(cad[["municipio_id", *COLUNAS_NIVEL]], left_on="cod", right_on="municipio_id")
    obs["tem_valor"] = obs["status"].isin(COM_VALOR)
    obs["existe"] = obs["status"] != "municipio_nao_existia"
    obs["valor_ok"] = obs["valor"].where(obs["tem_valor"])
    return obs


def agregar(obs: pd.DataFrame) -> pd.DataFrame:
    """Soma por região, indicador e ano, com cobertura e status."""
    partes = []
    for nivel, (coluna, rotulo) in NIVEIS.items():
        r = (
            obs.groupby([coluna, "indicador", "ano"])
            .agg(valor=("valor_ok", "sum"), n_com_dado=("tem_valor", "sum"),
                 n_municipios=("existe", "sum"), status_unico=("status", "nunique"),
                 status_primeiro=("status", "first"))
            .reset_index()
            .rename(columns={coluna: "territorio"})
        )
        r["status"] = "ok"
        sem_dado = r["n_com_dado"] == 0
        # nenhum município com dado: se todos têm o mesmo status (ex.: nao_publicado), herda-o
        herdado = r["status_primeiro"].where(r["status_unico"] == 1, "sem_dado_municipal")
        r.loc[sem_dado, "status"] = herdado[sem_dado]
        r.loc[sem_dado, "valor"] = None
        r["cobertura"] = (r["n_com_dado"] / r["n_municipios"]).round(4)
        r["nivel"], r["rotulo"] = nivel, rotulo
        r["metodo"] = "soma das observações municipais com valor"
        partes.append(r.drop(columns=["status_unico", "status_primeiro"]))
    return pd.concat(partes, ignore_index=True)


def derivados_regionais(reg: pd.DataFrame) -> pd.DataFrame:
    """Produtividade e emissão por litro de cada região, a partir dos totais."""
    chave = ["nivel", "rotulo", "territorio", "ano"]
    valor = reg.pivot_table(index=chave, columns="indicador", values="valor", aggfunc="first")
    status = reg.pivot_table(index=chave, columns="indicador", values="status", aggfunc="first")
    cobertura = reg.pivot_table(index=chave, columns="indicador", values="cobertura", aggfunc="first")

    partes = []
    for derivado, num, den, fator in DERIVADOS:
        d = pd.DataFrame(index=valor.index)
        d["indicador"] = derivado
        entradas_ok = (status[num] == "ok") & (status[den] == "ok")
        d["status"] = "entrada_indisponivel"
        d.loc[entradas_ok, "status"] = "ok"
        d.loc[entradas_ok & (valor[den] == 0), "status"] = "nao_se_aplica"
        d["valor"] = (valor[num] * fator / valor[den]).where(d["status"] == "ok")
        d["cobertura"] = pd.concat([cobertura[num], cobertura[den]], axis=1).min(axis=1)
        d["metodo"] = f"{num} total × {fator} / {den} total"
        partes.append(d.reset_index())
    return pd.concat(partes, ignore_index=True)


def participacoes(obs: pd.DataFrame, reg: pd.DataFrame) -> pd.DataFrame:
    """Fatia de cada município no total de cada nível (0 a 1)."""
    part = obs.loc[obs["tem_valor"], ["cod", "ano", "indicador", "valor", *COLUNAS_NIVEL]]
    for nivel, (coluna, _) in NIVEIS.items():
        total = (reg.loc[reg["nivel"] == nivel, ["territorio", "indicador", "ano", "valor"]]
                 .rename(columns={"territorio": coluna, "valor": f"total_{nivel}"}))
        part = part.merge(total, on=[coluna, "indicador", "ano"], how="left")
        part[f"part_{nivel}"] = (part["valor"] / part[f"total_{nivel}"]).where(part[f"total_{nivel}"] > 0)
    part["id"] = part["indicador"] + "|" + part["cod"] + "|" + part["ano"].astype(str)
    return part


def conferir(reg: pd.DataFrame, part: pd.DataFrame) -> None:
    print("\nBrasil, produção de leite (bilhões de litros) — compare com os comunicados da PPM:")
    br = reg[(reg["nivel"] == "brasil") & (reg["indicador"] == "producao_leite")].sort_values("ano")
    for r in br.itertuples():
        print(f"  {r.ano}: {r.valor / 1e6:.2f}  (cobertura {r.cobertura:.2%})")

    # só regiões com total > 0; com total zero a participação é indefinida (vazia)
    soma = part.groupby(["regiao_imediata_id", "indicador", "ano"])["part_imediata"].sum(min_count=1).dropna()
    print(f"\nMaior desvio da soma das participações (deve ser ~0): {(soma - 1).abs().max():.2e} "
          f"em {len(soma)} grupos com total > 0")

    jf = part[(part["cod"] == "3136702") & (part["indicador"] == "producao_leite") & (part["ano"] == 2023)]
    print("\nJuiz de Fora, leite 2023 — participação:")
    print(jf[["valor", "part_imediata", "part_intermediaria", "part_uf", "part_brasil"]].to_string(index=False))


CONSULTA_REGIONAL = """
    UNWIND $linhas AS l
    MATCH (t:{rotulo} {{codigo: l.territorio}})
    MATCH (a:Ano {{valor: l.ano}})
    MATCH (i:Indicador {{codigo: l.indicador}})
    MERGE (o:ObservacaoRegional {{id: l.id}})
      SET o.valor = l.valor, o.status = l.status, o.nivel = l.nivel, o.cobertura = l.cobertura,
          o.n_com_dado = l.n_com_dado, o.n_municipios = l.n_municipios, o.metodo = l.metodo
    MERGE (o)-[:NO_TERRITORIO]->(t)
    MERGE (o)-[:NO_ANO]->(a)
    MERGE (o)-[:DO_INDICADOR]->(i)
"""

CONSULTA_PARTICIPACAO = """
    UNWIND $linhas AS l
    MATCH (o:Observacao {id: l.id})
    SET o.part_imediata = l.part_imediata, o.part_intermediaria = l.part_intermediaria,
        o.part_uf = l.part_uf, o.part_brasil = l.part_brasil
"""


def carregar(regionais: pd.DataFrame, part: pd.DataFrame) -> None:
    load_dotenv(RAIZ / ".env")
    driver = GraphDatabase.driver(
        os.environ["NEO4J_URI"], auth=(os.environ["NEO4J_USER"], os.environ["NEO4J_PASSWORD"])
    )
    with driver.session() as s:
        s.run("CREATE CONSTRAINT pais_codigo IF NOT EXISTS FOR (n:Pais) REQUIRE n.codigo IS UNIQUE")
        s.run("CREATE CONSTRAINT observacaoregional_id IF NOT EXISTS "
              "FOR (n:ObservacaoRegional) REQUIRE n.id IS UNIQUE")
        s.run("""
            MERGE (p:Pais {codigo: 'BR'}) SET p.nome = 'Brasil'
            WITH p MATCH (u:UF) MERGE (u)-[:PERTENCE_A]->(p)
        """)

        colunas = ["id", "territorio", "ano", "indicador", "valor", "status", "nivel",
                   "cobertura", "n_com_dado", "n_municipios", "metodo"]
        for rotulo, grupo in regionais.groupby("rotulo"):
            consulta = CONSULTA_REGIONAL.format(rotulo=rotulo)
            for lote in lotes(para_registros(grupo.reindex(columns=colunas))):
                s.run(consulta, linhas=lote)
            print(f"  {rotulo}: {len(grupo)} observações regionais")

        registros = para_registros(part[["id", "part_imediata", "part_intermediaria", "part_uf", "part_brasil"]])
        for n, lote in enumerate(lotes(registros), start=1):
            s.run(CONSULTA_PARTICIPACAO, linhas=lote)
        print(f"  participações gravadas em {len(registros)} observações municipais")

        gravadas = s.run("MATCH (o:ObservacaoRegional) RETURN count(o) AS n").single()["n"]
    driver.close()
    situacao = "OK" if gravadas == len(regionais) else "ATENÇÃO: diferente do calculado!"
    print(f"\nObservações regionais no grafo: {gravadas} | calculadas: {len(regionais)} -> {situacao}")


def main() -> None:
    obs = preparar()
    reg = agregar(obs)
    regionais = pd.concat([reg, derivados_regionais(reg)], ignore_index=True)
    regionais["id"] = regionais["indicador"] + "|" + regionais["territorio"] + "|" + regionais["ano"].astype(str)

    print("Observações regionais por nível e status:")
    print(pd.crosstab(regionais["nivel"], regionais["status"]).to_string())

    part = participacoes(obs, reg)
    conferir(reg, part)
    regionais.to_csv(SAIDA, index=False, encoding="utf-8")
    print(f"\nSalvo em {SAIDA.relative_to(RAIZ)}. Carregando no grafo:")
    carregar(regionais, part)


if __name__ == "__main__":
    main()