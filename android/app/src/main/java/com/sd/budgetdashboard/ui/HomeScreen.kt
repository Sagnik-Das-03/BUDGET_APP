package com.sd.budgetdashboard.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.sd.budgetdashboard.BuildConfig
import com.sd.budgetdashboard.Connection
import com.sd.budgetdashboard.DataStatus
import com.sd.budgetdashboard.DesktopLink
import com.sd.budgetdashboard.Phase
import com.sd.budgetdashboard.PyHost
import com.sd.budgetdashboard.R
import com.sd.budgetdashboard.ServerService
import com.sd.budgetdashboard.Updater
import com.sd.budgetdashboard.localIpAddress
import com.sd.budgetdashboard.ui.theme.ThemeChoice
import com.sd.budgetdashboard.ui.theme.ThemeMode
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
