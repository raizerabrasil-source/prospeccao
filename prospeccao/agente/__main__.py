"""Uso:  python -m agente coletar-google | coletar-mundo | coletar-cnpj | importar ARQUIVO.csv | enviar | respostas | previa | paises [FILTRO] | verificar
Coloque SIMULAR=1 para testar sem enviar e-mails nem gastar cota.
"""
import os
import sys

from . import config


def verificar() -> None:
    print(f"Empresa: {config.NOME} — {config.SEGMENTO}")
    pend = config.campos_pendentes()
    print("Dados da empresa: " + ("preenchidos ✅" if not pend else "FALTA PREENCHER ❌ " + ", ".join(pend)))
    print(f"Cidade: {config.CIDADE}/{config.UF} (código Receita {config.MUNICIPIO_RECEITA}) | coleta CNPJ: {config.CNPJ_ABRANGENCIA}")
    from . import paises
    tab = paises.tabela()
    n = lambda p: sum(1 for t in tab if t["politica"] == p)
    print(f"Cobertura: {len(tab)} países — {n('livre')} liberados, {n('restrito')} só com consentimento, {n('bloqueado')} bloqueados | "
          f"janela de envio {paises.JANELA_INICIO}h–{paises.JANELA_FIM}h local | países abertos agora: {sum(1 for t in tab if t['aberta_agora'])}")
    for n in ("GOOGLE_MAPS_KEY", "ANTHROPIC_API_KEY", "PAINEL_SENHA", "EMAIL_REMETENTE", "SMTP_SENHA", "LINK_AGENDA"):
        print(f"{n}: {'ok ✅' if (os.getenv(n) or getattr(config, n, '')) else 'FALTANDO ❌'}")
    if config.SMTP_SENHA and config.EMAIL_REMETENTE:
        import imaplib
        import smtplib
        import ssl
        try:
            with smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORTA, context=ssl.create_default_context(), timeout=30) as s:
                s.login(config.SMTP_USUARIO, config.SMTP_SENHA)
            print("Envio (SMTP): conectado ✅")
        except Exception as e:
            print(f"Envio (SMTP): FALHOU ❌ {e}")
        try:
            with imaplib.IMAP4_SSL(config.IMAP_HOST, config.IMAP_PORTA) as im:
                im.login(config.SMTP_USUARIO, config.SMTP_SENHA)
            print("Leitura (IMAP): conectado ✅")
        except Exception as e:
            print(f"Leitura (IMAP): FALHOU ❌ {e}")
    if config.GOOGLE_MAPS_KEY:
        from .coleta import _buscar_google
        try:
            r = _buscar_google(f"padaria em {config.CIDADE} {config.UF}")
            print(f"Google Maps: ok ✅ ({len(r)} resultados no teste — conta 1 busca da cota)")
        except Exception as e:
            print(f"Google Maps: FALHOU ❌ {e}")


def main() -> None:
    tarefa = sys.argv[1] if len(sys.argv) > 1 else ""
    if tarefa == "verificar":
        verificar()
        return
    from . import estado
    if tarefa == "coletar-google":
        if not config.GOOGLE_MAPS_KEY and not config.SIMULAR:
            print("Coleta pelo Google pulada: o segredo GOOGLE_MAPS_KEY ainda não foi cadastrado. "
                  "A base da Receita (coleta CNPJ) continua abastecendo os contatos.")
            return
        from . import coleta
        crm = estado.carregar()
        coleta.coletar_google(crm)
        estado.salvar(crm)
    elif tarefa == "coletar-mundo":
        if not config.GOOGLE_MAPS_KEY and not config.SIMULAR:
            print("Coleta mundial pulada: o segredo GOOGLE_MAPS_KEY ainda não foi cadastrado. "
                  "Importe contatos de outros países pelo CSV (workflow Importar contatos).")
            return
        from . import coleta
        crm = estado.carregar()
        coleta.coletar_mundo(crm)
        estado.salvar(crm)
    elif tarefa == "fila":
        from . import fila, paises
        crm = estado.carregar()
        r = fila.resumo(crm)
        print(f"Fase: {r['fase']} | par atual: {' + '.join(paises.nome(c) for c in r['par']) or '(nenhum)'} | pendentes de envio: {r['pendentes_envio']}")
        for cod, d in r["por_pais"].items():
            print(f"  {paises.nome(cod):<28} coletados {d['coletados']}/{d['meta']} · enviados {d['enviados']} · aguardando {d['pendentes']}")
        print("Concluídos:", ", ".join(r["concluidos"]) or "-", "| Próximos:", ", ".join(r["proximos"]))
    elif tarefa == "paises":
        from . import paises
        filtro = " ".join(sys.argv[2:]).lower()
        print(f"{'COD':<4}{'PAÍS':<34}{'IDIOMA':<7}{'REGIME':<11}{'FUSO':<30}ABERTO AGORA")
        for t in paises.tabela():
            if filtro and filtro not in (t["codigo"] + " " + t["nome"] + " " + t["politica"] + " " + t["idioma"]).lower():
                continue
            print(f"{t['codigo']:<4}{t['nome'][:32]:<34}{t['idioma']:<7}{t['politica']:<11}{t['fuso']:<30}{'sim' if t['aberta_agora'] else '-'}")
    elif tarefa == "coletar-cnpj":
        from . import coleta
        crm = estado.carregar()
        coleta.coletar_cnpj(crm)
        estado.salvar(crm)
    elif tarefa == "enviar":
        from . import envio
        envio.executar()
    elif tarefa == "importar":
        from . import importar
        importar.executar(sys.argv[2] if len(sys.argv) > 2 else "importar/contatos.csv")
    elif tarefa == "previa":
        # Mostra como ficariam os primeiros e-mails (1 por segmento). Não envia nada e não altera os dados.
        from . import arte, emailer, envio, mensagens
        from .segmentos import idioma_do_contato
        crm = estado.carregar()
        lote = envio._novos(crm, 10, janela=False)       # a prévia ignora o horário local: mostra um e-mail de cada mercado
        print(f"Contatos na fila: {sum(1 for c in crm['contatos'].values() if c['status'] == 'novo')}\n")
        for (c, tipo), t in zip(lote, mensagens.escrever(lote)):
            idi = idioma_do_contato(c)
            usado = t.get("idioma_usado", idi)
            msg = emailer.montar("(destinatário oculto)", t["assunto"], t["corpo"], idioma=usado,
                                 arte=arte.escolher(arte.bloco_de(crm.get("iniciais_enviados", 0)), usado))
            print("=" * 70)
            print(f"Segmento: {c.get('segmento')} | Empresa: {c.get('empresa')} | País: {c.get('pais', 'BR')} | Idioma: {t.get('idioma_usado', idi)}")
            print(f"De: {msg['From']}\nAssunto: {msg['Subject']}\n")
            print(msg.get_body(("plain",)).get_content())
            print("[arte anexada no HTML: " + ("sim" if msg.get_body(("html",)) is not None else "não") + "]")
    elif tarefa == "respostas":
        from . import respostas
        respostas.executar()
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
