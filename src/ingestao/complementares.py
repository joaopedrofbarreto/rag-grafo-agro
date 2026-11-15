"""Ingestão das fontes complementares do IBGE via API do SIDRA.

Servem para enriquecer o grafo, não para tapar buracos da PPM:
  - 6579 : população residente estimada (não existe em 2010, 2022 e 2023)
  - 1378 : população residente do Censo 2010 (categoria Total nas 4 classificações)
  - 4709 : população residente do Censo 2022
  - 1301 : área territorial (só existe 2010)
  - 5938 : PIB, VAB total e VAB da agropecuária (até 2023)

Uso:
  python -m src.ingestao.complementares --verificar   # confere variáveis e anos
  python -m src.ingestao.complementares               # baixa tudo
  python -m src.ingestao.complementares --so pib      # só uma consulta
  python -m src.ingestao.complementares --forcar      # baixa de novo o que já existe
"""
import argparse

import pandas as pd

from .comum import DATA_RAW, baixar_json, registrar, salvar_json
from .ppm import API_METADADOS, url_consulta

API_PERIODOS = "https://servicodados.ibge.gov.br/api/v3/agregados/{tabela}/periodos"

# o IBGE não publica estimativa em ano de Censo (2010, 2022) e não publicou 2023
ANOS_ESTIMATIVA = [a for a in range(2010, 2026) if a not in (2010, 2022, 2023)]

CONSULTAS = {
    "populacao_estimada": {
        "tabela": 6579, "variavel": "9324", "classificacao": None,
        "anos": ANOS_ESTIMATIVA,
    },
    "populacao_censo_2010": {
        "tabela": 1378, "variavel": "93",
        # categoria 0 = Total em situação, sexo, idade e condição no domicílio
        "classificacao": "c1/0/c2/0/c287/0/c455/0",
        "anos": [2010],
    },
    "populacao_censo_2022": {
        "tabela": 4709, "variavel": "93", "classificacao": None,
        "anos": [2022],
    },
    "area": {
        "tabela": 1301, "variavel": "615", "classificacao": None,
        "anos": [2010],
    },
    "pib": {
        # 37 = PIB; 498 = VAB total; 513 = VAB da agropecuária
        "tabela": 5938, "variavel": "37,498,513", "classificacao": None,
        "anos": list(range(2010, 2024)),
    },
}

PASTA = DATA_RAW / "complementares"


def verificar(nomes):
    """Confere se as variáveis existem e se os anos pedidos estão na tabela."""
    for nome in nomes:
        cfg = CONSULTAS[nome]
        meta = baixar_json(API_METADADOS.format(tabela=cfg["tabela"]))
        salvar_json(meta, PASTA / "metadados" / f"tabela_{cfg['tabela']}.json")
        periodos = {int(p["id"]) for p in baixar_json(API_PERIODOS.format(tabela=cfg["tabela"]))}

        print(f"\n=== {nome}: tabela {cfg['tabela']} - {meta.get('nome')}")
        existentes = {v["id"]: v for v in meta.get("variaveis", [])}
        for vid in map(int, cfg["variavel"].split(",")):
            v = existentes.get(vid)
            if v:
                print(f"  variável {vid}: {v['nome']} ({v.get('unidade')})")
            else:
                print(f"  ERRO: variável {vid} não existe nesta tabela")

        faltam = sorted(set(cfg["anos"]) - periodos)
        situacao = f"FALTAM na tabela: {faltam}" if faltam else "todos disponíveis"
        print(f"  anos pedidos: {len(cfg['anos'])} ({cfg['anos'][0]} a {cfg['anos'][-1]}); {situacao}")


def baixar(nomes, forcar):
    """Baixa cada consulta, ano a ano, e registra cada arquivo no manifesto."""
    for nome in nomes:
        cfg = CONSULTAS[nome]
        print(f"\n== {nome} (tabela {cfg['tabela']})")
        for ano in cfg["anos"]:
            destino_json = PASTA / nome / f"{ano}.json"
            destino_csv = PASTA / nome / f"{ano}.csv"

            if destino_csv.exists() and not forcar:
                print(f"  {ano}: já existe, pulando")
                continue

            url = url_consulta(cfg, ano)
            dados = baixar_json(url)
            if not isinstance(dados, list) or len(dados) < 2:
                print(f"  {ano}: sem dados (resposta: {str(dados)[:120]})")
                continue

            cabecalho, linhas = dados[0], dados[1:]
            salvar_json(dados, destino_json)

            df = pd.DataFrame(linhas).rename(columns=cabecalho)
            df.to_csv(destino_csv, index=False, encoding="utf-8")

            registrar(
                destino_csv,
                fonte=f"IBGE/SIDRA tabela {cfg['tabela']}",
                url=url,
                linhas=len(df),
                obs="valores '-', '..', '...' e 'X' são códigos do IBGE, mantidos como vieram",
            )
            print(f"  {ano}: {len(df)} linhas")


def main():
    parser = argparse.ArgumentParser(description="Ingestão das fontes complementares (IBGE/SIDRA)")
    parser.add_argument("--verificar", action="store_true", help="só confere variáveis e anos")
    parser.add_argument("--so", choices=CONSULTAS, help="roda só uma consulta")
    parser.add_argument("--forcar", action="store_true", help="baixa de novo arquivos que já existem")
    args = parser.parse_args()

    nomes = [args.so] if args.so else list(CONSULTAS)
    if args.verificar:
        verificar(nomes)
    else:
        baixar(nomes, args.forcar)


if __name__ == "__main__":
    main()