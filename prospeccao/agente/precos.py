"""Preços de mercado do dia de TODOS os produtos da Raizêra, em US$ e libras (£), para propostas rápidas.

Uso (GitHub Actions, workflow "Preços de mercado do dia"):  python -m agente.precos
Roda todo dia útil de manhã e quando o painel pede (botão "Atualizar agora" na aba Cotações).

- Para cada produto: bolsa (quando existe), indicador físico do Brasil (Cepea/Esalq, CONAB, CEPLAC), praças regionais
  (ex.: Rondônia e Amazonas), exportação FOB Brasil e preço do importador no Reino Unido/UE.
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
    {"id": "arabica", "produto": "Café arábica verde", "bolsa": "ICE Nova York – Coffee C (KC), centavos US$/lb",
     "brasil": "Indicador Cepea/Esalq café arábica (R$/saca 60 kg, tipo 6 bebida dura, posto São Paulo)", "pracas": "Sul de Minas, Cerrado Mineiro, Mogiana (R$/saca)"},
    {"id": "robusta", "produto": "Café robusta / conilon verde (inclui Robusta Amazônico)", "bolsa": "ICE Londres (Futures Europe) – Robusta (RC), US$/t",
     "brasil": "Indicador Cepea/Esalq café robusta/conilon (R$/saca 60 kg, tipo 7/8, Espírito Santo)", "pracas": "Rondônia (Cacoal, Rolim de Moura, Ji-Paraná) e Amazonas, R$/saca"},
    {"id": "cacau", "produto": "Cacau em amêndoas", "bolsa": "ICE Nova York – Cocoa (CC), US$/t (e ICE Londres, £/t)",
     "brasil": "Preço do cacau na Bahia/Ilhéus (R$/arroba 15 kg) – CEPLAC, Mercado do Cacau, Notícias Agrícolas", "pracas": "Pará (Medicilândia, Altamira, Tomé-Açu) e Rondônia, R$/kg ou R$/arroba"},
    {"id": "castanha", "produto": "Castanha-do-pará (sem casca para exportação; com casca no Brasil)", "bolsa": "",
     "brasil": "CONAB – Boletim da Sociobiodiversidade e preço mínimo PGPM-Bio (castanha com casca, R$/kg ou R$/lata/hectolitro)", "pracas": "Acre, Pará (Oriximiná, Marabá), Amazonas, Rondônia, Amapá (R$/kg, R$/lata, R$/hectolitro)"},
    {"id": "acai", "produto": "Açaí (fruto e polpa no Brasil; pó para exportação)", "bolsa": "",
     "brasil": "CONAB – Boletim da Sociobiodiversidade (açaí fruto R$/kg ou R$/lata 14 kg) e Ceasa/Belém (Ver-o-Peso)", "pracas": "Pará (Belém, Igarapé-Miri, Cametá), Amazonas, Amapá"},
    {"id": "guarana", "produto": "Guaraná (semente/rama no Brasil; pó para exportação)", "bolsa": "",
     "brasil": "CONAB (guaraná em grão, R$/kg) e preço pago ao produtor de Maués (AM) e Bahia", "pracas": "Maués (AM), Taperoá/Ituberá (BA)"},
    {"id": "oleos", "produto": "Óleos de andiroba e copaíba", "bolsa": "",
     "brasil": "CONAB – Boletim da Sociobiodiversidade (óleo de andiroba e de copaíba, R$/litro) e PGPM-Bio", "pracas": "Pará, Amazonas, Acre, Amapá (R$/litro)"},
]

SISTEMA = """Você é o analista de preços da Raizêra Agroflorestal (exporta produtos da Amazônia brasileira).
Use a busca na web para montar, para CADA produto da lista, TODAS as referências de preço disponíveis HOJE, para que a
usuária não precise pesquisar fora do sistema:
1) BOLSA (quando existir): último fechamento do contrato mais próximo, com data e vencimento; converta para US$/kg
   (arábica: centavos de US$/lb × 0,022046; robusta e cacau: US$/t ÷ 1000).
2) INDICADOR BRASIL: o indicador físico nacional (Cepea/Esalq, CONAB, CEPLAC ou equivalente indicado), em R$ e na unidade da fonte
   (saca de 60 kg, arroba, kg, lata, hectolitro, litro), com data.
3) PRAÇAS REGIONAIS: cotações recentes nas praças indicadas (ex.: Rondônia e Amazonas para o robusta), em R$ e na unidade da fonte.
4) EXPORTAÇÃO: preço FOB Brasil em US$/kg (estatística de exportação, oferta B2B, Comtrade/ComexStat).
5) IMPORTADOR: preço pago pelo importador/atacadista no Reino Unido ou na União Europeia, já internalizado (£/kg ou €/kg).
Regras:
- Só use números que estão numa fonte; dê a URL de cada um. Nunca invente. Sem fonte: null.
- Prefira dados dos últimos 7 dias; aceite até 60 dias para boletins mensais/trimestrais (sociobiodiversidade), SEMPRE com a data.
- Seja curto nos textos (máx. 140 caracteres por campo).
Devolva SÓ um JSON: {"itens":[{"id":"...",
 "bolsa_valor":"ex.: US$ 2.927/t (01/12; jan/27)"|null, "bolsa_usd_kg":número|null,
 "indicador_br":"ex.: Cepea/Esalq conilon R$ 874,27/sc 60 kg (01/12)"|null, "indicador_br_valor":número|null, "indicador_br_unidade":"R$/saca 60 kg"|null,
 "pracas":"ex.: Rondônia R$ 820–825/sc; Amazonas R$ 820/sc (28/11)"|null,
 "fob_usd_kg":número|null, "fob_faixa":"texto curto"|null,
 "importador_preco_min":número|null, "importador_preco_max":número|null, "importador_moeda":"GBP|EUR|USD", "importador_mercado":"texto curto"|null,
 "referencia":"1 frase explicando os números", "fonte":"https://... (a principal)", "fontes":["https://...", "..."], "data_fonte":"AAAA-MM-DD"}],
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
    corpo = {"model": config.MODELO_CRIATIVO, "max_tokens": 16000, "system": SISTEMA,
             "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": int(os.getenv("BUSCAS_MAX", "30"))}],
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
        fontes = [f for f in ([i.get("fonte")] + list(i.get("fontes") or [])) if str(f or "").startswith("http")]
        i["fontes"] = list(dict.fromkeys(fontes))[:6]
        if not fontes:   # sem fonte, sem número
            for k in ("fob_usd_kg", "importador_preco_min", "importador_preco_max", "indicador_br_valor", "bolsa_usd_kg"):
                i[k] = None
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
