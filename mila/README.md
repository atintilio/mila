# Mila

Orquestração de campanhas outbound (e-mail e WhatsApp) e inbound, com memória de relacionamento e CRM próprio.
As regras de negócio e de segurança estão em [`CLAUDE.md`](./CLAUDE.md).

## Estrutura

```
mila/
├── docker-compose.prod.yml          # stack: postgres, n8n, nod, sellbird, wa-akg
├── .env.example                     # modelo de variáveis (copiar para .env)
├── crm-infra/
│   ├── initdb/00-create-databases.sh  # cria os bancos n8n, nod e wa_akg
│   └── migrations/001_crm_schema.sql  # companies, people, interactions, wa_sessions
├── n8n-workflows/mila-flow.json   # ingestão de respostas (Sellbird e WA-AKG)
├── gateway/                         # gateway Node.js leve (substituto do n8n)
├── scripts/deploy-vps.sh            # provisiona a VPS Ubuntu 22.04 e sobe a stack
├── sellbird/, wa-akg/, nod/         # o código upstream é clonado aqui pelo deploy (gitignored)
```

## Deploy na VPS

1. Aponte os DNS de `N8N_DOMAIN` e `WAAKG_DOMAIN` para o IP da VPS.
2. Envie a pasta para o servidor:
   ```bash
   rsync -avz --exclude '.git' ./mila/ user@SEU_IP_VPS:/opt/mila/
   ```
3. No servidor, preencha o `.env` (o script cria a partir do `.env.example` e gera os segredos):
   ```bash
   cd /opt/mila
   cp .env.example .env   # opcional: o deploy também cria
   nano .env              # N8N_DOMAIN, WAAKG_DOMAIN, LETSENCRYPT_EMAIL, *_REPO_URL
   ```
4. Execute o deploy:
   ```bash
   sudo bash scripts/deploy-vps.sh
   ```
5. Para acessar o painel do Sellbird (nunca exposto publicamente):
   ```bash
   ssh -L 5555:localhost:5555 user@SEU_IP_VPS
   # depois acesse http://localhost:5555
   ```

### Como a segurança está montada

- Portas da stack publicadas só em `127.0.0.1`. Externamente, apenas Nginx (80/443) e SSH (22) respondem.
- UFW liberando somente 22, 80 e 443.
- Certificados TLS via Let's Encrypt.
- Webhooks protegidos: Sellbird pelo header `x-webhook-secret` (`WEBHOOK_SHARED_SECRET`); WA-AKG por assinatura HMAC-SHA256 (`WA_AKG_WEBHOOK_SECRET`).
- `event_id` obrigatório e idempotente: a mesma resposta nunca entra duas vezes no CRM.
- Nenhum workflow dispara mensagens. Os envios ficam no Outbox do Sellbird/WA-AKG com aprovação humana.

## Fluxo de ingestão (gateway Node.js)

Dois pipelines independentes (`Sellbird` e `WA-AKG`), cada um com:

1. **Webhook** em `/webhook/sellbird` ou `/webhook/wa-akg`, modo `lastLorene`. Assim, se algo falhar, o emissor recebe erro e pode reenviar.
2. **Normalizar**: valida o segredo, garante `event_id` (UUID) e extrai `channel`, `content`, `company_domain`, contato e `account_key`.
3. **CRM interação**: uma única query que resolve empresa e pessoa, grava em `interactions` com `ON CONFLICT (event_id) DO NOTHING`.
4. **Loren memória**: `POST {LOREN_API_URL}/api/memory/{account_key}/notes`, com retry (3 tentativas). A nota usa `source_event_id` para deduplicação.

O gateway em `gateway/` mantém os dois endpoints e executa a mesma normalização, idempotência e chamada à Loren sem depender do runtime do n8n. O workflow JSON permanece versionado como referência e fallback.

Para testar o gateway localmente:

```bash
cd gateway
npm install
npm test
```

## Pontos a confirmar antes do go-live

Estes itens foram assumidos ao montar a stack e **não foram verificados nos repositórios upstream**:

- [x] **WA-AKG**: variáveis conferidas no `.env.example` do upstream (`AUTH_SECRET`, `DATABASE_URL` MySQL, `PORT=3000`, `BASE_URL`, `ADMIN_EMAIL`/`ADMIN_PASSWORD`). Ele usa **MySQL**, por isso o compose tem um serviço `mysql`.
- [ ] **Sellbird**: conferir os nomes de variáveis (`PORT`, `DATABASE_PATH`, `ADMIN_PASSWORD`, `EVENTS_WEBHOOK_URL`, `WEBHOOK_SECRET`) com o README do projeto upstream.
- [x] **Loren**: rota, autenticação Bearer e deduplicação por `source_event_id` estão implementadas em `loren/src/server.js` e cobertas pelos testes de integração.
- [ ] **Sellbird**: formato real do `reply.received` e header `x-webhook-secret` ainda não conferidos no upstream.
- [x] **WA-AKG (webhook)**: o upstream envia envelope `{event, sessionId, timestamp, data}` assinado com HMAC-SHA256 no header `X-Webhook-Signature`. Testado: assinatura válida grava, assinatura inválida ou ausente é rejeitada, grupos são ignorados.
  - Configuração no painel do WA-AKG, em cada sessão: criar um webhook com URL `https://<N8N_DOMAIN>/webhook/wa-akg` e o mesmo valor de `WA_AKG_WEBHOOK_SECRET` no campo *secret*.
- [x] **Anti-ban (regra 2 do `CLAUDE.md`)**: aplicado por patch no WA-AKG (`wa-akg/patches/0001-mila-policy.patch`), **sempre ativo, independente do painel**:
  - pausa aleatória de **10 a 30 s** entre envios de cada sessão (o segundo envio espera, o primeiro é imediato);
  - teto de **50 mensagens por dia** por sessão (número), no dia civil de `TZ`. Ao atingir o teto, o envio é **recusado com erro**, não adiado para o dia seguinte.
  - As opções de anti-spam do painel do WA-AKG deixam de ter efeito para esses limites.
  - Testado contra MySQL: teto recusa o 51º envio, pausa de 25,6 s entre dois envios concorrentes, contador correto.
  - Limitação: a reserva conta a tentativa de envio, mesmo que o WhatsApp recuse depois.
- [x] **Contrato da API do Loren**: o workflow usa `POST /api/memory/{account_key}/notes` com `Authorization: Bearer` e `source_event_id`; a Loren deduplica esse campo no banco.
- [x] **Versão do n8n**: fixada em `n8nio/n8n:1.121.0` por padrão; pode ser alterada conscientemente em `N8N_IMAGE`.
- [ ] **Trade-off**: `N8N_BLOCK_ENV_ACCESS_IN_NODE=false` permite que os Code nodes leiam os segredos via `$env`. Quem tiver acesso de edição no n8n consegue ver esses valores. Restrinja o acesso ao painel.
- [ ] **Sellbird** é AGPL-3.0: rodar sem modificações. Se modificar, as obrigações de publicação de código passam a valer.

## WA-AKG: build e patch

- O código do upstream é clonado em `wa-akg/app` e o patch `wa-akg/patches/0001-mila-policy.patch` é aplicado pelo deploy (reset antes de cada atualização, para o apply ser repetível).
- O patch altera: `antispam.ts` (política anti-ban), `prisma/schema.prisma` (tabela `SendQuota`) e `Dockerfile` (argumentos de build `NEXT_PUBLIC_*`).
- As URLs públicas (`NEXT_PUBLIC_APP_URL`, `NEXT_PUBLIC_API_URL`) vêm de `WAAKG_DOMAIN` via `build.args` do compose. Se o domínio mudar, reconstruir: `docker compose build --no-cache wa-akg`.
- Limitação conhecida: o bundle do cliente ainda contém um fallback `http://localhost:3000/api/auth` de uma dependência. O login precisa ser testado pelo domínio público antes do go-live.

## Migrações do CRM

O schema é aplicado automaticamente apenas no **primeiro start** do Postgres (volume vazio). Para evoluções, criar `crm-infra/migrations/002_*.sql` e aplicar manualmente:

```bash
docker compose -f docker-compose.prod.yml exec -T postgres psql -U "$POSTGRES_USER" -d crm -f - < crm-infra/migrations/002_xxx.sql
```

## Site, login e painel (serviço `web`)

O serviço `web` (`auth/`) serve a landing (`web/`), o login (`/login.html`), o painel (`/painel.html`) e a API `/api/*` na mesma origem, na porta `127.0.0.1:4100`. No Nginx, aponte o domínio do site para essa porta.

- **Primeiro acesso:** sem nenhum usuário, o login oferece "Enviar convite ao master". O link vai para `MASTER_EMAIL` (definido só no `.env`), é de uso único e vale 24 h. Quem abre o link define nome e senha e vira o master.
- **Papéis:** o master convida super admins e usuários, define papéis e status. O super admin convida e gerencia só contas de usuário. Ninguém exclui o master nem altera papel, status ou e-mail dele; um trigger no banco também impede isso.
- **Senhas e sessões:** scrypt com sal por usuário; mínimo de 12 caracteres, sem o e-mail e fora da lista de senhas comuns. A sessão fica num cookie `HttpOnly` + `SameSite=Strict` (+ `Secure` com HTTPS) por 12 h, e só o hash do token vai para o banco. Após 5 erros por e-mail e IP, o login bloqueia por 15 min. "Esqueci a senha" gera um link de 30 min e encerra as outras sessões.
- **E-mail:** Microsoft 365 (`MS_TENANT_ID`, `MS_CLIENT_ID`, `MS_CLIENT_SECRET`, `MS_GRAPH_USER_ID` = caixa remetente) tem prioridade; senão `SMTP_URL` + `MAIL_FROM`. Sem provedor ou com falha no envio, o link aparece só no log do serviço.
- **Banco existente:** aplique `crm-infra/migrations/003_auth.sql` (veja o comando acima). Em volume novo, ele roda sozinho.
- **Testes:** `cd auth && npm test`.
