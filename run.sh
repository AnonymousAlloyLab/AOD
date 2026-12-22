#!/bin/sh
set -eu
cd "$(dirname "$0")"
./compile.sh
exec python3 server.py "$@"
