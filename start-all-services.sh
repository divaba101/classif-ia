#!/bin/bash
# The watcher runs in the web application's child process. Redis is optional.
set -euo pipefail
cd "$(dirname "$0")"
exec python app.py
