"""Robô de operações: pesquisa fornecedores e preços reais de embalagens, rótulos/adesivos e terceirização
(envase, torrefação, moagem, co-packer de white label / private label) para os produtos da Raizêra.

Uso (GitHub Actions, workflow "Operações - Buscar fornecedores"):  python -m agente.operacoes
Entradas por variáveis de ambiente: CATEGORIA (embalagem|rotulo|terceirizacao), PRODUTO, QUANTIDADE, ESPECIFICACAO,
REGIAO (brasil|internacional|ambos), DESTINO (país onde o produto final será vendido, opcional).

Cada preço vem com o link da fonte; quando o fornecedor só trabalha "sob consulta", o item mostra o contato e
o que pedir no orçamento. Nada é inventado. O resultado vai para o branch "operacoes-dados" (operacoes.json).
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

BRANCH = "operacoes-dados"
REPO = os.getenv("GITHUB_REPOSITORY", "")
CATEGORIAS = {
    "embalagem": "packaging (bulk/industrial and retail packaging) for this product",
    "rotulo": "labels and stickers (adhesive labels, BOPP/paper labels, printed sleeves, compliance labelling) for this product",
    "terceirizacao": "contract manufacturing / co-packing / toll processing (filling, roasting, grinding, private label and white label production) for this product",
}


def agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


SISTEMA = """You are a senior procurement analyst for Raizêra Agroflorestal, a Brazilian company in Porto Velho (Rondônia) that sells
Amazon products (green and roasted coffee, cocoa beans, Brazil nuts, açaí powder, guaraná powder and vegetable oils) in bulk for export
and as finished white-label / private-label products for clients.
Use the web search tool to find REAL suppliers and CURRENT prices for the request. Rules:
- Search Brazilian suppliers (sites .com.br, B2B marketplaces such as Mercado Livre, Alibaba Brasil, Embalagem Marca, Packpage,
  industry associations) and, when asked, international suppliers (Alibaba, Made-in-China, global packaging makers, co-packers in
  Europe/USA) as requested by the region field.
- Only report a price if you found it in a source. Give the source URL and the date. Prefer bulk/wholesale price tiers (large volumes).
  If the supplier only quotes on request, set "tipo" to "sob_consulta", preco_min null, and still give the website/contact.
  If it is a market range from an article or several listings, set "tipo" to "faixa_mercado".
- Never invent prices, phone numbers or e-mails. Contact = website or what is published on the supplier page.
- Evaluate quality and cost-benefit for food export: barrier properties (oxygen/moisture/light), food-grade certifications
  (e.g. FSSC 22000, BRCGS, ISO 22000), suitability for the specific product, minimum order quantity, lead time.
  Give "nota" from 1 to 5 (5 = best cost-benefit for this use) and justify briefly in "qualidade".
- Return 6 to 12 items, the best ones first. Answer in Portuguese (Brazil) inside the JSON fields.
Return ONLY JSON: {"itens":[{"fornecedor":"...","pais":"...","cidade":"...","item":"what exactly is offered","especificacao":"material, size,
barrier, capacity...","preco_min":number|null,"preco_max":number|null,"moeda":"BRL|USD|EUR|CNY","unidade":"por unidade|por milheiro|por kg|...",
"pedido_minimo":"...","prazo":"...","qualidade":"...","nota":1-5,"contato":"site or published contact","tipo":"preco_publicado|faixa_mercado|sob_consulta",
"fonte_nome":"...","fonte_url":"https://...","data_fonte":"YYYY-MM-DD","observacao":"..."}],
"recomendacao":"3-4 frases: a melhor opção custo-benefício para grandes volumes e por quê, e a alternativa",
"perguntar_no_orcamento":["5 a 8 perguntas/itens para pedir no orçamento ao fornecedor"]}"""


def pesquisar(pedido: dict) -> dict:
    if not config.ANTHROPIC_API_KEY:
        return {"itens": [], "recomendacao": "Chave do Claude não cadastrada."}
    texto = (f"Find the best suppliers and current prices for {CATEGORIAS[pedido['categoria']]}.\n"
             + json.dumps(pedido, ensure_ascii=False, indent=1))
    corpo = {"model": config.MODELO_CRIATIVO, "max_tokens": 10000, "system": SISTEMA,
             "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": int(os.getenv("BUSCAS_MAX", "12"))}],
             "messages": [{"role": "user", "content": texto}]}
    resp = chamar("POST", "https://api.anthropic.com/v1/messages", timeout=400, json=corpo,
                  headers={"x-api-key": config.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    final = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text")
    m = re.search(r"\{.*\}", final, re.S)
    if not m:
        return {"itens": [], "recomendacao": "A pesquisa não retornou dados estruturados. Tente de novo."}
    try:
        dados = json.loads(m.group(0))
    except json.JSONDecodeError:
        return {"itens": [], "recomendacao": "A pesquisa retornou um formato inválido. Tente de novo."}
    itens = []
    for i in dados.get("itens", []):
        fonte = str(i.get("fonte_url", ""))
        if not fonte.startswith("http"):
            continue            # sem fonte, não entra
        if i.get("preco_min") is not None and i.get("tipo") == "sob_consulta":
            i["tipo"] = "preco_publicado"
        itens.append(i)
    dados["itens"] = sorted(itens, key=lambda x: -(x.get("nota") or 0))
    uso = resp.get("usage", {})
    dados["buscas_feitas"] = (uso.get("server_tool_use") or {}).get("web_search_requests", 0)
    return dados


def ler_historico() -> list:
    if not REPO:
        return []
    try:
        r = requests.get(f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/operacoes.json", timeout=30)
        return r.json().get("consultas", []) if r.ok else []
    except Exception:
        return []


def publicar(consultas: list) -> None:
    conteudo = json.dumps({"atualizado_em": agora(), "consultas": consultas[:40]}, ensure_ascii=False, indent=1)
    if config.SIMULAR or not os.getenv("GITHUB_TOKEN"):
        Path("operacoes-local.json").write_text(conteudo, encoding="utf-8")
        print("[local] resultado salvo em operacoes-local.json")
        return
    url = f"https://x-access-token:{os.environ['GITHUB_TOKEN']}@github.com/{REPO}"
    with tempfile.TemporaryDirectory() as tmp:
        Path(tmp, "operacoes.json").write_text(conteudo, encoding="utf-8")
        git = lambda *a: subprocess.run(["git", "-C", tmp, *a], check=True)
        git("init", "-q"); git("checkout", "-q", "-b", BRANCH); git("add", "-A")
        git("-c", "user.name=Robo Operacoes", "-c", "user.email=robo@users.noreply.github.com", "commit", "-q", "-m", f"Operacoes {agora()}")
        git("push", "-q", "-f", url, f"HEAD:{BRANCH}")


def main() -> None:
    cat = (os.getenv("CATEGORIA") or "embalagem").strip()
    if cat not in CATEGORIAS:
        cat = "embalagem"
    pedido = {"categoria": cat, "produto": os.getenv("PRODUTO", ""), "quantidade": os.getenv("QUANTIDADE", ""),
              "especificacao": os.getenv("ESPECIFICACAO", ""), "regiao": os.getenv("REGIAO", "ambos"),
              "destino_venda": os.getenv("DESTINO", ""), "empresa": "Raizêra Agroflorestal, Porto Velho (RO), Brasil"}
    print("Pedido:", json.dumps(pedido, ensure_ascii=False))
    if config.SIMULAR:
        pesquisa = {"itens": [{"fornecedor": "(simulação)", "pais": "Brasil", "item": "Modo simulado", "preco_min": None, "preco_max": None,
                               "moeda": "BRL", "unidade": "", "tipo": "sob_consulta", "nota": 3, "fonte_nome": "", "fonte_url": "",
                               "observacao": "Nenhuma busca real foi feita."}], "recomendacao": "Simulação.", "perguntar_no_orcamento": []}
    else:
        pesquisa = pesquisar(pedido)
    for i in pesquisa.get("itens", []):
        print(f"- [{i.get('nota')}] {i.get('fornecedor')} ({i.get('pais')}): {i.get('item')} {i.get('preco_min')}-{i.get('preco_max')} {i.get('moeda')} {i.get('unidade')}")
    consulta = {"data": agora(), "pedido": pedido, "itens": pesquisa.get("itens", []), "recomendacao": pesquisa.get("recomendacao", ""),
                "perguntar": pesquisa.get("perguntar_no_orcamento", []), "buscas_feitas": pesquisa.get("buscas_feitas", 0)}
    publicar([consulta] + ler_historico())


if __name__ == "__main__":
    main()
