package com.sd.budgetdashboard

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.graphics.drawable.Icon
import android.os.Build
import android.os.IBinder
import android.util.Log
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import java.net.InetSocketAddress
import java.net.Socket
import kotlin.concurrent.thread

enum class Phase { STOPPED, STARTING, RUNNING, STOPPING }

const val PORT = 8000

/**
 * Keeps the Python server alive in the foreground. Its notification counts
 * the uptime and has a Stop button, which really ends the server (stopping
 * the service alone used to leave it answering in the background).
 */
class ServerService : Service() {

    companion object {
        private const val CHANNEL_ID = "server_channel"
        private const val NOTIFICATION_ID = 1001
        private const val ACTION_STOP = "com.sd.budgetdashboard.STOP"

        // What the screen shows. The service and MainActivity share one
        // process, so this stays true however often the screen is recreated.
        var phase by mutableStateOf(Phase.STOPPED)
            private set
        var startedAt by mutableStateOf(0L)
            private set
        var failure by mutableStateOf<String?>(null)
            private set

        /** Off: only this phone can open the dashboard. */
        var onWifi by mutableStateOf(true)
            private set

        // Ended only to listen somewhere else, so it starts again.
        @Volatile
        private var relisten = false

        private fun prefs(context: Context) = context.getSharedPreferences("server", Context.MODE_PRIVATE)

        fun loadOnWifi(context: Context) {
            onWifi = prefs(context).getBoolean("on_wifi", true)
        }

        /** Takes effect straight away, also while the server runs. */
        fun setOnWifi(context: Context, on: Boolean) {
            onWifi = on
            prefs(context).edit().putBoolean("on_wifi", on).apply()
            if (phase != Phase.RUNNING) return
            phase = Phase.STARTING
            relisten = true
            start(context) // the notification shows the address
            thread(name = "server-relisten") {
                try {
                    PyHost.stopServer()
                } catch (e: Exception) {
                    Log.w("ServerService", "Couldn't listen again", e)
                }
            }
        }

        // Start right after Stop waits for the old server to free the port.
        @Volatile
        private var worker: Thread? = null

        fun start(context: Context) {
            val intent = Intent(context, ServerService::class.java)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) context.startForegroundService(intent)
            else context.startService(intent)
        }

        fun stop(context: Context) {
            context.stopService(Intent(context, ServerService::class.java))
        }
    }

    override fun onCreate() {
        super.onCreate()
        loadOnWifi(this)
        relisten = false
        phase = Phase.STARTING
        failure = null
        startedAt = System.currentTimeMillis()
        createNotificationChannel()
        startForeground(NOTIFICATION_ID, createNotification())

        val previous = worker
        worker = thread(name = "server") {
            val me = Thread.currentThread()
            try {
                previous?.join()
                PyHost.start(this)
                if (phase == Phase.STARTING) {
                    do {
                        relisten = false
                        watchForStartup(me)
                        PyHost.runServer(onWifi)
                    } while (relisten)
                }
            } catch (e: Throwable) {
                Log.e("ServerService", "Server failed", e)
                if (worker === me) failure = e.userMessage()
            }
            if (worker === me) {
                phase = Phase.STOPPED
                stopSelf()
            }
        }
    }

    /** RUNNING only once the port really answers, not as soon as Start is tapped. */
    private fun watchForStartup(server: Thread) = thread(name = "startup-watch") {
        while (server.isAlive && phase == Phase.STARTING) {
            try {
                Socket().use { it.connect(InetSocketAddress("127.0.0.1", PORT), 500) }
                if (phase == Phase.STARTING) phase = Phase.RUNNING
            } catch (_: Exception) {
                Thread.sleep(200)
            }
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopSelf()
            return START_NOT_STICKY
        }
        startForeground(NOTIFICATION_ID, createNotification())
        return START_STICKY
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onDestroy() {
        super.onDestroy()
        val stopping = worker?.takeIf { it.isAlive } ?: return
        if (phase == Phase.STOPPED) return // it ended by itself
        phase = Phase.STOPPING
        relisten = false
        thread(name = "server-stop") {
            // Repeated: a server that is still starting up can't hear it yet.
            // Until it's gone even if Start is tapped meanwhile - the new one
            // is waiting for exactly that.
            while (stopping.isAlive) {
                try {
                    PyHost.stopServer()
                } catch (e: Exception) {
                    Log.w("ServerService", "Stop failed", e)
                }
                stopping.join(300)
            }
        }
    }

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val channel = NotificationChannel(CHANNEL_ID, "Server", NotificationManager.IMPORTANCE_LOW).apply {
            description = "Shown while the dashboard server is running"
        }
        getSystemService(NotificationManager::class.java).createNotificationChannel(channel)
    }

    private fun createNotification(): Notification {
        val flags = PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), flags)
        val stop = PendingIntent.getService(
            this, 1, Intent(this, ServerService::class.java).setAction(ACTION_STOP), flags,
        )
        @Suppress("DEPRECATION")
        val builder = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) Notification.Builder(this, CHANNEL_ID)
        else Notification.Builder(this)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            builder.setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE)
        }
        return builder
            .setContentTitle("Budget Tracker is running")
            .setContentText(if (!onWifi) "Only on this phone" else localIpAddress()?.let { "http://$it:$PORT" } ?: "Not on Wi-Fi")
            .setSmallIcon(R.drawable.ic_wallet)
            .setColor(0xFF155DFC.toInt())
            .setWhen(startedAt)
            .setShowWhen(true)
            .setUsesChronometer(true) // Android counts the uptime itself
            .setContentIntent(open)
            .addAction(
                Notification.Action.Builder(Icon.createWithResource(this, R.drawable.ic_stop), "Stop server", stop).build(),
            )
            .setOngoing(true)
            .build()
    }
}
