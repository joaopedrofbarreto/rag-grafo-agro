"""Ficha de um município: tudo o que o grafo sabe sobre ele num ano.

Serve para conferir o grafo com qualquer cidade do Brasil e adianta a recuperação do
subgrafo da semana 5 (é o contexto que o LLM vai receber).

Uso: python -m src.grafo.ficha "Castro" PR
     python -m src.grafo.ficha "Juiz de Fora" MG --ano 2023
"""
import argparse
import os

from dotenv import load_dotenv
from neo4j import GraphDatabase

from src.grafo.bacias import ANOS as ANOS_BACIA
from src.ingestao.comum import RAIZ
from src.silver.seeg import normalizar

ACHAR = "MATCH (m:Municipio {nome_normalizado: $nome, uf_sigla: $uf}) RETURN m.codigo AS cod"
TERRITORIO = """
    MATCH (m:Municipio {codigo: $cod})-[:PERTENCE_A]->(ri:RegiaoImediata)
          -[:PERTENCE_A]->(rint:RegiaoIntermediaria)-[:PERTENCE_A]->(uf:UF)
    RETURN m.nome AS municipio, uf.sigla AS uf, ri.nome AS imediata, rint.nome AS intermediaria
"""
INDICADORES = """
    MATCH (:Municipio {codigo: $cod})<-[:NO_TERRITORIO]-(o:Observacao)-[:NO_ANO]->(:Ano {valor: $ano})
    MATCH (o)-[:DO_INDICADOR]->(i:Indicador)
    RETURN i.codigo AS indicador, i.unidade AS unidade, o.valor AS valor, o.status AS status,
           o.motivo AS motivo, o.rank_uf AS rank_uf, o.total_uf AS total_uf,
           o.percentil_brasil AS pct_br, o.variacao_anual AS var, o.tendencia_classe AS tend,
           o.atipico AS atipico, o.motivo_atipico AS motivo_atipico
    ORDER BY indicador
"""
BACIA = """
    MATCH (:Municipio {codigo: $cod})-[r:PERTENCE_A_BACIA]->(b:BaciaLeiteira {ano: $ano})
    OPTIONAL MATCH (b)-[:TEM_HUB]->(h:Municipio)
    RETURN b.nome AS bacia, b.n_municipios AS n, r.rank_na_bacia AS posicao, h.nome AS hub
"""
HOTSPOT = "MATCH (o:Observacao {id: $id}) RETURN o.hotspot_z AS z"
VIZINHOS = """
    MATCH (:Municipio {codigo: $cod})-[f:FAZ_FRONTEIRA]-(v:Municipio)
    RETURN v.nome AS nome, v.uf_sigla AS uf ORDER BY f.fronteira_km DESC
"""
SEMELHANTES = """
    MATCH (:Municipio {codigo: $cod})-[s:SEMELHANTE_A]->(x:Municipio)
    RETURN x.nome AS nome, x.uf_sigla AS uf, s.similaridade AS sim ORDER BY s.rank
"""


def br(v, casas=2) -> str:
    """Número no formato brasileiro: 1.234,56."""
    return f"{v:,.{casas}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def ficha(s, cod: str, ano: int) -> list[str]:
    t = s.run(TERRITORIO, cod=cod).single()
    linhas = [f"### {t['municipio']} ({t['uf']}), {ano}",
              f"Região imediata: {t['imediata']}; região intermediária: {t['intermediaria']}.", ""]

    for r in s.run(INDICADORES, cod=cod, ano=ano):
        if r["status"] == "ok":
            txt = f"- **{r['indicador']}**: {br(r['valor'])} {r['unidade']}"
            if r["rank_uf"] is not None:
                txt += f"; {r['rank_uf']}º de {r['total_uf']} na UF; percentil {br(r['pct_br'], 1)} no Brasil"
            if r["var"] is not None:
                txt += f"; variação anual {r['var']:+.1%}"
            if r["tend"]:
                txt += f"; tendência de 5 anos {r['tend']}"
            if r["atipico"]:
                txt += f" [ATÍPICO: {r['motivo_atipico']}]"
        else:
            motivo = f", {r['motivo']}" if r["motivo"] else ""
            txt = f"- **{r['indicador']}**: sem valor ({r['status']}{motivo})"
        linhas.append(txt)

    ano_b = max([a for a in ANOS_BACIA if a <= ano], default=ANOS_BACIA[0])
    b = s.run(BACIA, cod=cod, ano=ano_b).single()
    z = s.run(HOTSPOT, id=f"producao_leite|{cod}|{ano_b}").single()
    z_txt = f"z = {br(z['z'])}" if z and z["z"] is not None else "z indisponível"
    if b:
        linhas.append(f"\nBacia leiteira ({ano_b}): {b['bacia']}, {b['posicao']}º em centralidade "
                      f"de {b['n']} municípios; hub: {b['hub']} ({z_txt}).")
    else:
        linhas.append(f"\nBacia leiteira ({ano_b}): fora de bacia ({z_txt}).")

    vizinhos = [f"{r['nome']} ({r['uf']})" for r in s.run(VIZINHOS, cod=cod)]
    linhas.append(f"Vizinhos ({len(vizinhos)}): {', '.join(vizinhos) or 'nenhum'}.")
    parecidos = [f"{r['nome']} ({r['uf']}, {br(r['sim'])})" for r in s.run(SEMELHANTES, cod=cod)]
    linhas.append(f"Perfil parecido com: {', '.join(parecidos) or 'sem perfil completo'}.")
    return linhas


def conectar():
    load_dotenv(RAIZ / ".env")
    return GraphDatabase.driver(
        os.environ["NEO4J_URI"], auth=(os.environ["NEO4J_USER"], os.environ["NEO4J_PASSWORD"])
    )


def main():
    parser = argparse.ArgumentParser(description="Ficha de um município no grafo")
    parser.add_argument("nome")
    parser.add_argument("uf")
    parser.add_argument("--ano", type=int, default=2024)
    args = parser.parse_args()

    driver = conectar()
    with driver.session() as s:
        achado = s.run(ACHAR, nome=normalizar(args.nome), uf=args.uf.upper()).single()
        if not achado:
            raise SystemExit(f"Município não encontrado: {args.nome} ({args.uf})")
        print("\n".join(ficha(s, achado["cod"], args.ano)))
    driver.close()


if __name__ == "__main__":
    main()