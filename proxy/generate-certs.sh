#!/bin/sh
# Runs in a transient container (see the 'cert-init' service) to generate
# a self-signed TLS certificate for Kong into the kong-certs volume.
# Idempotent: does nothing while a valid cert is already present.
set -e

CRT=/certs/kong.crt
KEY=/certs/kong.key

if [ -f "$CRT" ] && [ -f "$KEY" ]; then
    # Regenerate only if expiring within 30 days
    if openssl x509 -checkend 2592000 -noout -in "$CRT" >/dev/null 2>&1; then
        echo "Certificate present and valid; nothing to do."
        exit 0
    fi
    echo "Certificate expiring soon; regenerating..."
fi

HOST="${CERT_HOSTNAME:-localhost}"
echo "Generating self-signed certificate for '$HOST'..."

openssl req -x509 -newkey rsa:2048 -sha256 -days 825 -nodes \
    -keyout "$KEY" -out "$CRT" \
    -subj "/CN=$HOST" \
    -addext "subjectAltName=DNS:$HOST,DNS:localhost,IP:127.0.0.1"

# The kong-certs volume is mounted only by cert-init (rw) and Kong (ro),
# and Kong runs unprivileged — so world-readable inside the volume is fine
chmod 644 "$CRT" "$KEY"

echo "Done: $CRT (valid 825 days)"
