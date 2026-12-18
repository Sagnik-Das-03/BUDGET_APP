package com.sd.budgetdashboard.ui.theme

import android.content.Context
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.ColorScheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.Color

enum class ThemeMode(val label: String) { SYSTEM("System"), LIGHT("Light"), DARK("Dark") }

/** The app screen's own light/dark choice. The dashboard in a browser has its own switch. */
object ThemeChoice {
    var mode by mutableStateOf(ThemeMode.SYSTEM)
        private set

    private fun prefs(context: Context) = context.getSharedPreferences("appearance", Context.MODE_PRIVATE)

    fun load(context: Context) {
        val saved = prefs(context).getString("theme", null)
        mode = ThemeMode.entries.find { it.name == saved } ?: ThemeMode.SYSTEM
    }

    fun set(context: Context, choice: ThemeMode) {
        mode = choice
        prefs(context).edit().putString("theme", choice.name).apply()
    }

    @Composable
    fun isDark(): Boolean = when (mode) {
        ThemeMode.SYSTEM -> isSystemInDarkTheme()
        ThemeMode.LIGHT -> false
        ThemeMode.DARK -> true
    }
}

@Composable
fun BudgetDashboardTheme(darkTheme: Boolean = ThemeChoice.isDark(), content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = if (darkTheme) DarkColors else LightColors, content = content)
}

val ColorScheme.running: Color get() = if (this === DarkColors) RunningDark else RunningLight
