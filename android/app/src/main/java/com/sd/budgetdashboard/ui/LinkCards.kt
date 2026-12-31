package com.sd.budgetdashboard.ui

import android.content.Context
import android.text.format.DateUtils
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.IntentSenderRequest
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import com.google.mlkit.vision.barcode.common.Barcode
import com.google.mlkit.vision.codescanner.GmsBarcodeScannerOptions
import com.google.mlkit.vision.codescanner.GmsBarcodeScanning
import androidx.compose.ui.text.font.FontWeight
import com.sd.budgetdashboard.MainActivity
import com.sd.budgetdashboard.DesktopLink
import com.sd.budgetdashboard.GoogleAuth
import com.sd.budgetdashboard.Phase
import com.sd.budgetdashboard.R
import com.sd.budgetdashboard.ServerService
import com.sd.budgetdashboard.ui.theme.running
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

// Linking to the desktop (on the Wi-Fi or by QR code) and signing in with Google.

@Composable
internal fun DesktopCard(link: DesktopLink?, onFind: (Boolean) -> Unit, onUnlink: () -> Unit, onScan: () -> Unit) {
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

internal fun scanQr(context: Context, onText: (String) -> Unit, onError: (String) -> Unit) {
    val options = GmsBarcodeScannerOptions.Builder().setBarcodeFormats(Barcode.FORMAT_QR_CODE).build()
    MainActivity.keepUnlockedOnce = true
    GmsBarcodeScanning.getClient(context, options).startScan()
        .addOnSuccessListener { code -> code.rawValue?.let(onText) ?: onError("That code has no text.") }
        .addOnFailureListener { MainActivity.keepUnlockedOnce = false; onError("The scanner couldn't start: ${it.message ?: "Google Play services may need an update."}") }
}

@Composable
internal fun GoogleCard(onDone: (String) -> Unit, onSignedIn: () -> Unit) {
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
