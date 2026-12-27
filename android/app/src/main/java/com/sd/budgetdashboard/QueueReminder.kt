package com.sd.budgetdashboard

import android.app.AlarmManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Build
import android.util.Log
import org.json.JSONObject
import java.io.File
import java.util.Calendar

private const val HOUR = 20

/** The next 8 pm in this phone's time zone. */
internal fun nextReminder(now: Calendar): Long = (now.clone() as Calendar).apply {
    set(Calendar.HOUR_OF_DAY, HOUR)
    set(Calendar.MINUTE, 0)
    set(Calendar.SECOND, 0)
    set(Calendar.MILLISECOND, 0)
    if (!after(now)) add(Calendar.DAY_OF_MONTH, 1)
}.timeInMillis

/**
 * Once each evening: a notification if queued transactions haven't left this
 * phone. Reads the queue's file itself, so neither the server nor Python has to
 * run. It has its own channel, so Android's settings can switch it off alone.
 */
class QueueReminder : BroadcastReceiver() {

    companion object {
        private const val CHANNEL_ID = "queue_reminder"
        private const val NOTIFICATION_ID = 1002
        private const val ACTION_REMIND = "com.sd.budgetdashboard.REMIND"

        private fun alarm(context: Context, flag: Int): PendingIntent? = PendingIntent.getBroadcast(
            context, 2, Intent(context, QueueReminder::class.java).setAction(ACTION_REMIND),
            PendingIntent.FLAG_IMMUTABLE or flag,
        )

        /** Leaves one that is already set alone: it may be due this minute. */
        fun ensureScheduled(context: Context) {
            if (alarm(context, PendingIntent.FLAG_NO_CREATE) == null) schedule(context)
        }

        // Not exact, which would need a permission of its own: Android may
        // show it up to an hour later. One at a time, so 8 pm stays 8 pm
        // through a clock change.
        private fun schedule(context: Context) {
            context.getSystemService(AlarmManager::class.java).setAndAllowWhileIdle(
                AlarmManager.RTC_WAKEUP, nextReminder(Calendar.getInstance()), alarm(context, PendingIntent.FLAG_UPDATE_CURRENT)!!,
            )
        }
    }

    override fun onReceive(context: Context, intent: Intent) {
        // Otherwise it's a restart, an update or a changed clock, which only need the alarm set again.
        if (intent.action == ACTION_REMIND) {
            val count = unsent(context)
            if (count > 0) notify(context, count)
        }
        schedule(context)
    }

    private fun unsent(context: Context): Int = try {
        // data/state/ since the data folder got its folders (backend/app/core/paths.py); data/ before.
        val file = listOf("budget/data/state/phone_queue.json", "budget/data/phone_queue.json")
            .map { File(context.filesDir, it) }.firstOrNull { it.exists() }
        if (file == null) 0
        else JSONObject(file.readText()).getJSONArray("items").let { items ->
            (0 until items.length()).count { items.getJSONObject(it).getString("state") in setOf("waiting", "sent") }
        }
    } catch (e: Exception) {
        Log.w("QueueReminder", "Couldn't read the queue", e)
        0
    }

    private fun notify(context: Context, count: Int) {
        val manager = context.getSystemService(NotificationManager::class.java)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            manager.createNotificationChannel(
                NotificationChannel(CHANNEL_ID, "Queue reminder", NotificationManager.IMPORTANCE_DEFAULT).apply {
                    description = "In the evening, if queued transactions haven't been sent to the desktop"
                },
            )
        }
        val open = PendingIntent.getActivity(
            context, 3, Intent(context, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        @Suppress("DEPRECATION")
        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) Notification.Builder(context, CHANNEL_ID)
        else Notification.Builder(context)
        manager.notify(
            NOTIFICATION_ID,
            builder
                .setContentTitle(if (count == 1) "1 transaction not sent yet" else "$count transactions not sent yet")
                .setContentText("Send them to your desktop when you're home.")
                .setSmallIcon(R.drawable.ic_wallet)
                .setColor(0xFF155DFC.toInt())
                .setContentIntent(open)
                .setAutoCancel(true)
                .build(),
        )
    }
}
