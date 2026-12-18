"""Plataforma de perguntas do GraphRAG da pecuária leiteira.

Uma tela de chat: a pessoa digita a pergunta, o GraphRAG responde, e a tela mostra a verificação de
cada afirmação, os fatos do grafo que sustentam a resposta e o subgrafo desenhado.

Uso (na raiz do projeto, com a .venv ativada e o Neo4j ligado):
    streamlit run app.py
"""
from pathlib import Path
import re
import streamlit as st
from pyvis.network import Network

from src.grafo.bacias import ANOS as ANOS_BACIA
from src.grafo.ficha import br
from src.rag.perguntar import GraphRAG

st.set_page_config(page_title="GraphRAG · Pecuária leiteira", page_icon="🐄", layout="wide")

EXEMPLOS = [
    "Quanto leite Juiz de Fora produziu em 2023?",
    "Como evoluiu a produtividade das vacas em Castro?",
    "Patos de Minas faz parte de uma bacia leiteira? Qual é o hub?",
    "Quais municípios têm perfil parecido com Carambeí?",
    "Por que a produção de leite do Brasil caiu em 2025?",
    "Quanto leite Viçosa produziu em 2024?",
]
CAMADAS = ["Valores citados", "Origem dos dados", "Bacia e hub", "Vizinhos", "Parecidos"]
CORES = {"Municipio": "#7FB3D5", "Observacao": "#F5B041", "ObservacaoRegional": "#F8C471",
         "Indicador": "#58D68D", "Ano": "#EC7063", "Arquivo": "#C39BD3", "Fonte": "#A569BD",
         "BaciaLeiteira": "#2E86C1", "Formula": "#ABEBC6", "UF": "#A3E4D7"}
RESULTADO = {"correta": "✅ correta", "incorreta": "❌ incorreta", "sem_suporte": "⚠️ sem suporte",
             "nao_verificavel": "➖ não verificável", "abstencao": "🛑 abstenção",
             "conhecimento_geral": "📘 conhecimento geral"}

# Cada consulta devolve caminhos; o driver junta os nós e as arestas deles num grafo.
CONSULTAS = {
    "Valores citados": """
        MATCH p = (o)-[:NO_TERRITORIO|NO_ANO|DO_INDICADOR]->()
        WHERE (o:Observacao OR o:ObservacaoRegional) AND o.id IN $ids RETURN p""",
    "Origem dos dados": """
        MATCH p = (o)-[:VEM_DE]->(:Arquivo)-[:DA_FONTE]->(:Fonte) WHERE o.id IN $ids RETURN p
        UNION
        MATCH p = (o)-[:CALCULADA_DE]->(:Observacao) WHERE o.id IN $ids RETURN p""",
    "Bacia e hub": """
        MATCH p = (m:Municipio {codigo: $cod})-[r:PERTENCE_A_BACIA]->(b:BaciaLeiteira)-[:TEM_HUB]->(:Municipio)
        WHERE r.ano = $ano RETURN p""",
    "Vizinhos": "MATCH p = (m:Municipio {codigo: $cod})-[:FAZ_FRONTEIRA]-(:Municipio) RETURN p LIMIT 20",
    "Parecidos": "MATCH p = (m:Municipio {codigo: $cod})-[:SEMELHANTE_A]-(:Municipio) RETURN p LIMIT 8",
}
POR_MUNICIPIO = {"Bacia e hub", "Vizinhos", "Parecidos"}


@st.cache_resource(show_spinner="Conectando ao grafo e ao LLM...")
def carregar() -> GraphRAG:
    return GraphRAG()

def formatar(texto: str) -> str:
    """Cifrão vira texto (R$ não vira fórmula) e o LaTeX \\[ \\] ou \\( \\) vira o formato do Streamlit."""
    texto = texto.replace("$", "\\$")
    texto = re.sub(r"\\\[(.+?)\\\]", lambda m: f"$$ {m.group(1).strip()} $$", texto, flags=re.S)
    return re.sub(r"\\\((.+?)\\\)", lambda m: f"${m.group(1).strip()}$", texto, flags=re.S)


# ------------------------------------------------------------------ subgrafo
def rotulo(no) -> str:
    rotulos, p = set(no.labels), dict(no)
    if rotulos & {"Observacao", "ObservacaoRegional"}:
        partes = str(p.get("id", "")).split("|")
        valor = br(p["valor"]) if p.get("valor") is not None else p.get("status", "")
        return f"{partes[0]}\n{partes[-1]}: {valor}"
    if "Arquivo" in rotulos:
        return Path(str(p.get("caminho", "arquivo"))).name
    if "Ano" in rotulos:
        return str(p.get("valor", ""))
    for chave in ("nome", "codigo", "sigla", "expressao"):
        if p.get(chave) not in (None, ""):
            return str(p[chave])
    return next(iter(rotulos), "?")


def dica(no) -> str:
    p = dict(no)
    linhas = [" / ".join(sorted(no.labels))]
    linhas += [f"{k}: {v}" for k, v in list(p.items())[:12] if not isinstance(v, (list, dict))]
    return "\n".join(linhas)


def subgrafo(rag: GraphRAG, r: dict, camadas: list[str]) -> tuple[dict, list]:
    """Nós e arestas que sustentam a resposta: os valores citados e o contexto de cada município."""
    ids = [f["obs_id"] for f in r["fatos"] if f.get("obs_id")]
    municipios = r["entendimento"]["municipios"]
    anos = r["entendimento"]["anos"]
    ano_bacia = min(ANOS_BACIA, key=lambda a: abs(a - (max(anos) if anos else ANOS_BACIA[-1])))
    nos, arestas = {}, {}
    with rag.verificador.driver.session() as s:
        for camada in camadas:
            alvos = [{"cod": m["cod"], "ano": ano_bacia} for m in municipios] if camada in POR_MUNICIPIO \
                else ([{"ids": ids}] if ids else [])
            for params in alvos:
                g = s.run(CONSULTAS[camada], **params).graph()
                nos.update({n.element_id: n for n in g.nodes})
                arestas.update({a.element_id: a for a in g.relationships})
    return nos, list(arestas.values())


def desenhar(nos: dict, arestas: list, destaques: set) -> str:
    net = Network(height="580px", width="100%", directed=True, bgcolor="#FBFBF8",
                  font_color="#16302B", cdn_resources="in_line")
    for eid, no in nos.items():
        rotulo_principal = next((l for l in no.labels if l in CORES), next(iter(no.labels), ""))
        destaque = dict(no).get("codigo") in destaques
        net.add_node(eid, label=rotulo(no), title=dica(no), color=CORES.get(rotulo_principal, "#D5D8DC"),
                     size=34 if destaque else 20, borderWidth=3 if destaque else 1,
                     shape="dot", font={"size": 15 if destaque else 12})
    for a in arestas:
        net.add_edge(a.start_node.element_id, a.end_node.element_id, label=a.type,
                     font={"size": 9, "color": "#5E6A66"}, color="#B2B8B5")
    net.set_options('{"physics": {"barnesHut": {"gravitationalConstant": -6000, "springLength": 140},'
                    ' "stabilization": {"iterations": 200}}, "interaction": {"hover": true}}')
    return net.generate_html(notebook=False)


# ------------------------------------------------------------------ telas
def mostrar_resposta(r: dict, rotulo_modo: str) -> None:
    st.markdown(formatar(r["resposta"]))
    v = r["verificacao"]
    conta = v["contagem"]
    c1, c2, c3 = st.columns(3)
    c1.metric("Afirmações verificáveis", v["verificaveis"])
    c2.metric("Corretas", conta.get("correta", 0))
    c3.metric("Alucinação", "–" if v["alucinacao"] is None else f"{v['alucinacao']:.0%}")
    if r.get("corrigida"):
        st.info("A primeira resposta tinha afirmações que o grafo não confirmou e foi corrigida uma vez.")
    with st.expander(f"Verificação de cada afirmação ({rotulo_modo})"):
        st.dataframe([{"Afirmação": a["texto"], "Resultado": RESULTADO.get(a["resultado"], a["resultado"]),
                       "No grafo": a.get("detalhe", "")} for a in v["afirmacoes"]],
                     hide_index=True, width="stretch")
    if r["modo"] == "com_rag":
        with st.expander("Fatos do grafo entregues ao LLM"):
            for f in r["fatos"]:
                st.markdown(f"**[{f['id']}]** {f['texto']}")
            for limite in r["limites"]:
                st.markdown(f"🛑 {limite}")
        if r.get("corrigida"):
            with st.expander("Primeira resposta, antes da correção"):
                st.markdown(formatar(r["resposta_inicial"]))


def mostrar_grafo(item: dict, camadas: list[str]) -> None:
    r = item["rag"]
    if not camadas:
        st.caption("Escolha na barra lateral o que mostrar no grafo.")
        return
    chave = tuple(camadas)
    if chave not in item["grafos"]:
        try:
            nos, arestas = subgrafo(carregar(), r, camadas)
            destaques = {m["cod"] for m in r["entendimento"]["municipios"]}
            item["grafos"][chave] = desenhar(nos, arestas, destaques) if nos else None
        except Exception as e:  # o grafo é um extra: a resposta continua na tela
            item["grafos"][chave] = f"erro: {e}"
    html = item["grafos"][chave]
    if html is None:
        st.caption("Esta resposta não usou nenhum nó do grafo para desenhar (por exemplo, uma abstenção).")
    elif html.startswith("erro:"):
        st.warning(f"Não consegui desenhar o subgrafo ({html[6:]}).")
    else:
        st.iframe(html, height=600)
        st.caption("Passe o mouse num nó para ver as propriedades; arraste para reorganizar.")


def mostrar_item(item: dict, camadas: list[str]) -> None:
    with st.chat_message("user"):
        st.markdown(item["pergunta"])
    with st.chat_message("assistant"):
        if item.get("erro"):
            st.error(item["erro"])
            return
        if item["modo"] == "Comparar os dois":
            esquerda, direita = st.columns(2)
            with esquerda:
                st.markdown("#### LLM sozinho")
                mostrar_resposta(item["sem"], "LLM sozinho")
            with direita:
                st.markdown("#### GraphRAG")
                mostrar_resposta(item["rag"], "GraphRAG")
        elif item["modo"] == "LLM sozinho":
            mostrar_resposta(item["sem"], "LLM sozinho")
        else:
            mostrar_resposta(item["rag"], "GraphRAG")
        if item["rag"]:
            with st.expander("Subgrafo usado na resposta", expanded=item is st.session_state.historico[-1]):
                mostrar_grafo(item, camadas)


def responder(pergunta: str, modo: str) -> dict:
    item = {"pergunta": pergunta, "modo": modo, "rag": None, "sem": None, "grafos": {}, "erro": None}
    try:
        g = carregar()
        if modo in ("GraphRAG", "Comparar os dois"):
            item["rag"] = g.com_rag(pergunta)
        if modo in ("LLM sozinho", "Comparar os dois"):
            item["sem"] = g.sem_rag(pergunta)
    except Exception as e:
        item["erro"] = (f"Não consegui responder: {type(e).__name__}: {e}. "
                        "Confira se o Neo4j está ligado (docker compose up -d) e se o .env tem a chave da OpenAI.")
    return item


# ------------------------------------------------------------------ página
st.session_state.setdefault("historico", [])

with st.sidebar:
    st.header("Configuração")
    modo = st.radio("Quem responde", ["GraphRAG", "LLM sozinho", "Comparar os dois"])
    camadas = st.multiselect("No grafo, mostrar", CAMADAS, default=CAMADAS[:3])
    st.subheader("Perguntas de exemplo")
    for exemplo in EXEMPLOS:
        if st.button(exemplo, width="stretch"):
            st.session_state.pendente = exemplo
    st.divider()
    if st.button("Limpar conversa", width="stretch"):
        st.session_state.historico = []

st.title("🐄 GraphRAG da pecuária leiteira")
st.caption("Pergunte sobre leite, vacas, rebanho, metano, população ou PIB de qualquer município do Brasil, "
           "de 2010 a 2025. Cada afirmação da resposta é conferida no grafo de conhecimento (IBGE e SEEG).")

for item in st.session_state.historico:
    mostrar_item(item, camadas)

pergunta = st.chat_input("Ex.: Quanto leite Castro produziu em 2025?") or st.session_state.pop("pendente", None)
if pergunta:
    with st.chat_message("user"):
        st.markdown(pergunta)
    with st.chat_message("assistant"), st.spinner("Consultando o grafo, respondendo e verificando cada afirmação..."):
        st.session_state.historico.append(responder(pergunta, modo))
    st.rerun()