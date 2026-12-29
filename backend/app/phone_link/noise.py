"""The Noise protocol (noiseprotocol.org, revision 34) for the phone link:
Noise_NNpsk0_25519_AESGCM_SHA256.

    -> psk, e
    <- e, ee

The pre-shared key comes from the link's own secret (wire.Keys), made when it
was linked, so only the two linked devices can finish the handshake. Each
exchange makes fresh keys from both sides' new ephemeral keys (ee): someone
who records the Wi-Fi and later gets hold of the link's secret still can't
read what was sent (forward secrecy).

Only this one pattern, so only what it needs. X25519 and AES-GCM come from
wire.crypto: the desktop's Python package, or Android's on the phone
(LinkCrypto.kt). Checked against the Noise test vectors (tests/test_noise.py)."""
import hashlib
import hmac
import secrets
from typing import Optional

from app.phone_link import wire

NAME = b"Noise_NNpsk0_25519_AESGCM_SHA256"  # 32 bytes: it is h as it is
DHLEN = 32
TAG = 16
MAX_NONCE = 2 ** 64 - 1  # reserved by the spec


class _Cipher:
    def __init__(self, key: Optional[bytes] = None):
        self.key, self.n = key, 0

    def _nonce(self) -> bytes:
        if self.n >= MAX_NONCE:
            raise wire.Refused("too many messages")
        return bytes(4) + self.n.to_bytes(8, "big")

    def encrypt(self, ad: bytes, plaintext: bytes) -> bytes:
        if self.key is None:
            return plaintext
        sealed = bytes(wire.crypto.seal(self.key, self._nonce(), plaintext, ad))
        self.n += 1
        return sealed

    def decrypt(self, ad: bytes, ciphertext: bytes) -> bytes:
        """The count goes on only for a message that opened (the spec)."""
        if self.key is None:
            return ciphertext
        try:
            opened = bytes(wire.crypto.open(self.key, self._nonce(), ciphertext, ad))
        except Exception:
            raise wire.Refused("sealed with another key") from None
        self.n += 1
        return opened


def _hkdf(ck: bytes, ikm: bytes, outputs: int) -> list[bytes]:
    temp = hmac.new(ck, ikm, hashlib.sha256).digest()
    out, last = [], b""
    for i in range(1, outputs + 1):
        last = hmac.new(temp, last + bytes([i]), hashlib.sha256).digest()
        out.append(last)
    return out


class _Symmetric:
    def __init__(self, prologue: bytes):
        self.h = self.ck = NAME
        self.cipher = _Cipher()
        self.mix_hash(prologue)

    def mix_hash(self, data: bytes) -> None:
        self.h = hashlib.sha256(self.h + data).digest()

    def mix_key(self, ikm: bytes) -> None:
        self.ck, key = _hkdf(self.ck, ikm, 2)
        self.cipher = _Cipher(key)

    def mix_key_and_hash(self, ikm: bytes) -> None:
        self.ck, temp_h, key = _hkdf(self.ck, ikm, 3)
        self.mix_hash(temp_h)
        self.cipher = _Cipher(key)

    def encrypt_and_hash(self, plaintext: bytes) -> bytes:
        ciphertext = self.cipher.encrypt(self.h, plaintext)
        self.mix_hash(ciphertext)
        return ciphertext

    def decrypt_and_hash(self, ciphertext: bytes) -> bytes:
        plaintext = self.cipher.decrypt(self.h, ciphertext)
        self.mix_hash(ciphertext)
        return plaintext

    def split(self) -> tuple[_Cipher, _Cipher]:
        first, second = _hkdf(self.ck, b"", 2)
        return _Cipher(first), _Cipher(second)


class Session:
    """After the handshake: one cipher each way, with its own count."""

    def __init__(self, send: _Cipher, receive: _Cipher, handshake_hash: bytes):
        self._send, self._receive, self.handshake_hash = send, receive, handshake_hash

    def send(self, plaintext: bytes) -> bytes:
        return self._send.encrypt(b"", plaintext)

    def receive(self, ciphertext: bytes) -> bytes:
        return self._receive.decrypt(b"", ciphertext)


def _new_ephemeral(given: Optional[bytes]) -> tuple[bytes, bytes]:
    private = given or secrets.token_bytes(DHLEN)
    return private, bytes(wire.crypto.x25519_public(private))


def _dh(private: bytes, public: bytes) -> bytes:
    try:
        shared = bytes(wire.crypto.x25519(private, public))
    except Exception:
        raise wire.Refused("bad key") from None
    if not any(shared):  # a low-order point: nothing secret came out of it
        raise wire.Refused("bad key")
    return shared


def _split_message(message: bytes) -> tuple[bytes, bytes]:
    if not isinstance(message, (bytes, bytearray)) or len(message) < DHLEN + TAG:
        raise wire.Refused("unreadable")
    return bytes(message[:DHLEN]), bytes(message[DHLEN:])


class Initiator:
    """The desktop: it calls the phone."""

    def __init__(self, psk: bytes, prologue: bytes, ephemeral: Optional[bytes] = None):
        self._state = _Symmetric(prologue)
        self._psk = psk
        self._e = _new_ephemeral(ephemeral)

    def first(self, payload: bytes = b"") -> bytes:
        """-> psk, e"""
        s = self._state
        s.mix_key_and_hash(self._psk)
        s.mix_hash(self._e[1])
        s.mix_key(self._e[1])  # psk handshakes mix e into the key as well
        return self._e[1] + s.encrypt_and_hash(payload)

    def second(self, message: bytes) -> tuple[bytes, Session]:
        """<- e, ee. The phone's payload, and the session."""
        s = self._state
        their_e, rest = _split_message(message)
        s.mix_hash(their_e)
        s.mix_key(their_e)
        s.mix_key(_dh(self._e[0], their_e))
        payload = s.decrypt_and_hash(rest)
        to_them, from_them = s.split()
        return payload, Session(to_them, from_them, s.h)


def respond(psk: bytes, prologue: bytes, message: bytes, payload: bytes = b"",
            ephemeral: Optional[bytes] = None) -> tuple[bytes, bytes, Session]:
    """The phone: reads -> psk, e and writes <- e, ee. The desktop's payload,
    the answer to send back, and the session."""
    s = _Symmetric(prologue)
    s.mix_key_and_hash(psk)
    their_e, rest = _split_message(message)
    s.mix_hash(their_e)
    s.mix_key(their_e)
    theirs = s.decrypt_and_hash(rest)
    mine = _new_ephemeral(ephemeral)
    s.mix_hash(mine[1])
    s.mix_key(mine[1])
    s.mix_key(_dh(mine[0], their_e))
    answer = mine[1] + s.encrypt_and_hash(payload)
    from_them, to_them = s.split()
    return theirs, answer, Session(to_them, from_them, s.h)
