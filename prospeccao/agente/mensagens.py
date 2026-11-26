"""Escreve os e-mails de prospecção com o Claude (em lote, para sair barato), com modelos de reserva.

Cada contato recebe o e-mail no idioma do seu país (idioma_do_contato): português para o Brasil, o idioma local nos
países com tradução em idiomas.py e inglês comercial no resto do mundo. Se o Claude falhar, o modelo de reserva
só existe em português e inglês: os demais idiomas caem para o inglês (e o rodapé acompanha o idioma realmente usado).
"""
import json
import re

from . import claude, config, idiomas, paises
from .segmentos import PADRAO, campo, idioma_do_contato

SISTEMA = f"""You write B2B sales e-mails for {config.NOME} ({config.SEGMENTO}).
Each item has the fields "idioma" (language code) and "idioma_nome". Write that item's e-mail ONLY in that language, the way a native
business writer would: natural phrasing, formal address and the local business courtesy (for example "Sie", "usted", "vous", "Lei", keigo in
Japanese). Keep product names as they are (açaí, guaraná) and add a short local-language explanation only if the product is little known there.

Goal: start a commercial conversation that leads to SELLING our products to the buyer. Tone: commercial, confident, respectful,
value-focused. Not pushy, not spammy.

Rules:
- Up to 120 words in the body (counted in the target language). Short paragraphs. Plain text: no bold, no emojis, no exclamation marks.
- Name the products from the item field "produtos" and say what we offer the buyer: product specification sheets, sample information and a
  tailored quotation (use the item field "proposta"). Use commercial language (supply, origin, consistent quality, traceability,
  availability, shipments), but ONLY facts that appear in the brand guide.
- Include ONE or TWO concrete product facts taken from the item field "destaques" (they come from our official brochure) so the
  e-mail sounds specific. Never claim organic, certified, prices, minimum orders or delivery times.
- Personalize with the company name, country and business type. Never invent facts about the company.
- Never invent certifications, volumes, prices, discounts, delivery times, clients, awards or partnerships.
- Main benefit to highlight: the item field "beneficio".
- Never mention: {config.EMPRESA.get("assuntos_proibidos", "contract, penalties or exclusivity")}. {config.EMPRESA.get("regra_promessa", "")}
- End with ONE simple yes/no question (for example: "May I send you ...?").
- No links in the first e-mail. Avoid spam words ("free!!!", "promotion", "unbeatable", "act now"), ALL CAPS and urgency tricks.
- Subject: a short, plain subject in the item's language (max 70 characters, no ALL CAPS, no exclamation marks, no emojis) that mentions
  Brazilian supply of the products. For follow-ups, the subject is set automatically: return any short subject.
- Do not write a signature or footer: they are added automatically.

Brand guide (facts you may use):
{config.MARCA[:7000]}

Answer ONLY with JSON."""

TIPOS = {
    "inicial": "first contact",
    "lembrete1": "1st follow-up, 3 days later, no reply: very short (up to 50 words), resuming the question",
    "lembrete2": "last follow-up, 7 days later: up to 40 words, polite, saying you will not insist further",
}

MODELOS = {
    "pt": {
        "inicial": ("{assunto}",
                    "Olá, tudo bem?\n\nSou da {nome}. Fornecemos {produtos}, direto do Brasil, para {tipo} como a {empresa}.\n\n"
                    "{angulo} Nosso portfólio: {destaques}.\n\nFaz sentido eu te mandar {proposta}?"),
        "lembrete1": ("re: {assunto}",
                      "Olá! Passando para saber se viu minha mensagem. Posso te mandar {proposta} "
                      "para a {empresa}, sem compromisso?"),
        "lembrete2": ("re: {assunto}",
                      "Olá! Não quero lotar sua caixa, então esta é minha última mensagem. Se em algum momento "
                      "fizer sentido, é só responder este e-mail. Obrigado!"),
    },
    "en": {
        "inicial": ("{assunto}",
                    "Hello,\n\nI am writing from {nome}. We supply {produtos}, direct from Brazil, to {tipo} such as {empresa}.\n\n"
                    "{angulo} Our range: {destaques}.\n\nMay I send you {proposta}?"),
        "lembrete1": ("re: {assunto}",
                      "Hello! I am following up on my previous message. May I send {proposta} "
                      "to {empresa}, with no commitment?"),
        "lembrete2": ("re: {assunto}",
                      "Hello! I do not want to crowd your inbox, so this is my last message. If it ever makes sense "
                      "to talk about Brazilian supply, simply reply to this e-mail. Thank you!"),
    },
}


def _dados(c: dict) -> dict:
    """Campos do contato já no idioma certo (o texto do empresa.json cai para inglês quando falta tradução)."""
    idioma = idioma_do_contato(c)
    chave = c.get("segmento") or PADRAO
    emp = config.EMPRESA
    cod = paises.codigo_do_contato(c)
    return {"idioma": idioma, "idioma_nome": idiomas.nome(idioma),
            "empresa": c.get("empresa") or ("sua empresa" if idioma.startswith("pt") else "your company"),
            "pais": paises.nome(cod), "tipo": campo(chave, "nome", idioma).lower() or "empresas",
            "angulo": campo(chave, "angulo", idioma), "destaques": campo(chave, "destaques", idioma),
            "produtos": campo(chave, "produtos", idioma) or config.por_idioma(emp.get("produtos", ""), idioma),
            "beneficio": config.por_idioma(emp.get("beneficio_central", ""), idioma),
            "proposta": config.por_idioma(emp.get("proposta", ""), idioma) or "uma proposta"}


def _modelo(c: dict, tipo: str) -> dict:
    """Modelo de reserva: português para o Brasil e Portugal; inglês para todo o resto."""
    d = _dados(c)
    usado = d["idioma"] if d["idioma"] in ("pt", "pt-PT") else "en"
    d = _dados({**c, "idioma": usado})
    a, b = MODELOS["pt" if usado.startswith("pt") else "en"][tipo]
    fmt = {**d, "nome": config.NOME, "assunto": config.assunto_inicial(usado)}
    return {"assunto": a.format(**fmt), "corpo": b.format(**fmt), "idioma_usado": usado}


def _limpar_assunto(s) -> str | None:
    """Aceita o assunto escrito pelo Claude só se for curto e sem cara de spam."""
    s = re.sub(r"\s+", " ", str(s or "")).strip().strip('"')
    if not s or len(s) > 90 or "!" in s:
        return None
    letras = [ch for ch in s if ch.isalpha()]
    if len(letras) > 8 and sum(ch.isupper() for ch in letras) / len(letras) > 0.6:
        return None
    return s


def escrever(lote: list[tuple[dict, str]]) -> list[dict]:
    """lote = [(contato, tipo)]; devolve [{assunto, corpo, idioma_usado}] na mesma ordem."""
    if not lote:
        return []
    itens = []
    for i, (c, t) in enumerate(lote):
        d = _dados(c)
        itens.append({"n": i, "idioma": d["idioma"], "idioma_nome": d["idioma_nome"], "empresa": d["empresa"], "pais": d["pais"],
                      "tipo_de_negocio": d["tipo"], "angulo": d["angulo"], "destaques": d["destaques"], "produtos": d["produtos"],
                      "beneficio": d["beneficio"], "proposta": d["proposta"], "tipo_de_email": TIPOS[t],
                      "assunto_anterior": (c.get("enviados") or [{}])[0].get("assunto", "")})
    pedido = ("Write one e-mail for each item, in the language of its field 'idioma'. For follow-ups, use 're: ' + assunto_anterior as the subject.\n"
              + json.dumps(itens, ensure_ascii=False, indent=1)
              + '\n\nReturn {"emails": [{"n": 0, "assunto": "...", "corpo": "..."}, ...]}')
    try:
        r = claude.perguntar_json(SISTEMA, pedido, modelo=config.MODELO_RAPIDO, max_tokens=8000,
                                  simulado={"emails": [dict(n=i, **_modelo(c, t)) for i, (c, t) in enumerate(lote)]})
        por_n = {e["n"]: e for e in r.get("emails", []) if e.get("assunto") and e.get("corpo")}
    except Exception as e:
        print(f"Aviso: Claude falhou ao escrever ({e}); usando modelos prontos.")
        por_n = {}
    emails = []
    for i, (c, t) in enumerate(lote):
        e = dict(por_n.get(i) or _modelo(c, t))
        e.setdefault("idioma_usado", idioma_do_contato(c))      # texto do Claude: está no idioma do contato
        e["assunto"] = assunto(c, t, sugerido=e["assunto"] if i in por_n else None, idioma=e["idioma_usado"])
        emails.append(e)
    return emails


def assunto(contato: dict, tipo: str, sugerido: str | None = None, idioma: str | None = None) -> str:
    """1º e-mail: assunto fixo do empresa.json no idioma usado; sem assunto fixo, o do Claude (se aceitável) ou o inglês.
    Lembretes respondem no mesmo assunto (ficam na mesma conversa)."""
    idioma = idioma or idioma_do_contato(contato)
    if tipo == "inicial":
        return config.assunto_inicial(idioma, estrito=True) or _limpar_assunto(sugerido) or config.assunto_inicial("en")
    anterior = (contato.get("enviados") or [{}])[0].get("assunto") or config.assunto_inicial(idioma)
    return anterior if anterior.lower().startswith("re:") else f"Re: {anterior}"
