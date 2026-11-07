"""Ingestão da PPM (Pesquisa da Pecuária Municipal) do IBGE via API do SIDRA.

Tabelas usadas, para todos os municípios:
  - 94   : vacas ordenhadas (cabeças)
  - 74   : produção de origem animal, só o produto "leite" (mil litros)
  - 3939 : efetivo dos rebanhos, só "bovino" (cabeças)

Uso:
  python -m src.ingestao.ppm --verificar   # mostra variáveis e categorias de cada tabela
"""
import argparse

from .comum import DATA_RAW, baixar_json, salvar_json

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

def main():
    parser = argparse.ArgumentParser(description="Ingestão da PPM (IBGE/SIDRA)")
    parser.add_argument("--verificar", action="store_true",
                        help="só mostra os metadados das tabelas")
    args = parser.parse_args()

    if args.verificar:
        verificar()
    else:
        print("O download entra na etapa 6. Por enquanto, use --verificar.")


if __name__ == "__main__":
    main()