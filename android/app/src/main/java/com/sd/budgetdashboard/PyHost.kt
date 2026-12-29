package com.sd.budgetdashboard

import android.content.Context
import android.util.Log
import com.chaquo.python.PyException
import com.chaquo.python.PyObject
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

data class Profile(val name: String, val account: String, val transactions: Int)

data class Connection(
    val ip: String,
    val device: String,
    val profile: String,
    val loopback: Boolean,
    val active: Boolean,
    val blocked: Boolean,
    val lastSeenMs: Long,
    val requests: Int,
    val wrongPasswords: Int,
)

data class DataStatus(
    val lastRefreshMs: Long,
    val error: String,
    val busy: String,
    val hasKey: Boolean,
    val profiles: List<Profile>,
)

/** [code] is empty unless a desktop is being linked right now. */
data class DesktopLink(
    val desktop: String,
    val nearby: Boolean,
    val secondsLeft: Int,
    val code: String,
    val codeFrom: String,
    val confirmed: Boolean,
    /** Seconds since 1970 the linked desktop was last heard from; 0 for never (or not linked). */
    val lastContact: Long = 0,
)

data class QuickProfile(val name: String, val currency: String, val categories: List<String>, val incomeCategory: String?)

/** Every call into Python goes through here. All of them block - never call from the main thread. */
object PyHost {
    private var keyHandedOver = false

    @Synchronized
    fun start(context: Context) {
        if (!Python.isStarted()) {
            adoptOldFiles(context)
            Python.start(AndroidPlatform(context.applicationContext))
        }
        if (!keyHandedOver) {
            KeyVault.delete(context, KeyVault.GOOGLE) // one key for every Sheet: gone, each Sheet has its own now
            KeyVault.load(context, KeyVault.READERS)?.let { module("viewers").callAttr("load_readers", it) }
            keyHandedOver = true
        }
    }

    private fun module(name: String): PyObject = Python.getInstance().getModule(name)

    /** Earlier versions kept a plain copy of a Google key here: never used now, so deleted. */
    private fun adoptOldFiles(context: Context) {
        try {
            File(context.filesDir, "chaquopy/AssetFinder/app/dashboard_credentials.json").delete()
        } catch (e: Exception) {
            Log.e("PyHost", "Couldn't delete the previous version's key file", e)
        }
    }

    /** Blocks until stopServer(). */
    fun runServer(onWifi: Boolean) {
        module("server").callAttr("serve", onWifi)
    }

    fun stopServer() {
        module("server").callAttr("stop_server")
    }

    fun refresh() {
        module("viewers").callAttr("refresh_all")
    }

    fun rebuild() {
        module("viewers").callAttr("rebuild_all")
    }

    /** Devices that have talked to the server since the app started, latest first. */
    fun connections(): List<Connection> {
        val rows = JSONArray(module("traffic").callAttr("traffic_json").toString())
        return (0 until rows.length()).map { i ->
            rows.getJSONObject(i).run {
                Connection(
                    ip = getString("ip"),
                    device = getString("device"),
                    profile = getString("profile"),
                    loopback = getBoolean("loopback"),
                    active = getBoolean("active"),
                    blocked = getBoolean("blocked"),
                    lastSeenMs = (getDouble("last_seen") * 1000).toLong(),
                    requests = getInt("requests"),
                    wrongPasswords = getInt("wrong_passwords"),
                )
            }
        }
    }

    fun setBlocked(ip: String, blocked: Boolean) {
        module("traffic").callAttr("set_blocked", ip, blocked)
    }

    fun clearConnections() {
        module("traffic").callAttr("clear_history")
    }

    // "server" first: loading it is what gives the link this phone's keystore.
    private fun link(): PyObject {
        module("server")
        return module("app.phone_link.host")
    }

    fun desktopLink(): DesktopLink = JSONObject(link().callAttr("status_json").toString()).run {
        DesktopLink(
            desktop = getString("desktop"),
            nearby = getBoolean("nearby"),
            secondsLeft = getInt("seconds_left"),
            code = getString("code"),
            codeFrom = getString("code_from"),
            confirmed = getBoolean("confirmed"),
            lastContact = optLong("last_contact", 0),
        )
    }

    fun findDesktop(on: Boolean) {
        link().callAttr(if (on) "switch_on" else "switch_off")
    }

    fun confirmDesktop(code: String) {
        link().callAttr("confirm", code)
    }

    /** The desktop's QR code, scanned: its name and the number both should show. */
    fun linkFromQr(text: String): Pair<String, String> =
        JSONObject(link().callAttr("link_from_qr_json", text).toString()).run { getString("desktop") to getString("code") }

    fun unlinkDesktop() {
        link().callAttr("unlink")
    }

    fun quickProfiles(account: String): List<QuickProfile> {
        val rows = JSONArray(module("quick_add").callAttr("profiles_json", account).toString())
        return (0 until rows.length()).map { i ->
            val categories = rows.getJSONObject(i).getJSONArray("categories").let { c -> List(c.length()) { c.getJSONObject(it) } }
            QuickProfile(
                name = rows.getJSONObject(i).getString("name"),
                currency = rows.getJSONObject(i).getJSONObject("currency").getString("symbol").trim(),
                categories = categories.map { it.getString("name") },
                incomeCategory = categories.find { it.getBoolean("is_income") }?.getString("name"),
            )
        }
    }

    fun usualCategory(account: String, profile: String, description: String, income: Boolean): String =
        module("quick_add").callAttr("usual_category", account, profile, description, if (income) "Income" else "Expense").toString()

    /** [date] as yyyy-MM-dd. With [toProfile], money moved from [profile] to that one. */
    fun quickAdd(
        account: String, profile: String, date: String, amount: Double, description: String, income: Boolean, category: String,
        toProfile: String? = null,
    ) {
        val transaction = JSONObject()
            .put("date", date)
            .put("description", description)
            .put("amount", amount)
            .put("transaction_type", if (income) "Income" else "Expense")
            .put("category", category)
        module("quick_add").callAttr("add", account, profile, transaction.toString(), toProfile ?: "")
    }

    fun status(): DataStatus {
        val json = JSONObject(module("viewers").callAttr("status_json").toString())
        val rows = json.getJSONArray("profiles")
        return DataStatus(
            lastRefreshMs = (json.getDouble("last_refresh") * 1000).toLong(),
            error = json.getString("error"),
            busy = json.getString("busy"),
            hasKey = json.getBoolean("has_key"),
            profiles = (0 until rows.length()).map { i ->
                rows.getJSONObject(i).run { Profile(getString("name"), getString("account"), getInt("transactions")) }
            },
        )
    }
}

/** "ValueError: That file isn't..." -> "That file isn't..." */
fun Throwable.userMessage(): String {
    val text = message ?: return "Something went wrong"
    return if (this is PyException) text.substringAfter(": ") else text
}
