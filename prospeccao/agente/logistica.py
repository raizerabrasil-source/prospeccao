"""Robô de cotação logística: pesquisa preços reais de frete por modal e guarda o resultado para o painel.

Uso (GitHub Actions, workflow "Logística - Buscar fretes"):  python -m agente.logistica
Entradas por variáveis de ambiente: ORIGEM, DESTINO, MODAIS (rodoviario,maritimo,fluvial,aereo), PESO_KG, VOLUME_M3, CARGA, INCOTERM.

Fontes:
1) Melhor Envio (opcional, segredo MELHOR_ENVIO_TOKEN): cotação real e na hora para envios nacionais entre CEPs
   (Correios, Jadlog, LATAM Cargo, Azul Cargo...).
2) Pesquisa na internet com o Claude (ferramenta de busca da Anthropic): tarifas e cotações publicadas por armadores,
   transportadoras, agentes de carga e índices de frete. Cada preço vem com o link da fonte. Não inventa valores.
O resultado vai para o branch "logistica-dados" (arquivo logistica.json), lido pelo painel.
"""
import json
import os
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import requests

from . import config
from .rede import chamar

BRANCH = "logistica-dados"
REPO = os.getenv("GITHUB_REPOSITORY", "")
NOMES = {"rodoviario": "Rodoviário", "maritimo": "Marítimo (navio)", "fluvial": "Fluvial (barco/balsa)", "aereo": "Aéreo"}


def agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def cep(txt: str) -> str:
    d = re.sub(r"\D", "", txt or "")
    return d if len(d) == 8 else ""


def melhor_envio(origem: str, destino: str, peso: float, volume: float) -> list:
    token = os.getenv("MELHOR_ENVIO_TOKEN", "").strip()
    o, d = cep(origem), cep(destino)
    if not (token and o and d):
        return []
    lado = max(11, min(100, round((volume or 0.01) ** (1 / 3) * 100)))   # caixa equivalente em cm
    corpo = {"from": {"postal_code": o}, "to": {"postal_code": d},
             "package": {"height": lado, "width": lado, "length": lado, "weight": max(0.1, peso or 1)}}
    r = requests.post("https://www.melhorenvio.com.br/api/v2/me/shipment/calculate", json=corpo, timeout=60,
                      headers={"Authorization": f"Bearer {token}", "Accept": "application/json",
                               "User-Agent": f"Raizera painel ({config.EMAIL_REMETENTE})"})
    if r.status_code >= 400:
        print(f"Melhor Envio: HTTP {r.status_code} {r.text[:200]}")
        return []
    saida = []
    for s in r.json():
        if s.get("error") or not s.get("price"):
            continue
        nome = f"{(s.get('company') or {}).get('name', '')} {s.get('name', '')}".strip()
        aereo = any(x in nome.lower() for x in ("latam", "azul", "aéreo", "aereo", "sedex"))
        saida.append({"modal": "aereo" if aereo else "rodoviario", "empresa": nome, "preco_min": float(s["price"]),
                      "preco_max": float(s["price"]), "moeda": "BRL", "unidade": "por envio",
                      "prazo": f"{s.get('delivery_time', '?')} dias úteis", "fonte_nome": "Melhor Envio (cotação na hora)",
                      "fonte_url": "https://www.melhorenvio.com.br", "data_fonte": agora()[:10], "tipo": "cotacao_real",
                      "observacao": "Preço real para o pacote informado."})
    return saida


SISTEMA = """You are a freight and logistics analyst for Raizera, a Brazilian exporter of coffee, cocoa beans, Brazil nuts, guaraná and açaí powder
based in Porto Velho (RO), Brazil. Use the web search tool to find REAL, CURRENT freight prices for the lane and modes requested.
Rules:
- Only report prices you actually found in a source (carrier/forwarder tariff pages, freight marketplaces such as Freightos or SeaRates,
  published spot-rate indices such as Drewry WCI or Freightos FBX, Brazilian freight tables such as ANTT minimum freight, river-barge
  companies on the Madeira/Amazon rivers, air cargo tariffs). Never invent or estimate a number without a source.
- For each price give the source URL and the date of the data. Prefer data from the last 60 days.
- If you only find an index or a reference price (not a quote for this exact lane), say so in "observacao" and set "tipo" to "referencia".
- Convert nothing; keep the original currency and unit (per container, per kg, per ton, per shipment).
- Cover each requested mode separately. If nothing reliable is found for a mode, return one item for it with preco_min null and explain why.
- Answer in Portuguese (Brazil) inside the JSON fields.
Return ONLY JSON: {"itens":[{"modal":"rodoviario|maritimo|fluvial|aereo","empresa":"...","rota":"...","preco_min":number|null,
"preco_max":number|null,"moeda":"USD|BRL|EUR","unidade":"...","prazo":"...","tipo":"cotacao_real|tarifa_publicada|referencia",
"fonte_nome":"...","fonte_url":"https://...","data_fonte":"YYYY-MM-DD","observacao":"..."}], "resumo":"2-3 frases com a melhor opção por modal e um alerta do que confirmar com o agente de carga"}"""


def pesquisar(pedido: dict) -> dict:
    if not config.ANTHROPIC_API_KEY:
        return {"itens": [], "resumo": "Chave do Claude não cadastrada."}
    texto = ("Find the best current freight prices for this shipment:\n" + json.dumps(pedido, ensure_ascii=False, indent=1) +
             "\nSearch each requested mode (" + ", ".join(NOMES[m] for m in pedido["modais"]) + ").")
    corpo = {"model": config.MODELO_CRIATIVO, "max_tokens": 8000, "system": SISTEMA,
             "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": int(os.getenv("BUSCAS_MAX", "10"))}],
             "messages": [{"role": "user", "content": texto}]}
    resp = chamar("POST", "https://api.anthropic.com/v1/messages", timeout=300, json=corpo,
                  headers={"x-api-key": config.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    final = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text")
    m = re.search(r"\{.*\}", final, re.S)
    if not m:
        return {"itens": [], "resumo": "A pesquisa não retornou dados estruturados. Tente de novo."}
    try:
        dados = json.loads(m.group(0))
    except json.JSONDecodeError:
        return {"itens": [], "resumo": "A pesquisa retornou um formato inválido. Tente de novo."}
    # só aceita itens com fonte http(s)
    dados["itens"] = [i for i in dados.get("itens", []) if str(i.get("fonte_url", "")).startswith("http") or i.get("preco_min") is None]
    uso = resp.get("usage", {})
    dados["buscas_feitas"] = (uso.get("server_tool_use") or {}).get("web_search_requests", 0)
    return dados


def ler_historico() -> list:
    if not REPO:
        return []
    try:
        r = requests.get(f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/logistica.json", timeout=30)
        return r.json().get("consultas", []) if r.ok else []
    except Exception:
        return []


def publicar(consultas: list) -> None:
    conteudo = json.dumps({"atualizado_em": agora(), "consultas": consultas[:30]}, ensure_ascii=False, indent=1)
    if config.SIMULAR or not os.getenv("GITHUB_TOKEN"):
        Path("logistica-local.json").write_text(conteudo, encoding="utf-8")
        print("[local] resultado salvo em logistica-local.json")
        return
    url = f"https://x-access-token:{os.environ['GITHUB_TOKEN']}@github.com/{REPO}"
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "logistica.json").write_text(conteudo, encoding="utf-8")
        git = lambda *a: subprocess.run(["git", "-C", tmp, *a], check=True)
        git("init", "-q"); git("checkout", "-q", "-b", BRANCH); git("add", "-A")
        git("-c", "user.name=Robo Logistica", "-c", "user.email=robo@users.noreply.github.com", "commit", "-q", "-m", f"Fretes {agora()}")
        git("push", "-q", "-f", url, f"HEAD:{BRANCH}")


def main() -> None:
    modais = [m.strip() for m in (os.getenv("MODAIS") or "rodoviario,maritimo,fluvial,aereo").split(",") if m.strip() in NOMES]
    pedido = {"origem": os.getenv("ORIGEM", "Porto Velho, RO, Brasil (CEP 76801-226)"), "destino": os.getenv("DESTINO", ""),
              "modais": modais or list(NOMES), "peso_kg": float(os.getenv("PESO_KG") or 0) or None,
              "volume_m3": float(os.getenv("VOLUME_M3") or 0) or None, "carga": os.getenv("CARGA", ""), "incoterm": os.getenv("INCOTERM", "")}
    print("Pedido:", json.dumps(pedido, ensure_ascii=False))
    itens = melhor_envio(pedido["origem"], pedido["destino"], pedido["peso_kg"] or 1, pedido["volume_m3"] or 0.01) if \
        {"rodoviario", "aereo"} & set(pedido["modais"]) else []
    print(f"Melhor Envio: {len(itens)} opções")
    if config.SIMULAR:
        pesquisa = {"itens": [{"modal": "maritimo", "empresa": "(simulação)", "preco_min": None, "preco_max": None, "moeda": "USD",
                               "unidade": "por contêiner", "prazo": "", "tipo": "referencia", "fonte_nome": "", "fonte_url": "",
                               "data_fonte": "", "observacao": "Modo simulado: nenhuma busca real."}], "resumo": "Simulação."}
    else:
        pesquisa = pesquisar(pedido)
    todos = itens + pesquisa.get("itens", [])
    for i in todos:
        print(f"- {NOMES.get(i.get('modal'), i.get('modal'))}: {i.get('empresa')} {i.get('preco_min')}-{i.get('preco_max')} {i.get('moeda')} {i.get('unidade')} [{i.get('fonte_nome')}]")
    consulta = {"data": agora(), "pedido": pedido, "itens": todos, "resumo": pesquisa.get("resumo", ""),
                "buscas_feitas": pesquisa.get("buscas_feitas", 0)}
    publicar([consulta] + ler_historico())


if __name__ == "__main__":
    main()
