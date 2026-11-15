"""Semana 3, passo 1: medir os buracos da PPM.

Para cada indicador e ano, classifica cada município do cadastro do IBGE em:
valor, zero, não disponível, sigilo, não se aplica, outro ou ausente da tabela.
Gera docs/relatorio_buracos.md (resumo) e docs/buracos_detalhe.csv (caso a caso).

Uso: python -m src.qualidade.buracos
"""
from datetime import date

import pandas as pd

from src.ingestao.comum import RAIZ, DATA_RAW

PASTA_PPM = DATA_RAW / "ppm"
INDICADORES = ["vacas_ordenhadas", "producao_leite", "efetivo_bovino"]
SAIDA_MD = RAIZ / "docs" / "relatorio_buracos.md"
SAIDA_CSV = RAIZ / "docs" / "buracos_detalhe.csv"

# Símbolos especiais usados pelo IBGE nas tabelas do SIDRA
SIMBOLOS = {
    "-": "zero",               # zero absoluto (não é arredondamento)
    "...": "nao_disponivel",   # dado numérico não disponível
    "..": "nao_se_aplica",     # não se aplica dado numérico
    "X": "sigilo",             # omitido para não identificar o informante
}
ORDEM = ["valor", "zero", "nao_disponivel", "sigilo", "nao_se_aplica", "outro", "ausente"]
OK = {"valor", "zero"}  # situações que NÃO são buraco


def classificar(valor) -> str:
    """Diz em que situação está um valor do SIDRA."""
    v = str(valor).strip()
    if v in SIMBOLOS:
        return SIMBOLOS[v]
    try:
        float(v)
        return "valor"
    except ValueError:
        return "outro"  # algo inesperado: vai aparecer no relatório


def carregar_municipios() -> pd.DataFrame:
    """Cadastro de referência: todos os municípios da API de Localidades."""
    arquivo = next(DATA_RAW.rglob("municipios.csv"))
    df = pd.read_csv(arquivo, dtype=str)
    # a coluna do código é a que tem 7 dígitos em todas as linhas
    col_cod = next(
        c for c in df.columns
        if df[c].notna().all() and df[c].str.fullmatch(r"\d{7}").all()
    )
    col_nome = next((c for c in df.columns if "nome" in c), col_cod)
    print(f"Referência: {arquivo.relative_to(RAIZ)}, {len(df)} municípios (código em '{col_cod}')")
    return df[[col_cod, col_nome]].set_axis(["cod", "nome"], axis=1)


def medir(ref: pd.DataFrame) -> pd.DataFrame:
    """Uma linha por município × indicador × ano, com a situação do dado."""
    partes = []
    for ind in INDICADORES:
        arquivos = sorted((PASTA_PPM / ind).glob("*.csv"))
        for arq in arquivos:
            ano = int(arq.stem)
            df = pd.read_csv(arq, dtype=str)
            df = df.rename(columns={"Município (Código)": "cod", "Valor": "valor"})[["cod", "valor"]]

            # checagens de sanidade
            dup = df["cod"].duplicated().sum()
            extras = set(df["cod"]) - set(ref["cod"])
            if dup or extras:
                print(f"  ATENÇÃO {ind} {ano}: {dup} duplicados; fora do cadastro: {sorted(extras)}")

            df["situacao"] = df["valor"].map(classificar)

            # municípios do cadastro que nem aparecem na tabela
            ausentes = ref.loc[~ref["cod"].isin(df["cod"]), ["cod"]].assign(valor=None, situacao="ausente")

            partes.append(pd.concat([df, ausentes], ignore_index=True).assign(indicador=ind, ano=ano))
        print(f"{ind}: {len(arquivos)} anos lidos")
    return pd.concat(partes, ignore_index=True)


def resumir(base: pd.DataFrame) -> pd.DataFrame:
    """Contagem de cada situação por indicador e ano."""
    tab = (
        base.groupby(["indicador", "ano"])["situacao"].value_counts()
        .unstack(fill_value=0)
        .reindex(columns=ORDEM, fill_value=0)
    )
    tab["completude_%"] = (100 * tab[["valor", "zero"]].sum(axis=1) / tab[ORDEM].sum(axis=1)).round(2)
    return tab.reset_index()


def casos(base: pd.DataFrame, ref: pd.DataFrame) -> pd.DataFrame:
    """Cada município × indicador × situação com buraco, e em quais anos."""
    prob = base[~base["situacao"].isin(OK)]
    agrup = (
        prob.groupby(["cod", "indicador", "situacao"])["ano"]
        .agg(lambda a: f"{min(a)}–{max(a)} ({len(a)} anos)")
        .reset_index(name="anos")
    )
    return agrup.merge(ref, on="cod", how="left")[["cod", "nome", "indicador", "situacao", "anos"]]


def tabela_md(df: pd.DataFrame) -> str:
    """Converte um DataFrame numa tabela markdown (sem depender de outra biblioteca)."""
    cab = "| " + " | ".join(map(str, df.columns)) + " |"
    sep = "|" + "---|" * len(df.columns)
    corpo = ["| " + " | ".join(map(str, linha)) + " |" for linha in df.itertuples(index=False)]
    return "\n".join([cab, sep, *corpo])


def escrever_relatorio(resumo: pd.DataFrame, det: pd.DataFrame) -> None:
    partes = [
        "# Relatório de buracos da PPM",
        f"Gerado em {date.today():%d/%m/%Y} por `src/qualidade/buracos.py`.",
        "Referência: cadastro de municípios da API de Localidades do IBGE.",
        "Legenda: `zero` é o símbolo `-` do SIDRA (zero absoluto, dado real); "
        "`nao_disponivel` é `...`; `sigilo` é `X`; `nao_se_aplica` é `..`; "
        "`ausente` é município do cadastro que não aparece na tabela.",
    ]
    for ind in INDICADORES:
        t = resumo[resumo["indicador"] == ind].drop(columns="indicador")
        partes += [f"## {ind}", tabela_md(t)]
    partes += [
        "## Casos com buraco",
        f"{len(det)} combinações município × indicador × situação. "
        f"Detalhe por ano em `{SAIDA_CSV.name}`.",
        tabela_md(det),
    ]
    SAIDA_MD.write_text("\n\n".join(partes) + "\n", encoding="utf-8")


def main() -> None:
    ref = carregar_municipios()
    base = medir(ref)
    resumo = resumir(base)
    det = casos(base, ref)

    SAIDA_CSV.parent.mkdir(exist_ok=True)
    (base[~base["situacao"].isin(OK)]
        .merge(ref, on="cod", how="left")
        .to_csv(SAIDA_CSV, index=False, encoding="utf-8"))
    escrever_relatorio(resumo, det)

    print("\nTotal por indicador (somando os 16 anos):")
    print(resumo.groupby("indicador")[ORDEM].sum().to_string())
    print(f"\nCasos com buraco: {len(det)}")
    print(det.to_string(index=False, max_rows=30))
    print(f"\nRelatório: {SAIDA_MD.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()