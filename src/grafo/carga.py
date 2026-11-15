"""Semana 3, passo 5: carga do grafo base no Neo4j.

Carrega, nesta ordem (tudo com MERGE, então dá para rodar de novo sem duplicar):
  1. restrições de unicidade (uma por rótulo, na chave do esquema);
  2. território: Municipio -> RegiaoImediata -> RegiaoIntermediaria -> UF;
  3. anos, fontes, indicadores e fórmulas;
  4. arquivos do manifesto, ligados às fontes;
  5. observações da camada silver, em lotes.

Uso:
  python -m src.grafo.carga            # tudo
  python -m src.grafo.carga --sem-obs  # só a estrutura (rápido, para testar)
"""
import argparse
import json
import os
import time

import pandas as pd
from dotenv import load_dotenv
from neo4j import GraphDatabase

from src.ingestao.comum import DATA_RAW, MANIFESTO, RAIZ
from src.silver.seeg import normalizar

SILVER = RAIZ / "data" / "silver" / "observacoes.csv"
LOTE = 20_000
ANOS = list(range(2010, 2026))

RESTRICOES = [
    ("UF", "codigo"), ("RegiaoIntermediaria", "codigo"), ("RegiaoImediata", "codigo"),
    ("Municipio", "codigo"), ("Ano", "valor"), ("Indicador", "codigo"), ("Formula", "codigo"),
    ("Fonte", "codigo"), ("Arquivo", "caminho"), ("Observacao", "id"),
]

SIDRA = "https://sidra.ibge.gov.br/tabela/"
# (código, texto da coluna "fonte" na silver, instituição, descrição, url)
FONTES = [
    ("ibge_ppm_94", "IBGE/PPM tabela 94", "IBGE", "Pesquisa da Pecuária Municipal, tabela 94: vacas ordenhadas", SIDRA + "94"),
    ("ibge_ppm_74", "IBGE/PPM tabela 74", "IBGE", "Pesquisa da Pecuária Municipal, tabela 74: produção de origem animal (leite)", SIDRA + "74"),
    ("ibge_ppm_3939", "IBGE/PPM tabela 3939", "IBGE", "Pesquisa da Pecuária Municipal, tabela 3939: efetivo dos rebanhos (bovino)", SIDRA + "3939"),
    ("ibge_censo2010_1378", "IBGE/Censo 2010 tabela 1378", "IBGE", "Censo Demográfico 2010, tabela 1378: população residente", SIDRA + "1378"),
    ("ibge_estimativas_6579", "IBGE/Estimativas tabela 6579", "IBGE", "Estimativas de população, tabela 6579", SIDRA + "6579"),
    ("ibge_censo2022_4709", "IBGE/Censo 2022 tabela 4709", "IBGE", "Censo Demográfico 2022, tabela 4709: população residente", SIDRA + "4709"),
    ("ibge_area_1301", "IBGE tabela 1301", "IBGE", "Tabela 1301: área e densidade demográfica (2010)", SIDRA + "1301"),
    ("ibge_pib_5938", "IBGE/PIB dos Municípios tabela 5938", "IBGE", "PIB dos Municípios, tabela 5938 (referência 2010)", SIDRA + "5938"),
    ("seeg_13", "SEEG 13 - Observatório do Clima", "Observatório do Clima", "SEEG 13, dados por município (CSV por cidades)", "https://seeg.eco.br/dados/"),
]
FONTE_POR_TEXTO = {texto: codigo for codigo, texto, *_ in FONTES}

# (código, nome, unidade, tipo, fontes, definição)
INDICADORES = [
    ("vacas_ordenhadas", "Vacas ordenhadas", "cabeças", "medido", ["ibge_ppm_94"],
     "Número de vacas ordenhadas no município durante o ano de referência."),
    ("producao_leite", "Produção de leite", "mil litros", "medido", ["ibge_ppm_74"],
     "Quantidade de leite de vaca produzida no município no ano de referência."),
    ("efetivo_bovino", "Efetivo de bovinos", "cabeças", "medido", ["ibge_ppm_3939"],
     "Rebanho bovino existente no município em 31 de dezembro do ano de referência."),
    ("emissao_enterica_leite", "Emissão de CH4 por fermentação entérica do gado de leite", "t CH4", "medido", ["seeg_13"],
     "Metano emitido pela digestão do gado de leite, estimado pelo SEEG, somando os biomas do município."),
    ("populacao", "População residente", "pessoas", "medido",
     ["ibge_censo2010_1378", "ibge_estimativas_6579", "ibge_censo2022_4709"],
     "População residente: Censo em 2010 e 2022, estimativa do IBGE nos demais anos."),
    ("area", "Área territorial", "km²", "medido", ["ibge_area_1301"],
     "Área total do município, referência 2010."),
    ("pib", "PIB a preços correntes", "mil reais", "medido", ["ibge_pib_5938"],
     "Produto interno bruto do município a preços correntes."),
    ("vab_total", "Valor adicionado bruto total", "mil reais", "medido", ["ibge_pib_5938"],
     "Valor adicionado bruto a preços correntes, todas as atividades."),
    ("vab_agropecuaria", "Valor adicionado bruto da agropecuária", "mil reais", "medido", ["ibge_pib_5938"],
     "Valor adicionado bruto a preços correntes da agropecuária."),
    ("produtividade_leite", "Produtividade por vaca ordenhada", "litros por vaca por ano", "derivado", [],
     "Produção de leite dividida pelo número de vacas ordenhadas."),
    ("emissao_por_litro", "Emissão entérica por litro de leite", "g CH4 por litro", "derivado", [],
     "Metano entérico do gado de leite dividido pela produção de leite."),
]

FORMULAS = [
    {"codigo": "f_produtividade", "derivado": "produtividade_leite",
     "expressao": "producao_leite * 1000 / vacas_ordenhadas", "descricao": "mil litros -> litros",
     "usa": [{"indicador": "producao_leite", "papel": "numerador"},
             {"indicador": "vacas_ordenhadas", "papel": "denominador"}]},
    {"codigo": "f_emissao_por_litro", "derivado": "emissao_por_litro",
     "expressao": "emissao_enterica_leite * 1000 / producao_leite",
     "descricao": "t -> g e mil litros -> litros: t x 10^6 / (mil L x 10^3)",
     "usa": [{"indicador": "emissao_enterica_leite", "papel": "numerador"},
             {"indicador": "producao_leite", "papel": "denominador"}]},
]

STATUS_GRAFO = {"valor": "ok", "zero": "ok"}  # demais status passam como estão


def lotes(registros, tamanho=LOTE):
    for i in range(0, len(registros), tamanho):
        yield registros[i:i + tamanho]


def para_registros(df: pd.DataFrame) -> list[dict]:
    """DataFrame -> lista de dicionários, trocando NaN por None (o Neo4j não aceita NaN)."""
    return df.astype(object).where(df.notna(), None).to_dict("records")


def criar_restricoes(s):
    for rotulo, chave in RESTRICOES:
        s.run(f"CREATE CONSTRAINT {rotulo.lower()}_{chave} IF NOT EXISTS "
              f"FOR (n:{rotulo}) REQUIRE n.{chave} IS UNIQUE")
    print(f"Restrições: {len(RESTRICOES)}")


def carregar_territorio(s):
    df = pd.read_csv(DATA_RAW / "localidades" / "municipios.csv", dtype=str)
    df["nome_normalizado"] = df["municipio_nome"].map(normalizar)
    s.run("""
        UNWIND $linhas AS l
        MERGE (uf:UF {codigo: l.uf_id}) SET uf.sigla = l.uf_sigla, uf.nome = l.uf_nome
        MERGE (ri:RegiaoIntermediaria {codigo: l.regiao_intermediaria_id}) SET ri.nome = l.regiao_intermediaria_nome
        MERGE (rm:RegiaoImediata {codigo: l.regiao_imediata_id}) SET rm.nome = l.regiao_imediata_nome
        MERGE (m:Municipio {codigo: l.municipio_id})
          SET m.nome = l.municipio_nome, m.nome_normalizado = l.nome_normalizado, m.uf_sigla = l.uf_sigla
        MERGE (m)-[:PERTENCE_A]->(rm)
        MERGE (rm)-[:PERTENCE_A]->(ri)
        MERGE (ri)-[:PERTENCE_A]->(uf)
    """, linhas=para_registros(df))
    print(f"Território: {len(df)} municípios")


def carregar_catalogo(s):
    s.run("UNWIND $anos AS a MERGE (:Ano {valor: a})", anos=ANOS)

    fontes = [{"codigo": c, "instituicao": i, "descricao": d, "url": u} for c, _, i, d, u in FONTES]
    s.run("UNWIND $fontes AS x MERGE (f:Fonte {codigo: x.codigo}) SET f += x", fontes=fontes)

    indicadores = [{"codigo": c, "nome": n, "unidade": u, "tipo": t, "fontes": f, "definicao": d}
                   for c, n, u, t, f, d in INDICADORES]
    s.run("""
        UNWIND $inds AS x
        MERGE (i:Indicador {codigo: x.codigo})
          SET i.nome = x.nome, i.unidade = x.unidade, i.tipo = x.tipo, i.definicao = x.definicao
        WITH i, x
        UNWIND x.fontes AS fc
        MATCH (f:Fonte {codigo: fc})
        MERGE (i)-[:PUBLICADO_POR]->(f)
    """, inds=indicadores)

    s.run("""
        UNWIND $formulas AS x
        MERGE (f:Formula {codigo: x.codigo}) SET f.expressao = x.expressao, f.descricao = x.descricao
        WITH f, x
        MATCH (d:Indicador {codigo: x.derivado})
        MERGE (d)-[:CALCULADO_POR]->(f)
        WITH f, x
        UNWIND x.usa AS u
        MATCH (i:Indicador {codigo: u.indicador})
        MERGE (f)-[r:USA]->(i) SET r.papel = u.papel
    """, formulas=FORMULAS)
    print(f"Catálogo: {len(ANOS)} anos, {len(FONTES)} fontes, {len(INDICADORES)} indicadores, {len(FORMULAS)} fórmulas")


def carregar_arquivos(s, obs: pd.DataFrame):
    manifesto = json.loads(MANIFESTO.read_text(encoding="utf-8"))
    pares = obs.dropna(subset=["arquivo"])[["arquivo", "fonte"]].drop_duplicates()
    registros = []
    for p in pares.itertuples():
        info = manifesto.get(p.arquivo, {})
        if not info:
            print(f"  ATENÇÃO: {p.arquivo} não está no manifesto")
        registros.append({
            "caminho": p.arquivo, "fonte": FONTE_POR_TEXTO[p.fonte],
            "sha256": info.get("sha256"), "coletado_em": info.get("coletado_em"), "linhas": info.get("linhas"),
        })
    s.run("""
        UNWIND $arqs AS x
        MERGE (a:Arquivo {caminho: x.caminho})
          SET a.sha256 = x.sha256, a.coletado_em = x.coletado_em, a.linhas = x.linhas
        WITH a, x
        MATCH (f:Fonte {codigo: x.fonte})
        MERGE (a)-[:DA_FONTE]->(f)
    """, arqs=registros)
    print(f"Arquivos: {len(registros)}")


def carregar_observacoes(s, obs: pd.DataFrame):
    obs = obs.assign(
        id=obs["indicador"] + "|" + obs["cod"] + "|" + obs["ano"].astype(str),
        status=obs["status"].replace(STATUS_GRAFO),
    ).rename(columns={"valor_bruto": "codigo_original"})
    registros = para_registros(
        obs[["id", "cod", "ano", "indicador", "valor", "status", "motivo", "codigo_original", "arquivo"]]
    )
    consulta = """
        UNWIND $linhas AS l
        MATCH (m:Municipio {codigo: l.cod})
        MATCH (a:Ano {valor: l.ano})
        MATCH (i:Indicador {codigo: l.indicador})
        MERGE (o:Observacao {id: l.id})
          SET o.valor = l.valor, o.status = l.status, o.motivo = l.motivo,
              o.codigo_original = l.codigo_original
        MERGE (o)-[:NO_TERRITORIO]->(m)
        MERGE (o)-[:NO_ANO]->(a)
        MERGE (o)-[:DO_INDICADOR]->(i)
        WITH o, l WHERE l.arquivo IS NOT NULL
        MATCH (arq:Arquivo {caminho: l.arquivo})
        MERGE (o)-[:VEM_DE]->(arq)
    """
    inicio = time.time()
    for n, lote in enumerate(lotes(registros), start=1):
        s.run(consulta, linhas=lote)
        print(f"  lote {n}: {min(n * LOTE, len(registros))}/{len(registros)} ({time.time() - inicio:.0f}s)")


def conferir(s):
    print("\nContagem de nós:")
    for rotulo, _ in RESTRICOES:
        n = s.run(f"MATCH (n:{rotulo}) RETURN count(n) AS n").single()["n"]
        print(f"  {rotulo}: {n}")
    print("\nJuiz de Fora, 2023:")
    resultado = s.run("""
        MATCH (o:Observacao)-[:NO_TERRITORIO]->(:Municipio {codigo: '3136702'}),
              (o)-[:NO_ANO]->(:Ano {valor: 2023}),
              (o)-[:DO_INDICADOR]->(i:Indicador)
        OPTIONAL MATCH (o)-[:VEM_DE]->(:Arquivo)-[:DA_FONTE]->(f:Fonte)
        RETURN i.codigo AS indicador, o.valor AS valor, i.unidade AS unidade,
               o.status AS status, f.codigo AS fonte
        ORDER BY indicador
    """)
    for r in resultado:
        print(f"  {r['indicador']}: {r['valor']} {r['unidade']} [{r['status']}] {r['fonte']}")

def validar(obs: pd.DataFrame):
    """Interrompe antes da carga se a silver tiver código sem nó no catálogo.
    No Cypher, um MATCH que não encontra o nó descarta a linha sem avisar."""
    indicadores = set(obs["indicador"]) - {c for c, *_ in INDICADORES}
    fontes = set(obs["fonte"]) - set(FONTE_POR_TEXTO)
    if indicadores or fontes:
        raise SystemExit(f"Códigos sem nó no catálogo: indicadores {indicadores}, fontes {fontes}")

def main():
    parser = argparse.ArgumentParser(description="Carga do grafo base no Neo4j")
    parser.add_argument("--sem-obs", action="store_true", help="carrega só a estrutura")
    args = parser.parse_args()

    load_dotenv(RAIZ / ".env")
    driver = GraphDatabase.driver(
        os.environ["NEO4J_URI"], auth=(os.environ["NEO4J_USER"], os.environ["NEO4J_PASSWORD"])
    )
    obs = pd.read_csv(SILVER, dtype={"cod": str, "valor_bruto": str, "motivo": str})
    validar(obs)

    with driver.session() as s:
        criar_restricoes(s)
        carregar_territorio(s)
        carregar_catalogo(s)
        carregar_arquivos(s, obs)
        if not args.sem_obs:
            print(f"Observações: {len(obs)} em lotes de {LOTE} (leva alguns minutos)")
            carregar_observacoes(s, obs)
        conferir(s)
        gravadas = s.run("MATCH (o:Observacao) RETURN count(o) AS n").single()["n"]
        situacao = "OK" if gravadas == len(obs) else "ATENÇÃO: diferente da silver!"
        print(f"\nObservações no grafo: {gravadas} | na silver: {len(obs)} -> {situacao}")
    driver.close()

if __name__ == "__main__":
    main()