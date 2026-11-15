"""Semana 3, passo 1b: explicar os buracos da PPM.

Cada buraco ("..." ou ausente) recebe uma explicação, na ordem:
  - buraco_real: só alguns indicadores faltam naquele município e ano;
  - sem_dado_no_ano: nenhum dos três indicadores tem dado naquele ano;
  - sem_producao_leite: vacas "..." no ano em que o leite é zero absoluto;
  - ausente_da_tabela: o município nem aparece na tabela;
  - municipio_nao_existia: ano anterior à instalação do município.
Cada regra sobrescreve as anteriores. Gera docs/buracos_classificados.csv.

Uso: python -m src.qualidade.diagnostico_buracos
"""
import pandas as pd

from src.ingestao.comum import RAIZ
from src.qualidade.buracos import OK, carregar_municipios, medir

SAIDA = RAIZ / "docs" / "buracos_classificados.csv"
INSTALACOES = RAIZ / "data" / "ref" / "municipios_instalados.csv"

# os 2 primeiros dígitos do código IBGE do município são a UF
UFS = {
    "11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO",
    "21": "MA", "22": "PI", "23": "CE", "24": "RN", "25": "PB", "26": "PE", "27": "AL",
    "28": "SE", "29": "BA", "31": "MG", "32": "ES", "33": "RJ", "35": "SP", "41": "PR",
    "42": "SC", "43": "RS", "50": "MS", "51": "MT", "52": "GO", "53": "DF",
}


def carregar_instalacoes() -> dict:
    """Ano de instalação dos municípios criados depois de 2010 (fonte: IBGE)."""
    df = pd.read_csv(INSTALACOES, dtype={"cod": str})
    return dict(zip(df["cod"], df["ano_instalacao"]))


def classificar_buracos(base: pd.DataFrame):
    instalacao = carregar_instalacoes()

    # tabela (município, ano) × indicador com a situação de cada um
    piv = base.set_index(["cod", "ano", "indicador"])["situacao"].unstack()
    leite_zero = piv.index[piv["producao_leite"] == "zero"]
    sem_nada = piv.index[(~piv.isin(OK)).all(axis=1)]  # nenhum indicador com dado

    buracos = base[~base["situacao"].isin(OK)].copy()
    chave = pd.MultiIndex.from_frame(buracos[["cod", "ano"]])

    buracos["explicacao"] = "buraco_real"
    buracos.loc[chave.isin(sem_nada), "explicacao"] = "sem_dado_no_ano"
    eh_vacas = buracos["indicador"] == "vacas_ordenhadas"
    buracos.loc[eh_vacas & chave.isin(leite_zero), "explicacao"] = "sem_producao_leite"
    buracos.loc[buracos["situacao"] == "ausente", "explicacao"] = "ausente_da_tabela"
    ano_inst = buracos["cod"].map(instalacao).fillna(0)  # 0 = já existia em 2010
    buracos.loc[buracos["ano"] < ano_inst, "explicacao"] = "municipio_nao_existia"

    buracos["uf"] = buracos["cod"].str[:2].map(UFS)
    return buracos, piv


def main() -> None:
    ref = carregar_municipios()
    base = medir(ref)
    buracos, piv = classificar_buracos(base)
    buracos.merge(ref, on="cod", how="left").to_csv(SAIDA, index=False, encoding="utf-8")

    print("\n1) Vacas (linhas) × leite (colunas), mesmo município e ano:")
    print(pd.crosstab(piv["vacas_ordenhadas"], piv["producao_leite"]).to_string())

    print("\n2) Buracos por explicação e indicador:")
    print(pd.crosstab(buracos["explicacao"], buracos["indicador"], margins=True).to_string())

    print("\n3) Explicação por UF (só o que não é 'não existia' nem 'ausente'):")
    resto = buracos[buracos["explicacao"].isin(["buraco_real", "sem_dado_no_ano", "sem_producao_leite"])]
    print(pd.crosstab(resto["uf"], resto["explicacao"]).to_string())

    print("\n4) Municípios com mais buracos reais:")
    reais = buracos[buracos["explicacao"] == "buraco_real"]
    top = (
        reais.merge(ref, on="cod")
        .groupby(["cod", "nome", "uf", "indicador"]).size()
        .sort_values(ascending=False).head(15)
    )
    print(top.to_string())
    print(f"\nDetalhe: {SAIDA.relative_to(RAIZ)}")


if __name__ == "__main__":
    main()