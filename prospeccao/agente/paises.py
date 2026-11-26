"""Países do mundo: nome, idioma do e-mail, regime legal padrão, fuso e janela de envio.

Cobre os 249 países/territórios da lista ISO 3166 (dados_paises.json, gerado por scripts/gerar_dados_paises.py).

ATENÇÃO: os regimes legais abaixo são PADRÕES CONSERVADORES de partida, não parecer jurídico. A lei muda e tem
exceções. Ajuste no empresa.json (paises_bloqueados, paises_restritos, paises_liberados, idiomas_por_pais)
ou nas variáveis do GitHub (PAISES_BLOQUEADOS, PAISES_RESTRITOS, PAISES_LIBERADOS) depois de consultar um advogado.
"""
import json
import os
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import config, idiomas

_DADOS = json.loads((Path(__file__).with_name("dados_paises.json")).read_text(encoding="utf-8"))
NOMES: dict[str, str] = _DADOS["iso"]                       # {"BR": "Brazil", ...}
_ZONAS: dict[str, list[str]] = _DADOS["zonas"]

# Países com vários fusos: usa o do principal centro de negócios.
_FUSO_PRINCIPAL = {
    "US": "America/New_York", "CA": "America/Toronto", "BR": "America/Sao_Paulo", "AU": "Australia/Sydney",
    "RU": "Europe/Moscow", "MX": "America/Mexico_City", "CN": "Asia/Shanghai", "ID": "Asia/Jakarta",
    "AR": "America/Argentina/Buenos_Aires", "CL": "America/Santiago", "ES": "Europe/Madrid", "PT": "Europe/Lisbon",
    "KZ": "Asia/Almaty", "CD": "Africa/Kinshasa", "EC": "America/Guayaquil", "NZ": "Pacific/Auckland",
    "UA": "Europe/Kyiv", "MY": "Asia/Kuala_Lumpur", "MN": "Asia/Ulaanbaatar", "GL": "America/Nuuk",
}


def _sem_acento(t: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", t.lower().strip()) if unicodedata.category(c) != "Mn")


# Apelidos e nomes em português/espanhol/alemão/francês (a lista ISO está em inglês e tem nomes como "Korea (South)")
_APELIDOS = {
    "brasil": "BR", "alemanha": "DE", "deutschland": "DE", "allemagne": "DE", "alemania": "DE", "franca": "FR", "frankreich": "FR",
    "italia": "IT", "italien": "IT", "italie": "IT", "espanha": "ES", "espana": "ES", "spanien": "ES", "espagne": "ES",
    "holanda": "NL", "paises baixos": "NL", "netherlands": "NL", "the netherlands": "NL", "nederland": "NL", "pays-bas": "NL",
    "belgica": "BE", "belgique": "BE", "belgien": "BE", "suica": "CH", "schweiz": "CH", "suisse": "CH", "austria": "AT", "osterreich": "AT",
    "reino unido": "GB", "uk": "GB", "united kingdom": "GB", "great britain": "GB", "britain": "GB", "england": "GB", "inglaterra": "GB",
    "estados unidos": "US", "eua": "US", "usa": "US", "united states": "US", "united states of america": "US", "etats-unis": "US",
    "japao": "JP", "japon": "JP", "korea": "KR", "south korea": "KR", "coreia do sul": "KR", "republic of korea": "KR",
    "coreia do norte": "KP", "north korea": "KP", "emirados arabes unidos": "AE", "emirados arabes": "AE", "uae": "AE",
    "united arab emirates": "AE", "arabia saudita": "SA", "saudi arabia": "SA", "nova zelandia": "NZ", "suecia": "SE",
    "noruega": "NO", "dinamarca": "DK", "finlandia": "FI", "polonia": "PL", "turquia": "TR", "turkiye": "TR", "russia": "RU",
    "russian federation": "RU", "grecia": "GR", "irlanda": "IE", "republica tcheca": "CZ", "czechia": "CZ", "tchequia": "CZ",
    "hungria": "HU", "romenia": "RO", "ucrania": "UA", "africa do sul": "ZA", "egito": "EG", "marrocos": "MA", "argelia": "DZ",
    "tunisia": "TN", "quenia": "KE", "mocambique": "MZ", "cabo verde": "CV", "singapura": "SG", "tailandia": "TH",
    "vietna": "VN", "vietnam": "VN", "indonesia": "ID", "malasia": "MY", "filipinas": "PH", "taiwan": "TW", "hong kong": "HK",
    "catar": "QA", "israel": "IL", "jordania": "JO", "libano": "LB", "paquistao": "PK", "cazaquistao": "KZ", "ira": "IR",
    "siria": "SY", "luxemburgo": "LU", "islandia": "IS", "croacia": "HR", "eslovenia": "SI", "eslovaquia": "SK",
    "servia": "RS", "lituania": "LT", "letonia": "LV", "chipre": "CY", "uruguai": "UY", "paraguai": "PY", "equador": "EC",
    "republica dominicana": "DO", "mexique": "MX", "colombie": "CO", "perou": "PE", "bresil": "BR", "kosovo": "XK",
    "costa do marfim": "CI", "ivory coast": "CI", "cote d'ivoire": "CI", "congo (dr)": "CD", "democratic republic of the congo": "CD",
    "macedonia": "MK", "north macedonia": "MK", "burma": "MM", "myanmar": "MM", "laos": "LA", "syria": "SY", "iran": "IR",
    "venezuela": "VE", "bolivia": "BO", "tanzania": "TZ", "moldova": "MD", "palestine": "PS", "brunei": "BN", "cape verde": "CV",
}
_POR_NOME = {_sem_acento(n): c for c, n in NOMES.items()} | {_sem_acento(a): c for a, c in _APELIDOS.items()}


def normalizar(valor) -> str | None:
    """'DE', 'Germany', 'Alemanha', ' alemanha ' -> 'DE'. Devolve None se não reconhecer."""
    v = str(valor or "").strip()
    if not v:
        return None
    if len(v) == 2 and v.upper() in NOMES:
        return v.upper()
    if v.lower() in ("uk", "gb"):
        return "GB"
    return _POR_NOME.get(_sem_acento(v))


def nome(codigo: str) -> str:
    return NOMES.get(codigo, codigo)


# ---------- Idioma do e-mail ----------
# Idioma local onde o inglês costuma não bastar. No resto do mundo o e-mail vai em inglês comercial.
IDIOMAS_DOS_PAISES = {
    "es": "AR BO CL CO CR DO EC SV GT HN MX NI PA PY PE UY VE ES GQ PR",
    "fr": "FR MC LU SN CI CM BF ML NE TG BJ GA CG CD GN MG DJ MA TN DZ HT",
    "de": "DE AT LI", "it": "IT SM VA", "pt": "BR", "pt-PT": "PT AO MZ CV GW ST", "nl": "NL SR",
    "sv": "SE", "da": "DK", "no": "NO", "fi": "FI", "pl": "PL", "cs": "CZ", "hu": "HU", "ro": "RO MD", "el": "GR CY",
    "tr": "TR", "ru": "RU BY KZ", "ja": "JP", "zh": "CN TW", "ko": "KR", "ar": "SA EG IQ JO LB LY SD YE",
    "id": "ID", "vi": "VN",
}
IDIOMA_PADRAO = {c: i for i, cs in IDIOMAS_DOS_PAISES.items() for c in cs.split()}


def idioma_de(codigo: str | None) -> str:
    codigo = (codigo or "BR").upper()
    return (config.EMPRESA.get("idiomas_por_pais") or {}).get(codigo) or IDIOMA_PADRAO.get(codigo, "en")


# ---------- Regime legal padrão (conservador; não é parecer jurídico) ----------
# bloqueado: embargo ou sanções abrangentes -> nunca recebe e-mail.
# restrito : a lei local costuma exigir consentimento prévio, mesmo no B2B -> só entra com consentimento=sim.
# livre    : e-mail frio B2B costuma ser permitido com identificação clara e opção de saída (siga a lei local).
BLOQUEADOS_PADRAO = "KP IR SY CU"
RESTRITOS_PADRAO = "DE AT CH ES DK PL CZ HU CA AU NZ JP KR"
# UE + EEE + Reino Unido: por padrão só endereços de função (info@, sales@, purchasing@...), por causa da proteção de dados.
EUROPA_DADOS_PESSOAIS = set("AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES SE IS LI NO GB".split())


def _lista(chave_json: str, env: str, padrao: str) -> set[str]:
    bruto = os.getenv(env) or (config.EMPRESA.get(chave_json) if chave_json else None)
    if bruto is None or bruto == "":
        bruto = padrao
    itens = bruto if isinstance(bruto, list) else str(bruto).replace(",", " ").split()
    return {normalizar(i) or i.strip().upper() for i in itens if str(i).strip()}


BLOQUEADOS = _lista("paises_bloqueados", "PAISES_BLOQUEADOS", BLOQUEADOS_PADRAO)
RESTRITOS = _lista("paises_restritos", "PAISES_RESTRITOS", RESTRITOS_PADRAO) | _lista("", "PAISES_SOMENTE_COM_CONSENTIMENTO", "")
LIBERADOS = _lista("paises_liberados", "PAISES_LIBERADOS", "")        # remove o país das duas listas (decisão sua, com orientação jurídica)
GENERICO_NA_EUROPA = (os.getenv("GENERICO_UE") or "1") == "1"


def politica(codigo: str | None) -> str:
    codigo = (codigo or "BR").upper()
    if codigo in LIBERADOS:
        return "livre"
    if codigo in BLOQUEADOS:
        return "bloqueado"
    return "restrito" if codigo in RESTRITOS else "livre"


def exige_generico(codigo: str | None) -> bool:
    """UE/EEE/Reino Unido: só e-mails de função, a não ser que o contato tenha dado consentimento."""
    return GENERICO_NA_EUROPA and (codigo or "").upper() in EUROPA_DADOS_PESSOAIS


# ---------- Fuso e janela de envio ----------
SEMANA_DOM_QUI = set("SA IL KW QA BH OM IQ JO EG DZ LY YE AF".split())     # semana útil de domingo a quinta
JANELA_INICIO = int(os.getenv("JANELA_INICIO") or "9")                      # horário local, inclusive
JANELA_FIM = int(os.getenv("JANELA_FIM") or "17")                           # horário local, exclusive


def fuso(codigo: str | None) -> ZoneInfo:
    codigo = (codigo or "BR").upper()
    nome_tz = _FUSO_PRINCIPAL.get(codigo) or (_ZONAS.get(codigo) or ["UTC"])[0]
    try:
        return ZoneInfo(nome_tz)
    except Exception:
        return ZoneInfo("UTC")


def janela_aberta(codigo: str | None, agora: datetime | None = None) -> bool:
    """True se for dia útil local e a hora local estiver entre JANELA_INICIO e JANELA_FIM. Feriados não são tratados."""
    agora = agora or datetime.now(timezone.utc)
    local = agora.astimezone(fuso(codigo))
    dias_uteis = (6, 0, 1, 2, 3) if (codigo or "").upper() in SEMANA_DOM_QUI else (0, 1, 2, 3, 4)   # weekday(): seg=0 ... dom=6
    return local.weekday() in dias_uteis and JANELA_INICIO <= local.hour < JANELA_FIM


def codigo_do_contato(c: dict) -> str:
    """Contatos antigos (coleta no Brasil) não têm o campo pais: são do Brasil."""
    return (c.get("pais") or "BR").upper()


def tabela() -> list[dict]:
    """Uma linha por país: para o comando `python -m agente paises`."""
    agora = datetime.now(timezone.utc)
    return [{"codigo": c, "nome": n, "idioma": idioma_de(c), "politica": politica(c), "fuso": str(fuso(c)),
             "aberta_agora": janela_aberta(c, agora), "so_generico": exige_generico(c)} for c, n in sorted(NOMES.items(), key=lambda x: x[1])]
