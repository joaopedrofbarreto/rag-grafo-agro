"""Semana 6, passo 1: gabarito das 100 perguntas, calculado direto da camada silver.

Valores, somas, rankings, participações, variações e indicadores derivados são recalculados da
data/silver/observacoes.csv, sem passar pelo grafo, para a avaliação não ser circular. As exceções são as
análises que só existem no grafo (bacias e hubs, vizinhança, similaridade): essas vêm do Neo4j e ficam
marcadas com fonte_gabarito = grafo. O grafo também é usado para resolver nomes de município.

Entrada: data/ref/perguntas.csv
Saídas:  data/avaliacao/gabarito.jsonl e docs/gabarito_perguntas.md
Uso:     python -m src.avaliacao.gabarito
"""
import csv
import json

import pandas as pd

from src.grafo.bacias import ANOS as ANOS_BACIA
from src.grafo.derivados import LIMITE_PRODUTIVIDADE
from src.grafo.ficha import BACIA, SEMELHANTES, VIZINHOS, br, conectar
from src.ingestao.comum import RAIZ
from src.rag.entender import CATALOGO, Entendedor

PERGUNTAS = RAIZ / "data" / "ref" / "perguntas.csv"
SAIDA = RAIZ / "data" / "avaliacao" / "gabarito.jsonl"
RELATORIO = RAIZ / "docs" / "gabarito_perguntas.md"
ANOS = range(2010, 2026)


def achar_codigo(*pedacos: str) -> str | None:
    """Acha no catálogo o código de um indicador pelo pedaço do nome (ex.: 'emiss' + 'litro')."""
    for c in CATALOGO["indicadores"]:
        if all(p in c for p in pedacos):
            return c
    return None


# derivados: (numerador, denominador, fator), recalculados da silver com a mesma fórmula do grafo
EMISSAO_LITRO = achar_codigo("emiss", "litro")
DERIVADOS = {"produtividade_leite": ("producao_leite", "vacas_ordenhadas", 1000)}
if EMISSAO_LITRO:
    DERIVADOS[EMISSAO_LITRO] = ("emissao_enterica_leite", "producao_leite", 1000)
APELIDOS = {"emissao_por_litro": EMISSAO_LITRO}


class Base:
    """A silver em formato largo (cod x ano x indicador), com derivados e UF de cada município."""

    def __init__(self, silver: pd.DataFrame, uf_por_codigo: dict[str, str], nomes: dict[str, str]):
        silver = silver.assign(cod=silver["cod"].astype(str), ano=silver["ano"].astype(int),
                               valor=pd.to_numeric(silver["valor"], errors="coerce"))
        self.status = silver.set_index(["indicador", "cod", "ano"])["status"].to_dict()
        ok = silver[silver["valor"].notna()]  # dado presente = tem valor (na silver o status disso é "valor")
        t = ok.pivot_table(index=["cod", "ano"], columns="indicador", values="valor", aggfunc="first")
        for cod_d, (num, den, fator) in DERIVADOS.items():
            if num in t and den in t:
                t[cod_d] = (t[num] * fator / t[den].where(t[den] > 0))
        t["atipico"] = t.get("produtividade_leite", pd.Series(dtype=float)) > LIMITE_PRODUTIVIDADE
        t = t.reset_index()
        t["uf"] = t["cod"].str[:2].map(uf_por_codigo)
        self.t = t
        self.nomes = nomes

    def coluna(self, ind: str) -> pd.DataFrame:
        if ind not in self.t:
            raise ValueError(f"indicador '{ind}' não existe na silver nem nos derivados")
        return self.t[["cod", "ano", "uf", "atipico", ind]].rename(columns={ind: "valor"})

    def valor(self, ind: str, terr: dict, ano: int) -> tuple[float | None, str]:
        """Valor de um território (município, UF ou Brasil) num ano, e o status."""
        if terr["tipo"] == "municipio":
            linha = self.t[(self.t["cod"] == terr["cod"]) & (self.t["ano"] == ano)]
            v = linha[ind].iloc[0] if len(linha) and ind in linha and pd.notna(linha[ind].iloc[0]) else None
            if v is not None:
                return float(v), "ok"
            if ind in DERIVADOS:
                return None, "entrada_indisponivel"
            return None, self.status.get((ind, terr["cod"], ano), "fora_da_grade")
        recorte = self.t[self.t["ano"] == ano]
        if terr["tipo"] == "uf":
            recorte = recorte[recorte["uf"] == terr["sigla"]]
        if ind in DERIVADOS:
            num, den, fator = DERIVADOS[ind]
            validos = recorte[[num, den]].dropna()
            soma_den = validos[den].sum()
            return (float(validos[num].sum() * fator / soma_den), "ok") if soma_den > 0 else (None, "sem_dado")
        if ind not in recorte or recorte[ind].notna().sum() == 0:
            return None, "sem_dado"
        return float(recorte[ind].sum(min_count=1)), "ok"

    def ultimo_ano(self, ind: str, terr: dict) -> int | None:
        for ano in reversed(ANOS):
            if self.valor(ind, terr, ano)[0] is not None:
                return ano
        return None

    def ranking(self, ind: str, ano: int, uf: str | None, sem_atipicos: bool) -> pd.DataFrame:
        c = self.coluna(ind)
        c = c[(c["ano"] == ano) & c["valor"].notna()]
        if uf:
            c = c[c["uf"] == uf]
        if sem_atipicos:
            c = c[~c["atipico"].fillna(False).astype(bool)]
        c = c.assign(posicao=c["valor"].rank(ascending=False, method="min").astype(int))
        return c.sort_values("posicao")

    def municipio(self, cod: str) -> str:
        return self.nomes.get(cod, cod)


def fato(terr: dict, ind: str, ano: int, valor, status: str, **extra) -> dict:
    return {"territorio": terr["nome"], "codigo": terr.get("cod") or terr.get("sigla") or "BR",
            "indicador": ind, "ano": ano, "valor": valor, "status": status, **extra}


class Gabarito:
    def __init__(self, base: Base, entendedor: Entendedor, sessao=None):
        self.b = base
        self.ent = entendedor
        self.s = sessao

    # ---------- leitura da pergunta ----------
    def territorios(self, campo: str) -> list[dict]:
        saida = []
        for t in filter(None, (x.strip() for x in campo.split(";"))):
            if t == "BR":
                saida.append({"tipo": "brasil", "nome": "Brasil"})
            elif t.startswith("UF:"):
                u = self.ent.resolver_uf(t[3:])
                saida.append({"tipo": "uf", "nome": u["nome"], "sigla": u["sigla"]})
            else:
                nome, _, uf = t.partition("/")
                situacao, m = self.ent.resolver_municipio(nome.strip(), uf.strip() or None)
                if situacao == "ok":
                    saida.append({"tipo": "municipio", "nome": m["nome"], "cod": str(m["cod"]),
                                  "uf": m.get("uf"), "situacao": "ok"})
                else:
                    saida.append({"tipo": "municipio", "nome": nome.strip(), "situacao": situacao,
                                  "candidatos": m})
        return saida

    @staticmethod
    def indicadores(campo: str) -> list[str]:
        saida = []
        for c in filter(None, (x.strip() for x in campo.split(";"))):
            c = APELIDOS.get(c) or c
            if c not in CATALOGO["indicadores"]:
                raise ValueError(f"indicador '{c}' não está no catálogo")
            saida.append(c)
        return saida

    def anos(self, q: dict, ind: str, terr: dict) -> list[int]:
        a0, a1 = q["ano_inicial"], q["ano_final"]
        if a0 and a1:
            return list(range(int(a0), int(a1) + 1)) if q["operacao"] == "serie" else [int(a0), int(a1)]
        if a1:
            return [int(a1)]
        ano = self.b.ultimo_ano(ind, terr)
        return [ano] if ano else []

    # ---------- operações ----------
    def op_valor(self, q, inds, terrs):
        fatos = []
        for ind in inds:
            for t in terrs:
                for ano in self.anos(q, ind, t):
                    fatos.append(fato(t, ind, ano, *self.b.valor(ind, t, ano)))
        return {"fatos": fatos}

    op_serie = op_valor

    def op_variacao_periodo(self, q, inds, terrs):
        fatos, variacoes = [], []
        a0, a1 = int(q["ano_inicial"]), int(q["ano_final"])
        for ind in inds:
            for t in terrs:
                v0, s0 = self.b.valor(ind, t, a0)
                v1, s1 = self.b.valor(ind, t, a1)
                fatos += [fato(t, ind, a0, v0, s0), fato(t, ind, a1, v1, s1)]
                pct = 100 * (v1 / v0 - 1) if v0 and v1 is not None else None
                variacoes.append({"territorio": t["nome"], "indicador": ind, "de": a0, "ate": a1,
                                  "variacao_pct": pct})
        return {"fatos": fatos, "variacoes": variacoes}

    def op_comparacao(self, q, inds, terrs):
        fatos, maiores = [], {}
        for ind in inds:
            anos = [set(self.anos(q, ind, t)) for t in terrs]
            comum = sorted(set.intersection(*anos)) if all(anos) else []
            ano = comum[-1] if comum else (int(q["ano_final"]) if q["ano_final"] else None)
            linha = [fato(t, ind, ano, *self.b.valor(ind, t, ano)) for t in terrs]
            fatos += linha
            com_valor = [f for f in linha if f["valor"] is not None]
            if com_valor:
                maiores[ind] = max(com_valor, key=lambda f: f["valor"])["territorio"]
        return {"fatos": fatos, "maior": maiores}

    def _ranking(self, q, inds, uf):
        ind = inds[0]
        n = int(q["n"] or 5)
        terr = {"tipo": "uf", "nome": uf, "sigla": uf} if uf else {"tipo": "brasil", "nome": "Brasil"}
        ano = int(q["ano_final"]) if q["ano_final"] else self.b.ultimo_ano(ind, terr)
        saida = {"indicador": ind, "ano": ano}
        variantes = [("ranking", False)] + ([("ranking_sem_atipicos", True)] if ind in DERIVADOS else [])
        for chave, sem in variantes:
            r = self.b.ranking(ind, ano, uf, sem).head(n)
            saida[chave] = [{"posicao": int(p), "municipio": self.b.municipio(c), "codigo": c, "valor": float(v),
                             "atipico": bool(a)} for c, p, v, a in zip(r["cod"], r["posicao"], r["valor"], r["atipico"])]
        return saida

    def op_ranking_uf(self, q, inds, terrs):
        return self._ranking(q, inds, terrs[0]["sigla"])

    def op_ranking_br(self, q, inds, terrs):
        return self._ranking(q, inds, None)

    def op_ranking_ufs(self, q, inds, terrs):
        ind, ano, n = inds[0], int(q["ano_final"]), int(q["n"] or 3)
        totais = []
        for sigla in sorted(self.b.t["uf"].dropna().unique()):
            v, _ = self.b.valor(ind, {"tipo": "uf", "sigla": sigla, "nome": sigla}, ano)
            if v is not None:
                totais.append((sigla, v))
        totais.sort(key=lambda x: -x[1])
        brasil, _ = self.b.valor(ind, {"tipo": "brasil", "nome": "Brasil"}, ano)
        return {"indicador": ind, "ano": ano, "ranking": [
            {"posicao": i, "uf": s, "valor": v, "participacao_pct": 100 * v / brasil}
            for i, (s, v) in enumerate(totais[:n], 1)]}

    def _posicao(self, q, inds, terrs, por_uf: bool):
        ind, t = inds[0], terrs[0]
        ano = self.anos(q, ind, t)[0]
        r = self.b.ranking(ind, ano, t["uf"] if por_uf else None, False)
        linha = r[r["cod"] == t["cod"]]
        pos = int(linha["posicao"].iloc[0]) if len(linha) else None
        return {"fatos": [fato(t, ind, ano, *self.b.valor(ind, t, ano), posicao=pos, de=len(r),
                               escopo="uf" if por_uf else "brasil")]}

    def op_posicao_uf(self, q, inds, terrs):
        return self._posicao(q, inds, terrs, True)

    def op_posicao_br(self, q, inds, terrs):
        return self._posicao(q, inds, terrs, False)

    def _participacao(self, q, inds, terrs, por_uf: bool):
        ind, t = inds[0], terrs[0]
        ano = self.anos(q, ind, t)[0]
        v, s = self.b.valor(ind, t, ano)
        regiao = {"tipo": "uf", "sigla": t["uf"], "nome": t["uf"]} if por_uf else {"tipo": "brasil", "nome": "Brasil"}
        total, _ = self.b.valor(ind, regiao, ano)
        pct = 100 * v / total if v is not None and total else None
        return {"fatos": [fato(t, ind, ano, v, s, participacao_pct=pct, total_regiao=total,
                               escopo="uf" if por_uf else "brasil")]}

    def op_participacao_uf(self, q, inds, terrs):
        return self._participacao(q, inds, terrs, True)

    def op_participacao_br(self, q, inds, terrs):
        return self._participacao(q, inds, terrs, False)

    def op_atipico(self, q, inds, terrs):
        t = terrs[0]
        fatos = [fato(t, inds[0], a, *self.b.valor(inds[0], t, a)) for a in ANOS]
        acima = [f["ano"] for f in fatos if f["valor"] is not None and f["valor"] > LIMITE_PRODUTIVIDADE]
        return {"fatos": fatos, "anos_acima_do_limite_fisico": acima, "limite": LIMITE_PRODUTIVIDADE}

    # ---------- operações que só existem no grafo ----------
    def op_bacia(self, q, inds, terrs):
        t = terrs[0]
        pedidos = [int(a) for a in (q["ano_inicial"], q["ano_final"]) if a] or [ANOS_BACIA[-1]]
        saida = []
        for a in pedidos:
            ano_b = min(ANOS_BACIA, key=lambda x: abs(x - a))
            r = self.s.run(BACIA, cod=t["cod"], ano=ano_b).single()
            saida.append({"ano_pedido": a, "ano_analise": ano_b, "bacia": r.data() if r else None})
        return {"territorio": t["nome"], "bacias": saida}

    def op_vizinhos(self, q, inds, terrs):
        t = terrs[0]
        return {"territorio": t["nome"], "vizinhos": [r.data() for r in self.s.run(VIZINHOS, cod=t["cod"])]}

    def op_semelhantes(self, q, inds, terrs):
        t = terrs[0]
        return {"territorio": t["nome"], "semelhantes": [r.data() for r in self.s.run(SEMELHANTES, cod=t["cod"])]}

    # ---------- perguntas sem resposta ----------
    def op_sem_dado(self, q, inds, terrs):
        return self.op_valor(q, inds, terrs)

    def op_abstencao_ano(self, q, inds, terrs):
        ano = int(q["ano_final"])
        return {"ano": ano, "fora_da_cobertura": ano not in ANOS, "cobertura": "2010-2025"}

    def op_abstencao_tema(self, q, inds, terrs):
        return {"motivo": "tema sem indicador no grafo; vale conhecimento geral sinalizado, sem números locais"}

    def op_ambiguo(self, q, inds, terrs):
        return {"situacao": terrs[0]["situacao"], "candidatos": terrs[0].get("candidatos")}

    op_inexistente = op_ambiguo

    # ---------- geral ----------
    def calcular(self, q: dict) -> dict:
        inds = self.indicadores(q["indicador"])
        terrs = self.territorios(q["territorios"])
        precisa_resolver = q["operacao"] not in ("ambiguo", "inexistente", "abstencao_tema", "abstencao_ano")
        if precisa_resolver and any(t.get("situacao", "ok") != "ok" for t in terrs):
            raise ValueError(f"município não resolvido: {[t for t in terrs if t.get('situacao') != 'ok']}")
        return getattr(self, f"op_{q['operacao']}")(q, inds, terrs)


def resumo(q: dict, g: dict | None) -> str:
    """Uma linha legível do gabarito, para o relatório e para conferência manual."""
    if g is None:
        return "ERRO"
    op = q["operacao"]
    if "fatos" in g and op not in ("atipico",):
        partes = []
        for f in g["fatos"]:
            txt = f"{f['territorio']} {f['indicador']} {f['ano']}: " + (br(f["valor"]) if f["valor"] is not None else f["status"])
            if f.get("posicao"):
                txt += f" ({f['posicao']}º de {f['de']})"
            if f.get("participacao_pct") is not None:
                txt += f" ({br(f['participacao_pct'])}%)"
            partes.append(txt)
        for v in g.get("variacoes", []):
            partes.append(f"variação {v['indicador']} {v['de']}-{v['ate']}: "
                          + (f"{br(v['variacao_pct'])}%" if v["variacao_pct"] is not None else "sem dado"))
        if g.get("maior"):
            partes.append(f"maior: {g['maior']}")
        return "; ".join(partes)
    if "ranking" in g:
        lista = ", ".join(f"{r['posicao']}º {r.get('municipio') or r.get('uf')} ({br(r['valor'])})" for r in g["ranking"])
        if g.get("ranking_sem_atipicos") and g["ranking_sem_atipicos"] != g["ranking"]:
            lista += " | sem atípicos: " + ", ".join(f"{r['posicao']}º {r['municipio']}" for r in g["ranking_sem_atipicos"])
        return f"{g['indicador']} {g['ano']}: {lista}"
    if op == "atipico":
        return f"anos acima de {br(g['limite'], 0)} L/vaca: {g['anos_acima_do_limite_fisico'] or 'nenhum'}"
    if op == "bacia":
        return "; ".join(f"{b['ano_analise']}: " + (json.dumps(b["bacia"], ensure_ascii=False) if b["bacia"] else "fora de bacia")
                         for b in g["bacias"])
    if op in ("vizinhos", "semelhantes"):
        itens = g[op]
        return f"{len(itens)}: " + json.dumps(itens, ensure_ascii=False)[:300]
    if op in ("ambiguo", "inexistente"):
        return f"{g['situacao']}: {json.dumps(g['candidatos'], ensure_ascii=False)[:200]}"
    if op == "abstencao_ano":
        return f"{g['ano']} fora da cobertura {g['cobertura']}"
    return g.get("motivo", "")


def carregar_base(ent: Entendedor) -> Base:
    silver = pd.read_csv(RAIZ / "data" / "silver" / "observacoes.csv", dtype={"cod": str}, low_memory=False)
    uf_por_codigo = {str(int(u["codigo"])): u["sigla"] for u in ent.ufs_grafo}
    nomes = {str(m["cod"]): f"{m['nome']} ({m['uf']})" for m in ent.municipios}
    return Base(silver, uf_por_codigo, nomes)


def main() -> None:
    with open(PERGUNTAS, encoding="utf-8-sig", newline="") as f:
        perguntas = list(csv.DictReader(f))
    ent = Entendedor()
    print(f"{len(perguntas)} perguntas; carregando a silver...")
    base = carregar_base(ent)
    if not EMISSAO_LITRO:
        print("AVISO: não achei no catálogo o indicador de emissão por litro; perguntas com ele vão dar erro")

    SAIDA.parent.mkdir(parents=True, exist_ok=True)
    erros = []
    linhas_md = ["# Gabarito das 100 perguntas", "",
                 "Gerado por `python -m src.avaliacao.gabarito` a partir da silver (e do grafo só onde indicado).", "",
                 "| id | persona | esperado | pergunta | gabarito |", "|---|---|---|---|---|"]
    with conectar().session() as s, open(SAIDA, "w", encoding="utf-8") as out:
        g = Gabarito(base, ent, s)
        for q in perguntas:
            try:
                gab, erro = g.calcular(q), None
            except Exception as e:  # registra e segue: o relatório lista o que precisa de ajuste
                gab, erro = None, f"{type(e).__name__}: {e}"
                erros.append((q["id"], erro))
            registro = {**q, "gabarito": gab, "erro": erro, "resumo": resumo(q, gab)}
            out.write(json.dumps(registro, ensure_ascii=False, default=float) + "\n")
            linhas_md.append(f"| {q['id']} | {q['persona']} | {q['comportamento_esperado']} | {q['pergunta']} | "
                             f"{registro['resumo'].replace('|', '/')} |")
            print(f"{q['id']} [{q['comportamento_esperado']:10}] {q['pergunta'][:60]:60} -> {registro['resumo'][:110]}")

    RELATORIO.write_text("\n".join(linhas_md) + "\n", encoding="utf-8")
    print(f"\nGabarito: {SAIDA}\nRelatório: {RELATORIO}")
    print(f"Erros: {len(erros)}")
    for i, e in erros:
        print(f"  {i}: {e}")


if __name__ == "__main__":
    main()
