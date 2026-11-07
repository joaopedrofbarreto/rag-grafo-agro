"""Ingestão da base municipal do SEEG 13 (arquivos gases.csv por UF).

O SEEG não tem API: os arquivos são baixados à mão de seeg.eco.br/dados
("CSV por cidades") e organizados em uma pasta por UF. Este script copia
os arquivos para data/raw/seeg/, registra no manifesto e gera um relatório
dos tipos de animal na fermentação entérica.

Uso:
  python -m src.ingestao.seeg C:\\Users\\User\\Downloads\\seeg_gases
  python -m src.ingestao.seeg C:\\Users\\User\\Downloads\\seeg_gases --forcar
"""
import argparse
import shutil
from collections import Counter
from pathlib import Path

import pandas as pd

from .comum import DATA_RAW, RAIZ, registrar

PASTA = DATA_RAW / "seeg"
RELATORIO = RAIZ / "docs" / "relatorio_seeg_fermentacao_enterica.txt"
FONTE = "SEEG - Observatório do Clima (OC), 2024/v13"
URL = "https://seeg.eco.br/dados/ (CSV por cidades, baixado manualmente)"

COLUNAS = ["Categoria emissora", "Produto ou sistema", "Detalhamento", "Gás", "Cidade"]

def contar_linhas(arquivo):
    """Conta as linhas de dados de um CSV, sem o cabeçalho, lendo linha a linha."""
    with open(arquivo, encoding="utf-8") as f:
        return sum(1 for _ in f) - 1


def copiar(origem, forcar):
    """Copia o CSV de cada pasta de UF para data/raw/seeg/<UF>/gases.csv."""
    copiados = []
    for pasta_uf in sorted(p for p in origem.iterdir() if p.is_dir()):
        arquivos = list(pasta_uf.glob("*.csv"))
        if len(arquivos) != 1:
            print(f"  {pasta_uf.name}: esperava 1 CSV, achei {len(arquivos)}; pulando")
            continue

        original = arquivos[0]
        destino = PASTA / pasta_uf.name / "gases.csv"
        ja_existe = destino.exists() and destino.stat().st_size == original.stat().st_size

        if ja_existe and not forcar:
            print(f"  {pasta_uf.name}: já copiado, pulando")
        else:
            destino.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(original, destino)
            linhas = contar_linhas(destino)
            obs = "NA = Não Alocado (documentação do SEEG)" if pasta_uf.name == "NA" else ""
            registrar(destino, fonte=FONTE, url=URL, linhas=linhas, obs=obs)
            print(f"  {pasta_uf.name}: copiado ({linhas} linhas)")

        copiados.append(destino)
    return copiados

def analisar(arquivos):
    """Conta, em todas as UFs, os tipos de animal da fermentação entérica (CH4)."""
    produtos = Counter()
    linhas_por_uf = {}

    for arquivo in arquivos:
        uf = arquivo.parent.name
        total = 0
        blocos = pd.read_csv(arquivo, usecols=COLUNAS, encoding="utf-8", chunksize=200_000)
        for bloco in blocos:
            enterica = bloco[
                (bloco["Categoria emissora"] == "Fermentação entérica")
                & (bloco["Gás"] == "CH4 (t)")
            ]
            total += len(enterica)
            produtos.update(zip(enterica["Produto ou sistema"], enterica["Detalhamento"]))
        linhas_por_uf[uf] = total
        print(f"  {uf}: {total} linhas de fermentação entérica (CH4)")

    return produtos, linhas_por_uf

def escrever_relatorio(produtos, linhas_por_uf):
    """Grava em docs/ a resposta: a fermentação entérica separa o gado de leite?"""
    tem_leite = [p for p in produtos if "leite" in str(p[0]).lower()]

    texto = ["Relatório: fermentação entérica (CH4) no SEEG 13 municipal", ""]
    texto.append("Linhas por UF:")
    texto += [f"  {uf}: {n}" for uf, n in sorted(linhas_por_uf.items())]
    texto.append("")
    texto.append("Tipos em 'Produto ou sistema' (com 'Detalhamento') e número de linhas:")
    texto += [f"  {p} / {d}: {n}" for (p, d), n in produtos.most_common()]
    texto.append("")
    if tem_leite:
        texto.append(f"RESPOSTA: a base separa o gado de leite: {tem_leite}")
    else:
        texto.append("RESPOSTA: nenhum tipo com 'leite'; a fermentação entérica não separa o gado de leite.")

    RELATORIO.parent.mkdir(parents=True, exist_ok=True)
    RELATORIO.write_text("\n".join(texto), encoding="utf-8")
    print("\n" + "\n".join(texto))

def main():
    parser = argparse.ArgumentParser(description="Ingestão do SEEG 13 municipal")
    parser.add_argument("origem", type=Path, help="pasta com uma subpasta por UF")
    parser.add_argument("--forcar", action="store_true", help="copia de novo os arquivos")
    args = parser.parse_args()

    print("Copiando arquivos:")
    arquivos = copiar(args.origem, args.forcar)
    print(f"\nAnalisando {len(arquivos)} arquivos (pode levar alguns minutos):")
    produtos, linhas_por_uf = analisar(arquivos)
    escrever_relatorio(produtos, linhas_por_uf)


if __name__ == "__main__":
    main()