package com.sd.budgetdashboard

import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import android.service.quicksettings.Tile
import android.service.quicksettings.TileService
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/**
 * Which accounts quick add may queue for, chosen on the app's own (locked)
 * screen, and which of them it's on now. None means it's off: the form opens
 * without a fingerprint, so it only shows those accounts' names for things.
 */
object QuickAdd {
    private fun prefs(context: Context) = context.getSharedPreferences("quick_add", Context.MODE_PRIVATE)

    // The first version knew only one account, under "account".
    fun accounts(context: Context): List<String> = prefs(context).run {
        (getStringSet("accounts", null) ?: setOfNotNull(getString("account", null))).sorted()
    }

    fun allow(context: Context, account: String, allowed: Boolean) {
        val now = accounts(context).toSet()
        prefs(context).edit().putStringSet("accounts", if (allowed) now + account else now - account).apply()
    }

    fun account(context: Context): String? = accounts(context).let { all ->
        prefs(context).getString("account", null)?.takeIf { it in all } ?: all.firstOrNull()
    }

    fun choose(context: Context, account: String) {
        prefs(context).edit().putString("account", account).apply()
    }

    fun lastProfile(context: Context, account: String): String? = prefs(context).getString("profile:$account", null)

    fun rememberProfile(context: Context, account: String, profile: String) {
        prefs(context).edit().putString("profile:$account", profile).apply()
    }
}

private const val DAY_MS = 24 * 60 * 60 * 1000L

/** This phone's current day the way the date picker counts: midnight UTC. */
internal fun dayOf(now: Calendar): Long = Calendar.getInstance(TimeZone.getTimeZone("UTC")).run {
    clear()
    set(now.get(Calendar.YEAR), now.get(Calendar.MONTH), now.get(Calendar.DAY_OF_MONTH))
    timeInMillis
}

internal fun formatDay(day: Long, pattern: String, locale: Locale = Locale.US): String =
    SimpleDateFormat(pattern, locale).apply { timeZone = TimeZone.getTimeZone("UTC") }.format(Date(day))

internal fun dayLabel(day: Long, today: Long): String = when (day) {
    today -> "Today"
    today - DAY_MS -> "Yesterday"
    else -> formatDay(day, if (formatDay(day, "yyyy") == formatDay(today, "yyyy")) "d MMM" else "d MMM yyyy", Locale.getDefault())
}

/** "Add expense" in the quick settings. On a locked phone, Android asks to unlock it first. */
class QuickAddTile : TileService() {
    override fun onStartListening() {
        qsTile?.apply {
            state = Tile.STATE_INACTIVE
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) subtitle = QuickAdd.account(this@QuickAddTile)
            updateTile()
        }
    }

    override fun onClick() {
        val intent = Intent(this, QuickAddActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            startActivityAndCollapse(PendingIntent.getActivity(this, 4, intent, PendingIntent.FLAG_IMMUTABLE))
        } else {
            @Suppress("DEPRECATION", "StartActivityAndCollapseDeprecated")
            startActivityAndCollapse(intent)
        }
    }
}
