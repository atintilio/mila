"""Renderização HTML (server-side, sem build step)."""
import html
from datetime import datetime


def esc(value):
    return html.escape("" if value is None else str(value))


def fmt_time(value):
    if not value:
        return "—"
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.strftime("%d/%m %H:%M")
    except ValueError:
        return str(value)[:16]


def badge(channel):
    if channel == "whatsapp":
        return '<span class="badge b-wa">WhatsApp</span>'
    return '<span class="badge b-email">E-mail</span>'


def pill(status):
    return '<span class="badge b-%s">%s</span>' % (esc(status), esc(status))


CSS = """
:root{--bg:#0a0c10;--panel:#11151b;--line:#232b36;--text:#e7ebf1;--muted:#8a94a6;
--accent:#3ddc84;--warn:#f5c451;--danger:#ff6b6b;--blue:#6aa8ff}
*{box-sizing:border-box}
html,body{margin:0;padding:0}
body{background:var(--bg);color:var(--text);font:14px/1.55 -apple-system,BlinkMacSystemFont,"SF Pro Text",Inter,system-ui,sans-serif}
a{color:inherit;text-decoration:none}
.shell{display:grid;grid-template-columns:236px 1fr;min-height:100vh}
aside{border-right:1px solid var(--line);padding:20px 14px;position:sticky;top:0;height:100vh;
background:linear-gradient(180deg,#0d1117,#0a0c10)}
.brand{display:flex;align-items:center;gap:10px;padding:4px 10px 22px}
.logo{width:32px;height:32px;border-radius:9px;background:var(--accent);color:#04150a;
display:grid;place-items:center;font-weight:800;font-size:13px}
.brand b{font-size:14px;display:block}
.brand small{color:var(--muted);font-size:11px}
nav a{display:flex;justify-content:space-between;align-items:center;padding:9px 11px;border-radius:8px;
color:var(--muted);font-weight:500;margin-bottom:2px}
nav a:hover{background:#141a22;color:var(--text)}
nav a.active{background:#16211b;color:var(--accent)}
nav .count{background:#2a2010;color:var(--warn);font-size:11px;padding:1px 7px;border-radius:99px}
.sidefoot{position:absolute;bottom:18px;left:22px;right:22px;color:var(--muted);font-size:11px}
main{padding:26px 32px 70px;max-width:1200px;width:100%}
header.top{display:flex;justify-content:space-between;align-items:flex-start;gap:16px;margin-bottom:22px}
h1{font-size:22px;margin:0 0 3px;letter-spacing:-.2px}
.sub{color:var(--muted);font-size:13px;margin:0}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-bottom:22px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px 16px}
.card .n{font-size:26px;font-weight:700;letter-spacing:-.6px;line-height:1.2}
.card .l{color:var(--muted);font-size:12px;margin-top:2px}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:12px;overflow:hidden;margin-bottom:20px}
.panel h2{font-size:11px;text-transform:uppercase;letter-spacing:.09em;color:var(--muted);
margin:0;padding:13px 16px;border-bottom:1px solid var(--line);font-weight:700}
.panel .pad{padding:16px}
table{width:100%;border-collapse:collapse}
th{font-size:10px;text-transform:uppercase;letter-spacing:.07em;color:var(--muted);text-align:left;
padding:9px 16px;border-bottom:1px solid var(--line);font-weight:700;white-space:nowrap}
td{padding:11px 16px;border-bottom:1px solid #1a212b;vertical-align:top}
tr:last-child td{border-bottom:none}
tbody tr:hover{background:#0e131a}
.muted{color:var(--muted)}
.small{font-size:12px}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px}
.badge{display:inline-block;padding:2px 8px;border-radius:99px;font-size:11px;font-weight:600;white-space:nowrap}
.b-email{background:#1b2740;color:#8fb8ff}
.b-wa{background:#12301f;color:#5fe39a}
.b-pending{background:#3a2f12;color:#f5c451}
.b-sent{background:#12301f;color:#5fe39a}
.b-failed,.b-error{background:#3a1a1a;color:#ff8b8b}
.b-ignored,.b-duplicate{background:#22272f;color:#9aa4b2}
.b-rejected{background:#2a2222;color:#d99}
.b-needs_sellbird{background:#1e2a3a;color:#8fb8ff}
.b-open,.b-prospect{background:#1a2530;color:#9dc2e6}
.b-closed{background:#22272f;color:#9aa4b2}
.b-received,.b-processed{background:#1a2530;color:#9dc2e6}
.btn{display:inline-block;padding:9px 14px;border-radius:8px;border:1px solid var(--line);
background:#171d26;color:var(--text);font-weight:600;font-size:13px;cursor:pointer;font-family:inherit}
.btn:hover{border-color:#39445a}
.btn.primary{background:var(--accent);border-color:var(--accent);color:#04150a}
.btn.primary:hover{filter:brightness(1.06)}
.btn.danger{background:transparent;color:#ff9a9a;border-color:#4a2222}
.btn.small{padding:5px 10px;font-size:12px}
textarea,input[type=text],input[type=email],select{width:100%;background:#0c1016;border:1px solid var(--line);
color:var(--text);border-radius:8px;padding:10px 12px;font:inherit;outline:none}
textarea:focus,input:focus,select:focus{border-color:#3a4a63}
textarea{resize:vertical;line-height:1.5}
label{display:block;font-size:12px;color:var(--muted);margin:0 0 5px;font-weight:600}
.field{margin-bottom:12px}
.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.split{display:grid;grid-template-columns:minmax(0,1fr) 370px;gap:20px;align-items:start}
.thread{display:flex;flex-direction:column;gap:10px;padding:16px}
.msg{max-width:74%;padding:10px 13px;border-radius:12px;background:#151b24;border:1px solid var(--line)}
.msg.out{margin-left:auto;background:#112019;border-color:#1d3a2a}
.msg .meta{font-size:11px;color:var(--muted);margin-bottom:4px;display:flex;gap:8px;align-items:center}
.msg p{margin:0;white-space:pre-wrap;word-break:break-word}
pre{background:#0c1016;border:1px solid var(--line);border-radius:8px;padding:12px;overflow:auto;
font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;line-height:1.5;white-space:pre-wrap}
code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;background:#0c1016;
padding:1px 5px;border-radius:4px;border:1px solid #1d242e}
.empty{padding:26px 16px;color:var(--muted);text-align:center}
.kv{display:grid;grid-template-columns:150px 1fr;gap:8px 12px;font-size:13px}
.kv dt{color:var(--muted)}
.kv dd{margin:0}
.hint{background:#101720;border:1px solid #1e2a3a;border-radius:10px;padding:12px 14px;color:#a9bbd0;font-size:12.5px}
.flash{background:#122019;border:1px solid #1d3a2a;color:#8fe0b0;padding:10px 14px;border-radius:8px;
margin-bottom:16px;font-size:13px}
@media (max-width:940px){.shell{grid-template-columns:1fr}aside{position:static;height:auto;border-right:none;
border-bottom:1px solid var(--line)}.sidefoot{display:none}.split{grid-template-columns:1fr}main{padding:20px 16px 60px}}
"""


def layout(title, body, active=""):
    items = [
        ("/", "Visão geral", "home"),
        ("/inbox", "Inbox", "inbox"),
        ("/accounts", "Contas", "accounts"),
        ("/approvals", "Aprovações", "approvals"),
        ("/events", "Eventos", "events"),
        ("/settings", "Configuração", "settings"),
    ]
    nav = []
    for href, label, key in items:
        cls = "active" if key == active else ""
        nav.append('<a class="%s" href="%s">%s</a>' % (cls, href, label))
    return """<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>%s · Mila</title><style>%s</style></head>
<body><div class="shell"><aside>
<div class="brand"><div class="logo">M</div><div><b>Mila</b><small>motor inteligente de leads</small></div></div>
<nav>%s</nav>
<div class="sidefoot">Mila · rodando em 127.0.0.1<br>dados em ./data/app.db</div>
</aside><main>%s</main></div></body></html>""" % (esc(title), CSS, "".join(nav), body)


def page_dashboard(data):
    c = data["counts"]
    cards = [
        (c["companies"], "contas"),
        (c["people"], "pessoas"),
        (c["open"], "conversas abertas"),
        (c["pending"], "aprovações pendentes"),
        (c["events"], "eventos (24h)"),
        (c["errors"], "erros"),
    ]
    card_html = "".join(
        '<div class="card"><div class="n">%s</div><div class="l">%s</div></div>' % (n, l)
        for n, l in cards
    )

    if data["pending"]:
        rows = "".join(
            '<tr><td><a href="/approvals">%s</a></td><td>%s</td>'
            "<td class=\"muted small\">%s</td><td>%s</td>"
            '<td><a class="btn small" href="/approvals">revisar</a></td></tr>'
            % (
                esc(r["person_name"] or "—"),
                badge(r["channel"]),
                esc((r["draft_body"] or "")[:110]).replace("\n", " "),
                pill("pending"),
            )
            for r in data["pending"]
        )
        pending = ('<div class="panel"><h2>Precisa de você</h2><table><thead><tr>'
                   "<th>Pessoa</th><th>Canal</th><th>Rascunho</th><th>Status</th><th></th>"
                   "</tr></thead><tbody>%s</tbody></table></div>" % rows)
    else:
        pending = ('<div class="panel"><h2>Precisa de você</h2>'
                   '<div class="empty">Nada na fila. Quando um lead responder, o rascunho aparece aqui.</div></div>')

    ev_rows = "".join(
        '<tr><td class="mono">%s</td><td>%s</td><td>%s</td><td>%s</td><td class="muted small">%s</td></tr>'
        % (esc(r["source"]), esc(r["event_type"]), pill(r["status"]),
           fmt_time(r["received_at"]), esc((r["error"] or "")[:60]))
        for r in data["events"]
    ) or '<tr><td colspan="5" class="empty">Nenhum evento ainda.</td></tr>'

    body = """
<header class="top"><div><h1>Visão geral</h1>
<p class="sub">Motor inteligente de leads: e-mail pelo Sellbird, WhatsApp pelo WA-AKG. Tudo entra aqui antes de virar ação.</p></div>
<a class="btn" href="/settings">Conectar canais</a></header>
<div class="cards">%s</div>
%s
<div class="panel"><h2>Últimos eventos recebidos</h2><table><thead><tr>
<th>Fonte</th><th>Tipo</th><th>Status</th><th>Recebido</th><th>Erro</th></tr></thead>
<tbody>%s</tbody></table></div>
""" % (card_html, pending, ev_rows)
    return layout("Visão geral", body, "home")


def page_inbox(rows):
    if not rows:
        content = '<div class="panel"><div class="empty">Nenhuma conversa. Configure os webhooks em Configuração e dispare um teste.</div></div>'
    else:
        body_rows = "".join(
            '<tr><td><a href="/conversation/%s"><b>%s</b></a><div class="muted small">%s</div></td>'
            "<td>%s</td><td class=\"small\">%s</td><td class=\"muted small\">%s</td>"
            "<td>%s</td><td>%s</td></tr>"
            % (
                esc(r["id"]),
                esc(r["person_name"] or "Desconhecido"),
                esc(r["company_name"] or "sem empresa"),
                badge(r["channel"]),
                esc((r["last_body"] or "")[:120]).replace("\n", " "),
                fmt_time(r["last_message_at"]),
                ("%s pendente" % r["pending"]) if r["pending"] else '<span class="muted">—</span>',
                pill("open" if r["status"] == "open" else "closed"),
            )
            for r in rows
        )
        content = ('<div class="panel"><table><thead><tr><th>Pessoa</th><th>Canal</th>'
                   "<th>Última mensagem</th><th>Quando</th><th>Aprovação</th><th>Conversa</th>"
                   "</tr></thead><tbody>%s</tbody></table></div>" % body_rows)
    return layout("Inbox", '<header class="top"><div><h1>Inbox</h1>'
                           '<p class="sub">Conversas unificadas por pessoa, não por canal.</p></div></header>' + content, "inbox")


def page_conversation(data):
    conv = data["conv"]
    msgs = data["messages"]
    approval = data["approval"]
    thread = "".join(
        '<div class="msg %s"><div class="meta">%s · %s%s</div><p>%s</p></div>'
        % (
            "out" if m["direction"] == "outbound" else "",
            badge(m["channel"]),
            fmt_time(m["occurred_at"]),
            (" · " + esc(m["intent"])) if m["intent"] else "",
            esc(m["body"] or "[mídia]"),
        )
        for m in msgs
    ) or '<div class="empty">Sem mensagens.</div>'

    if approval and approval["status"] == "pending":
        action = """
<form method="post" action="/api/approvals/%s/decide">
  <div class="field"><label>Rascunho — edite antes de enviar</label>
  <textarea name="body" rows="10">%s</textarea></div>
  <div class="row">
    <button class="btn primary" type="submit" name="action" value="approve">Aprovar e enviar</button>
    <button class="btn danger" type="submit" name="action" value="reject">Rejeitar</button>
  </div>
  <p class="muted small" style="margin:10px 0 0">Envio em %s. Nada sai sem este clique.</p>
</form>""" % (esc(approval["id"]), esc(approval["draft_body"]), badge(approval["channel"]))
    elif approval:
        extra = ""
        if approval["status"] == "needs_sellbird":
            extra = '<p class="hint">SMTP não configurado. Copie o texto e envie pelo Outbox do Sellbird; depois marque como enviado lá.</p>'
        elif approval["error"]:
            extra = '<p class="hint">Erro: %s</p>' % esc(approval["error"])
        action = ('<div class="panel"><h2>Aprovação</h2><div class="pad">%s %s</div></div>'
                  % (pill(approval["status"]), extra))
    else:
        action = ('<div class="panel"><h2>Aprovação</h2><div class="pad muted small">'
                  "Sem rascunho pendente para esta conversa.</div></div>")

    body = """
<header class="top"><div>
<h1>%s</h1>
<p class="sub">%s · %s · conversa %s</p></div>
<a class="btn" href="/inbox">Voltar</a></header>
<div class="split">
  <div class="panel"><h2>Conversa</h2><div class="thread">%s</div></div>
  <div>%s
    <div class="panel"><h2>Contexto</h2><div class="pad kv">
      <dt>Pessoa</dt><dd>%s</dd>
      <dt>Empresa</dt><dd>%s</dd>
      <dt>Canal</dt><dd>%s</dd>
      <dt>Status</dt><dd>%s</dd>
      <dt>Mensagens</dt><dd>%d</dd>
    </div></div>
  </div>
</div>""" % (
        esc(conv["person_name"] or "Conversa"),
        esc(conv["company_name"] or "sem empresa"),
        badge(conv["channel"]),
        esc(conv["id"]),
        thread,
        action,
        esc(conv["person_name"] or "—"),
        esc(conv["company_name"] or "—"),
        badge(conv["channel"]),
        pill(conv["status"]),
        len(msgs),
    )
    return layout("Conversa", body, "inbox")


def page_accounts(rows):
    if not rows:
        content = '<div class="panel"><div class="empty">Nenhuma conta ainda. Um lead criado no Sellbird aparece aqui.</div></div>'
    else:
        body_rows = "".join(
            '<tr><td><a href="/account/%s"><b>%s</b></a><div class="muted small">%s</div></td>'
            '<td>%s</td><td>%s</td><td class="muted small">%s</td></tr>'
            % (
                esc(r["id"]), esc(r["name"]), esc(r["domain"] or ""),
                pill(r["stage"]), r["people_count"], fmt_time(r["last_contact"]),
            )
            for r in rows
        )
        content = ('<div class="panel"><table><thead><tr><th>Conta</th><th>Estágio</th>'
                   "<th>Pessoas</th><th>Último contato</th></tr></thead><tbody>%s</tbody></table></div>"
                   % body_rows)
    return layout("Contas", '<header class="top"><div><h1>Contas</h1>'
                            '<p class="sub">Memória por conta, derivada das interações.</p></div></header>' + content, "accounts")


def page_account(data):
    company = data["company"]
    if not company:
        return layout("Conta", '<div class="panel"><div class="empty">Conta não encontrada.</div></div>', "accounts")

    people_rows = "".join(
        '<tr><td>%s</td><td class="mono muted">%s</td></tr>'
        % (esc(p["name"] or "—"), esc(p["id"]))
        for p in data["people"]
    ) or '<tr><td colspan="2" class="empty">Sem pessoas.</td></tr>'

    facts_rows = "".join(
        '<tr><td class="muted">%s/%s</td><td>%s</td><td class="muted small">%s</td></tr>'
        % (esc(f["kind"]), esc(f["key"]), esc(f["value"]), fmt_time(f["updated_at"]))
        for f in data["facts"]
    ) or '<tr><td colspan="3" class="empty">Sem fatos registrados.</td></tr>'

    timeline_rows = "".join(
        '<tr><td class="muted small">%s</td><td>%s</td><td class="small">%s</td>'
        '<td class="small">%s</td></tr>'
        % (fmt_time(m["occurred_at"]), badge(m["channel"]),
           esc(m["person_name"] or ""), esc((m["body"] or "")[:160]))
        for m in data["timeline"]
    ) or '<tr><td colspan="4" class="empty">Sem interações.</td></tr>'

    current_ids = [x["id"] for x in data["people"]]
    source_opts = "".join(
        '<option value="%s">%s</option>'
        % (esc(p["id"]), esc((p["name"] or p["id"]) + " · " + (p["company_name"] or "sem empresa")))
        for p in data["all_people"] if p["id"] not in current_ids
    )
    target_opts = "".join(
        '<option value="%s">%s</option>' % (esc(p["id"]), esc(p["name"] or p["id"]))
        for p in data["people"]
    )

    body = """
<header class="top"><div><h1>%s</h1>
<p class="sub">%s · %s · %d pessoas</p></div>
<a class="btn" href="/accounts">Voltar</a></header>
<div class="panel"><h2>Resumo</h2><div class="pad"><pre>%s</pre></div></div>
<div class="split">
  <div>
    <div class="panel"><h2>Pessoas</h2><table><thead><tr><th>Nome</th><th>ID</th></tr></thead>
    <tbody>%s</tbody></table></div>
    <div class="panel"><h2>Linha do tempo</h2><table><thead><tr><th>Quando</th><th>Canal</th>
    <th>Pessoa</th><th>Mensagem</th></tr></thead><tbody>%s</tbody></table></div>
  </div>
  <div>
    <div class="panel"><h2>Fatos</h2><table><thead><tr><th>Chave</th><th>Valor</th><th>Atualizado</th>
    </tr></thead><tbody>%s</tbody></table></div>
    <div class="panel"><h2>Vincular pessoa</h2><div class="pad">
      <p class="muted small">Se o mesmo humano chegou por dois canais, una os cadastros aqui.</p>
      <form method="post" action="/api/people/merge">
        <div class="field"><label>Pessoa duplicada (será movida)</label>
        <select name="source_id">%s</select></div>
        <div class="field"><label>Manter como principal</label>
        <select name="target_id">%s</select></div>
        <button class="btn" type="submit">Unificar cadastros</button>
      </form>
    </div></div>
  </div>
</div>""" % (
        esc(company["name"]), esc(company["domain"] or "sem domínio"),
        pill(company["stage"]), len(data["people"]), esc(data["text"]),
        people_rows, timeline_rows, facts_rows, source_opts, target_opts,
    )
    return layout(company["name"], body, "accounts")


def page_approvals(rows):
    if not rows:
        content = '<div class="panel"><div class="empty">Nenhuma aprovação.</div></div>'
    else:
        items = []
        for r in rows:
            if r["status"] == "pending":
                form = """
<form method="post" action="/api/approvals/%s/decide">
  <textarea name="body" rows="6">%s</textarea>
  <div class="row" style="margin-top:10px">
    <button class="btn primary small" name="action" value="approve">Aprovar e enviar</button>
    <button class="btn danger small" name="action" value="reject">Rejeitar</button>
  </div>
</form>""" % (esc(r["id"]), esc(r["draft_body"]))
            else:
                form = '<pre>%s</pre>' % esc(r["draft_body"])
            items.append("""
<div class="panel"><h2>%s · %s · %s</h2><div class="pad">
  <div class="row" style="justify-content:space-between;margin-bottom:10px">
    <span class="small">%s</span>%s
  </div>
  %s
</div></div>""" % (
                esc(r["person_name"] or "—"), badge(r["channel"]), fmt_time(r["created_at"]),
                esc(r["conv_channel"] or ""), pill(r["status"]), form,
            ))
        content = "".join(items)
    return layout("Aprovações", '<header class="top"><div><h1>Aprovações</h1>'
                                '<p class="sub">A decisão de envio é sempre humana.</p></div></header>' + content,
                  "approvals")


def page_events(rows):
    if not rows:
        content = '<div class="panel"><div class="empty">Nenhum evento.</div></div>'
    else:
        body_rows = "".join(
            '<tr><td class="mono muted">%s</td><td>%s</td><td>%s</td><td>%s</td>'
            '<td class="small">%s</td><td class="muted small">%s</td>'
            '<td><form method="post" action="/api/events/%s/reprocess">'
            '<button class="btn small" type="submit">reprocessar</button></form></td></tr>'
            % (
                esc(r["id"]), esc(r["source"]), esc(r["event_type"]), pill(r["status"]),
                fmt_time(r["received_at"]), esc((r["error"] or "")[:80]), esc(r["id"]),
            )
            for r in rows
        )
        content = ('<div class="panel"><table><thead><tr><th>ID</th><th>Fonte</th><th>Tipo</th>'
                   "<th>Status</th><th>Recebido</th><th>Erro</th><th></th></tr></thead><tbody>%s"
                   "</tbody></table></div>" % body_rows)
    return layout("Eventos", '<header class="top"><div><h1>Eventos</h1>'
                             '<p class="sub">Payload bruto preservado. Reprocessar é seguro: a idempotência evita duplicata.</p>'
                             "</div></header>" + content, "events")


def page_settings(cfg, suppressions, accounts):
    def state(ok):
        return '<span class="badge b-sent">ok</span>' if ok else '<span class="badge b-pending">falta</span>'

    sendbird_url = cfg.public_base_url + "/webhooks/sellbird"
    wa_url = cfg.public_base_url + "/webhooks/wa-akg"

    sup_rows = "".join(
        '<tr><td>%s</td><td class="mono">%s</td><td class="small">%s</td><td class="muted small">%s</td></tr>'
        % (badge(r["channel"]), esc(r["value"]), esc(r["reason"] or ""), fmt_time(r["created_at"]))
        for r in suppressions
    ) or '<tr><td colspan="4" class="empty">Nenhuma supressão.</td></tr>'

    acc_rows = "".join(
        '<tr><td>%s</td><td class="mono">%s</td><td>%s</td></tr>'
        % (badge(r["channel"]), esc(r["external_id"]), pill(r["status"]))
        for r in accounts
    ) or '<tr><td colspan="3" class="empty">Nenhuma conta de envio configurada.</td></tr>'

    snippet = """webhooks:
  - url: %s
    secret_env: SELLBIRD_WEBHOOK_SECRET
    events: [reply.received, lead.created, stage.changed, meeting.booked]""" % sendbird_url

    body = """
<header class="top"><div><h1>Configuração</h1>
<p class="sub">O app escuta em localhost. O Sellbird aceita http apenas para localhost — perfeito aqui.</p></div></header>

<div class="panel"><h2>Estado</h2><div class="pad kv">
  <dt>Sellbird secret</dt><dd>%s</dd>
  <dt>WA-AKG token</dt><dd>%s</dd>
  <dt>WA-AKG API</dt><dd>%s</dd>
  <dt>SMTP (e-mail)</dt><dd>%s</dd>
  <dt>Modo dry-run</dt><dd>%s</dd>
</div></div>

<div class="panel"><h2>Webhook do Sellbird</h2><div class="pad">
  <p class="small">Cole em <code>sellbird.local.yaml</code> e reinicie o Sellbird:</p>
  <pre>%s</pre>
  <p class="small muted">No <code>.env</code> deste app, o mesmo valor de <code>SELLBIRD_WEBHOOK_SECRET</code>.</p>
</div></div>

<div class="panel"><h2>Webhook do WA-AKG</h2><div class="pad">
  <p class="small">Cadastre no dashboard do WA-AKG (Webhooks) apontando para:</p>
  <pre>%s</pre>
  <p class="small muted">Envie o token no header <code>X-Webhook-Token</code> ou como <code>?token=...</code>. O app ignora <code>fromMe</code>, grupos e broadcasts.</p>
</div></div>

<div class="panel"><h2>Contas de envio</h2><table><thead><tr><th>Canal</th><th>Identificador</th><th>Status</th></tr></thead>
<tbody>%s</tbody></table></div>

<div class="panel"><h2>Supressões (opt-out)</h2><table><thead><tr><th>Canal</th><th>Valor</th><th>Motivo</th><th>Quando</th></tr></thead>
<tbody>%s</tbody></table>
<div class="pad"><form method="post" action="/api/suppressions">
  <div class="row">
    <div class="field" style="min-width:150px"><label>Canal</label>
      <select name="channel"><option value="email">E-mail</option><option value="whatsapp">WhatsApp</option></select></div>
    <div class="field" style="flex:1"><label>E-mail ou telefone</label>
      <input type="text" name="value" placeholder="sam@example.com ou +5511999999999"></div>
    <div class="field" style="flex:1"><label>Motivo</label>
      <input type="text" name="reason" placeholder="pedido do lead"></div>
    <div class="field"><label>&nbsp;</label><button class="btn" type="submit">Suprimir</button></div>
  </div>
</form></div></div>

<div class="panel"><h2>Teste rápido</h2><div class="pad">
  <pre>python3 scripts/simulate.py</pre>
  <p class="small muted">Envia um reply assinado do Sellbird, uma mensagem de WhatsApp e um duplicado.</p>
</div></div>
""" % (
        state(bool(cfg.sellbird_secret)), state(bool(cfg.wa_token)),
        state(bool(cfg.wa_base and cfg.wa_key and cfg.wa_session)),
        state(bool(cfg.smtp_host and cfg.smtp_from)),
        ("ligado" if cfg.dry_run else "desligado"),
        esc(snippet), esc(wa_url), acc_rows, sup_rows,
    )
    return layout("Configuração", body, "settings")
