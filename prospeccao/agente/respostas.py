"""Lê a caixa de entrada: classifica respostas, responde, descadastra, detecta e-mails devolvidos e reuniões marcadas."""
import json
import re

from . import aviso, claude, config, emailer, estado, idiomas, paises
from .segmentos import idioma_do_contato

_E = config.EMPRESA
SISTEMA = f"""You handle the replies to the B2B sales e-mails of {config.NOME} ({config.SEGMENTO}; benefit: {config.por_idioma(_E.get("beneficio_central", ""), "en")}).

For each received e-mail, classify it and, when appropriate, write the reply. Write the reply in the SAME language as the
received e-mail (Portuguese, English, Spanish, German, French or Italian; any other language: English). Up to 80 words, warm and
professional, no signature (it is added automatically):

- "interessado": wants to know more, asked for specs, samples, a quotation or how it works with interest.
  Reply: thank them, briefly acknowledge what they already told you, and ask ONLY for the items of [{config.por_idioma(_E.get("o_que_pedir", "the information needed"), "en")} / {config.por_idioma(_E.get("o_que_pedir", ""), "pt")}] that the received e-mail did NOT already give
  (never ask again for products, volume, destination or anything they already stated; if nothing is missing, ask nothing) to prepare
  [{config.por_idioma(_E.get("proposta", "the proposal"), "en")} / {config.por_idioma(_E.get("proposta", ""), "pt")}] and offer the paths:
  {"book a quick call at " + config.LINK_AGENDA if config.LINK_AGENDA else "schedule a quick call"} or WhatsApp {config.WHATSAPP}.
- "pergunta": asked a specific question. Answer with facts from the brand guide and invite them to receive the specs/quotation.
- "nao_interessado": not interested now. Reply: thank them in one sentence, do not insist.
- "descadastro": asked to stop/unsubscribe/remove (SAIR, STOP, unsubscribe, remove me...). Reply: confirm in one sentence that we will not write again.
- "ausente": automatic out-of-office reply. No reply.
- "outro": anything that needs a person (complaint, off-topic). No reply.

E-mails are signed by "{config.ASSISTENTE}", the virtual assistant of {config.NOME}. If asked whether you are a robot, AI or person,
answer honestly that you are the virtual assistant of {config.NOME} and that a team consultant takes over the conversation.
Never discuss by e-mail: {_E.get("assuntos_proibidos", "contract, penalties or exclusivity")}. If asked, say the consultant explains everything
in the conversation and invite them to schedule it. {_E.get("regra_promessa", "Never promise exact prices")}. Never ask for personal data beyond what is needed.

Brand guide:
{config.MARCA[:2000]}

Also return the language code of the reply you wrote in the field "idioma" (for example "en", "de", "pt", "es", "ja"); use "en" if there is no reply.

Answer ONLY with JSON."""

DESCADASTRO_RE = idiomas.DESCADASTRO_RE      # "sair", "stop", "baja", "abmelden", "停止"... (idiomas.py)

BOUNCE_DE = ("mailer-daemon", "postmaster", "mail delivery", "mailerdaemon")


def _indices(crm: dict):
    por_email, por_mid = {}, {}
    for c in crm["contatos"].values():
        if c.get("email"):
            por_email[c["email"]] = c
        for e in c.get("enviados", []):
            por_mid[e.get("message_id", "")] = c
    return por_email, por_mid


def executar() -> None:
    config.exigir("EMAIL_REMETENTE", "SMTP_SENHA", "ANTHROPIC_API_KEY", "PAINEL_SENHA")
    crm = estado.carregar()
    quentes = []
    por_email, por_mid = _indices(crm)
    entrada = emailer.ler_novos()
    if not entrada:
        print("Nenhum e-mail novo.")
        return
    pendentes = []
    reunioes = []          # avisos de reunião marcada: "Empresa: quando"
    mudou = False
    for m in entrada:
        texto_baixo = (m["assunto"] + " " + m["texto"]).lower()
        # 1) E-mail devolvido (endereço inexistente)
        if any(b in m["de"] or b in m.get("nome", "").lower() for b in BOUNCE_DE):
            for end in re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", m["texto"]):
                c = por_email.get(end.lower())
                if c and c["status"] in estado.STATUS_ATIVOS:
                    c["status"] = "invalido"
                    estado.evento(crm, "devolvido", c.get("segmento", ""))
                    mudou = True
            continue
        # 2) Confirmação de reunião vinda da agenda (Google Agenda / Cal.com)
        if any(p in m["assunto"].lower() for p in config.PALAVRAS_RESERVA):
            for end in re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", m["texto"] + " " + m["assunto"]):
                c = por_email.get(end.lower())
                if c:
                    c["status"] = "reuniao"
                    c["reuniao"] = {"quando": m["assunto"][:160], "detalhe": " ".join(m["texto"].split())[:500], "registrado": estado.iso()}
                    c.setdefault("respostas", []).append({"data": estado.iso(), "classe": "reuniao",
                                                          "resumo": "Reunião marcada: " + m["assunto"][:140]})
                    estado.evento(crm, "reuniao", c.get("segmento", ""), paises.nome(paises.codigo_do_contato(c)))  # sem nomes: o resumo é público
                    reunioes.append(f"{c.get('empresa') or end} ({end}), {paises.nome(paises.codigo_do_contato(c))}: {m['assunto'][:160]}")
                    mudou = True
                    break
            else:
                estado.evento(crm, "reuniao", "", "reserva de contato fora da base")
                reunioes.append(f"(contato fora da base): {m['assunto'][:160]}")
                mudou = True
            continue
        # 3) Resposta de um contato da base
        c = por_mid.get(m.get("in_reply_to", "")) or por_email.get(m["de"])
        if not c:
            continue   # e-mail que não é da prospecção: fica para você na caixa de entrada
        if m.get("auto") or any(x in texto_baixo for x in idiomas.RESPOSTA_AUTOMATICA):
            estado.evento(crm, "ausente", c.get("segmento", ""))
            mudou = True
            continue
        pendentes.append((c, m))

    if pendentes:
        itens = [{"n": i, "empresa": c.get("empresa", ""), "pais": c.get("pais", "BR"), "assunto": m["assunto"], "texto": m["texto"][:1500]}
                 for i, (c, m) in enumerate(pendentes)]
        sim = {"respostas": [{"n": i, "classe": "descadastro" if idiomas.DESCADASTRO_RE.fullmatch(m["texto"].strip().lower() or "x") else "interessado",
                              "resumo": m["texto"][:80], "resposta": "Obrigado pelo retorno! Posso te mandar uma proposta?"}
                             for i, (c, m) in enumerate(pendentes)]}
        decisoes = {d["n"]: d for d in claude.perguntar_json(
            SISTEMA, "E-mails recebidos:\n" + json.dumps(itens, ensure_ascii=False, indent=1)
            + '\n\nDevolva {"respostas": [{"n": 0, "classe": "...", "resumo": "uma frase", "resposta": "texto ou vazio", "idioma": "código do idioma da resposta"}]}',
            modelo=config.MODELO_RAPIDO, simulado=sim).get("respostas", [])}
        for i, (c, m) in enumerate(pendentes):
            d = decisoes.get(i, {"classe": "outro", "resumo": "", "resposta": ""})
            classe = d.get("classe", "outro")
            c.setdefault("respostas", []).append({"data": estado.iso(), "classe": classe,
                                                  "resumo": d.get("resumo", "")[:200], "texto": m["texto"][:600]})
            if classe == "descadastro" or DESCADASTRO_RE.fullmatch(m["texto"].strip().lower() or "x"):
                classe = "descadastro"
                c["status"] = "descadastrado"
                crm["bloqueados"].append(c["email"])
            elif classe == "nao_interessado":
                c["status"] = "descartado"
            elif classe in ("interessado", "pergunta"):
                c["status"] = "interessado"
                quentes.append(f"{c.get('empresa') or m['de']} ({m['de']}) — {classe}: {d.get('resumo', '')[:160]}")
            else:
                c["status"] = "respondeu"
            resposta = (d.get("resposta") or "").strip()
            if resposta and classe in ("interessado", "pergunta", "nao_interessado", "descadastro"):
                assunto = m["assunto"] if m["assunto"].lower().startswith("re:") else "Re: " + m["assunto"]
                try:
                    mid = emailer.enviar(emailer.montar(m["de"], assunto, resposta,
                                                        {"message_id": m["message_id"], "references": m.get("references", "")},
                                                        idioma=(d.get("idioma") if idiomas.conhecido(d.get("idioma")) else idioma_do_contato(c)),
                                                        descadastro=False))   # resposta a quem nos escreveu: sem o aviso de descadastro
                    c["enviados"].append({"data": estado.iso(), "tipo": f"resposta_{classe}", "assunto": assunto, "message_id": mid})
                except Exception as e:
                    print(f"Falha ao responder {c['id']}: {e}")
            estado.evento(crm, f"resposta_{classe}", c.get("segmento", ""))
            mudou = True
        crm["custos"].append({"data": estado.iso(), "servico": "Claude (respostas)", "usd": round(0.003 * len(pendentes), 3)})
    if mudou:
        if reunioes:
            aviso.enviar(f"Reunião marcada: {len(reunioes)} nova(s)",
                         "Reuniões marcadas pela agenda (dia e hora na linha de cada uma; o link do Google Meet está no convite do Google Agenda):\n\n- "
                         + "\n- ".join(reunioes) + "\n\nConfira também o Google Agenda da conta do agente.")
        if quentes:
            aviso.enviar(f"{len(quentes)} empresa(s) respondeu(ram) com interesse",
                         "Respostas com interesse na prospecção por e-mail:\n\n- " + "\n- ".join(quentes)
                         + "\n\nO agente já respondeu e ofereceu a agenda. Vale um contato pessoal hoje.")
        estado.salvar(crm)
    emailer.marcar_lidos([m["uid"] for m in entrada if m.get("uid")])    # só agora: se algo falhou acima, tudo é relido na próxima rodada
    print(f"Processados: {len(entrada)} e-mails ({len(pendentes)} respostas de contatos).")
