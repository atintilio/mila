import hashlib
import hmac
import json
import os
import shutil
import tempfile
import time
import unittest

import db
import normalize as nz
import service
from config import CFG


def sellbird_payload(email="sam@example.com", text="Qual o preço?", delivery="evt_1",
                     event="reply.received", needs_you=True, company="Example Co"):
    return {
        "id": delivery,
        "type": event,
        "created_at": "2026-11-27T14:30:00",
        "api_version": "2026-11-22",
        "data": {
            "person": {"id": "p_1", "email": email, "name": "Sam Example",
                       "company": company, "stage": "prospect"},
            "intent": "question",
            "text": text,
            "conversation_id": "conv_" + email,
            "needs_you": needs_you,
        },
    }


def wa_payload(jid="5511999999999@s.whatsapp.net", text="Oi", msg_id="ABC1",
               from_me=False):
    return {
        "event": "message.received",
        "data": {
            "key": {"remoteJid": jid, "fromMe": from_me, "id": msg_id},
            "pushName": "Sam",
            "message": {"conversation": text},
            "messageTimestamp": 1767225600,
        },
    }


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "test.db")
        db.init(self.path)
        self.conn = db.connect(self.path)
        CFG.dry_run = True

    def tearDown(self):
        self.conn.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def count(self, sql, args=()):
        return self.conn.execute(sql, args).fetchone()[0]


class SignatureTests(unittest.TestCase):
    def test_valid(self):
        body = b'{"id":"evt_1"}'
        ts = int(time.time())
        sig = hmac.new(b"secret", ("%d." % ts).encode() + body, hashlib.sha256).hexdigest()
        ok, why = nz.verify_sellbird("secret", body, "t=%d,v1=%s" % (ts, sig), 300)
        self.assertTrue(ok, why)

    def test_tampered_body(self):
        body = b'{"id":"evt_1"}'
        ts = int(time.time())
        sig = hmac.new(b"secret", ("%d." % ts).encode() + body, hashlib.sha256).hexdigest()
        ok, why = nz.verify_sellbird("secret", b'{"id":"evt_2"}', "t=%d,v1=%s" % (ts, sig), 300)
        self.assertFalse(ok)
        self.assertEqual(why, "bad_signature")

    def test_replay_window(self):
        body = b"{}"
        ts = int(time.time()) - 900
        sig = hmac.new(b"secret", ("%d." % ts).encode() + body, hashlib.sha256).hexdigest()
        ok, why = nz.verify_sellbird("secret", body, "t=%d,v1=%s" % (ts, sig), 300)
        self.assertFalse(ok)
        self.assertEqual(why, "timestamp_out_of_window")


class NormalizeTests(unittest.TestCase):
    def test_sellbird_fields(self):
        evt = nz.normalize_sellbird(sellbird_payload(), "evt_1")
        self.assertEqual(evt["delivery_id"], "evt_1")
        self.assertEqual(evt["type"], "reply.received")
        self.assertEqual(evt["person"]["email"], "sam@example.com")
        self.assertTrue(evt["needs_you"])

    def test_wa_from_me_is_ignored(self):
        self.assertEqual(nz.normalize_wa(wa_payload(from_me=True))["ignore"], "from_me")

    def test_wa_group_is_ignored(self):
        self.assertEqual(
            nz.normalize_wa(wa_payload(jid="1203630@g.us"))["ignore"], "group")

    def test_wa_media_caption(self):
        payload = wa_payload()
        payload["data"]["message"] = {"imageMessage": {"caption": "segue a proposta"}}
        evt = nz.normalize_wa(payload)
        self.assertEqual(evt["text"], "segue a proposta")
        self.assertEqual(evt["media_kind"], "image")

    def test_wa_extended_text(self):
        payload = wa_payload()
        payload["data"]["message"] = {"extendedTextMessage": {"text": "qual o valor?"}}
        self.assertEqual(nz.normalize_wa(payload)["text"], "qual o valor?")

    def test_intent(self):
        self.assertEqual(nz.classify_intent("Não tenho certeza, qual o preço?"), "question")
        self.assertEqual(nz.classify_intent("Não tenho interesse, obrigado"), "not_interested")
        self.assertEqual(nz.classify_intent("Pare, por favor"), "optout")
        self.assertEqual(nz.classify_intent("Estou de férias"), "out_of_office")
        self.assertEqual(nz.classify_intent("Podemos marcar uma call?"), "interested")


class IngestTests(Base):
    def test_dedupe_by_delivery(self):
        payload = sellbird_payload()
        first = service.ingest_sellbird(self.conn, payload, "evt_1")
        second = service.ingest_sellbird(self.conn, payload, "evt_1")
        self.assertEqual(first["status"], "processed")
        self.assertEqual(second["status"], "duplicate")
        self.assertEqual(self.count("SELECT COUNT(*) FROM messages"), 1)
        self.assertEqual(self.count("SELECT COUNT(*) FROM raw_events"), 1)

    def test_unknown_whatsapp_has_no_company(self):
        res = service.ingest_wa(self.conn, wa_payload())
        self.assertEqual(res["status"], "processed")
        self.assertEqual(
            self.count("SELECT COUNT(*) FROM people WHERE company_id IS NULL"), 1)

    def test_from_me_does_not_create_message(self):
        service.ingest_wa(self.conn, wa_payload(from_me=True))
        self.assertEqual(self.count("SELECT COUNT(*) FROM messages"), 0)

    def test_optout_suppresses_and_skips_draft(self):
        service.ingest_sellbird(
            self.conn, sellbird_payload(email="stop@example.com", text="Pare, por favor",
                                        delivery="evt_o"), "evt_o")
        self.assertEqual(self.count("SELECT COUNT(*) FROM suppressions"), 1)
        self.assertEqual(self.count("SELECT COUNT(*) FROM approvals"), 0)

    def test_reprocess_is_idempotent(self):
        res = service.ingest_wa(self.conn, wa_payload())
        self.assertEqual(self.count("SELECT COUNT(*) FROM approvals"), 1)
        service.reprocess_event(self.conn, res["event_id"])
        self.assertEqual(self.count("SELECT COUNT(*) FROM approvals"), 1)
        self.assertEqual(self.count("SELECT COUNT(*) FROM messages"), 1)


class ApprovalTests(Base):
    def test_approve_whatsapp_dry_run(self):
        service.ingest_wa(self.conn, wa_payload(text="Qual o preço?"))
        approval = self.conn.execute(
            "SELECT * FROM approvals WHERE status='pending'").fetchone()
        res = service.decide_approval(self.conn, approval["id"], "approve")
        self.assertTrue(res["ok"])
        self.assertEqual(res["status"], "sent")
        self.assertEqual(
            self.count("SELECT COUNT(*) FROM messages WHERE direction='outbound'"), 1)

    def test_reject(self):
        service.ingest_wa(self.conn, wa_payload(text="Qual o preço?"))
        approval = self.conn.execute(
            "SELECT * FROM approvals WHERE status='pending'").fetchone()
        res = service.decide_approval(self.conn, approval["id"], "reject", reason="tom")
        self.assertEqual(res["status"], "rejected")
        self.assertEqual(self.count("SELECT COUNT(*) FROM messages WHERE direction='outbound'"), 0)


class IdentityTests(Base):
    def test_same_email_is_one_person(self):
        service.ingest_sellbird(self.conn, sellbird_payload(), "evt_a")
        service.ingest_sellbird(self.conn, sellbird_payload(text="Outra", delivery="evt_b"), "evt_b")
        self.assertEqual(self.count("SELECT COUNT(*) FROM people"), 1)
        self.assertEqual(self.count("SELECT COUNT(*) FROM conversations"), 1)

    def test_merge_cross_channel(self):
        service.ingest_sellbird(self.conn, sellbird_payload(), "evt_m")
        service.ingest_wa(self.conn, wa_payload())
        email_pid = self.conn.execute(
            "SELECT person_id FROM person_identities WHERE channel='email'").fetchone()[0]
        wa_pid = self.conn.execute(
            "SELECT person_id FROM person_identities WHERE channel='whatsapp'").fetchone()[0]
        self.assertNotEqual(email_pid, wa_pid)
        service.merge_people(self.conn, wa_pid, email_pid)
        self.conn.commit()
        self.assertEqual(
            self.count("SELECT COUNT(*) FROM person_identities WHERE person_id=?", (email_pid,)), 2)
        self.assertEqual(self.count("SELECT COUNT(*) FROM people WHERE id=?", (wa_pid,)), 0)


if __name__ == "__main__":
    unittest.main()
