package com.sd.budgetdashboard.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.sd.budgetdashboard.Connection
import com.sd.budgetdashboard.PORT
import com.sd.budgetdashboard.Phase
import com.sd.budgetdashboard.R
import com.sd.budgetdashboard.ServerService
import com.sd.budgetdashboard.ui.theme.running

// The phone's own server: on or off, its address, and who is connected.

@Composable
internal fun ServerCard(ip: String?, now: Long, onStart: () -> Unit, onStop: () -> Unit, onOpenDashboard: () -> Unit) {
    val phase = ServerService.phase
    Section {
        Row(verticalAlignment = Alignment.CenterVertically) {
            val dot = when (phase) {
                Phase.RUNNING -> MaterialTheme.colorScheme.running
                Phase.STOPPED -> MaterialTheme.colorScheme.outline
                else -> MaterialTheme.colorScheme.primary
            }
            Box(Modifier.size(10.dp).background(dot, CircleShape))
            Spacer(Modifier.width(10.dp))
            Text(
                when (phase) {
                    Phase.RUNNING -> "Running"
                    Phase.STOPPED -> "Stopped"
                    Phase.STARTING -> "Starting…"
                    Phase.STOPPING -> "Stopping…"
                },
                style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold, modifier = Modifier.weight(1f),
            )
            if (phase == Phase.RUNNING) Muted("Up ${duration(now - ServerService.startedAt)}")
        }

        if (phase == Phase.RUNNING) {
            Button(onClick = onOpenDashboard, modifier = Modifier.fillMaxWidth().height(50.dp)) {
                IconText(R.drawable.ic_open, "Open dashboard")
            }
            if (ServerService.onWifi) {
                if (ip == null) Muted("This phone isn't on a Wi-Fi network, so other devices can't reach it.")
                else AddressPanel("http://$ip:$PORT")
            }
        }
        WifiSwitch(enabled = phase == Phase.RUNNING || phase == Phase.STOPPED)
        ServerService.failure?.let { if (phase == Phase.STOPPED) Notice("The server stopped: $it") }

        if (phase == Phase.STOPPED) {
            Button(onClick = onStart, modifier = Modifier.fillMaxWidth().height(50.dp)) {
                IconText(R.drawable.ic_play, "Start server")
            }
        } else {
            OutlinedButton(
                onClick = onStop, enabled = phase != Phase.STOPPING, modifier = Modifier.fillMaxWidth().height(50.dp),
                colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error),
            ) { IconText(R.drawable.ic_stop, "Stop server") }
        }
    }
}

@Composable
internal fun WifiSwitch(enabled: Boolean) {
    val context = LocalContext.current
    val on = ServerService.onWifi
    Row(verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text("Share on Wi-Fi", fontWeight = FontWeight.Medium)
            Muted(
                if (on) "Devices on this Wi-Fi can open it and log in with their account"
                else "Only this phone can open it. Other devices can't connect",
            )
        }
        Spacer(Modifier.width(12.dp))
        Switch(
            checked = on, enabled = enabled, modifier = Modifier.semantics { contentDescription = "Share on Wi-Fi" },
            onCheckedChange = { ServerService.setOnWifi(context, it) },
        )
    }
}

@Composable
internal fun AddressPanel(url: String) {
    val clipboard = LocalClipboardManager.current
    Column(
        Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.primaryContainer, RoundedCornerShape(12.dp)).padding(14.dp),
    ) {
        Text(
            "Open on any device on this Wi-Fi",
            style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onPrimaryContainer,
        )
        Spacer(Modifier.height(4.dp))
        SelectionContainer {
            Text(
                url, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.SemiBold,
                style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.onPrimaryContainer,
            )
        }
    }
    FilledTonalButton(onClick = { clipboard.setText(AnnotatedString(url)) }, modifier = Modifier.fillMaxWidth()) {
        IconText(R.drawable.ic_copy, "Copy address")
    }
}

private const val CONNECTIONS_SHOWN = 5

@Composable
internal fun ConnectionsCard(
    connections: List<Connection>, ip: String?, now: Long,
    onBlock: (String) -> Unit, onUnblock: (String) -> Unit, onClear: () -> Unit,
) {
    var showAll by remember { mutableStateOf(false) }
    val running = ServerService.phase == Phase.RUNNING
    val active = if (running) connections.count { it.active } else 0
    Section(
        "Connections",
        when {
            connections.isEmpty() -> "Nobody has opened the dashboard yet"
            active == 0 -> "Nobody connected right now"
            active == 1 -> "1 device connected now"
            else -> "$active devices connected now"
        },
    ) {
        if (connections.isEmpty()) return@Section
        Column {
            (if (showAll) connections else connections.take(CONNECTIONS_SHOWN)).forEachIndexed { i, connection ->
                if (i > 0) HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                ConnectionRow(
                    connection, running && connection.active, connection.loopback || connection.ip == ip, now,
                    onBlock = { onBlock(connection.ip) }, onUnblock = { onUnblock(connection.ip) },
                )
            }
        }
        Row {
            // Blocked devices that haven't been back are all that's left after clearing.
            if (connections.any { it.requests > 0 }) TextButton(onClick = onClear) { Text("Clear history") }
            Spacer(Modifier.weight(1f))
            if (connections.size > CONNECTIONS_SHOWN) {
                TextButton(onClick = { showAll = !showAll }) {
                    Text(if (showAll) "Show fewer" else "Show all ${connections.size}")
                }
            }
        }
    }
}

@Composable
internal fun ConnectionRow(
    connection: Connection, active: Boolean, thisPhone: Boolean, now: Long,
    onBlock: () -> Unit, onUnblock: () -> Unit,
) {
    Row(Modifier.fillMaxWidth().padding(vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        val dot = when {
            connection.blocked -> MaterialTheme.colorScheme.error
            active -> MaterialTheme.colorScheme.running
            else -> MaterialTheme.colorScheme.outline
        }
        Box(Modifier.size(8.dp).background(dot, CircleShape))
        Spacer(Modifier.width(14.dp))
        Column(Modifier.weight(1f)) {
            Text(connection.device, fontWeight = FontWeight.Medium, maxLines = 1, overflow = TextOverflow.Ellipsis)
            val requests = if (connection.requests == 1) "1 request" else "%,d requests".format(connection.requests)
            Muted((if (thisPhone) "This phone" else connection.ip) + if (connection.requests > 0) " · $requests" else "")
            val seen = if (active) "active now" else "${duration(now - connection.lastSeenMs)} ago"
            when {
                !connection.blocked -> Muted("${connection.profile.ifEmpty { "Not logged in" }} · $seen")
                connection.lastSeenMs > 0 -> Muted("Blocked · last tried $seen")
                else -> Muted("Blocked")
            }
            if (connection.wrongPasswords > 0) {
                Text(
                    if (connection.wrongPasswords == 1) "1 wrong password" else "${connection.wrongPasswords} wrong passwords",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error,
                )
            }
        }
        when {
            connection.blocked -> TextButton(onClick = onUnblock) { Text("Unblock") }
            !thisPhone -> TextButton(
                onClick = onBlock, colors = ButtonDefaults.textButtonColors(contentColor = MaterialTheme.colorScheme.error),
            ) { Text("Block") }
        }
    }
}

/** Off until the button is tapped, and off again by itself after a few minutes. */
