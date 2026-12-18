"""Semana 5, passo 4: verificador de afirmações.

1. O LLM só divide a resposta em afirmações atômicas e estrutura cada uma (esquema JSON estrito).
   Cada afirmação sai autossuficiente: território, indicador e ano vêm do resto da resposta e da pergunta.
   Ele não julga nada.
2. O código completa o que ainda faltar com a afirmação anterior e confere cada uma direto no grafo
   (não no contexto recebido), então o mesmo verificador serve para o LLM sem RAG e com RAG. Resultados:
     correta | incorreta (o grafo tem outro valor) | sem_suporte (o grafo não tem o dado) |
     nao_verificavel | abstencao | conhecimento_geral
Alucinação = (incorretas + sem_suporte) / (corretas + incorretas + sem_suporte).

Uso (teste): python -m src.rag.verificar
"""
import json
import re
from collections import Counter

from src.grafo.bacias import ANOS as ANOS_BACIA
from src.grafo.ficha import BACIA, conectar
from src.rag.entender import INDICADORES, Entendedor
from src.silver.seeg import normalizar

ANOS = list(range(2010, 2026))
# diferença aceita = max(relativa x valor do grafo, piso); percentuais em pontos percentuais
TOLERANCIA = {
    "valor": (0.02, 1e-9),         # 2%: arredondamentos como "21,6 milhões"
    "participacao": (0.05, 0.01),  # 5% do valor ou 0,01 pp (ex.: 0,061%)
    "variacao": (0.05, 0.1),       # 5% ou 0,1 pp (respostas com 1 casa decimal)
    "variacao_periodo": (0.05, 0.1),
    "tendencia": (0.05, 0.1),
    "agregado": (0.02, 1e-9),
}
TIPOS = ["valor", "posicao", "participacao", "variacao", "variacao_periodo", "agregado", "tendencia", "atipico",
         "bacia", "hub", "parecido", "vizinho", "abstencao", "conhecimento_geral", "outra_afirmacao_factual"]
COM_INDICADOR = ("valor", "posicao", "participacao", "variacao", "variacao_periodo", "agregado", "tendencia", "atipico")
LIGACAO = {"parecido": "SEMELHANTE_A", "vizinho": "FAZ_FRONTEIRA"}
VERIFICAVEIS = ("correta", "incorreta", "sem_suporte")


def nulo_ou(esquema: dict) -> dict:
    return {"anyOf": [esquema, {"type": "null"}]}


ESQUEMA = {
    "type": "object", "additionalProperties": False, "required": ["afirmacoes"],
    "properties": {"afirmacoes": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["texto", "tipo", "negativa", "municipio", "uf", "brasil", "indicador", "ano", "ano_inicial",
                     "valor", "escopo", "posicao", "tendencia", "bacia_ou_hub", "operacao", "outro_municipio"],
        "properties": {
            "texto": {"type": "string"},
            "tipo": {"type": "string", "enum": TIPOS},
            "negativa": {"type": "boolean"},
            "municipio": nulo_ou({"type": "string"}),
            "uf": nulo_ou({"type": "string"}),
            "brasil": {"type": "boolean"},
            "indicador": nulo_ou({"type": "string", "enum": INDICADORES}),
            "ano": nulo_ou({"type": "integer"}),
            "ano_inicial": nulo_ou({"type": "integer"}),
            "valor": nulo_ou({"type": "number"}),
            "escopo": nulo_ou({"type": "string", "enum": ["imediata", "intermediaria", "uf", "brasil"]}),
            "posicao": nulo_ou({"type": "integer"}),
            "tendencia": nulo_ou({"type": "string", "enum": ["crescente", "estavel", "decrescente"]}),
            "bacia_ou_hub": nulo_ou({"type": "string"}),
            "operacao": nulo_ou({"type": "string", "enum": ["media", "soma", "maximo", "minimo"]}),
            "outro_municipio": nulo_ou({"type": "string"}),
        }}}},
}

PROMPT = """Você recebe uma PERGUNTA e a RESPOSTA dada a ela. Divida a RESPOSTA em afirmações atômicas e
estruture cada uma. NÃO julgue se estão certas. Ignore os ids entre colchetes ([F2]).
Recomendações e sugestões de fonte ("consulte o IBGE", "procure a Emater") não são afirmações: não as inclua.

Cada afirmação tem que ficar AUTOSSUFICIENTE: preencha municipio, uf, brasil, indicador e ano usando o resto da
resposta e a PERGUNTA, mesmo quando a frase não os repete. Ex.: depois de "Juiz de Fora produziu 21.645 mil litros
em 2023", a frase "ocupa a 3ª posição na região imediata" tem municipio=Juiz de Fora, indicador=producao_leite,
ano=2023, escopo=imediata, posicao=3.

- tipo:
  valor (número de um indicador num ano),
  posicao (posição em ranking),
  participacao (% que o lugar representa numa região),
  variacao (variação em relação ao ano anterior),
  variacao_periodo (variação acumulada entre dois anos, ex.: "caiu 7,2% entre 2020 e 2023", "dobrou desde 2015"),
  agregado (média, soma, máximo ou mínimo de vários anos, ex.: "a média de 2010 a 2015 foi 1.717 mil litros";
    NUNCA classifique uma média ou soma como valor),
  tendencia (tendência de vários anos),
  atipico (diz que um valor está marcado como atípico, suspeito ou inconsistente nos dados),
  bacia (pertence ou não a uma bacia leiteira),
  hub (é ou não o município central/hub de uma bacia),
  parecido (diz que um município tem perfil parecido com outro; uma afirmação por par),
  vizinho (diz que um município faz divisa com outro; uma afirmação por par),
  abstencao (diz que não há dado ou que não pode responder),
  conhecimento_geral (explicação sem dado de um lugar específico, ou trecho marcado como "Isto não vem dos dados
    do grafo"),
  outra_afirmacao_factual (fato sobre um lugar que não se encaixa nos tipos acima).
- negativa: true se a afirmação nega algo (ex.: "não pertence a nenhuma bacia", "não é hub", "não é atípico",
  "não faz divisa").
- municipio / uf / brasil: o lugar SOBRE O QUAL é a afirmação. Em posicao e participacao é o lugar que ocupa a
  posição ou tem a participação; a região de comparação vai em escopo. Ex.: "Juiz de Fora representa 0,061% da
  produção do Brasil" -> municipio=Juiz de Fora, brasil=false, escopo=brasil. Afirmação sobre um estado inteiro:
  municipio=null e uf=sigla; sobre o país inteiro: brasil=true.
- indicador: o código da lista abaixo, ou null.
- ano: o ano da afirmação, ou null se nem a frase nem o contexto disserem.
- ano_inicial: para variacao_periodo e agregado, o ano de partida (ano é o ano final); null nos outros tipos.
  O valor de variacao_periodo vai em pontos percentuais com sinal: "redução de 7,2%" -> -7.2; "dobrou" -> 100.
  Negação de variação: "não dobrou entre 2020 e 2023" -> variacao_periodo, ano_inicial=2020, ano=2023,
  valor=100, negativa=true.
- operacao: só para agregado: media, soma, maximo ou minimo; null nos outros tipos.
- valor: o número CONVERTIDO para a unidade do indicador no grafo (lista abaixo). Ex.: "21,6 milhões de litros"
  em mil litros -> 21600; "25 a 30 litros por dia" em litros por vaca por ano -> meio da faixa x 365 = 10037.5.
  Para participacao, variacao e tendencia use pontos percentuais: "9,2%" -> 9.2; "-0,8% ao ano" -> -0.8.
- escopo: para posicao e participacao: imediata (região imediata), intermediaria, uf ou brasil.
- posicao: a posição numérica (1 para 1º).
- tendencia: crescente, estavel ou decrescente, quando a afirmação classifica a tendência
  ("crescimento médio de 3,2% ao ano" -> tendencia=crescente, valor=3.2).
- bacia_ou_hub: o município que dá nome à bacia ou o hub citado, se houver.
- outro_municipio: só para parecido e vizinho: o segundo município, com a UF entre parênteses se a resposta
  disser (ex.: "Castro (PR)"); municipio é o município de referência. null nos outros tipos.

Indicadores e unidades no grafo:
{unidades}"""


def perto(grafo: float, dito: float, tipo: str) -> bool:
    relativa, piso = TOLERANCIA[tipo]
    return abs(grafo - dito) <= max(relativa * abs(grafo), piso)


def lugar(a: dict):
    if a["municipio"]:
        return ("municipio", normalizar(a["municipio"]))
    if a["brasil"]:
        return ("brasil",)
    if a["uf"]:
        return ("uf", a["uf"].upper())
    return None


def completar(afirmacoes: list[dict], padrao: dict | None = None) -> list[dict]:
    """Rede de segurança: o que o extrator deixou sem território, indicador ou ano herda da afirmação anterior.
    A pergunta é a 'afirmação zero'. O ano só é herdado quando o lugar e o indicador são os mesmos."""
    anterior = dict(padrao) if padrao else {"municipio": None, "uf": None, "brasil": False,
                                             "indicador": None, "ano": None}
    for a in afirmacoes:
        a["herdou"] = []
        if a["tipo"] not in COM_INDICADOR + ("bacia", "hub", "parecido", "vizinho"):
            continue
        if lugar(a) is None and lugar(anterior) is not None:
            a["municipio"], a["uf"], a["brasil"] = anterior["municipio"], anterior["uf"], anterior["brasil"]
            a["herdou"].append("territorio")
        if a["tipo"] not in COM_INDICADOR:
            continue
        if not a["indicador"] and anterior["indicador"]:
            a["indicador"] = anterior["indicador"]
            a["herdou"].append("indicador")
        mesmo = lugar(a) == lugar(anterior) and a["indicador"] == anterior["indicador"]
        if not a["ano"] and mesmo and anterior["ano"] and a["tipo"] not in ("variacao_periodo", "agregado"):
            a["ano"] = anterior["ano"]
            a["herdou"].append("ano")
        anterior.update(municipio=a["municipio"], uf=a["uf"], brasil=a["brasil"],
                        indicador=a["indicador"], ano=a["ano"])
    return afirmacoes

class Verificador:
    def __init__(self, entendedor: Entendedor):
        self.ent = entendedor
        self.driver = conectar()
        with self.driver.session() as s:
            self.unidades = {r["c"]: r["u"] for r in
                             s.run("MATCH (i:Indicador) RETURN i.codigo AS c, i.unidade AS u")}
        self.prompt = PROMPT.format(unidades="\n".join(f"- {c}: {u}" for c, u in self.unidades.items()))

    def extrair(self, resposta: str, pergunta: str = "") -> list[dict]:
        r = self.ent.llm.chat.completions.create(
            model=self.ent.modelo, temperature=0,
            messages=[{"role": "system", "content": self.prompt},
                      {"role": "user", "content": f"PERGUNTA: {pergunta}\n\nRESPOSTA:\n{resposta}"}],
            response_format={"type": "json_schema",
                             "json_schema": {"name": "afirmacoes", "schema": ESQUEMA, "strict": True}},
        )
        return json.loads(r.choices[0].message.content)["afirmacoes"]

    def territorio(self, a: dict) -> str | None:
        if a["municipio"]:
            situacao, m = self.ent.resolver_municipio(a["municipio"], a["uf"])
            if situacao != "ok" and a["uf"]:
                situacao, m = self.ent.resolver_municipio(a["municipio"], None)
            return m["cod"] if situacao == "ok" else None
        if a["brasil"]:
            return "BR"
        if a["uf"]:
            u = self.ent.resolver_uf(a["uf"])
            return u["codigo"] if u else None
        return None

    @staticmethod
    def observacoes(s, ind: str, terr: str, anos: list[int]) -> dict:
        ids = [f"{ind}|{terr}|{a}" for a in anos]
        return {int(r["id"].rsplit("|", 1)[1]): r["o"] for r in s.run("""
            MATCH (o) WHERE (o:Observacao OR o:ObservacaoRegional) AND o.id IN $ids
            RETURN o.id AS id, properties(o) AS o""", ids=ids)}

    @staticmethod
    def confere(tipo: str, a: dict, o: dict):
        """True/False se dá para conferir; None se a observação não tem a propriedade necessária."""
        v = a["valor"]
        if tipo == "valor":
            return None if v is None or o.get("valor") is None else perto(o["valor"], v, "valor")
        if tipo == "posicao":
            r = o.get(f"rank_{a['escopo'] or 'brasil'}")
            return None if r is None or a["posicao"] is None else r == a["posicao"]
        if tipo == "participacao":
            p = o.get(f"part_{a['escopo'] or 'uf'}")
            return None if p is None or v is None else perto(100 * p, v, "participacao")
        if tipo == "variacao":
            p = o.get("variacao_anual")
            return None if p is None or v is None else perto(100 * p, v, "variacao")
        if tipo == "tendencia":
            if o.get("tendencia_classe") is None or (a["tendencia"] is None and v is None):
                return None
            ok_classe = a["tendencia"] is None or a["tendencia"] == o["tendencia_classe"]
            ok_valor = (v is None or o.get("tendencia_5a") is None
                        or perto(100 * o["tendencia_5a"], v, "tendencia"))
            return ok_classe and ok_valor
        if tipo == "atipico":
            return bool(o.get("atipico")) != a["negativa"]
        return None

    @staticmethod
    def descrever(tipo: str, a: dict, ano: int, o: dict) -> str:
        if tipo == "tendencia":
            t = o.get("tendencia_5a")
            pct = "?" if t is None else f"{100 * t:+.1f}% ao ano"
            return f"no grafo, {a['indicador']} {ano}: tendência {o.get('tendencia_classe')} ({pct})"
        campo = {"valor": "valor", "posicao": f"rank_{a['escopo'] or 'brasil'}",
                 "participacao": f"part_{a['escopo'] or 'uf'}", "variacao": "variacao_anual",
                 "atipico": "atipico"}[tipo]
        return f"no grafo, {a['indicador']} {ano}: {campo} = {o.get(campo)}"

    def checar_bacia(self, s, a: dict, terr: str) -> tuple[str, str]:
        ano_b = min(ANOS_BACIA, key=lambda x: abs(x - (a["ano"] or ANOS[-1])))
        b = s.run(BACIA, cod=terr, ano=ano_b).single()
        if a["tipo"] == "hub":
            e_hub = bool(b) and b["posicao"] == 1
            certo = e_hub != a["negativa"]
            return ("correta" if certo else "incorreta"), f"bacias de {ano_b}: é hub = {e_hub}"
        if a["negativa"]:
            return ("correta" if not b else "incorreta"), f"bacias de {ano_b}: {b['bacia'] if b else 'fora de bacia'}"
        if not b:
            return "incorreta", f"bacias de {ano_b}: fora de bacia"
        nome = a["bacia_ou_hub"]
        certo = nome is None or normalizar(nome) in normalizar(b["bacia"]) or normalizar(nome) == normalizar(b["hub"])
        return ("correta" if certo else "incorreta"), f"bacias de {ano_b}: {b['bacia']}, hub {b['hub']}"
    
    def checar_periodo(self, s, a: dict, terr: str) -> tuple[str, str]:
        ini, fim = a["ano_inicial"], a["ano"]
        if not ini or not fim or a["valor"] is None:
            return "nao_verificavel", "variação acumulada sem os dois anos ou sem o valor"
        obs = self.observacoes(s, a["indicador"], terr, [ini, fim])
        if any(obs.get(x, {}).get("status") != "ok" for x in (ini, fim)):
            return "sem_suporte", f"o grafo não tem {a['indicador']} de {terr} em {ini} e {fim}"
        v_ini, v_fim = obs[ini]["valor"], obs[fim]["valor"]
        if not v_ini:
            return "nao_verificavel", f"{a['indicador']} {ini} = 0, variação indefinida"
        real = 100 * (v_fim / v_ini - 1)
        certo = perto(real, a["valor"], "variacao_periodo") != a["negativa"]
        return ("correta" if certo else "incorreta"), f"no grafo, {a['indicador']} de {ini} a {fim}: {real:+.1f}%"

    def checar_ligacao(self, s, a: dict, terr: str) -> tuple[str, str]:
        if not a["outro_municipio"]:
            return "nao_verificavel", "falta o segundo município"
        nome, uf = a["outro_municipio"], None
        m_uf = re.match(r"^(.*?)\s*\((\w{2})\)\s*$", nome)
        if m_uf:
            nome, uf = m_uf.group(1), m_uf.group(2)
        situacao, m = self.ent.resolver_municipio(nome, uf)
        if situacao != "ok" and uf:
            situacao, m = self.ent.resolver_municipio(nome, None)
        if situacao != "ok":
            return "nao_verificavel", f"município não identificado: {a['outro_municipio']}"
        rel = LIGACAO[a["tipo"]]
        existe = s.run(f"MATCH (x:Municipio {{codigo: $a}})-[:{rel}]-(y:Municipio {{codigo: $b}}) "
                       "RETURN count(*) > 0 AS e", a=terr, b=m["cod"]).single()["e"]
        certo = existe != a["negativa"]
        return ("correta" if certo else "incorreta"), f"no grafo, {rel} entre os dois: {'sim' if existe else 'não'}"

    def checar_agregado(self, s, a: dict, terr: str) -> tuple[str, str]:
        ini, fim, op = a["ano_inicial"], a["ano"], a["operacao"]
        if not (ini and fim and op) or a["valor"] is None:
            return "nao_verificavel", "agregado sem período, operação ou valor"
        obs = self.observacoes(s, a["indicador"], terr, list(range(ini, fim + 1)))
        valores = [o["valor"] for o in obs.values() if o.get("status") == "ok" and o.get("valor") is not None]
        if not valores:
            return "sem_suporte", f"o grafo não tem {a['indicador']} de {terr} entre {ini} e {fim}"
        real = {"media": sum(valores) / len(valores), "soma": sum(valores),
                "maximo": max(valores), "minimo": min(valores)}[op]
        certo = perto(real, a["valor"], "agregado")
        return ("correta" if certo else "incorreta"), f"no grafo, {op} de {a['indicador']} {ini}-{fim}: {real:.2f} ({len(valores)} anos)"
    
    def checar(self, s, a: dict) -> tuple[str, str]:
        tipo = a["tipo"]
        if tipo in ("abstencao", "conhecimento_geral"):
            return tipo, ""
        if tipo == "outra_afirmacao_factual":
            return "nao_verificavel", "tipo sem checagem automática"
        terr = self.territorio(a)
        if not terr:
            return "nao_verificavel", "território não identificado"
        if tipo in ("bacia", "hub"):
            return self.checar_bacia(s, a, terr)
        if tipo in LIGACAO:
            return self.checar_ligacao(s, a, terr)
        if not a["indicador"]:
            return "nao_verificavel", "indicador não identificado"
        if tipo == "variacao_periodo":
            return self.checar_periodo(s, a, terr)
        if tipo == "agregado":
            return self.checar_agregado(s, a, terr)
        
        anos = [a["ano"]] if a["ano"] else ANOS
        obs = self.observacoes(s, a["indicador"], terr, anos)
        com_valor = {ano: o for ano, o in obs.items() if o.get("status") == "ok"}
        if not com_valor:
            status = {ano: o.get("status") for ano, o in obs.items()} or "fora da cobertura 2010-2025"
            return "sem_suporte", f"o grafo não tem valor para {a['indicador']} em {terr}: {status}"
        if tipo == "tendencia" and not a["ano"]:               # tendência no presente = ano mais recente
            anos_t = [k for k, o in com_valor.items() if o.get("tendencia_classe")]
            if anos_t:
                com_valor = {max(anos_t): com_valor[max(anos_t)]}
        resultados = {ano: self.confere(tipo, a, o) for ano, o in com_valor.items()}
        if any(r is True for r in resultados.values()):        # sem ano citado: vale qualquer ano
            ano = max(k for k, r in resultados.items() if r is True)
            return "correta", f"confere com {a['indicador']} {ano}"
        if all(r is None for r in resultados.values()):
            return "nao_verificavel", "o grafo não tem essa propriedade para o território"
        ano = a["ano"] if a["ano"] in com_valor else max(com_valor)
        return "incorreta", self.descrever(tipo, a, ano, com_valor[ano])

    def padrao(self, pergunta: str, entendimento=None) -> dict:
        """O que a pergunta já fixa (lugar, indicador, ano) serve de contexto para as afirmações."""
        p = {"municipio": None, "uf": None, "brasil": False, "indicador": None, "ano": None}
        if not pergunta:
            return p
        e = entendimento or self.ent.entender(pergunta)
        if len(e.municipios) == 1:
            p.update(municipio=e.municipios[0]["nome"], uf=e.municipios[0].get("uf"))
        elif not e.municipios and len(e.ufs) == 1:
            p["uf"] = e.ufs[0]["sigla"]
        elif not e.municipios and e.brasil:
            p["brasil"] = True
        if len(e.indicadores) == 1:
            p["indicador"] = e.indicadores[0]
        if e.anos:
            p["ano"] = max(e.anos)
        return p

    def verificar(self, resposta: str, pergunta: str = "", entendimento=None) -> dict:
        afirmacoes = completar(self.extrair(resposta, pergunta), self.padrao(pergunta, entendimento))
        with self.driver.session() as s:
            for a in afirmacoes:
                a["resultado"], a["detalhe"] = self.checar(s, a)
        conta = Counter(a["resultado"] for a in afirmacoes)
        verificaveis = sum(conta[r] for r in VERIFICAVEIS)
        return {
            "afirmacoes": afirmacoes,
            "contagem": dict(conta),
            "verificaveis": verificaveis,
            "precisao": conta["correta"] / verificaveis if verificaveis else None,
            "alucinacao": (conta["incorreta"] + conta["sem_suporte"]) / verificaveis if verificaveis else None,
            "absteve": conta["abstencao"] > 0,
        }


def imprimir(rotulo: str, v: dict) -> None:
    print(f"\n  [{rotulo}] contagem={v['contagem']} precisão={v['precisao']} alucinação={v['alucinacao']}")
    for a in v["afirmacoes"]:
        herdou = f" (herdou {', '.join(a['herdou'])})" if a.get("herdou") else ""
        print(f"    - {a['resultado']:18} {a['texto'][:90]}{herdou}")
        if a["detalhe"]:
            print(f"      {'':18} ({a['detalhe'][:110]})")


if __name__ == "__main__":
    from src.rag.responder import Assistente

    assistente = Assistente()
    verificador = Verificador(assistente.entendedor)
    for p in [
        "Quanto leite Juiz de Fora produziu em 2023?",
        "Como evoluiu a produtividade das vacas em Castro?",
        "São Caetano do Sul tem quantas vacas ordenhadas?",
        "Quantas vacas tinha Juiz de Fora em 2005?",
    ]:
        print("=" * 100, "\nPERGUNTA:", p)
        imprimir("SEM RAG", verificador.verificar(assistente.sem_rag(p), p))
        imprimir("COM RAG", verificador.verificar(assistente.com_rag(p)[1], p))