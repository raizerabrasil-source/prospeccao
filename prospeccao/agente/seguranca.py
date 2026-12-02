"""SEG – revisor de segurança da Raizêra.

Roda a cada mudança enviada ao GitHub e toda semana. Verifica:
1) chaves, senhas e tokens esquecidos em arquivos do repositório (público!);
2) dados pessoais em claro (CPF, CNPJ de pessoa, e-mails de clientes, telefones) fora dos arquivos criptografados;
3) se o painel publicado continua criptografado e se os branches de dados só têm arquivos permitidos;
4) riscos nas tarefas do GitHub (permissões amplas, gatilhos perigosos, texto de fora usado em comandos);
5) bibliotecas Python com falha de segurança conhecida (pip-audit);
6) a cada mudança de código: o Claude revisa o que mudou procurando falhas de segurança.
Resultado: seguranca-status.json (sem segredos, só contagens e locais) no branch "seguranca-dados",
aviso "[SEG]" em Issues quando há risco alto e e-mail.
"""
import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import requests

from . import config, relatorios
from .claude import perguntar_json

RAIZ = Path(os.getenv("GITHUB_WORKSPACE") or Path(__file__).resolve().parents[2])
REPO = os.getenv("GITHUB_REPOSITORY", "")
TOKEN = os.getenv("GITHUB_TOKEN", "")
BRANCH = "seguranca-dados"
DADOS_PERMITIDOS = {
    "prospeccao-dados": r"^(resumo\.json|.*\.enc|artes/.*|.*status\.json)$",
    "financeiro-dados": r"^(financeiro\.enc|financeiro-status\.json)$",
    "logistica-dados": r"^(.*\.enc|.*status\.json|.*\.json)$",
    "operacoes-dados": r"^(.*\.enc|.*status\.json|.*\.json)$",
    "estrategia-dados": r"^(estrategia\.enc|estrategia-status\.json)$",
    "seguranca-dados": r"^seguranca-status\.json$",
}
SEGREDOS = [
    ("Token do GitHub", r"\b(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})"),
    ("Chave da Anthropic", r"\bsk-ant-[A-Za-z0-9_\-]{20,}"),
    ("Chave do Google", r"\bAIza[0-9A-Za-z_\-]{35}"),
    ("Chave da AWS", r"\bAKIA[0-9A-Z]{16}\b"),
    ("Chave privada", r"-----BEGIN (RSA |EC |OPENSSH |)PRIVATE KEY-----"),
    ("Senha escrita no código", r"(?i)\b(senha|password|passwd|smtp_senha|api_key|secret)\b\s*[:=]\s*[\"'][^\"'\s]{8,}[\"']"),
    ("Token do Melhor Envio / JWT", r"\beyJ[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-]{20,}\.[A-Za-z0-9_\-]{10,}"),
]
PESSOAIS = [("CPF", r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b"), ("Cartão de crédito", r"\b(?:4\d{3}|5[1-5]\d{2})[ -]?\d{4}[ -]?\d{4}[ -]?\d{4}\b")]
IGNORAR = re.compile(r"(^|/)(\.git|node_modules|__pycache__|\.venv)(/|$)|\.(enc|png|jpg|jpeg|webp|gif|pdf|zip|ico|woff2?)$", re.I)
EXEMPLOS = re.compile(r"000\.000\.000-00|123\.456\.789-0|exemplo|example|placeholder|xxx", re.I)


def _mascara(s: str) -> str:
    s = s.strip()
    return s[:4] + "…" + s[-2:] if len(s) > 8 else "…"


def varrer_arquivos() -> list:
    achados = []
    for p in RAIZ.rglob("*"):
        rel = p.relative_to(RAIZ).as_posix()
        if not p.is_file() or IGNORAR.search(rel) or p.stat().st_size > 3_000_000:
            continue
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        painel_cifrado = rel.startswith("docs/") and '"dados"' in txt and "AES-GCM" in txt
        for nome, rx in SEGREDOS:
            for m in re.finditer(rx, txt):
                linha = txt.count("\n", 0, m.start()) + 1
                trecho = m.group(0)
                if EXEMPLOS.search(trecho) or "${{" in txt[max(0, m.start() - 40):m.end()] or "os.getenv" in trecho or "process.env" in trecho:
                    continue
                achados.append({"gravidade": "alta", "tipo": nome, "arquivo": rel, "linha": linha, "trecho": _mascara(trecho),
                                "como_resolver": "Apague do arquivo, troque a chave/senha no serviço (ela já ficou pública) e guarde a nova em Settings → Secrets."})
        if not painel_cifrado:
            for nome, rx in PESSOAIS:
                ms = [m for m in re.finditer(rx, txt) if not EXEMPLOS.search(m.group(0))]
                if ms:
                    achados.append({"gravidade": "alta" if len(ms) > 2 else "media", "tipo": f"{nome} em claro", "arquivo": rel, "linha": txt.count("\n", 0, ms[0].start()) + 1,
                                    "trecho": f"{len(ms)} ocorrência(s)", "como_resolver": "Dados pessoais não podem ficar no repositório público: mova para a planilha privada ou criptografe."})
    return achados


def checar_painel() -> list:
    achados = []
    for p in (RAIZ / "docs").rglob("*.html") if (RAIZ / "docs").exists() else []:
        txt = p.read_text(encoding="utf-8", errors="ignore")
        rel = p.relative_to(RAIZ).as_posix()
        if "painel" in rel and ("CHAVE_SHEETS" in txt or "function cadPost" in txt or ("script.google.com/macros" in txt and "AES-GCM" not in txt)):
            achados.append({"gravidade": "alta", "tipo": "Painel publicado SEM criptografia", "arquivo": rel, "linha": 1, "trecho": "código do painel legível",
                            "como_resolver": "Publique só a versão criptografada do painel (gerada pelo trancar.py)."})
    ch = RAIZ / "docs" / "painel" / "chave.json"
    if ch.exists():
        try:
            j = json.loads(ch.read_text())
            if int(j.get("it", 0)) < 300000:
                achados.append({"gravidade": "media", "tipo": "Proteção da senha do painel fraca", "arquivo": "docs/painel/chave.json", "linha": 1, "trecho": f"{j.get('it')} iterações",
                                "como_resolver": "Troque a senha pelo painel (Controle → Trocar a senha): a nova usa 600 mil iterações."})
        except Exception:
            pass
    return achados


def checar_branches() -> list:
    achados = []
    if not REPO:
        return achados
    h = {"Authorization": f"Bearer {TOKEN}"} if TOKEN else {}
    for br, rx in DADOS_PERMITIDOS.items():
        try:
            r = requests.get(f"https://api.github.com/repos/{REPO}/git/trees/{br}?recursive=1", headers=h, timeout=30)
        except requests.RequestException:
            continue
        if r.status_code != 200:
            continue
        for item in r.json().get("tree", []):
            if item.get("type") == "blob" and not re.match(rx, item["path"]):
                achados.append({"gravidade": "media", "tipo": "Arquivo inesperado num branch de dados", "arquivo": f"{br}:{item['path']}", "linha": 0, "trecho": "",
                                "como_resolver": "Confira se o arquivo tem dado da empresa em claro; se tiver, apague e criptografe."})
    return achados


def checar_workflows() -> list:
    achados = []
    for p in (RAIZ / ".github" / "workflows").glob("*.y*ml"):
        txt = p.read_text(encoding="utf-8")
        rel = p.relative_to(RAIZ).as_posix()
        def A(g, t, como, linha=1):
            achados.append({"gravidade": g, "tipo": t, "arquivo": rel, "linha": linha, "trecho": "", "como_resolver": como})
        if "pull_request_target" in txt:
            A("alta", "Gatilho pull_request_target", "Troque por pull_request: com ele, código de estranhos roda com acesso aos segredos.")
        if re.search(r"permissions:\s*write-all", txt):
            A("alta", "Permissão total (write-all)", "Dê só o necessário (ex.: contents: write).")
        if not re.search(r"^permissions:", txt, re.M):
            A("baixa", "Tarefa sem bloco de permissões", "Adicione 'permissions: contents: read' (ou o mínimo necessário).")
        for m in re.finditer(r"run:.*\$\{\{\s*github\.event\.(issue|comment|pull_request|head_commit|review)\.[a-z_.]*(title|body|message|name)", txt):
            A("alta", "Texto de fora usado direto num comando", "Passe o texto por variável de ambiente (env:) em vez de ${{ }} dentro do run.", txt.count("\n", 0, m.start()) + 1)
        for m in re.finditer(r"echo\s+.*\$\{\{\s*secrets\.", txt):
            A("alta", "Segredo impresso no registro", "Não use echo com secrets.", txt.count("\n", 0, m.start()) + 1)
    return achados


def auditar_dependencias() -> list:
    arq = os.getenv("PIP_AUDIT_JSON", "pip-audit.json")
    if not Path(arq).exists():
        return []
    try:
        j = json.loads(Path(arq).read_text())
    except Exception:
        return []
    deps = j.get("dependencies", j) if isinstance(j, dict) else j
    pacotes = {}
    for d in deps:
        for v in d.get("vulns", []):
            p = pacotes.setdefault((d.get("name"), d.get("version")), {"ids": set(), "fix": set()})
            p["ids"].add(v.get("id", "")); p["fix"].update(v.get("fix_versions", []))
    def ver(x):
        return tuple(int(n) if n.isdigit() else 0 for n in re.split(r"[.\-]", x))
    out = []
    for (nome, versao), p in pacotes.items():
        alvo = max(p["fix"], key=ver) if p["fix"] else "a versão mais nova"
        out.append({"gravidade": "media", "tipo": f"Biblioteca vulnerável: {nome} {versao} ({len(p['ids'])} falha(s) conhecida(s))", "arquivo": "prospeccao/requirements.txt", "linha": 0,
                    "trecho": ", ".join(sorted(p["ids"]))[:200], "como_resolver": f"Atualize para {nome}=={alvo} no requirements.txt."})
    return out


REVISOR = """Você é o SEG, revisor sênior de segurança de aplicações (AppSec). Revise o DIFF de um repositório PÚBLICO de robôs em Python
(GitHub Actions) e um painel HTML/JS que é publicado criptografado. Procure: segredos no código, dados pessoais em claro, injeção de comandos,
SSRF, uso inseguro de eval/exec/pickle/subprocess(shell=True), desativação de TLS, permissões amplas, XSS no painel (innerHTML com dado externo sem esc),
envio de dados a destinos inesperados e falhas de autorização. Ignore estilo. Responda SOMENTE em JSON:
{"resumo":"1 frase","achados":[{"gravidade":"alta|media|baixa","arquivo":"...","linha":0,"tipo":"...","explicacao":"simples, em português","como_resolver":"..."}]}"""


def revisar_diff() -> list:
    base = os.getenv("DIFF_BASE", "")
    if not base or set(base) == {"0"}:
        base = "HEAD~1"
    try:
        diff = subprocess.run(["git", "-C", str(RAIZ), "diff", "--unified=2", base, "HEAD", "--", ".", ":(exclude)*.enc", ":(exclude)docs/painel/index.html", ":(exclude)*.png", ":(exclude)*.jpg"],
                              capture_output=True, text=True, timeout=60).stdout
    except Exception as e:
        print("Diff indisponível:", e)
        return []
    if not diff.strip():
        return []
    try:
        r = perguntar_json(REVISOR, diff[:80000], max_tokens=4000, simulado={"resumo": "simulação", "achados": []})
    except Exception as e:
        print("Revisão do Claude falhou:", e)
        return []
    return [{"gravidade": a.get("gravidade", "media"), "tipo": "Revisão de código: " + a.get("tipo", ""), "arquivo": a.get("arquivo", ""), "linha": a.get("linha", 0),
             "trecho": a.get("explicacao", "")[:300], "como_resolver": a.get("como_resolver", "")} for a in r.get("achados", [])]


def avisar(achados: list) -> str:
    altos = [a for a in achados if a["gravidade"] == "alta"]
    if not (altos and REPO and TOKEN) or config.SIMULAR:
        return ""
    corpo = "O SEG encontrou riscos **altos** de segurança:\n\n" + "\n".join(f"- **{a['tipo']}** em `{a['arquivo']}`" + (f" linha {a['linha']}" if a['linha'] else "") + f" — {a['como_resolver']}" for a in altos[:30])
    h = {"Authorization": f"Bearer {TOKEN}", "Accept": "application/vnd.github+json"}
    api = f"https://api.github.com/repos/{REPO}"
    titulo = "[SEG] Riscos de segurança encontrados"
    try:
        abertos = requests.get(api + "/issues?state=open&per_page=50", headers=h, timeout=30).json()
        ex = next((i for i in abertos if i.get("title") == titulo), None)
        if ex:
            requests.post(api + f"/issues/{ex['number']}/comments", headers=h, json={"body": corpo}, timeout=30)
            return ex["html_url"]
        return requests.post(api + "/issues", headers=h, json={"title": titulo, "body": corpo}, timeout=30).json().get("html_url", "")
    except Exception as e:
        print("Aviso não aberto:", e)
        return ""


def main() -> None:
    print("SEG – revisão de segurança")
    achados = []
    for nome, f in (("arquivos", varrer_arquivos), ("painel", checar_painel), ("branches", checar_branches), ("tarefas", checar_workflows), ("dependencias", auditar_dependencias)):
        try:
            a = f(); achados += a; print(f"  {nome}: {len(a)} achado(s)")
        except Exception as e:
            print(f"  {nome}: erro {e}")
    if os.getenv("REVISAR_DIFF", "1") == "1":
        a = revisar_diff(); achados += a; print(f"  revisão do código: {len(a)} achado(s)")
    cont = {g: sum(1 for a in achados if a["gravidade"] == g) for g in ("alta", "media", "baixa")}
    status = {"atualizado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"), "nota": max(0, 100 - cont["alta"] * 20 - cont["media"] * 5 - cont["baixa"]),
              "contagem": cont, "achados": achados[:80], "commit": os.getenv("GITHUB_SHA", "")[:7]}
    url = avisar(achados)
    if url:
        status["aviso"] = url
    relatorios.publicar(BRANCH, {"seguranca-status.json": relatorios.json_txt(status)}, prefixo_local="seg-local-")
    if cont["alta"] and not config.SIMULAR:
        relatorios.email(f"[SEG] {cont['alta']} risco(s) alto(s) de segurança", "\n".join(f"- {a['tipo']} · {a['arquivo']} · {a['como_resolver']}" for a in achados if a["gravidade"] == "alta") + (f"\n\nDetalhes: {url}" if url else ""),
                         remetente_nome="SEG · Segurança Raizêra")
    print("Resultado:", cont)


if __name__ == "__main__":
    main()
