#!/usr/bin/env bash
# Provisiona uma VPS Ubuntu 22.04 limpa e sobe a stack do Mila.
#
# Uso (como root, a partir da pasta mila/ já copiada para o servidor):
#   bash scripts/deploy-vps.sh
#
# Pré-requisitos:
#   - Registros DNS de N8N_DOMAIN e WAAKG_DOMAIN apontando para o IP da VPS.
#   - Ter preenchido no .env: N8N_DOMAIN, WAAKG_DOMAIN, LETSENCRYPT_EMAIL e as
#     URLs de SELLBIRD_REPO_URL e WA_AKG_REPO_URL (a Loren é construída a partir de loren/).
#     (Na primeira execução o script cria o .env e gera os segredos.)
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"
COMPOSE_FILE="docker-compose.prod.yml"
NGINX_SITE="/etc/nginx/sites-available/mila.conf"

log() { printf '\n\033[1;34m==> %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33mAVISO: %s\033[0m\n' "$*" >&2; }
die() { printf '\n\033[1;31mERRO: %s\033[0m\n' "$*" >&2; exit 1; }
trap 'die "falha na linha $LINENO (comando: $BASH_COMMAND)"' ERR

[[ $EUID -eq 0 ]] || die "execute como root: sudo bash scripts/deploy-vps.sh"

# shellcheck disable=SC1091
. /etc/os-release
if [[ "${ID:-}" != "ubuntu" || "${VERSION_ID:-}" != "22.04" ]]; then
  warn "script testado em Ubuntu 22.04; sistema detectado: ${PRETTY_NAME:-desconhecido}"
fi

get_env() { grep -E "^$1=" .env | head -n1 | cut -d= -f2- || true; }

set_if_empty() {
  local key="$1" value="$2"
  if grep -qE "^${key}=$" .env; then
    sed -i "s|^${key}=$|${key}=${value}|" .env
  fi
}

install_base_packages() {
  log "Instalando pacotes base (git, UFW, Nginx, Certbot)"
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -y
  apt-get install -y ca-certificates curl gnupg git openssl ufw nginx certbot python3-certbot-nginx
}

install_docker() {
  if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
    log "Docker e Docker Compose já instalados"
    return
  fi
  log "Instalando Docker Engine e Compose plugin (repositório oficial)"
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -y
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  systemctl enable --now docker
}

configure_firewall() {
  log "Configurando UFW (somente 22, 80 e 443)"
  # Portas da stack estão em 127.0.0.1; não é preciso liberá-las aqui.
  ufw default deny incoming
  ufw default allow outgoing
  ufw allow 22/tcp comment 'SSH'
  ufw allow 80/tcp comment 'HTTP for certificate issuance and redirect'
  ufw allow 443/tcp comment 'HTTPS'
  ufw --force enable
  ufw status verbose
}

prepare_env() {
  if [[ ! -f .env ]]; then
    log "Criando .env a partir de .env.example"
    cp .env.example .env
    chmod 600 .env
  fi

  log "Gerando segredos ausentes no .env"
  set_if_empty POSTGRES_PASSWORD "$(openssl rand -hex 24)"
  set_if_empty N8N_ENCRYPTION_KEY "$(openssl rand -hex 32)"
  set_if_empty WEBHOOK_SHARED_SECRET "$(openssl rand -hex 32)"
  set_if_empty LOREN_API_KEY "$(openssl rand -hex 32)"
  set_if_empty AUTH_SECRET "$(openssl rand -hex 32)"
  set_if_empty SELLBIRD_ADMIN_PASSWORD "$(openssl rand -hex 16)"
  set_if_empty MYSQL_ROOT_PASSWORD "$(openssl rand -hex 24)"
  set_if_empty WA_AKG_WEBHOOK_SECRET "$(openssl rand -hex 32)"
  set_if_empty ADMIN_PASSWORD "$(openssl rand -hex 16)"

  local missing=()
  for key in N8N_DOMAIN WAAKG_DOMAIN ADMIN_EMAIL LETSENCRYPT_EMAIL WA_AKG_REPO_URL; do
    [[ -n "$(get_env "$key")" ]] || missing+=("$key")
  done
  # Sellbird: basta a pasta sellbird/app existir (código local) ou a URL estar definida
  for svc in sellbird; do
    if [[ ! -d "$svc/app" || -z "$(ls -A "$svc/app" 2>/dev/null)" ]]; then
      [[ -n "$(get_env "${svc^^}_REPO_URL")" ]] || missing+=("${svc^^}_REPO_URL (ou copie o código para $svc/app)")
    fi
  done
  if ((${#missing[@]} > 0)); then
    die "preencha no .env antes de continuar: ${missing[*]}"
  fi
  chmod 600 .env
}

clone_or_update() {
  local url="$1" dest="$2"
  if [[ -d "$dest" && ! -d "$dest/.git" && -n "$(ls -A "$dest" 2>/dev/null)" ]]; then
    log "Usando código local já presente em $dest (sem clonar)"
    return
  fi
  if [[ -d "$dest/.git" ]]; then
    log "Atualizando $dest"
    git -C "$dest" pull --ff-only
  else
    log "Clonando $url em $dest"
    git clone --depth 1 "$url" "$dest"
  fi
}

apply_wa_akg_patch() {
  # Patch da política Mila (anti-ban e build). Idempotente: o reset devolve o clone ao upstream antes do apply.
  local patch="$ROOT_DIR/wa-akg/patches/0001-mila-policy.patch"
  log "Aplicando patch da política Mila no WA-AKG"
  git -C wa-akg/app reset --hard -q
  git -C wa-akg/app apply --check "$patch"
  git -C wa-akg/app apply "$patch"
}

fetch_upstream_repos() {
  clone_or_update "$(get_env SELLBIRD_REPO_URL)" "sellbird/app"  # pode ser pasta local já copiada
  if [[ -d wa-akg/app/.git ]]; then git -C wa-akg/app reset --hard -q; fi
  clone_or_update "$(get_env WA_AKG_REPO_URL)" "wa-akg/app"
  apply_wa_akg_patch
}

start_stack() {
  log "Validando e subindo a stack"
  docker compose -f "$COMPOSE_FILE" config --quiet
  docker compose -f "$COMPOSE_FILE" up -d --build
  docker compose -f "$COMPOSE_FILE" ps
}

configure_nginx() {
  local n8n_domain waakg_domain email
  n8n_domain="$(get_env N8N_DOMAIN)"
  waakg_domain="$(get_env WAAKG_DOMAIN)"
  email="$(get_env LETSENCRYPT_EMAIL)"

  log "Configurando Nginx (reverse proxy) para $n8n_domain e $waakg_domain"
  cat > "$NGINX_SITE" <<EOF
# Gerado por scripts/deploy-vps.sh. Upstreams ficam só em 127.0.0.1.
server {
    listen 80;
    server_name ${n8n_domain};
    client_max_body_size 10m;
    location / {
        proxy_pass http://127.0.0.1:5678;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection "upgrade";
    }
}

server {
    listen 80;
    server_name ${waakg_domain};
    client_max_body_size 10m;
    location / {
        proxy_pass http://127.0.0.1:3000;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection "upgrade";
    }
}
EOF
  ln -sf "$NGINX_SITE" /etc/nginx/sites-enabled/mila.conf
  rm -f /etc/nginx/sites-enabled/default
  nginx -t
  systemctl reload nginx

  log "Emitindo certificados TLS (Let's Encrypt)"
  for domain in "$n8n_domain" "$waakg_domain"; do
    certbot --nginx --non-interactive --agree-tos --redirect -m "$email" -d "$domain"
  done
}

summary() {
  cat <<EOF

================================================================
Mila no ar.

Painel do Sellbird (NÃO é público). No seu computador, rode:
  ssh -L 5555:localhost:5555 $(logname 2>/dev/null || echo user)@<IP_DA_VPS>
  e acesse http://localhost:5555

n8n:   https://$(get_env N8N_DOMAIN)
WA-AKG: https://$(get_env WAAKG_DOMAIN)

Segredos estão em $ROOT_DIR/.env (permissão 600). Não os versione.

Checklist pós-deploy (manual):
  [ ] Sellbird acessível só pelo túnel SSH
  [ ] WA-AKG pareado com o WhatsApp e com o anti-ban ativo (verificar no código)
  [ ] n8n recebendo webhooks e gravando no Postgres
  [ ] API da Loren respondendo com o contexto da conta
  [ ] NENHUM disparo sem aprovação manual no Outbox
================================================================
EOF
}

main() {
  install_base_packages
  install_docker
  configure_firewall
  prepare_env
  fetch_upstream_repos
  start_stack
  configure_nginx
  summary
}

main "$@"
