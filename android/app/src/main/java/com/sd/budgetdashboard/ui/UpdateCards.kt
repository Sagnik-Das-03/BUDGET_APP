package com.sd.budgetdashboard.ui

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.Button
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import com.sd.budgetdashboard.BuildConfig
import com.sd.budgetdashboard.Updater

// A new version to install, and the version this one is.

internal data class UpdateState(val checking: Boolean = false, val progress: Float? = null) {
    val busy get() = checking || progress != null
}

@Composable
internal fun UpdateCard(release: Updater.Release, state: UpdateState, onInstall: () -> Unit) {
    Section("Update available", "Version ${release.version}, you have ${BuildConfig.VERSION_NAME}") {
        state.progress?.let { LinearProgressIndicator(progress = { it }, modifier = Modifier.fillMaxWidth()) }
        Muted("Your data stays. The server stops while Android installs it; open the app again afterwards.")
        Button(onClick = onInstall, enabled = !state.busy, modifier = Modifier.fillMaxWidth()) {
            Text(if (state.progress != null) "Downloading… ${(state.progress * 100).toInt()}%" else "Download and install")
        }
    }
}

@Composable
internal fun AppVersionCard(state: UpdateState, now: Long, onCheck: () -> Unit) {
    val context = LocalContext.current
    val checked = Updater.lastCheckMs(context)
    Section("App version") {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                Text("v${BuildConfig.VERSION_NAME}", fontWeight = FontWeight.Medium)
                Muted(
                    when {
                        state.checking -> "Checking GitHub…"
                        checked == 0L -> "Updates come from GitHub. Not checked yet"
                        else -> "Up to date, checked ${duration(now - checked)} ago"
                    },
                )
            }
            TextButton(onClick = onCheck, enabled = !state.busy) { Text("Check") }
        }
    }
}
