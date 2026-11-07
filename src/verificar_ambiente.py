"""Confere se o ambiente está pronto: Neo4j no ar e acesso ao LLM.

Uso:
  python -m src.verificar_ambiente
"""
import os

from dotenv import load_dotenv

load_dotenv()

def checar_neo4j() -> bool:
    from neo4j import GraphDatabase

    uri = os.getenv("NEO4J_URI", "bolt://localhost:7687")
    usuario = os.getenv("NEO4J_USER", "neo4j")
    senha = os.getenv("NEO4J_PASSWORD")

    try:
        with GraphDatabase.driver(uri, auth=(usuario, senha)) as driver:
            driver.verify_connectivity()
            with driver.session() as sessao:
                registro = sessao.run(
                    "CALL dbms.components() YIELD versions RETURN versions[0] AS versao"
                ).single()
        print(f"[ok] Neo4j {registro['versao']} respondendo em {uri}")
        return True
    except Exception as erro:
        print(f"[falhou] Neo4j em {uri}: {erro}")
        return False

def checar_llm() -> bool:
    from openai import OpenAI

    if not os.getenv("OPENAI_API_KEY"):
        print("[falhou] OPENAI_API_KEY não definida no .env")
        return False

    modelo = os.getenv("LLM_MODELO", "gpt-4o-mini")
    try:
        cliente = OpenAI(base_url=os.getenv("OPENAI_BASE_URL") or None)
        resposta = cliente.chat.completions.create(
            model=modelo,
            messages=[{"role": "user", "content": "Responda só: ok"}],
            max_tokens=5,
        )
        texto = resposta.choices[0].message.content
        print(f"[ok] LLM {modelo} respondeu: {texto!r}")
        return True
    except Exception as erro:
        print(f"[falhou] LLM {modelo}: {erro}")
        return False


if __name__ == "__main__":
    resultados = [checar_neo4j(), checar_llm()]
    if all(resultados):
        print("\nAmbiente pronto.")
    else:
        print("\nCorrija os itens marcados como [falhou].")