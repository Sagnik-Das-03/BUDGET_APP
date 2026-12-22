package com.sd.budgetdashboard

import android.content.Intent
import android.graphics.Color
import android.os.Bundle
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import com.sd.budgetdashboard.ui.QuickAddSheet
import com.sd.budgetdashboard.ui.theme.BudgetDashboardTheme
import com.sd.budgetdashboard.ui.theme.ThemeChoice

/** Set by the home-screen widget's Income button. */
const val EXTRA_INCOME = "income"

/** One entry for the queue, over whatever app is open. No server needed, and no fingerprint. */
class QuickAddActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        ThemeChoice.load(this)
        val bars = SystemBarStyle.dark(Color.TRANSPARENT) // it sits on a dimmed background
        enableEdgeToEdge(statusBarStyle = bars, navigationBarStyle = bars)
        setContent {
            BudgetDashboardTheme {
                QuickAddSheet(
                    startIncome = intent.getBooleanExtra(EXTRA_INCOME, false),
                    onClose = { finish() },
                    onOpenApp = {
                        // Not into this one's own task, which is kept out of the recent apps.
                        startActivity(Intent(this, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                        finish()
                    },
                    onSaved = {
                        Toast.makeText(applicationContext, "In your queue", Toast.LENGTH_SHORT).show()
                        finish()
                    },
                )
            }
        }
    }
}
