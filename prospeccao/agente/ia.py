"""Robô de IA da Raizêra: buscas rápidas na internet com o Claude (busca web) para os agentes do painel.

Uso (GitHub Actions, workflow "IA - buscas rápidas"):  python -m agente.ia
Entradas (variáveis de ambiente): TIPO, PEDIDO (JSON com os campos do formulário), ID (identificador do pedido).

Tipos: fornecedores, ncm, preco_mercado, cotacoes, documentos, frete, ficha, livre.
Regras: só fatos encontrados em fontes, sempre com link; nada de inventar preço, telefone ou e-mail.
O resultado fica CRIPTOGRAFADO (PAINEL_SENHA) no branch "ia-dados", arquivo r/<ID>.enc (um por pedido; guarda os 80 últimos).
Vários pedidos podem rodar ao mesmo tempo: cada um grava o seu arquivo e tenta o push de novo se outro chegou antes.
O painel não manda nome de cliente para este robô (os pedidos aparecem no registro público do GitHub Actions).
"""
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path
from datetime import datetime, timezone

from . import config, relatorios  # noqa: F401
from .rede import chamar

BRANCH = "ia-dados"
EMPRESA = ("Raizêra Agroflorestal (RAIZERA COM E IND DE PRODUTOS AGROFLORESTAIS LTDA, CNPJ 64.679.923/0001-02), Porto Velho (RO) "
           "com hub em São Paulo, vende produtos da Amazônia: café arábica e robusta amazônico, cacau em amêndoas, castanha-do-pará, "
           "açaí em pó, guaraná em pó, óleos de andiroba e copaíba; no atacado, exportação e white/private label.")

BASE = f"""Você é o agente de pesquisa da {EMPRESA}
Use a ferramenta de busca na web para responder com dados REAIS e ATUAIS. Regras obrigatórias:
- Só informe preço, contato, prazo ou exigência que você encontrou numa fonte; dê a URL da fonte e a data. Nunca invente.
- Quando não achar o dado, diga "não encontrado" no campo, em vez de chutar.
- Contato = site ou o que está publicado na página da empresa (não invente telefone nem e-mail).
- Responda em português do Brasil, frases curtas e claras (a usuária é iniciante).
- Devolva SÓ um JSON, sem texto fora dele, no formato:
{{"titulo":"...","resumo":"2 a 4 frases com a resposta direta","colunas":[{{"k":"chave","l":"Rótulo"}}],"itens":[{{...}}],
"recomendacao":"o que fazer agora, em 2 ou 3 frases","fontes":[{{"nome":"...","url":"https://..."}}],"extra":{{}}}}
"""

TIPOS = {
    "fornecedores": """TAREFA: encontre 10 fornecedores REAIS (cooperativas, associações extrativistas, beneficiadoras, produtores, indústrias)
do produto pedido, nos estados indicados (onde há plantio/extrativismo dessa matéria-prima). Prefira quem vende no atacado e tem
documentação (CNPJ ativo, certificações, rastreabilidade). Colunas: fornecedor, cidade_uf, tipo, produtos, capacidade, certificacoes,
contato, preco (só se publicado; senão "sob consulta"), fonte (URL). Em extra.perguntas, 5 perguntas para fazer ao fornecedor.""",
    "ncm": """TAREFA: indique a classificação fiscal NCM (8 dígitos) correta para o produto descrito, com base na TEC/NCM vigente,
soluções de consulta da Receita Federal (Cosit) e ditames do Mercosul. Colunas: ncm, descricao_oficial, quando_usar, aliquotas
(II e IPI quando achar), exportacao (exigências administrativas na exportação: MAPA, Ibama, Anvisa), fonte. Ordene do mais provável
para o menos provável. Em extra.ncm_recomendado ponha só o código mais indicado (formato 0000.00.00) e em extra.alerta um aviso se
houver dúvida (sugira confirmar com despachante ou consulta formal).""",
    "preco_mercado": """TAREFA: descubra quanto o comprador paga HOJE (no mês/ano pedido) em média por kg do produto no mercado indicado
(importador no país de destino, ou comprador atacadista/varejista no estado brasileiro indicado). Use bolsas (ICE, B3), boletins
(CONAB, Cepea, ICO, INC Nut Fruit, USDA, Eurostat/Comtrade preço médio de importação), atacadistas e listas de preço publicadas.
Colunas: mercado, tipo_comprador, preco_min, preco_max, moeda, unidade, referencia (FOB/CIF/atacado/varejo), data_fonte, fonte.
Em extra ponha: media_usd_kg (número), media_brl_kg (número, se aplicável), bolsa (nome e valor da bolsa de referência, se existir),
sugestao_preco (faixa de preço de venda competitiva para a Raizêra, explicando a conta).""",
    "cotacoes": """TAREFA: para CADA produto da lista (os que não têm bolsa de valores), encontre o preço de mercado ATUAL por kg:
exportação FOB Brasil em US$/kg e atacado Brasil em R$/kg (ou por litro para óleos). Colunas: produto_id, produto, usd_kg, brl_kg,
referencia, data_fonte, fonte. Use o produto_id exatamente como recebido. Em extra.precos ponha um objeto {produto_id: usd_kg}.""",
    "documentos": """TAREFA: liste os documentos exigidos para vender/exportar o produto da origem (estado) para o destino (país ou estado),
no modal indicado, e ONDE e COMO tirar cada um (órgão, site oficial, laboratório credenciado), com custo estimado e prazo.
Inclua quando fizer sentido: Proforma/Commercial Invoice, Packing List, Nota Fiscal (NF-e), Registro de Exportação/DU-E, Certificado de
Origem (federação/associação comercial; ICO para café), Certificado Fitossanitário (MAPA/Vigiagro), laudos de micotoxinas
(ocratoxina A, aflatoxinas) e de qualidade (Q-Grader / R-Grader para café), certificado de fumigação/ISPM-15 para paletes, exigências do
país de destino. Para laudos, indique os 3 laboratórios credenciados (MAPA/ISO 17025) mais em conta no estado de origem e os melhores do
Brasil, com preço publicado quando houver. Colunas: documento, obrigatorio (sim/quando exigido), quem_emite, onde (URL oficial),
custo, prazo, observacao.""",
    "frete": """TAREFA: estime o frete para o envio descrito (origem, destino, peso, medidas, valor) e compare canais: Correios (PAC, SEDEX,
Exporta Fácil), transportadoras, couriers internacionais (DHL, FedEx, UPS), agregadores (Melhor Envio, Frenet, Kangu) e marketplaces com
frete grátis ou subsidiado (Mercado Livre Full/Envios, Amazon FBA, Shopee) explicando as condições do frete grátis. Colunas: canal,
servico, preco_estimado, prazo, frete_gratis, como_contratar (URL), fonte. Em extra.melhor ponha a opção mais barata e a mais rápida.""",
    "ficha": """TAREFA: monte a FICHA TÉCNICA do produto para enviar a compradores (B2B), no idioma pedido, com base em regulamentos
(MAPA/ANVISA/Codex/UE) e fichas técnicas publicadas de produtos equivalentes. NÃO invente resultados de análise: os parâmetros vêm
como especificação/limite típico de mercado ou legal, com a fonte. Coloque em extra.ficha:
{"nome":"...","nome_cientifico":"...","descricao":"...","origem":"...","composicao":"...","parametros":[{"grupo":"Físico-químico|Microbiológico|Micotoxinas|Sensorial","parametro":"...","especificacao":"...","metodo":"..."}],
"embalagem":"...","validade":"...","armazenamento":"...","alergenos":"...","usos":"...","ncm":"..."}
Colunas da tabela: grupo, parametro, especificacao, metodo, fonte.""",
    "livre": """TAREFA: responda a pergunta da usuária pesquisando na internet. Se fizer sentido, use a tabela (colunas e itens) para
comparar opções; se não, deixe itens vazio e responda no resumo e na recomendação.""",
}


def agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def pesquisar(tipo: str, pedido: dict) -> dict:
    if not config.ANTHROPIC_API_KEY:
        return {"titulo": "Robô sem chave", "resumo": "A chave do Claude (ANTHROPIC_API_KEY) não está cadastrada no GitHub.", "itens": []}
    hoje = datetime.now(timezone.utc).strftime("%d/%m/%Y")
    texto = f"Hoje é {hoje}.\nPEDIDO ({tipo}):\n" + json.dumps(pedido, ensure_ascii=False, indent=1)
    corpo = {"model": config.MODELO_CRIATIVO, "max_tokens": 12000, "system": BASE + "\n" + TIPOS[tipo],
             "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": int(os.getenv("BUSCAS_MAX", "14"))}],
             "messages": [{"role": "user", "content": texto}]}
    resp = chamar("POST", "https://api.anthropic.com/v1/messages", timeout=500, json=corpo,
                  headers={"x-api-key": config.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    final = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text")
    m = re.search(r"\{.*\}", final, re.S)
    try:
        dados = json.loads(m.group(0)) if m else None
    except json.JSONDecodeError:
        dados = None
    if not isinstance(dados, dict):
        return {"titulo": "Sem resposta organizada", "resumo": (final or "A pesquisa não retornou dados.")[:1500], "itens": []}
    dados.setdefault("itens", [])
    dados.setdefault("colunas", [])
    uso = resp.get("usage", {})
    dados["buscas_feitas"] = (uso.get("server_tool_use") or {}).get("web_search_requests", 0)
    return dados


def main() -> None:
    tipo = (os.getenv("TIPO") or "livre").strip()
    if tipo not in TIPOS:
        tipo = "livre"
    try:
        pedido = json.loads(os.getenv("PEDIDO") or "{}")
    except json.JSONDecodeError:
        pedido = {"pergunta": os.getenv("PEDIDO", "")}
    pid = re.sub(r"[^a-zA-Z0-9_-]", "", os.getenv("ID") or "")[:40] or agora()
    print("Tipo:", tipo, "| id:", pid)
    if config.SIMULAR:
        res = {"titulo": "Simulação", "resumo": "Nenhuma busca real foi feita.", "colunas": [{"k": "a", "l": "A"}], "itens": [{"a": "teste"}]}
    else:
        try:
            res = pesquisar(tipo, pedido)
        except Exception as e:     # registra o erro para o painel mostrar
            res = {"titulo": "Erro na pesquisa", "resumo": str(e)[:600], "itens": []}
    print("Resultado:", res.get("titulo"), "-", len(res.get("itens", [])), "itens")
    enc = relatorios.cifrado({"id": pid, "tipo": tipo, "pedido": pedido, "data": agora(), "resultado": res})
    if not enc:
        raise SystemExit("Cadastre o segredo PAINEL_SENHA: ele protege as respostas da IA.")
    gravar(pid, enc)


def gravar(pid: str, enc: str) -> None:
    repo = os.getenv("GITHUB_REPOSITORY", "")
    if config.SIMULAR or not (os.getenv("GITHUB_TOKEN") and repo):
        Path(f"local-ia-{pid}.enc").write_text(enc, encoding="utf-8")
        print("[local] resposta salva")
        return
    url = f"https://x-access-token:{os.environ['GITHUB_TOKEN']}@github.com/{repo}"
    for tentativa in range(6):
        with tempfile.TemporaryDirectory() as tmp:
            git = lambda *a, ok=True: subprocess.run(["git", "-C", tmp, *a], check=ok, capture_output=True, text=True)
            existe = subprocess.run(["git", "clone", "-q", "--depth", "1", "-b", BRANCH, url, tmp], capture_output=True).returncode == 0
            if not existe:
                git("init", "-q"); git("checkout", "-q", "-b", BRANCH)
            pasta = Path(tmp, "r"); pasta.mkdir(exist_ok=True)
            Path(pasta, pid + ".enc").write_text(enc, encoding="utf-8")
            arquivos = sorted(pasta.glob("*.enc"))  # o id começa com a data (base 36), então a ordem do nome é a do tempo
            for velho in arquivos[:-80]:
                velho.unlink()
            Path(tmp, "ia-status.json").write_text(json.dumps({"atualizado_em": agora(), "ultimo_id": pid}), encoding="utf-8")
            git("add", "-A")
            git("-c", "user.name=Robo IA", "-c", "user.email=robo@users.noreply.github.com", "commit", "-q", "-m", f"IA {pid}")
            if git("push", "-q", url, f"HEAD:{BRANCH}", ok=False).returncode == 0:
                print("Publicado: r/" + pid + ".enc")
                return
        time.sleep(3 + tentativa * 4)
    raise SystemExit("Não consegui gravar a resposta no GitHub (muitos pedidos ao mesmo tempo). Tente de novo.")

if __name__ == "__main__":
    main()
