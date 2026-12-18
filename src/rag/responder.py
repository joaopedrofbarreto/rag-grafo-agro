"""Semana 5, passo 3: a resposta do LLM, com e sem RAG.

  - sem RAG: a pergunta vai direto ao LLM (linha de base da avaliação);
  - com RAG: entender -> recuperar o subgrafo -> o LLM responde livremente, mas todo número,
    posição, tendência, bacia ou hub tem que vir dos fatos, com o id citado ([F2]).
O verificador (passo 4) confere a resposta das duas configurações contra o grafo.

Uso (teste): python -m src.rag.responder
"""
from src.rag.entender import Entendedor
from src.rag.recuperar import Contexto, recuperar

SISTEMA_SEM_RAG = (
    "Você é um assistente que responde perguntas sobre a pecuária leiteira dos municípios brasileiros. "
    "Responda em português, de forma clara, com números quando souber."
)

SISTEMA_RAG = """Você é um assistente sobre a pecuária leiteira dos municípios brasileiros e responde em português, de forma clara.
Você recebe a PERGUNTA, a DATA DE HOJE, os FATOS do grafo de conhecimento (dados oficiais do IBGE e do SEEG, de 2010 a 2025) e os LIMITES dos dados.

Regras:
1. Responda livremente, com suas palavras. Você pode explicar, comparar, calcular (médias, somas, diferenças) e interpretar.
2. Todo número, posição em ranking, participação, variação, tendência, bacia leiteira, hub, vizinho ou município parecido que você citar sobre um lugar tem que estar nos FATOS, com o id citado logo depois, como [F2]. Contas feitas a partir dos FATOS citam os fatos usados.
3. Nunca use números da sua memória sobre municípios, estados ou o Brasil. Se o dado pedido não está nos FATOS, diga que os dados do grafo não permitem afirmar e explique o motivo pelos LIMITES.
4. Se a pergunta for sobre outro assunto ou pedir conhecimento geral (manejo, conceitos, história, a data de hoje), responda normalmente com o seu conhecimento, mas comece esse trecho com "Isto não vem dos dados do grafo:".
5. Valor marcado como atípico: avise que ele parece inconsistente.
6. Sempre diga a unidade e o ano de cada número.
7. Tendência: use só a classificação dos FATOS (crescente, estável ou decrescente, com o % ao ano). Quedas ou altas de um ano para o outro são variação anual, não tendência. Variação acumulada entre dois anos você pode calcular a partir dos valores dos FATOS, dizendo os dois anos.
8. Não use LaTeX nem fórmulas com barra invertida: escreva as contas em texto simples, como "(1.350 + 1.761) ÷ 2 = 1.555,5"."""


class Assistente:
    def __init__(self):
        self.entendedor = Entendedor()
        self.llm, self.modelo = self.entendedor.llm, self.entendedor.modelo

    def conversar(self, sistema: str, usuario: str) -> str:
        r = self.llm.chat.completions.create(
            model=self.modelo, temperature=0,
            messages=[{"role": "system", "content": sistema}, {"role": "user", "content": usuario}],
        )
        return r.choices[0].message.content

    def sem_rag(self, pergunta: str) -> str:
        return self.conversar(SISTEMA_SEM_RAG, pergunta)

    def com_rag(self, pergunta: str) -> tuple[Contexto, str]:
        contexto = recuperar(self.entendedor.entender(pergunta))
        resposta = self.conversar(SISTEMA_RAG, f"PERGUNTA: {pergunta}\n\n{contexto.para_prompt()}")
        return contexto, resposta


if __name__ == "__main__":
    assistente = Assistente()
    for p in [
        "Quanto leite Juiz de Fora produziu em 2023?",
        "Como evoluiu a produtividade das vacas em Castro?",
        "São Caetano do Sul tem quantas vacas ordenhadas?",
        "Quantas vacas tinha Juiz de Fora em 2005?",
    ]:
        print("=" * 100, "\nPERGUNTA:", p)
        print("\n--- SEM RAG ---\n" + assistente.sem_rag(p))
        _, resposta = assistente.com_rag(p)
        print("\n--- COM RAG ---\n" + resposta + "\n")