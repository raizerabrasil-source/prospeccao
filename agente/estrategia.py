"""PLA – estrategista de crescimento  ·  SEO – especialista em busca e captação de leads.

Roda toda segunda-feira (workflow "Estratégia - PLA e SEO") e quando você pede pelo painel.
1) SEO: audita o site (página inicial + até 15 páginas do sitemap): título, descrição, H1, imagens sem ALT,
   idiomas (hreflang), dados estruturados, velocidade, robots e sitemap. O Claude monta palavras-chave por
   mercado e idioma, títulos e descrições prontos, pautas de conteúdo e canais B2B para captar leads no mundo.
2) PLA: junta os números da empresa (prospecção, clientes, pontos de venda, produtos e margens, conteúdo,
   faturas, contratos e finanças) e escreve o plano de ação de curto (30 dias), médio (90 dias) e longo prazo
   (12 meses), com metas e indicadores.
3) Publica o relatório CRIPTOGRAFADO no branch "estrategia-dados" e manda o resumo por e-mail.
Nada é alterado no site, nas redes ou nos cadastros: o robô analisa e recomenda.
"""
import html as H
import json
import os
import re
import time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlparse

import requests

from . import config, relatorios
from .claude import perguntar_json

BRANCH = "estrategia-dados"
SITE = (os.getenv("LINK_SITE") or "https://www.raizera.com.br").rstrip("/")
PLAN_URL = (os.getenv("PLANILHA_URL") or "").strip()
PLAN_CHAVE = (os.getenv("PLANILHA_CHAVE") or "").strip()
MARGEM_ALVO = float(os.getenv("MARGEM_ALVO") or "40")
HOJE = datetime.now(timezone(timedelta(hours=-3))).date()
UA = {"User-Agent": "Mozilla/5.0 (compatible; RaizeraSEO/1.0; +https://www.raizera.com.br)"}


# ---------------------------------------------------------------- SEO: auditoria técnica

def _get(url: str):
    t0 = time.time()
    r = requests.get(url, headers=UA, timeout=30, allow_redirects=True)
    return r, round(time.time() - t0, 2)


def _meta(doc: str, nome: str, attr: str = "name") -> str:
    m = re.search(r'<meta[^>]+' + attr + r'=["\']' + re.escape(nome) + r'["\'][^>]*>', doc, re.I)
    if not m:
        return ""
    c = re.search(r'content=["\']([^"\']*)', m.group(0), re.I)
    return H.unescape(c.group(1)).strip() if c else ""


def _texto(doc: str) -> str:
    doc = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", doc, flags=re.S | re.I)
    return re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", doc))).strip()


def analisar_pagina(url: str) -> dict:
    try:
        r, seg = _get(url)
    except requests.RequestException as e:
        return {"url": url, "erro": str(e)[:200]}
    doc = r.text if "html" in r.headers.get("content-type", "") else ""
    tit = re.search(r"<title[^>]*>(.*?)</title>", doc, re.S | re.I)
    h1 = [_texto(x) for x in re.findall(r"<h1[^>]*>(.*?)</h1>", doc, re.S | re.I)]
    imgs = re.findall(r"<img\b[^>]*>", doc, re.I)
    sem_alt = [i for i in imgs if not re.search(r'\balt=["\'][^"\']+', i, re.I)]
    jsonld = re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', doc, re.S | re.I)
    tipos = sorted(set(re.findall(r'"@type"\s*:\s*"([^"]+)"', " ".join(jsonld))))
    host = urlparse(url).netloc
    links = re.findall(r'href=["\']([^"\'#]+)', doc, re.I)
    internos = {urljoin(url, l).split("?")[0] for l in links if urlparse(urljoin(url, l)).netloc == host}
    texto = _texto(doc)
    return {
        "url": r.url, "status": r.status_code, "segundos": seg, "kb": round(len(r.content) / 1024),
        "titulo": _texto(tit.group(1)) if tit else "", "descricao": _meta(doc, "description"),
        "h1": h1[:3], "qtd_h1": len(h1), "imagens": len(imgs), "imagens_sem_alt": len(sem_alt),
        "lang": (re.search(r'<html[^>]+lang=["\']([^"\']+)', doc, re.I) or [None, ""])[1],
        "hreflang": sorted(set(re.findall(r'hreflang=["\']([^"\']+)', doc, re.I))),
        "canonical": bool(re.search(r'rel=["\']canonical', doc, re.I)), "og": bool(_meta(doc, "og:title", "property")),
        "dados_estruturados": tipos, "palavras": len(texto.split()), "links_internos": len(internos),
        "whatsapp": "wa.me" in doc or "api.whatsapp" in doc, "formulario": "<form" in doc.lower(),
        "amostra_texto": texto[:700], "_internos": sorted(internos)[:60],
    }


def paginas_do_sitemap() -> list[str]:
    urls = []
    for cand in (SITE + "/sitemap.xml", SITE + "/sitemap_index.xml"):
        try:
            r, _ = _get(cand)
        except requests.RequestException:
            continue
        if r.ok and "<loc>" in r.text:
            locs = re.findall(r"<loc>\s*([^<]+?)\s*</loc>", r.text)
            for l in locs:
                if l.endswith(".xml") and len(urls) < 15:
                    try:
                        urls += re.findall(r"<loc>\s*([^<]+?)\s*</loc>", _get(l)[0].text)
                    except requests.RequestException:
                        pass
                else:
                    urls.append(l)
            break
    return list(dict.fromkeys(u for u in urls if not re.search(r"\.(jpg|jpeg|png|webp|pdf)$", u, re.I)))


def auditar_site() -> dict:
    print("SEO: auditando", SITE)
    home = analisar_pagina(SITE + "/")
    if home.get("erro"):
        return {"site": SITE, "erro": home["erro"], "paginas": [], "problemas": [{"prioridade": "alta", "pagina": SITE, "problema": "O site não abriu para o robô.", "como_corrigir": "Confira se o site está no ar e se não bloqueia robôs."}]}
    urls = paginas_do_sitemap()
    tem_sitemap = bool(urls)
    if not urls:
        urls = home.pop("_internos", [])
    paginas = [home] + [analisar_pagina(u) for u in urls if u.rstrip("/") != SITE][:15]
    for p in paginas:
        p.pop("_internos", None)
    try:
        robots = _get(SITE + "/robots.txt")[0]
        tem_robots = robots.ok and "user-agent" in robots.text.lower()
    except requests.RequestException:
        tem_robots = False
    probs = []
    def P(prio, pag, prob, como):
        probs.append({"prioridade": prio, "pagina": pag, "problema": prob, "como_corrigir": como})
    if not tem_sitemap:
        P("alta", SITE, "Não encontrei o sitemap.xml.", "Ative o sitemap na plataforma do site e envie no Google Search Console.")
    if not tem_robots:
        P("media", SITE, "Não encontrei o robots.txt.", "Crie um robots.txt apontando para o sitemap.")
    if not home.get("hreflang"):
        P("alta", SITE, "O site não indica versões em outros idiomas (hreflang).", "Crie páginas em inglês e espanhol e ligue as versões com hreflang: é assim que importadores de fora acham a Raizêra.")
    if not any("Organization" in t or "LocalBusiness" in t for t in home.get("dados_estruturados", [])):
        P("media", SITE, "Faltam dados estruturados da empresa (schema.org).", "Cole na página inicial o código JSON-LD que está no relatório.")
    for p in paginas:
        if p.get("erro") or (p.get("status") or 200) >= 400:
            P("alta", p["url"], f"Página com erro ({p.get('status') or p.get('erro')}).", "Corrija ou redirecione (301) para uma página que funcione.")
            continue
        t, d = p.get("titulo", ""), p.get("descricao", "")
        if not t or len(t) < 25 or len(t) > 65:
            P("alta" if not t else "media", p["url"], f"Título com {len(t)} caracteres.", "Use 45 a 60 caracteres com a palavra principal no começo.")
        if not d or len(d) < 70 or len(d) > 165:
            P("media", p["url"], f"Descrição (meta description) com {len(d)} caracteres.", "Escreva 140 a 160 caracteres com benefício e chamada para ação.")
        if p.get("qtd_h1") != 1:
            P("media", p["url"], f"A página tem {p.get('qtd_h1')} títulos H1.", "Deixe exatamente 1 H1 por página.")
        if p.get("imagens_sem_alt"):
            P("media", p["url"], f"{p['imagens_sem_alt']} de {p['imagens']} imagens sem texto alternativo (ALT).", "Descreva cada foto (ex.: 'grãos de café robusta amazônico').")
        if (p.get("segundos") or 0) > 3 or (p.get("kb") or 0) > 1500:
            P("media", p["url"], f"Página pesada/lenta ({p.get('kb')} KB, {p.get('segundos')} s).", "Comprima as imagens (WebP) e reduza scripts.")
        if (p.get("palavras") or 0) < 250:
            P("baixa", p["url"], f"Pouco texto ({p.get('palavras')} palavras).", "Páginas de produto precisam de 300+ palavras: origem, especificação, embalagem, MOQ, certificações.")
        if not p.get("og"):
            P("baixa", p["url"], "Sem Open Graph (prévia bonita no WhatsApp/LinkedIn).", "Preencha título, descrição e imagem de compartilhamento.")
    ordem = {"alta": 0, "media": 1, "baixa": 2}
    probs.sort(key=lambda x: ordem.get(x["prioridade"], 3))
    nota = max(0, 100 - sum({"alta": 9, "media": 4, "baixa": 1}[x["prioridade"]] for x in probs))
    return {"site": SITE, "nota_tecnica": nota, "sitemap": tem_sitemap, "robots": tem_robots, "paginas": paginas, "problemas": probs[:60]}


SEO_PERSONA = """Você é o SEO, especialista sênior em SEO internacional B2B e geração de leads para exportadores de alimentos.
Empresa: Raizêra Agroflorestal (Porto Velho/RO, Amazônia, Brasil), vende café (robusta amazônico e arábica especial),
amêndoas e nibs de cacau, castanha-do-pará, açaí e guaraná em pó e óleos, a granel, white label e private label, para
importadores, distribuidores, torrefações, indústrias e varejo no Brasil e no mundo. Diferenciais: origem amazônica,
comunidades extrativistas, rastreabilidade, comércio justo. Site: {site}.
Com base na auditoria técnica e nos dados, responda SOMENTE em JSON (português, exceto as palavras-chave e textos nos idiomas dos mercados):
{{"nota": 0-100, "resumo": "3 frases", "prioridades": ["5 ações mais importantes, simples, em ordem"],
"palavras_chave": [{{"idioma":"en|pt|es|de|fr|it|ar|zh|ja","mercado":"ex.: EUA","palavra":"...","intencao":"compra B2B|informação|marca","volume":"alto|medio|baixo","pagina_alvo":"página do site que deve ranquear"}}] (20 a 25, cobrindo os produtos e os mercados mais promissores),
"metas_paginas": [{{"pagina":"url ou nome","title":"<=60 caracteres","description":"<=155 caracteres","h1":"..."}}] (para as páginas auditadas e as que devem ser criadas),
"paginas_novas": [{{"titulo":"...","idioma":"...","palavra":"...","por_que":"..."}}] (6 a 10),
"conteudos": [{{"titulo":"artigo/blog","idioma":"...","palavra":"...","esboco":["3 tópicos curtos"]}}] (6),
"canais_leads": [{{"canal":"ex.: Google Business Profile, LinkedIn, Alibaba, Tridge, Europages, ApexBrasil, feiras","acao":"o que fazer","custo":"grátis|baixo|médio","prazo":"dias"}}] (8 a 12, foco em captar importadores no mundo),
"jsonld": {{objeto JSON-LD schema.org do tipo Organization com makesOffer dos produtos, curto}},
"utm": "como nomear os links por canal (utm_source/medium/campaign) para saber de onde vêm os leads"}}"""

PLA_PERSONA = """Você é o PLA, estrategista sênior de crescimento (ex-diretor comercial de exportadora de alimentos e consultor de
estratégia), assessorando o dono da Raizêra Agroflorestal, que é iniciante em tecnologia: escreva simples e direto, em português.
Hoje é {hoje}. Toda ação precisa de data de início e data limite reais (YYYY-MM-DD), em dias úteis e distribuídas para não acumular tudo
na mesma semana: curto prazo dentro de 30 dias, médio entre 30 e 90 dias, longo entre 90 dias e 12 meses.
Regra da empresa: margem LÍQUIDA mínima de {margem}% em cada produto. Use SOMENTE os dados fornecidos; quando um dado faltar,
diga o que medir. Responda SOMENTE em JSON:
{{"manchete":"1 frase com a situação","nota_crescimento":0-100,"diagnostico":["5 a 8 pontos: forças, gargalos, oportunidades"],
"metas":[{{"indicador":"ex.: leads qualificados/mês","atual":"valor ou 'medir'","meta_30d":"...","meta_90d":"...","meta_12m":"..."}}] (6 a 8),
"plano":{{"curto":[{{"acao":"verbo + o quê","por_que":"...","como":["2-4 passos"],"responsavel":"você|LIA|ZAP|VOZ|SEO|AMA|MKT|representantes|contador","inicio":"YYYY-MM-DD","data_limite":"YYYY-MM-DD","prazo":"ex.: 7 dias","indicador":"...","impacto":"alto|medio|baixo","esforco":"alto|medio|baixo"}}] (6 a 8, próximos 30 dias),
"medio":[mesmo formato] (5 a 7, 90 dias), "longo":[mesmo formato] (4 a 6, 12 meses)}},
"canais":[{{"canal":"...","prioridade":1-5,"por_que":"..."}}],
"campanhas":[{{"tema":"...","publico":"...","mensagem":"...","canais":"...","mes":"..."}}] (4),
"precos":["observações sobre preço e margem de {margem}% por produto"],
"riscos":[{{"risco":"...","plano_b":"..."}}] (3 a 5)}}"""


def pedir(persona: str, pedido: str, simulado: dict) -> dict:
    """Pede JSON ao Claude; se vier cortado ou inválido, tenta de novo pedindo resposta mais curta."""
    ultimo = None
    for tentativa, extra in enumerate(("", "\n\nIMPORTANTE: a resposta anterior ficou longa demais ou com JSON inválido. Responda com JSON VÁLIDO e MAIS CURTO (metade dos itens), sem comentários.")):
        try:
            r = perguntar_json(persona + extra, pedido, max_tokens=16000, simulado=simulado)
            if r:
                return r
        except Exception as e:
            ultimo = e
            print(f"Claude (tentativa {tentativa + 1}) falhou: {str(e)[:300]}")
    raise ultimo or ValueError("resposta vazia")


# ---------------------------------------------------------------- Dados da empresa

def planilha() -> dict:
    if not (PLAN_URL and PLAN_CHAVE):
        return {}
    try:
        r = requests.post(PLAN_URL, data=json.dumps({"chave": PLAN_CHAVE, "acao": "cad_ler", "importar": False}), timeout=300)
        j = r.json()
        return j.get("tabelas", {}) if j.get("ok") else {}
    except Exception as e:
        print("Planilha:", e)
        return {}


def _n(x) -> float:
    try:
        return float(str(x).replace(",", "."))
    except (TypeError, ValueError):
        return 0.0


def margem_produto(p: dict, dolar: float) -> dict:
    custo = _n(p.get("custo")) + _n(p.get("frete_un"))
    perc = (_n(p.get("impostos")) + _n(p.get("despesas")) + _n(p.get("comissao") or 5)) / 100
    preco = _n(p.get("preco_brl"))
    margem = (preco - custo - preco * perc) / preco if preco and custo else None
    den = 1 - perc - MARGEM_ALVO / 100
    minimo = custo / den if custo and den > 0 else None
    return {"produto": p.get("nome"), "preco_brl": preco or None, "preco_usd": _n(p.get("preco_usd")) or None, "custo_total": custo or None,
            "margem_liquida_%": round(margem * 100, 1) if margem is not None else None, "preco_minimo_brl": round(minimo, 2) if minimo else None,
            "preco_minimo_usd": round(minimo / dolar, 2) if minimo and dolar else None}


def dolar_hoje() -> float:
    try:
        j = requests.get("https://economia.awesomeapi.com.br/json/last/USD-BRL", timeout=20).json()
        return float(j["USDBRL"]["bid"])
    except Exception:
        return 0.0


def numeros_empresa() -> dict:
    tab = planilha()
    dolar = dolar_hoje()
    cli, pdv, prod = tab.get("clientes", []), tab.get("pdv", []), tab.get("produtos", [])
    cont, fat, ctr, camp = tab.get("conteudo", []), tab.get("faturas", []), tab.get("contratos", []), tab.get("campanhas", [])
    fat_mes = defaultdict(float)
    for f in fat:
        if f.get("status") not in ("Cancelada", "Rascunho"):
            fat_mes[(f.get("data") or "")[:7] + " " + (f.get("moeda") or "")] += _n(f.get("total"))
    prosp = {}
    t = relatorios.ler("prospeccao-dados", "resumo.json")
    if t:
        try:
            r = json.loads(t)
            prosp = {k: r.get(k) for k in ("total_contatos", "enviados", "enviados_hoje", "responderam", "interessados", "reunioes", "descadastros", "taxa_resposta", "por_pais") if k in r}
            if isinstance(prosp.get("por_pais"), dict):
                prosp["por_pais"] = dict(sorted(prosp["por_pais"].items(), key=lambda x: -(x[1] if isinstance(x[1], (int, float)) else 0))[:15])
        except Exception:
            pass
    fin = relatorios.ler_enc("financeiro-dados", "financeiro.enc")
    return {
        "data": str(HOJE), "dolar": dolar,
        "prospeccao_email": prosp,
        "clientes": {"total": len(cli), "por_status": Counter(c.get("status") for c in cli), "por_origem": Counter(c.get("origem") for c in cli),
                     "por_pais": Counter((c.get("pais") or "Brasil") for c in cli).most_common(12), "por_tipo": Counter(c.get("tipo") for c in cli)},
        "pontos_de_venda": {"total": len(pdv), "ativos": sum(1 for p in pdv if p.get("status") != "Inativo"), "vendas_mes_brl": round(sum(_n(p.get("vendas")) for p in pdv), 2),
                            "por_uf": Counter(p.get("uf") for p in pdv).most_common(10), "por_tipo": Counter(p.get("tipo") for p in pdv)},
        "produtos_e_margem": [margem_produto(p, dolar) for p in prod if p.get("ativo") != "Não"][:30],
        "conteudo_redes": {"total": len(cont), "por_etapa": Counter(c.get("etapa") for c in cont), "por_rede": Counter(c.get("rede") for c in cont)},
        "campanhas": [{k: c.get(k) for k in ("nome", "objetivo", "produto", "status", "inicio")} for c in camp][:10],
        "faturamento_documentos": dict(fat_mes), "faturas_por_status": Counter(f.get("status") for f in fat),
        "contratos": Counter(c.get("status") for c in ctr),
        "financeiro": {"indicadores": (fin.get("indicadores") or {}), "manchete": (fin.get("analise") or {}).get("manchete")} if fin else "sem relatório financeiro",
    }


# ---------------------------------------------------------------- Relatório

SEO_SIM = {"nota": 62, "resumo": "Simulação: o site tem boa base, mas falta versão em inglês e páginas por produto.", "prioridades": ["Criar páginas em inglês", "Página por produto", "Google Business Profile", "Sitemap no Search Console", "JSON-LD"],
           "palavras_chave": [{"idioma": "en", "mercado": "EUA", "palavra": "brazil nuts wholesale supplier", "intencao": "compra B2B", "volume": "medio", "pagina_alvo": "/en/brazil-nuts"}],
           "metas_paginas": [], "paginas_novas": [], "conteudos": [], "canais_leads": [{"canal": "LinkedIn", "acao": "Página da empresa + posts semanais", "custo": "grátis", "prazo": "7"}], "jsonld": "{}", "utm": "utm_source=canal&utm_medium=tipo&utm_campaign=campanha"}
PLA_SIM = {"manchete": "Simulação: base pronta, falta tração comercial.", "nota_crescimento": 55, "diagnostico": ["Simulação"], "metas": [],
           "plano": {"curto": [{"acao": "Ligar a LIA", "por_que": "gerar leads", "como": ["Simular", "Ligar"], "responsavel": "LIA", "prazo": "7 dias", "indicador": "e-mails/dia", "impacto": "alto", "esforco": "baixo"}], "medio": [], "longo": []},
           "canais": [], "campanhas": [], "precos": [], "riscos": []}


def html_email(seo: dict, pla: dict) -> str:
    e = H.escape
    def lista(xs): return "<ul>" + "".join(f"<li>{e(str(x))}</li>" for x in xs) + "</ul>"
    def acoes(xs): return "<ol>" + "".join(f"<li><b>{e(a.get('acao',''))}</b> — {e(a.get('por_que',''))} <i>({e(a.get('responsavel',''))}, {e(str(a.get('prazo','')))})</i></li>" for a in xs) + "</ol>"
    p = pla.get("plano", {})
    tarefas = sorted([dict(a, horizonte=h) for h, xs in (("30 dias", p.get("curto", [])), ("90 dias", p.get("medio", [])), ("12 meses", p.get("longo", []))) for a in xs],
                     key=lambda a: a.get("data_limite") or "9999")
    def dbr(x): return "-".join(reversed(str(x or "").split("-"))).replace("-", "/") if x else "—"
    agenda = ("<h3>📅 Agenda de tarefas</h3><table style='border-collapse:collapse;width:100%;font-size:13px'><tr style='background:#EEF3E8'><th align=left>Até</th><th align=left>Tarefa</th><th align=left>Quem</th><th align=left>Prazo</th></tr>" +
              "".join(f"<tr><td style='border-bottom:1px solid #E4E7E0;padding:4px'><b>{dbr(a.get('data_limite'))}</b></td><td style='border-bottom:1px solid #E4E7E0;padding:4px'>{e(a.get('acao',''))}</td><td style='border-bottom:1px solid #E4E7E0;padding:4px'>{e(a.get('responsavel',''))}</td><td style='border-bottom:1px solid #E4E7E0;padding:4px'>{a['horizonte']}</td></tr>" for a in tarefas) + "</table>")
    return f"""<div style="font-family:Arial,sans-serif;max-width:680px;color:#1B2416">
<div style="background:#1F4214;color:#fff;padding:16px 20px;border-bottom:4px solid #E9B92F"><b style="font-size:18px">Raizêra · Plano de ação da semana</b><br><small>{HOJE.strftime('%d/%m/%Y')} · PLA (estratégia) e SEO</small></div>
<div style="padding:16px 20px"><h2 style="color:#2F6B2A;font-size:17px">{e(pla.get('manchete',''))}</h2>
<p>Nota de crescimento: <b>{pla.get('nota_crescimento','—')}</b>/100 · Nota de SEO: <b>{seo.get('nota','—')}</b>/100</p>
<h3>Diagnóstico</h3>{lista(pla.get('diagnostico', []))}{agenda}
<h3>Próximos 30 dias</h3>{acoes(p.get('curto', []))}<h3>Próximos 90 dias</h3>{acoes(p.get('medio', []))}<h3>12 meses</h3>{acoes(p.get('longo', []))}
<h3>SEO: o que fazer primeiro</h3>{lista(seo.get('prioridades', []))}
<p style="color:#56614F;font-size:13px">Relatório completo com palavras-chave, textos prontos para o site e canais de leads: painel → abas <b>Estratégia · PLA</b> e <b>SEO</b> (abra com a senha dos relatórios).</p></div></div>"""


def main() -> None:
    print(f"PLA e SEO – {HOJE}")
    erros = []
    try:
        audit = auditar_site()
    except Exception as e:
        audit = {"site": SITE, "erro": str(e), "paginas": [], "problemas": []}; erros.append(f"Auditoria do site: {e}")
    paginas_resumo = [{k: p.get(k) for k in ("url", "status", "titulo", "descricao", "h1", "imagens_sem_alt", "imagens", "hreflang", "dados_estruturados", "palavras", "segundos", "kb", "amostra_texto")} for p in audit.get("paginas", [])]
    try:
        seo = pedir(SEO_PERSONA.format(site=SITE), "Auditoria técnica do site:\n" + json.dumps({**{k: v for k, v in audit.items() if k != "paginas"}, "paginas": paginas_resumo}, ensure_ascii=False)[:40000], SEO_SIM)
        if isinstance(seo.get("jsonld"), (dict, list)):
            seo["jsonld"] = json.dumps(seo["jsonld"], ensure_ascii=False, indent=1)
    except Exception as e:
        seo = {"nota": audit.get("nota_tecnica"), "resumo": "A análise do Claude falhou hoje; a auditoria técnica está abaixo.", "prioridades": [], "erro": str(e)}; erros.append(f"SEO (Claude): {e}")
    seo["auditoria"] = audit
    dados = numeros_empresa()
    try:
        pla = pedir(PLA_PERSONA.format(margem=int(MARGEM_ALVO), hoje=HOJE.strftime("%d/%m/%Y (%A)")), "Números da empresa hoje:\n" + json.dumps(dados, ensure_ascii=False, default=str)[:40000] +
                    "\n\nResumo do SEO:\n" + json.dumps({k: seo.get(k) for k in ("nota", "resumo", "prioridades", "canais_leads")}, ensure_ascii=False)[:8000], PLA_SIM)
    except Exception as e:
        pla = {"manchete": "A análise estratégica falhou hoje.", "plano": {}, "erro": str(e)}; erros.append(f"PLA (Claude): {e}")
    agora = datetime.now(timezone.utc).isoformat(timespec="seconds")
    rel = {"atualizado_em": agora, "pla": pla, "seo": seo, "dados": dados, "erros": erros, "simulacao": config.SIMULAR}
    status = {"atualizado_em": agora, "nota_seo": seo.get("nota"), "nota_crescimento": pla.get("nota_crescimento"), "problemas_seo": len(audit.get("problemas", [])),
              "paginas_auditadas": len(audit.get("paginas", [])), "erros": len(erros), "simulacao": config.SIMULAR}
    arquivos = {"estrategia-status.json": relatorios.json_txt(status)}
    enc = relatorios.cifrado(rel)
    if enc:
        arquivos["estrategia.enc"] = enc
    if config.SIMULAR:
        arquivos["estrategia-local.json"] = relatorios.json_txt(rel)
    relatorios.publicar(BRANCH, arquivos)
    try:
        relatorios.email(f"[PLA] Plano de ação da semana · {pla.get('manchete','')[:70]}", json.dumps(pla.get("plano", {}), ensure_ascii=False, indent=1)[:20000],
                         html_email(seo, pla), remetente_nome="PLA · Estratégia Raizêra")
    except Exception as e:
        print("E-mail falhou:", e)
    for e in erros:
        print("ERRO:", e[:500])
    print("Pronto.", status)


if __name__ == "__main__":
    main()
