#!/bin/bash
# HTTPS for home.local with our own certificate authority ("Home Pi CA"), so the iPhones and the Mac can
# trust it once (profile from http://home.local/setup/) and get a secure context (service worker, Web Push).
#   /etc/home-ca/ca.key, ca.crt        the CA: generated once, kept for 10 years. A new CA means every
#                                      device must trust it again: a rebuild restores it (system/backup.sh)
#   /etc/nginx/home-tls/home.{key,crt} home.local's certificate, re-issued when under 60 days remain
#   /opt/home/setup/home-pi-ca.crt     the CA certificate, and home-pi.mobileconfig, the iOS profile that
#                                      installs it (published on the setup page)
# Installed as /usr/local/sbin/home-tls by services/home/install.sh, run as root by install.sh and monthly by
# home-tls-renew.timer. Idempotent: only generates what is missing or expiring. --reload: reload nginx if it
# re-issued the certificate.
# iOS limits for a user-trusted CA's server certificates: SAN, serverAuth EKU, SHA-256, at most 825 days.
# A trusted root CA can vouch for any site: name constraints limit this one to home.local and the Pi's IP (for
# clients that enforce them: not marked critical, so one that doesn't still accepts the CA).

set -e
NAME="home.local"
IP="192.168.1.200"            # the Pi's static IP, also in the certificate (https://192.168.1.200 works too)
CA_DIR=/etc/home-ca
TLS_DIR=/etc/nginx/home-tls
PUB_DIR=/opt/home/setup
CA_DAYS=3650
DAYS=800                      # under iOS's 825-day limit
RENEW_DAYS=60

[ "$EUID" -eq 0 ] || { echo "Run as root (sudo $0)"; exit 1; }
umask 077
install -d -m 700 "$CA_DIR"
install -d -m 755 "$TLS_DIR" "$PUB_DIR"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT

if [ ! -s "$CA_DIR/ca.key" ] || [ ! -s "$CA_DIR/ca.crt" ]; then
    openssl ecparam -name prime256v1 -genkey -noout -out "$CA_DIR/ca.key"
    openssl req -new -x509 -sha256 -key "$CA_DIR/ca.key" -days "$CA_DAYS" -out "$CA_DIR/ca.crt" \
        -subj "/CN=Home Pi CA/O=Home Pi" \
        -addext "basicConstraints=critical,CA:TRUE,pathlen:0" \
        -addext "keyUsage=critical,keyCertSign,cRLSign" \
        -addext "nameConstraints=permitted;DNS:$NAME,permitted;IP:$IP/255.255.255.255" \
        -addext "subjectKeyIdentifier=hash"
    rm -f "$TLS_DIR/home.crt"        # a new CA: the old server certificate no longer chains to it
    echo "✓ New certificate authority \"Home Pi CA\" (every device must trust it: http://$NAME/setup/)"
fi
chmod 600 "$CA_DIR/ca.key"; chmod 644 "$CA_DIR/ca.crt"

# Re-issue when missing, expiring, not from this CA, or not for this name
issue=no
if [ ! -s "$TLS_DIR/home.key" ] || [ ! -s "$TLS_DIR/home.crt" ]; then
    issue=yes
elif ! openssl x509 -in "$TLS_DIR/home.crt" -noout -checkend $((RENEW_DAYS * 86400)) > /dev/null; then
    issue=yes
elif ! openssl verify -CAfile "$CA_DIR/ca.crt" "$TLS_DIR/home.crt" > /dev/null 2>&1; then
    issue=yes
elif ! openssl x509 -in "$TLS_DIR/home.crt" -noout -ext subjectAltName | grep -q "DNS:$NAME, IP Address:$IP"; then
    issue=yes
fi
if [ "$issue" = yes ]; then
    [ -s "$TLS_DIR/home.key" ] || openssl ecparam -name prime256v1 -genkey -noout -out "$TLS_DIR/home.key"
    cat > "$TMP/ext" <<EOF
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature
extendedKeyUsage=serverAuth
subjectAltName=DNS:$NAME,IP:$IP
subjectKeyIdentifier=hash
authorityKeyIdentifier=keyid
EOF
    openssl req -new -sha256 -key "$TLS_DIR/home.key" -subj "/CN=$NAME" -out "$TMP/home.csr"
    openssl x509 -req -sha256 -in "$TMP/home.csr" -CA "$CA_DIR/ca.crt" -CAkey "$CA_DIR/ca.key" \
        -set_serial "0x$(openssl rand -hex 16)" -days "$DAYS" -extfile "$TMP/ext" -out "$TMP/home.crt" 2> /dev/null
    install -m 644 "$TMP/home.crt" "$TLS_DIR/home.crt"
    echo "✓ Certificate for $NAME issued, valid until $(openssl x509 -in "$TLS_DIR/home.crt" -noout -enddate | cut -d= -f2)"
    if [ "$1" = "--reload" ] && systemctl is-active --quiet nginx; then
        systemctl reload nginx && echo "✓ nginx reloaded"
    fi
fi
# nginx's master process reads the key as root: nobody else needs it
chown root:root "$TLS_DIR/home.key"; chmod 600 "$TLS_DIR/home.key"

# What the setup page publishes: the CA certificate (Mac) and an iOS profile that installs it.
# The profile's UUIDs come from the CA's fingerprint: same CA, same profile (reinstalling replaces it).
install -m 644 "$CA_DIR/ca.crt" "$PUB_DIR/home-pi-ca.crt"
python3 - "$CA_DIR/ca.crt" "$PUB_DIR/home-pi.mobileconfig" <<'PY'
import hashlib, plistlib, ssl, sys, uuid
der = ssl.PEM_cert_to_DER_cert(open(sys.argv[1]).read())
fp = hashlib.sha256(der).digest()
profile = {
    "PayloadType": "Configuration", "PayloadVersion": 1,
    "PayloadIdentifier": "local.home.ca", "PayloadUUID": str(uuid.UUID(bytes=fp[:16])),
    "PayloadDisplayName": "Home Pi",
    "PayloadDescription": "Trusts the Home Pi CA, so this device can open https://home.local.",
    "PayloadOrganization": "Home Pi",
    "PayloadContent": [{
        "PayloadType": "com.apple.security.root", "PayloadVersion": 1,
        "PayloadIdentifier": "local.home.ca.root", "PayloadUUID": str(uuid.UUID(bytes=fp[16:32])),
        "PayloadDisplayName": "Home Pi CA", "PayloadCertificateFileName": "home-pi-ca.crt",
        "PayloadContent": der,
    }],
}
with open(sys.argv[2], "wb") as f:
    plistlib.dump(profile, f)
PY
chmod 644 "$PUB_DIR/home-pi.mobileconfig"
