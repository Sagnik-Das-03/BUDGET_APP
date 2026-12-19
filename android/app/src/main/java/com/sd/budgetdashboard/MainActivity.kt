package com.sd.budgetdashboard

import android.Manifest
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.util.Log
import androidx.activity.compose.setContent
import androidx.activity.SystemBarStyle
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.biometric.BiometricManager
import androidx.biometric.BiometricManager.Authenticators.BIOMETRIC_WEAK
import androidx.biometric.BiometricManager.Authenticators.DEVICE_CREDENTIAL
import androidx.biometric.BiometricPrompt
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.ContextCompat
import androidx.fragment.app.FragmentActivity
import androidx.lifecycle.lifecycleScope
import com.sd.budgetdashboard.ui.DashboardScreen
import com.sd.budgetdashboard.ui.HomeScreen
import com.sd.budgetdashboard.ui.LoadingScreen
import com.sd.budgetdashboard.ui.LockScreen
import com.sd.budgetdashboard.ui.SetPasswordScreen
import com.sd.budgetdashboard.ui.theme.BudgetDashboardTheme
import com.sd.budgetdashboard.ui.theme.ThemeChoice
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

// FragmentActivity, not ComponentActivity - BiometricPrompt requires it.
class MainActivity : FragmentActivity() {

    // Re-locks whenever the app leaves the foreground (see onPause) - a
    // banking-app-style re-prompt, not just a one-time gate at process start.
    private var unlocked by mutableStateOf(false)

    // Null while Python loads, which takes a moment on a cold start. The LAN
    // password is separate from the lock above: that guards this screen, the
    // password guards the server every other device talks to, which refuses
    // everything until one is set - so it's asked for before anything else.
    private var passwordSet by mutableStateOf<Boolean?>(null)
    private var loadError by mutableStateOf<String?>(null)
    private var message by mutableStateOf<String?>(null)

    // Kept here, not in the UI: the lock replaces what's showing.
    private val dashboard by lazy { Dashboard(this) }
    private var dashboardOpen by mutableStateOf(false)

    // Registered on the activity, not in the UI: picking a file pauses it,
    // which locks the screen and discards whatever was showing.
    private val pickKey = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) lifecycleScope.launch {
            message = withContext(Dispatchers.IO) { storeKey(uri) }
        }
    }
    private val askNotifications = registerForActivityResult(ActivityResultContracts.RequestPermission()) { }

    private fun storeKey(uri: Uri): String = try {
        // A real key is about 2 KB; don't read someone's video into memory.
        val text = contentResolver.openInputStream(uri)?.use { it.reader().buffered().readLimited(64 * 1024) }
            ?: error("Couldn't open that file")
        PyHost.start(this) // the process may have been restarted behind the picker
        PyHost.setGoogleKey(this, text)
        "Google key saved, encrypted. You can delete the original file now."
    } catch (e: Exception) {
        Log.w("MainActivity", "Key not stored: ${e.javaClass.simpleName}")
        e.userMessage()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        QueueReminder.ensureScheduled(this)
        ThemeChoice.load(this)
        ServerService.loadOnWifi(this)

        lifecycleScope.launch {
            try {
                passwordSet = withContext(Dispatchers.IO) {
                    PyHost.start(this@MainActivity)
                    PyHost.isPasswordSet()
                }
            } catch (e: Exception) {
                Log.e("MainActivity", "Python failed to start", e)
                loadError = e.userMessage()
            }
        }

        setContent {
            val dark = ThemeChoice.isDark()
            LaunchedEffect(dark) {
                // The clock and icons have to contrast with the chosen theme, not the system's.
                val bars = SystemBarStyle.auto(Color.TRANSPARENT, Color.TRANSPARENT) { dark }
                enableEdgeToEdge(statusBarStyle = bars, navigationBarStyle = bars)
            }
            LaunchedEffect(ServerService.phase) {
                if (ServerService.phase != Phase.RUNNING) dashboardOpen = false
            }
            BudgetDashboardTheme(dark) {
                when {
                    !unlocked -> LockScreen(onUnlock = { authenticate() })
                    passwordSet == null -> LoadingScreen(loadError)
                    passwordSet == false -> SetPasswordScreen(onSaved = { passwordSet = true })
                    dashboardOpen -> DashboardScreen(dashboard, dark, onHome = { dashboardOpen = false })
                    else -> HomeScreen(
                        message = message,
                        onMessageShown = { message = null },
                        onStart = { startServer() },
                        onStop = { ServerService.stop(this) },
                        onOpenDashboard = { dashboardOpen = true },
                        onPickKey = { pickKey.launch(arrayOf("*/*")) },
                    )
                }
            }
        }
    }

    private fun startServer() {
        // The uptime and Stop button live in the notification, which newer
        // Android versions only show if allowed. The server runs either way.
        if (Build.VERSION.SDK_INT >= 33 &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            askNotifications.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
        ServerService.start(this)
    }

    override fun onStart() {
        super.onStart()
        if (!unlocked) authenticate()
    }

    override fun onPause() {
        super.onPause()
        unlocked = false // onStart asks again next time
        dashboard.saveLogin()
    }

    override fun onDestroy() {
        dashboard.close()
        super.onDestroy()
    }

    private fun authenticate() {
        val allowed = BIOMETRIC_WEAK or DEVICE_CREDENTIAL
        if (BiometricManager.from(this).canAuthenticate(allowed) != BiometricManager.BIOMETRIC_SUCCESS) {
            // No fingerprint/face enrolled and no screen lock set up at all -
            // a personal phone, so fail OPEN rather than locking the owner out
            // of their own app over a lock they never configured.
            Log.w("MainActivity", "Biometric/device-credential auth unavailable - skipping lock")
            unlocked = true
            return
        }
        val prompt = BiometricPrompt(
            this, ContextCompat.getMainExecutor(this),
            object : BiometricPrompt.AuthenticationCallback() {
                // Errors and wrong fingers just leave it locked; the button retries.
                override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                    unlocked = true
                }
            },
        )
        prompt.authenticate(
            BiometricPrompt.PromptInfo.Builder()
                .setTitle("Unlock Budget Tracker")
                .setSubtitle("Authenticate to manage the server")
                .setAllowedAuthenticators(allowed)
                .build(),
        )
    }
}

private fun java.io.Reader.readLimited(max: Int): String {
    val out = StringBuilder()
    val buffer = CharArray(4096)
    while (true) {
        val n = read(buffer)
        if (n < 0) return out.toString()
        out.append(buffer, 0, n)
        require(out.length <= max) { "That file isn't a Google service account key." }
    }
}
