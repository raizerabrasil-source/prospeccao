"""Funções comuns aos robôs que publicam relatório (PLA, SEO, SEG, FIX).

- publicar(): grava arquivos num branch de dados (força um commit único, sem histórico).
- ler_enc(): lê e decifra o relatório anterior de um branch.
- email(): manda um e-mail (texto + HTML opcional) pela conta da empresa.
O que tem dado da empresa vai CRIPTOGRAFADO com PAINEL_SENHA; só status sem valores sai em claro.
"""
import json
import os
import subprocess
import tempfile
import time
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path

import requests

from . import config, estado

REPO = os.getenv("GITHUB_REPOSITORY", "")


def publicar(branch: str, arquivos: dict, prefixo_local: str = "local-") -> None:
    if config.SIMULAR or not os.getenv("GITHUB_TOKEN") or not REPO:
        for n, t in arquivos.items():
            Path(prefixo_local + n).write_text(t, encoding="utf-8")
        print(f"[local] {len(arquivos)} arquivo(s) salvos com o prefixo {prefixo_local}")
        return
    url = f"https://x-access-token:{os.environ['GITHUB_TOKEN']}@github.com/{REPO}"
    with tempfile.TemporaryDirectory() as tmp:
        for n, t in arquivos.items():
            Path(tmp, n).write_text(t, encoding="utf-8")
        git = lambda *a: subprocess.run(["git", "-C", tmp, *a], check=True)
        git("init", "-q"); git("checkout", "-q", "-b", branch); git("add", "-A")
        git("-c", "user.name=Robos Raizera", "-c", "user.email=robo@users.noreply.github.com", "commit", "-q", "-m", f"{branch} {time.strftime('%Y-%m-%d %H:%M')}")
        git("push", "-q", "-f", url, f"HEAD:{branch}")
    print(f"Publicado no branch {branch}: {', '.join(arquivos)}")


def ler(branch: str, nome: str) -> str | None:
    if not REPO:
        return None
    try:
        r = requests.get(f"https://raw.githubusercontent.com/{REPO}/{branch}/{nome}?t={int(time.time())}", timeout=30)
        return r.text if r.ok else None
    except requests.RequestException:
        return None


def ler_enc(branch: str, nome: str) -> dict:
    t = ler(branch, nome)
    if not (t and estado.SENHA):
        return {}
    try:
        return estado.decifrar(t)
    except Exception as e:
        print(f"Não consegui decifrar {branch}/{nome}: {e}")
        return {}


def cifrado(obj) -> str | None:
    return estado.cifrar(obj) if estado.SENHA else None


def destino_padrao() -> str:
    return (os.getenv("RELATORIO_EMAIL") or os.getenv("FIN_EMAIL") or os.getenv("ALERTA_EMAIL") or config.EMAIL_REMETENTE or "").strip()


def email(assunto: str, texto: str, html: str | None = None, destino: str | None = None, remetente_nome: str = "Robôs Raizêra") -> bool:
    destino = destino or destino_padrao()
    if config.SIMULAR or not (destino and config.SMTP_SENHA and config.EMAIL_REMETENTE):
        print(f"[e-mail não enviado: simulação ou sem SMTP] {assunto}")
        Path("local-email.txt").write_text(f"Para: {destino}\nAssunto: {assunto}\n\n{texto}", encoding="utf-8")
        return False
    msg = EmailMessage()
    msg["From"] = formataddr((remetente_nome, config.EMAIL_REMETENTE))
    msg["To"] = destino
    msg["Subject"] = assunto
    msg["Message-ID"] = make_msgid(domain=(config.EMAIL_REMETENTE.split("@")[-1] or "raizera"))
    msg.set_content(texto)
    if html:
        msg.add_alternative(html, subtype="html")
    from . import emailer
    emailer.enviar(msg)
    print("E-mail enviado para", destino)
    return True


def json_txt(o) -> str:
    return json.dumps(o, ensure_ascii=False, indent=1)
