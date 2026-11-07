"""Ingestão da PPM (Pesquisa da Pecuária Municipal) do IBGE via API do SIDRA.

Tabelas usadas, para todos os municípios:
  - 94   : vacas ordenhadas (cabeças)
  - 74   : produção de origem animal, só o produto "leite" (mil litros)
  - 3939 : efetivo dos rebanhos, só "bovino" (cabeças)

Uso:
  python -m src.ingestao.ppm --verificar               # mostra variáveis e categorias
  python -m src.ingestao.ppm                           # baixa 2010 a 2025
  python -m src.ingestao.ppm --inicio 2024 --fim 2024  # só um ano
  python -m src.ingestao.ppm --forcar                  # baixa de novo o que já existe
"""
import argparse

import pandas as pd

from .comum import DATA_RAW, baixar_json, registrar, salvar_json

API_SIDRA = "https://apisidra.ibge.gov.br/values"
API_METADADOS = "https://servicodados.ibge.gov.br/api/v3/agregados/{tabela}/metadados"

CONSULTAS = {
    "vacas_ordenhadas": {"tabela": 94, "variavel": 107, "classificacao": None},
    "producao_leite": {"tabela": 74, "variavel": 106, "classificacao": "c80/2682"},
    "efetivo_bovino": {"tabela": 3939, "variavel": 105, "classificacao": "c79/2670"},
}

PASTA = DATA_RAW / "ppm"

def verificar():
    """Mostra as variáveis e classificações de cada tabela para conferir os códigos."""
    for nome, cfg in CONSULTAS.items():
        url = API_METADADOS.format(tabela=cfg["tabela"])
        meta = baixar_json(url)
        salvar_json(meta, PASTA / "metadados" / f"tabela_{cfg['tabela']}.json")

        print(f"\n=== {nome}: tabela {cfg['tabela']} - {meta.get('nome')}")
        print(f"  períodos: {meta.get('periodicidade')}")

        print("  variáveis:")
        for v in meta.get("variaveis", []):
            marca = "  <== usada" if v["id"] == cfg["variavel"] else ""
            print(f"    {v['id']}: {v['nome']} ({v.get('unidade')}){marca}")

        for c in meta.get("classificacoes", []):
            print(f"  classificação c{c['id']}: {c['nome']}")
            for cat in c.get("categorias", [])[:30]:
                print(f"    {cat['id']}: {cat['nome']}")

    print(f"\nMetadados salvos em {PASTA / 'metadados'}")

def url_consulta(cfg, ano):
    """Monta a URL da API SIDRA para uma tabela e um ano, todos os municípios."""
    url = f"{API_SIDRA}/t/{cfg['tabela']}/n6/all/v/{cfg['variavel']}/p/{ano}"
    if cfg["classificacao"]:
        url += f"/{cfg['classificacao']}"
    return url


def baixar(inicio, fim, forcar):
    """Baixa cada tabela, ano a ano, e registra cada arquivo no manifesto."""
    for nome, cfg in CONSULTAS.items():
        print(f"\n== {nome} (tabela {cfg['tabela']})")
        for ano in range(inicio, fim + 1):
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
                fonte=f"IBGE/PPM tabela {cfg['tabela']}",
                url=url,
                linhas=len(df),
                obs="valores '-', '..', '...' e 'X' são códigos do IBGE, mantidos como vieram",
            )
            print(f"  {ano}: {len(df)} municípios")

def main():
    parser = argparse.ArgumentParser(description="Ingestão da PPM (IBGE/SIDRA)")
    parser.add_argument("--verificar", action="store_true",
                        help="só mostra os metadados das tabelas")
    parser.add_argument("--inicio", type=int, default=2010, help="primeiro ano (padrão 2010)")
    parser.add_argument("--fim", type=int, default=2025, help="último ano (padrão 2025)")
    parser.add_argument("--forcar", action="store_true",
                        help="baixa de novo arquivos que já existem")
    args = parser.parse_args()

    if args.verificar:
        verificar()
    else:
        baixar(args.inicio, args.fim, args.forcar)


if __name__ == "__main__":
    main()