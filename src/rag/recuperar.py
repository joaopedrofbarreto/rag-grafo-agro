"""Semana 5, passo 2: recuperar o subgrafo (os fatos que o LLM recebe).

A partir do Entendimento, busca no grafo:
  - por município: valor de cada indicador e ano, com ranking, percentil, participação,
    variação, tendência, alerta de atípico e fonte; bacia leiteira, vizinhos e parecidos;
  - por UF ou Brasil: o total regional (ObservacaoRegional) com a cobertura;
  - em perguntas de ranking: os 10 maiores da UF ou do Brasil;
  - a semântica de cada indicador (definição, unidade, limitações, confiabilidade).
Cada fato tem um id (F1, F2...) que o LLM cita e o verificador confere.

Uso (teste): python -m src.rag.recuperar
"""
from dataclasses import dataclass, field

from src.grafo.bacias import ANOS as ANOS_BACIA
from src.grafo.ficha import BACIA, HOTSPOT, SEMELHANTES, VIZINHOS, br, conectar
from src.rag.entender import CATALOGO, Entendedor, Entendimento

ANOS = list(range(2010, 2026))
TOP_N = 10

OBS = """
    MATCH (o {id: $id})-[:DO_INDICADOR]->(i:Indicador)
    WHERE o:Observacao OR o:ObservacaoRegional
    OPTIONAL MATCH (o)-[:VEM_DE]->(:Arquivo)-[:DA_FONTE]->(f:Fonte)
    RETURN properties(o) AS o, i.unidade AS unidade, f.codigo AS fonte
"""
ULTIMO_ANO = """
    MATCH (o) WHERE (o:Observacao OR o:ObservacaoRegional) AND o.id IN $ids AND o.status = 'ok'
    RETURN o.id AS id
"""
RANKING = """
    MATCH (o:Observacao)-[:DO_INDICADOR]->(:Indicador {codigo: $ind}),
          (o)-[:NO_ANO]->(:Ano {valor: $ano}), (o)-[:NO_TERRITORIO]->(m:Municipio)
    WITH o, m, CASE WHEN $uf IS NULL THEN o.rank_brasil ELSE o.rank_uf END AS posicao
    WHERE posicao <= $n AND ($uf IS NULL OR m.uf_sigla = $uf)
    RETURN m.nome AS nome, m.uf_sigla AS uf, m.codigo AS cod, o.valor AS valor, posicao
    ORDER BY posicao
"""


@dataclass
class Contexto:
    entendimento: Entendimento
    fatos: list = field(default_factory=list)       # [{id, tipo, texto, ...campos}]
    abstencoes: list = field(default_factory=list)  # motivos em texto

    def adicionar(self, tipo: str, texto: str, **campos) -> str:
        fid = f"F{len(self.fatos) + 1}"
        if "id" in campos:                       # o id da observação não pode sobrescrever o do fato
            campos["obs_id"] = campos.pop("id")
        self.fatos.append({**campos, "id": fid, "tipo": tipo, "texto": texto})
        return fid

    def para_prompt(self) -> str:
        linhas = ["FATOS DO GRAFO (cite o id de cada fato que usar):"]
        linhas += [f"[{f['id']}] {f['texto']}" for f in self.fatos] or ["(nenhum fato recuperado)"]
        if self.abstencoes:
            linhas += ["", "LIMITES (o que os dados não permitem responder):"]
            linhas += [f"- {a}" for a in self.abstencoes]
        return "\n".join(linhas)


def anos_pedidos(s, e: Entendimento, ind: str, codigo: str) -> list[int]:
    """Anos explícitos; intervalo [a, b] em séries; sem ano, o último com dado (ou os últimos 6 em séries)."""
    if e.anos_fora_da_cobertura and not e.anos:
        return []                                # só pediu anos sem dado: não busca outro ano no lugar
    if e.tipo == "serie" and len(e.anos) == 2:
        return list(range(e.anos[0], e.anos[1] + 1))
    if e.anos:
        return e.anos
    ids = [f"{ind}|{codigo}|{a}" for a in ANOS]
    com_dado = sorted(int(r["id"].rsplit("|", 1)[1]) for r in s.run(ULTIMO_ANO, ids=ids))
    if not com_dado:
        return [ANOS[-1]]
    return com_dado[-6:] if e.tipo == "serie" else [com_dado[-1]]


def texto_municipal(nome: str, ind: str, ano: int, o: dict, unidade: str, fonte: str | None) -> str:
    base = f"{nome}, {ind}, {ano}: "
    if o.get("status") != "ok":
        motivo = f"; motivo: {o['motivo']}" if o.get("motivo") else ""
        return base + f"sem valor (status {o.get('status')}{motivo})"
    partes = [f"{br(o['valor'])} {unidade}"]
    if o.get("rank_imediata") is not None:
        partes.append(f"{o['rank_imediata']}º de {o['total_imediata']} na região imediata")
        partes.append(f"{o['rank_uf']}º de {o['total_uf']} na UF")
        partes.append(f"{o['rank_brasil']}º de {o['total_brasil']} no Brasil (percentil {br(o['percentil_brasil'], 1)})")
    if o.get("part_imediata") is not None:
        partes.append(f"participação de {br(100 * o['part_imediata'], 1)}% na região imediata, "
                      f"{br(100 * o['part_uf'], 2)}% na UF e {br(100 * o['part_brasil'], 3)}% no Brasil")
    if o.get("variacao_anual") is not None:
        partes.append(f"variação anual de {br(100 * o['variacao_anual'], 1)}%")
    if o.get("tendencia_5a") is not None:
        classe = {"estavel": "estável"}.get(o["tendencia_classe"], o["tendencia_classe"])
        partes.append(f"tendência de 5 anos {classe} ({br(100 * o['tendencia_5a'], 1)}% ao ano)")
    if o.get("atipico"):
        partes.append(f"ATENÇÃO: valor atípico ({o.get('motivo_atipico')})")
    partes.append(f"fonte: {fonte or 'calculado no projeto a partir de outras observações'}")
    return base + "; ".join(partes)


def recuperar(e: Entendimento) -> Contexto:
    c = Contexto(entendimento=e)
    for a in e.ambiguos:
        c.abstencoes.append(f"O nome '{a['nome']}' existe em mais de um estado: {', '.join(a['opcoes'])}.")
    for n in e.nao_encontrados:
        dica = f" Talvez: {', '.join(n['sugestoes'])}." if n["sugestoes"] else ""
        c.abstencoes.append(f"O município '{n['nome']}' não foi encontrado no cadastro do IBGE.{dica}")
    for t in e.temas_sem_indicador:
        c.abstencoes.append(f"O tema '{t}' não está entre os indicadores dos dados oficiais deste sistema.")
    if e.anos_fora_da_cobertura:
        c.abstencoes.append(f"Os anos {e.anos_fora_da_cobertura} estão fora da cobertura dos dados (2010 a 2025).")

    indicadores = e.indicadores or (["producao_leite"] if (e.municipios or e.ufs or e.brasil) else [])
    driver = conectar()
    with driver.session() as s:
        for ind in indicadores:
            info = CATALOGO["indicadores"][ind]
            c.adicionar("semantica", f"Indicador {ind}: {info['definicao']} Limitações: {info['limitacoes']} "
                                     f"Confiabilidade: {info['confiabilidade']}.", indicador=ind)

        for m in e.municipios:
            nome = f"{m['nome']} ({m['uf']})"
            for ind in indicadores:
                for ano in anos_pedidos(s, e, ind, m["cod"]):
                    r = s.run(OBS, id=f"{ind}|{m['cod']}|{ano}").single()
                    if r:
                        c.adicionar("valor", texto_municipal(nome, ind, ano, r["o"], r["unidade"], r["fonte"]),
                                    territorio=m["cod"], indicador=ind, ano=ano, unidade=r["unidade"], **r["o"])
            ano_ref = max(e.anos) if e.anos else ANOS[-1]
            ano_b = min(ANOS_BACIA, key=lambda a: abs(a - ano_ref))   # análise de bacias mais próxima
            b = s.run(BACIA, cod=m["cod"], ano=ano_b).single()
            z = s.run(HOTSPOT, id=f"producao_leite|{m['cod']}|{ano_b}").single()
            z_val = z["z"] if z else None
            if b:
                c.adicionar("bacia", f"{nome} pertence à {b['bacia']} ({ano_b}), {b['posicao']}º em centralidade "
                                     f"de {b['n']} municípios; hub da bacia: {b['hub']}; hotspot z = {br(z_val)}.",
                            territorio=m["cod"], ano=ano_b, bacia=b["bacia"], hub=b["hub"],
                            e_hub=b["posicao"] == 1, hotspot_z=z_val)
            else:
                c.adicionar("bacia", f"{nome} não pertence a nenhuma bacia leiteira em {ano_b} "
                                     f"(hotspot z = {br(z_val) if z_val is not None else 'indisponível'}).",
                            territorio=m["cod"], ano=ano_b, bacia=None, hub=None, e_hub=False, hotspot_z=z_val)
            vizinhos = [f"{r['nome']} ({r['uf']})" for r in s.run(VIZINHOS, cod=m["cod"])]
            c.adicionar("vizinhos", f"Vizinhos de {nome}: {', '.join(vizinhos) or 'nenhum'}.",
                        territorio=m["cod"], vizinhos=vizinhos)
            parecidos = [f"{r['nome']} ({r['uf']})" for r in s.run(SEMELHANTES, cod=m["cod"])]
            c.adicionar("parecidos", f"Municípios de perfil parecido com {nome}: {', '.join(parecidos) or 'nenhum'}.",
                        territorio=m["cod"], parecidos=parecidos)

        regioes = [(u["codigo"], u["sigla"]) for u in e.ufs] + ([("BR", "Brasil")] if e.brasil else [])
        for codigo, rotulo in regioes:
            for ind in indicadores:
                for ano in anos_pedidos(s, e, ind, codigo):
                    r = s.run(OBS, id=f"{ind}|{codigo}|{ano}").single()
                    if not r:
                        continue
                    o = r["o"]
                    if o.get("status") == "ok":
                        txt = (f"{rotulo}, {ind}, {ano}: total de {br(o['valor'])} {r['unidade']} "
                               f"(soma de {int(o['n_com_dado'])} de {int(o['n_municipios'])} municípios, "
                               f"cobertura {br(100 * o['cobertura'], 1)}%)")
                    else:
                        txt = f"{rotulo}, {ind}, {ano}: sem total (status {o.get('status')})"
                    c.adicionar("regional", txt, territorio=codigo, indicador=ind, ano=ano,
                                unidade=r["unidade"], **o)

            if e.tipo == "ranking":
                uf = None if codigo == "BR" else rotulo
                for ind in indicadores:
                    ano = anos_pedidos(s, e, ind, codigo)[-1]
                    top = s.run(RANKING, ind=ind, ano=ano, uf=uf, n=TOP_N).data()
                    lista = "; ".join(f"{t['posicao']}º {t['nome']} ({t['uf']}) {br(t['valor'])}" for t in top)
                    c.adicionar("ranking", f"Maiores de {rotulo} em {ind}, {ano}: {lista}.",
                                territorio=codigo, indicador=ind, ano=ano, ranking=top)
    driver.close()

    if not c.fatos and not c.abstencoes:
        c.abstencoes.append("A pergunta não cita município, estado ou indicador que os dados cubram.")
    return c


if __name__ == "__main__":
    entendedor = Entendedor()
    for p in [
        "Quanto leite Juiz de Fora produziu em 2023?",
        "Quais os 10 maiores produtores de leite de Minas Gerais?",
        "Como evoluiu a produtividade das vacas em Castro?",
        "Bom Jesus produz muito leite?",
    ]:
        print("=" * 100, "\nPERGUNTA:", p)
        print(recuperar(entendedor.entender(p)).para_prompt(), "\n")