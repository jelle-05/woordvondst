# Code naar de VPS zetten en de service herstarten. Database en /etc/woordvondst.env blijven onaangeroerd.
# Gebruik:  .\deploy\deploy.ps1
param([string]$Server = "root@82.165.48.35")
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
$tgz = Join-Path $env:TEMP "woordvondst-deploy.tgz"

Push-Location $root
try {
    tar -czf $tgz --exclude=.venv --exclude=instance --exclude=.env --exclude=.git --exclude=__pycache__ `
        --exclude=.pytest_cache --exclude=data/raw --exclude=backups .
    if ($LASTEXITCODE) { throw "tar mislukt" }
    scp $tgz "${Server}:/tmp/woordvondst-deploy.tgz"
    if ($LASTEXITCODE) { throw "scp mislukt" }
    ssh $Server @'
set -e
cd /opt/woordvondst
[ -f data/woordvondst.sqlite ] && sudo -u woordvondst app/deploy/backup.sh   # altijd eerst een back-up
rm -rf app.new && mkdir app.new && tar -xzf /tmp/woordvondst-deploy.tgz -C app.new
mkdir -p app.new/instance
venv/bin/pip install -q -r app.new/requirements.txt
systemctl stop woordvondst
rm -rf app.old && mv app app.old && mv app.new app
chown -R woordvondst: /opt/woordvondst/app
chmod +x app/deploy/backup.sh
# Databasemigraties één keer draaien (niet in twee gunicorn-workers tegelijk)
systemd-run --quiet --wait --pipe -p User=woordvondst -p EnvironmentFile=/etc/woordvondst.env \
  -p WorkingDirectory=/opt/woordvondst/app /opt/woordvondst/venv/bin/python -c \
  "from woordvondst import create_app; create_app(); print('database bijgewerkt')"
systemctl start woordvondst
sleep 2
systemctl is-active woordvondst
curl -s -o /dev/null -w 'login: %{http_code}\n' http://127.0.0.1:8095/login
'@
    if ($LASTEXITCODE) { throw "deploy op de server mislukt" }
} finally {
    Pop-Location
}
