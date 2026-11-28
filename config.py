"""Configuração local. Lê .env (se existir) e variáveis de ambiente."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def _load_dotenv(path):
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


_load_dotenv(ROOT / ".env")


def _s(key, default=""):
    return os.environ.get(key, default)


def _b(key, default=False):
    value = os.environ.get(key)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


class Config:
    def __init__(self):
        self.root = ROOT
        self.host = _s("HOST", "127.0.0.1")
        self.port = int(_s("PORT", "8787"))
        self.operator = _s("OPERATOR_NAME", "Operador")

        db_path = _s("DB_PATH", "data/app.db")
        p = Path(db_path)
        self.db_path = str(p if p.is_absolute() else (ROOT / p))
        self.public_base_url = _s(
            "PUBLIC_BASE_URL", "http://%s:%d" % (self.host, self.port)
        ).rstrip("/")

        # Sellbird
        self.sellbird_secret = _s("SELLBIRD_WEBHOOK_SECRET")
        self.sellbird_skew = int(_s("SELLBIRD_MAX_SKEW_SECONDS", "300"))

        # WA-AKG
        self.wa_token = _s("WA_AKG_WEBHOOK_TOKEN")
        self.wa_base = _s("WA_AKG_BASE_URL", "http://127.0.0.1:3000").rstrip("/")
        self.wa_key = _s("WA_AKG_API_KEY")
        self.wa_session = _s("WA_AKG_SESSION_ID")

        # Comportamento
        self.dry_run = _b("DRY_RUN", False)

        # SMTP opcional (sem isso, e-mail aprovado fica para o Outbox do Sellbird)
        self.smtp_host = _s("SMTP_HOST")
        self.smtp_port = int(_s("SMTP_PORT", "587"))
        self.smtp_user = _s("SMTP_USER")
        self.smtp_pass = _s("SMTP_PASS")
        self.smtp_from = _s("SMTP_FROM")
        self.smtp_tls = _b("SMTP_TLS", True)


CFG = Config()
