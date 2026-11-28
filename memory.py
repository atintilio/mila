"""Memória por conta: fatos derivados das interações + resumo para o operador."""
import db

SNIPPET = 220


def _clip(text, n=SNIPPET):
    text = " ".join((text or "").split())
    return text[: n - 1] + "…" if len(text) > n else text


def set_fact(conn, subject_type, subject_id, kind, key, value, source_message_id=None,
             confidence=1.0):
    value = str(value)[:2000]
    row = conn.execute(
        "SELECT id FROM account_facts WHERE subject_type=? AND subject_id=? AND kind=? AND key=?",
        (subject_type, subject_id, kind, key),
    ).fetchone()
    if row:
        conn.execute(
            "UPDATE account_facts SET value=?, confidence=?, source_message_id=?, updated_at=? WHERE id=?",
            (value, confidence, source_message_id, db.now(), row["id"]),
        )
        return row["id"]
    fid = db.uid("fct_")
    conn.execute(
        "INSERT INTO account_facts (id, subject_type, subject_id, kind, key, value, confidence,"
        " source_message_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (fid, subject_type, subject_id, kind, key, value, confidence,
         source_message_id, db.now(), db.now()),
    )
    return fid


def record_reply(conn, company_id, person_id, message_id, channel, intent, text):
    subject_type = "company" if company_id else "person"
    subject_id = company_id or person_id
    set_fact(conn, subject_type, subject_id, "signal", "intent", intent, message_id)
    set_fact(conn, subject_type, subject_id, "signal", "last_contact_" + channel,
             _clip(text), message_id)
    if intent == "optout":
        set_fact(conn, subject_type, subject_id, "signal", "optout", "sim", message_id)
    return subject_type, subject_id


def record_stage(conn, company_id, stage, message_id=None):
    if company_id and stage:
        set_fact(conn, "company", company_id, "stage", "stage", stage, message_id)


def record_meeting(conn, company_id, meeting, message_id=None):
    if company_id and meeting:
        when = meeting.get("starts_at") or "sem data"
        set_fact(conn, "company", company_id, "event", "meeting", str(when), message_id)


def facts_for(conn, subject_type, subject_id):
    return conn.execute(
        "SELECT * FROM account_facts WHERE subject_type=? AND subject_id=? ORDER BY kind, key",
        (subject_type, subject_id),
    ).fetchall()


def draft_reply(name, channel, intent, text, operator):
    """Rascunho determinístico. O operador edita antes de aprovar."""
    first = (name or "").strip().split(" ")[0] or ""
    greeting = ("Oi %s" % first) if first else "Oi"
    snippet = _clip(text, 180)
    if intent in ("not_interested", "optout", "out_of_office"):
        return None
    if intent == "referral":
        return (
            "%s, obrigado pela indicação!\n\n"
            "Pode me passar o contato da pessoa certa? Assim eu já falo direto com ela "
            "e não te coloco no meio da conversa.\n\nAbraço,\n%s"
            % (greeting, operator)
        )
    if intent == "question":
        return (
            "%s, obrigado pelo retorno!\n\n"
            "Sobre \"%s\" — [responder aqui].\n\n"
            "Se preferir, marco uma conversa rápida de 15 min para detalhar.\n\nAbraço,\n%s"
            % (greeting, snippet, operator)
        )
    if intent == "interested":
        return (
            "%s, ótimo falar com você!\n\n"
            "Sobre \"%s\": [próximo passo combinado].\n\n"
            "Consigo te mandar os detalhes ainda hoje. Funciona uma conversa de 15 min "
            "amanhã?\n\nAbraço,\n%s"
            % (greeting, snippet, operator)
        )
    return (
        "%s, obrigado pela mensagem!\n\n"
        "Sobre \"%s\" — [responder aqui].\n\nAbraço,\n%s"
        % (greeting, snippet, operator)
    )


def build_summary(conn, company_id):
    company = conn.execute("SELECT * FROM companies WHERE id=?", (company_id,)).fetchone()
    people = conn.execute(
        "SELECT * FROM people WHERE company_id=? ORDER BY created_at", (company_id,)
    ).fetchall()
    facts = facts_for(conn, "company", company_id)
    timeline = conn.execute(
        "SELECT m.*, c.channel, p.name AS person_name FROM messages m"
        " JOIN conversations c ON c.id=m.conversation_id"
        " JOIN people p ON p.id=c.person_id"
        " WHERE p.company_id=? ORDER BY m.occurred_at DESC LIMIT 40",
        (company_id,),
    ).fetchall()
    pending = conn.execute(
        "SELECT COUNT(*) AS n FROM approvals a JOIN people p ON p.id=a.person_id"
        " WHERE p.company_id=? AND a.status='pending'",
        (company_id,),
    ).fetchone()["n"]

    lines = []
    if company:
        lines.append("Conta: %s%s" % (company["name"], (" (%s)" % company["domain"]) if company["domain"] else ""))
        lines.append("Estágio: %s" % company["stage"])
    lines.append("Pessoas: %d" % len(people))
    if timeline:
        last = timeline[0]
        lines.append("Último contato: %s via %s" % (last["occurred_at"], last["channel"]))
    if facts:
        lines.append("Sinais:")
        for f in facts:
            lines.append("  - %s/%s: %s" % (f["kind"], f["key"], _clip(f["value"], 160)))
    if pending:
        lines.append("Aprovações pendentes: %d" % pending)
    if not timeline and not facts:
        lines.append("Sem interações registradas ainda.")
    return {
        "company": company,
        "people": people,
        "facts": facts,
        "timeline": timeline,
        "pending": pending,
        "text": "\n".join(lines),
    }
