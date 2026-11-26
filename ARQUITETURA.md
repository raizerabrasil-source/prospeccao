# Arquitetura do agente de prospecção (engenharia reversa) — versão global

Documento técnico: como o agente funciona por dentro, onde ficam os dados, o que cada módulo faz, como ele alcança
todos os países e quais limites continuam. Complementa o [README.md](README.md) (uso) e o [CORRECOES.md](CORRECOES.md) (o que mudou).

## 1. Visão geral

Não há servidor. O agente é um pacote Python (`prospeccao/agente`) executado por **GitHub Actions**. O estado
(CRM) fica **criptografado num branch órfão** do próprio repositório (`prospeccao-dados`).

```
 cron-job.org ──15 min──► despertador.yml ──(minuto<15)──► respostas + envio
 cron GitHub ──► coleta-cnpj (dia 20) · coleta-google (seg) · coleta-mundo (ter) · envio (hora cheia+10) · respostas (2 h)
 manual     ──► importar (CSV) · verificar

   ┌─ coleta.py ────────┐   ┌─ importar.py ─┐
   │ CNPJ (Receita, BR) │   │ CSV c/ fonte  │         ┌──────────────┐
   │ Google Places      │──►│ filtros:      │──►CRM──►│ envio.py     │──SMTP──► contato
   │  BR e mundo        │   │ país/legal    │ (AES)   │ janela local │
   └────────────────────┘   └───────────────┘   ▲     │ 20% BR       │
                                                │     └──────┬───────┘
   respostas.py ◄──IMAP── caixa de entrada      │            │ mensagens.py ► Claude (API)
   classifica (Claude) + descadastro + aviso ───┘            │ arte.py (banner por bloco de 30)
                                                             ▼
                                   estado.py ► resumo.json / interessados.enc ► docs/painel (GitHub Pages)
```

## 2. Módulos (`prospeccao/agente/`)

| Módulo | Responsabilidade |
|---|---|
| `__main__.py` | Linha de comando: `verificar`, `coletar-google`, `coletar-mundo`, `coletar-cnpj`, `importar`, `previa`, `enviar`, `respostas`, `paises [filtro]` |
| `config.py` | Lê `empresa.json`, `marca.md` e variáveis de ambiente. Fonte única de limites, hosts, modelos, regras. `verificar()` bloqueia o envio se restar `[colchete]` |
| `estado.py` | CRM: carregar/salvar com AES-GCM (chave PBKDF2 da `PAINEL_SENHA`), poda de eventos, `resumo.json`, `interessados.enc`, push ao branch de dados |
| `coleta.py` | Fontes de contatos: Receita Federal (CNPJ, só Brasil), Google Places (Brasil e `coletar_mundo`), e-mails públicos em sites (`emails_do_site`, páginas de contato por idioma) |
| `importar.py` | Entrada por CSV. Filtros: e-mail inválido/gratuito, sem `fonte`, país desconhecido/bloqueado, restrito sem consentimento, regra de endereço de função na UE |
| `paises.py` | 249 países ISO + Kosovo: nome (multi-idioma), idioma, regime legal, fuso, janela de envio, semana útil |
| `idiomas.py` | 25 idiomas: nome para o Claude, rodapé de descadastro, palavras de saída, frases de resposta automática, RTL |
| `segmentos.py` | Segmento e idioma de cada contato; busca dos campos do segmento no `empresa.json` |
| `mensagens.py` | Prompt ao Claude (idioma do contato), modelos de reserva (pt/en), validação do assunto/corpo (sem `!`, ≤90 caracteres, sem promessa proibida) |
| `arte.py` | Escolhe o banner PNG do bloco (idioma → base → `en` → qualquer) |
| `emailer.py` | Monta MIME (texto + HTML + banner + cabeçalhos de descadastro), envia por SMTP, lê a caixa por IMAP (`BODY.PEEK`, marca como lido só ao final) |
| `fila.py` | Fila de países em pares (ver §5b): abre 2 países, segura o par seguinte até acabar a lista de envio |
| `envio.py` | Decide quem recebe o quê agora (ver §4) |
| `respostas.py` | Lê respostas, descadastra, classifica com Claude, responde, avisa a equipe |
| `claude.py` / `rede.py` | Cliente da API Anthropic e HTTP com tentativas |
| `aviso.py` | E-mail à equipe quando há interessado ou falha |

## 3. Modelo de dados (CRM)

`crm = {contatos, bloqueados, envios_por_dia, eventos, custos, buscas_google, consultas_feitas, iniciais_enviados, iniciais_br, ultima_rodada, cnpj_competencia}`

Contato: `id, email, empresa, segmento, fonte, status, criado, enviados[], respostas[], pais, idioma, consentimento, origem, falhas, bloco`.

Estados: `novo → enviado → lembrete1 → lembrete2 → sem_resposta`; saídas: `respondeu`, `interessado`, `reuniao`, `descadastrado`, `descartado`, `invalido`, `erro` (3 falhas seguidas). Contatos antigos sem `pais` são tratados como Brasil.

## 4. Fluxo de envio (`envio.executar`)

1. Aborta se `PROSPECCAO_ATIVA` ≠ sim ou a configuração tem `[colchete]`.
2. Respeita `INTERVALO_MIN_RODADA` (40 min) desde `ultima_rodada`; limite do dia (`limite_hoje`: 20 na 1ª semana, 25 na 2ª, `LIMITE_DIA`=30 depois; data em UTC).
3. Cota da rodada = `min(LOTE_RODADA, restante do dia)`.
4. Primeiro os **devidos** (lembretes 3 e 7 dias), depois **novos**, mantendo 20% Brasil (corrente) e alternando países.
5. Por contato `_pode`: política do país (bloqueado nunca; restrito só com consentimento) e **janela local** 9–17 h em dia útil local (Dom–Qui nos países do Golfo etc.).
6. Mensagem: Claude no idioma do contato; assunto validado; banner do bloco (`iniciais_enviados // 30`) só no 1º e-mail.
7. Erros: login SMTP recusado → salva e aborta (não queima contatos); destinatário recusado → `invalido`; outro erro → `falhas++`.

## 5. Alcance mundial

- **Países:** todos os 249 da ISO + Kosovo. `python -m agente paises` mostra a tabela (idioma, regime, fuso, janela aberta agora).
- **Idiomas:** 25 com texto próprio; os demais países recebem inglês comercial. Rodapé de descadastro localizado; árabe em RTL.
- **Regimes** (padrões conservadores, **não são parecer jurídico**): `bloqueado` = KP IR SY CU; `restrito` (só com `consentimento=sim`) = DE AT CH ES DK PL CZ HU CA AU NZ JP KR; `livre` = resto. UE/EEE/Reino Unido: só endereços de função (`info@`, `sales@`) salvo consentimento.
- **Horário:** cada contato só recebe na janela local (fuso do país, 9–17 h). Feriados não são tratados.
- **Coleta mundial:** `coletar-mundo` busca no Google Places por país/idioma (fila rotativa dos `mercados` do `empresa.json`, só países `livre`), com termos localizados. Para outros países use o CSV (`importar`).
- **Proporção:** 20% dos primeiros e-mails para o Brasil (contagem corrente), o resto alternado entre países.

Como ajustar: `empresa.json` (`mercados`, `paises_bloqueados`, `paises_restritos`, `paises_liberados`, `idiomas_por_pais`, `buscas_por_idioma`) ou variáveis do GitHub `PAISES_BLOQUEADOS`, `PAISES_RESTRITOS`, `PAISES_LIBERADOS`, `GENERICO_UE`, `JANELA_INICIO`, `JANELA_FIM`.

Para acrescentar um idioma: incluir em `idiomas.NOMES` e `idiomas.RODAPES`, ligar os países em `paises.IDIOMAS_DOS_PAISES` e (opcional) criar banners `bloco-NN-<idioma>.png`.

## 5b. Fila de prospecção por pares de países

1. `coletar-mundo` (diário) pergunta à fila (`fila.avancar`) em que ponto está. Sem par aberto, abre os **2 próximos países** da ordem (`empresa.json → ordem_paises`, senão `mercados`, senão os demais países de regime livre).
2. Fase **coletando**: busca no Google Maps, nos termos do idioma local, até **50 empresas com e-mail público por país** (`META_POR_PAIS`). Para quando o país chega a 50 ou as consultas acabam.
3. Fase **enviando**: o envio atende esses contatos (e os 20% do Brasil). Nenhuma coleta nova roda enquanto sobrar contato com status `novo` no par.
4. Quando o par não tem mais ninguém `novo` (ou passam `FILA_DIAS_MAX`=21 dias), ele vai para `concluidos` e o próximo par é aberto.
- Países restritos (DE, JP...) ficam fora da fila automática: entram só pelo CSV, com consentimento.
- O estado fica em `crm["fila"]` e no `resumo.json` (campo `fila`). Comando: `python -m agente fila`.
- Custo: cada par gasta cerca de 100 a 250 buscas do Google (cota `BUSCAS_GOOGLE_POR_MES`, padrão 900).

## 5c. Painel de controle (`docs/painel/index.html`)

Página estática (abra o arquivo no computador ou publique no GitHub Pages). A aba **Controle** usa a API do GitHub com um token fine-grained guardado só no navegador: liga/pausa (`PROSPECCAO_ATIVA`, `PROSPECCAO_COLETA`), define `LIMITE_DIA` (20 a 30), dispara os workflows (enviar, simular, respostas, coleta do par, verificar), lista as últimas execuções e mostra o progresso do par atual. Com o token, também lê `resumo.json` do branch de dados, então **funciona em repositório privado**.

## 6. Variáveis de configuração

| Variável | Padrão | Função |
|---|---|---|
| `ANTHROPIC_API_KEY` (segredo) | — | Geração e classificação |
| `SMTP_SENHA` (segredo) | — | Senha do e-mail (Gmail: senha de app) |
| `PAINEL_SENHA` (segredo) | — | Chave de criptografia do CRM |
| `GOOGLE_MAPS_KEY` (segredo, opcional) | — | Google Places |
| `SMTP_HOST/PORTA`, `IMAP_HOST/PORTA` | hostinger 465/993 | Gmail: smtp.gmail.com / imap.gmail.com |
| `LIMITE_DIA` | 30 | Teto diário (meta de 20 a 30) |
| `LIMITE_MIN` | 20 | Ritmo da 1ª semana |
| `META_POR_PAIS` | 50 | Empresas coletadas por país |
| `FILA_DIAS_MAX` | 21 | Prazo para um par ser dado como concluído |
| `PROSPECCAO_COLETA` | — | `sim` liga a coleta automática diária |
| `LOTE_RODADA`, `INTERVALO_MIN_RODADA` | 5, 40 | Tamanho e espaçamento das rodadas |
| `PROPORCAO_BRASIL` | 0.2 | Parte brasileira dos primeiros e-mails |
| `TAMANHO_BLOCO` | 30 | Primeiros e-mails por arte |
| `SOMENTE_EMAIL_GENERICO` | 0 | 1 = só endereços de função |
| `JANELA_INICIO/FIM` | 9 / 17 | Horário local de envio |
| `PAISES_*`, `GENERICO_UE` | ver §5 | Regime legal |
| `CNPJ_ABRANGENCIA` | nacional | `nacional`, lista de UFs ou `municipio` |
| `BUSCAS_GOOGLE_POR_MES` | 900 | Cota Google |
| `SIMULAR` | 0 | 1 = nada é enviado |
| `PROSPECCAO_ATIVA` | — | `sim` liga o envio |

## 7. Defeitos encontrados na engenharia reversa

| # | Defeito no original | Estado |
|---|---|---|
| 1 | Falha transitória de SMTP marcava o contato como `erro` para sempre | Corrigido (3 falhas) |
| 2 | Login SMTP recusado queimava o lote inteiro | Corrigido (aborta) |
| 3 | `ler_novos` marcava e-mails como lidos antes de processar: queda no meio perdia respostas | **Corrigido** (`BODY.PEEK` + `marcar_lidos` ao final) |
| 4 | Coleta Google fixa no Brasil | Corrigido (`coletar-mundo`) |
| 5 | Rótulos do painel eram do negócio-modelo | Corrigido |
| 6 | Assunto sempre sobrescrito por um fixo | Corrigido (por idioma) |
| 7 | Horário e fim de semana só do Brasil | Corrigido (janela local por país) |
| 8 | Painel público lê dados por `raw.githubusercontent.com` | **Corrigido**: com token, o painel lê pela API do GitHub (repositório privado funciona) |

## 8. Limites e riscos que continuam

- Não testado com Claude real, SMTP real nem em vários idiomas pela API; só em modo simulado. Modelos de reserva existem só em pt/en.
- Feriados locais e fusos de horário de verão por país não são tratados além do `zoneinfo`.
- Listas legais são padrões de partida: valide com advogado antes de enviar a países da UE, Reino Unido, EUA e Canadá (CAN-SPAM, GDPR/PECR, CASL).
- Reputação do remetente: Gmail pessoal tem limite (~500/dia) e entrega pior que domínio próprio com SPF/DKIM/DMARC.
- Códigos CNAE usados no Brasil (1081, 1093, 4621, 4637, 4639) devem ser conferidos.
- A coleta CNPJ nacional baixa arquivos grandes; pode levar horas.

## 9. Como estender

- **Novo segmento:** `empresa.json → segmentos` (nome, buscas, `buscas_por_idioma`, produtos).
- **Novo país no Google:** acrescente em `mercados`.
- **Nova fonte:** crie função em `coleta.py` que chame `adicionar(...)` com `fonte` e `pais`.
- **Novo canal (LinkedIn etc.):** os módulos de envio são isolados em `emailer.py`/`envio.py`.
- **Testes:** `SIMULAR=1 python -m agente verificar | importar | previa | enviar`.
