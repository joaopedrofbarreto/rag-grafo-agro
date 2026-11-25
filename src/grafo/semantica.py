"""Semana 4, passo 8: semântica dos indicadores e registro dos métodos.

Lê data/ref/catalogo.json (curado à mão) e grava no grafo:
  - nos nós Indicador: definição, metodologia, periodicidade, limitações,
    confiabilidade e sinônimos;
  - nós Metrica, um por métrica calculada no projeto, com método, onde fica no grafo,
    interpretação e referência, ligados aos indicadores por APLICADA_A.

Uso: python -m src.grafo.semantica
"""
import json
import os

from dotenv import load_dotenv
from neo4j import GraphDatabase

from src.ingestao.comum import RAIZ

CATALOGO = RAIZ / "data" / "ref" / "catalogo.json"
CAMPOS = ["definicao", "metodologia", "periodicidade", "limitacoes", "confiabilidade", "sinonimos"]


def main():
    catalogo = json.loads(CATALOGO.read_text(encoding="utf-8-sig"))
    indicadores = [{"codigo": c, **v} for c, v in catalogo["indicadores"].items()]

    load_dotenv(RAIZ / ".env")
    driver = GraphDatabase.driver(
        os.environ["NEO4J_URI"], auth=(os.environ["NEO4J_USER"], os.environ["NEO4J_PASSWORD"])
    )
    with driver.session() as s:
        no_grafo = {r["c"] for r in s.run("MATCH (i:Indicador) RETURN i.codigo AS c")}
        faltam = no_grafo - set(catalogo["indicadores"])
        sobram = set(catalogo["indicadores"]) - no_grafo
        if faltam or sobram:
            raise SystemExit(f"Catálogo e grafo não batem: sem descrição {faltam}; fora do grafo {sobram}")

        s.run("""
            UNWIND $inds AS x
            MATCH (i:Indicador {codigo: x.codigo})
            SET i.definicao = x.definicao, i.metodologia = x.metodologia,
                i.periodicidade = x.periodicidade, i.limitacoes = x.limitacoes,
                i.confiabilidade = x.confiabilidade, i.sinonimos = x.sinonimos
        """, inds=indicadores)

        s.run("CREATE CONSTRAINT metrica_codigo IF NOT EXISTS FOR (n:Metrica) REQUIRE n.codigo IS UNIQUE")
        s.run("MATCH (m:Metrica) DETACH DELETE m")
        s.run("""
            UNWIND $metricas AS x
            MERGE (m:Metrica {codigo: x.codigo})
              SET m.nome = x.nome, m.onde = x.onde, m.metodo = x.metodo,
                  m.interpretacao = x.interpretacao, m.referencia = x.referencia
            WITH m, x
            MATCH (i:Indicador)
            WHERE x.indicadores = 'todos'
               OR (x.indicadores = 'medidos' AND i.tipo = 'medido')
               OR (x.indicadores = 'derivados' AND i.tipo = 'derivado')
               OR i.codigo = x.indicadores
            MERGE (m)-[:APLICADA_A]->(i)
        """, metricas=catalogo["metricas"])

        print("Indicadores:")
        for r in s.run("""
            MATCH (i:Indicador)
            OPTIONAL MATCH (m:Metrica)-[:APLICADA_A]->(i)
            RETURN i.codigo AS indicador, i.confiabilidade AS confiabilidade,
                   size(i.sinonimos) AS sinonimos, count(m) AS metricas
            ORDER BY indicador
        """):
            print(f"  {r['indicador']:24} confiabilidade={r['confiabilidade']:20} "
                  f"sinônimos={r['sinonimos']}  métricas={r['metricas']}")
        n = s.run("MATCH (m:Metrica) RETURN count(m) AS n").single()["n"]
        print(f"\nMétricas registradas: {n}")
    driver.close()


if __name__ == "__main__":
    main()