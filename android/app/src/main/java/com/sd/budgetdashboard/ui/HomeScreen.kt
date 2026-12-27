package com.sd.budgetdashboard.ui

import android.app.StatusBarManager
import android.content.ComponentName
import android.content.Context
import android.text.format.DateUtils
import android.os.Build
import android.widget.Toast
import androidx.annotation.RequiresApi
import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedCard
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.IntentSenderRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.codescanner.GmsBarcodeScannerOptions
import com.google.mlkit.vision.codescanner.GmsBarcodeScanning
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.sd.budgetdashboard.BuildConfig
import com.sd.budgetdashboard.Connection
import com.sd.budgetdashboard.DataStatus
import com.sd.budgetdashboard.MainActivity
import com.sd.budgetdashboard.DesktopLink
import com.sd.budgetdashboard.GoogleAuth
import com.sd.budgetdashboard.PORT
import com.sd.budgetdashboard.Phase
import com.sd.budgetdashboard.Profile
import com.sd.budgetdashboard.PyHost
import com.sd.budgetdashboard.QuickAdd
import com.sd.budgetdashboard.QuickAddTile
import com.sd.budgetdashboard.R
import com.sd.budgetdashboard.ServerService
import com.sd.budgetdashboard.Updater
import com.sd.budgetdashboard.localIpAddress
import com.sd.budgetdashboard.ui.theme.ThemeChoice
import com.sd.budgetdashboard.ui.theme.ThemeMode
import com.sd.budgetdashboard.ui.theme.running
import com.sd.budgetdashboard.userMessage
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.runtime.saveable.rememberSaveable

@Composable
fun HomeScreen(
    message: String?,
    onMessageShown: () -> Unit,
    onStart: () -> Unit,
    onStop: () -> Unit,
    onOpenDashboard: () -> Unit,
) {
    val snackbar = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    var status by remember { mutableStateOf<DataStatus?>(null) }
    var connections by remember { mutableStateOf(emptyList<Connection>()) }
    var now by remember { mutableStateOf(System.currentTimeMillis()) }
    var ip by remember { mutableStateOf<String?>(null) }
    var confirmRebuild by remember { mutableStateOf(false) }
    var link by remember { mutableStateOf<DesktopLink?>(null) }
    var confirmUnlink by remember { mutableStateOf(false) }
    var scanned by remember { mutableStateOf<Pair<String, String>?>(null) }
    val context = LocalContext.current
    var blocking by remember { mutableStateOf<String?>(null) }
    var update by remember { mutableStateOf<Updater.Release?>(null) }
    var updateState by remember { mutableStateOf(UpdateState()) }
    var tab by rememberSaveable { mutableStateOf(HomeTab.HOME) }

    suspend fun reload() {
        ip = withContext(Dispatchers.IO) { localIpAddress() }
        status = withContext(Dispatchers.IO) { runCatching { PyHost.status() }.getOrNull() } ?: status
        connections = withContext(Dispatchers.IO) { runCatching { PyHost.connections() }.getOrNull() } ?: connections
        link = withContext(Dispatchers.IO) { runCatching { PyHost.desktopLink() }.getOrNull() } ?: link
    }

    LaunchedEffect(message) {
        if (message != null) {
            reload()
            snackbar.showSnackbar(message)
            onMessageShown()
        }
    }
    LaunchedEffect(Unit) {
        while (true) {
            reload()
            delay(if ((link?.secondsLeft ?: 0) > 0) 1000 else 3000)
        }
    }
    LaunchedEffect(Unit) {
        while (true) {
            now = System.currentTimeMillis()
            delay(1000)
        }
    }

    fun checkForUpdate(quiet: Boolean) {
        if (updateState.busy) return
        scope.launch {
            updateState = UpdateState(checking = true)
            val result = withContext(Dispatchers.IO) { runCatching { Updater.check(context) } }
            updateState = UpdateState()
            result.onSuccess { update = it }
            if (!quiet) snackbar.showSnackbar(
                result.fold({ if (it == null) "You have the newest version." else "Version ${it.version} is ready to install." }, { it.userMessage() }),
            )
        }
    }

    fun installUpdate(release: Updater.Release) {
        if (updateState.busy || !Updater.mayInstall(context)) return
        scope.launch {
            updateState = UpdateState(progress = 0f)
            val result = withContext(Dispatchers.IO) {
                runCatching {
                    val file = Updater.download(context, release) { p -> updateState = UpdateState(progress = p) }
                    Updater.install(context, file)
                }
            }
            updateState = UpdateState()
            result.onFailure { snackbar.showSnackbar(it.userMessage()) }
        }
    }

    LaunchedEffect(Unit) { if (Updater.due(context)) checkForUpdate(quiet = true) }

    fun run(done: String, action: () -> Unit) {
        scope.launch {
            val result = withContext(Dispatchers.IO) {
                try {
                    action()
                    done
                } catch (e: Exception) {
                    e.userMessage()
                }
            }
            reload()
            snackbar.showSnackbar(result)
        }
    }

    // Reading the Sheets reports a problem in the status instead of throwing.
    fun runData(done: String, action: () -> Unit) = run(done) {
        action()
        PyHost.status().error.let { if (it.isNotEmpty()) error(it) }
    }

    blocking?.let { address ->
        AlertDialog(
            onDismissRequest = { blocking = null },
            title = { Text("Block $address?") },
            text = {
                Text(
                    "Every browser on that device is refused straight away, until you unblock it here. " +
                        "If it joins the Wi-Fi with a new address it can try again, so change your account password " +
                        "on the desktop too if someone knows it who shouldn't.",
                )
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        blocking = null
                        run("$address is blocked.") { PyHost.setBlocked(address, true) }
                    },
                    colors = ButtonDefaults.textButtonColors(contentColor = MaterialTheme.colorScheme.error),
                ) { Text("Block") }
            },
            dismissButton = { TextButton(onClick = { blocking = null }) { Text("Cancel") } },
        )
    }
    link?.takeIf { it.code.isNotEmpty() && !it.confirmed }?.let { linking ->
        AlertDialog(
            onDismissRequest = {}, // only a clear yes or no
            title = { Text("Link ${linking.codeFrom}?") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text(
                        linking.code.chunked(3).joinToString(" "), fontFamily = FontFamily.Monospace,
                        style = MaterialTheme.typography.displaySmall, fontWeight = FontWeight.SemiBold,
                    )
                    Text("Does your desktop show the same number? If it doesn't, someone else may be trying to link.")
                }
            },
            confirmButton = {
                TextButton(onClick = {
                    run("Now confirm it on the desktop too.") { PyHost.confirmDesktop(linking.code) }
                }) { Text("Same number") }
            },
            dismissButton = {
                TextButton(onClick = { run("Not linked.") { PyHost.findDesktop(false) } }) { Text("No, cancel") }
            },
        )
    }
    scanned?.let { (desktop, code) ->
        AlertDialog(
            onDismissRequest = {},
            title = { Text("Linked to $desktop") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text(
                        code.chunked(3).joinToString(" "), fontFamily = FontFamily.Monospace,
                        style = MaterialTheme.typography.displaySmall, fontWeight = FontWeight.SemiBold,
                    )
                    Text("Check that the desktop shows the same number, then press Linked there.")
                }
            },
            confirmButton = { TextButton(onClick = { scanned = null }) { Text("Same number") } },
            dismissButton = {
                TextButton(onClick = {
                    scanned = null
                    run("Unlinked. Show a new code on the desktop and scan again.") { PyHost.unlinkDesktop() }
                }) { Text("Different") }
            },
        )
    }
    if (confirmUnlink) {
        AlertDialog(
            onDismissRequest = { confirmUnlink = false },
            title = { Text("Unlink ${link?.desktop}?") },
            text = { Text("It can't collect from this phone any more until you link it again. What you queued stays here.") },
            confirmButton = {
                TextButton(
                    onClick = {
                        confirmUnlink = false
                        run("Unlinked.") { PyHost.unlinkDesktop() }
                    },
                    colors = ButtonDefaults.textButtonColors(contentColor = MaterialTheme.colorScheme.error),
                ) { Text("Unlink") }
            },
            dismissButton = { TextButton(onClick = { confirmUnlink = false }) { Text("Cancel") } },
        )
    }
    if (confirmRebuild) {
        AlertDialog(
            onDismissRequest = { confirmRebuild = false },
            title = { Text("Rebuild from Google Sheets?") },
            text = {
                Text(
                    "Deletes every profile stored on this phone and reads it all again from the Sheets. " +
                        "Nothing in Google Sheets changes, and your Google keys stay. " +
                        "Without a connection, nothing is deleted.",
                )
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        confirmRebuild = false
                        runData("Everything was read again from Google Sheets.") { PyHost.rebuild() }
                    },
                    colors = ButtonDefaults.textButtonColors(contentColor = MaterialTheme.colorScheme.error),
                ) { Text("Delete and rebuild") }
            },
            dismissButton = { TextButton(onClick = { confirmRebuild = false }) { Text("Cancel") } },
        )
    }

    Scaffold(
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snackbar) },
        // Three short pages instead of one long scroll.
        bottomBar = {
            NavigationBar {
                HomeTab.entries.forEach { t ->
                    NavigationBarItem(
                        selected = tab == t, onClick = { tab = t },
                        icon = { Icon(painterResource(t.icon), contentDescription = null) }, label = { Text(t.label) },
                    )
                }
            }
        },
    ) { insets ->
        Column(
            Modifier.fillMaxSize().padding(insets).verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(start = 4.dp, bottom = 4.dp)) {
                Logo(40.dp)
                Spacer(Modifier.width(12.dp))
                Column(Modifier.weight(1f)) {
                    Row {
                        Text("Budget Tracker", Modifier.alignByBaseline(), style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)
                        Spacer(Modifier.width(8.dp))
                        Text(
                            "v${BuildConfig.VERSION_NAME}", Modifier.alignByBaseline(), style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    Muted("Your dashboard, hosted on this phone")
                }
                ThemeMenu()
            }
            update?.let { UpdateCard(it, updateState, onInstall = { installUpdate(it) }) }
            when (tab) {
                HomeTab.HOME -> {
                    ServerCard(ip, now, onStart, onStop, onOpenDashboard)
                    DataCard(
                        status, now,
                        onRefresh = { runData("Up to date with Google Sheets.") { PyHost.refresh() } },
                        onRebuild = { confirmRebuild = true },
                    )
                }
                HomeTab.DEVICES -> {
                    if (ServerService.phase == Phase.RUNNING || connections.isNotEmpty()) {
                        ConnectionsCard(
                            connections, ip, now,
                            onBlock = { blocking = it },
                            onUnblock = { address -> run("$address can connect again.") { PyHost.setBlocked(address, false) } },
                            onClear = { run("Connection history deleted.") { PyHost.clearConnections() } },
                        )
                }
                DesktopCard(
                    link,
                    onFind = { on -> run(if (on) "On the desktop press \u201cLook for phone\u201d: Account settings, under Phone." else "Stopped looking.") { PyHost.findDesktop(on) } },
                    onUnlink = { confirmUnlink = true },
                    onScan = {
                        scanQr(context, onText = { text ->
                            scope.launch {
                                try {
                                    scanned = withContext(Dispatchers.IO) {
                                        PyHost.start(context)
                                        PyHost.linkFromQr(text)
                                    }
                                    reload()
                                } catch (e: Exception) {
                                    snackbar.showSnackbar(e.userMessage())
                                }
                            }
                        }, onError = { scope.launch { snackbar.showSnackbar(it) } })
                    },
                )
                }
                HomeTab.SETTINGS -> {
                    GoogleCard(
                        onDone = { message -> scope.launch { snackbar.showSnackbar(message) } },
                        onSignedIn = { runData("Signed in. Up to date with Google Sheets.") { PyHost.refresh() } },
                    )
                    QuickAddCard(status)
                    SecurityCard(status)
                    if (update == null) AppVersionCard(updateState, now, onCheck = { checkForUpdate(quiet = false) })
                }
            }
        }
    }
}

private enum class HomeTab(val label: String, val icon: Int) {
    HOME("Home", R.drawable.ic_wallet),
    DEVICES("Devices", R.drawable.ic_link),
    SETTINGS("Settings", R.drawable.ic_lock),
}

private val ThemeMode.icon: Int
    get() = when (this) {
        ThemeMode.SYSTEM -> R.drawable.ic_system
        ThemeMode.LIGHT -> R.drawable.ic_sun
        ThemeMode.DARK -> R.drawable.ic_moon
    }

@Composable
private fun ThemeMenu() {
    val context = LocalContext.current
    var open by remember { mutableStateOf(false) }
    Box {
        IconButton(onClick = { open = true }) {
            Icon(painterResource(ThemeChoice.mode.icon), "Theme: ${ThemeChoice.mode.label}", Modifier.size(20.dp))
        }
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            ThemeMode.entries.forEach { mode ->
                val chosen = mode == ThemeChoice.mode
                DropdownMenuItem(
                    text = { Text(mode.label, fontWeight = if (chosen) FontWeight.SemiBold else null) },
                    leadingIcon = { Icon(painterResource(mode.icon), null, Modifier.size(18.dp)) },
                    trailingIcon = { if (chosen) Icon(painterResource(R.drawable.ic_check), "Selected", Modifier.size(18.dp)) },
                    onClick = {
                        ThemeChoice.set(context, mode)
                        open = false
                    },
                )
            }
        }
    }
}

@Composable
private fun ServerCard(ip: String?, now: Long, onStart: () -> Unit, onStop: () -> Unit, onOpenDashboard: () -> Unit) {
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
private fun WifiSwitch(enabled: Boolean) {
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
private fun AddressPanel(url: String) {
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
private fun ConnectionsCard(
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
private fun ConnectionRow(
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
@Composable
private fun DesktopCard(link: DesktopLink?, onFind: (Boolean) -> Unit, onUnlink: () -> Unit, onScan: () -> Unit) {
    val running = ServerService.phase == Phase.RUNNING
    val desktop = link?.desktop.orEmpty()
    val looking = running && (link?.secondsLeft ?: 0) > 0
    Section(
        "Desktop",
        when {
            link == null -> "Loading…"
            link.confirmed -> "Waiting for the desktop to confirm…"
            desktop.isNotEmpty() -> "Gets the transactions you queue here"
            looking -> "Visible to desktops on this Wi-Fi"
            else -> "Link your desktop app to send it the transactions you queue here"
        },
    ) {
        if (looking && link?.nearby == false) LinearProgressIndicator(Modifier.fillMaxWidth())
        val stop = { onFind(false) }
        val timer = { s: Int -> "${s / 60}:${"%02d".format(s % 60)}" }
        if (desktop.isNotEmpty()) {
            // One row per linked desktop: its name and news, its buttons beside it.
            val heard = link?.lastContact ?: 0
            val quiet = heard > 0 && System.currentTimeMillis() / 1000 - heard > 86_400
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(desktop, fontWeight = FontWeight.Medium)
                    Muted(
                        when {
                            looking && link?.nearby == true -> "Connected"
                            looking -> "Looking…"
                            heard > 0 -> "Last heard ${DateUtils.getRelativeTimeSpanString(heard * 1000)}"
                            else -> "Not heard from yet"
                        },
                    )
                }
                if (looking) TextButton(onClick = stop) { Text("Stop ${timer(link!!.secondsLeft)}") }
                else TextButton(onClick = { onFind(true) }, enabled = running && ServerService.onWifi) { Text("Look") }
                TextButton(onClick = onUnlink, enabled = !looking, colors = ButtonDefaults.textButtonColors(contentColor = MaterialTheme.colorScheme.error)) {
                    Text("Unlink")
                }
            }
            if (quiet) Muted("Quiet for over a day. If it was unlinked on the desktop, unlink here too.")
            if (!looking && !running) Muted("Look needs the server on.")
            else if (!looking && !ServerService.onWifi) Muted("Look needs Share on Wi-Fi on.")
        } else if (looking) {
            OutlinedButton(onClick = stop, modifier = Modifier.fillMaxWidth()) { Text("Stop (${timer(link!!.secondsLeft)})") }
        } else {
            // Needs no server and no Wi-Fi: the secret travels in the code.
            FilledTonalButton(onClick = onScan, enabled = link != null, modifier = Modifier.fillMaxWidth()) {
                IconText(R.drawable.ic_qr, "Scan QR code")
            }
            Muted("On the desktop open Account settings and press \u201cLink with a QR code\u201d under Phone. Works on any Wi-Fi.")
            OutlinedButton(onClick = { onFind(true) }, enabled = running && ServerService.onWifi && link != null, modifier = Modifier.fillMaxWidth()) {
                IconText(R.drawable.ic_link, "Find on this Wi-Fi instead")
            }
            if (!running) Muted("Finding on Wi-Fi needs the server on.")
            else if (!ServerService.onWifi) Muted("Finding on Wi-Fi needs Share on Wi-Fi on.")
        }
    }
}

/** Google's scanner from Play services: it asks for the camera itself, this app never sees it. */
private fun scanQr(context: Context, onText: (String) -> Unit, onError: (String) -> Unit) {
    val options = GmsBarcodeScannerOptions.Builder().setBarcodeFormats(Barcode.FORMAT_QR_CODE).build()
    MainActivity.keepUnlockedOnce = true
    GmsBarcodeScanning.getClient(context, options).startScan()
        .addOnSuccessListener { code -> code.rawValue?.let(onText) ?: onError("That code has no text.") }
        .addOnFailureListener { MainActivity.keepUnlockedOnce = false; onError("The scanner couldn't start: ${it.message ?: "Google Play services may need an update."}") }
}

@Composable
private fun QuickAddCard(status: DataStatus?) {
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
private fun offerTile(context: Context) {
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
private fun DataCard(status: DataStatus?, now: Long, onRefresh: () -> Unit, onRebuild: () -> Unit) {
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
private fun ProfileRow(profile: Profile) {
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
private fun GoogleCard(onDone: (String) -> Unit, onSignedIn: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var signedIn by remember { mutableStateOf(GoogleAuth.signedIn(context)) }
    var email by remember { mutableStateOf(GoogleAuth.email(context)) }
    var busy by remember { mutableStateOf(false) }
    fun signedIn(found: String?) {
        signedIn = true
        email = found
        onSignedIn()
    }
    val picker = rememberLauncherForActivityResult(ActivityResultContracts.StartIntentSenderForResult()) { result ->
        busy = false
        try {
            signedIn(GoogleAuth.finish(context, result.data))
        } catch (e: Exception) {
            onDone(GoogleAuth.message(e))
        }
    }
    Section("Google", "Only for an account that signs in with Google on the desktop") {
        if (signedIn) {
            SettingRow(R.drawable.ic_key, "Signed in", email ?: "With your Google account", "Sign out") {
                GoogleAuth.signOut(context)
                signedIn = false
                email = null
                onDone("Signed out here. To cut the app off completely, remove it under your Google account's third-party access.")
            }
        } else {
            FilledTonalButton(
                enabled = !busy, modifier = Modifier.fillMaxWidth(),
                onClick = {
                    busy = true
                    scope.launch {
                        try {
                            when (val step = withContext(Dispatchers.IO) { GoogleAuth.begin(context, pickAgain = true) }) {
                                is GoogleAuth.Step.Done -> { busy = false; signedIn(step.email) }
                                is GoogleAuth.Step.Ask -> {
                                    MainActivity.keepUnlockedOnce = true
                                    picker.launch(IntentSenderRequest.Builder(step.intent.intentSender).build())
                                }
                            }
                        } catch (e: Exception) {
                            busy = false
                            onDone(GoogleAuth.message(e))
                        }
                    }
                },
            ) { Text("Sign in with Google") }
            Muted("Use the Google account that signed in on the desktop. The phone only reads: it can open just the Sheets this app made. Profiles with a view-only key from the desktop don't need this.")
        }
    }
}

@Composable
private fun SecurityCard(status: DataStatus?) {
    Section("Security") {
        val missing = status?.hasKey == false
        SettingRow(
            R.drawable.ic_key, "Google keys",
            if (missing) "Missing. Link this phone to the desktop: it sends each profile's read-only key"
            else "View-only, one per Sheet, from the desktop. Stored encrypted by this phone",
        )
    }
}

private data class UpdateState(val checking: Boolean = false, val progress: Float? = null) {
    val busy get() = checking || progress != null
}

@Composable
private fun UpdateCard(release: Updater.Release, state: UpdateState, onInstall: () -> Unit) {
    Section("Update available", "Version ${release.version}, you have ${BuildConfig.VERSION_NAME}") {
        state.progress?.let { LinearProgressIndicator(progress = { it }, modifier = Modifier.fillMaxWidth()) }
        Muted("Your data stays. The server stops while Android installs it; open the app again afterwards.")
        Button(onClick = onInstall, enabled = !state.busy, modifier = Modifier.fillMaxWidth()) {
            Text(if (state.progress != null) "Downloading… ${(state.progress * 100).toInt()}%" else "Download and install")
        }
    }
}

@Composable
private fun AppVersionCard(state: UpdateState, now: Long, onCheck: () -> Unit) {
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

@Composable
private fun SettingRow(icon: Int, title: String, text: String, action: String? = null, onClick: () -> Unit = {}) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Icon(painterResource(icon), null, Modifier.size(20.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
        Spacer(Modifier.width(14.dp))
        Column(Modifier.weight(1f)) {
            Text(title, fontWeight = FontWeight.Medium)
            Muted(text)
        }
        if (action != null) TextButton(onClick = onClick) { Text(action) }
    }
}

// ---------- pieces ----------

@Composable
private fun Section(title: String? = null, subtitle: String? = null, content: @Composable ColumnScope.() -> Unit) {
    OutlinedCard(
        Modifier.fillMaxWidth(), shape = RoundedCornerShape(18.dp),
        colors = CardDefaults.outlinedCardColors(containerColor = MaterialTheme.colorScheme.surface),
        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
    ) {
        Column(Modifier.padding(18.dp).animateContentSize(), verticalArrangement = Arrangement.spacedBy(14.dp)) {
            if (title != null) {
                Column {
                    Text(title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                    if (subtitle != null) Muted(subtitle)
                }
            }
            content()
        }
    }
}

@Composable
private fun Muted(text: String) {
    Text(text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
}

@Composable
private fun Notice(text: String) {
    Text(
        text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onErrorContainer,
        modifier = Modifier.fillMaxWidth().background(MaterialTheme.colorScheme.errorContainer, RoundedCornerShape(10.dp)).padding(12.dp),
    )
}

@Composable
private fun IconText(icon: Int, text: String) {
    Icon(painterResource(icon), null, Modifier.size(18.dp))
    Spacer(Modifier.width(8.dp))
    Text(text)
}

private fun duration(ms: Long): String {
    val s = (ms / 1000).coerceAtLeast(0)
    return when {
        s < 60 -> "${s}s"
        s < 3600 -> "${s / 60}m ${s % 60}s"
        s < 86400 -> "${s / 3600}h ${s % 3600 / 60}m"
        else -> "${s / 86400}d ${s % 86400 / 3600}h"
    }
}
