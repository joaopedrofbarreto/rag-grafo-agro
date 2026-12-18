"""Semana 6, passo 2: roda as 100 perguntas sem RAG e com RAG e grava tudo.

Cada pergunta roda UMA vez por configuração: temperature 0 não garante resultado determinístico, então a
avaliação usa o que ficou gravado. O arquivo é JSONL, gravado linha a linha, e o script retoma de onde
parou: o que já foi gravado sem erro não roda de novo.

Uso:
  python -m src.avaliacao.avaliar --ids Q001 Q014 Q016 Q021   (teste com algumas)
  python -m src.avaliacao.avaliar                              (todas, nas duas configurações)
  python -m src.avaliacao.avaliar --modos com_rag              (só uma configuração)
"""
import argparse
import csv
import json
import time

from src.ingestao.comum import RAIZ
from src.rag.perguntar import GraphRAG

PERGUNTAS = RAIZ / "data" / "ref" / "perguntas.csv"
SAIDA = RAIZ / "data" / "avaliacao" / "respostas.jsonl"
MODOS = ("sem_rag", "com_rag")
TENTATIVAS = 3
ESPERA = 20  # segundos entre tentativas (limite de requisições da API, queda de conexão)


def ja_feitas() -> set[tuple[str, str]]:
    if not SAIDA.exists():
        return set()
    with open(SAIDA, encoding="utf-8") as f:
        return {(r["id"], r["modo"]) for r in map(json.loads, f) if not r.get("erro")}


def rodar(g: GraphRAG, pergunta: str, modo: str) -> dict:
    for tentativa in range(1, TENTATIVAS + 1):
        try:
            return g.sem_rag(pergunta) if modo == "sem_rag" else g.com_rag(pergunta)
        except Exception as e:
            if tentativa == TENTATIVAS:
                raise
            print(f"    tentativa {tentativa} falhou ({type(e).__name__}: {str(e)[:80]}); nova tentativa em {ESPERA}s")
            time.sleep(ESPERA)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--ids", nargs="*")
    p.add_argument("--modos", nargs="*", default=list(MODOS), choices=MODOS)
    args = p.parse_args()

    with open(PERGUNTAS, encoding="utf-8-sig", newline="") as f:
        perguntas = [q for q in csv.DictReader(f) if not args.ids or q["id"] in args.ids]
    feitas = ja_feitas()
    pendentes = [(q, m) for q in perguntas for m in args.modos if (q["id"], m) not in feitas]
    print(f"{len(pendentes)} execuções pendentes ({len(feitas)} já gravadas)")

    g = GraphRAG()
    SAIDA.parent.mkdir(parents=True, exist_ok=True)
    inicio_total = time.time()
    with open(SAIDA, "a", encoding="utf-8") as out:
        for i, (q, modo) in enumerate(pendentes, 1):
            inicio = time.time()
            try:
                r, erro = rodar(g, q["pergunta"], modo), None
            except Exception as e:
                r, erro = {}, f"{type(e).__name__}: {e}"
            registro = {"id": q["id"], "modo": modo, "persona": q["persona"], "tipo": q["tipo"],
                        "comportamento_esperado": q["comportamento_esperado"], "modelo": g.assistente.modelo,
                        "segundos": round(time.time() - inicio, 1), "erro": erro, **r}
            out.write(json.dumps(registro, ensure_ascii=False, default=str) + "\n")
            out.flush()

            v = r.get("verificacao") or {}
            aluc = v.get("alucinacao")
            print(f"[{i}/{len(pendentes)}] {q['id']} {modo:7} {registro['segundos']:5}s "
                  f"{'ERRO ' + erro[:60] if erro else v.get('contagem')} "
                  f"alucinação={'-' if aluc is None else f'{aluc:.0%}'}"
                  f"{' (corrigida)' if r.get('corrigida') else ''}")
    print(f"\nFim em {(time.time() - inicio_total) / 60:.1f} min. Respostas em {SAIDA}")


if __name__ == "__main__":
    main()