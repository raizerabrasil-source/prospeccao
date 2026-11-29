"""FIX – vigia de erros das tarefas automáticas (GitHub Actions).

Quando qualquer tarefa falha:
1) tenta de novo sozinho as partes que falharam (a maioria dos erros é passageira: internet, limite de API, site fora do ar);
2) se falhar de novo, lê o registro do erro, pede ao Claude o diagnóstico em linguagem simples,
   abre (ou atualiza) um aviso "[FIX]" em Issues no GitHub e manda e-mail com o que fazer.
O FIX não altera código sozinho: correção de código passa por você (ou por mim, numa conversa).
"""
import json
import os
import re
import time

import requests

from . import config, relatorios
from .claude import perguntar_json

REPO = os.getenv("GITHUB_REPOSITORY", "")
TOKEN = os.getenv("GITHUB_TOKEN", "")
API = f"https://api.github.com/repos/{REPO}"
H = {"Authorization": f"Bearer {TOKEN}", "Accept": "application/vnd.github+json"}
SEGREDOS = re.compile(r"(gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-ant-[A-Za-z0-9_\-]{10,}|AIza[0-9A-Za-z_\-]{30,}|[A-Za-z0-9+/]{40,}={0,2})")

PERSONA = """Você é o FIX, engenheiro sênior de confiabilidade dos robôs da Raizêra (Python no GitHub Actions).
O dono é iniciante: explique simples, em português. Analise o registro do erro e responda SOMENTE em JSON:
{"resumo":"1 frase do que aconteceu","tipo":"passageiro|configuracao|segredo_ou_chave|codigo|servico_externo|limite_de_uso",
"causa":"explicação curta","o_que_fazer":["passos simples e numerados para o dono"],"precisa_programador":true|false,
"correcao_sugerida":"se for código: arquivo, linha e o que trocar (curto); senão vazio","gravidade":"alta|media|baixa"}"""


def gh(metodo: str, caminho: str, **kw):
    r = requests.request(metodo, API + caminho, headers=H, timeout=60, **kw)
    if r.status_code >= 400:
        raise RuntimeError(f"GitHub {r.status_code}: {r.text[:300]}")
    return r.json() if r.content and "json" in r.headers.get("content-type", "") else r.text


def esperar(run_id: int, max_min: int = 40) -> dict:
    fim = time.time() + max_min * 60
    while time.time() < fim:
        run = gh("GET", f"/actions/runs/{run_id}")
        if run.get("status") == "completed":
            return run
        time.sleep(30)
    return gh("GET", f"/actions/runs/{run_id}")


def logs_falhos(run_id: int) -> str:
    jobs = gh("GET", f"/actions/runs/{run_id}/jobs?filter=latest").get("jobs", [])
    partes = []
    for j in jobs:
        if j.get("conclusion") not in ("failure", "timed_out"):
            continue
        passos = [s["name"] for s in j.get("steps", []) if s.get("conclusion") == "failure"]
        try:
            r = requests.get(f"{API}/actions/jobs/{j['id']}/logs", headers=H, timeout=60)
            linhas = r.text.splitlines()
        except requests.RequestException:
            linhas = []
        erro_idx = [i for i, l in enumerate(linhas) if re.search(r"error|Error|Traceback|exception|falh", l)]
        ini = max(0, (erro_idx[0] - 40) if erro_idx else len(linhas) - 150)
        trecho = "\n".join(re.sub(r"^\S+Z ", "", l) for l in linhas[ini:ini + 200])
        partes.append(f"### Job: {j['name']} · passo(s) com erro: {', '.join(passos) or '?'}\n{trecho}")
    return SEGREDOS.sub("[OCULTO]", "\n\n".join(partes))[-30000:]


def abrir_issue(nome: str, run: dict, diag: dict, log: str) -> str:
    titulo = f"[FIX] Falha: {nome}"
    corpo = (f"**{diag.get('resumo', 'Tarefa falhou.')}**\n\n- Tipo: {diag.get('tipo')}\n- Gravidade: {diag.get('gravidade')}\n- Execução: {run.get('html_url')}\n\n"
             f"**Causa:** {diag.get('causa', '')}\n\n**O que fazer:**\n" + "\n".join(f"{i+1}. {p}" for i, p in enumerate(diag.get("o_que_fazer", []))) +
             (f"\n\n**Correção sugerida (código):**\n{diag['correcao_sugerida']}" if diag.get("correcao_sugerida") else "") +
             f"\n\n<details><summary>Trecho do registro (segredos ocultados)</summary>\n\n```\n{log[-6000:]}\n```\n</details>\n\n_O FIX tentou rodar de novo e a falha se repetiu._")
    abertos = gh("GET", "/issues?state=open&per_page=50")
    existente = next((i for i in abertos if i.get("title") == titulo), None)
    if existente:
        gh("POST", f"/issues/{existente['number']}/comments", json={"body": corpo})
        return existente["html_url"]
    return gh("POST", "/issues", json={"title": titulo, "body": corpo}).get("html_url", "")


def main() -> None:
    run_id = int(os.environ["RUN_ID"])
    nome = os.getenv("WORKFLOW_NOME", "tarefa")
    tentativa = int(os.getenv("RUN_ATTEMPT", "1"))
    print(f"FIX: '{nome}' falhou (execução {run_id}, tentativa {tentativa}).")
    run = gh("GET", f"/actions/runs/{run_id}")
    if tentativa < 2:
        print("FIX: tentando de novo só as partes que falharam…")
        try:
            gh("POST", f"/actions/runs/{run_id}/rerun-failed-jobs")
            time.sleep(20)
            run = esperar(run_id)
            if run.get("conclusion") == "success":
                print("FIX: ✓ resolvido na segunda tentativa (erro passageiro).")
                return
        except Exception as e:
            print("FIX: não consegui repetir:", e)
    log = logs_falhos(run_id)
    try:
        diag = perguntar_json(PERSONA, f"Tarefa: {nome}\nEvento: {run.get('event')}\nRegistro:\n{log}", modelo=config.MODELO_CRIATIVO, max_tokens=2500,
                              simulado={"resumo": "Simulação", "tipo": "passageiro", "causa": "-", "o_que_fazer": ["Nada"], "precisa_programador": False, "correcao_sugerida": "", "gravidade": "baixa"})
    except Exception as e:
        diag = {"resumo": "A tarefa falhou duas vezes.", "tipo": "?", "causa": f"Diagnóstico automático indisponível ({e}).", "o_que_fazer": ["Abra o registro pelo link e me mande o trecho do erro."], "gravidade": "media"}
    url = ""
    try:
        url = abrir_issue(nome, run, diag, log)
        print("FIX: aviso aberto em", url)
    except Exception as e:
        print("FIX: não consegui abrir o aviso:", e)
    texto = (f"A tarefa \"{nome}\" falhou duas vezes.\n\n{diag.get('resumo')}\nCausa: {diag.get('causa')}\n\nO que fazer:\n" +
             "\n".join(f"{i+1}. {p}" for i, p in enumerate(diag.get("o_que_fazer", []))) + f"\n\nExecução: {run.get('html_url')}\nAviso: {url}")
    try:
        relatorios.email(f"[FIX] {nome} falhou · {diag.get('resumo', '')[:60]}", texto, remetente_nome="FIX · Robôs Raizêra")
    except Exception as e:
        print("E-mail falhou:", e)


if __name__ == "__main__":
    main()
