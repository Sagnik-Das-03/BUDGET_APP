package com.sd.budgetdashboard

import android.app.Activity
import android.content.ClipData
import android.content.Context
import android.content.Intent
import android.os.Handler
import android.os.Looper
import android.util.Base64
import android.webkit.JavascriptInterface
import androidx.core.content.FileProvider
import java.io.File

/**
 * The page's way to the phone's share menu (WhatsApp, mail, Bluetooth...): the
 * in-app browser has none. It can only hand over a file the page made; that
 * file is the queue, already sealed for the linked desktop.
 */
class ShareBridge(private val context: Context) {
    @JavascriptInterface
    fun shareFile(name: String, base64: String): Boolean {
        if (base64.length > LIMIT * 4 / 3 + 4) return false
        val bytes = runCatching { Base64.decode(base64, Base64.DEFAULT) }.getOrNull() ?: return false
        val safe = name.replace(Regex("[^A-Za-z0-9._-]"), "_").take(60).ifBlank { "budget-queue.btq" }
        // One at a time: the last one shared is the only one kept.
        val folder = File(context.cacheDir, "shared").apply { mkdirs(); listFiles()?.forEach { it.delete() } }
        val file = File(folder, safe).apply { writeBytes(bytes) }
        val uri = FileProvider.getUriForFile(context, "${context.packageName}.files", file)
        val send = Intent(Intent.ACTION_SEND)
            .setType("application/octet-stream")
            .putExtra(Intent.EXTRA_STREAM, uri)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        send.clipData = ClipData.newRawUri(safe, uri)
        val menu = Intent.createChooser(send, "Send the queue to your desktop")
        if (context !is Activity) menu.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        Handler(Looper.getMainLooper()).post { runCatching { context.startActivity(menu) } }
        return true
    }

    private companion object {
        const val LIMIT = 2_000_000
    }
}
