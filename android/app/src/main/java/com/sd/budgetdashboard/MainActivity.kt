package com.sd.budgetdashboard

import android.Manifest
import android.content.pm.PackageManager
import android.graphics.Color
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
import com.sd.budgetdashboard.ui.theme.BudgetDashboardTheme
import com.sd.budgetdashboard.ui.theme.ThemeChoice
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

// FragmentActivity, not ComponentActivity - BiometricPrompt requires it.
class MainActivity : FragmentActivity() {

    companion object {
        /** Set just before this app opens a screen of its own over itself
         *  (the QR scanner): the next pause doesn't re-lock. */
        @Volatile var keepUnlockedOnce = false

        /** Longer than a scan takes: away this long, it asks again anyway. */
        private const val SCAN_GRACE_MS = 60_000L

        /** In the app's files folder, on a test build: no lock (testSkipsLock). */
        private const val TEST_SKIP_LOCK = "test_skip_lock"
    }

    // When the scanner skipped the lock (onPause): 0 when it didn't.
    private var keptUnlockedAt = 0L

    // Re-locks whenever the app leaves the foreground (see onPause) - a
    // banking-app-style re-prompt, not just a one-time gate at process start.
    private var unlocked by mutableStateOf(false)

    // False while Python loads, which takes a moment on a cold start. The lock
    // above guards this screen; browsers, this phone's own included, log in
    // with their account (app/security/one_login.py).
    private var ready by mutableStateOf(false)
    private var loadError by mutableStateOf<String?>(null)
    private var message by mutableStateOf<String?>(null)

    // Kept here, not in the UI: the lock replaces what's showing.
    private val dashboard by lazy { Dashboard(this) }
    private var dashboardOpen by mutableStateOf(false)

    private val askNotifications = registerForActivityResult(ActivityResultContracts.RequestPermission()) { }


    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        QueueReminder.ensureScheduled(this)
        BillReminder.ensureScheduled(this)
        ThemeChoice.load(this)
        ServerService.loadOnWifi(this)

        lifecycleScope.launch {
            try {
                withContext(Dispatchers.IO) { PyHost.start(this@MainActivity) }
                ready = true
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
                    !ready -> LoadingScreen(loadError)
                    dashboardOpen -> DashboardScreen(dashboard, dark, onHome = { dashboardOpen = false })
                    else -> HomeScreen(
                        message = message,
                        onMessageShown = { message = null },
                        onStart = { startServer() },
                        onStop = { ServerService.stop(this) },
                        onOpenDashboard = { dashboardOpen = true },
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
        // Home pressed from the scanner and back much later: not a scan any more.
        if (keptUnlockedAt > 0 && System.currentTimeMillis() - keptUnlockedAt > SCAN_GRACE_MS) unlocked = false
        keptUnlockedAt = 0L
        if (!unlocked) authenticate()
    }

    override fun onResume() {
        super.onResume()
        keepUnlockedOnce = false
    }

    override fun onPause() {
        super.onPause()
        // The QR scanner opens over this app: re-locking then would swap the
        // home screen for the lock screen and drop the scanned code.
        if (keepUnlockedOnce) {
            keepUnlockedOnce = false
            keptUnlockedAt = System.currentTimeMillis()
        } else unlocked = false // onStart asks again next time
        dashboard.saveLogin()
    }

    override fun onDestroy() {
        dashboard.close()
        super.onDestroy()
    }

    /** Test builds only, for automated testing over USB:
     *  `adb shell run-as com.sd.budgetdashboard touch files/test_skip_lock`
     *  turns the lock off, `... rm files/test_skip_lock` back on. A release
     *  build never reads the file, and run-as only works on a test build. */
    private fun testSkipsLock() = BuildConfig.DEBUG && java.io.File(filesDir, TEST_SKIP_LOCK).exists()

    private fun authenticate() {
        if (testSkipsLock()) {
            Log.w("MainActivity", "Test build: lock skipped ($TEST_SKIP_LOCK)")
            unlocked = true
            return
        }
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
