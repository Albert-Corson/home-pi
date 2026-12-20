"""Web Push sender: VAPID (RFC 8292, ES256 JWT) and message encryption (RFC 8291, aes128gcm), with
python3-cryptography only (Debian has no pywebpush). Tested against RFC 8291's example (test_webpush.py).
"""

import base64
import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

RECORD_SIZE = 4096


def b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64u(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _hmac(key: bytes, data: bytes) -> bytes:
    return hmac.new(key, data, hashlib.sha256).digest()


def public_bytes(key) -> bytes:
    """Uncompressed P-256 point (65 bytes), the form Web Push uses for every public key."""
    return key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def load_or_create_key(path: str):
    """The VAPID key pair: made once. A new key invalidates every subscription (devices must re-enable)."""
    try:
        with open(path, "rb") as f:
            return serialization.load_pem_private_key(f.read(), None)
    except FileNotFoundError:
        key = ec.generate_private_key(ec.SECP256R1())
        pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption())
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(pem)
        return key


def encrypt(plaintext: bytes, ua_public: bytes, auth_secret: bytes, as_private=None, salt=None) -> bytes:
    """RFC 8291: the body of a push message for one subscription (single aes128gcm record).
    as_private (sender's ephemeral key) and salt are only given by the test."""
    as_private = as_private or ec.generate_private_key(ec.SECP256R1())
    salt = salt or os.urandom(16)
    as_public = public_bytes(as_private)
    ua_key = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), ua_public)
    ecdh_secret = as_private.exchange(ec.ECDH(), ua_key)
    # HKDF (RFC 5869) with SHA-256, every output ≤ 32 bytes: one HMAC round each
    prk_key = _hmac(auth_secret, ecdh_secret)
    ikm = _hmac(prk_key, b"WebPush: info\x00" + ua_public + as_public + b"\x01")
    prk = _hmac(salt, ikm)
    cek = _hmac(prk, b"Content-Encoding: aes128gcm\x00\x01")[:16]
    nonce = _hmac(prk, b"Content-Encoding: nonce\x00\x01")[:12]
    if len(plaintext) + 1 + 16 > RECORD_SIZE:
        raise ValueError("message too long for one record")
    ciphertext = AESGCM(cek).encrypt(nonce, plaintext + b"\x02", None)   # \x02: last (and only) record
    header = salt + RECORD_SIZE.to_bytes(4, "big") + bytes([len(as_public)]) + as_public
    return header + ciphertext


def vapid_header(key, endpoint: str, subject: str, now=None) -> str:
    """Authorization header value (RFC 8292): a JWT for the push service's origin, signed with our key."""
    url = urllib.parse.urlsplit(endpoint)
    now = int(now or time.time())
    header = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
    claims = b64u(json.dumps({"aud": f"{url.scheme}://{url.netloc}", "exp": now + 12 * 3600, "sub": subject},
                             separators=(",", ":")).encode())
    signing_input = f"{header}.{claims}".encode()
    r, s = decode_dss_signature(key.sign(signing_input, ec.ECDSA(hashes.SHA256())))
    jwt = f"{header}.{claims}.{b64u(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"
    return f"vapid t={jwt}, k={b64u(public_bytes(key))}"


def send(key, subject: str, subscription: dict, payload: dict, ttl=86400, urgency="high", timeout=15):
    """POST one message. Returns (HTTP status, reason); status 0 = network error (retry later).
    404/410 mean the subscription is gone (the device unsubscribed or the app was removed)."""
    keys = subscription["keys"]
    body = encrypt(json.dumps(payload).encode(), unb64u(keys["p256dh"]), unb64u(keys["auth"]))
    req = urllib.request.Request(subscription["endpoint"], data=body, method="POST", headers={
        "Authorization": vapid_header(key, subscription["endpoint"], subject),
        "Content-Encoding": "aes128gcm",
        "Content-Type": "application/octet-stream",
        "TTL": str(ttl),
        "Urgency": urgency,
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.reason
    except urllib.error.HTTPError as e:
        detail = e.read(300).decode(errors="replace").strip()
        return e.code, f"{e.reason} {detail}".strip()
    except (urllib.error.URLError, OSError) as e:
        return 0, str(getattr(e, "reason", e))
