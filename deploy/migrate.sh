#!/usr/bin/env bash
# Databasemigraties één keer draaien, met de service gestopt (niet in twee gunicorn-workers tegelijk).
# Wordt aangeroepen door deploy.ps1; draait als de app-gebruiker met dezelfde omgeving als de service.
set -euo pipefail
systemd-run --quiet --wait --pipe -p User=woordvondst -p EnvironmentFile=/etc/woordvondst.env \
  -p WorkingDirectory=/opt/woordvondst/app /opt/woordvondst/venv/bin/python -c \
  'from woordvondst import create_app; create_app(); print("database bijgewerkt")'
