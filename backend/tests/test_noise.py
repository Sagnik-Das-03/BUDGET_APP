"""The phone link's Noise handshake (app/phone_link/noise.py) against the
Noise test vectors (cacophony, Noise_NNpsk0_25519_AESGCM_SHA256)."""
import pytest

from app.phone_link import noise
from app.phone_link.wire import Refused

h = bytes.fromhex
VECTOR = {
    "prologue": h("4a6f686e2047616c74"),
    "psk": h("54686973206973206d7920417573747269616e20706572737065637469766521"),
    "init_e": h("893e28b9dc6ca8d611ab664754b8ceb7bac5117349a4439a6b0569da977c464a"),
    "resp_e": h("bbdb4cdbd309f1a1f2e1456967fe288cadd6f712d65dc7b7793d5e63da6b375b"),
    "hash": h("9f3b1f9afd7767767b5b9d1069844a6154fdbdcc36dfb3e31c0fffc5c973d530"),
    "messages": [
        ("4c756477696720766f6e204d69736573",
         "ca35def5ae56cec33dc2036731ab14896bc4c75dbb07a61f879f8e3afa4c79447c37a89fc17813788d30df2d59501d6066f5f8aecc3406bbd9829f2d24a531b1"),
        ("4d757272617920526f746862617264",
         "95ebc60d2b1fa672c1f46a8aa265ef51bfe38e7ccb39ec5be34069f1448088432f29d79368ef9de4e1ae7a362fb05bf0ad668e026bf5714554497b3a720461"),
        ("462e20412e20486179656b", "7c01e898a6201f36aecee532e29cd0b7f8ffa29d3366ad0dce39a6"),
        ("4361726c204d656e676572", "a9ff535aace3db6a1da1a7fb00fe2de2622bb373abad9fb42c00e0"),
        ("4a65616e2d426170746973746520536179", "6cfc49a3e65472edc2d0152abe5ce950170a8a47c959f30bd48b5f0aacf29adbfd"),
        ("457567656e2042f6686d20766f6e2042617765726b",
         "9bc86e6d974ed21ba04604a94aa68de21677eb409ead070c0cd569b069ee19ba142aa4c1a9"),
    ],
}


def test_x25519_like_rfc_7748():
    """Section 6.1; the phone's LinkCryptoTest.kt checks the same."""
    from app.phone_link import wire
    alice = h("77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a")
    bob = h("5dab087e624a8a4b79e17f8b83800ee66f3bb1292618b6fd1c2f8b27ff88e0eb")
    assert wire.crypto.x25519_public(alice).hex() == "8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a"
    assert wire.crypto.x25519(alice, wire.crypto.x25519_public(bob)).hex() == \
        "4a5d9d5ba4ce2de1728e3bf480350f25e07e21c947d19e3376f09b3c1e161742"


def test_the_noise_test_vector():
    v, (m1, m2, *rest) = VECTOR, [(h(p), h(c)) for p, c in VECTOR["messages"]]
    desktop = noise.Initiator(v["psk"], v["prologue"], ephemeral=v["init_e"])
    first = desktop.first(m1[0])
    assert first == m1[1]
    got, second, phone = noise.respond(v["psk"], v["prologue"], first, m2[0], ephemeral=v["resp_e"])
    assert got == m1[0] and second == m2[1]
    payload, mine = desktop.second(second)
    assert payload == m2[0] and mine.handshake_hash == phone.handshake_hash == v["hash"]
    for i, (plain, cipher) in enumerate(rest):  # the desktop first, then by turns
        sender, receiver = (mine, phone) if i % 2 == 0 else (phone, mine)
        assert sender.send(plain) == cipher and receiver.receive(cipher) == plain


def test_another_key_or_a_changed_byte_is_refused():
    desktop = noise.Initiator(b"k" * 32, b"p")
    first = desktop.first()
    with pytest.raises(Refused):
        noise.respond(b"x" * 32, b"p", first)  # not linked to this desktop
    with pytest.raises(Refused):
        noise.respond(b"k" * 32, b"q", first)  # another prologue
    with pytest.raises(Refused):
        noise.respond(b"k" * 32, b"p", first[:-1] + bytes([first[-1] ^ 1]))
    _, second, phone = noise.respond(b"k" * 32, b"p", first)
    _, session = desktop.second(second)
    sent = session.send(b"hello")
    with pytest.raises(Refused):
        phone.receive(sent[:-1] + bytes([sent[-1] ^ 1]))
    assert phone.receive(sent) == b"hello"  # a changed copy doesn't use up the real one's number


def test_a_message_counts_once():
    desktop = noise.Initiator(b"k" * 32, b"p")
    _, second, phone = noise.respond(b"k" * 32, b"p", desktop.first())
    _, session = desktop.second(second)
    sent = session.send(b"one")
    assert phone.receive(sent) == b"one"
    with pytest.raises(Refused):
        phone.receive(sent)  # the same again: its number is used


def test_a_low_order_key_is_refused():
    desktop = noise.Initiator(b"k" * 32, b"p")
    first = desktop.first()
    with pytest.raises(Refused):
        noise.respond(b"k" * 32, b"p", bytes(32) + first[32:])
    with pytest.raises(Refused):
        noise.respond(b"k" * 32, b"p", b"short")
