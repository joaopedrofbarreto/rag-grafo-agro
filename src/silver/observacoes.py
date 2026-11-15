"""Semana 3, passo 3: camada silver.

Junta a PPM e as fontes complementares numa tabela longa de observações:
uma linha por município × ano × indicador, inclusive quando falta dado.
Cada linha tem valor (ou vazio), status, motivo (nos buracos da PPM),
unidade, fonte e o arquivo bruto de origem.

Saída: data/silver/observacoes.csv
Uso:   python -m src.silver.observacoes
"""
import pandas as pd

from src.ingestao.comum import DATA_RAW, RAIZ
from src.qualidade.buracos import carregar_municipios, classificar, medir
from src.qualidade.diagnostico_buracos import carregar_instalacoes, classificar_buracos

SAIDA = RAIZ / "data" / "silver" / "observacoes.csv"
SEEG = RAIZ / "data" / "silver" / "seeg_enterica_leite.csv"
FONTE_SEEG = "SEEG 13 - Observatório do Clima"
ANOS_PPM = list(range(2010, 2026))
ANOS_PIB = list(range(2010, 2024))
ANOS_ESTIMATIVA = [a for a in ANOS_PPM if a not in (2010, 2022)]  # inclui 2023, que não foi publicado

# (indicador, pasta em data/raw, código da variável quando o arquivo tem várias, fonte, anos)
FONTES = [
    ("vacas_ordenhadas", "ppm/vacas_ordenhadas", None, "IBGE/PPM tabela 94", ANOS_PPM),
    ("producao_leite", "ppm/producao_leite", None, "IBGE/PPM tabela 74", ANOS_PPM),
    ("efetivo_bovino", "ppm/efetivo_bovino", None, "IBGE/PPM tabela 3939", ANOS_PPM),
    ("populacao", "complementares/populacao_censo_2010", None, "IBGE/Censo 2010 tabela 1378", [2010]),
    ("populacao", "complementares/populacao_estimada", None, "IBGE/Estimativas tabela 6579", ANOS_ESTIMATIVA),
    ("populacao", "complementares/populacao_censo_2022", None, "IBGE/Censo 2022 tabela 4709", [2022]),
    ("area", "complementares/area", None, "IBGE tabela 1301", [2010]),
    ("pib", "complementares/pib", "37", "IBGE/PIB dos Municípios tabela 5938", ANOS_PIB),
    ("vab_total", "complementares/pib", "498", "IBGE/PIB dos Municípios tabela 5938", ANOS_PIB),
    ("vab_agropecuaria", "complementares/pib", "513", "IBGE/PIB dos Municípios tabela 5938", ANOS_PIB),
]


def ler_fonte(indicador, pasta, variavel, fonte, anos, ref):
    """Monta a grade completa (todos os municípios × anos) de um indicador."""
    partes = []
    for ano in anos:
        arquivo = DATA_RAW / pasta / f"{ano}.csv"
        grade = ref[["cod"]].assign(indicador=indicador, ano=ano, fonte=fonte)

        if not arquivo.exists():
            # a fonte não publicou esse ano (ex.: população de 2023)
            partes.append(grade.assign(valor_bruto=None, unidade=None, arquivo=None, status="nao_publicado"))
            continue

        df = pd.read_csv(arquivo, dtype=str)
        if variavel:
            df = df[df["Variável (Código)"] == variavel]
        df = df.rename(columns={
            "Município (Código)": "cod", "Valor": "valor_bruto", "Unidade de Medida": "unidade",
        })[["cod", "valor_bruto", "unidade"]]

        linha = grade.merge(df, on="cod", how="left", indicator=True)
        linha["status"] = linha["valor_bruto"].map(classificar)
        linha.loc[linha["_merge"] == "left_only", "status"] = "ausente"
        linha["arquivo"] = arquivo.relative_to(RAIZ).as_posix()
        partes.append(linha.drop(columns="_merge"))
    return pd.concat(partes, ignore_index=True)


def ler_seeg(ref):
    """Grade do CH4 entérico do gado de leite (SEEG), já casado com o IBGE no passo 4."""
    seeg = pd.read_csv(SEEG, dtype={"cod": str})
    grade = ref[["cod"]].merge(pd.DataFrame({"ano": ANOS_PPM}), how="cross")
    m = grade.merge(seeg[["cod", "ano", "ch4_t", "uf"]], on=["cod", "ano"], how="left")

    m["status"] = "valor"
    m.loc[m["ch4_t"].isna(), "status"] = "ausente"
    m.loc[m["ano"] > seeg["ano"].max(), "status"] = "nao_publicado"  # SEEG vai até 2024

    return pd.DataFrame({
        "cod": m["cod"],
        "indicador": "emissao_enterica_leite",  # mesmo código do docs/esquema_grafo.md
        "ano": m["ano"],
        "fonte": FONTE_SEEG, "unidade": "t CH4", "status": m["status"],
        "valor_bruto": m["ch4_t"].astype(str).where(m["ch4_t"].notna()),
        "arquivo": ("data/raw/seeg/" + m["uf"] + "/gases.csv").where(m["uf"].notna()),
    })

def montar() -> tuple[pd.DataFrame, int]:
    ref = carregar_municipios()
    obs = pd.concat([*(ler_fonte(*f, ref) for f in FONTES), ler_seeg(ref)], ignore_index=True)
    esperado = len(ref) * (sum(len(f[4]) for f in FONTES) + len(ANOS_PPM))

    # uma unidade por indicador (avisa se alguma fonte vier com unidade diferente)
    unidades = obs.dropna(subset=["unidade"]).groupby("indicador")["unidade"].unique()
    for ind, u in unidades.items():
        if len(u) > 1:
            print(f"ATENÇÃO: {ind} com mais de uma unidade: {list(u)}")
    obs["unidade"] = obs["indicador"].map(unidades.map(lambda u: u[0]))

    # anos anteriores à instalação do município
    ano_inst = obs["cod"].map(carregar_instalacoes()).fillna(0)
    obs.loc[obs["ano"] < ano_inst, "status"] = "municipio_nao_existia"

    # valor numérico só quando há dado; "-" é zero absoluto
    obs["valor"] = pd.to_numeric(obs["valor_bruto"].where(obs["status"] == "valor"), errors="coerce")
    obs.loc[obs["status"] == "zero", "valor"] = 0.0

    # motivo dos buracos da PPM, calculado no passo 1b
    buracos, _ = classificar_buracos(medir(ref))
    motivos = buracos[["cod", "ano", "indicador", "explicacao"]].rename(columns={"explicacao": "motivo"})
    obs = obs.merge(motivos, on=["cod", "ano", "indicador"], how="left")
    obs.loc[~obs["status"].isin(["nao_disponivel", "ausente"]), "motivo"] = None

    colunas = ["cod", "ano", "indicador", "valor", "unidade", "status", "motivo",
               "valor_bruto", "fonte", "arquivo"]
    return obs[colunas], esperado


def main() -> None:
    obs, esperado = montar()

    duplicadas = obs.duplicated(["cod", "ano", "indicador"]).sum()
    print(f"\nLinhas: {len(obs)} (esperado {esperado}); chaves duplicadas: {duplicadas}")

    print("\nStatus por indicador:")
    print(pd.crosstab(obs["indicador"], obs["status"]).to_string())

    print("\nConferência: Juiz de Fora (3136702) e São Caetano do Sul (3548807) em 2023")
    amostra = obs[obs["cod"].isin(["3136702", "3548807"]) & (obs["ano"] == 2023)]
    print(amostra[["cod", "indicador", "valor", "unidade", "status", "motivo"]].to_string(index=False))

    SAIDA.parent.mkdir(parents=True, exist_ok=True)
    obs.to_csv(SAIDA, index=False, encoding="utf-8")
    print(f"\nSalvo em {SAIDA.relative_to(RAIZ)} ({SAIDA.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()