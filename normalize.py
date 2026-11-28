"""Normalização dos payloads reais de Sellbird e WA-AKG.

Contratos conferidos em 27/11/2026:
- Sellbird: docs/events.md (envelope {id,type,created_at,api_version,data},
  header Sellbird-Delivery estável entre retries, assinatura t=...,v1=...).
- WA-AKG: docs/API_DOCUMENTATION.md (key.remoteJid, key.fromMe, key.id).
"""
import hashlib
import hmac
import re
import time
from datetime import datetime, timezone


def iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def parse_ts(value, default=None):
    if value is None or value == "":
        return default
    if isinstance(value, (int, float)):
        v = float(value)
        if v > 1e12:  # milissegundos
            v /= 1000.0
        return datetime.fromtimestamp(v, timezone.utc)
    s = str(value).strip()
    if s.isdigit():
        return parse_ts(int(s), default)
    s = s.replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return default
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


# ---------------------------------------------------------------- Sellbird

def verify_sellbird(secret, raw_body, header, max_skew=300, now_ts=None):
    """Retorna (ok, motivo). Assinatura = HMAC-SHA256(t + '.' + body)."""
    if not secret:
        return False, "secret_not_configured"
    if not header:
        return False, "missing_signature"
    parts = {}
    for item in header.split(","):
        if "=" in item:
            k, v = item.split("=", 1)
            parts[k.strip()] = v.strip()
    t, v1 = parts.get("t"), parts.get("v1")
    if not t or not v1:
        return False, "malformed_signature"
    try:
        ts = int(t)
    except ValueError:
        return False, "bad_timestamp"
    current = int(now_ts if now_ts is not None else time.time())
    if max_skew and abs(current - ts) > max_skew:
        return False, "timestamp_out_of_window"
    expected = hmac.new(
        secret.encode("utf-8"), t.encode("utf-8") + b"." + raw_body, hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(expected, v1):
        return False, "bad_signature"
    return True, "ok"


def normalize_sellbird(payload, delivery_id=None):
    data = payload.get("data") or {}
    person = data.get("person") or {}
    return {
        "source": "sellbird",
        "delivery_id": delivery_id or payload.get("id") or "",
        "type": payload.get("type") or "",
        "occurred_at": iso(parse_ts(payload.get("created_at"), datetime.now(timezone.utc))),
        "person": {
            "external_id": person.get("id"),
            "email": (person.get("email") or "").strip().lower() or None,
            "name": person.get("name") or None,
            "company": person.get("company") or None,
            "stage": person.get("stage") or None,
        },
        "conversation_id": data.get("conversation_id"),
        "intent": data.get("intent"),
        "text": data.get("text") or "",
        "needs_you": bool(data.get("needs_you")),
        "subject": data.get("subject"),
        "meeting": data.get("meeting"),
        "raw": payload,
    }


# ---------------------------------------------------------------- WA-AKG

def _wa_text(msg):
    """Extrai texto e tipo de mídia dos formatos conhecidos do Baileys."""
    if isinstance(msg, str):
        return msg, None
    if not isinstance(msg, dict):
        return "", None
    if isinstance(msg.get("conversation"), str):
        return msg["conversation"], None
    for kind in (
        "extendedTextMessage", "imageMessage", "videoMessage",
        "documentMessage", "audioMessage", "stickerMessage",
    ):
        block = msg.get(kind)
        if isinstance(block, dict):
            if kind == "extendedTextMessage":
                return block.get("text") or "", None
            return block.get("caption") or "", kind.replace("Message", "")
    for kind in ("buttonsResponseMessage", "listResponseMessage", "templateButtonReplyMessage"):
        block = msg.get(kind)
        if isinstance(block, dict):
            return (
                block.get("selectedDisplayText")
                or block.get("title")
                or block.get("selectedId")
                or "",
                None,
            )
    text = msg.get("text")
    if isinstance(text, dict):
        return text.get("body") or "", None
    if isinstance(text, str):
        return text, None
    return "", None


WA_MEDIA_TYPES = {
    "IMAGE": "image",
    "VIDEO": "video",
    "AUDIO": "audio",
    "DOCUMENT": "document",
    "STICKER": "sticker",
}


def normalize_wa(payload):
    data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
    key = data.get("key") or payload.get("key") or {}
    from_me = bool(key.get("fromMe", data.get("fromMe", payload.get("fromMe", False))))
    remote = (
        key.get("remoteJid")
        or data.get("remoteJid")
        or data.get("from")
        or payload.get("remoteJid")
        or ""
    )
    chat_type = str(data.get("chatType") or "").upper()
    # Alguns contatos vêm como @lid; o JID de telefone costuma vir em "from".
    if remote.endswith("@lid") and str(data.get("from") or "").endswith("@s.whatsapp.net"):
        remote = data["from"]
    message = data.get("message") or payload.get("message")
    if message is None and isinstance(data.get("text"), (str, dict)):
        message = data

    if from_me:
        return {"ignore": "from_me"}
    if not remote:
        return {"ignore": "no_remote_jid"}
    if data.get("isGroup") or chat_type == "GROUP" or remote.endswith("@g.us"):
        return {"ignore": "group"}
    if chat_type in ("STATUS", "NEWSLETTER") or remote == "status@broadcast" \
            or remote.endswith("@broadcast"):
        return {"ignore": "broadcast"}

    text, media = _wa_text(message)
    # Formato simplificado do webhook do WA-AKG: {type, content, caption}.
    if not text and isinstance(data.get("content"), str):
        text = data["content"]
    if not text and isinstance(data.get("caption"), str):
        text = data["caption"]
    if not media:
        media = WA_MEDIA_TYPES.get(str(data.get("type") or "").upper())
    msg_id = key.get("id") or data.get("messageId") or payload.get("messageId")
    ts = data.get("messageTimestamp") or payload.get("timestamp") or payload.get("time")
    when = iso(parse_ts(ts, datetime.now(timezone.utc)))
    if not msg_id:
        digest = hashlib.sha256((remote + "|" + text + "|" + when).encode()).hexdigest()[:20]
        msg_id = "wa_" + digest

    digits = re.sub(r"\D", "", remote.split("@")[0])
    push = data.get("pushName") or payload.get("pushName") or None
    return {
        "source": "wa_akg",
        "delivery_id": str(msg_id),
        "type": payload.get("event") or payload.get("type") or "message.received",
        "occurred_at": when,
        "person": {
            "external_id": remote,
            "phone": ("+" + digits) if digits else None,
            "name": push,
            "company": None,
        },
        "conversation_id": remote,
        "text": text,
        "media_kind": media,
        "needs_you": True,
        "raw": payload,
    }


# ---------------------------------------------------------------- intenção

OPTOUT = [
    r"\bpare\b", r"descadastr", r"remover (meu|o) (contato|n[uú]mero)",
    r"n[aã]o quero (mais )?receber", r"\bunsubscribe\b", r"\bopt[- ]?out\b",
    r"n[aã]o me (envie|mande|contate) mais",
]
NOT_INTERESTED = [
    r"n[aã]o tenho interesse", r"sem interesse", r"n[aã]o (quero|preciso)",
    r"j[aá] (temos|trabalhamos)", r"no thanks", r"not interested",
]
OUT_OF_OFFICE = [
    r"f[eé]rias", r"ausente", r"out of office", r"retornarei", r"de licen[cç]a",
    r"estou viajando",
]
REFERRAL = [r"indic(a|ou|ação)", r"falar com (o|a) ", r"melhor pessoa"]
INTERESTED = [
    r"tenho interesse", r"podemos (marcar|conversar)", r"me manda",
    r"quero saber", r"agendar", r"reuni[aã]o", r"\bcall\b", r"proposta",
]


def _matches(patterns, text):
    return any(re.search(p, text) for p in patterns)


def is_optout(text):
    return _matches(OPTOUT, (text or "").lower())


def classify_intent(text):
    t = (text or "").lower().strip()
    if not t:
        return "other"
    if _matches(OPTOUT, t):
        return "optout"
    if _matches(OUT_OF_OFFICE, t):
        return "out_of_office"
    if _matches(NOT_INTERESTED, t):
        return "not_interested"
    if _matches(REFERRAL, t):
        return "referral"
    if _matches(INTERESTED, t):
        return "interested"
    if "?" in t or _matches([r"pre[cç]o", r"valor", r"quanto", r"or[cç]amento"], t):
        return "question"
    return "other"
