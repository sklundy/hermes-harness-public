#!/bin/sh
# TIMESTAMP START 2026-12-20T09:37:22-05:00 | REVISION R005300
cd "$(dirname "$0")" || exit 1
for python in /usr/local/bin/python3 /opt/homebrew/bin/python3 python3; do
    if "$python" -IB -c 'import tkinter' 2>/dev/null; then
        exec "$python" -IB server/owner.py
    fi
done
echo "Please install Python 3 with Tk for Hermes Local Jobs settings."
exit 1
# TIMESTAMP END 2026-12-20T09:37:22-05:00 | REVISION R005300
