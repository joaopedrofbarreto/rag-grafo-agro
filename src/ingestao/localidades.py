"""Ingestão da malha territorial do IBGE (API de Localidades).

Gera uma tabela plana com município, região imediata, região
intermediária e UF, que vira a hierarquia PERTENCE_A do grafo.

Uso:
  python -m src.ingestao.localidades
"""
import pandas as pd

from .comum import DATA_RAW, baixar_json, registrar, salvar_json

URL = "https://servicodados.ibge.gov.br/api/v1/localidades/municipios"
PASTA = DATA_RAW / "localidades"

def pegar(d, *chaves):
    """Navega em dicionários aninhados sem quebrar quando um nível vem vazio.

    Exemplo: pegar(m, "regiao-imediata", "nome")
    """
    for chave in chaves:
        if not isinstance(d, dict):
            return None
        d = d.get(chave)
    return d

def main():
    dados = baixar_json(URL)
    salvar_json(dados, PASTA / "municipios.json")

    linhas = []
    for m in dados:
        imediata = m.get("regiao-imediata")
        intermediaria = pegar(imediata, "regiao-intermediaria")
        uf = pegar(intermediaria, "UF") or pegar(m, "microrregiao", "mesorregiao", "UF")

        linhas.append({
            "municipio_id": m.get("id"),
            "municipio_nome": m.get("nome"),
            "regiao_imediata_id": pegar(imediata, "id"),
            "regiao_imediata_nome": pegar(imediata, "nome"),
            "regiao_intermediaria_id": pegar(intermediaria, "id"),
            "regiao_intermediaria_nome": pegar(intermediaria, "nome"),
            "uf_id": pegar(uf, "id"),
            "uf_sigla": pegar(uf, "sigla"),
            "uf_nome": pegar(uf, "nome"),
        })

    df = pd.DataFrame(linhas)
    destino = PASTA / "municipios.csv"
    df.to_csv(destino, index=False, encoding="utf-8")
    registrar(destino, fonte="IBGE/API de Localidades", url=URL, linhas=len(df))

    print(f"{len(df)} municípios salvos em {destino}")
    print(f"{df['regiao_imediata_id'].nunique()} regiões imediatas, "
          f"{df['regiao_intermediaria_id'].nunique()} intermediárias, "
          f"{df['uf_sigla'].nunique()} UFs")

    sem_uf = df["uf_sigla"].isna().sum()
    if sem_uf:
        print(f"ATENÇÃO: {sem_uf} municípios sem UF; confira no JSON bruto")


if __name__ == "__main__":
    main()