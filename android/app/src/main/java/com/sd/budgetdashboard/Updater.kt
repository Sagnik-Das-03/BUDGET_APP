package com.sd.budgetdashboard

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.net.Uri
import android.os.Build
import android.provider.Settings
import android.widget.Toast
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/**
 * Updates from GitHub Releases. scripts/release_phone.bat attaches the signed app to
 * each tag as budget-tracker-v<version>-<versionCode>.apk; this finds the
 * newest, downloads it and hands it to Android's installer, which shows its
 * own Install screen and accepts it only if it is signed with this app's key.
 */
object Updater {
    private const val PREFS = "updates"
    private const val CHECK_EVERY_MS = 6 * 60 * 60 * 1000L
    private val ASSET = Regex("""^budget-tracker-v[\w.+-]+?-(\d+)\.apk$""")

    data class Release(val version: String, val code: Int, val url: String, val size: Long, val sha256: String)

    /** The versionCode in an asset's name, or null for anything else attached to the release. */
    fun codeOf(assetName: String): Int? = ASSET.matchEntire(assetName)?.groupValues?.get(1)?.toIntOrNull()

    fun lastCheckMs(context: Context): Long = prefs(context).getLong("checked", 0L)

    /**
     * Time to ask GitHub again: six hours on, or at once while the last answer was
     * a newer version (Android restarts the app when you allow it to install apps,
     * which would otherwise forget the update it had just found).
     */
    fun due(context: Context): Boolean =
        System.currentTimeMillis() - lastCheckMs(context) > CHECK_EVERY_MS ||
            prefs(context).getInt("found", 0) > BuildConfig.VERSION_CODE

    /** The newest release if it is newer than this app, else null. Throws when GitHub can't be reached. */
    fun check(context: Context): Release? {
        val json = JSONObject(get(BuildConfig.UPDATE_URL).bufferedReader().use { it.readText() })
        val assets = json.optJSONArray("assets")
        val newest = (0 until (assets?.length() ?: 0)).map { assets!!.getJSONObject(it) }
            .mapNotNull { a -> codeOf(a.optString("name"))?.let { it to a } }
            .maxByOrNull { it.first }
        prefs(context).edit().putLong("checked", System.currentTimeMillis()).putInt("found", newest?.first ?: 0).apply()
        val (code, asset) = newest ?: return null
        if (code <= BuildConfig.VERSION_CODE) return null
        return Release(
            version = json.optString("tag_name").removePrefix("v"),
            code = code,
            url = asset.getString("browser_download_url"),
            size = asset.optLong("size"),
            sha256 = asset.optString("digest").removePrefix("sha256:").lowercase(),
        )
    }

    /** Downloads the release into the app's cache and checks it is this app, newer, and unchanged. */
    fun download(context: Context, release: Release, progress: (Float) -> Unit): File {
        val dir = File(context.cacheDir, "update").apply { deleteRecursively(); mkdirs() }
        val file = File(dir, "update.apk")
        val digest = MessageDigest.getInstance("SHA-256")
        get(release.url).use { input ->
            file.outputStream().use { out ->
                val buffer = ByteArray(64 * 1024)
                var done = 0L
                while (true) {
                    val n = input.read(buffer)
                    if (n < 0) break
                    out.write(buffer, 0, n)
                    digest.update(buffer, 0, n)
                    done += n
                    if (release.size > 0) progress(done.toFloat() / release.size)
                }
            }
        }
        val sum = digest.digest().joinToString("") { "%02x".format(it) }
        if (release.sha256.isNotEmpty() && sum != release.sha256) {
            file.delete()
            error("The download was damaged. Try again.")
        }
        @Suppress("DEPRECATION")
        val info = context.packageManager.getPackageArchiveInfo(file.path, 0)
        @Suppress("DEPRECATION")
        val code = if (Build.VERSION.SDK_INT >= 28) info?.longVersionCode?.toInt() else info?.versionCode
        if (info?.packageName != context.packageName || (code ?: 0) <= BuildConfig.VERSION_CODE) {
            file.delete()
            error("That file isn't a newer Budget Tracker.")
        }
        return file
    }

    /** False when Android first needs permission to install apps from here; its settings page is opened. */
    fun mayInstall(context: Context): Boolean {
        if (Build.VERSION.SDK_INT < 26 || context.packageManager.canRequestPackageInstalls()) return true
        context.startActivity(
            Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${context.packageName}"))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
        )
        return false
    }

    /** Hands the file to Android's installer; [InstallResult] shows its Install screen. */
    fun install(context: Context, file: File) {
        val installer = context.packageManager.packageInstaller
        val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL)
            .apply { setAppPackageName(context.packageName) }
        val id = installer.createSession(params)
        installer.openSession(id).use { session ->
            file.inputStream().use { input ->
                session.openWrite("app.apk", 0, file.length()).use { out ->
                    input.copyTo(out)
                    session.fsync(out)
                }
            }
            val flags = PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0)
            val done = PendingIntent.getBroadcast(context, id, Intent(context, InstallResult::class.java), flags)
            session.commit(done.intentSender)
        }
    }

    private fun get(url: String) = (URL(url).openConnection() as HttpURLConnection).run {
        connectTimeout = 15_000
        readTimeout = 30_000
        setRequestProperty("Accept", "application/vnd.github+json")
        setRequestProperty("User-Agent", "budget-tracker-app")
        if (responseCode != 200) error("GitHub answered $responseCode. Try again later.")
        inputStream
    }

    private fun prefs(context: Context) = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
}

/** Android's answers about an update: ask the user, or say why it failed. */
class InstallResult : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        when (intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)) {
            PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                @Suppress("DEPRECATION")
                val confirm = if (Build.VERSION.SDK_INT >= 33) intent.getParcelableExtra(Intent.EXTRA_INTENT, Intent::class.java)
                else intent.getParcelableExtra(Intent.EXTRA_INTENT)
                confirm?.let { context.startActivity(it.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
            }
            PackageInstaller.STATUS_SUCCESS -> Unit // this app is replaced, nothing left to say
            PackageInstaller.STATUS_FAILURE_ABORTED -> Toast.makeText(context, "Update cancelled.", Toast.LENGTH_SHORT).show()
            PackageInstaller.STATUS_FAILURE_CONFLICT, PackageInstaller.STATUS_FAILURE_INCOMPATIBLE ->
                Toast.makeText(context, "That update is signed with another key, so it was refused. Your app and data are unchanged.", Toast.LENGTH_LONG).show()
            else -> {
                val why = intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE).orEmpty()
                Toast.makeText(context, "The update failed. $why".trim(), Toast.LENGTH_LONG).show()
            }
        }
    }
}
