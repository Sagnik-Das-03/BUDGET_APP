package com.sd.budgetdashboard

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.Context
import android.content.Intent
import android.widget.RemoteViews

/**
 * The home-screen bar: a tap opens Quick add with the keyboard up, "+ Income"
 * the same with Income chosen. It shows nothing of the data, so it needs no
 * fingerprint, like the quick settings tile.
 */
class QuickAddWidget : AppWidgetProvider() {
    override fun onUpdate(context: Context, manager: AppWidgetManager, ids: IntArray) {
        val views = RemoteViews(context.packageName, R.layout.quick_add_widget).apply {
            setOnClickPendingIntent(R.id.widget_bar, open(context, income = false))
            setOnClickPendingIntent(R.id.widget_income, open(context, income = true))
        }
        ids.forEach { manager.updateAppWidget(it, views) }
    }

    private fun open(context: Context, income: Boolean): PendingIntent = PendingIntent.getActivity(
        context, if (income) 6 else 5,
        Intent(context, QuickAddActivity::class.java).putExtra(EXTRA_INCOME, income)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
    )
}
