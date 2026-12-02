#!/usr/bin/env bash
# Runs ON THE SERVER as root (deploy.sh calls it after unpacking the files into /opt/daily-beacon).
# Safe to run again: every step only does what is still missing.
set -euo pipefail
app=/opt/daily-beacon

# a system user without a shell or login: the website must not run as root
id beacon >/dev/null 2>&1 || useradd --system --home-dir "$app" --shell /usr/sbin/nologin beacon

# Python packages in a virtualenv of their own
[ -x "$app/.venv/bin/python" ] || python3 -m venv "$app/.venv"
"$app/.venv/bin/pip" install --quiet --upgrade pip
"$app/.venv/bin/pip" install --quiet -r "$app/backend/requirements.txt"
"$app/.venv/bin/python" -m compileall -q "$app/backend/app"  # the service itself may not write .pyc files

chown -R beacon:beacon "$app"
if [ -f "$app/backend/.env" ]; then chmod 600 "$app/backend/.env"; else echo "NOTE: no backend/.env, the chat stays off"; fi

# the password for the chat (nginx basic auth); made once, kept for root only
if [ ! -f /etc/nginx/daily-beacon.htpasswd ]; then
    password="$(openssl rand -base64 24 | tr -d '/+=' | cut -c1-16)"
    printf 'beacon:%s\n' "$(openssl passwd -apr1 "$password")" > /etc/nginx/daily-beacon.htpasswd
    chown root:www-data /etc/nginx/daily-beacon.htpasswd
    chmod 640 /etc/nginx/daily-beacon.htpasswd
    printf 'login: beacon\npassword: %s\n' "$password" > /root/daily-beacon-chat-password.txt
    chmod 600 /root/daily-beacon-chat-password.txt
    echo "chat password saved in /root/daily-beacon-chat-password.txt"
fi

install -m 644 "$app/deploy/daily-beacon.service" /etc/systemd/system/daily-beacon.service
install -m 644 "$app/deploy/nginx-daily-beacon.conf" /etc/nginx/sites-available/daily-beacon
ln -sf /etc/nginx/sites-available/daily-beacon /etc/nginx/sites-enabled/daily-beacon

systemctl daemon-reload
systemctl enable --quiet daily-beacon
systemctl restart daily-beacon
nginx -t -q && systemctl reload nginx  # reload, not restart: the other sites keep running
echo "installed; logs: journalctl -u daily-beacon -n 50"
