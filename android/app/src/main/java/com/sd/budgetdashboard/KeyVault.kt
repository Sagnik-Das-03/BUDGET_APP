package com.sd.budgetdashboard

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Log
import java.io.File
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * The app's secrets - the read-only Google service account keys the linked
 * desktop sends (one per Sheet), and the key shared with that desktop - each
 * encrypted on disk with an AES-GCM key
 * that lives in the phone's own keystore and can't be read out of it. The
 * files are useless on any other device, and the APK itself carries no key at
 * all. Decrypted only into memory, to hand to Python.
 */
object KeyVault {
    const val GOOGLE = "google_key" // the one key picked on the phone before; deleted, there is no default
    const val READERS = "reader_keys" // used by link_glue.py
    const val LINK = "desktop_link" // used by link_glue.py

    private const val ALIAS = "google_key"
    private const val CIPHER = "AES/GCM/NoPadding"
    private const val IV_BYTES = 12

    private fun file(context: Context, name: String) = File(context.filesDir, "$name.enc")

    private fun secret(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(ALIAS, null) as? SecretKey)?.let { return it }
        return KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").run {
            init(
                KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                    .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .setKeySize(256)
                    .build(),
            )
            generateKey()
        }
    }

    fun exists(context: Context, name: String) = file(context, name).exists()

    @JvmStatic
    fun save(context: Context, name: String, text: String) {
        val cipher = Cipher.getInstance(CIPHER).apply { init(Cipher.ENCRYPT_MODE, secret()) }
        val sealed = cipher.iv + cipher.doFinal(text.toByteArray())
        // Written beside it and renamed, so a crash never leaves half a key.
        val tmp = File(context.filesDir, "$name.tmp")
        tmp.writeBytes(sealed)
        check(tmp.renameTo(file(context, name))) { "Couldn't store the key" }
    }

    /** Null if there is none, or the keystore no longer accepts it (then it has to be added again). */
    @JvmStatic
    fun load(context: Context, name: String): String? = try {
        file(context, name).takeIf { it.exists() }?.readBytes()?.let { sealed ->
            val cipher = Cipher.getInstance(CIPHER)
            cipher.init(Cipher.DECRYPT_MODE, secret(), GCMParameterSpec(128, sealed, 0, IV_BYTES))
            String(cipher.doFinal(sealed, IV_BYTES, sealed.size - IV_BYTES))
        }
    } catch (e: Exception) {
        Log.e("KeyVault", "Stored key can't be decrypted", e)
        null
    }

    @JvmStatic
    fun delete(context: Context, name: String) {
        file(context, name).delete()
    }
}
