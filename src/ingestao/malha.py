"""Ingestão da malha municipal do IBGE (API de Malhas v3), em GeoJSON.

Usada na semana 4 para calcular a vizinhança entre municípios (FAZ_FRONTEIRA).
A qualidade "intermediaria" é um meio-termo entre precisão e tamanho do arquivo.

Uso:
  python -m src.ingestao.malha
  python -m src.ingestao.malha --qualidade maxima --forcar
"""
import argparse
import json

import pandas as pd

from .comum import DATA_RAW, baixar_json, registrar

URL = (
    "https://servicodados.ibge.gov.br/api/v3/malhas/paises/BR"
    "?intrarregiao=municipio&formato=application/vnd.geo+json&qualidade={qualidade}"
)
PASTA = DATA_RAW / "malha"


def comparar_com_cadastro(codigos):
    """Mostra códigos da malha que não estão no cadastro e vice-versa."""
    cadastro = pd.read_csv(DATA_RAW / "localidades" / "municipios.csv", dtype=str)
    ids = set(cadastro["municipio_id"])
    so_malha = sorted(set(codigos) - ids)
    so_cadastro = sorted(ids - set(codigos))
    print(f"  na malha e fora do cadastro: {len(so_malha)} {so_malha[:10]}")
    print(f"  no cadastro e fora da malha: {len(so_cadastro)} {so_cadastro[:10]}")


def baixar(qualidade, forcar):
    destino = PASTA / f"municipios_{qualidade}.geojson"
    if destino.exists() and not forcar:
        print(f"{destino.name} já existe, pulando (use --forcar para baixar de novo)")
        return

    url = URL.format(qualidade=qualidade)
    print(f"Baixando a malha ({qualidade})... pode levar um ou dois minutos")
    geo = baixar_json(url)

    # gravação compacta: sem indentação, para o arquivo não ficar enorme
    destino.parent.mkdir(parents=True, exist_ok=True)
    with open(destino, "w", encoding="utf-8") as f:
        json.dump(geo, f, ensure_ascii=False, separators=(",", ":"))

    feicoes = geo["features"]
    codigos = [str(f["properties"]["codarea"]) for f in feicoes]
    tamanho_mb = destino.stat().st_size / 1e6
    print(f"  {len(feicoes)} feições, {tamanho_mb:.1f} MB")
    comparar_com_cadastro(codigos)

    registrar(
        destino,
        fonte="IBGE/API de Malhas v3",
        url=url,
        linhas=len(feicoes),
        obs=f"malha municipal, qualidade {qualidade}; código do município em properties.codarea",
    )


def main():
    parser = argparse.ArgumentParser(description="Ingestão da malha municipal (IBGE)")
    parser.add_argument("--qualidade", default="intermediaria",
                        choices=["minima", "intermediaria", "maxima"])
    parser.add_argument("--forcar", action="store_true", help="baixa de novo")
    args = parser.parse_args()
    baixar(args.qualidade, args.forcar)


if __name__ == "__main__":
    main()