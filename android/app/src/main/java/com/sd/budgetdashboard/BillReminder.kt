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
import java.util.Locale

private const val MORNING = 9

/** The next 9 am in this phone's time zone. */
internal fun nextMorning(now: Calendar): Long = (now.clone() as Calendar).apply {
    set(Calendar.HOUR_OF_DAY, MORNING)
    set(Calendar.MINUTE, 0)
    set(Calendar.SECOND, 0)
    set(Calendar.MILLISECOND, 0)
    if (!after(now)) add(Calendar.DAY_OF_MONTH, 1)
}.timeInMillis

/** A day as "2026-12-05", which also sorts as days do (java.time needs Android 8; this app runs from 7). */
internal fun isoDay(day: Calendar, plusDays: Int = 0): String = (day.clone() as Calendar).run {
    add(Calendar.DAY_OF_MONTH, plusDays)
    String.format(Locale.ROOT, "%04d-%02d-%02d", get(Calendar.YEAR), get(Calendar.MONTH) + 1, get(Calendar.DAY_OF_MONTH))
}

/** 150000 as "1,50,000" (en-IN) or "150,000": the app's own two ways (frontend/src/lib/format.ts).
 *  Java's formatter knows only groups of three. */
internal fun grouped(whole: Long, grouping: String): String {
    val digits = Math.abs(whole).toString()
    val head = digits.dropLast(3)
    val parts = if (grouping == "en-IN") head.reversed().chunked(2).map { it.reversed() }.reversed()
    else head.reversed().chunked(3).map { it.reversed() }.reversed()
    return (if (whole < 0) "-" else "") + (parts + digits.takeLast(3)).filter { it.isNotEmpty() }.joinToString(",")
}

internal data class DueBill(val profile: String, val name: String, val amount: String, val due: String, val late: Boolean)

/** One item of the file, as written by backend/app/dashboard/upcoming.py. */
internal data class FileBill(
    val profile: String, val name: String, val amount: Double, val due: String, val late: Boolean,
    val symbol: String = "", val grouping: String = "en-IN",
)

internal fun readBillsFile(text: String): Pair<String, List<FileBill>> {
    val file = JSONObject(text)
    val items = file.getJSONArray("items")
    return file.getString("written") to (0 until items.length()).map { items.getJSONObject(it) }.map { b ->
        FileBill(b.getString("profile"), b.getString("name"), b.getDouble("amount"), b.getString("due"),
            b.optBoolean("late"), b.optString("symbol"), b.optString("grouping", "en-IN"))
    }
}

/**
 * The bills worth a reminder this morning, from the file the phone writes after
 * each refresh: due today or tomorrow, and late ones only while the file is
 * fresh (written today or yesterday), so a bill paid since an old refresh
 * isn't nagged about.
 */
internal fun billsToMention(written: String, items: List<FileBill>, today: String, yesterday: String, tomorrow: String): List<DueBill> {
    val fresh = written >= yesterday
    return items.filter { b -> b.due in today..tomorrow || (fresh && b.late && b.due < today) }.map { b ->
        DueBill(b.profile, b.name, b.symbol + grouped(Math.round(b.amount), b.grouping), b.due, b.due < today)
    }
}

/** When the file is older than yesterday, a bill in it may have been paid since:
 *  the notification says so instead of staying quiet (a reminder is still worth more). */
internal fun staleNote(written: String, yesterday: String): String? =
    if (written >= yesterday) null else "From the refresh on $written: open the app to check"

/** "Flat rent, ₹15,000, due today": what one line of the notification says. */
internal fun describe(b: DueBill, today: String): String = "${b.name}, ${b.amount}, " + when {
    b.late -> "not seen yet"
    b.due == today -> "due today"
    else -> "due tomorrow"
}

/**
 * Each morning: a notification for bills due today or tomorrow, in any profile.
 * Reads the file itself, so neither the server nor Python has to run. Its own
 * channel, so Android's settings can switch it off alone.
 */
class BillReminder : BroadcastReceiver() {

    companion object {
        private const val CHANNEL_ID = "bill_reminder"
        private const val NOTIFICATION_ID = 1003
        private const val ACTION_REMIND = "com.sd.budgetdashboard.BILLS"

        private fun alarm(context: Context, flag: Int): PendingIntent? = PendingIntent.getBroadcast(
            context, 4, Intent(context, BillReminder::class.java).setAction(ACTION_REMIND),
            PendingIntent.FLAG_IMMUTABLE or flag,
        )

        /** Leaves one that is already set alone: it may be due this minute. */
        fun ensureScheduled(context: Context) {
            if (alarm(context, PendingIntent.FLAG_NO_CREATE) == null) schedule(context)
        }

        // Not exact, like the evening reminder: Android may show it a little later.
        private fun schedule(context: Context) {
            context.getSystemService(AlarmManager::class.java).setAndAllowWhileIdle(
                AlarmManager.RTC_WAKEUP, nextMorning(Calendar.getInstance()), alarm(context, PendingIntent.FLAG_UPDATE_CURRENT)!!,
            )
        }
    }

    override fun onReceive(context: Context, intent: Intent) {
        // Otherwise it's a restart, an update or a changed clock, which only need the alarm set again.
        if (intent.action == ACTION_REMIND) {
            val now = Calendar.getInstance()
            val today = isoDay(now)
            val (written, bills) = due(context, today, isoDay(now, -1), isoDay(now, 1))
            if (bills.isNotEmpty()) notify(context, bills, today, staleNote(written, isoDay(now, -1)))
        }
        schedule(context)
    }

    /** When the file was written, and the bills in it worth mentioning. */
    private fun due(context: Context, today: String, yesterday: String, tomorrow: String): Pair<String, List<DueBill>> = try {
        val file = File(context.filesDir, "budget/data/state/bills_due.json")
        if (!file.exists()) today to emptyList()
        else readBillsFile(file.readText()).let { (written, items) -> written to billsToMention(written, items, today, yesterday, tomorrow) }
    } catch (e: Exception) {
        Log.w("BillReminder", "Couldn't read the bills due", e)
        today to emptyList()
    }

    private fun notify(context: Context, bills: List<DueBill>, today: String, stale: String?) {
        val manager = context.getSystemService(NotificationManager::class.java)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            manager.createNotificationChannel(
                NotificationChannel(CHANNEL_ID, "Bill reminder", NotificationManager.IMPORTANCE_DEFAULT).apply {
                    description = "In the morning, bills due today or tomorrow"
                },
            )
        }
        val open = PendingIntent.getActivity(
            context, 5, Intent(context, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val lines = bills.map { describe(it, today) + if (bills.map(DueBill::profile).distinct().size > 1) " (${it.profile})" else "" }
        @Suppress("DEPRECATION")
        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) Notification.Builder(context, CHANNEL_ID)
        else Notification.Builder(context)
        manager.notify(
            NOTIFICATION_ID,
            builder
                .setContentTitle(if (bills.size == 1) lines[0] else "${bills.size} bills due soon")
                .setContentText(if (bills.size == 1) "From what repeats in ${bills[0].profile}." else lines.joinToString("; "))
                .setStyle(Notification.InboxStyle().also { style -> lines.forEach { style.addLine(it) }; stale?.let(style::setSummaryText) })
                .apply { if (stale != null) setSubText(stale) }
                .setSmallIcon(R.drawable.ic_wallet)
                .setColor(0xFF155DFC.toInt())
                .setContentIntent(open)
                .setAutoCancel(true)
                .build(),
        )
    }
}
