package com.sd.budgetdashboard

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertThrows
import org.junit.Test
import java.security.KeyFactory
import java.security.KeyPair
import java.security.spec.PKCS8EncodedKeySpec
import java.security.spec.X509EncodedKeySpec

/** The expected values come from the desktop's side (backend/app/phone_link/wire.py); both have to agree exactly. */
class LinkCryptoTest {
    private fun hex(s: String) = s.chunked(2).map { it.toInt(16).toByte() }.toByteArray()

    private val key = ByteArray(32) { it.toByte() }
    private val nonce = ByteArray(12) { it.toByte() }
    private val context = "context".toByteArray()
    private val sealed = hex("a5806f2af7d5e258e227f1eed4985a521479b52c1a5738f48823251622")

    @Test
    fun agreesOnTheSameSecretAsTheDesktop() {
        // Made up for this test, used nowhere else.
        val mine = KeyFactory.getInstance("EC").run {
            KeyPair(
                generatePublic(X509EncodedKeySpec(hex("3059301306072a8648ce3d020106082a8648ce3d03010703420004e9a100b9a9b9341c33da8400f61cc571180a9e8a0d34924565b0ca0770dbc0b97713a85abce37b486f222dd2b5033e4573a3cce7a72def7d6c5a9ec3e8bb13e6"))),
                generatePrivate(PKCS8EncodedKeySpec(hex("308187020100301306072a8648ce3d020106082a8648ce3d030107046d306b0201010420eb6fbbf3f501e12b5db6c9f121f45b90d5a4756c58cd7e218257f5c823233152a14403420004e9a100b9a9b9341c33da8400f61cc571180a9e8a0d34924565b0ca0770dbc0b97713a85abce37b486f222dd2b5033e4573a3cce7a72def7d6c5a9ec3e8bb13e6"))),
            )
        }
        val desktop = hex("3059301306072a8648ce3d020106082a8648ce3d03010703420004317941b79ee86e0195310cf8b47468b8c497590e033b28d86816723c4fac961a1abeb909e967f183aee3759adf3f1a5847cd2c77d26f46b669a3121495067fb1")
        assertArrayEquals(hex("964d72721ae86b1bee4920c9c65ab5141d2abd42cb30023b91e04fe5a8a5d698"), LinkCrypto.shared(mine, desktop))
    }

    @Test
    fun x25519LikeRfc7748() {
        // RFC 7748, section 6.1; the desktop's test_noise.py checks the same.
        val alice = hex("77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a")
        val bob = hex("5dab087e624a8a4b79e17f8b83800ee66f3bb1292618b6fd1c2f8b27ff88e0eb")
        assertArrayEquals(hex("8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a"), LinkCrypto.x25519Public(alice))
        val shared = hex("4a5d9d5ba4ce2de1728e3bf480350f25e07e21c947d19e3376f09b3c1e161742")
        assertArrayEquals(shared, LinkCrypto.x25519(alice, LinkCrypto.x25519Public(bob)))
        assertArrayEquals(shared, LinkCrypto.x25519(bob, LinkCrypto.x25519Public(alice)))
    }

    @Test
    fun x25519RefusesALowOrderKey() {
        assertThrows(Exception::class.java) { LinkCrypto.x25519(ByteArray(32) { 1 }, ByteArray(32)) }
    }

    @Test
    fun twoPhonesAgreeToo() {
        val (a, b) = LinkCrypto.newKey() to LinkCrypto.newKey()
        assertArrayEquals(LinkCrypto.shared(a, LinkCrypto.publicKey(b)), LinkCrypto.shared(b, LinkCrypto.publicKey(a)))
    }

    @Test
    fun sealsLikeTheDesktop() {
        val text = "₹120 Coffee".toByteArray()
        assertArrayEquals(sealed, LinkCrypto.seal(key, nonce, text, context))
        assertArrayEquals(text, LinkCrypto.open(key, nonce, sealed, context))
    }

    @Test
    fun refusesWhatWasAltered() {
        val altered = sealed.copyOf().also { it[0] = (it[0] + 1).toByte() }
        assertThrows(Exception::class.java) { LinkCrypto.open(key, nonce, altered, context) }
        assertThrows(Exception::class.java) { LinkCrypto.open(key, nonce, sealed, "other".toByteArray()) }
        val otherCurve = hex("3076301006072a8648ce3d020106052b81040022036200046d8ffb586122d5f71ce2d4a1fa57b8998f4d212881c864fc489d4edec32c9a260054990576b5ecad1f1be807bf729462af74309a234a49ff9420e3ee3f630f51f5d5336711bebb0365c6bb0f2cdf35973aedbe3b4e0142a93c17e81c286181e5")
        assertThrows(Exception::class.java) { LinkCrypto.shared(LinkCrypto.newKey(), otherCurve) }
    }
}
