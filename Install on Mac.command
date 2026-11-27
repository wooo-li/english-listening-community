#!/bin/sh
set -eu
cd "$(dirname "$0")"
export PATH="$PATH:/usr/local/bin:/opt/homebrew/bin:$HOME/.docker/bin"
exec /usr/bin/python3 tools/mac_installer.py "$@"
