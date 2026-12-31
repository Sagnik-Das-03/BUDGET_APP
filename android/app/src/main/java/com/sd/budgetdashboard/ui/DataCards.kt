package com.sd.budgetdashboard.ui

import android.app.StatusBarManager
import android.content.ComponentName
import android.content.Context
import android.os.Build
import android.widget.Toast
import androidx.annotation.RequiresApi
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.sd.budgetdashboard.DataStatus
import com.sd.budgetdashboard.Profile
import com.sd.budgetdashboard.QuickAdd
import com.sd.budgetdashboard.QuickAddTile
import com.sd.budgetdashboard.R

// What's on the phone: quick add, the profiles' data, and how it's kept safe.

@Composable
internal fun QuickAddCard(status: DataStatus?) {
    val context = LocalContext.current
    var allowed by remember { mutableStateOf(QuickAdd.accounts(context)) }
    val accounts = (status?.profiles.orEmpty().map { it.account }.filter { it.isNotEmpty() } + allowed).distinct().sorted()

    Section("Quick add", "Note something down from the quick settings, with the server off too") {
        accounts.forEach { account ->
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(account, Modifier.weight(1f), fontWeight = FontWeight.Medium)
                Switch(
                    checked = account in allowed, modifier = Modifier.semantics { contentDescription = "Quick add for $account" },
                    onCheckedChange = {
                        QuickAdd.allow(context, account, it)
                        allowed = QuickAdd.accounts(context)
                    },
                )
            }
        }
        Muted(
            if (allowed.isEmpty()) "Off. Switch on the accounts it may add to."
            else "Opens without your fingerprint. Shows these accounts' profile and category names, never amounts.",
        )
        if (allowed.isNotEmpty()) {
            if (Build.VERSION.SDK_INT >= 33) {
                OutlinedButton(onClick = { offerTile(context) }, modifier = Modifier.fillMaxWidth()) { IconText(R.drawable.ic_add, "Put it in quick settings") }
            } else {
                Muted("Swipe down twice, tap the pencil, and drag \u201cAdd expense\u201d up to your tiles.")
            }
        }
    }
}

@RequiresApi(33)

internal fun offerTile(context: Context) {
    context.getSystemService(StatusBarManager::class.java).requestAddTileService(
        ComponentName(context, QuickAddTile::class.java), context.getString(R.string.quick_add_tile),
        android.graphics.drawable.Icon.createWithResource(context, R.drawable.ic_add), context.mainExecutor,
    ) { result ->
        if (result == StatusBarManager.TILE_ADD_REQUEST_RESULT_TILE_ALREADY_ADDED) {
            Toast.makeText(context, "It's already there.", Toast.LENGTH_SHORT).show()
        }
    }
}

@Composable
internal fun DataCard(status: DataStatus?, now: Long, onRefresh: () -> Unit, onRebuild: () -> Unit) {
    val busy = status?.busy.orEmpty()
    Section(
        "Data",
        when {
            status == null -> "Loading…"
            busy == "rebuild" -> "Rebuilding from Google Sheets…"
            busy == "refresh" -> "Reading from Google Sheets…"
            status.lastRefreshMs == 0L -> "Read from Google Sheets every minute while the server runs"
            else -> "Read from Google Sheets ${duration(now - status.lastRefreshMs)} ago"
        },
    ) {
        if (busy.isNotEmpty()) LinearProgressIndicator(Modifier.fillMaxWidth())
        status?.error?.takeIf { it.isNotEmpty() && busy.isEmpty() }?.let { Notice(it) }

        val profiles = status?.profiles.orEmpty()
        if (profiles.isEmpty()) {
            Muted("No profiles yet. They're added in the desktop app and show up here by themselves.")
        } else {
            Column {
                profiles.forEachIndexed { i, profile ->
                    if (i > 0) HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                    ProfileRow(profile)
                }
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            FilledTonalButton(
                onClick = onRefresh, enabled = busy.isEmpty() && status?.hasKey == true, modifier = Modifier.weight(1f),
            ) { IconText(R.drawable.ic_refresh, "Refresh") }
            OutlinedButton(
                onClick = onRebuild, enabled = busy.isEmpty() && status?.hasKey == true, modifier = Modifier.weight(1f),
                colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error),
            ) { Text("Rebuild…") }
        }
    }
}

@Composable
internal fun ProfileRow(profile: Profile) {
    Row(Modifier.fillMaxWidth().padding(vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(
            Modifier.size(34.dp).background(MaterialTheme.colorScheme.surfaceVariant, CircleShape),
            contentAlignment = Alignment.Center,
        ) {
            Text(profile.name.take(1).uppercase(), fontWeight = FontWeight.SemiBold, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text(profile.name, fontWeight = FontWeight.Medium, maxLines = 1, overflow = TextOverflow.Ellipsis)
            if (profile.account.isNotEmpty()) Muted("Account ${profile.account}")
        }
        Spacer(Modifier.width(8.dp))
        Muted("%,d transactions".format(profile.transactions))
    }
}

/** For an account that signs in with Google on the desktop: the phone reads its Sheets with this. */

@Composable
internal fun SecurityCard(status: DataStatus?) {
    Section("Security") {
        val missing = status?.hasKey == false
        SettingRow(
            R.drawable.ic_key, "Google keys",
            if (missing) "Missing. Link this phone to the desktop: it sends each profile's read-only key"
            else "View-only, one per Sheet, from the desktop. Stored encrypted by this phone",
        )
    }
}
