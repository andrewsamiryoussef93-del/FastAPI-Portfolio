#!/usr/bin/env sh
# Voer uit op de server (projectroot): sh chmod-static.sh
# 755 op static (lezen/uitvoeren voor nginx); uploads schrijfbaar voor de app.
set -e
cd "$(dirname "$0")"
mkdir -p static/uploads/hero
chmod -R 755 static
chmod -R 775 static/uploads
