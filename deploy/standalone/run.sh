#!/bin/sh
set -eu
case "$0" in
    */*) CDPATH='' cd -P -- "${0%/*}/" ;;
esac
JAVA_HOME="$PWD/runtime/java"
if [ -d "$JAVA_HOME/Contents/Home" ]; then
    JAVA_HOME="$JAVA_HOME/Contents/Home"
fi
python="$PWD/runtime/python/bin/python3"
if [ ! -x "$python" ] || [ ! -x "$JAVA_HOME/bin/java" ]; then
    echo "Missing bundled Python or Java. Extract the entire AOD archive again." >&2
    exit 1
fi
export JAVA_HOME PATH="$JAVA_HOME/bin:${PATH:-}"
# Standalone CPython may have been built without a system CA file path.
if [ -z "${SSL_CERT_FILE:-}" ]; then
    for ca in /etc/ssl/cert.pem /etc/ssl/certs/ca-certificates.crt /etc/pki/tls/certs/ca-bundle.crt; do
        if [ -r "$ca" ]; then
            export SSL_CERT_FILE="$ca"
            break
        fi
    done
fi
exec "$python" -E -s -B -X utf8 run.py "$@"
