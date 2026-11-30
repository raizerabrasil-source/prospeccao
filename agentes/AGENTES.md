# Agentes da Raizêra: mapa do sistema

Sistema central: painel https://raizerabrasil-source.github.io/prospeccao/painel/ (criptografado; pede senha a cada acesso) + planilha **Cadastros** no Google Drive (Apps Script "Raizera - Planilhas de vendas") + este repositório.

| Robô | O que faz | Onde roda |
|---|---|---|
| **LIA** | Prospecção B2B por e-mail no mundo todo | `prospeccao/agente/` · workflows `prospeccao-*.yml` |
| **ZAP** | Prospecção diária por WhatsApp (+55 13 99633-8875) e atendimento | Tarefa agendada no Claude, seg a sex 9h37 · ver [ZAP.md](ZAP.md) |
| **PLA** | Plano de ação com agenda de tarefas datadas (curto, médio e longo prazo) | `estrategia.py` · `estrategia.yml` (segundas) |
| **SEO** | Captação de leads e SEO do site | `estrategia.py` |
| **AMA** | Analista financeira: DRE, fluxo de caixa e alertas | `financeiro.py` · `financeiro.yml` |
| **FIX** | Vigia de erros: repete e diagnostica falhas | `vigia.py` · `vigia.yml` |
| **SEG** | Revisão de segurança | `seguranca.py` · `seguranca.yml` |
| **OPS** | Operações, fornecedores e private label | `operacoes.py` · `operacoes.yml` |
| **VAI** | Logística e fretes | `logistica.py` · `logistica.yml` |
| **CAD · GEO · BOL · REP · DOC · FAT · FIS · LEX · VOZ · MKT** | Cadastros, pontos de venda, cotações, representantes, documentos, faturas e invoices, notas fiscais, jurídico, redes sociais e campanhas | Abas do painel + planilha Cadastros |

## Regras da empresa (valem para todos)

- Lucro líquido de **40%** em cada produto.
- Cotação = preço da bolsa + **US$ 0,40**, por contêiner de 20 ou 40 pés.
- Comissão de representantes: **5%**.
- Nunca prometer preço, prazo, pedido mínimo, orgânico ou certificações (ver `prospeccao/marca.md`).
- Repositório público: nada de senhas, chaves ou dados pessoais sem criptografia.
