package com.sd.budgetdashboard

import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import android.service.quicksettings.Tile
import android.service.quicksettings.TileService

/**
 * Which account quick add queues for, chosen on the app's own (locked) screen.
 * None means it's off: the form opens without a fingerprint, so it only ever
 * shows that account's profile and category names.
 */
object QuickAdd {
    private fun prefs(context: Context) = context.getSharedPreferences("quick_add", Context.MODE_PRIVATE)

    fun account(context: Context): String? = prefs(context).getString("account", null)

    fun setAccount(context: Context, account: String?) {
        prefs(context).edit().clear().apply { if (account != null) putString("account", account) }.apply()
    }

    fun lastProfile(context: Context): String? = prefs(context).getString("profile", null)

    fun rememberProfile(context: Context, profile: String) {
        prefs(context).edit().putString("profile", profile).apply()
    }
}

/** "Add expense" in the quick settings. On a locked phone, Android asks to unlock it first. */
class QuickAddTile : TileService() {
    override fun onStartListening() {
        qsTile?.apply {
            state = Tile.STATE_INACTIVE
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
