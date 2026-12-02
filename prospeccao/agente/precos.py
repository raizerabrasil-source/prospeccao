"""Preços de mercado do dia de TODOS os produtos da Raizêra, em US$ e libras (£), para propostas rápidas.

Uso (GitHub Actions, workflow "Preços de mercado do dia"):  python -m agente.precos
Roda todo dia útil de manhã e quando o painel pede (botão "Atualizar agora" na aba Cotações).

- Café arábica, robusta e cacau: bolsa (ICE Nova York / ICE Londres) convertida para US$/kg.
- Castanha-do-pará, açaí em pó, guaraná em pó, óleos (andiroba e copaíba): não têm bolsa. O Claude pesquisa na web
  o preço atual de exportação FOB Brasil e o preço pago pelo importador no Reino Unido/Europa (já internalizado),
  sempre com fonte e data. Nada é inventado: sem fonte, o campo fica vazio.
- Câmbio do dia (US$ → £, € e R$) de uma API pública.

Resultado PÚBLICO (são dados de mercado, sem nada de clientes): branch "precos-dados", arquivo precos.json.
"""
import json
import os
import re
from datetime import datetime, timezone

import requests

from . import config, relatorios
from .rede import chamar

BRANCH = "precos-dados"
PRODUTOS = [
    {"id": "arabica", "produto": "Café arábica verde (green coffee, exchange grade)", "bolsa": "ICE Nova York – Coffee C (KC)"},
    {"id": "robusta", "produto": "Café robusta / conilon verde", "bolsa": "ICE Londres – Robusta (RC)"},
    {"id": "cacau", "produto": "Cacau em amêndoas (cocoa beans)", "bolsa": "ICE Nova York – Cocoa (CC)"},
    {"id": "castanha", "produto": "Castanha-do-pará sem casca (shelled Brazil nut kernels, medium/export grade)", "bolsa": ""},
    {"id": "acai", "produto": "Açaí em pó (freeze-dried ou spray-dried açaí powder)", "bolsa": ""},
    {"id": "guarana", "produto": "Guaraná em pó (guarana seed powder)", "bolsa": ""},
    {"id": "oleos", "produto": "Óleos amazônicos (andiroba e copaíba), preço por kg/litro", "bolsa": ""},
]

SISTEMA = """Você é o analista de preços da Raizêra Agroflorestal (exporta produtos da Amazônia brasileira).
Use a busca na web para achar os preços ATUAIS (dos últimos dias; no máximo 30 dias) de cada produto da lista. Regras:
- Só use números que estão numa fonte; dê a URL e a data da fonte. Nunca invente. Sem fonte: null.
- Para café e cacau, informe o valor da bolsa do dia (contrato mais próximo) e converta para US$/kg
  (arábica: centavos de US$/lb × 0,022046; robusta e cacau: US$/t ÷ 1000).
- Para os outros, procure: (a) preço de exportação FOB Brasil em US$/kg; (b) preço pago pelo importador/atacadista
  no Reino Unido ou na Europa (produto já internalizado), na moeda da fonte (£/kg ou €/kg).
  Fontes úteis: INC Nut Fruit, Tridge, Selina Wamucii, Commodity3, atacadistas do Reino Unido/UE, listas de preço
  B2B, CONAB/Cepea (preço no Brasil), Comtrade/Eurostat (preço médio de importação).
- Devolva SÓ um JSON: {"itens":[{"id":"...","fob_usd_kg":número|null,"fob_faixa":"ex.: 12,50–13,40","importador_preco_min":número|null,
  "importador_preco_max":número|null,"importador_moeda":"GBP|EUR|USD","importador_mercado":"ex.: Reino Unido, já internalizado",
  "bolsa_valor":"ex.: 352,10 ¢/lb (02/12)"|null,"referencia":"o que o número significa","fonte":"https://...","data_fonte":"AAAA-MM-DD"}],
  "resumo":"2 frases sobre o mercado hoje"}
Use o id exatamente como recebido."""


def agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def cambio() -> dict:
    for url in ("https://open.er-api.com/v6/latest/USD", "https://api.exchangerate-api.com/v4/latest/USD"):
        try:
            r = requests.get(url, timeout=30)
            if r.ok:
                t = r.json().get("rates", {})
                if t.get("GBP") and t.get("BRL"):
                    return {"usd_gbp": t["GBP"], "usd_eur": t.get("EUR"), "usd_brl": t["BRL"], "fonte": url.split("/")[2], "data": agora()[:10]}
        except Exception as e:      # tenta a próxima
            print("câmbio:", e)
    return {}


def pesquisar() -> dict:
    if not config.ANTHROPIC_API_KEY:
        return {"itens": [], "resumo": "Chave do Claude não cadastrada."}
    hoje = datetime.now(timezone.utc).strftime("%d/%m/%Y")
    corpo = {"model": config.MODELO_CRIATIVO, "max_tokens": 9000, "system": SISTEMA,
             "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": int(os.getenv("BUSCAS_MAX", "16"))}],
             "messages": [{"role": "user", "content": f"Hoje é {hoje}. Produtos:\n" + json.dumps(PRODUTOS, ensure_ascii=False, indent=1)}]}
    resp = chamar("POST", "https://api.anthropic.com/v1/messages", timeout=500, json=corpo,
                  headers={"x-api-key": config.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    final = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text")
    m = re.search(r"\{.*\}", final, re.S)
    try:
        dados = json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        dados = {}
    ids = {p["id"] for p in PRODUTOS}
    itens = []
    for i in dados.get("itens", []):
        if i.get("id") not in ids:
            continue
        if not str(i.get("fonte", "")).startswith("http"):   # sem fonte, sem número
            i["fob_usd_kg"] = i["importador_preco_min"] = i["importador_preco_max"] = None
        itens.append(i)
    return {"itens": itens, "resumo": dados.get("resumo", "")}


def main() -> None:
    fx = cambio()
    print("Câmbio:", fx)
    res = {"itens": [], "resumo": "Simulação."} if config.SIMULAR else pesquisar()
    for i in res["itens"]:
        print(f"- {i.get('id')}: FOB {i.get('fob_usd_kg')} US$/kg | importador {i.get('importador_preco_min')}-{i.get('importador_preco_max')} {i.get('importador_moeda')}")
    saida = {"atualizado_em": agora(), "cambio": fx, "itens": res["itens"], "resumo": res.get("resumo", "")}
    antigo = relatorios.ler(BRANCH, "precos.json")
    hist = []
    try:
        hist = json.loads(antigo).get("historico", []) if antigo else []
    except Exception:
        hist = []
    hist = [{"data": saida["atualizado_em"][:10], "fob": {i["id"]: i.get("fob_usd_kg") for i in res["itens"]}}] + [h for h in hist if h.get("data") != saida["atualizado_em"][:10]]
    saida["historico"] = hist[:120]
    relatorios.publicar(BRANCH, {"precos.json": json.dumps(saida, ensure_ascii=False, indent=1)})


if __name__ == "__main__":
    main()
