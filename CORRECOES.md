# Correções para exportação: café, cacau, açaí, castanha-do-pará e guaraná

Este pacote é o agente original adaptado para vender os seus produtos a compradores internacionais (80%) e brasileiros (20%).
Foi testado só em **modo simulado** (importação, prévia, envio, respostas e artes). Não foi testado com e-mail real nem com a API do Claude.

# Painel de controle, fila por pares e material oficial (última versão)

- **Reuniões:** quando o Google Agenda (ou Cal.com) confirma uma reserva, o agente guarda o dia e a hora, mostra no painel (tabela de interessados) e manda um e-mail de aviso com a data. O link do Meet fica no convite do Google Agenda.
- **Painel:** novo cartão "Reuniões e e-mail" (salva o link da agenda e configura o Gmail com um clique) e "Checklist de configuração".

- **Painel de controle** (aba "Controle" em `docs/painel/index.html`): liga/pausa os envios, define o limite diário de 20 a 30, dispara tarefas, mostra execuções e a fila de países. Precisa de um token do GitHub (instruções no próprio painel).
- **Fila por pares:** o agente trabalha com 2 países por vez, coleta 50 distribuidoras e importadores por país e só abre o par seguinte quando todos os contatos do par atual já foram contatados. Comando `python -m agente fila`.
- **Ritmo:** 20 e-mails por dia na 1ª semana, 25 na 2ª e 30 a partir da 3ª (variáveis `LIMITE_MIN` e `LIMITE_DIA`).
- **E-mails a partir da apresentação oficial:** `marca.md` e `empresa.json` trazem agora os fatos do PDF (arábica especial de Minas Gerais, robusta amazônico, cacau silvestre, castanha-do-pará, guaraná tipo 1, açaí em pó, óleos). Cada e-mail cita 1 ou 2 fatos do segmento. Não afirma orgânico, certificações, preço, prazo nem pedido mínimo.
- A lista de empresas **não vem pronta**: o agente a monta pelo Google Maps (precisa de `GOOGLE_MAPS_KEY`) ou pelo CSV. Não inventei e-mails.

# Cobertura mundial (versão global)

Esta versão alcança **todos os países** (249 ISO + Kosovo). Detalhes técnicos em [ARQUITETURA.md](ARQUITETURA.md).

- 25 idiomas com texto e rodapé de descadastro próprios; os demais países recebem inglês.
- Cada país tem regime legal padrão (bloqueado / restrito só com consentimento / livre) e janela local de envio (9–17 h, dia útil local).
- Novos comandos: `python -m agente paises [filtro]` (tabela por país) e `coletar-mundo` (Google Places por país e idioma; workflow **Prospecção - Coleta mundo**, terças).
- Envio de hora em hora, em rodadas de 5, respeitando o fuso de cada contato e o teto diário de 30.
- Respostas só são marcadas como lidas depois de processadas.
- Novas variáveis: `PAISES_BLOQUEADOS`, `PAISES_RESTRITOS`, `PAISES_LIBERADOS`, `GENERICO_UE`, `JANELA_INICIO`, `JANELA_FIM`, `LOTE_RODADA`, `INTERVALO_MIN_RODADA`, `CNPJ_ABRANGENCIA`.
- O horário "8h e 12h de Brasília" e a variável `PAISES_SOMENTE_COM_CONSENTIMENTO` descritos abaixo foram substituídos por essas regras (a variável antiga ainda funciona). Os países restritos agora são DE AT CH ES DK PL CZ HU CA AU NZ JP KR. **Não é parecer jurídico.**
- Painel: nova tabela "Países". Em repositório privado o painel do GitHub Pages não lê os dados.

## O que foi corrigido

| Problema no agente original | Correção |
|---|---|
| Tudo em português e para uma única cidade | Cada contato tem `pais` e `idioma`: Brasil = português, resto = inglês comercial. Assunto, modelos de reserva, rodapé e respostas seguem o idioma |
| A coleta (Receita/Google Maps) só acha empresas brasileiras | Novo comando `importar` lê um CSV de contatos internacionais. Os 20% do Brasil podem vir da coleta CNPJ ou do mesmo CSV |
| Envio sem proporção por região | O envio mantém 20% de empresas brasileiras e 80% internacionais; se um grupo acabar, o outro completa o lote |
| Linguagem de "ideia para a sua empresa", sem foco em venda | Texto comercial: nomeia os produtos do segmento, oferece fichas técnicas, informações de amostras e cotação, e termina com uma pergunta de sim/não. Continua proibido inventar certificação, preço, volume ou prazo |
| Sem arte | O 1º e-mail leva um banner (HTML + texto puro). A arte muda a cada bloco de 30 primeiros e-mails, em português e em inglês. Vêm 6 artes (carteira completa, café, cacau, açaí, castanha, guaraná); depois do bloco 6 o ciclo recomeça |
| Descadastro só com a palavra SAIR | Reconhece SAIR, STOP, unsubscribe e remove. Respostas em outros idiomas (espanhol, alemão, francês, italiano) são respondidas no idioma do contato |
| Horários pensados só para o Brasil | Envios às 8h e 12h de Brasília (12h e 16h em Paris/Berlim), de segunda a sexta |
| Contatos criptografados em repositório **público** | Recomendo repositório **privado** (veja "Riscos") |

Também há um workflow novo, **Prospecção - Importar contatos (CSV)**, e o painel passa a registrar país, idioma e blocos enviados.

## Como montar a base (80% exterior, 20% Brasil)

1. Copie `prospeccao/importar/modelo-contatos.csv` para `prospeccao/importar/contatos.csv` e preencha:
   `empresa, email, pais, segmento, site, fonte, consentimento`.
2. `segmento` pode ser `distribuidores_cafe_intl`, `distribuidores_alimentos_intl` ou `brasil_cafe_cacau_naturais`.
3. `fonte` é obrigatória: diga onde achou o contato (lista de expositores de feira, associação do setor, site da empresa). É o seu registro de legitimidade.
4. Boas fontes: listas de expositores e visitantes de feiras do setor (ex.: SCA Expo, Biofach, Anuga, Gulfood), diretórios de associações de torrefadores e importadores, programas de comprador da Apex-Brasil e sites das próprias empresas. Prefira endereços de função (`info@`, `sales@`, `purchasing@`).
5. Rode o workflow **Importar contatos (CSV)**. Ele descarta e-mails gratuitos (gmail etc.), linhas sem fonte, duplicados e países que exigem consentimento. No final mostra o percentual Brasil x exterior.

Eu não montei a lista de empresas: não tenho como verificar e-mails reais daqui, e endereços inventados só gerariam devolução e prejudicariam a reputação do seu domínio.

## Ritmo: 30 e-mails por dia

O aquecimento do original foi mantido, porque protege a entrega: 10 por dia na 1ª semana, 20 na 2ª e **30 por dia a partir do 15º dia**. Cada dia envia as respostas e lembretes devidos primeiro, depois contatos novos.

## Dados da Raizera (já preenchidos)

`empresa.json` e `marca.md` já trazem nome, CNPJ, endereço, site, WhatsApp, cidade (Porto Velho/RO, código da Receita 0003) e produtos, a partir do cartão CNPJ. Ficaram como proposta, para você revisar: o nome do assinante ("Assistente virtual"), `regra_promessa` e `assuntos_proibidos`. O `marca.md` só afirma o que é certo; quando tiver certificações, origem, embalagens e volumes, escreva lá para os e-mails ficarem mais fortes.

**E-mail remetente:** `raizera.sp@gmail.com` (conta do Drive conectado). Para Gmail, crie a variável `SMTP_HOST = smtp.gmail.com` e `IMAP_HOST = imap.gmail.com`, ative a verificação em duas etapas e use uma **senha de app** no segredo `SMTP_SENHA`. Com um domínio próprio (`contato@raizera.com.br`) a entrega costuma ser melhor.

## Riscos e cuidados

- **Repositório privado.** O README original manda criar repositório público para o painel. Com contatos de pessoas na UE, isso é arriscado mesmo com criptografia, porque uma senha fraca pode ser quebrada offline. Use privado. O painel público do GitHub Pages deixa de funcionar nesse caso; os números ficam no branch `prospeccao-dados`.
- **Lei de cada país.** Prospecção fria B2B é tratada de forma diferente na UE, no Reino Unido, nos EUA e no Canadá. Por padrão, **Alemanha (DE) e Áustria (AT)** só entram com `consentimento=sim` (variável `PAISES_SOMENTE_COM_CONSENTIMENTO`). Confirme com um advogado as regras dos países que você vai atingir antes de enviar. Nos EUA, o rodapé precisa do endereço físico; já está previsto no campo `rodape`.
- **Entrega.** E-mail com imagem aumenta a chance de cair no spam. Confira SPF, DKIM e DMARC do domínio, comece com o aquecimento e acompanhe devoluções. Se a taxa de spam subir, desligue as artes (apague os PNGs de `prospeccao/artes/`) e o agente envia só texto.
- **Artes.** São banners tipográficos de partida, sem logotipo. Para usar as da sua marca, substitua os PNGs mantendo os nomes (`bloco-01-pt.png`, `bloco-01-en.png`...). O script `scripts/gerar_artes.py` as recria.
- **Chaves.** `ANTHROPIC_API_KEY`, `SMTP_SENHA` e `PAINEL_SENHA` ficam só em Settings → Secrets do GitHub.

## Primeiros passos

1. Preencha os dados da empresa e envie o pacote para um repositório **privado**.
2. Cadastre os segredos e as variáveis (README, passos 5 e 6).
3. Rode **Verificar configuração**, depois **Importar contatos** com Simular marcado, depois **Enviar e-mails** com Simular marcado.
4. Só então rode a importação de verdade e crie a variável `PROSPECCAO_ATIVA = sim`.
