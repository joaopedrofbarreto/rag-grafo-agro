"""Semana 3, passo 4: SEEG, casar os nomes de município com os códigos do IBGE.

O SEEG identifica o município só pelo texto "Nome (UF)". Este script:
  1. extrai o CH4 da fermentação entérica do gado de leite, somando os biomas;
  2. normaliza os nomes (sem acento, minúsculas, sem apóstrofo/hífen) e casa
     com o cadastro do IBGE pelo par (nome, UF);
  3. aplica as correções manuais de data/ref/correcoes_seeg.csv;
  4. lista o que não casou, com sugestões de nomes parecidos.

Saídas: data/silver/seeg_enterica_leite.csv e docs/relatorio_casamento_seeg.md
Uso:    python -m src.silver.seeg
"""
import difflib
import re
import unicodedata

import pandas as pd

from src.ingestao.comum import DATA_RAW, RAIZ

PASTA_SEEG = DATA_RAW / "seeg"
CORRECOES = RAIZ / "data" / "ref" / "correcoes_seeg.csv"
SAIDA = RAIZ / "data" / "silver" / "seeg_enterica_leite.csv"
RELATORIO = RAIZ / "docs" / "relatorio_casamento_seeg.md"
ANOS = [str(a) for a in range(2010, 2025)]
COLUNAS = ["Categoria emissora", "Produto ou sistema", "Gás", "Bioma", "Cidade", *ANOS]


def normalizar(nome) -> str:
    """'Olho-d'Água das Flores' -> 'olho d agua das flores'."""
    sem_acento = unicodedata.normalize("NFKD", str(nome)).encode("ascii", "ignore").decode()
    sem_pontuacao = re.sub(r"[-'’`.]", " ", sem_acento.lower())
    return " ".join(sem_pontuacao.split())


def extrair_seeg() -> pd.DataFrame:
    """CH4 entérico do gado de leite por município (biomas somados), 2010-2024."""
    partes = []
    for arquivo in sorted(PASTA_SEEG.glob("*/gases.csv")):
        print(f"  lendo {arquivo.parent.name}...")
        for bloco in pd.read_csv(arquivo, usecols=COLUNAS, encoding="utf-8", chunksize=200_000):
            filtro = (
                (bloco["Categoria emissora"] == "Fermentação entérica")
                & (bloco["Gás"] == "CH4 (t)")
                & bloco["Produto ou sistema"].str.contains("leite", case=False, na=False)
            )
            partes.append(bloco[filtro])
    df = pd.concat(partes, ignore_index=True)
    print(f"Linhas (município × bioma): {len(df)}; produto: {list(df['Produto ou sistema'].unique())}")

    # "Juiz de Fora (MG)" -> nome_seeg = "Juiz de Fora", uf = "MG"
    cidade = df["Cidade"].str.extract(r"^(?P<nome_seeg>.+) \((?P<uf>[A-Z]{2})\)$")
    fora_do_padrao = df.loc[cidade["uf"].isna(), "Cidade"].unique()
    if len(fora_do_padrao):
        print(f"ATENÇÃO: 'Cidade' fora do padrão 'Nome (UF)': {list(fora_do_padrao[:10])}")
    df = pd.concat([df, cidade], axis=1)

    # soma os biomas de cada município
    agregacao = {**{a: "sum" for a in ANOS}, "Bioma": "nunique"}
    por_municipio = df.groupby(["nome_seeg", "uf"]).agg(agregacao).reset_index()
    return por_municipio.rename(columns={"Bioma": "n_biomas"})


def carregar_cadastro() -> pd.DataFrame:
    """Cadastro do IBGE com nome normalizado; acha as colunas de nome e UF."""
    df = pd.read_csv(DATA_RAW / "localidades" / "municipios.csv", dtype=str)
    col_nome = next(c for c in df.columns if "nome" in c)
    col_uf = next(
        c for c in df.columns
        if df[c].notna().all() and df[c].str.fullmatch(r"[A-Z]{2}").all() and df[c].nunique() == 27
    )
    print(f"Cadastro: nome em '{col_nome}', UF em '{col_uf}'")
    cad = df[["municipio_id", col_nome, col_uf]].set_axis(["cod", "nome_ibge", "uf"], axis=1)
    cad["chave"] = cad["nome_ibge"].map(normalizar)

    repetidos = cad[cad.duplicated(["chave", "uf"], keep=False)]
    if len(repetidos):
        print(f"ATENÇÃO: nomes repetidos na mesma UF no cadastro:\n{repetidos}")
    return cad


def casar(seeg: pd.DataFrame, cad: pd.DataFrame) -> pd.DataFrame:
    seeg["chave"] = seeg["nome_seeg"].map(normalizar)
    m = seeg.merge(cad[["cod", "uf", "chave"]], on=["chave", "uf"], how="left")
    m["metodo"] = m["cod"].notna().map({True: "nome_normalizado", False: "nao_casou"})

    # correções manuais (cada uma com justificativa no CSV)
    if not CORRECOES.exists():
        CORRECOES.parent.mkdir(parents=True, exist_ok=True)
        CORRECOES.write_text("uf,nome_seeg,cod,justificativa\n", encoding="utf-8")
    for c in pd.read_csv(CORRECOES, dtype=str).itertuples():
        alvo = (m["uf"] == c.uf) & (m["nome_seeg"] == c.nome_seeg)
        m.loc[alvo, ["cod", "metodo"]] = [c.cod, "correcao_manual"]

    m["nome_ibge"] = m["cod"].map(cad.set_index("cod")["nome_ibge"])
    return m


def sugerir(linha, cad: pd.DataFrame) -> str:
    """Até 3 nomes parecidos na mesma UF, para ajudar na correção manual."""
    candidatos = cad[cad["uf"] == linha.uf]
    parecidos = difflib.get_close_matches(linha.chave, candidatos["chave"], n=3, cutoff=0.7)
    achados = candidatos[candidatos["chave"].isin(parecidos)]
    return "; ".join(f"{r.cod} {r.nome_ibge}" for r in achados.itertuples()) or "(nenhum)"


def tabela_md(df: pd.DataFrame) -> str:
    if df.empty:
        return "(nenhum)"
    cab = "| " + " | ".join(map(str, df.columns)) + " |"
    sep = "|" + "---|" * len(df.columns)
    corpo = ["| " + " | ".join(map(str, linha)) + " |" for linha in df.itertuples(index=False)]
    return "\n".join([cab, sep, *corpo])


def main() -> None:
    print("Extraindo o SEEG (leva alguns minutos):")
    seeg = extrair_seeg()
    cad = carregar_cadastro()
    m = casar(seeg, cad)

    nao_casou = m[m["cod"].isna()].copy()
    nao_casou["sugestoes"] = [sugerir(l, cad) for l in nao_casou.itertuples()]
    cod_repetido = m[m["cod"].notna() & m.duplicated("cod", keep=False)]
    sem_seeg = cad[~cad["cod"].isin(m["cod"])]

    resumo = m["metodo"].value_counts()
    print(f"\nMunicípios no SEEG: {len(m)}\n{resumo.to_string()}")
    print(f"\nNão casaram ({len(nao_casou)}):")
    print(nao_casou[["uf", "nome_seeg", "sugestoes"]].to_string(index=False))
    print(f"\nCódigo IBGE usado por mais de um nome do SEEG: {len(cod_repetido)}")
    print(f"Municípios do IBGE sem SEEG: {len(sem_seeg)} -> {list(sem_seeg['nome_ibge'] + ' (' + sem_seeg['uf'] + ')')[:15]}")

    # saída longa: uma linha por município × ano
    casados = m[m["cod"].notna()]
    longo = casados.melt(
        id_vars=["cod", "nome_seeg", "uf", "n_biomas", "metodo"],
        value_vars=ANOS, var_name="ano", value_name="ch4_t",
    )
    SAIDA.parent.mkdir(parents=True, exist_ok=True)
    longo.to_csv(SAIDA, index=False, encoding="utf-8")

    RELATORIO.write_text("\n\n".join([
        "# Casamento SEEG × IBGE (fermentação entérica, gado de leite)",
        f"Municípios no SEEG: {len(m)}. Por método:\n\n{tabela_md(resumo.reset_index())}",
        f"## Não casaram ({len(nao_casou)})\n\n{tabela_md(nao_casou[['uf', 'nome_seeg', 'sugestoes']])}",
        f"## Código usado por mais de um nome ({len(cod_repetido)})\n\n{tabela_md(cod_repetido[['cod', 'uf', 'nome_seeg']])}",
        f"## Municípios do IBGE sem SEEG ({len(sem_seeg)})\n\n{tabela_md(sem_seeg[['cod', 'nome_ibge', 'uf']])}",
    ]) + "\n", encoding="utf-8")
    print(f"\nSalvo: {SAIDA.relative_to(RAIZ)} ({len(longo)} linhas) e {RELATORIO.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()