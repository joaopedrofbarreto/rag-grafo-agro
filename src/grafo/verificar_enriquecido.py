"""Semana 4, passo 9: testes do grafo enriquecido e relatório (entrega da semana 4).

Duas partes:
  - testes de consistência: cada consulta procura um tipo de erro e deve devolver zero;
  - testes de propriedades: estabilidade dos hotspots e das bacias entre anos, cobertura dos
    grandes produtores, sensibilidade do hub ao peso, similaridade x geografia.
Gera docs/relatorio_grafo_enriquecido.md.

Uso: python -m src.grafo.verificar_enriquecido
"""
import sys
from datetime import date

import pandas as pd

from src.grafo.bacias import ANOS as ANOS_BACIA
from src.grafo.ficha import conectar, ficha
from src.grafo.similaridade import K
from src.ingestao.comum import RAIZ
from src.qualidade.buracos import tabela_md

RELATORIO = RAIZ / "docs" / "relatorio_grafo_enriquecido.md"
ROTULOS = ["Pais", "UF", "RegiaoIntermediaria", "RegiaoImediata", "Municipio", "Ano", "Indicador",
           "Formula", "Metrica", "Fonte", "Arquivo", "Observacao", "ObservacaoRegional", "BaciaLeiteira"]
SEM_VIZINHO_ESPERADO = ["Fernando de Noronha", "Ilhabela", "Boa Esperança do Norte"]
FICHAS = [("3136702", "Juiz de Fora"), ("4104907", "Castro"), ("3548807", "São Caetano do Sul")]

TESTES = [
    ("Derivada com valor sem exatamente 2 entradas (CALCULADA_DE)", """
        MATCH (o:Observacao {status: 'ok'})-[:DO_INDICADOR]->(:Indicador {tipo: 'derivado'})
        WHERE COUNT { (o)-[:CALCULADA_DE]->(:Observacao) } <> 2
        RETURN count(o) AS n"""),
    ("Derivada cujo valor não bate com a fórmula aplicada às entradas", """
        MATCH (o:Observacao {status: 'ok'})-[:CALCULADA_DE {papel: 'numerador'}]->(num:Observacao),
              (o)-[:CALCULADA_DE {papel: 'denominador'}]->(den:Observacao)
        WHERE abs(o.valor - num.valor * 1000 / den.valor) > 1e-6 * abs(o.valor) + 1e-9
        RETURN count(o) AS n"""),
    ("Derivada com valor calculada de entrada sem valor", """
        MATCH (o:Observacao {status: 'ok'})-[:CALCULADA_DE]->(e:Observacao)
        WHERE e.valor IS NULL
        RETURN count(DISTINCT o) AS n"""),
    ("Observação regional sem exatamente 1 território, 1 ano e 1 indicador", """
        MATCH (o:ObservacaoRegional)
        WITH o, COUNT { (o)-[:NO_TERRITORIO]->() } AS t, COUNT { (o)-[:NO_ANO]->(:Ano) } AS a,
             COUNT { (o)-[:DO_INDICADOR]->(:Indicador) } AS i
        WHERE t <> 1 OR a <> 1 OR i <> 1
        RETURN count(o) AS n"""),
    ("Total regional com cobertura fora de (0, 1]", """
        MATCH (o:ObservacaoRegional {status: 'ok'})
        WHERE o.cobertura IS NULL OR o.cobertura <= 0 OR o.cobertura > 1
        RETURN count(o) AS n"""),
    ("Total da região imediata diferente da soma dos municípios", """
        MATCH (r:ObservacaoRegional {nivel: 'imediata', status: 'ok'})-[:NO_TERRITORIO]->(ri:RegiaoImediata),
              (r)-[:NO_ANO]->(a:Ano), (r)-[:DO_INDICADOR]->(i:Indicador {tipo: 'medido'})
        MATCH (m:Municipio)-[:PERTENCE_A]->(ri)
        OPTIONAL MATCH (o:Observacao {id: i.codigo + '|' + m.codigo + '|' + toString(a.valor), status: 'ok'})
        WITH r, sum(o.valor) AS soma
        WHERE abs(r.valor - soma) > 1e-6 * abs(r.valor) + 1e-6
        RETURN count(r) AS n"""),
    ("Participações de uma região imediata que não somam 1", """
        MATCH (m:Municipio)-[:PERTENCE_A]->(ri:RegiaoImediata)
        MATCH (o:Observacao)-[:NO_TERRITORIO]->(m)
        WHERE o.part_imediata IS NOT NULL
        MATCH (o)-[:DO_INDICADOR]->(i:Indicador), (o)-[:NO_ANO]->(a:Ano)
        WITH ri, i, a, sum(o.part_imediata) AS soma
        WHERE abs(soma - 1) > 1e-9
        RETURN count(*) AS n"""),
    ("Fronteira em laço ou duplicada", """
        MATCH (a:Municipio)-[r:FAZ_FRONTEIRA]-(b:Municipio)
        WITH a, b, count(r) AS c
        WHERE a = b OR c > 1
        RETURN count(*) AS n"""),
    ("Município sem vizinho além dos esperados (ilhas e fora da malha)", """
        MATCH (m:Municipio)
        WHERE NOT (m)-[:FAZ_FRONTEIRA]-() AND NOT m.nome IN $sem_vizinho
        RETURN count(m) AS n"""),
    ("Município em mais de uma bacia no mesmo ano", """
        MATCH (m:Municipio)-[:PERTENCE_A_BACIA]->(b:BaciaLeiteira)
        WITH m, b.ano AS ano, count(b) AS c
        WHERE c > 1
        RETURN count(*) AS n"""),
    ("Bacia sem exatamente 1 hub, ou com hub fora da bacia", """
        MATCH (b:BaciaLeiteira)
        WITH b, COUNT { (b)-[:TEM_HUB]->() } AS hubs,
             COUNT { (b)-[:TEM_HUB]->(:Municipio)-[:PERTENCE_A_BACIA]->(b) } AS hub_dentro
        WHERE hubs <> 1 OR hub_dentro <> 1
        RETURN count(b) AS n"""),
    ("Hub que não tem a maior centralidade da bacia", """
        MATCH (b:BaciaLeiteira)-[:TEM_HUB]->(:Municipio)-[rh:PERTENCE_A_BACIA]->(b)
        MATCH (:Municipio)-[r:PERTENCE_A_BACIA]->(b)
        WITH b, rh, max(r.pagerank) AS maior
        WHERE rh.pagerank < maior
        RETURN count(b) AS n"""),
    ("Membro de bacia que não é hotspot no ano", """
        MATCH (m:Municipio)-[r:PERTENCE_A_BACIA]->(b:BaciaLeiteira)
        MATCH (o:Observacao {id: 'producao_leite|' + m.codigo + '|' + toString(b.ano)})
        WHERE o.hotspot IS NULL OR o.hotspot = false
        RETURN count(r) AS n"""),
    ("Similaridade em laço ou fora de (0, 1]", """
        MATCH (a:Municipio)-[s:SEMELHANTE_A]->(b:Municipio)
        WHERE a = b OR s.similaridade <= 0 OR s.similaridade > 1
        RETURN count(s) AS n"""),
    ("Município com perfil sem exatamente K parecidos", """
        MATCH (m:Municipio)
        WHERE m.perfil IS NOT NULL AND COUNT { (m)-[:SEMELHANTE_A]->() } <> $k
        RETURN count(m) AS n"""),
    ("Observação atípica com posição no ranking", """
        MATCH (o:Observacao {atipico: true})
        WHERE o.rank_brasil IS NOT NULL
        RETURN count(o) AS n"""),
    ("Posição no ranking maior que o total", """
        MATCH (o:Observacao)
        WHERE o.rank_imediata > o.total_imediata OR o.rank_uf > o.total_uf OR o.rank_brasil > o.total_brasil
        RETURN count(o) AS n"""),
    ("Indicador e ano cujo 1º do Brasil não é o maior valor", """
        MATCH (o:Observacao)-[:DO_INDICADOR]->(i:Indicador), (o)-[:NO_ANO]->(a:Ano)
        WHERE o.rank_brasil IS NOT NULL
        WITH i, a, max(o.valor) AS maior,
             collect(CASE WHEN o.rank_brasil = 1 THEN o.valor END) AS primeiros
        WHERE size(primeiros) = 0 OR any(v IN primeiros WHERE v < maior)
        RETURN count(*) AS n"""),
    ("Indicador sem definição ou sem sinônimos", """
        MATCH (i:Indicador)
        WHERE i.definicao IS NULL OR i.sinonimos IS NULL OR size(i.sinonimos) = 0
        RETURN count(i) AS n"""),
    ("Métrica sem método ou sem localização no grafo", """
        MATCH (m:Metrica) WHERE m.metodo IS NULL OR m.onde IS NULL
        RETURN count(m) AS n"""),
]


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a | b else 1.0


def estabilidade_hotspots(s) -> pd.DataFrame:
    dados = pd.DataFrame(s.run("""
        MATCH (o:Observacao)-[:DO_INDICADOR]->(:Indicador {codigo: 'producao_leite'})
        WHERE o.hotspot = true
        MATCH (o)-[:NO_TERRITORIO]->(m:Municipio), (o)-[:NO_ANO]->(a:Ano)
        RETURN a.valor AS ano, m.codigo AS cod
    """).data())
    conj = {ano: set(g["cod"]) for ano, g in dados.groupby("ano")}
    pares = list(zip(ANOS_BACIA, ANOS_BACIA[1:])) + [(ANOS_BACIA[0], ANOS_BACIA[-1])]
    return pd.DataFrame([(f"{a} × {b}", len(conj[a]), len(conj[b]), round(jaccard(conj[a], conj[b]), 3))
                         for a, b in pares], columns=["anos", "hotspots_1", "hotspots_2", "jaccard"])


def estabilidade_bacias(s) -> tuple[pd.DataFrame, str]:
    membros = pd.DataFrame(s.run("""
        MATCH (m:Municipio)-[r:PERTENCE_A_BACIA]->(b:BaciaLeiteira)
        RETURN b.ano AS ano, b.id AS bacia, b.nome AS nome, m.codigo AS cod, r.e_hub AS e_hub
    """).data())
    linhas = []
    for a, b in zip(ANOS_BACIA, ANOS_BACIA[1:]):
        antes = {k: set(g["cod"]) for k, g in membros[membros["ano"] == a].groupby("bacia")}
        depois = {k: set(g["cod"]) for k, g in membros[membros["ano"] == b].groupby("bacia")}
        melhor = [max((jaccard(d, x) for x in antes.values()), default=0) for d in depois.values()]
        hubs_b = set(membros[(membros["ano"] == b) & membros["e_hub"]]["cod"])
        membros_a = set(membros[membros["ano"] == a]["cod"])
        hubs_a = set(membros[(membros["ano"] == a) & membros["e_hub"]]["cod"])
        linhas.append((f"{a} → {b}", len(depois), round(pd.Series(melhor).median(), 3),
                       f"{len(hubs_b & membros_a)}/{len(hubs_b)}", f"{len(hubs_b & hubs_a)}/{len(hubs_b)}"))
    tabela = pd.DataFrame(linhas, columns=["anos", "bacias", "jaccard_mediano_melhor_par",
                                           "hubs_ja_em_bacia_antes", "hubs_que_ja_eram_hub"])
    return tabela, "Jaccard do melhor par: para cada bacia do ano seguinte, a bacia mais parecida do ano anterior."


def cobertura_grandes(s, ano=2025, top=50) -> tuple[str, pd.DataFrame]:
    dados = pd.DataFrame(s.run("""
        MATCH (o:Observacao)-[:DO_INDICADOR]->(:Indicador {codigo: 'producao_leite'}),
              (o)-[:NO_ANO]->(:Ano {valor: $ano}), (o)-[:NO_TERRITORIO]->(m:Municipio)
        WHERE o.rank_brasil <= $top
        OPTIONAL MATCH (m)-[:PERTENCE_A_BACIA]->(b:BaciaLeiteira {ano: $ano})
        RETURN o.rank_brasil AS rank, m.nome + ' (' + m.uf_sigla + ')' AS municipio, b.nome AS bacia
        ORDER BY rank
    """, ano=ano, top=top).data())
    dentro = dados["bacia"].notna().sum()
    return f"{dentro} dos {len(dados)} maiores produtores de {ano} estão em alguma bacia.", dados.head(15)


def sensibilidade_hub(s, ano=2025) -> tuple[str, pd.DataFrame]:
    hot = [r["cod"] for r in s.run("""
        MATCH (o:Observacao)-[:DO_INDICADOR]->(:Indicador {codigo: 'producao_leite'}),
              (o)-[:NO_ANO]->(:Ano {valor: $ano}), (o)-[:NO_TERRITORIO]->(m:Municipio)
        WHERE o.hotspot = true RETURN m.codigo AS cod
    """, ano=ano)]
    nome = "sensibilidade_vacas"
    s.run("CALL gds.graph.drop($nome, false) YIELD graphName RETURN graphName", nome=nome)
    s.run("""
        MATCH (a:Municipio)-[:FAZ_FRONTEIRA]->(b:Municipio)
        WHERE a.codigo IN $hot AND b.codigo IN $hot
        MATCH (va:Observacao {id: 'vacas_ordenhadas|' + a.codigo + '|' + toString($ano)})
        MATCH (vb:Observacao {id: 'vacas_ordenhadas|' + b.codigo + '|' + toString($ano)})
        WITH a, b, coalesce(va.valor, 0) AS x, coalesce(vb.valor, 0) AS y
        WITH gds.graph.project($nome, a, b, {relationshipProperties: {peso: sqrt(x * y)}},
                               {undirectedRelationshipTypes: ['*']}) AS g
        RETURN g.nodeCount AS nos
    """, nome=nome, hot=hot, ano=ano)
    pr = pd.DataFrame(s.run("""
        CALL gds.pageRank.stream($nome, {relationshipWeightProperty: 'peso'}) YIELD nodeId, score
        RETURN gds.util.asNode(nodeId).codigo AS cod, score AS pr_vacas
    """, nome=nome).data())
    s.run("CALL gds.graph.drop($nome, false) YIELD graphName RETURN graphName", nome=nome)

    membros = pd.DataFrame(s.run("""
        MATCH (m:Municipio)-[r:PERTENCE_A_BACIA]->(b:BaciaLeiteira {ano: $ano})
        RETURN b.nome AS bacia, m.codigo AS cod, m.nome AS municipio, r.e_hub AS e_hub
    """, ano=ano).data()).merge(pr, on="cod", how="left")
    hub_leite = membros[membros["e_hub"]].set_index("bacia")["municipio"]
    hub_vacas = membros.sort_values("pr_vacas", ascending=False).groupby("bacia").first()["municipio"]
    comp = pd.DataFrame({"hub_peso_leite": hub_leite, "hub_peso_vacas": hub_vacas}).reset_index()
    iguais = (comp["hub_peso_leite"] == comp["hub_peso_vacas"]).sum()
    return (f"Em {iguais} de {len(comp)} bacias de {ano} o hub é o mesmo com peso pelo leite ou pelas vacas.",
            comp[comp["hub_peso_leite"] != comp["hub_peso_vacas"]])


def similaridade_geografia(s) -> str:
    r = s.run("""
        MATCH (a:Municipio)-[:SEMELHANTE_A]->(b:Municipio)
        RETURN count(*) AS total,
               sum(CASE WHEN (a)-[:FAZ_FRONTEIRA]-(b) THEN 1 ELSE 0 END) AS vizinhos,
               sum(CASE WHEN a.uf_sigla = b.uf_sigla THEN 1 ELSE 0 END) AS mesma_uf
    """).single()
    return (f"Dos {r['total']} pares parecidos, {r['vizinhos'] / r['total']:.1%} são vizinhos e "
            f"{r['mesma_uf'] / r['total']:.1%} são da mesma UF: a similaridade não é só geografia.")


def main():
    driver = conectar()
    with driver.session() as s:
        nos = pd.DataFrame([(r, s.run(f"MATCH (n:{r}) RETURN count(n) AS n").single()["n"]) for r in ROTULOS],
                           columns=["rótulo", "nós"])
        arestas = pd.DataFrame(s.run("MATCH ()-[r]->() RETURN type(r) AS aresta, count(r) AS n "
                                     "ORDER BY aresta").data())

        print("Testes de consistência (devem dar zero):")
        resultados = []
        for nome, consulta in TESTES:
            n = s.run(consulta, sem_vizinho=SEM_VIZINHO_ESPERADO, k=K).single()["n"]
            resultados.append((nome, n, "passou" if n == 0 else "FALHOU"))
            print(f"  [{'ok' if n == 0 else 'FALHOU'}] {nome}: {n}")
        testes = pd.DataFrame(resultados, columns=["teste", "problemas", "resultado"])

        print("\nPropriedades:")
        hot = estabilidade_hotspots(s)
        print(hot.to_string(index=False))
        bac, nota_bac = estabilidade_bacias(s)
        print(bac.to_string(index=False))
        frase_top, top = cobertura_grandes(s)
        print(frase_top)
        frase_sens, mudancas = sensibilidade_hub(s)
        print(frase_sens)
        frase_sim = similaridade_geografia(s)
        print(frase_sim)

        bacias_2025 = pd.DataFrame(s.run("""
            MATCH (b:BaciaLeiteira {ano: 2025})-[:TEM_HUB]->(h:Municipio)
            RETURN b.nome AS bacia, b.n_municipios AS municipios,
                   round(b.leite_total / 1e6, 2) AS leite_bi_litros,
                   round(100 * b.participacao_brasil, 1) AS pct_brasil, b.ufs AS ufs,
                   h.nome + ' (' + h.uf_sigla + ')' AS hub
            ORDER BY b.leite_total DESC
        """).data())
        fichas = []
        for cod, _ in FICHAS:
            fichas += ficha(s, cod, 2024) + [""]
    driver.close()

    passou = (testes["problemas"] == 0).all()
    RELATORIO.write_text("\n\n".join([
        "# Relatório do grafo enriquecido (semana 4)",
        f"Gerado em {date.today():%d/%m/%Y} por `src/grafo/verificar_enriquecido.py`, consultando o Neo4j. "
        "Os testes do grafo base continuam em `docs/relatorio_cobertura.md` (`src/grafo/verificar.py`).",
        "## Tamanho do grafo", tabela_md(nos), tabela_md(arestas),
        "## Testes de consistência",
        "Cada teste procura um tipo de erro; zero significa que o grafo passou.", tabela_md(testes),
        "## Propriedades",
        "### Estabilidade dos hotspots de leite (Jaccard entre os conjuntos)", tabela_md(hot),
        "### Estabilidade das bacias e dos hubs", nota_bac, tabela_md(bac),
        "### Os maiores produtores estão nas bacias?", frase_top, tabela_md(top),
        "### Sensibilidade do hub ao peso (leite × vacas ordenhadas)", frase_sens,
        "Bacias em que o hub muda:", tabela_md(mudancas),
        "### Similaridade × geografia", frase_sim,
        "## Bacias leiteiras de 2025", tabela_md(bacias_2025),
        "## Fichas de exemplo (2024)", "\n".join(fichas),
    ]) + "\n", encoding="utf-8")

    print(f"\n{'TODOS OS TESTES PASSARAM' if passou else 'HÁ TESTES COM FALHA'}")
    print(f"Relatório: {RELATORIO.relative_to(RAIZ)}")
    sys.exit(0 if passou else 1)


if __name__ == "__main__":
    main()