"""Envio (SMTP) e leitura (IMAP) de e-mails da caixa comercial."""
import email
import imaplib
import smtplib
import ssl
from pathlib import Path
from email.header import decode_header, make_header
from email.message import EmailMessage
from email.utils import formataddr, make_msgid, parseaddr

from . import config, idiomas

CAIXA_SIMULADA: list = []   # em simulação, os e-mails "enviados" ficam aqui


def _rodape_texto(idioma: str = "pt", descadastro: bool = True) -> str:
    """Rodapé com identificação da empresa (nome, CNPJ, endereço) e, nos e-mails de prospecção, a saída em um clique.
    Nas respostas a quem escreveu para nós (descadastro=False), o aviso "encontramos seu contato... responda STOP" não entra."""
    base = (f"\n\n--\n{config.NOME_REMETENTE}\n{config.RODAPE_EMPRESA}\n"
            f"WhatsApp {config.WHATSAPP} · {config.LINK_SITE}")
    return base + ("\n\n" + idiomas.rodape(idioma) if descadastro else "")


def _html(corpo: str, rodape: str, cid: str, alt: str, idioma: str = "pt") -> str:
    """Versão HTML simples: texto + banner da arte do bloco + rodapé. O texto puro continua como alternativa."""
    import html as h
    par = lambda t: "".join(f"<p style=\"margin:0 0 12px\">{h.escape(x).replace(chr(10), '<br>')}</p>"
                            for x in t.strip().split("\n\n") if x.strip())
    return ("<html><body" + (" dir=\"rtl\"" if idioma in idiomas.DIREITA_PARA_ESQUERDA else "")
            + " style=\"font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.5;color:#222;max-width:600px\">"
            + par(corpo)
            + f"<p style=\"margin:16px 0\"><img src=\"cid:{cid}\" alt=\"{h.escape(alt)}\" width=\"600\" "
              "style=\"display:block;max-width:100%;height:auto;border:0\"></p>"
            + f"<div style=\"font-size:12px;color:#666\">{h.escape(rodape.strip()).replace(chr(10), '<br>')}</div>"
            + "</body></html>")


def montar(destino: str, assunto: str, corpo: str, responder_a: dict | None = None,
           idioma: str = "pt", arte: Path | None = None, descadastro: bool = True) -> EmailMessage:
    msg = EmailMessage()
    dominio = (config.EMAIL_REMETENTE.split("@")[-1] or "agente.local")
    msg["From"] = formataddr((config.NOME_REMETENTE, config.EMAIL_REMETENTE or "simulado@agente.local"))
    msg["To"] = destino
    msg["Subject"] = assunto
    msg["Message-ID"] = make_msgid(domain=dominio)
    msg["List-Unsubscribe"] = f"<mailto:{config.EMAIL_REMETENTE}?subject=SAIR>"
    if responder_a:
        msg["In-Reply-To"] = responder_a["message_id"]
        msg["References"] = responder_a.get("references", "") + " " + responder_a["message_id"]
    rodape = _rodape_texto(idioma, descadastro)
    msg.set_content(corpo.strip() + rodape)
    if arte and Path(arte).exists():
        cid = make_msgid(domain=dominio)
        alt = config.por_idioma(config.EMPRESA.get("alt_arte"), idioma) or config.NOME
        msg.add_alternative(_html(corpo, rodape, cid[1:-1], alt, idioma), subtype="html")
        msg.get_payload()[1].add_related(Path(arte).read_bytes(), "image", "png", cid=cid, disposition="inline")
    return msg


def enviar(msg: EmailMessage) -> str:
    if config.SIMULAR or not config.SMTP_SENHA:
        CAIXA_SIMULADA.append(msg)
        print(f"[simulação] e-mail para {msg['To']}: {msg['Subject']}")
        return msg["Message-ID"]
    ctx = ssl.create_default_context()
    if config.SMTP_PORTA == 465:
        with smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORTA, context=ctx, timeout=60) as s:
            s.login(config.SMTP_USUARIO, config.SMTP_SENHA)
            s.send_message(msg)
    else:
        with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORTA, timeout=60) as s:
            s.starttls(context=ctx)
            s.login(config.SMTP_USUARIO, config.SMTP_SENHA)
            s.send_message(msg)
    _copiar_para_enviados(msg)
    return msg["Message-ID"]


def _copiar_para_enviados(msg: EmailMessage) -> None:
    """Guarda uma cópia na pasta Enviados, para você ver as conversas no seu e-mail."""
    try:
        with imaplib.IMAP4_SSL(config.IMAP_HOST, config.IMAP_PORTA) as im:
            im.login(config.SMTP_USUARIO, config.SMTP_SENHA)
            for pasta in ("Sent", "INBOX.Sent", "Enviados", "[Gmail]/Sent Mail"):
                if im.select(pasta)[0] == "OK":
                    im.append(pasta, "\\Seen", None, msg.as_bytes())
                    break
    except Exception as e:
        print(f"Aviso: não salvei cópia em Enviados ({e})")


def _texto(m: email.message.Message) -> str:
    if m.is_multipart():
        for parte in m.walk():
            if parte.get_content_type() == "text/plain" and "attachment" not in str(parte.get("Content-Disposition")):
                return parte.get_payload(decode=True).decode(parte.get_content_charset() or "utf-8", "replace")
        for parte in m.walk():
            if parte.get_content_type() == "text/html":
                import re
                html = parte.get_payload(decode=True).decode(parte.get_content_charset() or "utf-8", "replace")
                return re.sub(r"<[^>]+>", " ", html)
        return ""
    return m.get_payload(decode=True).decode(m.get_content_charset() or "utf-8", "replace")


def _limpar_citacao(texto: str) -> str:
    """Remove a parte citada do e-mail original ("Em ... escreveu:", linhas com >)."""
    linhas = []
    for l in texto.splitlines():
        if l.strip().startswith(">") or (l.strip().startswith("Em ") and "escreveu" in l) or l.strip().startswith("On ") and "wrote" in l:
            break
        if l.strip() in ("--", "-----Original Message-----", "-----Mensagem original-----"):
            break
        linhas.append(l)
    return "\n".join(linhas).strip()[:3000]


def ler_novos() -> list[dict]:
    """Devolve os e-mails não lidos da caixa de entrada SEM marcá-los como lidos.
    Quem chama deve chamar marcar_lidos() só depois de processar tudo: se o processamento falhar no meio
    (ex.: API do Claude fora do ar), as respostas continuam não lidas e são reprocessadas na próxima rodada."""
    if config.SIMULAR or not config.SMTP_SENHA:
        return list(getattr(config, "_ENTRADA_SIMULADA", []))
    saida = []
    with imaplib.IMAP4_SSL(config.IMAP_HOST, config.IMAP_PORTA) as im:
        im.login(config.SMTP_USUARIO, config.SMTP_SENHA)
        im.select("INBOX")
        _, ids = im.uid("search", None, "UNSEEN")
        for uid in ids[0].split()[:200]:
            _, dados = im.uid("fetch", uid, "(BODY.PEEK[])")       # PEEK: ler não marca como lido
            m = email.message_from_bytes(dados[0][1])
            saida.append({
                "de": parseaddr(m.get("From", ""))[1].lower(),
                "nome": str(make_header(decode_header(parseaddr(m.get("From", ""))[0] or ""))),
                "assunto": str(make_header(decode_header(m.get("Subject", "")))),
                "message_id": m.get("Message-ID", ""),
                "in_reply_to": m.get("In-Reply-To", ""),
                "references": m.get("References", ""),
                "texto": _limpar_citacao(_texto(m)),
                "auto": bool(m.get("Auto-Submitted", "no") != "no" or m.get("X-Autoreply") or m.get("X-Autorespond")),
                "uid": uid.decode(),
            })
    return saida


def marcar_lidos(uids: list[str]) -> None:
    """Marca como lidos (pelo UID) os e-mails já processados."""
    if config.SIMULAR or not config.SMTP_SENHA or not uids:
        return
    with imaplib.IMAP4_SSL(config.IMAP_HOST, config.IMAP_PORTA) as im:
        im.login(config.SMTP_USUARIO, config.SMTP_SENHA)
        im.select("INBOX")
        for u in uids:
            im.uid("store", u, "+FLAGS", "\\Seen")
