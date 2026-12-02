#!/usr/bin/env bash
# Runs as root on the VM, called by deploy-demo.sh. Safe to run again.
set -euo pipefail
cd /tmp/pcdemo
trap 'rm -rf /tmp/pcdemo' EXIT

APP=/opt/propclue-demo/app
CONF=/etc/propclue-demo
PORT=8601      # Streamlit, served at classic.propclue.com until it is retired
API_PORT=8602  # the React app's API, served at demo.propclue.com/api
WEB=/var/www/propclue-demo

id propclue-demo >/dev/null 2>&1 || useradd --system --home-dir /var/lib/propclue-demo --shell /usr/sbin/nologin propclue-demo
install -d -o root -g propclue-demo -m 750 "$CONF"

echo ">> databases"
if [ ! -s "$CONF/db-password" ]; then
  umask 077; head -c 32 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 32 > "$CONF/db-password"; umask 022
fi
chmod 600 "$CONF/db-password"
PASS="$(cat "$CONF/db-password")"
# Password for the seeded demo buyer and builder. Generated once, kept on the VM only.
if [ ! -s "$CONF/demo-password" ]; then
  umask 077; head -c 32 /dev/urandom | base64 | tr -dc 'A-Za-z0-9' | head -c 16 > "$CONF/demo-password"; umask 022
fi
chmod 600 "$CONF/demo-password"
DEMO_PASS="$(cat "$CONF/demo-password")"
psql_admin() { sudo -u postgres psql -v ON_ERROR_STOP=1 -q "$@"; }

if psql_admin -Atc "SELECT 1 FROM pg_roles WHERE rolname='propclue_demo'" | grep -q 1; then
  psql_admin -c "ALTER ROLE propclue_demo WITH LOGIN PASSWORD '$PASS'"
else
  psql_admin -c "CREATE ROLE propclue_demo WITH LOGIN PASSWORD '$PASS'"
fi
psql_admin -Atc "SELECT 1 FROM pg_database WHERE datname='propclue_demo_app'" | grep -q 1 \
  || psql_admin -c "CREATE DATABASE propclue_demo_app OWNER propclue_demo"
# The data pipelines' own database: registry, raw-run log, facts, marts and the on-demand queue.
psql_admin -Atc "SELECT 1 FROM pg_database WHERE datname='propclue_demo_data'" | grep -q 1 \
  || psql_admin -c "CREATE DATABASE propclue_demo_data OWNER propclue_demo"

if [ "$(cat reload-seed)" = 1 ]; then
  psql_admin -c "DROP DATABASE IF EXISTS propclue_demo_catalogue WITH (FORCE)"
fi
if ! psql_admin -Atc "SELECT 1 FROM pg_database WHERE datname='propclue_demo_catalogue'" | grep -q 1; then
  echo "   loading the seed"
  psql_admin -c "CREATE DATABASE propclue_demo_catalogue"
  gunzip -c seed.sql.gz | psql_admin -d propclue_demo_catalogue >/dev/null
fi
# Read-only access to the catalogue copy, enforced by the server as well as the grants.
psql_admin -d propclue_demo_catalogue <<'SQL'
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT CONNECT ON DATABASE propclue_demo_catalogue TO propclue_demo;
GRANT USAGE ON SCHEMA public TO propclue_demo;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO propclue_demo;
ALTER ROLE propclue_demo IN DATABASE propclue_demo_catalogue SET default_transaction_read_only = on;
SQL
psql_admin -d propclue_demo_catalogue -Atc "SELECT 'catalogue: ' || (SELECT count(*) FROM listings) || ' listings, ' || (SELECT count(*) FROM localities) || ' areas'"

echo ">> settings"
umask 027
cat > "$CONF/app.env.new" <<ENV
# Written by install-demo.sh, not by hand.
PROPCLUE_SOURCE_DATABASE_URL=postgresql+psycopg://propclue_demo:$PASS@127.0.0.1:5432/propclue_demo_catalogue
DATABASE_URL=postgresql+psycopg://propclue_demo:$PASS@127.0.0.1:5432/propclue_demo_app
PROPCLUE_DATA_DATABASE_URL=postgresql+psycopg://propclue_demo:$PASS@127.0.0.1:5432/propclue_demo_data
PROPCLUE_RAW_ROOT=/var/lib/propclue-demo/raw
PROPCLUE_TMP=/var/lib/propclue-demo/tmp
PROPCLUE_DEMO_PASSWORD=$DEMO_PASS
PROPCLUE_DEMO_ACCOUNTS=demo.buyer@propclue.test,demo.builder@propclue.test,builder.godrej@propclue.test
HOME=/var/lib/propclue-demo
ENV
umask 022
chown root:propclue-demo "$CONF/app.env.new"; chmod 640 "$CONF/app.env.new"; mv "$CONF/app.env.new" "$CONF/app.env"

echo ">> code $(cut -c1-7 commit)"
rm -rf "$APP.new"; mkdir -p "$APP.new"
tar -xzf app.tgz -C "$APP.new"
rm -rf "$APP.new/seed" "$APP.new/.streamlit/secrets.toml"
# Build as root. The service can run this environment, never change it.
python3 -m venv "$APP.new/venv"
"$APP.new/venv/bin/pip" install -q --no-cache-dir --disable-pip-version-check -r "$APP.new/requirements.txt"
"$APP.new/venv/bin/python" -m compileall -q "$APP.new" >/dev/null || true
chown -R root:propclue-demo "$APP.new"; chmod -R g-w,o-rwx "$APP.new"
rm -rf "$APP.old"; [ -d "$APP" ] && mv "$APP" "$APP.old"
mv "$APP.new" "$APP"
sed -i "s#$APP.new/venv#$APP/venv#g" "$APP"/venv/bin/* "$APP/venv/pyvenv.cfg" 2>/dev/null || true
install -d -m 755 /var/lib/propclue
install -m 644 commit /var/lib/propclue/deployed-demo

echo ">> web app"
# Static files nginx serves. Kept outside $APP, which only the service user can read.
rm -rf "$WEB.new"; install -d -m 755 "$WEB.new"
tar -xzf web-dist.tgz -C "$WEB.new"
chown -R root:root "$WEB.new"; find "$WEB.new" -type d -exec chmod 755 {} +; find "$WEB.new" -type f -exec chmod 644 {} +
rm -rf "$WEB.old"; [ -d "$WEB" ] && mv "$WEB" "$WEB.old"
mv "$WEB.new" "$WEB"

# Ward map for the gba_wards pipeline source, when the deploy brought one.
install -d -o propclue-demo -g propclue-demo -m 750 /var/lib/propclue-demo/inbox
if [ -f gba-369-wards-december-2025.kml ]; then
  install -o propclue-demo -g propclue-demo -m 640 gba-369-wards-december-2025.kml /var/lib/propclue-demo/inbox/
fi

cat > /etc/systemd/system/propclue-demo.service <<UNIT
[Unit]
Description=PropClue Streamlit demo
After=network-online.target postgresql.service
Wants=network-online.target

[Service]
User=propclue-demo
Group=propclue-demo
WorkingDirectory=$APP
EnvironmentFile=$CONF/app.env
EnvironmentFile=-$CONF/auth.env
StateDirectory=propclue-demo
ExecStartPre=$APP/venv/bin/python -c "from auth_security import signing_secret; signing_secret()"
ExecStart=$APP/venv/bin/streamlit run app.py --server.address 127.0.0.1 --server.port $PORT --server.headless true --server.fileWatcherType none --browser.gatherUsageStats false --server.runOnSave false --client.showErrorDetails none --client.toolbarMode minimal
Restart=always
RestartSec=5
# The same sandbox as the PropClue API.
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes
LockPersonality=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
NoExecPaths=/
ExecPaths=/usr/bin $APP/venv /usr/lib /lib /lib64
CPUQuota=80%
MemoryMax=1500M
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
UNIT

cat > /etc/systemd/system/propclue-demo-api.service <<UNIT
[Unit]
Description=PropClue API for the React app
After=network-online.target postgresql.service
Wants=network-online.target

[Service]
User=propclue-demo
Group=propclue-demo
WorkingDirectory=$APP
EnvironmentFile=$CONF/app.env
EnvironmentFile=-$CONF/auth.env
EnvironmentFile=-$CONF/assets.env
EnvironmentFile=-$CONF/email.env
EnvironmentFile=-$CONF/llm.env
EnvironmentFile=-$CONF/care.env
StateDirectory=propclue-demo
ExecStart=$APP/venv/bin/uvicorn api.main:app --host 127.0.0.1 --port $API_PORT --workers 2 --proxy-headers --forwarded-allow-ips 127.0.0.1 --no-server-header
Restart=always
RestartSec=5
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes
LockPersonality=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
NoExecPaths=/
ExecPaths=/usr/bin $APP/venv /usr/lib /lib /lib64
CPUQuota=80%
MemoryMax=1500M
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
UNIT

# Mail configuration is managed separately and survives redeploys.
cat > /etc/systemd/system/propclue-demo-email.service <<UNIT
[Unit]
Description=PropClue transactional email outbox
After=network-online.target postgresql.service
Wants=network-online.target
ConditionPathExists=$CONF/email.env

[Service]
User=propclue-demo
Group=propclue-demo
WorkingDirectory=$APP
EnvironmentFile=$CONF/app.env
EnvironmentFile=$CONF/email.env
ExecStart=$APP/venv/bin/python -m api.email_worker
Restart=always
RestartSec=15
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
StateDirectory=propclue-demo
MemoryMax=512M
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
UNIT

# Durable customer-care deliveries, partner requests and timed visit reminders.
cat > /etc/systemd/system/propclue-demo-care.service <<UNIT
[Unit]
Description=PropClue visit assistance and reminder worker
After=network-online.target postgresql.service
Wants=network-online.target

[Service]
User=propclue-demo
Group=propclue-demo
WorkingDirectory=$APP
EnvironmentFile=$CONF/app.env
EnvironmentFile=-$CONF/email.env
EnvironmentFile=-$CONF/care.env
ExecStart=$APP/venv/bin/python -m api.care_worker
Restart=always
RestartSec=15
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
StateDirectory=propclue-demo
MemoryMax=768M
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
UNIT

# Data pipelines: an hourly run of every source whose cycle has passed, and a worker for
# on-demand fetches the app queues. Same user and sandbox as the app.
install -d -o propclue-demo -g propclue-demo -m 750 /var/lib/propclue-demo/raw /var/lib/propclue-demo/tmp
cat > /etc/systemd/system/propclue-demo-pipelines.service <<UNIT
[Unit]
Description=PropClue data pipelines: run due sources
After=network-online.target postgresql.service
Wants=network-online.target

[Service]
Type=oneshot
User=propclue-demo
Group=propclue-demo
WorkingDirectory=$APP
EnvironmentFile=$CONF/app.env
Environment=PYTHONUNBUFFERED=1
StateDirectory=propclue-demo
ExecStart=$APP/venv/bin/python -m pipelines run due
ExecStart=$APP/venv/bin/python -m pipelines queue-missing
TimeoutStartSec=2h
Nice=10
CPUQuota=60%
MemoryMax=1500M
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes
LockPersonality=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
NoExecPaths=/
ExecPaths=/usr/bin $APP/venv /usr/lib /lib /lib64
StandardOutput=journal
StandardError=journal
UNIT
cat > /etc/systemd/system/propclue-demo-pipelines.timer <<UNIT
[Unit]
Description=Run PropClue data pipelines every hour

[Timer]
OnBootSec=10min
OnUnitActiveSec=1h
Persistent=true

[Install]
WantedBy=timers.target
UNIT
cat > /etc/systemd/system/propclue-demo-worker.service <<UNIT
[Unit]
Description=PropClue data pipelines: on-demand worker
After=network-online.target postgresql.service
Wants=network-online.target

[Service]
User=propclue-demo
Group=propclue-demo
WorkingDirectory=$APP
EnvironmentFile=$CONF/app.env
Environment=PYTHONUNBUFFERED=1
StateDirectory=propclue-demo
ExecStart=$APP/venv/bin/python -m pipelines worker
Restart=always
RestartSec=10
Nice=5
CPUQuota=40%
MemoryMax=600M
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes
LockPersonality=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
NoExecPaths=/
ExecPaths=/usr/bin $APP/venv /usr/lib /lib /lib64
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
UNIT

echo ">> pipeline tables"
runuser -u propclue-demo -- bash -c "set -a; . $CONF/app.env; set +a; cd $APP; exec venv/bin/python -m pipelines init"

systemctl daemon-reload
systemctl enable propclue-demo propclue-demo-api propclue-demo-worker propclue-demo-email propclue-demo-care propclue-demo-pipelines.timer >/dev/null 2>&1
systemctl restart propclue-demo propclue-demo-api propclue-demo-worker propclue-demo-email propclue-demo-care
systemctl start propclue-demo-pipelines.timer
# First run in the background; the Bengaluru map extract takes about 20 minutes.
systemctl start --no-block propclue-demo-pipelines.service

install -m 644 propclue-demo.nginx.conf /etc/nginx/sites-available/propclue-demo
install -m 644 propclue-classic.nginx.conf /etc/nginx/sites-available/propclue-classic
ln -sf /etc/nginx/sites-available/propclue-demo /etc/nginx/sites-enabled/propclue-demo
ln -sf /etc/nginx/sites-available/propclue-classic /etc/nginx/sites-enabled/propclue-classic
if nginx -t 2>/dev/null; then
  systemctl reload nginx
else
  # Never leave nginx unable to load: that would take every site on the VM down.
  rm -f /etc/nginx/sites-enabled/propclue-demo /etc/nginx/sites-enabled/propclue-classic; nginx -t; exit 1
fi

for i in $(seq 1 30); do curl -sf "http://127.0.0.1:$PORT/_stcore/health" >/dev/null && break; sleep 2; done
# Wait for both apps to answer, so a deploy only reports done when the site is usable again.
for _ in $(seq 1 45); do
  curl -sf "http://127.0.0.1:$API_PORT/api/health" >/dev/null && curl -sf "http://127.0.0.1:$PORT/_stcore/health" >/dev/null && break
  sleep 2
done
echo "streamlit $(systemctl is-active propclue-demo), health $(curl -s http://127.0.0.1:$PORT/_stcore/health)"
echo "api $(systemctl is-active propclue-demo-api), health $(curl -s http://127.0.0.1:$API_PORT/api/health)"
