# ZAP · Prospecção por WhatsApp

Agente da Raizêra Agroflorestal que manda a primeira mensagem para empresas pelo WhatsApp e acompanha quem respondeu.

## Onde ele vive

| O quê | Onde |
|---|---|
| Execução | Tarefa agendada no Claude **"Prospecção WhatsApp Raizêra"**, de segunda a sexta às **9h37** (Brasília) |
| Envio | WhatsApp Web no Google Chrome do perfil **raizerabrasil@gmail.com** (Claude in Chrome) |
| Número que envia | **+55 13 99633-8875**, número oficial da Raizêra |
| Planilha de controle | Claude Sheet **"Raizêra – Prospecção WhatsApp"**, com link no painel, aba **WhatsApp · ZAP** |
| Painel | https://raizerabrasil-source.github.io/prospeccao/painel/, aba **WhatsApp · ZAP**, cartão "Prospecção diária · ZAP" |
| Regras de marca | `prospeccao/marca.md` (lista "NÃO afirme") e `prospeccao/empresa.json` |

## Planilha de controle

- **Controle**: B3 Envios ligados · B4 Pausado até · B5 Máximo de mensagens por dia (hoje 5) · B6 número que envia · B7 consultor · B8 horário
- **Contatos**: Empresa · Status · Telefone / WhatsApp · Tipo · Bairro / Cidade · Data do contato · Próximo passo · Observações
- **Envios do dia**: Empresa · Enviar · Enviado? · Mensagem · Telefone · Data · Linha em Contatos

Status possíveis: Não contatado → Mensagem enviada → Respondeu / Demo enviada / Fechou / Não quis.

## O que ele faz a cada dia

1. Lê a aba Controle. Se os envios estiverem desligados ou pausados, não envia nada.
2. Pega em ordem os contatos "Não contatado" até o limite do dia (no máximo 5), só de segunda a sexta entre 9h e 17h, esperando 2 a 4 minutos entre um envio e outro.
3. Manda a mensagem aprovada, trocando só o nome da empresa e o segmento:

   > Olá, equipe da [Empresa]! Tudo bem? Aqui é da Raizêra Agroflorestal, de Porto Velho (RO). Trabalhamos com café, amêndoas de cacau, açaí, castanha-do-pará e guaraná da Amazônia para [segmento]. Posso enviar nosso catálogo e as condições de compra? Se tiver interesse, é só responder aqui que um consultor fala com você. raizera.com.br

   O segmento é "cafeterias e torrefações" ou "empórios e lojas de produtos naturais".
4. Atualiza a planilha: Status "Mensagem enviada", data de hoje, Próximo passo "Aguardar resposta", e uma linha nova em "Envios do dia".
5. Confere as respostas. Quem respondeu vira "Respondeu", com um resumo, e Próximo passo "Consultor responder". **O ZAP não responde clientes: quem responde é o consultor.**
6. No fim, manda um resumo: enviadas, respostas, números sem WhatsApp e avisos.

## Proteção do número

- Se aparecer aviso de bloqueio, restrição ou "muitas mensagens", ele para na hora e escreve em "Pausado até" a data de hoje + 7 dias.
- Número sem WhatsApp não conta no limite: o lead fica marcado "Sem WhatsApp" e "Substituir lead".
- Leads com telefone fixo devem ser trocados por leads com WhatsApp.
- Primeira campanha: São Paulo, região de Campinas (raio de 100 km).

## Como pausar ou religar (passo a passo)

1. Abra o painel e entre na aba **WhatsApp · ZAP**.
2. Clique em **Abrir planilha de controle**.
3. Na aba **Controle**, desmarque **Envios ligados** para pausar. Marque de novo para religar.

## Outros robôs de WhatsApp no sistema

O painel também tem o **robô de atendimento**: respostas automáticas e registro de atendimentos, nas abas `wa_respostas` e `wa_atendimentos` da planilha Cadastros. Ele usa o mesmo número oficial e ainda aguarda instalação.
