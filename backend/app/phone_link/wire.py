import base64
import hashlib
import hmac
import ipaddress
import json
import re
import secrets
from typing import Optional
from urllib.parse import quote, unquote

PORT = 8000  # the phone's web server (TCP), and its discovery answers (UDP)
APP = "budget-tracker-link-1"
CODE_SECONDS = 120  # to compare the numbers


class Refused(Exception):
    """Not from the device we're linked to, or altered on the way."""


class _Desktop:
    """The operations that need a crypto library. The phone has no such
    Python package and plugs in its own (android/.../LinkCrypto.kt)."""

    # X25519 for Noise (noise.py): a private key is 32 random bytes.
    @staticmethod
    def x25519_public(private: bytes) -> bytes:
        from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
        return X25519PrivateKey.from_private_bytes(private).public_key().public_bytes_raw()

    @staticmethod
    def x25519(private: bytes, peer: bytes) -> bytes:
        from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
        return X25519PrivateKey.from_private_bytes(private).exchange(X25519PublicKey.from_public_bytes(peer))

    @staticmethod
    def new_key():
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        private = ec.generate_private_key(ec.SECP256R1())
        return private, private.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)

    @staticmethod
    def shared(private, peer: bytes) -> bytes:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        key = serialization.load_der_public_key(peer)
        if not isinstance(key, ec.EllipticCurvePublicKey) or key.curve.name != "secp256r1":
            raise ValueError("unexpected key type")
        return private.exchange(ec.ECDH(), key)

    @staticmethod
    def seal(key: bytes, nonce: bytes, data: bytes, context: bytes) -> bytes:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        return AESGCM(key).encrypt(nonce, data, context)

    @staticmethod
    def open(key: bytes, nonce: bytes, data: bytes, context: bytes) -> bytes:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        return AESGCM(key).decrypt(nonce, data, context)


crypto = _Desktop


def use_crypto(implementation) -> None:
    global crypto
    crypto = implementation


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def unb64(text) -> bytes:
    try:
        return base64.b64decode(text, validate=True)
    except (ValueError, TypeError):
        raise Refused("unreadable") from None


def clean_name(name) -> str:
    """Shown to a person, but chosen by a device we may not know."""
    return re.sub(r"[^\w .,'()+-]", "", str(name))[:40].strip() or "Unknown device"


def is_local(host: str) -> bool:
    """This only ever talks to the home network."""
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.version == 4 and ip.is_private and not ip.is_unspecified


# ---------- linking ----------

def commitment(public: bytes, nonce: bytes) -> str:
    return hashlib.sha256(b"commit" + nonce + public).hexdigest()


def agree(private, peer: bytes, desktop: tuple[bytes, bytes], phone: tuple[bytes, bytes]) -> "Keys":
    """`desktop` and `phone` are each side's (public key, nonce)."""
    try:
        secret = crypto.shared(private, peer)
    except Exception:
        raise Refused("bad key") from None
    said = b"".join(len(p).to_bytes(2, "big") + p for p in (*desktop, *phone))
    return Keys(hmac.new(hashlib.sha256(said).digest(), bytes(secret), hashlib.sha256).digest())


class Keys:
    def __init__(self, root: bytes):
        self.root = root
        self.id = self._make("id").hex()[:16]
        self.code = f"{int.from_bytes(self._make('code')[:8], 'big') % 1_000_000:06d}"

    def _make(self, purpose: str) -> bytes:
        return hmac.new(self.root, purpose.encode(), hashlib.sha256).digest()

    @property
    def noise_psk(self) -> bytes:
        """Noise's pre-shared key (noise.py): only the two linked devices have it."""
        return self._make("noise psk")

    @property
    def noise_prologue(self) -> bytes:
        """Ties a handshake to this app and this link."""
        return f"{APP}:noise:{self.id}".encode()

    def mac(self, purpose: str, text: str) -> str:
        return hmac.new(self._make("find"), f"{purpose}:{text}".encode(), hashlib.sha256).hexdigest()

    # A separate key each way, and every answer is tied to its question: one
    # can't be replayed as the other, nor an old answer to a new question.
    def seal(self, way: str, message: dict, answers: str = "") -> dict:
        nonce = secrets.token_bytes(12)
        data = crypto.seal(self._make(way), nonce, json.dumps(message).encode(), f"{APP}:{answers}".encode())
        return {"id": self.id, "n": b64(nonce), "c": b64(bytes(data))}

    def open(self, way: str, sealed: dict, answers: str = "") -> dict:
        nonce, data = unb64(sealed.get("n")), unb64(sealed.get("c"))
        if len(nonce) != 12:
            raise Refused("unreadable")
        try:
            return json.loads(bytes(crypto.open(self._make(way), nonce, data, f"{APP}:{answers}".encode())))
        except Exception:
            raise Refused("sealed with another key") from None


# ---------- linking by QR code ----------
# The desktop shows the secret as a QR code and the phone scans it: no network
# needed, so it works on a Wi-Fi that keeps devices apart. Anyone who sees the
# code while it's shown could link instead, so it's only shown for a few minutes.

QR_PREFIX = "BTLINK1:"
QR_SECONDS = 300


def qr_keys(secret: bytes) -> "Keys":
    return Keys(hmac.new(b"budget-tracker-qr-link-1", secret, hashlib.sha256).digest())


def qr_text(secret: bytes, name: str) -> str:
    return f"{QR_PREFIX}{base64.urlsafe_b64encode(secret).decode().rstrip('=')}:{quote(clean_name(name))}"


def read_qr(text) -> tuple[bytes, str]:
    """The secret and the desktop's name."""
    if not isinstance(text, str) or not text.startswith(QR_PREFIX) or len(text) > 300:
        raise Refused("not a link code")
    secret, _, name = text[len(QR_PREFIX):].partition(":")
    try:
        raw = base64.urlsafe_b64decode(secret + "=" * (-len(secret) % 4))
    except ValueError:
        raise Refused("not a link code") from None
    if len(raw) != 32:
        raise Refused("not a link code")
    return raw, clean_name(unquote(name))


TO_PHONE, TO_DESKTOP = "to phone", "to desktop"
# The queue as a file, sent by mail, WhatsApp or Bluetooth. Its own key, so a
# file can't pass for a message on the Wi-Fi or the other way round.
FILE_APP, IN_A_FILE = "budget-tracker-queue-file-1", "file to desktop"
FILE_LIMIT = 2_000_000


# ---------- finding each other ----------

def probe(keys: Optional[Keys] = None) -> tuple[str, bytes]:
    nonce = secrets.token_hex(16)
    packet = {"app": APP, "n": nonce}
    if keys:
        packet.update(id=keys.id, mac=keys.mac("where", nonce))
    return nonce, json.dumps(packet).encode()


def read_packet(data: bytes) -> dict:
    try:
        packet = json.loads(data)
    except ValueError:
        return {}
    return packet if isinstance(packet, dict) and packet.get("app") == APP and isinstance(packet.get("n"), str) else {}


def readers_hash(readers) -> str:
    """Which reader keys a phone holds, without the keys: the desktop sends
    them again only when this differs from its own."""
    return hashlib.sha256(json.dumps(readers, sort_keys=True).encode()).hexdigest()


def same(a, b: str) -> bool:
    return isinstance(a, str) and hmac.compare_digest(a.encode(), b.encode())
