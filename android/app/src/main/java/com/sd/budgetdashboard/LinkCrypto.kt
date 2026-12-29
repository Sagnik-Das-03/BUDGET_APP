package com.sd.budgetdashboard

import com.google.crypto.tink.subtle.X25519
import java.security.KeyFactory
import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.interfaces.ECPublicKey
import java.security.spec.ECGenParameterSpec
import java.security.spec.X509EncodedKeySpec
import javax.crypto.Cipher
import javax.crypto.KeyAgreement
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

/**
 * The operations the desktop link needs (backend/app/phone_link/wire.py and
 * noise.py), the same ones the desktop gets from its Python package. Called by
 * link_glue.py.
 */
object LinkCrypto {
    /** Noise's X25519 (RFC 7748): a private key is 32 random bytes. Tink's, as
     *  Android itself has it only from 13 on. */
    @JvmStatic
    fun x25519Public(private: ByteArray): ByteArray = X25519.publicFromPrivate(private)

    @JvmStatic
    fun x25519(private: ByteArray, peer: ByteArray): ByteArray = X25519.computeSharedSecret(private, peer)

    @JvmStatic
    fun newKey(): KeyPair =
        KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()

    @JvmStatic
    fun publicKey(pair: KeyPair): ByteArray = pair.public.encoded

    @JvmStatic
    fun shared(pair: KeyPair, peer: ByteArray): ByteArray {
        val theirs = KeyFactory.getInstance("EC").generatePublic(X509EncodedKeySpec(peer)) as ECPublicKey
        require(theirs.params.curve == (pair.public as ECPublicKey).params.curve) { "Unexpected key type" }
        return KeyAgreement.getInstance("ECDH").run {
            init(pair.private)
            doPhase(theirs, true)
            generateSecret()
        }
    }

    @JvmStatic
    fun seal(key: ByteArray, nonce: ByteArray, data: ByteArray, context: ByteArray): ByteArray =
        run(Cipher.ENCRYPT_MODE, key, nonce, data, context)

    @JvmStatic
    fun open(key: ByteArray, nonce: ByteArray, data: ByteArray, context: ByteArray): ByteArray =
        run(Cipher.DECRYPT_MODE, key, nonce, data, context)

    private fun run(mode: Int, key: ByteArray, nonce: ByteArray, data: ByteArray, context: ByteArray): ByteArray =
        Cipher.getInstance("AES/GCM/NoPadding").run {
            init(mode, SecretKeySpec(key, "AES"), GCMParameterSpec(128, nonce))
            updateAAD(context)
            doFinal(data)
        }
}
