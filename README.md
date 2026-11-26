# Agente de Prospecção B2B por e-mail — pacote para nova empresa

> **Painel de controle, fila por pares de países e e-mails do PDF oficial: veja o início do [CORRECOES.md](CORRECOES.md).**
>
> **Versão global (todos os países): veja [ARQUITETURA.md](ARQUITETURA.md).**
>
> **Versão adaptada para exportação (café, cacau, açaí, castanha-do-pará e guaraná): leia primeiro o [CORRECOES.md](CORRECOES.md).** Ela muda a base de contatos (CSV), os idiomas (PT/EN), a proporção 80/20 e as artes por bloco de 30 e-mails.

O agente encontra empresas da cidade escolhida e manda e-mails personalizados escritos pela IA. Também responde quem retorna e leva os interessados para uma conversa (agenda ou WhatsApp). Tudo roda sozinho no GitHub.

| Tarefa | Quando | O que faz |
|---|---|---|
| **Coleta CNPJ** | Todo dia 20 | Lê a base aberta da Receita e separa empresas ativas da cidade, nos CNAEs dos segmentos e com e-mail. MEI e e-mails de contador ficam de fora |
| **Coleta Google** (opcional) | Toda segunda | Busca empresas por bairro e termo no Google Maps e pega o e-mail público do site (dentro da cota grátis). Se não houver chave, é pulada |
| **Envio** | Dias úteis, 9h e 14h | Manda primeiro os lembretes, depois os contatos novos. Aquecimento: 10 por dia na 1ª semana, 20 na 2ª, depois até `LIMITE_DIA` |
| **Respostas** | Dias úteis, de hora em hora (8h–20h) | Classifica cada resposta (interessado, dúvida, sem interesse, sair, ausente) e responde. Também oferece a agenda ou o WhatsApp, registra reuniões marcadas e **avisa a equipe por e-mail** a cada interessado |
| **Aviso de falha** | Sempre | Se algum passo falhar, a equipe recebe um e-mail |

**Sequência de cada empresa:** 1º e-mail → lembrete após 3 dias → último lembrete após 7 dias → fim. Os lembretes continuam na mesma conversa ("Re: assunto"). Quem responde sai da sequência na hora.

**Boas práticas e LGPD já embutidas:** só e-mails corporativos de fontes públicas, rodapé com CNPJ e opção "responda SAIR", cabeçalho de descadastro, lista de bloqueio permanente, contatos criptografados com `PAINEL_SENHA` e nenhum envio no fim de semana.

**Segurança:** enquanto `empresa.json` ou `marca.md` tiverem algum **[colchete]**, o agente não envia nada.

---

## Passo a passo da instalação

> ⚠️ Nunca cole senhas, tokens ou chaves em arquivos do repositório ou no chat. O único lugar deles é em **Settings → Secrets** do GitHub.

### 1. Criar o repositório
No GitHub da empresa, clique em **New repository** e marque **Public**. O painel lê os números públicos, e os contatos ficam criptografados. Depois envie todos os arquivos desta pasta, mantendo a estrutura.

### 2. Preencher os dados da empresa (o mais importante)
- **`prospeccao/empresa.json`**:
  - nome, o que vende, benefício central, o que pedir a quem se interessa e como chamar a proposta;
  - regras de promessa, cidade, UF e **código do município na Receita (TOM)**;
  - bairros, site, WhatsApp, link da agenda, nome do assistente virtual, e-mail, assunto do 1º e-mail e rodapé com CNPJ;
  - **segmentos**: para cada público, o nome, os termos de busca, os prefixos de CNAE e o "ângulo" (por que esse público precisa da empresa).
- **`prospeccao/marca.md`**: quem é a empresa, tom de voz, regras e perguntas frequentes.

O código TOM do município não é o código do IBGE. Ele aparece na tabela de municípios da própria base de CNPJ da Receita. Exemplos: São Paulo = 7107, Campinas = 6291.

### 3. Caixa de e-mail no domínio da empresa
Crie uma caixa como `comercial@empresa.com.br`. Hostinger, Google Workspace e similares servem. Confira se **SPF, DKIM e DMARC** estão ativos no DNS, para não cair no spam. As respostas dos clientes chegam nessa caixa.

### 4. Link da agenda (opcional)
Use a **Agenda de horários do Google Agenda** ou o **cal.com**: copie o link de reserva para `link_agenda`. Configure a confirmação para chegar na caixa do passo 3: assim o agente conta as reuniões marcadas.

### 5. Chaves
- **Claude:** em **console.anthropic.com**, adicione créditos em **Billing** e crie a chave em **API Keys**. Essa é a **ANTHROPIC_API_KEY**.
- **Google Maps (opcional):** em **console.cloud.google.com**, ative a **Places API (New)** e crie uma chave restrita a ela. Crie também um alerta de orçamento de US$ 1.

### 6. Guardar no GitHub
No repositório, abra **Settings → Secrets and variables → Actions**.

**Secrets:**
| Nome | Valor |
|---|---|
| `ANTHROPIC_API_KEY` | chave do Claude |
| `SMTP_SENHA` | senha da caixa de e-mail do passo 3 |
| `PAINEL_SENHA` | uma senha inventada, para abrir os contatos no painel |
| `GOOGLE_MAPS_KEY` | chave do Google (opcional) |

**Variables:**
| Nome | Valor |
|---|---|
| `EMAIL_REMETENTE` | a caixa do passo 3 (se vazio, usa o `email_remetente` do empresa.json) |
| `SMTP_HOST` / `IMAP_HOST` | só se não for Hostinger (ex.: `smtp.gmail.com` / `imap.gmail.com`) |
| `LIMITE_DIA` | teto de e-mails por dia depois do aquecimento (padrão 30) |
| `ALERTA_EMAIL` | quem recebe os avisos de interessados e falhas (se vazio, a própria caixa) |
| `NOME_AGENTE` | nome que aparece nos e-mails de aviso (ex.: `Agente ACME`) |

### 7. Painel de resultados
Em **Settings → Pages**, configure **Deploy from a branch**, **Branch: `main`** e a pasta **`/docs`**. O painel fica em `https://USUARIO.github.io/REPOSITORIO/painel/`, na aba Prospecção, e mostra o funil, os envios por dia e os eventos.

### 8. Testar
Rode **Actions → Prospecção - Verificar configuração → Run workflow**, com Simular desmarcado. Tudo deve aparecer com ✅, inclusive "Dados da empresa: preenchidos". Depois rode **Prospecção - Enviar e-mails** com **Simular** marcado e confira os textos no registro.

### 9. Despertador (horários pontuais)
O agendador do GitHub costuma atrasar horas, por isso o **cron-job.org** (grátis) chama o workflow `despertador.yml` a cada 15 minutos:
1. No GitHub, abra **Settings (da conta) → Developer settings → Fine-grained tokens → Generate new token**. Dê acesso **só a este repositório**, com a permissão **Actions: Read and write**.
2. No cron-job.org, crie uma tarefa **a cada 15 minutos** com:
   - URL: `https://api.github.com/repos/USUARIO/REPOSITORIO/actions/workflows/despertador.yml/dispatches`
   - Método **POST** e corpo `{"ref":"main"}`
   - Cabeçalhos: `Authorization: Bearer SEU_TOKEN`, `Accept: application/vnd.github+json`, `X-GitHub-Api-Version: 2022-11-28`
3. Se o cron-job.org mostrar 403, falta permissão no token. Se mostrar 401, o token está errado ou expirou.

### 10. Ligar
Em **Variables**:
- `PROSPECCAO_COLETA` = `sim` liga as coletas automáticas. Para encher a base na hora, rode **Prospecção - Coletar contatos (base CNPJ)** manualmente.
- `PROSPECCAO_ATIVA` = `sim` liga os envios e as respostas. Para pausar, apague a variável.

---

**Custos:** Claude ≈ US$ 3 por mês com 30 e-mails por dia. O Google fica dentro da cota grátis, e a caixa de e-mail já é paga.
