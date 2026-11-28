"""Regras de negócio: ingestão, identidade, memória, aprovação e envio."""
import json
import re
import smtplib
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

import db
import memory
import normalize as nz
from config import CFG


# ---------------------------------------------------------------- identidade

def upsert_company(conn, name, domain=None):
    if domain:
        row = conn.execute(
            "SELECT id FROM companies WHERE lower(domain)=lower(?)", (domain,)
        ).fetchone()
        if row:
            return row["id"]
    if name:
        row = conn.execute(
            "SELECT id FROM companies WHERE lower(name)=lower(?)", (name,)
        ).fetchone()
        if row:
            return row["id"]
    cid = db.uid("cmp_")
    conn.execute(
        "INSERT INTO companies (id, name, domain, created_at, updated_at) VALUES (?,?,?,?,?)",
        (cid, name or "Sem nome", domain, db.now(), db.now()),
    )
    return cid


def upsert_person(conn, channel, external_id, name=None, company_id=None):
    row = conn.execute(
        "SELECT person_id FROM person_identities WHERE channel=? AND external_id=?",
        (channel, external_id),
    ).fetchone()
    if row:
        pid = row["person_id"]
        if name:
            conn.execute(
                "UPDATE people SET name=COALESCE(NULLIF(name,''),?), updated_at=? WHERE id=?",
                (name, db.now(), pid),
            )
        if company_id:
            conn.execute(
                "UPDATE people SET company_id=COALESCE(company_id,?), updated_at=? WHERE id=?",
                (company_id, db.now(), pid),
            )
        return pid
    pid = db.uid("per_")
    conn.execute(
        "INSERT INTO people (id, company_id, name, created_at, updated_at) VALUES (?,?,?,?,?)",
        (pid, company_id, name, db.now(), db.now()),
    )
    conn.execute(
        "INSERT INTO person_identities (id, person_id, channel, external_id, display, created_at)"
        " VALUES (?,?,?,?,?,?)",
        (db.uid("idn_"), pid, channel, external_id, name, db.now()),
    )
    return pid


def merge_people(conn, source_id, target_id):
    if source_id == target_id:
        return {"ok": False, "error": "same_person"}
    if not conn.execute("SELECT 1 FROM people WHERE id=?", (target_id,)).fetchone():
        return {"ok": False, "error": "target_not_found"}
    moved = 0
    identities = conn.execute(
        "SELECT * FROM person_identities WHERE person_id=?", (source_id,)
    ).fetchall()
    for ident in identities:
        try:
            conn.execute(
                "UPDATE person_identities SET person_id=? WHERE id=?",
                (target_id, ident["id"]),
            )
            moved += 1
        except Exception:
            # a identidade já existe no destino: remove a duplicata
            conn.execute("DELETE FROM person_identities WHERE id=?", (ident["id"],))
    conn.execute("UPDATE conversations SET person_id=? WHERE person_id=?", (target_id, source_id))
    conn.execute("UPDATE approvals SET person_id=? WHERE person_id=?", (target_id, source_id))
    conn.execute(
        "UPDATE account_facts SET subject_id=? WHERE subject_type='person' AND subject_id=?",
        (target_id, source_id),
    )
    conn.execute("DELETE FROM people WHERE id=?", (source_id,))
    return {"ok": True, "identities": moved}


def normalize_suppression(channel, value):
    if channel == "email":
        return (value or "").strip().lower()
    return re.sub(r"\D", "", value or "")


def add_suppression(conn, channel, value, reason=""):
    value = normalize_suppression(channel, value)
    if not value:
        return
    conn.execute(
        "INSERT OR IGNORE INTO suppressions (id, channel, value, reason, created_at)"
        " VALUES (?,?,?,?,?)",
        (db.uid("sup_"), channel, value, reason, db.now()),
    )


def is_suppressed(conn, channel, value):
    value = normalize_suppression(channel, value)
    if not value:
        return False
    return bool(
        conn.execute(
            "SELECT 1 FROM suppressions WHERE channel=? AND value=?", (channel, value)
        ).fetchone()
    )


# ---------------------------------------------------------------- conversas

def upsert_conversation(conn, person_id, channel, thread_id, subject=None):
    row = conn.execute(
        "SELECT id FROM conversations WHERE channel=? AND external_thread_id=?",
        (channel, thread_id),
    ).fetchone()
    if row:
        conn.execute(
            "UPDATE conversations SET last_message_at=?, subject=COALESCE(?, subject) WHERE id=?",
            (db.now(), subject, row["id"]),
        )
        return row["id"]
    cid = db.uid("cnv_")
    conn.execute(
        "INSERT INTO conversations (id, person_id, channel, external_thread_id, subject,"
        " status, last_message_at, created_at) VALUES (?,?,?,?,?, 'open', ?, ?)",
        (cid, person_id, channel, thread_id, subject, db.now(), db.now()),
    )
    return cid


def insert_message(conn, conversation_id, direction, channel, external_id, body,
                   occurred_at, raw_event_id=None, media_kind=None, intent=None):
    if external_id:
        conn.execute(
            "INSERT OR IGNORE INTO messages (id, conversation_id, direction, channel,"
            " external_id, body, media_kind, intent, occurred_at, received_at, raw_event_id)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (db.uid("msg_"), conversation_id, direction, channel, external_id, body,
             media_kind, intent, occurred_at, db.now(), raw_event_id),
        )
        row = conn.execute(
            "SELECT id FROM messages WHERE channel=? AND external_id=?",
            (channel, external_id),
        ).fetchone()
        return row["id"] if row else None
    mid = db.uid("msg_")
    conn.execute(
        "INSERT INTO messages (id, conversation_id, direction, channel, external_id, body,"
        " media_kind, intent, occurred_at, received_at, raw_event_id)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (mid, conversation_id, direction, channel, None, body, media_kind, intent,
         occurred_at, db.now(), raw_event_id),
    )
    return mid


def upsert_pending_approval(conn, person_id, conversation_id, channel, body):
    row = conn.execute(
        "SELECT id FROM approvals WHERE conversation_id=? AND status='pending'",
        (conversation_id,),
    ).fetchone()
    if row:
        conn.execute("UPDATE approvals SET draft_body=? WHERE id=?", (body, row["id"]))
        return row["id"]
    aid = db.uid("apr_")
    conn.execute(
        "INSERT INTO approvals (id, person_id, conversation_id, channel, draft_body,"
        " status, created_at) VALUES (?,?,?,?,?, 'pending', ?)",
        (aid, person_id, conversation_id, channel, body, db.now()),
    )
    return aid


# ---------------------------------------------------------------- ingestão

def ingest_sellbird(conn, payload, delivery_id):
    event_id = db.uid("evt_")
    cur = conn.execute(
        "INSERT INTO raw_events (id, source, delivery_id, event_type, payload, received_at, status)"
        " VALUES (?, 'sellbird', ?, ?, ?, ?, 'received')"
        " ON CONFLICT(source, delivery_id) DO NOTHING",
        (event_id, delivery_id, payload.get("type", ""), json.dumps(payload), db.now()),
    )
    if cur.rowcount == 0:
        conn.commit()
        row = conn.execute(
            "SELECT id FROM raw_events WHERE source='sellbird' AND delivery_id=?",
            (delivery_id,),
        ).fetchone()
        return {"ok": True, "status": "duplicate", "event_id": row["id"] if row else None}
    conn.commit()
    try:
        evt = nz.normalize_sellbird(payload, delivery_id)
        result = _process_sellbird(conn, event_id, evt)
        conn.execute(
            "UPDATE raw_events SET status=?, processed_at=? WHERE id=?",
            (result["status"], db.now(), event_id),
        )
        conn.commit()
        return {"ok": True, "status": result["status"], "event_id": event_id,
                "detail": result.get("detail", "")}
    except Exception as exc:  # evento fica gravado para reprocessar
        conn.rollback()
        conn.execute(
            "UPDATE raw_events SET status='error', error=?, processed_at=? WHERE id=?",
            (str(exc)[:800], db.now(), event_id),
        )
        conn.commit()
        return {"ok": False, "status": "error", "event_id": event_id, "error": str(exc)}


def ingest_wa(conn, payload):
    evt = nz.normalize_wa(payload)
    if evt.get("ignore"):
        delivery = "%s:%s" % (evt["ignore"], db.uid("x"))
        event_id = db.uid("evt_")
        conn.execute(
            "INSERT INTO raw_events (id, source, delivery_id, event_type, payload,"
            " received_at, processed_at, status) VALUES (?, 'wa_akg', ?, ?, ?, ?, ?, 'ignored')",
            (event_id, delivery, payload.get("event", "message"), json.dumps(payload),
             db.now(), db.now()),
        )
        conn.commit()
        return {"ok": True, "status": "ignored", "detail": evt["ignore"]}

    event_id = db.uid("evt_")
    cur = conn.execute(
        "INSERT INTO raw_events (id, source, delivery_id, event_type, payload, received_at, status)"
        " VALUES (?, 'wa_akg', ?, ?, ?, ?, 'received')"
        " ON CONFLICT(source, delivery_id) DO NOTHING",
        (event_id, evt["delivery_id"], evt["type"], json.dumps(payload), db.now()),
    )
    if cur.rowcount == 0:
        conn.commit()
        row = conn.execute(
            "SELECT id FROM raw_events WHERE source='wa_akg' AND delivery_id=?",
            (evt["delivery_id"],),
        ).fetchone()
        return {"ok": True, "status": "duplicate", "event_id": row["id"] if row else None}
    conn.commit()
    try:
        result = _process_wa(conn, event_id, evt)
        conn.execute(
            "UPDATE raw_events SET status=?, processed_at=? WHERE id=?",
            (result["status"], db.now(), event_id),
        )
        conn.commit()
        return {"ok": True, "status": result["status"], "event_id": event_id,
                "detail": result.get("detail", "")}
    except Exception as exc:
        conn.rollback()
        conn.execute(
            "UPDATE raw_events SET status='error', error=?, processed_at=? WHERE id=?",
            (str(exc)[:800], db.now(), event_id),
        )
        conn.commit()
        return {"ok": False, "status": "error", "event_id": event_id, "error": str(exc)}


def _process_sellbird(conn, event_id, evt, allow_draft=True):
    kind = evt["type"]
    person = evt["person"]
    company_id = None
    if person.get("company"):
        company_id = upsert_company(conn, person["company"])

    if kind == "lead.created":
        if not person.get("email"):
            return {"status": "ignored", "detail": "sem e-mail"}
        pid = upsert_person(conn, "email", person["email"], person.get("name"), company_id)
        if company_id:
            memory.set_fact(conn, "company", company_id, "signal", "lead_source",
                            "sellbird", None)
        return {"status": "processed", "detail": "lead %s" % pid}

    if kind == "stage.changed":
        if company_id:
            stage = evt["raw"].get("data", {}).get("to")
            memory.record_stage(conn, company_id, stage)
            conn.execute("UPDATE companies SET stage=?, updated_at=? WHERE id=?",
                         (stage or "prospect", db.now(), company_id))
        return {"status": "processed", "detail": "stage"}

    if kind == "meeting.booked":
        if company_id:
            memory.record_meeting(conn, company_id, evt.get("meeting") or {})
        return {"status": "processed", "detail": "meeting"}

    if kind == "test.ping":
        return {"status": "ignored", "detail": "test.ping"}

    if kind != "reply.received":
        return {"status": "ignored", "detail": "evento %s" % kind}

    if not person.get("email"):
        return {"status": "ignored", "detail": "reply sem e-mail"}

    return _ingest_reply(
        conn, evt, event_id, "email", person["email"], person.get("name"),
        evt.get("conversation_id") or ("email:" + person["email"]),
        company_id=company_id, subject=evt.get("subject"),
        occurred_at=evt["occurred_at"], allow_draft=allow_draft,
    )


def _process_wa(conn, event_id, evt, allow_draft=True):
    return _ingest_reply(
        conn, evt, event_id, "whatsapp", evt["person"]["external_id"],
        evt["person"].get("name"), evt["conversation_id"], company_id=None,
        subject=None, occurred_at=evt["occurred_at"],
        media_kind=evt.get("media_kind"), allow_draft=allow_draft,
    )


def _ingest_reply(conn, evt, event_id, channel, identity, name, thread_id,
                  company_id=None, subject=None, occurred_at=None, media_kind=None,
                  allow_draft=True):
    text = evt.get("text") or ""
    intent = nz.classify_intent(text)
    person_id = upsert_person(conn, channel, identity, name, company_id)
    conv_id = upsert_conversation(conn, person_id, channel, thread_id, subject)
    msg_id = insert_message(
        conn, conv_id, "inbound", channel, evt["delivery_id"], text,
        occurred_at or db.now(), raw_event_id=event_id, media_kind=media_kind,
        intent=intent,
    )

    if is_suppressed(conn, channel, identity) or intent == "optout":
        if intent == "optout":
            add_suppression(conn, channel, identity, "opt-out na conversa")
        conn.execute("UPDATE conversations SET status='closed' WHERE id=?", (conv_id,))
        memory.record_reply(conn, company_id, person_id, msg_id, channel, intent, text)
        return {"status": "processed", "detail": "opt-out / suprimido"}

    memory.record_reply(conn, company_id, person_id, msg_id, channel, intent, text)

    if intent in ("not_interested", "out_of_office"):
        conn.execute("UPDATE conversations SET status='closed' WHERE id=?", (conv_id,))
        return {"status": "processed", "detail": intent}

    if evt.get("needs_you", True) and allow_draft:
        draft = memory.draft_reply(name, channel, intent, text, CFG.operator)
        if draft:
            upsert_pending_approval(conn, person_id, conv_id, channel, draft)
    return {"status": "processed", "detail": intent}


# ---------------------------------------------------------------- aprovação

def decide_approval(conn, approval_id, action, body=None, operator=None, reason=None):
    row = conn.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()
    if not row:
        return {"ok": False, "error": "not_found"}
    if row["status"] not in ("pending", "failed"):
        return {"ok": False, "error": "já decidido (%s)" % row["status"]}
    operator = operator or CFG.operator
    text = (body or row["draft_body"] or "").strip()
    if not text:
        return {"ok": False, "error": "rascunho vazio"}

    if action == "reject":
        conn.execute(
            "UPDATE approvals SET status='rejected', draft_body=?, reason=?, decided_at=?,"
            " decided_by=? WHERE id=?",
            (text, reason, db.now(), operator, approval_id),
        )
        conn.commit()
        return {"ok": True, "status": "rejected"}

    if action != "approve":
        return {"ok": False, "error": "ação inválida"}

    if row["channel"] == "whatsapp":
        ident = conn.execute(
            "SELECT external_id FROM person_identities WHERE person_id=? AND channel='whatsapp'",
            (row["person_id"],),
        ).fetchone()
        if not ident:
            return {"ok": False, "error": "pessoa sem identidade WhatsApp"}
        ok, err = send_whatsapp(ident["external_id"], text)
    else:
        if CFG.smtp_host and CFG.smtp_from:
            ident = conn.execute(
                "SELECT external_id FROM person_identities WHERE person_id=? AND channel='email'",
                (row["person_id"],),
            ).fetchone()
            subject = conn.execute(
                "SELECT subject FROM conversations WHERE id=?", (row["conversation_id"],)
            ).fetchone()
            ok, err = send_email(
                ident["external_id"] if ident else "",
                "Re: " + ((subject["subject"] if subject else None) or "nossa conversa"),
                text,
            )
        else:
            conn.execute(
                "UPDATE approvals SET status='needs_sellbird', draft_body=?, decided_at=?,"
                " decided_by=? WHERE id=?",
                (text, db.now(), operator, approval_id),
            )
            conn.commit()
            return {"ok": True, "status": "needs_sellbird",
                    "detail": "SMTP não configurado: envie pelo Outbox do Sellbird"}

    if ok:
        conn.execute(
            "UPDATE approvals SET status='sent', draft_body=?, decided_at=?, decided_by=?,"
            " sent_at=?, error=NULL WHERE id=?",
            (text, db.now(), operator, db.now(), approval_id),
        )
        if row["conversation_id"]:
            insert_message(
                conn, row["conversation_id"], "outbound", row["channel"], None, text,
                db.now(), intent=None,
            )
            conn.execute(
                "UPDATE conversations SET last_message_at=?, status='open' WHERE id=?",
                (db.now(), row["conversation_id"]),
            )
        conn.commit()
        return {"ok": True, "status": "sent"}

    conn.execute(
        "UPDATE approvals SET status='failed', draft_body=?, error=? WHERE id=?",
        (text, err[:500], approval_id),
    )
    conn.commit()
    return {"ok": False, "status": "failed", "error": err}


def send_whatsapp(jid, text):
    if CFG.dry_run:
        return True, "dry-run"
    if not (CFG.wa_base and CFG.wa_key and CFG.wa_session):
        return False, "WA-AKG não configurado (WA_AKG_BASE_URL / API_KEY / SESSION_ID)"
    digits = re.sub(r"\D", "", jid.split("@")[0])
    if not digits:
        return False, "JID inválido"
    target = urllib.parse.quote("%s@s.whatsapp.net" % digits, safe="")
    url = "%s/api/messages/%s/%s/send" % (
        CFG.wa_base, urllib.parse.quote(CFG.wa_session, safe=""), target,
    )
    data = json.dumps({"message": {"text": text}}).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, method="POST",
        headers={"Content-Type": "application/json", "X-API-Key": CFG.wa_key},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            if 200 <= resp.status < 300:
                return True, ""
            return False, "HTTP %s" % resp.status
    except urllib.error.HTTPError as exc:
        return False, "HTTP %s: %s" % (exc.code, exc.read()[:300])
    except Exception as exc:
        return False, str(exc)


def send_email(to_addr, subject, text):
    if CFG.dry_run:
        return True, "dry-run"
    if not (CFG.smtp_host and CFG.smtp_from):
        return False, "SMTP não configurado"
    msg = EmailMessage()
    msg["From"] = CFG.smtp_from
    msg["To"] = to_addr
    msg["Subject"] = subject
    msg.set_content(text)
    try:
        with smtplib.SMTP(CFG.smtp_host, CFG.smtp_port, timeout=25) as smtp:
            if CFG.smtp_tls:
                smtp.starttls()
            if CFG.smtp_user:
                smtp.login(CFG.smtp_user, CFG.smtp_pass)
            smtp.send_message(msg)
        return True, ""
    except Exception as exc:
        return False, str(exc)


# ---------------------------------------------------------------- consultas

def _scalar(conn, sql, args=()):
    row = conn.execute(sql, args).fetchone()
    return row[0] if row else 0


def dashboard_data(conn):
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat(timespec="seconds")
    return {
        "counts": {
            "companies": _scalar(conn, "SELECT COUNT(*) FROM companies"),
            "people": _scalar(conn, "SELECT COUNT(*) FROM people"),
            "open": _scalar(conn, "SELECT COUNT(*) FROM conversations WHERE status='open'"),
            "pending": _scalar(conn, "SELECT COUNT(*) FROM approvals WHERE status='pending'"),
            "events": _scalar(conn, "SELECT COUNT(*) FROM raw_events WHERE received_at>=?", (since,)),
            "errors": _scalar(conn, "SELECT COUNT(*) FROM raw_events WHERE status='error'"),
        },
        "pending": conn.execute(
            "SELECT a.*, p.name AS person_name, c.channel AS conv_channel"
            " FROM approvals a LEFT JOIN people p ON p.id=a.person_id"
            " LEFT JOIN conversations c ON c.id=a.conversation_id"
            " WHERE a.status='pending' ORDER BY a.created_at DESC LIMIT 8"
        ).fetchall(),
        "events": conn.execute(
            "SELECT * FROM raw_events ORDER BY received_at DESC LIMIT 10"
        ).fetchall(),
    }


def list_conversations(conn, limit=200):
    return conn.execute(
        "SELECT c.*, p.name AS person_name, co.name AS company_name,"
        " (SELECT body FROM messages m WHERE m.conversation_id=c.id"
        "   ORDER BY m.occurred_at DESC LIMIT 1) AS last_body,"
        " (SELECT direction FROM messages m WHERE m.conversation_id=c.id"
        "   ORDER BY m.occurred_at DESC LIMIT 1) AS last_direction,"
        " (SELECT COUNT(*) FROM messages m WHERE m.conversation_id=c.id) AS msg_count,"
        " (SELECT COUNT(*) FROM approvals a WHERE a.conversation_id=c.id"
        "   AND a.status='pending') AS pending"
        " FROM conversations c JOIN people p ON p.id=c.person_id"
        " LEFT JOIN companies co ON co.id=p.company_id"
        " ORDER BY c.last_message_at DESC LIMIT ?",
        (limit,),
    ).fetchall()


def get_conversation(conn, conv_id):
    conv = conn.execute(
        "SELECT c.*, p.name AS person_name, p.id AS pid, co.id AS company_id,"
        " co.name AS company_name FROM conversations c JOIN people p ON p.id=c.person_id"
        " LEFT JOIN companies co ON co.id=p.company_id WHERE c.id=?",
        (conv_id,),
    ).fetchone()
    if not conv:
        return None
    messages = conn.execute(
        "SELECT * FROM messages WHERE conversation_id=? ORDER BY occurred_at",
        (conv_id,),
    ).fetchall()
    approval = conn.execute(
        "SELECT * FROM approvals WHERE conversation_id=? ORDER BY created_at DESC LIMIT 1",
        (conv_id,),
    ).fetchone()
    return {"conv": conv, "messages": messages, "approval": approval}


def list_companies(conn):
    return conn.execute(
        "SELECT co.*,"
        " (SELECT COUNT(*) FROM people p WHERE p.company_id=co.id) AS people_count,"
        " (SELECT MAX(m.occurred_at) FROM messages m"
        "   JOIN conversations c ON c.id=m.conversation_id"
        "   JOIN people p ON p.id=c.person_id WHERE p.company_id=co.id) AS last_contact"
        " FROM companies co ORDER BY (last_contact IS NULL), last_contact DESC"
    ).fetchall()


def get_company(conn, company_id):
    summary = memory.build_summary(conn, company_id)
    summary["all_people"] = conn.execute(
        "SELECT p.id, p.name, co.name AS company_name FROM people p"
        " LEFT JOIN companies co ON co.id=p.company_id ORDER BY p.created_at DESC LIMIT 200"
    ).fetchall()
    return summary


def list_approvals(conn):
    return conn.execute(
        "SELECT a.*, p.name AS person_name, c.channel AS conv_channel"
        " FROM approvals a LEFT JOIN people p ON p.id=a.person_id"
        " LEFT JOIN conversations c ON c.id=a.conversation_id"
        " ORDER BY CASE a.status WHEN 'pending' THEN 0 ELSE 1 END, a.created_at DESC LIMIT 200"
    ).fetchall()


def list_events(conn, limit=200):
    return conn.execute(
        "SELECT * FROM raw_events ORDER BY received_at DESC LIMIT ?", (limit,)
    ).fetchall()


def reprocess_event(conn, event_id):
    row = conn.execute("SELECT * FROM raw_events WHERE id=?", (event_id,)).fetchone()
    if not row:
        return {"ok": False, "error": "not_found"}
    try:
        payload = json.loads(row["payload"])
    except ValueError:
        return {"ok": False, "error": "payload inválido"}
    try:
        if row["source"] == "sellbird":
            evt = nz.normalize_sellbird(payload, row["delivery_id"])
            result = _process_sellbird(conn, event_id, evt, allow_draft=False)
        else:
            evt = nz.normalize_wa(payload)
            if evt.get("ignore"):
                result = {"status": "ignored", "detail": evt["ignore"]}
            else:
                result = _process_wa(conn, event_id, evt, allow_draft=False)
        conn.execute(
            "UPDATE raw_events SET status=?, error=NULL, processed_at=? WHERE id=?",
            (result["status"], db.now(), event_id),
        )
        conn.commit()
        return {"ok": True, "status": result["status"]}
    except Exception as exc:
        conn.rollback()
        conn.execute(
            "UPDATE raw_events SET status='error', error=? WHERE id=?",
            (str(exc)[:800], event_id),
        )
        conn.commit()
        return {"ok": False, "error": str(exc)}


def seed(conn):
    if CFG.wa_session:
        conn.execute(
            "INSERT OR IGNORE INTO sending_accounts (id, channel, label, external_id,"
            " status, created_at) VALUES (?, 'whatsapp', ?, ?, 'configured', ?)",
            (db.uid("sac_"), "WA-AKG", CFG.wa_session, db.now()),
        )
        conn.commit()
