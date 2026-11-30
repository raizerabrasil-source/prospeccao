# FAT · Faturas e invoices

**O que faz:** Gera proforma, commercial invoice, packing list e fatura; envia por e-mail com PDF após aprovação.

| | |
|---|---|
| Onde vive | Painel → aba Faturas e invoices · FAT · ação fat_enviar do Apps Script |
| Usa | Cliente, produtos, NCM, dólar do dia |
| Entrega | PDFs e e-mails enviados |
| Painel | https://raizerabrasil-source.github.io/prospeccao/painel/ |

## Regras que valem sempre
- Lucro líquido de 40% em cada produto; cotação = bolsa + US$ 0,40 por contêiner; comissão de representantes 5%.
- Não prometer preço, prazo, pedido mínimo, orgânico ou certificação sem documento (`prospeccao/marca.md`).
- WhatsApp oficial: +55 13 99633-8875. E-mail da empresa: raizerabrasil@gmail.com.
- Repositório público: nunca colocar senhas, chaves ou dados pessoais sem criptografia.

## Próximas melhorias sugeridas
1. Numeração automática por ano
2. Lembrete de vencimento na Agenda

## Como evoluir este agente numa conversa própria
1. Abra o projeto **Sistema Raizera** no Claude: https://claude.ai/project/01a22a0e-5b4f-7681-8cb3-5b23da2b3abe
2. Clique em **Nova sessão em Sistema Raizera**.
3. Cole e envie:

> Vamos evoluir o agente FAT (Faturas e invoices) da Raizêra. Leia o arquivo agentes/FAT.md e o mapa agentes/AGENTES.md do repositório, me diga em 5 linhas como ele está hoje e proponha as 3 melhorias com maior impacto em vendas. Sou iniciante: explique passo a passo.

4. Dê à conversa o nome **FAT · Faturas e invoices** para achar depois.
