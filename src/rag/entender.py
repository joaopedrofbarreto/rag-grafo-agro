"""Semana 5, passo 1: entender a pergunta.

Híbrido, para o LLM nunca inventar um código:
  - o LLM extrai só o que está escrito (municípios, UFs, anos, tipo de pergunta) e escolhe os
    indicadores numa lista fechada (os códigos do catálogo), com saída num esquema JSON estrito;
  - o código resolve municípios e UFs no grafo (nome normalizado + UF) e marca o que é ambíguo
    ou não foi encontrado. Temas fora dos indicadores viram motivo de abstenção.
  - nome que é estado e município ao mesmo tempo (Rio de Janeiro, São Paulo), sem "cidade" ou "estado"
    na pergunta: busca os dois, e a resposta explica a diferença.

Uso (teste): python -m src.rag.entender
"""
import difflib
import json
import os
import re
from dataclasses import asdict, dataclass, field

from dotenv import load_dotenv
from openai import OpenAI

from src.grafo.ficha import conectar
from src.ingestao.comum import RAIZ
from src.silver.seeg import normalizar

CATALOGO = json.loads((RAIZ / "data" / "ref" / "catalogo.json").read_text(encoding="utf-8-sig"))
INDICADORES = list(CATALOGO["indicadores"])
TIPOS = ["valor", "serie", "comparacao", "ranking", "contexto_regional", "outro"]
ANOS_COBERTOS = range(2010, 2026)

ESQUEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["municipios", "ufs", "brasil", "indicadores", "temas_sem_indicador", "anos", "tipo"],
    "properties": {
        "municipios": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["nome", "uf"],
            "properties": {"nome": {"type": "string"}, "uf": {"type": ["string", "null"]}}}},
        "ufs": {"type": "array", "items": {"type": "string"}},
        "brasil": {"type": "boolean"},
        "indicadores": {"type": "array", "items": {"type": "string", "enum": INDICADORES}},
        "temas_sem_indicador": {"type": "array", "items": {"type": "string"}},
        "anos": {"type": "array", "items": {"type": "integer"}},
        "tipo": {"type": "string", "enum": TIPOS},
    },
}


def montar_prompt() -> str:
    lista = "\n".join(
        f"- {cod}: {v['definicao']} Sinônimos: {', '.join(v['sinonimos'])}."
        for cod, v in CATALOGO["indicadores"].items()
    )
    return f"""Você extrai informações de perguntas sobre estatísticas agropecuárias de municípios brasileiros.
Devolva apenas o que está escrito na pergunta; não complete nada com conhecimento próprio.
- municipios: cada município citado, com o nome como escrito; uf = sigla só se a pergunta indicar o estado, senão null.
- ufs: estados citados como recorte (ex.: "em Minas Gerais" -> "MG").
- Rio de Janeiro e São Paulo são nomes de estado e de município ao mesmo tempo: se a pergunta não disser "cidade"
  nem "estado", coloque o nome em municipios E em ufs.
- brasil: true se a pergunta pede o Brasil como recorte.
- indicadores: escolha na lista abaixo os indicadores que a pergunta pede (pode ser mais de um).
- temas_sem_indicador: temas perguntados que não correspondem a nenhum indicador da lista (ex.: preço do leite).
- anos: anos citados; "último ano", "hoje" ou nenhum ano -> lista vazia; "entre 2015 e 2020" -> [2015, 2020].
- tipo: valor (um número), serie (evolução no tempo), comparacao (entre lugares), ranking (maiores/menores),
  contexto_regional (posição, bacia, vizinhos, parecidos) ou outro.

Indicadores disponíveis:
{lista}"""


@dataclass
class Entendimento:
    pergunta: str
    municipios: list = field(default_factory=list)        # [{cod, nome, uf}]
    ambiguos: list = field(default_factory=list)          # [{nome, opcoes: [...]}]
    nao_encontrados: list = field(default_factory=list)   # [{nome, sugestoes: [...]}]
    ufs: list = field(default_factory=list)               # [{codigo, sigla, nome}]
    brasil: bool = False
    indicadores: list = field(default_factory=list)
    temas_sem_indicador: list = field(default_factory=list)
    anos: list = field(default_factory=list)
    anos_fora_da_cobertura: list = field(default_factory=list)
    tipo: str = "outro"


class Entendedor:
    def __init__(self):
        load_dotenv(RAIZ / ".env")
        # timeout: uma chamada pendurada falha em 1 minuto em vez de congelar a plataforma
        self.llm = OpenAI(api_key=os.environ["OPENAI_API_KEY"],
                          base_url=os.environ.get("OPENAI_BASE_URL") or None,
                          timeout=60, max_retries=2)
        self.modelo = os.environ.get("LLM_MODELO", "gpt-4o-mini")
        self.prompt = montar_prompt()
        driver = conectar()
        with driver.session() as s:
            self.municipios = s.run("MATCH (m:Municipio) RETURN m.codigo AS cod, m.nome AS nome, "
                                    "m.nome_normalizado AS chave, m.uf_sigla AS uf").data()
            self.ufs_grafo = s.run("MATCH (u:UF) RETURN u.codigo AS codigo, u.sigla AS sigla, "
                                   "u.nome AS nome").data()
        driver.close()

    def extrair(self, pergunta: str) -> dict:
        resposta = self.llm.chat.completions.create(
            model=self.modelo, temperature=0,
            messages=[{"role": "system", "content": self.prompt}, {"role": "user", "content": pergunta}],
            response_format={"type": "json_schema",
                             "json_schema": {"name": "entendimento", "schema": ESQUEMA, "strict": True}},
        )
        return json.loads(resposta.choices[0].message.content)

    def resolver_municipio(self, nome: str, uf: str | None):
        chave = normalizar(nome)
        candidatos = [m for m in self.municipios if m["chave"] == chave]
        if uf:
            candidatos = [m for m in candidatos if m["uf"] == uf.upper()]
        if len(candidatos) == 1:
            return "ok", candidatos[0]
        if len(candidatos) > 1:
            return "ambiguo", [f"{m['nome']} ({m['uf']})" for m in candidatos]
        universo = [m for m in self.municipios if not uf or m["uf"] == uf.upper()]
        parecidos = difflib.get_close_matches(chave, [m["chave"] for m in universo], n=3, cutoff=0.75)
        return "nao_encontrado", [f"{m['nome']} ({m['uf']})" for m in universo if m["chave"] in parecidos]

    def resolver_uf(self, texto: str):
        t = normalizar(texto)
        for u in self.ufs_grafo:
            if t in (u["sigla"].lower(), normalizar(u["nome"])):
                return u
        return None

    def uf_citada(self, texto_uf: str | None, texto: str) -> bool:
        """A UF só vale se estiver escrita na pergunta (sigla ou nome), nunca deduzida pelo LLM.
        `texto` é a pergunta NORMALIZADA e SEM os nomes dos municípios (senão "Patos de Minas" vira MG)."""
        if not texto_uf:
            return False
        u = self.resolver_uf(texto_uf)
        if not u:
            return False
        if re.search(rf"\b{u['sigla'].lower()}\b", texto) or normalizar(u["nome"]) in texto:
            return True
        return u["sigla"] == "MG" and re.search(r"\bminas\b", texto) is not None   # "em Minas"

    def entender(self, pergunta: str) -> Entendimento:
        bruto = self.extrair(pergunta)
        texto = normalizar(pergunta)
        for m in bruto["municipios"]:
            texto = texto.replace(normalizar(m["nome"]), " ")    # tira os nomes de município
        e = Entendimento(pergunta=pergunta, brasil=bruto["brasil"], indicadores=bruto["indicadores"],
                         temas_sem_indicador=bruto["temas_sem_indicador"], tipo=bruto["tipo"])
        for m in bruto["municipios"]:
            uf = m["uf"] if self.uf_citada(m["uf"], texto) else None   # ignora UF deduzida
            situacao, resultado = self.resolver_municipio(m["nome"], uf)
            if situacao == "ok":
                e.municipios.append(resultado | {"chave": None})
            elif situacao == "ambiguo":
                e.ambiguos.append({"nome": m["nome"], "opcoes": resultado})
            else:
                e.nao_encontrados.append({"nome": m["nome"], "sugestoes": resultado})
        e.municipios = [{k: v for k, v in m.items() if k != "chave"} for m in e.municipios]

        # Correção: a UF é conferida no texto NORMALIZADO (antes era a pergunta original, e nenhum
        # estado passava: "rio de janeiro" nunca aparece em "Rio de Janeiro").
        e.ufs = []
        for t in bruto["ufs"]:
            u = self.resolver_uf(t)
            if u and self.uf_citada(t, texto) and u not in e.ufs:
                e.ufs.append(u)

        # Nome que é estado e município ao mesmo tempo (Rio de Janeiro, São Paulo): sem "cidade" ou
        # "estado" na pergunta, busca os dois e o LLM explica a diferença na resposta.
        texto_pergunta = normalizar(pergunta)
        pede_cidade = re.search(r"\b(cidade|municipio|capital)\b", texto_pergunta)
        pede_estado = re.search(r"\bestado\b", texto_pergunta)
        for u in list(e.ufs):
            situacao, m = self.resolver_municipio(u["nome"], u["sigla"])
            if situacao == "ok" and not pede_estado and all(x["cod"] != m["cod"] for x in e.municipios):
                e.municipios.append({k: v for k, v in m.items() if k != "chave"})
        for m in list(e.municipios):
            for u in self.ufs_grafo:
                if normalizar(u["nome"]) == normalizar(m["nome"]) and not pede_cidade and u not in e.ufs:
                    e.ufs.append(u)

        e.anos = sorted({a for a in bruto["anos"] if a in ANOS_COBERTOS})
        e.anos_fora_da_cobertura = sorted({a for a in bruto["anos"] if a not in ANOS_COBERTOS})
        return e


if __name__ == "__main__":
    entendedor = Entendedor()
    for p in [
        "Quanto leite Juiz de Fora produziu em 2023?",
        "Qual a produtividade das vacas em Castro?",
        "Bom Jesus produz muito leite?",
        "Como evoluiu o rebanho bovino de Minas Gerais entre 2015 e 2024?",
        "Qual o preço do leite pago ao produtor em Patos de Minas?",
        "Quanto metano o gado de leite de Concórdia e Chapecó emite?",
        "Quantas vacas tinha Juiz de Fora em 2005?",
        "Média de produção do Rio de Janeiro de 2010 a 2015",
        "Quanto leite a cidade do Rio de Janeiro produziu em 2020?",
        "Quanto leite o estado de São Paulo produziu em 2020?",
    ]:
        print(json.dumps(asdict(entendedor.entender(p)), ensure_ascii=False, indent=1), "\n")