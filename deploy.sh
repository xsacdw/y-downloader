#!/usr/bin/env bash
set -euo pipefail

# ============================================================
# YouTube Downloader - Oracle Cloud ARM Deploy Script
# ============================================================

DOMAIN="${1:-}"
FRONTEND_DOMAIN="${2:-}"
APP_DIR="/opt/yt-downloader"
SERVICE_NAME="yt-downloader"
NGINX_CONF="/etc/nginx/sites-available/${SERVICE_NAME}"

# --- Colors ---
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

info()    { echo -e "${BLUE}[INFO]${NC}  $*"; }
success() { echo -e "${GREEN}[OK]${NC}    $*"; }
warn()    { echo -e "${YELLOW}[WARN]${NC}  $*"; }
error()   { echo -e "${RED}[ERROR]${NC} $*"; exit 1; }

# --- Root check ---
if [[ "$EUID" -ne 0 ]]; then
    error "This script must be run as root. Use: sudo bash deploy.sh [DOMAIN]"
fi

# --- Domain info ---
if [[ -z "$DOMAIN" ]]; then
    warn "No domain provided. Skipping SSL setup."
    warn "Usage: sudo bash deploy.sh <api-domain> [frontend-domain]"
    warn "Example: sudo bash deploy.sh api.example.com yt-downloader.pages.dev"
else
    info "API Domain: ${DOMAIN}"
    [[ -n "$FRONTEND_DOMAIN" ]] && info "Frontend Domain: ${FRONTEND_DOMAIN}"
fi

# ============================================================
# 1. System update
# ============================================================
info "Updating system packages..."
apt update && apt upgrade -y
success "System updated."

# ============================================================
# 2. Install dependencies
# ============================================================
info "Installing system dependencies..."
apt install -y \
    software-properties-common \
    python3.11 \
    python3.11-venv \
    python3-pip \
    ffmpeg \
    nginx \
    certbot \
    python3-certbot-nginx \
    ufw
success "Dependencies installed."

# ============================================================
# 3. Create app directory and copy files
# ============================================================
info "Setting up application directory: ${APP_DIR}"
mkdir -p "${APP_DIR}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
for f in server.py config.py downloader.py transcriber.py utils.py dependencies.py index.html requirements.txt; do
    if [[ -f "${SCRIPT_DIR}/${f}" ]]; then
        cp "${SCRIPT_DIR}/${f}" "${APP_DIR}/"
    else
        warn "File not found: ${f}"
    fi
done

chown -R www-data:www-data "${APP_DIR}"
success "Application files copied."

# ============================================================
# 4. Python virtual environment
# ============================================================
info "Creating Python virtual environment..."
python3.11 -m venv "${APP_DIR}/venv"
"${APP_DIR}/venv/bin/pip" install --upgrade pip
"${APP_DIR}/venv/bin/pip" install -r "${APP_DIR}/requirements.txt"
success "Python environment ready."

# ============================================================
# 5. Systemd service
# ============================================================
info "Creating systemd service..."

CORS_ORIGIN="*"
if [[ -n "$FRONTEND_DOMAIN" ]]; then
    CORS_ORIGIN="https://${FRONTEND_DOMAIN}"
elif [[ -n "$DOMAIN" ]]; then
    CORS_ORIGIN="https://${DOMAIN}"
fi

cat > "/etc/systemd/system/${SERVICE_NAME}.service" <<EOF
[Unit]
Description=YouTube Downloader API
After=network.target

[Service]
Type=simple
User=www-data
WorkingDirectory=${APP_DIR}
ExecStart=${APP_DIR}/venv/bin/uvicorn server:app --host 127.0.0.1 --port 8000
Restart=always
RestartSec=5
Environment=CORS_ORIGINS=${CORS_ORIGIN}

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
success "Systemd service created."

# ============================================================
# 6. Nginx configuration
# ============================================================
info "Configuring Nginx..."

SERVER_NAME="${DOMAIN:-_}"

cat > "${NGINX_CONF}" <<EOF
server {
    listen 80;
    server_name ${SERVER_NAME};

    client_max_body_size 500m;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;

        # WebSocket support
        proxy_http_version 1.1;
        proxy_set_header Upgrade \$http_upgrade;
        proxy_set_header Connection "upgrade";
    }
}
EOF

ln -sf "${NGINX_CONF}" /etc/nginx/sites-enabled/${SERVICE_NAME}
rm -f /etc/nginx/sites-enabled/default

nginx -t || error "Nginx configuration test failed."
systemctl reload nginx
success "Nginx configured."

# ============================================================
# 7. Firewall (UFW)
# ============================================================
info "Configuring firewall..."
ufw allow 22/tcp
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable
success "Firewall configured."

# ============================================================
# 8. SSL certificate (if domain provided)
# ============================================================
if [[ -n "$DOMAIN" ]]; then
    info "Obtaining SSL certificate for ${DOMAIN}..."
    certbot --nginx -d "${DOMAIN}" \
        --non-interactive \
        --agree-tos \
        --email "admin@${DOMAIN}" \
        || warn "Certbot failed. You can retry manually: certbot --nginx -d ${DOMAIN}"
    success "SSL certificate obtained."
fi

# ============================================================
# 9. Cron job for temp file cleanup
# ============================================================
info "Setting up cleanup cron job..."

CRON_CMD="find /tmp -name 'yt_web_*' -type f -mmin +60 -delete"
CRON_LINE="0 * * * * ${CRON_CMD}"

(crontab -l 2>/dev/null | grep -v "yt_web_" ; echo "${CRON_LINE}") | crontab -
success "Hourly cleanup cron job installed."

# ============================================================
# 10. Start service
# ============================================================
info "Starting ${SERVICE_NAME} service..."
systemctl enable "${SERVICE_NAME}"
systemctl start "${SERVICE_NAME}"
success "Service started."

# ============================================================
# Done
# ============================================================
echo ""
echo -e "${GREEN}============================================================${NC}"
echo -e "${GREEN}  Deployment complete!${NC}"
echo -e "${GREEN}============================================================${NC}"

if [[ -n "$DOMAIN" ]]; then
    echo -e "  URL: ${BLUE}https://${DOMAIN}${NC}"
else
    echo -e "  URL: ${BLUE}http://$(hostname -I | awk '{print $1}')${NC}"
fi

echo ""
echo -e "  Service status:  systemctl status ${SERVICE_NAME}"
echo -e "  Service logs:    journalctl -u ${SERVICE_NAME} -f"
echo -e "  Nginx logs:      tail -f /var/log/nginx/access.log"
echo ""
