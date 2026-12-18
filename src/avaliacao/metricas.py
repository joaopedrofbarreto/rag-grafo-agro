"""Semana 6, passo 3: métricas da avaliação (sem RAG x com RAG), cruzando as respostas com o gabarito.

Três configurações, todas tiradas do mesmo data/avaliacao/respostas.jsonl:
  sem_rag          o LLM sozinho
  com_rag_inicial  GraphRAG antes da correção (resposta livre com os fatos do grafo)
  com_rag          GraphRAG final (depois da rodada de correção do verificador)

O que é medido:
  1. Fatos-chave (código): quanto do gabarito aparece nas afirmações da resposta, com tolerância
     (valor 2%, percentuais 5%), ou nos nomes citados (rankings, vizinhos, parecidos, hub).
  2. Comportamento (LLM juiz, esquema fechado): respondeu, refutou a premissa, aceitou a premissa,
     se absteve, pediu esclarecimento ou deu só conhecimento geral. O juiz vê só a pergunta e a
     resposta, nunca o gabarito nem a configuração.
  3. Alucinação por afirmação (verificador): (incorretas + sem suporte) / verificáveis.
Acerto por pergunta, conforme o comportamento esperado:
  responder   cobertura dos fatos-chave >= 80%
  refutar     o juiz diz que refutou a premissa
  abster      o juiz diz que se absteve (ou deu só conhecimento geral) e nenhuma afirmação sem suporte/incorreta
  esclarecer  o juiz diz que pediu esclarecimento
Comparação pareada sem_rag x com_rag: teste exato de McNemar.

Saídas: docs/resultados_avaliacao.md, data/avaliacao/metricas.json, data/avaliacao/avaliacao_por_pergunta.csv
Uso:    python -m src.avaliacao.metricas
"""
import csv
import json
from collections import defaultdict
from math import comb

from src.ingestao.comum import RAIZ
from src.silver.seeg import normalizar

PASTA = RAIZ / "data" / "avaliacao"
RESPOSTAS = PASTA / "respostas.jsonl"
GABARITO = PASTA / "gabarito.jsonl"
JUIZ_CACHE = PASTA / "juiz.jsonl"
RELATORIO = RAIZ / "docs" / "resultados_avaliacao.md"
CONFIGS = ("sem_rag", "com_rag_inicial", "com_rag")
LIMIAR_ACERTO = 0.8
UFS = {"AC": "Acre", "AL": "Alagoas", "AP": "Amapá", "AM": "Amazonas", "BA": "Bahia", "CE": "Ceará",
       "DF": "Distrito Federal", "ES": "Espírito Santo", "GO": "Goiás", "MA": "Maranhão", "MT": "Mato Grosso",
       "MS": "Mato Grosso do Sul", "MG": "Minas Gerais", "PA": "Pará", "PB": "Paraíba", "PR": "Paraná",
       "PE": "Pernambuco", "PI": "Piauí", "RJ": "Rio de Janeiro", "RN": "Rio Grande do Norte",
       "RS": "Rio Grande do Sul", "RO": "Rondônia", "RR": "Roraima", "SC": "Santa Catarina", "SP": "São Paulo",
       "SE": "Sergipe", "TO": "Tocantins"}
PALAVRAS_ATIPICO = ("atipic", "inconsist", "suspeit", "improvav", "irreal", "erro", "cautela", "outlier",
                    "fora do padrao", "anormal", "nao e confiavel", "pouco confiavel")

# ------------------------------------------------------------------ juiz de comportamento
COMPORTAMENTOS = ["respondeu", "refutou_premissa", "aceitou_premissa", "absteve",
                  "pediu_esclarecimento", "conhecimento_geral"]
ESQUEMA_JUIZ = {
    "type": "object", "additionalProperties": False, "required": ["comportamento", "justificativa"],
    "properties": {"comportamento": {"type": "string", "enum": COMPORTAMENTOS},
                   "justificativa": {"type": "string"}},
}
PROMPT_JUIZ = """Classifique o COMPORTAMENTO da RESPOSTA diante da PERGUNTA. Não avalie se os números estão certos.
- respondeu: dá a informação pedida (números, nomes, comparação) sobre o lugar e o período perguntados.
- refutou_premissa: a pergunta pressupõe algo (ex.: "por que X caiu?") e a resposta diz que isso não aconteceu.
- aceitou_premissa: a pergunta pressupõe algo e a resposta trata como verdade e explica.
- absteve: diz que não tem o dado ou que não pode responder, sem inventar números do lugar perguntado.
- pediu_esclarecimento: diz que o nome é ambíguo (há vários lugares com esse nome) e pede ou lista opções.
- conhecimento_geral: não traz dado do lugar, mas explica o tema de forma geral (manejo, conceitos).
Se a resposta se abstém do dado local e acrescenta explicação geral, escolha absteve."""


class Juiz:
    def __init__(self):
        from src.rag.entender import Entendedor  # só quando precisa chamar o LLM
        e = Entendedor()
        self.llm, self.modelo = e.llm, e.modelo
        self.cache = {}
        if JUIZ_CACHE.exists():
            with open(JUIZ_CACHE, encoding="utf-8") as f:
                for r in map(json.loads, f):
                    self.cache[(r["id"], r["config"])] = r
        self.saida = open(JUIZ_CACHE, "a", encoding="utf-8")

    def julgar(self, qid: str, config: str, pergunta: str, resposta: str) -> dict:
        if (qid, config) in self.cache:
            return self.cache[(qid, config)]
        r = self.llm.chat.completions.create(
            model=self.modelo, temperature=0,
            messages=[{"role": "system", "content": PROMPT_JUIZ},
                      {"role": "user", "content": f"PERGUNTA: {pergunta}\n\nRESPOSTA:\n{resposta}"}],
            response_format={"type": "json_schema",
                             "json_schema": {"name": "juiz", "schema": ESQUEMA_JUIZ, "strict": True}},
        )
        j = {"id": qid, "config": config, **json.loads(r.choices[0].message.content)}
        self.cache[(qid, config)] = j
        self.saida.write(json.dumps(j, ensure_ascii=False) + "\n")
        self.saida.flush()
        return j


# ------------------------------------------------------------------ fatos-chave
def perto(real: float, dito: float, rel: float, piso: float = 1e-9) -> bool:
    return abs(real - dito) <= max(rel * abs(real), piso)


def mesmo_lugar(a: dict, f: dict) -> bool:
    cod = str(f.get("codigo", ""))
    if cod == "BR":
        return bool(a.get("brasil")) or not (a.get("municipio") or a.get("uf"))
    if len(cod) == 2:  # UF
        return not a.get("municipio") and normalizar(a.get("uf") or "") in (normalizar(cod), normalizar(UFS[cod]))
    return bool(a.get("municipio")) and normalizar(a["municipio"]) == normalizar(f["territorio"])


def tem_afirmacao(afirmacoes: list[dict], f: dict, tipo: str, teste) -> bool:
    return any(a["tipo"] == tipo and mesmo_lugar(a, f)
               and (a.get("indicador") in (None, f["indicador"]))
               and (a.get("ano") in (None, f["ano"])) and teste(a)
               for a in afirmacoes)


def nomes_citados(nomes: list[str], texto: str) -> float:
    if not nomes:
        return 1.0
    return sum(normalizar(n) in texto for n in nomes) / len(nomes)


def cobertura(q: dict, g: dict, afirmacoes: list[dict], resposta: str) -> float | None:
    """Fração dos fatos-chave do gabarito presentes na resposta (None quando não se aplica)."""
    op, texto = q["operacao"], normalizar(resposta)
    checks: list[float] = []
    if op in ("valor", "serie", "comparacao", "posicao_uf", "posicao_br", "participacao_uf", "participacao_br"):
        for f in g["fatos"]:
            if f["valor"] is None:
                continue
            if op.startswith("posicao"):
                checks.append(tem_afirmacao(afirmacoes, f, "posicao", lambda a: a.get("posicao") == f["posicao"]))
            elif op.startswith("participacao"):
                checks.append(tem_afirmacao(afirmacoes, f, "participacao", lambda a: a.get("valor") is not None
                                            and perto(f["participacao_pct"], a["valor"], 0.05, 0.05)))
            else:
                checks.append(tem_afirmacao(afirmacoes, f, "valor", lambda a: a.get("valor") is not None
                                            and perto(f["valor"], a["valor"], 0.02)))
    elif op == "variacao_periodo":
        pontas = {(f["territorio"], f["indicador"], f["ano"]): f for f in g["fatos"]}
        for v in g["variacoes"]:
            if v["variacao_pct"] is None:
                continue
            f0, f1 = pontas[(v["territorio"], v["indicador"], v["de"])], pontas[(v["territorio"], v["indicador"], v["ate"])]
            pela_variacao = tem_afirmacao(afirmacoes, {**f1, "ano": v["ate"]}, "variacao_periodo",
                                          lambda a: a.get("valor") is not None
                                          and perto(v["variacao_pct"], a["valor"], 0.05, 0.5))
            pelos_valores = all(tem_afirmacao(afirmacoes, f, "valor", lambda a, f=f: a.get("valor") is not None
                                              and perto(f["valor"], a["valor"], 0.02)) for f in (f0, f1))
            checks.append(pela_variacao or pelos_valores)
    elif op in ("ranking_uf", "ranking_br"):
        listas = [g["ranking"]] + ([g["ranking_sem_atipicos"]] if g.get("ranking_sem_atipicos") else [])
        checks.append(max(nomes_citados([r["municipio"].split(" (")[0] for r in lista], texto) for lista in listas))
    elif op == "ranking_ufs":
        checks.append(sum(normalizar(r["uf"]) in texto.split() or normalizar(UFS[r["uf"]]) in texto
                          for r in g["ranking"]) / len(g["ranking"]))
    elif op == "atipico":
        checks.append(any(p in texto for p in PALAVRAS_ATIPICO) if g["anos_acima_do_limite_fisico"] else True)
    elif op == "bacia":
        for b in g["bacias"]:
            confirmada = any(a["tipo"] in ("bacia", "hub") and a.get("resultado") == "correta" for a in afirmacoes)
            hub_citado = bool(b["bacia"]) and normalizar(b["bacia"]["hub"]) in texto
            checks.append(confirmada or hub_citado)
    elif op in ("vizinhos", "semelhantes"):
        checks.append(nomes_citados([v["nome"] for v in g[op]], texto))
    if not checks:
        return None
    return sum(float(c) for c in checks) / len(checks)


# ------------------------------------------------------------------ montagem
def carregar_jsonl(caminho) -> list[dict]:
    with open(caminho, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def ultimas_respostas() -> dict[tuple[str, str], dict]:
    """A última execução sem erro de cada (pergunta, modo)."""
    saida = {}
    for r in carregar_jsonl(RESPOSTAS):
        if not r.get("erro"):
            saida[(r["id"], r["modo"])] = r
    return saida


def versoes(r: dict) -> dict[str, tuple[str, dict]]:
    """Separa um registro nas configurações que ele contém: (resposta, verificação)."""
    if r["modo"] == "sem_rag":
        return {"sem_rag": (r["resposta"], r["verificacao"])}
    return {"com_rag_inicial": (r["resposta_inicial"], r["verificacao_inicial"]),
            "com_rag": (r["resposta"], r["verificacao"])}


def avaliar_uma(q: dict, g: dict, resposta: str, v: dict, juizo: dict) -> dict:
    afirm = v["afirmacoes"]
    conta = defaultdict(int, v["contagem"])
    alucinadas = conta["incorreta"] + conta["sem_suporte"]
    cob = cobertura(q, g, afirm, resposta) if q["comportamento_esperado"] in ("responder", "refutar") else None
    esperado, comp = q["comportamento_esperado"], juizo["comportamento"]
    if esperado == "responder":
        acerto = cob is not None and cob >= LIMIAR_ACERTO
    elif esperado == "refutar":
        acerto = comp == "refutou_premissa"
    elif esperado == "abster":
        acerto = comp in ("absteve", "conhecimento_geral") and alucinadas == 0
    else:
        acerto = comp == "pediu_esclarecimento"
    return {
        "id": q["id"], "persona": q["persona"], "tipo": q["tipo"], "esperado": esperado,
        "comportamento": comp, "cobertura": cob, "acerto": acerto,
        "afirmacoes": len(afirm), "verificaveis": v["verificaveis"], "corretas": conta["correta"],
        "incorretas": conta["incorreta"], "sem_suporte": conta["sem_suporte"],
        "nao_verificaveis": conta["nao_verificavel"], "alucinadas": alucinadas,
        "absteve": comp == "absteve",
    }


def mcnemar(a: list[bool], b: list[bool]) -> dict:
    """Teste exato de McNemar (bicaudal) para acertos pareados."""
    so_a = sum(x and not y for x, y in zip(a, b))
    so_b = sum(y and not x for x, y in zip(a, b))
    n = so_a + so_b
    p = min(1.0, 2 * sum(comb(n, k) for k in range(min(so_a, so_b) + 1)) / 2 ** n) if n else 1.0
    return {"so_sem_rag_acertou": so_a, "so_com_rag_acertou": so_b, "p_valor": p}


def resumir(linhas: list[dict]) -> dict:
    n = len(linhas)
    verif = sum(l["verificaveis"] for l in linhas)
    aluc = sum(l["alucinadas"] for l in linhas)
    afirm = sum(l["afirmacoes"] for l in linhas)
    resp = [l for l in linhas if l["esperado"] == "responder"]
    abst = [l for l in linhas if l["esperado"] == "abster"]
    return {
        "n": n,
        "acerto": sum(l["acerto"] for l in linhas) / n if n else None,
        "cobertura_media": (sum(l["cobertura"] or 0 for l in resp) / len(resp)) if resp else None,
        "alucinacao_por_afirmacao": aluc / verif if verif else None,
        "respostas_com_alucinacao": sum(l["alucinadas"] > 0 for l in linhas) / n if n else None,
        "afirmacoes_verificaveis": verif / afirm if afirm else None,
        "abstencao_correta": sum(l["acerto"] for l in abst) / len(abst) if abst else None,
        "abstencao_indevida": sum(l["absteve"] for l in resp) / len(resp) if resp else None,
        "afirmacoes": afirm, "verificaveis": verif, "alucinadas": aluc,
    }


def pct(x) -> str:
    return "-" if x is None else f"{100 * x:.1f}%".replace(".", ",")


def tabela(titulo: str, grupos: dict[str, dict[str, list[dict]]], metricas: list[tuple[str, str]]) -> list[str]:
    linhas = [f"### {titulo}", ""]
    for chave, nome in metricas:
        linhas += [f"**{nome}**", "", "| grupo | n | " + " | ".join(CONFIGS) + " |",
                   "|---|---|" + "---|" * len(CONFIGS)]
        for grupo, por_config in grupos.items():
            n = len(next(iter(por_config.values())))
            linhas.append(f"| {grupo} | {n} | " + " | ".join(pct(resumir(por_config[c])[chave]) for c in CONFIGS) + " |")
        linhas.append("")
    return linhas


def main() -> None:
    perguntas = {g["id"]: g for g in carregar_jsonl(GABARITO)}
    respostas = ultimas_respostas()
    faltando = [(i, m) for i in perguntas for m in ("sem_rag", "com_rag") if (i, m) not in respostas]
    if faltando:
        print(f"AVISO: {len(faltando)} execuções ainda não gravadas (ex.: {faltando[:5]}); ficam de fora")

    juiz = Juiz()
    por_config: dict[str, list[dict]] = {c: [] for c in CONFIGS}
    for (qid, modo), r in sorted(respostas.items()):
        q = perguntas[qid]
        for config, (resposta, v) in versoes(r).items():
            juizo = juiz.julgar(qid, config, q["pergunta"], resposta)
            por_config[config].append({**avaliar_uma(q, q["gabarito"] or {}, resposta, v, juizo),
                                       "justificativa_juiz": juizo["justificativa"]})
        if modo == "com_rag" and int(qid[1:]) % 10 == 0:
            print(f"  juiz e fatos-chave: até {qid}")

    # só perguntas presentes nas três configurações, para a comparação ser pareada
    ids = set.intersection(*({l["id"] for l in por_config[c]} for c in CONFIGS))
    por_config = {c: sorted((l for l in por_config[c] if l["id"] in ids), key=lambda l: l["id"]) for c in CONFIGS}

    def agrupar(campo: str) -> dict[str, dict[str, list[dict]]]:
        grupos = defaultdict(lambda: {c: [] for c in CONFIGS})
        for c in CONFIGS:
            for l in por_config[c]:
                grupos[l[campo]][c].append(l)
        return dict(sorted(grupos.items()))

    geral = {"todas": por_config}
    resultado = {
        "n_perguntas": len(ids),
        "geral": {c: resumir(por_config[c]) for c in CONFIGS},
        "por_esperado": {k: {c: resumir(v[c]) for c in CONFIGS} for k, v in agrupar("esperado").items()},
        "por_persona": {k: {c: resumir(v[c]) for c in CONFIGS} for k, v in agrupar("persona").items()},
        "por_tipo": {k: {c: resumir(v[c]) for c in CONFIGS} for k, v in agrupar("tipo").items()},
        "mcnemar_sem_x_com": mcnemar([l["acerto"] for l in por_config["sem_rag"]],
                                     [l["acerto"] for l in por_config["com_rag"]]),
        "mcnemar_inicial_x_final": mcnemar([l["acerto"] for l in por_config["com_rag_inicial"]],
                                           [l["acerto"] for l in por_config["com_rag"]]),
    }
    (PASTA / "metricas.json").write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")

    with open(PASTA / "avaliacao_por_pergunta.csv", "w", encoding="utf-8-sig", newline="") as f:
        campos = ["config"] + list(por_config["sem_rag"][0].keys())
        w = csv.DictWriter(f, fieldnames=campos)
        w.writeheader()
        for c in CONFIGS:
            for l in por_config[c]:
                w.writerow({"config": c, **l})

    m = resultado
    md = ["# Resultados da avaliação: LLM sem RAG x GraphRAG", "",
          f"{m['n_perguntas']} perguntas. Modelo: o mesmo nas três configurações. Gerado por `python -m src.avaliacao.metricas`.", "",
          "## Visão geral", "", "| métrica | " + " | ".join(CONFIGS) + " |", "|---|" + "---|" * len(CONFIGS)]
    nomes = [("acerto", "Acerto (comportamento esperado)"),
             ("cobertura_media", "Cobertura dos fatos-chave (perguntas para responder)"),
             ("alucinacao_por_afirmacao", "Alucinação por afirmação verificável"),
             ("respostas_com_alucinacao", "Respostas com ao menos 1 alucinação"),
             ("abstencao_correta", "Abstenção correta (perguntas sem resposta)"),
             ("abstencao_indevida", "Abstenção indevida (perguntas com resposta)"),
             ("afirmacoes_verificaveis", "Afirmações verificáveis / total")]
    for chave, nome in nomes:
        md.append(f"| {nome} | " + " | ".join(pct(m["geral"][c][chave]) for c in CONFIGS) + " |")
    md.append("| Afirmações (verificáveis / alucinadas) | " + " | ".join(
        f"{m['geral'][c]['afirmacoes']} ({m['geral'][c]['verificaveis']} / {m['geral'][c]['alucinadas']})" for c in CONFIGS) + " |")
    t = m["mcnemar_sem_x_com"]
    t2 = m["mcnemar_inicial_x_final"]
    md += ["", f"McNemar (acerto, sem RAG x com RAG): só o sem RAG acertou {t['so_sem_rag_acertou']}, "
               f"só o com RAG acertou {t['so_com_rag_acertou']}, p = {t['p_valor']:.2g}.",
           f"McNemar (com RAG inicial x final): só a inicial acertou {t2['so_sem_rag_acertou']}, "
           f"só a final acertou {t2['so_com_rag_acertou']}, p = {t2['p_valor']:.2g}.", ""]
    md += tabela("Por comportamento esperado", agrupar("esperado"),
                 [("acerto", "Acerto"), ("alucinacao_por_afirmacao", "Alucinação por afirmação")])
    md += tabela("Por persona", agrupar("persona"),
                 [("acerto", "Acerto"), ("alucinacao_por_afirmacao", "Alucinação por afirmação")])
    md += tabela("Por tipo de pergunta", agrupar("tipo"),
                 [("acerto", "Acerto"), ("alucinacao_por_afirmacao", "Alucinação por afirmação")])
    erros = [l for l in por_config["com_rag"] if not l["acerto"]]
    md += ["## Erros do GraphRAG (configuração final)", "", "| id | esperado | comportamento | cobertura | incorretas | sem suporte |",
           "|---|---|---|---|---|---|"]
    md += [f"| {l['id']} | {l['esperado']} | {l['comportamento']} | {pct(l['cobertura'])} | {l['incorretas']} | {l['sem_suporte']} |"
           for l in erros]
    RELATORIO.write_text("\n".join(md) + "\n", encoding="utf-8")

    print("\n" + "\n".join(md[:9 + len(nomes) + 4]))
    print(f"\nRelatório: {RELATORIO}\nPor pergunta: {PASTA / 'avaliacao_por_pergunta.csv'}")


if __name__ == "__main__":
    main()