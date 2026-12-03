# Mila — Motor Inteligente de Leads

## Stack VPS e landing page

A pasta [`mila/`](mila/README.md) contém o projeto importado de
`atintilio/2sell`, commit `15fd1dc`: stack Docker (n8n, PostgreSQL, MySQL,
Loren, Sellbird e WA-AKG), workflow de ingestão, testes da Loren e landing
page em [`mila/web/`](mila/web/index.html).

Essa stack é uma implementação separada da aplicação Python/SQLite na raiz,
preservada abaixo. A importação não executa deploy nem migra dados entre as
versões. A integração do Sellbird e a configuração de produção ainda precisam
ser verificadas antes do deploy. Código upstream e credenciais não fazem
parte desta importação; consulte o runbook da stack.

Camada de relacionamento e CRM para prospecção: recebe respostas do **Sellbird**
(e-mail) e do **WA-AKG** (WhatsApp), unifica a pessoa, guarda o histórico e coloca
um rascunho na fila para **aprovação humana** antes de qualquer envio.

Roda em um processo Python, sem n8n, sem Postgres, sem build. Os dados ficam em
`data/app.db` (SQLite), na sua máquina.

## Por que este desenho (e não o do SPEC original)

| SPEC original | Aqui | Motivo |
|---|---|---|
| Postgres + n8n + 5 serviços | SQLite + 1 processo | 1 dia de trabalho, zero infra; migrar para Postgres depois é troca de driver |
| Nod como memória por conta | `account_facts` no próprio CRM | O Nod tem **um** `MEMORY.md` por dono e só aprende com mensagens do dono; não existe `POST /api/memory/{account_key}`. Ele não pode ser o sistema de registro |
| n8n como barramento | ingestão no app, com `raw_events` | n8n não tem DLQ; o webhook do Sellbird exige 2xx em 10s. Aqui o evento é gravado antes de processar e pode ser reprocessado |
| `company_id NOT NULL` | empresa opcional | Um lead desconhecido respondendo no WhatsApp não tem empresa ainda |
| e-mail/telefone em `people` | `person_identities` | A mesma pessoa pode chegar por dois canais sem duplicar |
| aprovação só no texto | `approvals` + envio bloqueado | Nada sai sem uma linha `pending` virar `sent` |

## Rodar

```bash
cd ~/mila
cp .env.example .env        # edite os segredos
python3 app.py              # http://127.0.0.1:8790
```

Não há dependências: Python 3.9+ e a stdlib. Para testes:

```bash
python3 -m unittest discover -s tests -v
```

## Como serviço (launchd)

Para rodar sozinho, sem terminal aberto, subir no login e reiniciar se cair:

```bash
./scripts/service.sh install
```

| Comando | Efeito |
|---|---|
| `./scripts/service.sh status` | estado no launchd + health |
| `./scripts/service.sh logs -f` | acompanha `data/logs/out.log` e `err.log` |
| `./scripts/service.sh restart` | reinicia |
| `./scripts/service.sh stop` | para e não volta no próximo login |
| `./scripts/service.sh start` | religa |
| `./scripts/service.sh backup` | roda um backup agora |
| `./scripts/service.sh uninstall` | remove o serviço (dados ficam) |

O plist fica em `~/Library/LaunchAgents/com.local.mila.plist`.
`KeepAlive` reinicia em ~5s depois de um crash. O serviço escuta só em
`127.0.0.1`; para expor na rede, mude `HOST` no `.env` **e** coloque um reverse
proxy com autenticação na frente.

## Backup

O `install` também agenda um segundo LaunchAgent (`com.local.mila.backup`)
que roda **todo dia às 03:15**:

```bash
./scripts/service.sh backup   # backup manual, mesma rotina
```

O `scripts/backup.py` usa a API de backup do SQLite (snapshot consistente mesmo
com o app escrevendo), roda `PRAGMA integrity_check`, converte o arquivo para
`journal_mode=DELETE` (sem `-wal`/`-shm` pendurados) e mantém os **14 mais
recentes** em `data/backups/` (`BACKUP_KEEP` no plist muda a retenção).

Verificação:

```bash
./scripts/service.sh status              # mostra se o backup está agendado e o último arquivo
tail -5 data/logs/backup.log             # resultado em JSON: ok, bytes, integrity, counts
launchctl kickstart gui/$(id -u)/com.local.mila.backup   # dispara agora
```

Para restaurar, pare o serviço e copie um `data/backups/mila-*.db` sobre
`data/app.db` (o arquivo de backup é autocontido):

```bash
./scripts/service.sh stop
cp data/backups/mila-AAAAMMDD-HHMMSS-xxxxxx.db data/app.db
./scripts/service.sh start
```

## Configurar

Edite `.env`:

```ini
SELLBIRD_WEBHOOK_SECRET=um-segredo-longo
WA_AKG_WEBHOOK_TOKEN=outro-segredo-longo
WA_AKG_BASE_URL=http://127.0.0.1:3000
WA_AKG_API_KEY=...
WA_AKG_SESSION_ID=...
```

`DRY_RUN=1` faz o botão "Aprovar e enviar" não chamar o WA-AKG (útil para testar).

### Sellbird

Em `sellbird.local.yaml`:

```yaml
webhooks:
  - url: http://127.0.0.1:8790/webhooks/sellbird
    secret_env: SELLBIRD_WEBHOOK_SECRET
    events: [reply.received, lead.created, stage.changed, meeting.booked]
```

O mesmo segredo precisa estar no `.env` do Sellbird e no `.env` deste app.
O Sellbird só aceita `http://` para localhost — é exatamente o caso aqui.
A assinatura é verificada (`t=...,v1=...`, HMAC sobre `timestamp.body`, janela de
5 min) e o `Sellbird-Delivery` é a chave de idempotência.

### WA-AKG

No dashboard do WA-AKG, cadastre o webhook:

```
http://127.0.0.1:8790/webhooks/wa-akg
```

Envie o token no header `X-Webhook-Token` (ou `?token=...`). O app ignora
`fromMe: true`, grupos (`@g.us`) e broadcasts — sem isso, toda mensagem enviada
voltaria como se fosse resposta do lead.

## Fluxo

1. Lead responde no e-mail ou WhatsApp.
2. Webhook entra, assinatura/token é validado, payload bruto vai para `raw_events`.
3. Normalizador extrai pessoa, texto, intenção e direção.
4. CRM faz upsert de empresa → pessoa → identidade → conversa → mensagem.
5. Se for opt-out (`pare`, `descadastre`), cria supressão e fecha a conversa.
6. Caso contrário, gera rascunho e cria uma aprovação `pending`.
7. Você revisa em **Aprovações**, edita e clica em aprovar.
8. Só então o app chama o WA-AKG (ou o SMTP, se configurado). Sem SMTP, o
   e-mail fica `needs_sellbird` para você enviar pelo Outbox do Sellbird.

## Teste rápido

Com o app rodando:

```bash
python3 scripts/simulate.py
```

Isso envia um reply assinado do Sellbird, o mesmo evento de novo (duplicata),
um WhatsApp inbound e um `fromMe` (ignorado). Depois abra `/inbox` e `/approvals`.

## Segurança

- Escuta em `127.0.0.1` por padrão. Não exponha à internet sem reverse proxy com auth.
- Segredos só no `.env` (fora do git).
- Webhook do Sellbird: HMAC + janela de 5 min (anti-replay).
- Webhook do WA-AKG: token compartilhado.
- Toda saída passa por `approvals`; não há endpoint de envio direto.

## Limitações conscientes

- **E-mail**: o Sellbird é dono da mailbox e do Outbox. Sem SMTP configurado, o
  app não envia e-mail; ele prepara e marca `needs_sellbird`. Isso é intencional:
  duplicar o envio do Sellbird quebraria a aprovação dele.
- **Nod**: não está no caminho de escrita. Se quiser usá-lo, aponte-o para o CRM
  via MCP/consulta; a memória operacional já vive em `account_facts`.
- **Mídia**: o inbound guarda o tipo (`image`, `audio`, ...) e a legenda, mas não
  baixa o arquivo. Download de mídia do WA-AKG é o próximo passo.
- **Um operador**: não há login. É local por desenho.
- **WhatsApp não oficial**: WA-AKG usa Baileys. Número dedicado, volume baixo, e
  ciência do risco de ban e das obrigações de opt-out/LGPD.

## Estrutura

```
app.py          servidor HTTP e rotas
service.py      ingestão, identidade, aprovação, envio
normalize.py    contratos reais de Sellbird e WA-AKG
memory.py       fatos por conta e rascunhos
db.py           schema SQLite
ui.py           páginas server-side
scripts/        simulador de eventos
tests/          testes de contrato e fluxo
```
