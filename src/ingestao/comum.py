"""Funções compartilhadas pelos scripts de ingestão (camada bronze).

Tudo o que é baixado vai para data/raw/ sem alteração, e cada arquivo
é registrado em data/raw/manifesto.json com fonte, URL, data da coleta,
número de linhas e hash.
"""
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

RAIZ = Path(__file__).resolve().parents[2]
DATA_RAW = RAIZ / "data" / "raw"
MANIFESTO = DATA_RAW / "manifesto.json"

def baixar_json(url, tentativas=4, espera=5, timeout=180):
    """Faz um GET e devolve o JSON, tentando de novo se a API falhar."""
    for i in range(1, tentativas + 1):
        try:
            resposta = requests.get(url, timeout=timeout)
            resposta.raise_for_status()
            return resposta.json()
        except (requests.RequestException, ValueError) as erro:
            if i == tentativas:
                raise RuntimeError(f"Falhou após {tentativas} tentativas: {url}") from erro
            pausa = espera * i
            print(f"    tentativa {i} falhou ({erro}); tentando de novo em {pausa}s")
            time.sleep(pausa)

def sha256(caminho):
    """Calcula a impressão digital (hash SHA-256) de um arquivo."""
    h = hashlib.sha256()
    with open(caminho, "rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def salvar_json(dados, caminho):
    """Grava um objeto Python como JSON, criando as pastas se precisar."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with open(caminho, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=1)

def registrar(arquivo, fonte, url, linhas, obs=""):
    """Registra (ou atualiza) um arquivo baixado no manifesto."""
    manifesto = {}
    if MANIFESTO.exists():
        manifesto = json.loads(MANIFESTO.read_text(encoding="utf-8"))

    chave = arquivo.relative_to(RAIZ).as_posix()
    manifesto[chave] = {
        "fonte": fonte,
        "url": url,
        "coletado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "linhas": linhas,
        "sha256": sha256(arquivo),
        "obs": obs,
    }
    salvar_json(dict(sorted(manifesto.items())), MANIFESTO)