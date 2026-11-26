"""Coleta de contatos de empresas: Google Maps + e-mail público do site, e base aberta de CNPJ da Receita."""
import csv
import io
import re
import time
import zipfile
from datetime import date
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests

from . import config, estado, paises
from .rede import ErroAPI, chamar
from .segmentos import PADRAO, SEGMENTOS, segmento_por_cnae

BAIRROS = [b for b in (config.EMPRESA.get("bairros") or ["Centro"]) if not str(b).startswith("[")]

DOMINIOS_IGNORAR = ("instagram.com", "facebook.com", "linktr.ee", "wa.me", "whatsapp.com", "ifood.com",
                    "google.com", "goo.gl", "youtube.com", "tiktok.com", "linkedin.com", "twitter.com", "x.com")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
LIXO = ("example", "exemplo", "sentry", "wixpress", "@2x", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg",
        "seudominio", "seuemail", "email@", "domain.com", "noreply", "no-reply", "godaddy", "u003e")
GRATUITOS = {"gmail.com", "googlemail.com", "hotmail.com", "outlook.com", "live.com", "msn.com", "yahoo.com", "yahoo.com.br",
             "yahoo.fr", "yahoo.de", "yahoo.co.uk", "yahoo.co.jp", "icloud.com", "me.com", "aol.com", "proton.me", "protonmail.com",
             "gmx.com", "gmx.de", "gmx.net", "web.de", "t-online.de", "freenet.de", "orange.fr", "wanadoo.fr", "free.fr", "laposte.net",
             "libero.it", "virgilio.it", "bol.com.br", "uol.com.br", "terra.com.br", "ig.com.br", "mail.com", "mail.ru", "yandex.com",
             "yandex.ru", "qq.com", "163.com", "126.com", "naver.com", "daum.net", "zoho.com", "btinternet.com", "sky.com"}
# Parte local de endereços de função (da empresa, não de uma pessoa): únicos aceitos na UE/EEE/Reino Unido sem consentimento
GENERICOS = {"info", "sales", "contact", "hello", "office", "purchasing", "procurement", "buying", "import", "export", "trade",
             "commercial", "orders", "order", "enquiries", "enquiry", "inquiries", "inquiry", "buyer", "buyers", "sourcing", "admin",
             "mail", "post", "service", "customerservice", "kontakt", "einkauf", "vertrieb", "verkauf", "anfrage", "contacto",
             "ventas", "compras", "comercial", "pedidos", "contacte", "achats", "vente", "ventes", "commande", "acquisti",
             "commerciale", "ordini", "vendite", "inkoop", "verkoop", "bestellingen", "kontor", "vendas", "contato", "atendimento",
             "compra", "export-import", "importacion", "importaciones", "hola", "bonjour", "ciao", "hallo"}


def e_generico(email: str) -> bool:
    return email.split("@")[0].lower() in GENERICOS


UA = {"User-Agent": f"Mozilla/5.0 (compatible; agente-prospeccao/1.0; +{config.LINK_SITE})"}


# ---------- Utilidades ----------

def _indice_emails(crm: dict) -> set:
    return {c["email"].lower() for c in crm["contatos"].values() if c.get("email")}


def adicionar(crm: dict, idc: str, email: str, empresa: str, segmento: str, fonte: str, **extra) -> bool:
    email = (email or "").strip().lower().rstrip(".")
    if not email or idc in crm["contatos"] or email in crm["bloqueados"]:
        return False
    if email in crm.setdefault("_idx", _indice_emails(crm)):
        return False
    crm["contatos"][idc] = {"id": idc, "email": email, "empresa": (empresa or "").strip()[:120],
                            "segmento": segmento, "fonte": fonte, "status": "novo", "criado": estado.iso(),
                            "enviados": [], "respostas": [], **{k: v for k, v in extra.items() if v}}
    crm["_idx"].add(email)
    return True


PAGINAS_CONTATO = {
    "pt": ["/contato", "/fale-conosco", "/contact"], "de": ["/impressum", "/kontakt", "/contact"],
    "es": ["/contacto", "/contact", "/aviso-legal"], "fr": ["/contact", "/nous-contacter", "/mentions-legales"],
    "it": ["/contatti", "/contact", "/chi-siamo"], "nl": ["/contact", "/over-ons"],
}


def emails_do_site(url: str, idioma: str = "pt", apenas_genericos: bool = False) -> list[str]:
    """Procura e-mails públicos na página inicial e em até 3 páginas de contato do site (no idioma do mercado).
    apenas_genericos=True (UE/EEE/Reino Unido): só aceita endereços de função como info@, sales@, purchasing@."""
    if not url or any(d in url for d in DOMINIOS_IGNORAR):
        return []
    dominio = urlparse(url).netloc.replace("www.", "")
    achados: list[str] = []
    extras = PAGINAS_CONTATO.get(idioma.split("-")[0], ["/contact", "/contact-us", "/about"])[:3]
    paginas = [url] + [urljoin(url, p) for p in extras]
    for pg in paginas:
        try:
            r = requests.get(pg, headers=UA, timeout=10, allow_redirects=True)
        except requests.RequestException:
            continue
        if r.status_code >= 400 or "text/html" not in r.headers.get("content-type", ""):
            continue
        texto = r.text.replace("[at]", "@").replace("(at)", "@").replace(" arroba ", "@")
        for e in EMAIL_RE.findall(texto):
            e = e.lower().strip(".")
            if any(x in e for x in LIXO) or e in achados or e.split("@")[1] in GRATUITOS:
                continue
            if apenas_genericos and not e_generico(e):
                continue
            achados.append(e)
        if achados:
            break
        time.sleep(0.5)
    # Prefere e-mails do próprio domínio do site
    achados.sort(key=lambda e: (dominio not in e, len(e)))
    return achados[:2]


# ---------- Google Maps (Places API) ----------

def _buscar_google(consulta: str, regiao: str = "BR", idioma: str = "pt-BR") -> list[dict]:
    cab = {"Content-Type": "application/json", "X-Goog-Api-Key": config.GOOGLE_MAPS_KEY,
           "X-Goog-FieldMask": "places.id,places.displayName,places.formattedAddress,places.websiteUri,"
                               "places.nationalPhoneNumber,places.businessStatus"}
    r = chamar("POST", "https://places.googleapis.com/v1/places:searchText", headers=cab,
               json={"textQuery": consulta, "languageCode": idioma, "regionCode": regiao, "pageSize": 20})
    return r.get("places", [])


def coletar_google(crm: dict, max_buscas: int | None = None) -> int:
    config.exigir("GOOGLE_MAPS_KEY")
    mes = date.today().strftime("%Y-%m")
    usadas = crm["buscas_google"].get(mes, 0)
    disponiveis = min(max_buscas or 250, config.BUSCAS_GOOGLE_POR_MES - usadas)
    if disponiveis <= 0:
        print(f"Cota mensal de buscas no Google já usada ({usadas}). Nada a fazer até o mês que vem.")
        return 0
    feitas = set(crm["consultas_feitas"])
    fila = [f"{termo} em {bairro}, {config.CIDADE} {config.UF}"
            for bairro in BAIRROS for s in SEGMENTOS.values() for termo in s["buscas"]]
    fila = [q for q in fila if q not in feitas]
    if not fila:   # tudo já buscado: recomeça o ciclo
        crm["consultas_feitas"], fila = [], [f"{t} em {b}, {config.CIDADE} {config.UF}"
                                             for b in BAIRROS for s in SEGMENTOS.values() for t in s["buscas"]]
    termo_seg = {t: k for k, s in SEGMENTOS.items() for t in s["buscas"]}
    novos = 0
    for consulta in fila[:disponiveis]:
        termo = consulta.split(" em ")[0]
        if config.SIMULAR:
            lugares = [{"id": f"sim-{abs(hash(consulta)) % 10**8}", "displayName": {"text": f"{termo.title()} Exemplo"},
                        "websiteUri": "", "formattedAddress": f"Rua Teste, {config.CIDADE}"}]
        else:
            try:
                lugares = _buscar_google(consulta)
            except ErroAPI as e:
                print(f"Google recusou a busca: {e}")
                break
        crm["buscas_google"][mes] = crm["buscas_google"].get(mes, 0) + 1
        crm["consultas_feitas"].append(consulta)
        for lg in lugares:
            if lg.get("businessStatus") not in (None, "OPERATIONAL"):
                continue
            site = lg.get("websiteUri", "")
            emails = ["contato@exemplo-simulado.com.br"] if config.SIMULAR else emails_do_site(site)
            if not emails:
                continue
            endereco = lg.get("formattedAddress", "")
            bairro = endereco.split(" - ")[1].split(",")[0] if " - " in endereco else ""
            if adicionar(crm, f"g:{lg['id']}", emails[0], lg.get("displayName", {}).get("text", ""),
                         termo_seg.get(termo, PADRAO), "site", site=site,
                         telefone=lg.get("nationalPhoneNumber", ""), bairro=bairro):
                novos += 1
    estado.evento(crm, "coleta_google", detalhe=f"{novos} contatos novos")
    print(f"Google: {disponiveis} buscas, {novos} contatos novos com e-mail.")
    return novos


# ---------- Google Maps no mundo (Places API) ----------

def _idioma_places(idioma: str) -> str:
    return {"zh": "zh-CN", "pt": "pt-BR", "no": "nb"}.get(idioma, idioma)


def _cidades_do(cod: str) -> list[str]:
    m = (config.EMPRESA.get("mercados") or {}).get(cod)
    if isinstance(m, dict) and m.get("cidades"):
        return list(m["cidades"])
    return [paises.nome(cod)]          # país fora de "mercados": busca no país inteiro


def _fila_mundo(alvo: list[str] | None = None) -> list[dict]:
    """Consultas por país (alvo = os dois países do par atual). empresa.json -> mercados {PAIS: {cidades, idioma?, buscas?}} e,
    em cada segmento, buscas_por_idioma {idioma: [termos]}. Só entram países de regime 'livre': nos restritos a lei exige consentimento
    prévio (use o CSV) e os bloqueados nunca entram."""
    por_pais: dict[str, list[dict]] = {}
    for cod in (alvo or [c for c in (config.EMPRESA.get("mercados") or {}) if not c.startswith("_")]):
        cod = paises.normalizar(cod) or cod.upper()
        pol = paises.politica(cod)
        if pol != "livre":
            print(f"País {cod} ({paises.nome(cod)}) pulado na coleta automática: regime '{pol}'.")
            continue
        m = (config.EMPRESA.get("mercados") or {}).get(cod) or {}
        idioma = m.get("idioma") or paises.idioma_de(cod)
        for cidade in _cidades_do(cod):
            for chave, seg in SEGMENTOS.items():
                por_idioma = seg.get("buscas_por_idioma") or {}
                termos = ((m.get("buscas") or {}).get(chave) or por_idioma.get(idioma)
                          or por_idioma.get(idioma.split("-")[0]) or por_idioma.get("en") or [])
                for termo in termos:
                    por_pais.setdefault(cod, []).append(
                        {"id": f"mundo|{cod}|{cidade}|{termo}", "texto": f"{termo} {cidade}", "pais": cod, "cidade": cidade,
                         "segmento": chave, "idioma": idioma})
    fila = []
    while any(por_pais.values()):          # rodízio entre países
        for lst in por_pais.values():
            if lst:
                fila.append(lst.pop(0))
    return fila


def coletar_mundo(crm: dict, max_buscas: int | None = None) -> int:
    """Coleta no Google Maps (+ e-mail público do site) até META_POR_PAIS empresas em cada um dos 2 países do par atual.
    Um par novo só é aberto quando todos os contatos do par anterior já foram contatados (veja fila.py)."""
    from . import fila as _fila
    f = _fila.avancar(crm)
    if f["fase"] == "enviando":
        print(f"Fila de envio do par {' + '.join(f['par'])} ainda tem {_fila.pendentes_de_envio(crm, f['par'])} contato(s) "
              "para receber o primeiro e-mail. Nenhuma coleta nova até acabar.")
        return 0
    if not f["par"]:
        return 0
    config.exigir("GOOGLE_MAPS_KEY")
    mes = date.today().strftime("%Y-%m")
    usadas = crm["buscas_google"].get(mes, 0)
    disponiveis = min(max_buscas or 60, config.BUSCAS_GOOGLE_POR_MES - usadas)
    if disponiveis <= 0:
        print(f"Cota mensal de buscas no Google já usada ({usadas}). A coleta do par continua no mês que vem.")
        return 0
    feitas = set(crm["consultas_feitas"])
    pendentes = [q for q in _fila_mundo(f["par"]) if q["id"] not in feitas]
    total = lambda cod: len(_fila.contatos_do_pais(crm, cod))
    novos = buscas = 0
    for q in pendentes:
        if buscas >= disponiveis:
            break
        cod, idioma = q["pais"], q["idioma"]
        if total(cod) >= config.META_POR_PAIS:      # país já completo: não gasta busca
            continue
        if config.SIMULAR:
            lugares = [{"id": f"sim-{abs(hash(q['id'])) % 10**8}", "displayName": {"text": f"{q['cidade']} {q['segmento']} Exemplo"},
                        "websiteUri": "", "formattedAddress": f"Teste, {q['cidade']}"}]
        else:
            try:
                lugares = _buscar_google(q["texto"], regiao=cod, idioma=_idioma_places(idioma))
            except ErroAPI as e:
                print(f"Google recusou a busca: {e}")
                break
        buscas += 1
        crm["buscas_google"][mes] = crm["buscas_google"].get(mes, 0) + 1
        crm["consultas_feitas"].append(q["id"])
        for lg in lugares:
            if total(cod) >= config.META_POR_PAIS:
                break
            if lg.get("businessStatus") not in (None, "OPERATIONAL"):
                continue
            site = lg.get("websiteUri", "")
            if config.SIMULAR:
                emails = [f"info@{abs(hash(lg['id'])) % 10**6}-exemplo.{cod.lower()}"]
            else:
                emails = emails_do_site(site, idioma, apenas_genericos=paises.exige_generico(cod) or config.SOMENTE_EMAIL_GENERICO)
            if not emails:
                continue
            if adicionar(crm, f"g:{lg['id']}", emails[0], lg.get("displayName", {}).get("text", ""), q["segmento"], "site",
                         site=site, telefone=lg.get("nationalPhoneNumber", ""), pais=cod, idioma=idioma, cidade=q["cidade"],
                         origem="Google Maps + site da empresa"):
                novos += 1
    # fim da coleta do par: cada país está completo ou sem consultas restantes
    feitas = set(crm["consultas_feitas"])
    restantes = {q["pais"] for q in _fila_mundo(f["par"]) if q["id"] not in feitas}
    if all(total(c) >= config.META_POR_PAIS or c not in restantes for c in f["par"]):
        f["fase"] = "enviando"
        estado.evento(crm, "fila_coleta_pronta", detalhe=", ".join(f"{c}: {total(c)}" for c in f["par"]))
        print("Coleta do par concluída: " + ", ".join(f"{paises.nome(c)} {total(c)}/{config.META_POR_PAIS}" for c in f["par"]) + ". Agora é enviar.")
    estado.evento(crm, "coleta_mundo", detalhe=f"{novos} contatos novos ({' + '.join(f['par'])})")
    print(f"Google (mundo): {buscas} buscas, {novos} contatos novos com e-mail.")
    return novos


# ---------- Base aberta de CNPJ (Receita Federal) ----------

def _auth():
    return (config.RECEITA_TOKEN, "") if "webdav" in config.RECEITA_BASE else None


def _competencia_recente() -> str:
    """Descobre o mês mais recente publicado pela Receita que já tem todos os arquivos."""
    if "webdav" in config.RECEITA_BASE:
        r = requests.request("PROPFIND", config.RECEITA_BASE + "/", auth=_auth(), headers={"Depth": "1", **UA}, timeout=60)
        meses = sorted(set(re.findall(r"/(\d{4}-\d{2})/", r.text)), reverse=True)
        for comp in meses[:3]:
            r2 = requests.request("PROPFIND", f"{config.RECEITA_BASE}/{comp}/", auth=_auth(),
                                  headers={"Depth": "1", **UA}, timeout=60)
            if "Estabelecimentos9.zip" in r2.text and "Empresas9.zip" in r2.text:
                return comp
        raise ErroAPI(f"Não encontrei um mês completo na base de CNPJ da Receita (vi: {meses[:4]}).")
    hoje = date.today()
    for i in range(0, 4):
        y, m = hoje.year, hoje.month - i
        while m <= 0:
            y, m = y - 1, m + 12
        comp = f"{y}-{m:02d}"
        try:
            r = requests.get(f"{config.RECEITA_BASE}/{comp}/", timeout=30, headers=UA)
            if r.status_code == 200 and "Estabelecimentos" in r.text:
                return comp
        except requests.RequestException:
            pass
    raise ErroAPI("Não encontrei a base de CNPJ da Receita. Ajuste a variável RECEITA_BASE.")


def _baixar(url: str, destino: Path, tentativas: int = 4) -> Path:
    """Baixa arquivos grandes retomando de onde parou se a conexão cair."""
    for t in range(tentativas):
        feito = destino.stat().st_size if destino.exists() else 0
        cab = dict(UA)
        if feito:
            cab["Range"] = f"bytes={feito}-"
        try:
            with requests.get(url, stream=True, timeout=180, headers=cab, auth=_auth()) as r:
                if r.status_code == 416:
                    return destino
                r.raise_for_status()
                modo = "ab" if feito and r.status_code == 206 else "wb"
                with open(destino, modo) as f:
                    for parte in r.iter_content(1 << 20):
                        f.write(parte)
            with open(destino, "rb") as f:
                if f.read(2) != b"PK":
                    raise ErroAPI(f"{url} não devolveu um arquivo zip.")
            return destino
        except requests.RequestException as e:
            print(f"Conexão caiu ao baixar {url.rsplit('/', 1)[-1]} ({e}); retomando…")
            time.sleep(10 * (t + 1))
    raise ErroAPI(f"Não consegui baixar {url}")


def _linhas_zip(arq: Path):
    with zipfile.ZipFile(arq) as z:
        for nome in z.namelist():
            with z.open(nome) as f:
                yield from csv.reader(io.TextIOWrapper(f, encoding="latin-1", newline=""), delimiter=";")


def _no_alcance(row: list[str]) -> bool:
    """Abrangência da coleta de CNPJ: 'nacional' (todo o Brasil), lista de UFs ou só o município configurado."""
    ab = config.CNPJ_ABRANGENCIA
    if ab == "nacional":
        return True
    if isinstance(ab, list):
        return row[19].upper() in {u.upper() for u in ab}
    return row[20] == config.MUNICIPIO_RECEITA


def coletar_cnpj(crm: dict, max_novos: int = 2500, pasta_tmp: str = "/tmp/cnpj") -> int:
    """Lê os 10 arquivos de Estabelecimentos, filtra a cidade + ativas + CNAE dos segmentos + com e-mail,
    e cruza com Empresas para pegar a razão social e excluir empresários individuais (MEI)."""
    comp = _competencia_recente()
    if crm.get("cnpj_competencia") == comp:
        print(f"Base de CNPJ {comp} já foi processada.")
        return 0
    tmp = Path(pasta_tmp)
    tmp.mkdir(parents=True, exist_ok=True)
    achados, contagem_email = {}, {}
    for i in range(10):
        arq = _baixar(f"{config.RECEITA_BASE}/{comp}/Estabelecimentos{i}.zip", tmp / f"est{i}.zip")
        for row in _linhas_zip(arq):
            if len(row) < 28 or row[5] != "02" or not _no_alcance(row):
                continue
            email = row[27].strip().lower()
            seg = segmento_por_cnae(row[11])
            if not email or not seg:
                continue
            contagem_email[email] = contagem_email.get(email, 0) + 1
            achados[row[0]] = {"cnpj": row[0] + row[1] + row[2], "fantasia": row[4], "email": email,
                               "segmento": seg, "cnae": row[11], "bairro": row[17].title(),
                               "telefone": f"({row[21]}) {row[22]}" if row[22] else ""}
        arq.unlink()
        print(f"Estabelecimentos{i}: {len(achados)} candidatos até agora")
    # E-mails repetidos em várias empresas costumam ser do escritório de contabilidade: descarta
    achados = {k: v for k, v in achados.items() if contagem_email[v["email"]] <= 2
               and not any(x in v["email"] for x in ("contab", "contador", "fiscal@", "dp@"))}
    razao = {}
    for i in range(10):
        arq = _baixar(f"{config.RECEITA_BASE}/{comp}/Empresas{i}.zip", tmp / f"emp{i}.zip")
        for row in _linhas_zip(arq):
            if row and row[0] in achados:
                razao[row[0]] = (row[1], row[2])   # razão social, natureza jurídica
        arq.unlink()
    novos = 0
    for basico, v in achados.items():
        rs, natureza = razao.get(basico, ("", ""))
        if natureza == "2135":   # empresário individual (MEI): e-mail costuma ser pessoal, não contatamos
            continue
        nome = v["fantasia"] or rs
        if adicionar(crm, f"cnpj:{v['cnpj']}", v["email"], nome.title(), v["segmento"], "cnpj", pais="BR",
                     cnae=v["cnae"], bairro=v["bairro"], telefone=v["telefone"],
                     origem="Base aberta de CNPJ da Receita Federal"):
            novos += 1
            if novos >= max_novos:
                break
    crm["cnpj_competencia"] = comp
    estado.evento(crm, "coleta_cnpj", detalhe=f"{novos} contatos novos (base {comp})")
    print(f"CNPJ {comp}: {novos} contatos novos.")
    return novos
