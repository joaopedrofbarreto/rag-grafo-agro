"""Semana 4, passo 1: indicadores derivados.

Calcula, para cada município e ano:
  - produtividade_leite = producao_leite * 1000 / vacas_ordenhadas       (litros por vaca por ano)
  - emissao_por_litro   = emissao_enterica_leite * 1000 / producao_leite  (g CH4 por litro)
Só calcula quando as duas entradas têm status ok; senão, a observação derivada existe
sem valor e o status diz por quê. Cada derivada é ligada às observações de entrada
pela aresta CALCULADA_DE, que é a proveniência dela.

Uso: python -m src.grafo.derivados
"""
import os
import numpy as np
import pandas as pd
from dotenv import load_dotenv
from neo4j import GraphDatabase

from src.grafo.carga import LOTE, lotes, para_registros
from src.ingestao.comum import RAIZ
from src.qualidade.buracos import carregar_municipios

SILVER = RAIZ / "data" / "silver" / "observacoes.csv"
SAIDA = RAIZ / "data" / "silver" / "derivados.csv"

# (indicador derivado, numerador, denominador, fator de unidade)
DERIVADOS = [
    ("produtividade_leite", "producao_leite", "vacas_ordenhadas", 1000),
    ("emissao_por_litro", "emissao_enterica_leite", "producao_leite", 1000),
]
COM_VALOR = {"valor", "zero"}  # status da silver que têm valor
LIMITE_PRODUTIVIDADE = 13_000  # L/vaca/ano; ver a docstring de marcar_atipicos


def calcular(obs: pd.DataFrame) -> pd.DataFrame:
    necessarios = {i for _, num, den, _ in DERIVADOS for i in (num, den)}
    base = obs[obs["indicador"].isin(necessarios)]
    valor = base.pivot(index=["cod", "ano"], columns="indicador", values="valor")
    status = base.pivot(index=["cod", "ano"], columns="indicador", values="status")

    partes = []
    for derivado, num, den, fator in DERIVADOS:
        ok_num = status[num].isin(COM_VALOR)
        ok_den = status[den].isin(COM_VALOR)

        d = pd.DataFrame(index=valor.index)
        d["indicador"] = derivado
        d["status"] = "ok"
        d["motivo"] = None

        # 1) falta alguma entrada: diz qual e por quê
        falta = ~(ok_num & ok_den)
        motivo = ((num + ": " + status[num]).where(~ok_num, "") + "; "
                  + (den + ": " + status[den]).where(~ok_den, "")).str.strip("; ")
        d.loc[falta, "status"] = "entrada_indisponivel"
        d.loc[falta, "motivo"] = motivo[falta]

        # 2) as duas entradas existem, mas o denominador é zero
        zero = ok_num & ok_den & (valor[den] == 0)
        d.loc[zero, "status"] = "nao_se_aplica"
        d.loc[zero, "motivo"] = f"{den} = 0"

        # 3) município ainda não existia (prevalece sobre os outros)
        nao_existia = (status[num] == "municipio_nao_existia") | (status[den] == "municipio_nao_existia")
        d.loc[nao_existia, "status"] = "municipio_nao_existia"
        d.loc[nao_existia, "motivo"] = None

        d["valor"] = (valor[num] * fator / valor[den]).where(d["status"] == "ok")

        d = d.reset_index()
        chave = d["cod"] + "|" + d["ano"].astype(str)
        d["id"] = derivado + "|" + chave
        d["entrada_num"] = num + "|" + chave
        d["entrada_den"] = den + "|" + chave
        partes.append(d)

        # achado: emissão de metano onde a produção de leite é zero
        if derivado == "emissao_por_litro":
            conflito = (zero & (valor[num] > 0)).sum()
            print(f"Emissão > 0 com produção de leite zero: {conflito} casos (município × ano)")

    return pd.concat(partes, ignore_index=True)

def marcar_atipicos(der: pd.DataFrame) -> pd.DataFrame:
    """Marca valores extremos sem apagar. O valor continua com status ok e recebe
    atipico = True e o motivo. Três critérios, nesta ordem:
      1. cerca de Tukey (3 × IQR) na escala log10, por indicador (estatístico);
      2. produtividade acima de 13.000 L/vaca/ano (físico: a maior média nacional do
         mundo é Israel, 12.634 kg/vaca em 2023, rebanhos com controle leiteiro);
      3. emissão por litro de um município e ano cuja produtividade é atípica
         (o leite inconsistente também distorce o denominador da emissão).
    """
    der["atipico"] = False
    der["motivo_atipico"] = None
    ok = der["status"] == "ok"

    def marcar(mascara, motivo):
        novos = mascara & ~der["atipico"]          # o primeiro motivo que pegar fica
        der.loc[novos, "motivo_atipico"] = motivo
        der.loc[mascara, "atipico"] = True
        return int(novos.sum())

    # 1) estatístico
    for ind in der["indicador"].unique():
        do_ind = ok & (der["indicador"] == ind)
        positivos = der.loc[do_ind & (der["valor"] > 0), "valor"]
        q1, q3 = np.log10(positivos).quantile([0.25, 0.75])
        iqr = q3 - q1
        lim_inf, lim_sup = 10 ** (q1 - 3 * iqr), 10 ** (q3 + 3 * iqr)
        n = marcar(do_ind & ((der["valor"] < lim_inf) | (der["valor"] > lim_sup)),
                   f"fora da faixa estatística típica ({lim_inf:,.1f} a {lim_sup:,.1f})")
        print(f"{ind}: Tukey 3×IQR (log) de {lim_inf:,.1f} a {lim_sup:,.1f} -> {n} atípicos")

    # 2) físico
    prod = ok & (der["indicador"] == "produtividade_leite")
    n = marcar(prod & (der["valor"] > LIMITE_PRODUTIVIDADE),
               f"acima de {LIMITE_PRODUTIVIDADE:,} L/vaca/ano (limite físico plausível)")
    print(f"produtividade_leite: acima do limite físico -> {n} atípicos a mais")

    # 3) herdado: leite suspeito contamina a emissão por litro
    chave = der["cod"] + "|" + der["ano"].astype(str)
    prod_atipica = set(chave[prod & der["atipico"]])
    emis = ok & (der["indicador"] == "emissao_por_litro")
    n = marcar(emis & chave.isin(prod_atipica),
               "a produtividade do mesmo município e ano é atípica (leite inconsistente)")
    print(f"emissao_por_litro: herdados da produtividade -> {n} atípicos a mais")

    print("\nTotal de atípicos por indicador:")
    print(der[der["atipico"]].groupby("indicador").size().to_string())
    return der

def resumir(der: pd.DataFrame, ref: pd.DataFrame) -> None:
    print("\nStatus por indicador derivado:")
    print(pd.crosstab(der["indicador"], der["status"]).to_string())
    for ind, grupo in der.groupby("indicador"):
        v = grupo["valor"].dropna()
        print(f"\n{ind}: p1={v.quantile(.01):.1f}  mediana={v.median():.1f}  "
              f"p99={v.quantile(.99):.1f}  máx={v.max():.1f}")
        maiores = grupo.nlargest(5, "valor").merge(ref, on="cod")
        print(maiores[["cod", "nome", "ano", "valor"]].to_string(index=False))


def carregar(der: pd.DataFrame) -> None:
    load_dotenv(RAIZ / ".env")
    driver = GraphDatabase.driver(
        os.environ["NEO4J_URI"], auth=(os.environ["NEO4J_USER"], os.environ["NEO4J_PASSWORD"])
    )
    consulta = """
        UNWIND $linhas AS l
        MATCH (m:Municipio {codigo: l.cod})
        MATCH (a:Ano {valor: l.ano})
        MATCH (i:Indicador {codigo: l.indicador})
        MATCH (en:Observacao {id: l.entrada_num})
        MATCH (ed:Observacao {id: l.entrada_den})
        MERGE (o:Observacao {id: l.id})
          SET o.valor = l.valor, o.status = l.status, o.motivo = l.motivo,
              o.atipico = l.atipico, o.motivo_atipico = l.motivo_atipico
        MERGE (o)-[:NO_TERRITORIO]->(m)
        MERGE (o)-[:NO_ANO]->(a)
        MERGE (o)-[:DO_INDICADOR]->(i)
        MERGE (o)-[r1:CALCULADA_DE]->(en) SET r1.papel = 'numerador'
        MERGE (o)-[r2:CALCULADA_DE]->(ed) SET r2.papel = 'denominador'
    """
    registros = para_registros(der[["id", "cod", "ano", "indicador", "valor", "status", "motivo",
                                    "atipico", "motivo_atipico", "entrada_num", "entrada_den"]])
    with driver.session() as s:
        for n, lote in enumerate(lotes(registros), start=1):
            s.run(consulta, linhas=lote)
            print(f"  lote {n}: {min(n * LOTE, len(registros))}/{len(registros)}")
        gravadas = s.run("""
            MATCH (o:Observacao)-[:DO_INDICADOR]->(:Indicador {tipo: 'derivado'})
            RETURN count(o) AS n
        """).single()["n"]
    driver.close()
    situacao = "OK" if gravadas == len(der) else "ATENÇÃO: diferente do calculado!"
    print(f"\nDerivadas no grafo: {gravadas} | calculadas: {len(der)} -> {situacao}")


def main() -> None:
    obs = pd.read_csv(SILVER, dtype={"cod": str, "valor_bruto": str, "motivo": str})
    der = marcar_atipicos(calcular(obs))
    der.to_csv(SAIDA, index=False, encoding="utf-8")
    resumir(der, carregar_municipios())
    print(f"\nSalvo em {SAIDA.relative_to(RAIZ)}. Carregando no grafo:")
    carregar(der)


if __name__ == "__main__":
    main()