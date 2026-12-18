"""Semana 5, passo 5: o GraphRAG completo.

entender -> recuperar -> responder -> verificar -> (corrigir uma vez) -> resposta final
O LLM responde livremente; o grafo restringe: toda afirmação é conferida no grafo e as incorretas ou sem
suporte voltam para o LLM com o motivo, uma única vez. O que continuar sem confirmação vira aviso.

Uso:
  python -m src.rag.perguntar "Quanto leite Juiz de Fora produziu em 2023?"
  python -m src.rag.perguntar "..." --detalhes          fatos, limites e cada afirmação verificada
  python -m src.rag.perguntar "..." --sem-rag           LLM sozinho, com a mesma verificação
  python -m src.rag.perguntar "..." --injetar "texto"   troca a 1ª resposta por um texto (testa a correção)
"""
import argparse
from dataclasses import asdict
from datetime import date
from src.rag.recuperar import recuperar
from src.rag.responder import SISTEMA_RAG, Assistente
from src.rag.verificar import Verificador, imprimir

PROBLEMAS = ("incorreta", "sem_suporte")

CORRECAO = """{original}

SUA RESPOSTA ANTERIOR:
{resposta}

O verificador conferiu essa resposta no grafo e estas afirmações NÃO foram confirmadas:
{problemas}

Reescreva a resposta completa seguindo as mesmas regras. Corrija cada afirmação listada usando só os FATOS
acima; se o dado não está nos FATOS, retire a afirmação ou diga que os dados não permitem afirmar.
Mantenha as afirmações que não foram listadas."""


def listar(afirmacoes: list[dict]) -> str:
    return "\n".join(f'- "{a["texto"]}" ({a["resultado"]}; {a["detalhe"]})' for a in afirmacoes)


class GraphRAG:
    def __init__(self):
        self.assistente = Assistente()
        self.verificador = Verificador(self.assistente.entendedor)

    def sem_rag(self, pergunta: str) -> dict:
        resposta = self.assistente.sem_rag(pergunta)
        return {"pergunta": pergunta, "modo": "sem_rag", "resposta": resposta,
                "verificacao": self.verificador.verificar(resposta, pergunta)}

    def com_rag(self, pergunta: str, corrigir: bool = True, injetar: str | None = None) -> dict:
        entendimento = self.assistente.entendedor.entender(pergunta)
        contexto = recuperar(entendimento)
        original = f"PERGUNTA: {pergunta}\n\nDATA DE HOJE: {date.today():%d/%m/%Y}\n\n{contexto.para_prompt()}"
        resposta = injetar or self.assistente.conversar(SISTEMA_RAG, original)
        verificacao = self.verificador.verificar(resposta, pergunta, entendimento)
        r = {"pergunta": pergunta, "modo": "com_rag", "entendimento": asdict(entendimento),
             "fatos": contexto.fatos, "limites": contexto.abstencoes,
             "resposta_inicial": resposta, "verificacao_inicial": verificacao, "corrigida": False}

        problemas = [a for a in verificacao["afirmacoes"] if a["resultado"] in PROBLEMAS]
        if corrigir and problemas:
            resposta = self.assistente.conversar(SISTEMA_RAG, CORRECAO.format(
                original=original, resposta=resposta, problemas=listar(problemas)))
            verificacao = self.verificador.verificar(resposta, pergunta, entendimento)
            r["corrigida"] = True

        restantes = [a for a in verificacao["afirmacoes"] if a["resultado"] in PROBLEMAS]
        if restantes:
            resposta += "\n\nAtenção, não confirmado pelo grafo:\n" + "\n".join(f"- {a['texto']}" for a in restantes)
        r.update(resposta=resposta, verificacao=verificacao, avisos=[a["texto"] for a in restantes])
        return r


def pct(x) -> str:
    return "-" if x is None else f"{x:.0%}"


def main() -> None:
    p = argparse.ArgumentParser(description="Pergunte ao GraphRAG da pecuária leiteira.")
    p.add_argument("pergunta")
    p.add_argument("--sem-rag", action="store_true")
    p.add_argument("--sem-correcao", action="store_true")
    p.add_argument("--detalhes", action="store_true")
    p.add_argument("--injetar", default=None)
    args = p.parse_args()

    g = GraphRAG()
    if args.sem_rag:
        r = g.sem_rag(args.pergunta)
    else:
        r = g.com_rag(args.pergunta, corrigir=not args.sem_correcao, injetar=args.injetar)

    if args.detalhes and r["modo"] == "com_rag":
        print("\nFATOS RECUPERADOS:")
        for f in r["fatos"]:
            print(f"  [{f['id']}] {f['texto']}")
        for limite in r["limites"]:
            print(f"  LIMITE: {limite}")
        if r["corrigida"]:
            print("\nPRIMEIRA RESPOSTA:\n" + r["resposta_inicial"])
            imprimir("VERIFICAÇÃO DA PRIMEIRA", r["verificacao_inicial"])

    print("\nRESPOSTA:\n" + r["resposta"])
    v = r["verificacao"]
    print(f"\n[verificação] {v['contagem']} | precisão {pct(v['precisao'])} | alucinação {pct(v['alucinacao'])}")
    if r.get("corrigida"):
        print("[a primeira resposta tinha afirmações não confirmadas e foi corrigida uma vez]")
    if args.detalhes:
        imprimir("VERIFICAÇÃO FINAL", v)


if __name__ == "__main__":
    main()