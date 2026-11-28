#!/usr/bin/env python3
"""Dispara eventos de teste contra o app local.

Uso: python3 scripts/simulate.py
"""
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from config import CFG  # noqa: E402


def post(path, raw, headers):
    req = urllib.request.Request(
        CFG.public_base_url + path, data=raw, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            print("  %s -> %s %s" % (path, resp.status, resp.read().decode()[:200]))
    except urllib.error.HTTPError as exc:
        print("  %s -> %s %s" % (path, exc.code, exc.read().decode()[:200]))
    except Exception as exc:
        print("  %s -> erro: %s" % (path, exc))


def sellbird(payload, delivery):
    if not CFG.sellbird_secret:
        print("  ! defina SELLBIRD_WEBHOOK_SECRET no .env")
        return
    raw = json.dumps(payload).encode()
    ts = int(time.time())
    sig = hmac.new(
        CFG.sellbird_secret.encode(), ("%d." % ts).encode() + raw, hashlib.sha256
    ).hexdigest()
    post("/webhooks/sellbird", raw, {
        "Content-Type": "application/json",
        "Sellbird-Event": payload["type"],
        "Sellbird-Delivery": delivery,
        "Sellbird-Signature": "t=%d,v1=%s" % (ts, sig),
    })


def wa(payload):
    if not CFG.wa_token:
        print("  ! defina WA_AKG_WEBHOOK_TOKEN no .env")
        return
    post("/webhooks/wa-akg", json.dumps(payload).encode(), {
        "Content-Type": "application/json",
        "X-Webhook-Token": CFG.wa_token,
    })


def main():
    print("Simulando eventos em %s" % CFG.public_base_url)

    email = {
        "id": "evt_demo_email",
        "type": "reply.received",
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "api_version": "2026-11-22",
        "data": {
            "person": {"id": "p_demo", "email": "sam@example.com",
                       "name": "Sam Example", "company": "Example Co"},
            "intent": "question",
            "text": "Qual o preço para 20 licenças?",
            "conversation_id": "conv_demo_email",
            "needs_you": True,
        },
    }
    print("\n1) Reply de e-mail (Sellbird, assinado)")
    sellbird(email, "evt_demo_email")

    print("\n2) Mesmo evento de novo (deve dar duplicate)")
    sellbird(email, "evt_demo_email")

    print("\n3) WhatsApp inbound")
    wa({
        "event": "message.received",
        "data": {
            "key": {"remoteJid": "5511999999999@s.whatsapp.net",
                    "fromMe": False, "id": "WA_DEMO_1"},
            "pushName": "Sam Example",
            "message": {"conversation": "Consegue me mandar uma proposta?"},
            "messageTimestamp": int(time.time()),
        },
    })

    print("\n4) WhatsApp fromMe (deve ser ignorado)")
    wa({
        "event": "message.received",
        "data": {
            "key": {"remoteJid": "5511999999999@s.whatsapp.net",
                    "fromMe": True, "id": "WA_DEMO_2"},
            "message": {"conversation": "resposta enviada por mim"},
        },
    })

    print("\nAbra %s e veja Inbox / Aprovações." % CFG.public_base_url)


if __name__ == "__main__":
    main()
