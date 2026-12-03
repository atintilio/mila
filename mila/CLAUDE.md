# CLAUDE.md - Mila

## Visão Geral
Orquestração de campanhas outbound (e-mail e WhatsApp) e inbound, com memória de relacionamento e CRM próprio.
- **Sellbird**: Motor de e-mail outbound (AGPL-3.0). NÃO MODIFICAR. Rodar via Docker.
- **WA-AKG**: Gateway WhatsApp (MIT). Pode modificar. Rodar via Docker.
- **Nod**: Agente de memória e relacionamento (Apache 2.0). Rodar via Docker.
- **n8n**: Orquestrador de webhooks (Sellbird/WA-AKG -> CRM/Nod).
- **CRM**: PostgreSQL (fonte da verdade).

## Regras de Ouro para Campanhas
1. **Aprovação Humana**: Nenhum e-mail ou mensagem de WhatsApp é disparado em massa sem `require_approval: true` ou revisão manual no Outbox.
2. **Anti-Ban (WA-AKG)**: Delay obrigatório de 10 a 30 segundos entre envios. Limite de 50 mensagens/dia por número para evitar banimento.
3. **Idempotência**: Todo evento de webhook deve ter um `event_id` único (UUID) para evitar duplicação no banco de dados.
4. **Licenças**: Sellbird (AGPL-3.0 - apenas binário), WA-AKG (MIT - livre), Nod (Apache 2.0 - livre).

## Fluxo de Campanha
1. Listas entram no Sellbird/WA-AKG.
2. Operador aprova o disparo.
3. Lead responde (e-mail ou WhatsApp).
4. Webhooks acionam o n8n.
5. n8n salva a interação no Postgres (CRM) e atualiza a memória do Nod.
6. Operador consulta o Nod para gerar follow-ups precisos.

## Stack e Dependências
- Node.js 20+, Python 3.11+, PostgreSQL 15+, Docker, Docker Compose.
