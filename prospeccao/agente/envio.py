"""Envio: rodadas curtas ao longo do dia, só para quem está em horário comercial LOCAL, respeitando o aquecimento da caixa.

O agente roda de hora em hora (todos os dias). Em cada rodada:
  1. respeita o intervalo mínimo desde a rodada anterior e o limite diário (ritmo 20 -> 25 -> LIMITE_DIA (30));
  2. escolhe lembretes devidos e contatos novos cujo país esteja em dia útil e entre JANELA_INICIO e JANELA_FIM locais;
  3. mantém a proporção de PROPORCAO_BRASIL (20%) de empresas brasileiras sobre o total já enviado;
  4. nunca escreve para país bloqueado, nem para país restrito sem consentimento registrado.
"""
import os
import re
import smtplib
from datetime import date, datetime, timedelta

from . import arte, config, emailer, estado, mensagens, paises
from .segmentos import PADRAO, SEGMENTOS, idioma_do_contato


def limite_hoje(crm: dict, agora: datetime | None = None) -> int:
    """Ritmo de 20 a 30 por dia: 1ª semana LIMITE_MIN (20), 2ª semana a média (25), depois LIMITE_DIA (30)."""
    agora = agora or estado.agora()
    topo = max(1, config.LIMITE_DIA)
    piso = min(config.LIMITE_MIN, topo)
    dias = sorted(crm["envios_por_dia"])
    idade = (agora.date() - date.fromisoformat(dias[0])).days if dias else 0
    if idade < 7:
        return piso
    if idade < 14:
        return (piso + topo) // 2
    return topo


def _pode(c: dict, agora: datetime, janela: bool = True) -> bool:
    """Regras por país: bloqueado nunca; restrito só com consentimento; e só em horário comercial local."""
    cod = paises.codigo_do_contato(c)
    pol = paises.politica(cod)
    if pol == "bloqueado" or (pol == "restrito" and not c.get("consentimento")):
        return False
    return paises.janela_aberta(cod, agora) if janela else True


def _devidos(crm: dict, agora: datetime | None = None, janela: bool = True) -> list[tuple[dict, str]]:
    agora = agora or estado.agora()
    fila = []
    for c in crm["contatos"].values():
        if not c["enviados"] or c["status"] not in ("enviado", "lembrete1"):
            continue
        ultimo = datetime.fromisoformat(c["enviados"][-1]["data"])
        if c["status"] == "enviado" and agora - ultimo >= timedelta(days=config.DIAS_FOLLOWUP[0]):
            tipo = "lembrete1"
        elif c["status"] == "lembrete1" and agora - ultimo >= timedelta(days=config.DIAS_FOLLOWUP[1] - config.DIAS_FOLLOWUP[0]):
            tipo = "lembrete2"
        else:
            continue
        if _pode(c, agora, janela):
            fila.append((c, tipo))
    return fila


# Empresas em recuperação judicial, falência ou liquidação não recebem prospecção
EVITAR = re.compile(r"recupera[cç][aã]o judicial|fal[eê]ncia|falid[ao]|em liquida[cç][aã]o|insolvenz|liquidation|bankrupt|"
                    r"administraci[oó]n concursal|redressement judiciaire", re.I)


def _ordenar(contatos: list[dict]) -> list[dict]:
    """Prefere e-mails vindos do site da empresa e os cadastrados há mais tempo; alterna os segmentos."""
    por_seg: dict[str, list[dict]] = {k: [] for k in SEGMENTOS}
    for c in contatos:
        por_seg.setdefault(c.get("segmento") or PADRAO, []).append(c)
    for lst in por_seg.values():
        lst.sort(key=lambda c: (c.get("fonte") != "site", c.get("criado", "")))
    fila = []
    while any(por_seg.values()):
        for lst in por_seg.values():
            if lst:
                fila.append(lst.pop(0))
    return fila


def _alternar_paises(contatos: list[dict]) -> list[dict]:
    """Um país de cada vez (rodízio), para não concentrar a rodada em poucos mercados."""
    por_pais: dict[str, list[dict]] = {}
    for c in _ordenar(contatos):
        por_pais.setdefault(paises.codigo_do_contato(c), []).append(c)
    fila = []
    while any(por_pais.values()):
        for lst in por_pais.values():
            if lst:
                fila.append(lst.pop(0))
    return fila


def _novos(crm: dict, n: int, agora: datetime | None = None, janela: bool = True) -> list[tuple[dict, str]]:
    """Primeiros contatos. Mantém PROPORCAO_BRASIL (20%) de brasileiras sobre TODOS os primeiros e-mails já enviados;
    se um dos grupos não tiver ninguém com janela aberta agora, o outro completa a rodada."""
    agora = agora or estado.agora()
    ok = [c for c in crm["contatos"].values()
          if c["status"] == "novo" and not EVITAR.search(c.get("empresa") or "") and _pode(c, agora, janela)]
    br = _ordenar([c for c in ok if paises.codigo_do_contato(c) == "BR"])
    fora = _alternar_paises([c for c in ok if paises.codigo_do_contato(c) != "BR"])
    total, total_br = crm.get("iniciais_enviados", 0), crm.get("iniciais_br", 0)
    escolhidos: list[dict] = []
    while len(escolhidos) < n and (br or fora):
        n_br = total_br + sum(1 for c in escolhidos if paises.codigo_do_contato(c) == "BR")
        quer_br = n_br < config.PROPORCAO_BRASIL * (total + len(escolhidos) + 1)
        escolhidos.append((br if (quer_br and br) or not fora else fora).pop(0))
    return [(c, "inicial") for c in escolhidos]


def executar() -> int:
    config.exigir("EMAIL_REMETENTE", "SMTP_SENHA", "ANTHROPIC_API_KEY", "PAINEL_SENHA")
    agora = estado.agora()
    crm = estado.carregar()
    ultima = crm.get("ultima_rodada")
    if ultima and agora - datetime.fromisoformat(ultima) < timedelta(minutes=config.INTERVALO_MIN_RODADA):
        print(f"Rodada anterior há menos de {config.INTERVALO_MIN_RODADA} minutos: aguardando.")
        return 0
    hoje = agora.date().isoformat()                      # o dia do limite é o dia UTC
    ja = crm["envios_por_dia"].get(hoje, 0)
    total = limite_hoje(crm, agora)
    cota = min(config.LOTE_RODADA, total - ja)
    if cota <= 0:
        print(f"Limite de hoje já atingido ({ja}/{total}).")
        return 0
    lote = _devidos(crm, agora)[:cota]
    lote += _novos(crm, cota - len(lote), agora)
    if not lote:
        print("Nenhum contato com horário comercial aberto no país agora.")
        return 0
    textos = mensagens.escrever(lote)
    enviados = 0
    for (c, tipo), t in zip(lote, textos):
        responder = None
        if tipo != "inicial" and c["enviados"]:
            responder = {"message_id": c["enviados"][-1]["message_id"]}
        idioma = t.get("idioma_usado") or idioma_do_contato(c)
        bloco, arq_arte = None, None
        if tipo == "inicial":   # o bloco muda a cada TAMANHO_BLOCO primeiros e-mails
            bloco = arte.bloco_de(crm.get("iniciais_enviados", 0))
            # 1º contato só com texto: imagem em e-mail frio aumenta o bloqueio pelos filtros anti-spam das empresas.
            # Para voltar a mandar a arte, crie a variável ARTE_PRIMEIRO_EMAIL = sim (e passe-a no workflow de envio).
            if os.getenv("ARTE_PRIMEIRO_EMAIL", "nao").strip().lower() == "sim":
                arq_arte = arte.escolher(bloco, idioma)
        try:
            mid = emailer.enviar(emailer.montar(c["email"], t["assunto"], t["corpo"], responder, idioma=idioma, arte=arq_arte))
        except smtplib.SMTPAuthenticationError as e:
            # Senha/usuário recusados: continuar só queimaria os contatos. Guarda o que já saiu e para tudo.
            estado.salvar(crm)
            raise SystemExit(f"O servidor de e-mail recusou o login ({e}). Confira SMTP_SENHA, SMTP_HOST e a senha de app.")
        except smtplib.SMTPRecipientsRefused:
            c["status"] = "invalido"                      # endereço inexistente: não adianta tentar de novo
            estado.evento(crm, "devolvido", c.get("segmento", ""))
            continue
        except Exception as e:
            c["falhas"] = c.get("falhas", 0) + 1          # falha passageira: tenta de novo nas próximas rodadas (até 3)
            print(f"Falha ao enviar para {c['id']} ({c['falhas']}/3): {e}")
            if c["falhas"] >= 3:
                c["status"] = "erro"
            continue
        c["enviados"].append({"data": estado.iso(), "tipo": tipo, "assunto": t["assunto"], "message_id": mid,
                              "idioma": idioma, **({"bloco": bloco} if bloco else {})})
        if tipo == "inicial":
            crm["iniciais_enviados"] = crm.get("iniciais_enviados", 0) + 1
            if paises.codigo_do_contato(c) == "BR":
                crm["iniciais_br"] = crm.get("iniciais_br", 0) + 1
        c["status"] = {"inicial": "enviado", "lembrete1": "lembrete1", "lembrete2": "lembrete2"}[tipo]
        enviados += 1
        estado.evento(crm, f"envio_{tipo}", c.get("segmento", ""), paises.codigo_do_contato(c))
    crm["envios_por_dia"][hoje] = ja + enviados
    crm["ultima_rodada"] = estado.iso()
    if enviados:
        crm["custos"].append({"data": estado.iso(), "servico": "Claude (e-mails)", "usd": round(0.002 * enviados, 3)})
    # Quem recebeu o último lembrete há mais de 7 dias sem responder sai da fila
    for c in crm["contatos"].values():
        if c["status"] == "lembrete2" and c["enviados"]:
            if agora - datetime.fromisoformat(c["enviados"][-1]["data"]) > timedelta(days=7):
                c["status"] = "sem_resposta"
    estado.salvar(crm)
    print(f"Enviados hoje: {ja + enviados}/{total} ({enviados} nesta rodada).")
    return enviados
