#!/usr/bin/env bash
# E-Kitobni Ubuntu/Debian serverga o'rnatadi va doim yoniq xizmat qilib qo'yadi.
# Oldin loyiha papkasi /opt/ekitob ga ko'chirilgan bo'lsin, keyin:
#     sudo bash /opt/ekitob/joylash/ornat.sh [domen]
# Domen berilmasa, server IP siga mos bepul nom (IP.sslip.io) ishlatiladi.
# MUHIM: bot bir vaqtda faqat bitta joyda ishlaydi, kompyuterdagisini oldin to'xtating.
set -euo pipefail
P=/opt/ekitob
[ "$(id -u)" = 0 ] || { echo "sudo bilan ishga tushiring"; exit 1; }
[ -f "$P/.env" ] && [ -f "$P/katalog.json" ] || { echo "$P da loyiha fayllari to'liq emas"; exit 1; }
if ss -ltnH '( sport = :80 or sport = :443 )' | grep -q . && ! systemctl is-active --quiet caddy; then
  echo "80 yoki 443-port band: bu serverda boshqa sayt bor. Unga tegmaslik uchun to'xtadim."; exit 1
fi

apt-get update -q
apt-get install -y -q python3 python3-venv caddy curl

DOMEN="${1:-$(curl -4 -fsS https://api.ipify.org | tr . -).sslip.io}"
id ekitob >/dev/null 2>&1 || useradd --system --home-dir "$P" --shell /usr/sbin/nologin ekitob
[ -x "$P/venv/bin/python" ] || python3 -m venv "$P/venv"
"$P/venv/bin/pip" install -q pymupdf pillow

sed -i '/^WEB_MANZIL=/d' "$P/.env"
[ -z "$(tail -c1 "$P/.env")" ] || echo >> "$P/.env"
echo "WEB_MANZIL=https://$DOMEN" >> "$P/.env"
mkdir -p "$P/sahifa"
chown -R ekitob:ekitob "$P"
chmod 600 "$P/.env"

cat > /etc/systemd/system/ekitob.service <<EOF
[Unit]
Description=E-Kitob Telegram bot va Web App
After=network-online.target
Wants=network-online.target

[Service]
User=ekitob
WorkingDirectory=$P
ExecStart=$P/venv/bin/python $P/server.py
Restart=always
RestartSec=5
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadWritePaths=$P

[Install]
WantedBy=multi-user.target
EOF

# Mavjud Caddyfile saqlanadi, bizning sayt alohida faylda turadi
mkdir -p /etc/caddy/saytlar
printf '%s {\n\treverse_proxy 127.0.0.1:8095\n}\n' "$DOMEN" > /etc/caddy/saytlar/ekitob.caddy
grep -q '^import saytlar/\*' /etc/caddy/Caddyfile || {
  cp -n /etc/caddy/Caddyfile /etc/caddy/Caddyfile.zaxira
  # Yangi o'rnatilgan Caddy'ning namuna sahifasi 80-portni egallaydi, xalaqit bermaydi: domen aniqrog'i ustun turadi
  printf '\nimport saytlar/*\n' >> /etc/caddy/Caddyfile
}
caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile

systemctl daemon-reload
systemctl enable --now caddy ekitob
systemctl restart ekitob
systemctl reload caddy
sleep 8
systemctl --no-pager --lines=8 status ekitob || true
curl -fsS "https://$DOMEN/api/holat" && echo && echo "TAYYOR: https://$DOMEN"
