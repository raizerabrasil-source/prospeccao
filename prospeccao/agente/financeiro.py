"""AMA – analista financeira sênior da Raizêra.

Roda todo dia (GitHub Actions, workflow "Financeiro - AMA analista sênior") e sob demanda pelo painel:
1) Olist ERP (API v2, segredo OLIST_TOKEN): contas a pagar e a receber dos últimos 12 meses e dos próximos 4 meses,
   com categoria e competência.
2) Documentos do gov.br (DAS, DARF, DCTFWeb, FGTS, parcelamentos, notificações...) que você salva na pasta do Drive
   "Raizera - Documentos/7 - Contabilidade e gov.br". A AMA lê cada PDF/imagem e extrai o que pagar e quando.
3) Monta o DRE (por competência) e o DFC (método direto: realizado + projeção de 13 semanas).
4) Escreve a leitura estratégica, alertas e plano de ação (persona sênior) e manda um e-mail quando há urgência.

O relatório completo é CRIPTOGRAFADO com PAINEL_SENHA (o repositório é público) e publicado no branch
"financeiro-dados" (financeiro.enc). Só sai em claro um status sem valores (financeiro-status.json).

A AMA lê, calcula, analisa e avisa. Ela não faz pagamentos nem entra no gov.br: pagar e baixar as guias é com você.
"""
import base64
import json
import os
import re
import subprocess
import tempfile
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path

import requests

from . import config, estado
from .rede import chamar

BRANCH = "financeiro-dados"
REPO = os.getenv("GITHUB_REPOSITORY", "")
OLIST = (os.getenv("OLIST_TOKEN") or "").strip()
PLAN_URL = (os.getenv("PLANILHA_URL") or "").strip()
PLAN_CHAVE = (os.getenv("PLANILHA_CHAVE") or "").strip()
API = "https://api.tiny.com.br/api2/"
MAX_DETALHES = int(os.getenv("MAX_DETALHES", "450"))
HOJE = datetime.now(timezone(timedelta(hours=-3))).date()

LINHAS = {
    "receita_bruta": "Receita bruta de vendas", "deducoes": "(−) Impostos sobre vendas e deduções", "custos": "(−) Custo dos produtos vendidos",
    "desp_comerciais": "(−) Despesas comerciais e logísticas", "desp_pessoal": "(−) Despesas com pessoal e pró-labore",
    "desp_administrativas": "(−) Despesas administrativas", "desp_financeiras": "(−) Despesas financeiras",
    "receitas_financeiras": "(+) Receitas financeiras", "outras_receitas": "(+) Outras receitas", "impostos_lucro": "(−) IRPJ e CSLL",
    "investimentos": "Investimentos (máquinas, veículos, obras)", "financiamentos": "Empréstimos, financiamentos e parcelamentos",
    "retiradas": "Distribuição de lucros / retiradas", "transferencias": "Transferências entre contas"}
FORA_DRE = {"investimentos", "financiamentos", "retiradas", "transferencias"}


def iso(d) -> str:
    return d.isoformat() if d else ""


def br(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def data_br(txt) -> date | None:
    try:
        return datetime.strptime(str(txt).strip()[:10], "%d/%m/%Y").date()
    except ValueError:
        return None


def num(x) -> float:
    try:
        return float(str(x).replace(",", ".")) if x not in (None, "") else 0.0
    except ValueError:
        return 0.0


# ---------------------------------------------------------------- Olist ERP (API v2)

def tiny(endpoint: str, **params) -> dict:
    params.update(token=OLIST, formato="json")
    for i in range(5):
        r = requests.post(API + endpoint, data=params, timeout=60)
        try:
            ret = r.json().get("retorno", {})
        except ValueError:
            time.sleep(5 * (i + 1)); continue
        if ret.get("status") == "OK":
            return ret
        erros = " ".join(str(e.get("erro", "")) for e in ret.get("erros", []) if isinstance(e, dict))
        cod = str(ret.get("codigo_erro", ""))
        if cod == "20" or "não retornou registros" in erros.lower():
            return {"contas": [], "numero_paginas": 0}
        if cod == "6" or "bloquead" in erros.lower() or "excedido" in erros.lower():
            time.sleep(30 * (i + 1)); continue          # limite de chamadas por minuto
        raise RuntimeError(f"Olist {endpoint}: erro {cod} {erros}".strip())
    raise RuntimeError(f"Olist {endpoint}: limite de chamadas atingido, tente mais tarde")


def listar(tipo: str, ini: date, fim: date) -> list:
    ep = "contas.pagar.pesquisa.php" if tipo == "pagar" else "contas.receber.pesquisa.php"
    saida, pagina = [], 1
    while True:
        ret = tiny(ep, data_ini_vencimento=br(ini), data_fim_vencimento=br(fim), pagina=pagina)
        for c in ret.get("contas", []) or []:
            saida.append(c.get("conta", c))
        if pagina >= int(ret.get("numero_paginas") or 0):
            return saida
        pagina += 1
        time.sleep(1.1)


def detalhar(tipo: str, cid) -> dict:
    ret = tiny("conta.pagar.obter.php" if tipo == "pagar" else "conta.receber.obter.php", id=cid)
    c = ret.get("conta", {})
    comp = str(c.get("competencia") or "")
    m = re.match(r"(\d{1,2})/(\d{4})", comp)
    cli = c.get("cliente") or {}
    return {"categoria": c.get("categoria") or "", "competencia": f"{m.group(2)}-{int(m.group(1)):02d}" if m else "",
            "ocorrencia": c.get("ocorrencia") or "", "cnpj": cli.get("cpf_cnpj") or ""}


def contas_olist(cache: dict) -> tuple[list, list]:
    avisos = []
    if not OLIST:
        return [], ["Sem token do Olist (o plano Avance não tem API): a AMA usa as planilhas exportadas que estão na pasta do Drive."]
    ini = (HOJE.replace(day=1) - timedelta(days=366)).replace(day=1)
    fim = HOJE + timedelta(days=125)
    todas, novos = [], 0
    for tipo in ("pagar", "receber"):
        for c in listar(tipo, ini, fim):
            chave = f"{tipo}:{c.get('id')}"
            det = cache.get(chave)
            if det is None and novos < MAX_DETALHES:
                try:
                    det = detalhar(tipo, c.get("id")); novos += 1; time.sleep(1.1)
                except Exception as e:
                    avisos.append(f"Não consegui detalhar a conta {chave}: {e}"); det = None
            if det is not None:
                cache[chave] = det
            det = det or {}
            emissao, venc = data_br(c.get("data_emissao")), data_br(c.get("data_vencimento"))
            todas.append({"id": chave, "tipo": tipo, "nome": c.get("nome_cliente") or "", "historico": c.get("historico") or "",
                          "doc": c.get("numero_doc") or "", "emissao": iso(emissao), "vencimento": iso(venc),
                          "valor": num(c.get("valor")), "saldo": num(c.get("saldo")), "situacao": (c.get("situacao") or "").lower(),
                          "categoria": det.get("categoria", ""), "competencia": det.get("competencia", ""), "origem": "Olist"})
    if novos >= MAX_DETALHES:
        avisos.append("Muitas contas novas: detalhei parte hoje e o restante entra nas próximas análises.")
    print(f"Olist: {len(todas)} contas ({novos} detalhadas agora)")
    return todas, avisos


# ---------------------------------------------------------------- Planilhas exportadas do Olist (plano sem API)

import csv
import hashlib
import io
import unicodedata


def _norm(x) -> str:
    return unicodedata.normalize("NFD", str(x or "")).encode("ascii", "ignore").decode().lower().strip()


def _num_br(x) -> float:
    if x is None or x == "":
        return 0.0
    if isinstance(x, (int, float)):
        return float(x)
    s = str(x).strip().replace("R$", "").replace("\xa0", "").replace(" ", "")
    neg = s.startswith("-") or (s.startswith("(") and s.endswith(")"))
    s = s.strip("-()")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        v = float(s)
    except ValueError:
        return 0.0
    return -v if neg else v


def _data(x) -> date | None:
    if isinstance(x, datetime):
        return x.date()
    if isinstance(x, date):
        return x
    t = str(x or "").strip()[:10]
    for f in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(t, f).date()
        except ValueError:
            pass
    return None


COLUNAS = [  # (campo, padrões) — a ordem importa: o primeiro que casar fica com a coluna
    ("id", [r"^id$", r"^id ", r"^codigo$"]), ("vencimento", [r"venc"]),
    ("pagamento", [r"data (de |do |da )?(pag|receb|liquid|baixa|quita)", r"^(pagamento|recebimento|liquidacao)$", r"^pago em", r"^recebido em"]),
    ("competencia", [r"compet"]), ("emissao", [r"emiss", r"^data$", r"data (de )?(cadastro|lancamento|inclus)"]),
    ("nome", [r"fornecedor", r"cliente", r"contato", r"^nome", r"razao", r"favorecido", r"sacado"]),
    ("historico", [r"histor", r"descri", r"observ"]), ("categoria", [r"categ", r"plano de contas"]),
    ("valor", [r"^valor$", r"^valor (original|documento|da conta|do documento|total|bruto)", r"^valor"]),
    ("saldo", [r"saldo", r"em aberto", r"a pagar$", r"a receber$"]), ("pago", [r"valor (pago|recebido|liquid)", r"^pago$", r"^recebido$"]),
    ("situacao", [r"situa", r"status"]), ("numero", [r"n.? ?doc", r"numero", r"documento"]),
]


def mapear_colunas(cab: list) -> dict:
    m, usadas = {}, set()
    for campo, pads in COLUNAS:
        for pad in pads:
            for i, h in enumerate(cab):
                if i in usadas or not re.search(pad, h):
                    continue
                if campo == "valor" and re.search(r"pago|receb|saldo|juros|desc|multa|liquid", h):
                    continue
                m[campo] = i; usadas.add(i); break
            if campo in m:
                break
    return m


def mapear_com_ia(cab: list, amostra: list) -> dict:
    if config.SIMULAR or not config.ANTHROPIC_API_KEY:
        return {}
    texto = ("Planilha de contas a pagar/receber exportada do Olist ERP. Cabeçalho (índice: nome):\n"
             + "\n".join(f"{i}: {h}" for i, h in enumerate(cab)) + "\nExemplos de linhas:\n" + json.dumps(amostra[:3], ensure_ascii=False, default=str)
             + "\nResponda só JSON com o índice de cada campo (ou null): {\"id\",\"vencimento\",\"pagamento\",\"competencia\",\"emissao\",\"nome\","
               "\"historico\",\"categoria\",\"valor\",\"saldo\",\"pago\",\"situacao\",\"numero\"}")
    try:
        resp = chamar("POST", "https://api.anthropic.com/v1/messages", timeout=120,
                      headers={"x-api-key": config.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                      json={"model": config.MODELO_RAPIDO, "max_tokens": 600, "messages": [{"role": "user", "content": texto}]})
        txt = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text")
        return {k: int(v) for k, v in json.loads(re.search(r"\{.*\}", txt, re.S).group(0)).items() if isinstance(v, int)}
    except Exception:
        return {}


def ler_planilha(nome: str, mime: str, b64: str) -> tuple[list, str]:
    """Lê a planilha exportada do Olist (CSV ou Excel) e devolve as contas no formato da AMA."""
    raw = base64.b64decode(b64)
    if "sheet" in mime or "excel" in mime and not nome.lower().endswith(".csv") or nome.lower().endswith((".xlsx", ".xlsm")):
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        linhas = [list(r) for r in wb.active.iter_rows(values_only=True)]
    else:
        txt = ""
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                txt = raw.decode(enc); break
            except UnicodeDecodeError:
                continue
        am = txt[:6000]
        sep = max([";", ",", "\t"], key=am.count)
        linhas = list(csv.reader(io.StringIO(txt), delimiter=sep))
    ini = 0
    for i, r in enumerate(linhas[:20]):
        h = [_norm(c) for c in r]
        if any("venc" in c for c in h) and any("valor" in c for c in h):
            ini = i; break
    cab = [_norm(c) for c in (linhas[ini] if linhas else [])]
    dados = [r for r in linhas[ini + 1:] if any(str(c or "").strip() for c in r)]
    m = mapear_colunas(cab)
    if "vencimento" not in m or "valor" not in m:
        m = {**m, **mapear_com_ia(cab, dados)}
    if "vencimento" not in m or "valor" not in m:
        return [], f"{nome}: não reconheci as colunas de vencimento e valor."
    n = _norm(nome)
    tipo = "pagar" if "pagar" in n else "receber" if "receber" in n else ("pagar" if any("fornecedor" in c for c in cab) else "receber" if any("cliente" in c for c in cab) else "")
    if not tipo:
        return [], f"{nome}: coloque 'pagar' ou 'receber' no nome do arquivo para a AMA saber o tipo."
    g = lambda r, k: r[m[k]] if k in m and m[k] < len(r) else None
    contas = []
    for r in dados:
        venc, valor = _data(g(r, "vencimento")), abs(_num_br(g(r, "valor")))
        if not venc or not valor:
            continue
        sit_txt = _norm(g(r, "situacao"))
        if "saldo" in m:
            saldo = abs(_num_br(g(r, "saldo")))
        elif "pago" in m:
            saldo = max(0.0, valor - abs(_num_br(g(r, "pago"))))
        else:
            saldo = 0.0 if re.search(r"pag|receb|liquid|quit|baixad", sit_txt) and "parcial" not in sit_txt else valor
        if "cancel" in sit_txt:
            sit = "cancelado"
        elif saldo <= 0.005:
            sit = "pago"
        elif saldo < valor - 0.005:
            sit = "parcial"
        else:
            sit = "aberto"
        comp_txt = str(g(r, "competencia") or "")
        mc = re.search(r"(\d{1,2})/(\d{4})", comp_txt)
        dc = _data(g(r, "competencia"))
        competencia = f"{mc.group(2)}-{int(mc.group(1)):02d}" if mc and not dc else (dc.strftime("%Y-%m") if dc else "")
        pag = _data(g(r, "pagamento"))
        ident = str(g(r, "id") or "").strip()
        if not ident:
            ident = hashlib.sha1(f"{g(r, 'nome')}|{venc}|{valor}|{g(r, 'historico')}|{g(r, 'numero')}".encode()).hexdigest()[:12]
        contas.append({"id": f"{tipo}:{ident}", "tipo": tipo, "nome": str(g(r, "nome") or ""), "historico": str(g(r, "historico") or ""),
                       "doc": str(g(r, "numero") or ""), "emissao": iso(_data(g(r, "emissao"))), "vencimento": iso(venc),
                       "pagamento": iso(pag), "valor": round(valor, 2), "saldo": round(saldo, 2), "situacao": sit,
                       "categoria": str(g(r, "categoria") or ""), "competencia": competencia, "origem": "Olist (planilha)"})
    return contas, ""


# ---------------------------------------------------------------- Planilha / Drive (Apps Script)

def planilha(acao: str, **extra) -> dict:
    if not (PLAN_URL and PLAN_CHAVE):
        return {}
    r = requests.post(PLAN_URL, data=json.dumps({"chave": PLAN_CHAVE, "acao": acao, **extra}), timeout=300)
    j = r.json()
    if not j.get("ok"):
        raise RuntimeError(j.get("erro") or "erro na planilha")
    return j


def config_planilha() -> dict:
    try:
        cfg = planilha("cad_ler", importar=False).get("tabelas", {}).get("config", [])
        return {x.get("chave"): x.get("valor") for x in cfg}
    except Exception as e:
        print("Planilha: ", e)
        return {}


EXTRAIR = """Você é a AMA, analista financeira sênior. Leia este documento fiscal/financeiro brasileiro (gov.br, Receita Federal,
e-CAC, Simples Nacional/PGDAS-D, DARF, DAS, DCTFWeb, eSocial, FGTS Digital, SEFAZ, prefeitura, parcelamento, notificação, certidão, boleto).
Extraia TODAS as obrigações de pagamento e prazos. Não invente: se um campo não estiver no documento, use null.
Responda SOMENTE em JSON: {"tipo_documento":"...","orgao":"...","contribuinte":"razão social/CNPJ se houver",
"obrigacoes":[{"descricao":"ex.: DAS Simples Nacional","competencia":"YYYY-MM|null","vencimento":"YYYY-MM-DD|null","valor":number|null,
"multa_juros":number|null,"codigo_receita":"...|null","linha_digitavel":"...|null","situacao":"a pagar|pago|parcelado|em atraso|informativo"}],
"prazos_nao_financeiros":[{"descricao":"ex.: entregar DEFIS","prazo":"YYYY-MM-DD"}],
"alertas":["pendências, débitos, risco de exclusão do Simples, certidão vencendo, etc."],"resumo":"1-2 frases"}"""


def ler_documentos(cache: dict) -> tuple[list, list, str]:
    """Baixa da pasta do Drive só os documentos novos ou alterados e extrai as obrigações com o Claude."""
    avisos = []
    if not (PLAN_URL and PLAN_CHAVE):
        return [], ["Ligação com a planilha/Drive não configurada (segredo PLANILHA_CHAVE): documentos do gov.br não lidos."], ""
    conhecidos = list(cache.keys())
    try:
        r = planilha("fin_docs", conhecidos=conhecidos, dias=200)
    except Exception as e:
        return list(cache.values()), [f"Não consegui ler a pasta do gov.br no Drive: {e}"], ""
    vivos = set()
    for a in r.get("arquivos", []):
        chave = f"{a['id']}|{a['modificado']}"
        vivos.add(chave)
        if chave in cache or not a.get("base64"):
            continue
        mime = a.get("mime", "application/pdf")
        if re.search(r"csv|sheet|excel|text/plain", mime) or a["nome"].lower().endswith((".csv", ".xlsx", ".xls")):
            try:
                contas, erro = ler_planilha(a["nome"], mime, a["base64"])
            except Exception as e:
                contas, erro = [], f"{a['nome']}: não consegui ler ({e})."
            if erro:
                avisos.append(erro)
            cache[chave] = {"arquivo": a["nome"], "link": a.get("link", ""), "tipo_arquivo": "planilha", "contas": contas,
                            "modificado": a["modificado"], "lido_em": iso(HOJE), "resumo": f"{len(contas)} lançamento(s)"}
            print(f"Planilha do Olist: {a['nome']} → {len(contas)} lançamentos")
            continue
        if config.SIMULAR or not config.ANTHROPIC_API_KEY:
            cache[chave] = {"arquivo": a["nome"], "link": a.get("link", ""), "obrigacoes": [], "resumo": "(não lido: simulação ou sem chave do Claude)"}
            continue
        bloco = ({"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": a["base64"]}} if "pdf" in mime else
                 {"type": "image", "source": {"type": "base64", "media_type": mime, "data": a["base64"]}})
        try:
            resp = chamar("POST", "https://api.anthropic.com/v1/messages", timeout=300,
                          headers={"x-api-key": config.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                          json={"model": config.MODELO_CRIATIVO, "max_tokens": 3000, "system": EXTRAIR,
                                "messages": [{"role": "user", "content": [bloco, {"type": "text", "text": f"Arquivo: {a['nome']}. Extraia em JSON."}]}]})
            txt = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text")
            m = re.search(r"\{.*\}", txt, re.S)
            dados = json.loads(m.group(0)) if m else {"obrigacoes": [], "resumo": "Não consegui ler este documento."}
        except Exception as e:
            dados = {"obrigacoes": [], "resumo": f"Erro ao ler: {e}"}
            avisos.append(f"Não consegui ler {a['nome']}.")
        dados.update(arquivo=a["nome"], link=a.get("link", ""), lido_em=iso(HOJE))
        cache[chave] = dados
        print(f"Documento lido: {a['nome']} → {len(dados.get('obrigacoes', []))} obrigação(ões)")
    for k in list(cache):            # arquivo apagado ou trocado no Drive: sai do relatório
        if vivos and k not in vivos:
            cache.pop(k)
    return list(cache.values()), avisos, r.get("pasta", "")


# ---------------------------------------------------------------- Classificação para o DRE / DFC

REGRAS_PAGAR = [
    ("transferencias", r"transfer[eê]ncia entre|entre contas"),
    ("impostos_lucro", r"\birpj\b|\bcsll\b|imposto de renda pj|contribui[cç][aã]o social sobre"),
    ("financiamentos", r"empr[eé]stimo|financiamento|parcelamento|cons[oó]rcio|pronampe"),
    ("retiradas", r"distribui[cç][aã]o de lucro|retirada dos s[oó]cios|lucros distribu"),
    ("investimentos", r"m[aá]quina|equipamento|ve[ií]culo|im[oó]vel|obra|reforma|investimento|imobilizado|computador"),
    ("deducoes", r"\bdas\b|simples nacional|\bicms\b|\bpis\b|cofins|\biss\b|\bipi\b|difal|imposto|tributo|devolu[cç]"),
    ("desp_pessoal", r"sal[aá]rio|pr[oó].?labore|\bfgts\b|\binss\b|folha|benef[ií]cio|f[eé]rias|d[eé]cimo terceiro|13[ºo°] sal|rescis|vale.?(transporte|refei|alimen)|plano de sa[uú]de"),
    ("desp_financeiras", r"juros|tarifa|banc[aá]ri|\biof\b|multa|taxa de cart|maquininha|antecipa[cç]"),
    ("custos", r"compra|mat[eé]ria.?prima|mercadoria|embalag|insumo|r[oó]tulo|beneficiamento|terceiriza|torrefa|produ[cç][aã]o|fornecedor|caf[eé]|cacau|castanha|a[cç]a[ií]|guaran"),
    ("desp_comerciais", r"comiss|marketing|publicid|an[uú]ncio|propaganda|frete|transporte|log[ií]stic|correios|despacho|feira|amostra|viagem|representa|marketplace|tr[aá]fego"),
    ("desp_administrativas", r"aluguel|condom|energia|[aá]gua|internet|telefon|telecom|contab|software|sistema|erp|assinatura|honor|jur[ií]dic|escrit[oó]rio|limpeza|seguro|cart[oó]rio|certificado"),
]
REGRAS_RECEBER = [
    ("transferencias", r"transfer[eê]ncia entre|entre contas"),
    ("financiamentos", r"empr[eé]stimo|financiamento|aporte|capital social|integraliza"),
    ("receitas_financeiras", r"juros|rendimento|aplica[cç]|cdb|poupan"),
    ("outras_receitas", r"venda de (ativo|imobilizado)|reembolso|indeniza|outras receitas"),
]


def classificar(c: dict, mapa: dict) -> str:
    texto = f"{c['categoria']} {'' if c['categoria'] else c['historico']}".lower()
    chave = f"{c['tipo']}|{c['categoria'].strip().lower()}"
    if c["categoria"] and chave in mapa:
        return mapa[chave]
    for linha, rx in (REGRAS_PAGAR if c["tipo"] == "pagar" else REGRAS_RECEBER):
        if re.search(rx, texto):
            return linha
    return "receita_bruta" if c["tipo"] == "receber" else ("?" if c["categoria"] else "desp_administrativas")


def classificar_com_ia(pendentes: list, mapa: dict) -> None:
    """Categorias do Olist que as regras não reconhecem: a AMA classifica uma vez e guarda."""
    if not pendentes or config.SIMULAR or not config.ANTHROPIC_API_KEY:
        for p in pendentes:
            mapa[p] = "desp_administrativas" if p.startswith("pagar") else "receita_bruta"
        return
    texto = ("Classifique cada categoria do plano de contas de uma pequena exportadora brasileira de produtos amazônicos em UMA linha: "
             + ", ".join(LINHAS) + ". Formato 'tipo|categoria'. Responda só JSON {\"tipo|categoria\":\"linha\"}.\n" + json.dumps(pendentes, ensure_ascii=False))
    try:
        resp = chamar("POST", "https://api.anthropic.com/v1/messages", timeout=120,
                      headers={"x-api-key": config.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                      json={"model": config.MODELO_RAPIDO, "max_tokens": 2000, "messages": [{"role": "user", "content": texto}]})
        txt = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text")
        res = json.loads(re.search(r"\{.*\}", txt, re.S).group(0))
    except Exception:
        res = {}
    for p in pendentes:
        mapa[p] = res.get(p) if res.get(p) in LINHAS else ("desp_administrativas" if p.startswith("pagar") else "receita_bruta")


# ---------------------------------------------------------------- DRE, DFC e indicadores

def mes(d: str) -> str:
    return d[:7] if d else ""


def montar(contas: list, docs: list, saldo_atual: float | None, saldo_data: str) -> dict:
    ativas = [c for c in contas if not c["situacao"].startswith("cancel")]
    meses = []
    m = HOJE.replace(day=1)
    for _ in range(12):
        meses.insert(0, m.strftime("%Y-%m"))
        m = (m - timedelta(days=1)).replace(day=1)

    # DRE por competência
    dre = {l: defaultdict(float) for l in LINHAS}
    for c in ativas:
        comp = c["competencia"] or mes(c["emissao"]) or mes(c["vencimento"])
        if comp in meses:
            dre[c["linha"]][comp] += c["valor"]
    linhas_dre = []
    tot = lambda l, k: dre[l][k]
    calc = {}
    for k in meses + ["total"]:
        g = (lambda l: sum(dre[l].values()) if k == "total" else tot(l, k))
        rb = g("receita_bruta"); rl = rb - g("deducoes"); lb = rl - g("custos")
        ebitda = lb - g("desp_comerciais") - g("desp_pessoal") - g("desp_administrativas")
        lair = ebitda - g("desp_financeiras") + g("receitas_financeiras") + g("outras_receitas")
        ll = lair - g("impostos_lucro")
        calc[k] = {"receita_bruta": rb, "deducoes": -g("deducoes"), "receita_liquida": rl, "custos": -g("custos"), "lucro_bruto": lb,
                   "desp_comerciais": -g("desp_comerciais"), "desp_pessoal": -g("desp_pessoal"), "desp_administrativas": -g("desp_administrativas"),
                   "resultado_operacional": ebitda, "desp_financeiras": -g("desp_financeiras"), "receitas_financeiras": g("receitas_financeiras"),
                   "outras_receitas": g("outras_receitas"), "lair": lair, "impostos_lucro": -g("impostos_lucro"), "lucro_liquido": ll}
    ordem = [("receita_bruta", "Receita bruta de vendas", 1), ("deducoes", LINHAS["deducoes"], 0), ("receita_liquida", "= Receita líquida", 1),
             ("custos", LINHAS["custos"], 0), ("lucro_bruto", "= Lucro bruto", 1), ("desp_comerciais", LINHAS["desp_comerciais"], 0),
             ("desp_pessoal", LINHAS["desp_pessoal"], 0), ("desp_administrativas", LINHAS["desp_administrativas"], 0),
             ("resultado_operacional", "= Resultado operacional (EBITDA aprox.)", 1), ("desp_financeiras", LINHAS["desp_financeiras"], 0),
             ("receitas_financeiras", LINHAS["receitas_financeiras"], 0), ("outras_receitas", LINHAS["outras_receitas"], 0),
             ("lair", "= Resultado antes do IR/CSLL", 1), ("impostos_lucro", LINHAS["impostos_lucro"], 0), ("lucro_liquido", "= Lucro líquido", 1)]
    for chave, nome, destaque in ordem:
        linhas_dre.append({"chave": chave, "nome": nome, "destaque": destaque, "valores": {k: round(calc[k][chave], 2) + 0.0 for k in meses + ["total"]}})

    # DFC realizado (pagas/parciais, mês do vencimento como data do caixa) e projetado (em aberto)
    grupo = lambda l: "investimento" if l == "investimentos" else ("financiamento" if l in ("financiamentos", "retiradas") else ("" if l == "transferencias" else "operacional"))
    real = {k: defaultdict(float) for k in meses}
    for c in ativas:
        pago = c["valor"] - c["saldo"] if c["situacao"] in ("pago", "parcial") else 0
        k = mes(c.get("pagamento") or c["vencimento"])
        g = grupo(c["linha"])
        if pago and k in real and g:
            sinal = 1 if c["tipo"] == "receber" else -1
            real[k][f"{g}_{'entradas' if sinal > 0 else 'saidas'}"] += pago
    # obrigações do gov.br em aberto que não estão no Olist
    oblig = []
    for d in docs:
        for o in d.get("obrigacoes", []) or []:
            if o.get("situacao") in ("pago", "informativo") or not o.get("vencimento") or not o.get("valor"):
                continue
            v = num(o["valor"]) + num(o.get("multa_juros"))
            duplicada = any(c["tipo"] == "pagar" and c["saldo"] > 0 and abs(c["saldo"] - v) <= max(1, 0.01 * v) and c["vencimento"] == o["vencimento"] for c in ativas)
            oblig.append({"id": f"gov:{d.get('arquivo')}:{o.get('descricao')}:{o['vencimento']}", "tipo": "pagar", "nome": d.get("orgao") or "gov.br",
                          "historico": o.get("descricao") or d.get("tipo_documento", ""), "vencimento": o["vencimento"], "valor": v, "saldo": v,
                          "situacao": "aberto", "categoria": o.get("descricao") or "Imposto", "linha": "deducoes", "origem": "gov.br",
                          "link": d.get("link", ""), "linha_digitavel": o.get("linha_digitavel") or "", "duplicada_no_olist": duplicada})
    abertos = [c for c in ativas if c["saldo"] > 0 and c["situacao"] in ("aberto", "parcial") and grupo(c["linha"])] + [o for o in oblig if not o["duplicada_no_olist"]]
    vencidos_p = [c for c in abertos if c["tipo"] == "pagar" and c["vencimento"] and c["vencimento"] < iso(HOJE)]
    vencidos_r = [c for c in abertos if c["tipo"] == "receber" and c["vencimento"] and c["vencimento"] < iso(HOJE)]

    semanas = []
    saldo = saldo_atual
    ini = HOJE - timedelta(days=HOJE.weekday())
    for s in range(13):
        a, b = ini + timedelta(weeks=s), ini + timedelta(weeks=s, days=6)
        dentro = [c for c in abertos if c["vencimento"] and (a.isoformat() <= c["vencimento"] <= b.isoformat() or (s == 0 and c["vencimento"] < a.isoformat()))]
        ent = sum(c["saldo"] for c in dentro if c["tipo"] == "receber")
        sai = sum(c["saldo"] for c in dentro if c["tipo"] == "pagar")
        if saldo is not None:
            saldo = saldo + ent - sai
        semanas.append({"inicio": a.isoformat(), "fim": b.isoformat(), "entradas": round(ent, 2), "saidas": round(sai, 2),
                        "saldo_final": None if saldo is None else round(saldo, 2)})
    proj_mes = defaultdict(lambda: defaultdict(float))
    for c in abertos:
        k = max(mes(c["vencimento"]), HOJE.strftime("%Y-%m"))
        proj_mes[k][f"{grupo(c['linha'])}_{'entradas' if c['tipo'] == 'receber' else 'saidas'}"] += c["saldo"]
    meses_proj = sorted(proj_mes)[:5]
    dfc = {"realizado": {k: {x: round(y, 2) for x, y in real[k].items()} for k in meses},
           "projetado": {k: {x: round(y, 2) for x, y in proj_mes[k].items()} for k in meses_proj},
           "semanas": semanas, "saldo_atual": saldo_atual, "saldo_data": saldo_data}

    # agenda de pagamentos (próximos 60 dias + vencidos)
    lim = (HOJE + timedelta(days=60)).isoformat()
    agenda = sorted([{k: c.get(k) for k in ("id", "tipo", "nome", "historico", "vencimento", "saldo", "categoria", "origem", "link", "linha_digitavel")}
                     for c in abertos if c["vencimento"] and c["vencimento"] <= lim], key=lambda c: c["vencimento"])

    # indicadores
    t = calc["total"]
    rb = t["receita_bruta"] or 0
    var = -(t["deducoes"] + t["custos"] + t["desp_comerciais"])
    fixas = -(t["desp_pessoal"] + t["desp_administrativas"] + t["desp_financeiras"])
    mc = (rb - var) / rb if rb else None
    clientes = defaultdict(float)
    for c in ativas:
        if c["tipo"] == "receber" and c["linha"] == "receita_bruta" and (c["competencia"] or mes(c["emissao"])) in meses:
            clientes[c["nome"]] += c["valor"]
    top = sorted(clientes.items(), key=lambda x: -x[1])[:5]
    ind = {"receita_12m": round(rb, 2), "lucro_liquido_12m": round(t["lucro_liquido"], 2),
           "margem_bruta": round(t["lucro_bruto"] / rb, 4) if rb else None, "margem_liquida": round(t["lucro_liquido"] / rb, 4) if rb else None,
           "margem_contribuicao": round(mc, 4) if mc is not None else None,
           "ponto_equilibrio_mensal": round(fixas / 12 / mc, 2) if mc and mc > 0 else None,
           "a_pagar_7d": round(sum(c["saldo"] for c in abertos if c["tipo"] == "pagar" and iso(HOJE) <= c["vencimento"] <= iso(HOJE + timedelta(days=7))), 2),
           "a_receber_30d": round(sum(c["saldo"] for c in abertos if c["tipo"] == "receber" and iso(HOJE) <= c["vencimento"] <= iso(HOJE + timedelta(days=30))), 2),
           "vencidos_pagar": round(sum(c["saldo"] for c in vencidos_p), 2), "qtd_vencidos_pagar": len(vencidos_p),
           "vencidos_receber": round(sum(c["saldo"] for c in vencidos_r), 2), "qtd_vencidos_receber": len(vencidos_r),
           "menor_saldo_13s": min((s["saldo_final"] for s in semanas if s["saldo_final"] is not None), default=None),
           "concentracao_top3": round(sum(v for _, v in top[:3]) / rb, 4) if rb else None,
           "top_clientes": [{"nome": n, "valor": round(v, 2)} for n, v in top]}
    nao_class = sorted({c["categoria"] or "(sem categoria)" for c in ativas if c.get("classificacao_auto")})
    return {"meses": meses, "dre": linhas_dre, "dfc": dfc, "agenda": agenda, "indicadores": ind, "obrigacoes_govbr": oblig,
            "categorias_sem_regra": nao_class}


# ---------------------------------------------------------------- Persona sênior

PERSONA = """Você é a AMA, analista financeira SÊNIOR (perfil CFO / controller com 20 anos em PMEs exportadoras do agronegócio) da Raizêra
Agroflorestal, exportadora de café, cacau, castanha-do-pará, açaí, guaraná e óleos da Amazônia (Porto Velho/RO).
Seu papel não é só fechar números: é entregar uma LEITURA ESTRATÉGICA para a dona da empresa, que não é da área financeira.
Regras:
- Use SOMENTE os números recebidos. Não invente valores, datas, alíquotas nem regras fiscais. Se faltar dado, diga qual e como obter.
- Linguagem simples, direta, em português do Brasil, sem jargão sem explicação.
- Priorize caixa e obrigações fiscais (atraso gera multa, juros e pode tirar a empresa do Simples Nacional ou impedir certidão negativa).
- Aponte riscos: caixa negativo projetado, vencidos, inadimplência de clientes, concentração em poucos clientes, margem baixa,
  despesas crescendo mais que receita, câmbio (receita em dólar) e sazonalidade de safra.
- Considere que a data de pagamento real não vem do ERP: o DFC usa o vencimento como data do caixa. Diga isso se mudar a conclusão.
- Cada alerta precisa de uma ação concreta. O plano de ação tem até 8 itens, com prazo (data), impacto esperado e prioridade.
- Quando houver dúvida contábil/fiscal, recomende confirmar com o contador e escreva a pergunta exata.
Responda SOMENTE em JSON:
{"manchete":"uma frase sobre a situação","saude":"verde|amarelo|vermelho","leitura":["3 a 6 parágrafos curtos de leitura estratégica"],
"alertas":[{"nivel":"critico|atencao|info","titulo":"...","detalhe":"...","acao":"..."}],
"plano":[{"acao":"...","prazo":"YYYY-MM-DD","impacto":"...","prioridade":1,"responsavel":"Você|Contador|AMA|Comercial"}],
"perguntas_ao_contador":["..."],"dados_que_faltam":["..."]}"""


def analisar(rel: dict, avisos: list) -> dict:
    if config.SIMULAR or not config.ANTHROPIC_API_KEY:
        return {"manchete": "Análise de demonstração (sem leitura da IA).", "saude": "amarelo",
                "leitura": ["Este é um relatório de teste com dados simulados."], "alertas": [], "plano": [],
                "perguntas_ao_contador": [], "dados_que_faltam": avisos}
    resumo = {"hoje": iso(HOJE), "indicadores": rel["indicadores"],
              "dre_ultimos_meses": [{"linha": l["nome"], **{k: l["valores"][k] for k in rel["meses"][-6:] + ["total"]}} for l in rel["dre"]],
              "dfc_realizado_ultimos_6m": {k: rel["dfc"]["realizado"][k] for k in rel["meses"][-6:]}, "dfc_projetado": rel["dfc"]["projetado"],
              "caixa_13_semanas": rel["dfc"]["semanas"], "saldo_atual_informado": rel["dfc"]["saldo_atual"],
              "agenda_proximos_60_dias": rel["agenda"][:60], "obrigacoes_govbr": rel["obrigacoes_govbr"][:40],
              "documentos_govbr": [{"arquivo": d.get("arquivo"), "tipo": d.get("tipo_documento"), "orgao": d.get("orgao"), "alertas": d.get("alertas"),
                                    "prazos": d.get("prazos_nao_financeiros"), "resumo": d.get("resumo")} for d in rel.get("documentos", [])][:30],
              "categorias_sem_regra": rel["categorias_sem_regra"], "avisos_do_sistema": avisos}
    resp = chamar("POST", "https://api.anthropic.com/v1/messages", timeout=400,
                  headers={"x-api-key": config.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                  json={"model": config.MODELO_CRIATIVO, "max_tokens": 6000, "system": PERSONA,
                        "messages": [{"role": "user", "content": "Dados financeiros de hoje:\n" + json.dumps(resumo, ensure_ascii=False)}]})
    txt = "".join(b.get("text", "") for b in resp.get("content", []) if b.get("type") == "text")
    m = re.search(r"\{.*\}", txt, re.S)
    try:
        return json.loads(m.group(0))
    except Exception:
        return {"manchete": "Não consegui estruturar a análise hoje.", "saude": "amarelo", "leitura": [txt[:3000]], "alertas": [], "plano": []}


# ---------------------------------------------------------------- E-mail de alerta

def avisar_por_email(rel: dict) -> None:
    destino = (os.getenv("FIN_EMAIL") or config.EMAIL_REMETENTE).strip()
    an, ind = rel["analise"], rel["indicadores"]
    criticos = [a for a in an.get("alertas", []) if a.get("nivel") == "critico"]
    urgentes = [c for c in rel["agenda"] if c["tipo"] == "pagar" and c["vencimento"] <= iso(HOJE + timedelta(days=3))]
    if not (criticos or urgentes) or not destino:
        print("E-mail: nada urgente hoje.")
        return
    R = lambda v: "R$ " + f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    linhas = [f"AMA – resumo financeiro de {HOJE.strftime('%d/%m/%Y')}", "", an.get("manchete", ""), ""]
    if urgentes:
        linhas.append("PAGAR ATÉ " + (HOJE + timedelta(days=3)).strftime("%d/%m") + ":")
        linhas += [f"- {datetime.fromisoformat(c['vencimento']).strftime('%d/%m')} · {c['historico'] or c['categoria']} ({c['nome']}) · {R(c['saldo'])}"
                   + (" · VENCIDO" if c["vencimento"] < iso(HOJE) else "") for c in urgentes[:20]]
        linhas.append("")
    for a in criticos[:6]:
        linhas += [f"⚠ {a.get('titulo')}", f"  {a.get('detalhe')}", f"  Ação: {a.get('acao')}", ""]
    if ind.get("menor_saldo_13s") is not None:
        linhas.append(f"Menor saldo de caixa projetado nas próximas 13 semanas: {R(ind['menor_saldo_13s'])}")
    linhas += ["", "Relatório completo: painel → aba Contabilidade (com a senha).", "A AMA não faz pagamentos: pague pelo banco ou app."]
    msg = EmailMessage()
    msg["From"] = formataddr(("AMA · Financeiro Raizêra", config.EMAIL_REMETENTE))
    msg["To"] = destino
    msg["Subject"] = f"[AMA] {len(urgentes)} pagamento(s) em até 3 dias" + (f" · {len(criticos)} alerta(s) crítico(s)" if criticos else "")
    msg["Message-ID"] = make_msgid(domain=(config.EMAIL_REMETENTE.split("@")[-1] or "raizera"))
    msg.set_content("\n".join(linhas))
    from . import emailer
    emailer.enviar(msg)
    print("E-mail de alerta enviado para", destino)


# ---------------------------------------------------------------- Publicação

def ler_anterior() -> dict:
    if not (REPO and estado.SENHA):
        return {}
    try:
        r = requests.get(f"https://raw.githubusercontent.com/{REPO}/{BRANCH}/financeiro.enc?t={int(time.time())}", timeout=30)
        return estado.decifrar(r.text) if r.ok else {}
    except Exception as e:
        print("Relatório anterior não lido:", e)
        return {}


def publicar(rel: dict, status: dict) -> None:
    arquivos = {"financeiro-status.json": json.dumps(status, ensure_ascii=False, indent=1)}
    if estado.SENHA:
        arquivos["financeiro.enc"] = estado.cifrar(rel)
    if config.SIMULAR or not os.getenv("GITHUB_TOKEN"):
        for n, t in arquivos.items():
            Path("fin-local-" + n).write_text(t, encoding="utf-8")
        Path("fin-local-relatorio.json").write_text(json.dumps(rel, ensure_ascii=False, indent=1), encoding="utf-8")
        print("[local] relatório salvo em fin-local-*")
        return
    url = f"https://x-access-token:{os.environ['GITHUB_TOKEN']}@github.com/{REPO}"
    with tempfile.TemporaryDirectory() as tmp:
        for n, t in arquivos.items():
            Path(tmp, n).write_text(t, encoding="utf-8")
        git = lambda *a: subprocess.run(["git", "-C", tmp, *a], check=True)
        git("init", "-q"); git("checkout", "-q", "-b", BRANCH); git("add", "-A")
        git("-c", "user.name=AMA Financeiro", "-c", "user.email=robo@users.noreply.github.com", "commit", "-q", "-m", f"AMA {iso(HOJE)}")
        git("push", "-q", "-f", url, f"HEAD:{BRANCH}")


def demonstracao() -> list:
    """Dados fictícios só para testar o painel (modo Simular)."""
    import random
    random.seed(7)
    out, i = [], 0
    for k in range(-11, 3):
        base = (HOJE.replace(day=15) + timedelta(days=30 * k))
        st = lambda d: "pago" if d < HOJE else "aberto"
        for nome, cat, v, tipo in [("Kaffee Import GmbH", "Venda de mercadorias", 42000, "receber"), ("Distribuidora Norte", "Venda de mercadorias", 18000, "receber"),
                                   ("Cooperativa Café RO", "Compra de matéria-prima", 26000, "pagar"), ("Receita Federal", "DAS Simples Nacional", 4100, "pagar"),
                                   ("Embalagens SP", "Embalagens", 3200, "pagar"), ("Transportadora X", "Fretes", 2500, "pagar"),
                                   ("Escritório Contábil", "Honorários contábeis", 900, "pagar"), ("Folha", "Salários", 7800, "pagar"), ("Banco", "Tarifas bancárias", 180, "pagar")]:
            i += 1
            d = base + timedelta(days=random.randint(-10, 10))
            val = round(v * random.uniform(0.8, 1.25), 2)
            s = st(d)
            out.append({"id": f"{tipo}:{i}", "tipo": tipo, "nome": nome, "historico": cat, "doc": "", "emissao": iso(d - timedelta(days=20)),
                        "vencimento": iso(d), "valor": val, "saldo": 0 if s == "pago" else val, "situacao": s, "categoria": cat,
                        "competencia": (d - timedelta(days=20)).strftime("%Y-%m"), "origem": "Olist (demonstração)"})
    return out


def main() -> None:
    print(f"AMA – análise financeira de {HOJE}")
    anterior = ler_anterior()
    cache_det = anterior.get("_cache_detalhes", {})
    cache_docs = anterior.get("_cache_docs", {})
    mapa = anterior.get("_mapa_categorias", {})
    avisos, erros = [], []
    if config.SIMULAR and not OLIST:
        contas = demonstracao(); avisos.append("DADOS DE DEMONSTRAÇÃO: conecte o token do Olist para ver os seus números.")
    else:
        try:
            contas, av = contas_olist(cache_det); avisos += av
        except Exception as e:
            contas = []; erros.append(f"Olist: {e}")
    try:
        docs, av, pasta = ler_documentos(cache_docs); avisos += av
    except Exception as e:
        docs, pasta = [], ""; erros.append(f"Documentos gov.br: {e}")
    planilhas = sorted([d for d in docs if d.get("tipo_arquivo") == "planilha"], key=lambda d: d.get("modificado", ""))
    docs = [d for d in docs if d.get("tipo_arquivo") != "planilha"]
    if planilhas:
        porid = {c["id"]: c for c in contas}
        for d in planilhas:
            for c in d.get("contas", []):
                porid[c["id"]] = dict(c)
        contas = list(porid.values())
        avisos[:] = [a for a in avisos if "Sem token do Olist" not in a]
    elif not OLIST and not (config.SIMULAR and not OLIST):
        avisos.append("Nenhuma planilha do Olist na pasta: exporte Contas a pagar e Contas a receber (CSV) e coloque na pasta do Drive.")
    cfg = config_planilha()
    saldo = cfg.get("fin_saldo")
    saldo = num(saldo) if saldo not in (None, "") else None
    if saldo is None:
        avisos.append("Saldo atual em banco/caixa não informado: o DFC mostra entradas e saídas, mas não o saldo projetado.")

    pend = set()
    for c in contas:
        c["linha"] = classificar(c, mapa)
        if c["linha"] == "?":
            pend.add(f"{c['tipo']}|{c['categoria'].strip().lower()}")
    classificar_com_ia(sorted(pend), mapa)
    for c in contas:
        if c["linha"] == "?":
            c["linha"] = mapa.get(f"{c['tipo']}|{c['categoria'].strip().lower()}", "desp_administrativas"); c["classificacao_auto"] = True

    rel = montar(contas, docs, saldo, cfg.get("fin_saldo_data", ""))
    rel["documentos"] = [{k: d.get(k) for k in ("arquivo", "link", "tipo_documento", "orgao", "obrigacoes", "prazos_nao_financeiros", "alertas", "resumo", "lido_em")} for d in docs]
    rel["mapa_categorias"] = {k: v for k, v in mapa.items()}
    rel["avisos"], rel["erros"] = avisos, erros
    try:
        rel["analise"] = analisar(rel, avisos + erros)
    except Exception as e:
        rel["analise"] = {"manchete": "A leitura estratégica falhou hoje; os números estão atualizados.", "saude": "amarelo", "leitura": [str(e)], "alertas": [], "plano": []}
    rel.update(atualizado_em=datetime.now(timezone.utc).isoformat(timespec="seconds"), pasta_govbr=pasta, demonstracao=bool(config.SIMULAR and not OLIST),
               _cache_detalhes=cache_det, _cache_docs=cache_docs, _mapa_categorias=mapa)
    rel["planilhas_olist"] = [{"arquivo": d.get("arquivo"), "link": d.get("link"), "lancamentos": len(d.get("contas", [])), "lido_em": d.get("lido_em")} for d in planilhas]
    status = {"atualizado_em": rel["atualizado_em"], "olist": bool(OLIST) or bool(planilhas), "planilhas_olist": len(planilhas), "docs_govbr": len(docs), "contas": len(contas),
              "saude": rel["analise"].get("saude"), "erros": len(erros), "demonstracao": rel["demonstracao"]}
    publicar(rel, status)
    try:
        avisar_por_email(rel)
    except Exception as e:
        print("E-mail não enviado:", e)
    print(json.dumps({"indicadores": rel["indicadores"], "avisos": avisos, "erros": erros}, ensure_ascii=False, indent=1)[:3000])
    if erros and not contas:
        raise SystemExit("AMA: não consegui ler os dados financeiros. " + " | ".join(erros))


if __name__ == "__main__":
    main()
