#!/usr/bin/env python3
"""Mila: webhooks, CRM e fila de aprovação em um processo."""
import hashlib
import hmac
import json
import os
import re
import signal
import sys
import traceback
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import db
import normalize as nz
import service
import ui
from config import CFG


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class Handler(BaseHTTPRequestHandler):
    server_version = "Mila/0.1"
    protocol_version = "HTTP/1.1"

    # ------------------------------------------------------------ utilidades

    def log_message(self, fmt, *args):
        sys.stdout.write("[%s] %s\n" % (datetime.now().strftime("%H:%M:%S"), fmt % args))
        sys.stdout.flush()

    def _conn(self):
        return db.connect(CFG.db_path)

    def _body(self):
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length) if length else b""

    def _send(self, payload, status, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(payload)

    def _html(self, text, status=200):
        self._send(text.encode("utf-8"), status, "text/html; charset=utf-8")

    def _json(self, obj, status=200):
        self._send(json.dumps(obj, ensure_ascii=False).encode("utf-8"), status,
                   "application/json; charset=utf-8")

    def _redirect(self, location):
        self.send_response(303)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _not_found(self):
        self._html(ui.layout("404", '<div class="panel"><div class="empty">'
                                    "Página não encontrada.</div></div>"), 404)

    # ------------------------------------------------------------ GET

    def do_GET(self):
        parsed = urlparse(self.path)
        path, query = parsed.path, parse_qs(parsed.query)
        try:
            self._get(path, query)
        except Exception:
            traceback.print_exc()
            self._html('<div class="panel"><div class="empty">Erro interno. Veja o terminal.</div></div>', 500)

    def _get(self, path, query):
        if path == "/favicon.ico":
            self.send_response(204)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        conn = self._conn()
        try:
            if path == "/":
                return self._html(ui.page_dashboard(service.dashboard_data(conn)))
            if path == "/inbox":
                return self._html(ui.page_inbox(service.list_conversations(conn)))
            if path == "/accounts":
                return self._html(ui.page_accounts(service.list_companies(conn)))
            if path == "/approvals":
                return self._html(ui.page_approvals(service.list_approvals(conn)))
            if path == "/events":
                return self._html(ui.page_events(service.list_events(conn)))
            if path == "/settings":
                suppressions = conn.execute(
                    "SELECT * FROM suppressions ORDER BY created_at DESC"
                ).fetchall()
                accounts = conn.execute("SELECT * FROM sending_accounts").fetchall()
                return self._html(ui.page_settings(CFG, suppressions, accounts))
            if path == "/health":
                data = service.dashboard_data(conn)["counts"]
                data["sellbird_secret"] = bool(CFG.sellbird_secret)
                data["wa_token"] = bool(CFG.wa_token)
                data["dry_run"] = CFG.dry_run
                return self._json({"ok": True, "db": CFG.db_path, **data})

            m = re.match(r"^/conversation/([A-Za-z0-9_]+)$", path)
            if m:
                data = service.get_conversation(conn, m.group(1))
                if not data:
                    return self._not_found()
                return self._html(ui.page_conversation(data))

            m = re.match(r"^/account/([A-Za-z0-9_]+)$", path)
            if m:
                data = service.get_company(conn, m.group(1))
                if not data.get("company"):
                    return self._not_found()
                return self._html(ui.page_account(data))

            return self._not_found()
        finally:
            conn.close()

    # ------------------------------------------------------------ POST

    def do_POST(self):
        parsed = urlparse(self.path)
        path, query = parsed.path, parse_qs(parsed.query)
        raw = self._body()
        try:
            self._post(path, query, raw)
        except Exception:
            traceback.print_exc()
            self._json({"ok": False, "error": "internal_error"}, 500)

    def _post(self, path, query, raw):
        if path == "/webhooks/sellbird":
            return self._webhook_sellbird(raw)
        if path == "/webhooks/wa-akg":
            return self._webhook_wa(raw, query)

        form = {k: v[0] for k, v in parse_qs(
            raw.decode("utf-8", "replace"), keep_blank_values=True).items()}

        conn = self._conn()
        try:
            m = re.match(r"^/api/approvals/([A-Za-z0-9_]+)/decide$", path)
            if m:
                aid = m.group(1)
                row = conn.execute(
                    "SELECT conversation_id FROM approvals WHERE id=?", (aid,)
                ).fetchone()
                service.decide_approval(
                    conn, aid, form.get("action", ""), form.get("body"),
                    CFG.operator, form.get("reason"),
                )
                target = "/approvals"
                if row and row["conversation_id"]:
                    target = "/conversation/" + row["conversation_id"]
                return self._redirect(target)

            m = re.match(r"^/api/events/([A-Za-z0-9_]+)/reprocess$", path)
            if m:
                service.reprocess_event(conn, m.group(1))
                return self._redirect("/events")

            if path == "/api/suppressions":
                service.add_suppression(
                    conn, form.get("channel", "email"), form.get("value", ""),
                    form.get("reason", ""),
                )
                conn.commit()
                return self._redirect("/settings")

            if path == "/api/people/merge":
                service.merge_people(
                    conn, form.get("source_id", ""), form.get("target_id", "")
                )
                conn.commit()
                return self._redirect("/accounts")

            return self._not_found()
        finally:
            conn.close()

    # ------------------------------------------------------------ webhooks

    def _webhook_sellbird(self, raw):
        if not CFG.sellbird_secret:
            return self._json(
                {"ok": False, "error": "configure SELLBIRD_WEBHOOK_SECRET no .env"}, 503)
        ok, why = nz.verify_sellbird(
            CFG.sellbird_secret, raw, self.headers.get("Sellbird-Signature"),
            CFG.sellbird_skew,
        )
        if not ok:
            self.log_message("sellbird assinatura rejeitada: %s", why)
            return self._json({"ok": False, "error": why}, 401)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except ValueError:
            return self._json({"ok": False, "error": "invalid_json"}, 400)
        delivery = self.headers.get("Sellbird-Delivery") or payload.get("id")
        if not delivery:
            return self._json({"ok": False, "error": "missing_delivery_id"}, 400)
        conn = self._conn()
        try:
            res = service.ingest_sellbird(conn, payload, delivery)
        finally:
            conn.close()
        self.log_message("sellbird %s -> %s", payload.get("type"), res.get("status"))
        return self._json(res, 200)

    def _webhook_wa(self, raw, query):
        if not CFG.wa_token:
            return self._json(
                {"ok": False, "error": "configure WA_AKG_WEBHOOK_TOKEN no .env"}, 503)
        token = (
            self.headers.get("X-Webhook-Token")
            or (query.get("token") or [""])[0]
            or (self.headers.get("Authorization") or "").replace("Bearer ", "")
        )
        signature = self.headers.get("X-Webhook-Signature") or ""
        authorized = False
        if signature.startswith("sha256="):
            expected = hmac.new(
                CFG.wa_token.encode("utf-8"), raw, hashlib.sha256
            ).hexdigest()
            authorized = hmac.compare_digest(signature[7:], expected)
        elif token:
            authorized = hmac.compare_digest(
                token.encode("utf-8"), CFG.wa_token.encode("utf-8"))
        if not authorized:
            return self._json({"ok": False, "error": "unauthorized"}, 401)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except ValueError:
            return self._json({"ok": False, "error": "invalid_json"}, 400)
        conn = self._conn()
        try:
            res = service.ingest_wa(conn, payload)
        finally:
            conn.close()
        self.log_message("wa-akg -> %s", res.get("status"))
        return self._json(res, 200)


def main():
    os.makedirs(os.path.dirname(CFG.db_path), exist_ok=True)
    db.init(CFG.db_path)
    conn = db.connect(CFG.db_path)
    try:
        service.seed(conn)
    finally:
        conn.close()

    print("\n  Mila — Motor Inteligente de Leads")
    print("  http://%s:%d" % (CFG.host, CFG.port))
    print("  db: %s" % CFG.db_path)
    if not CFG.sellbird_secret:
        print("  ! SELLBIRD_WEBHOOK_SECRET não configurado (webhook do Sellbird recusa)")
    if not CFG.wa_token:
        print("  ! WA_AKG_WEBHOOK_TOKEN não configurado (webhook do WA-AKG recusa)")
    if CFG.dry_run:
        print("  ! DRY_RUN ligado: aprovações não enviam de verdade")
    print("  Ctrl+C para parar\n")

    server = Server((CFG.host, CFG.port), Handler)

    def _term(signum, frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, _term)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n  parado.")


if __name__ == "__main__":
    main()
