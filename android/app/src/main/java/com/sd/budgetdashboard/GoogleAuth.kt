package com.sd.budgetdashboard

import android.accounts.Account
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.util.Log
import com.google.android.gms.auth.api.identity.AuthorizationRequest
import com.google.android.gms.auth.api.identity.AuthorizationResult
import com.google.android.gms.auth.api.identity.Identity
import com.google.android.gms.common.api.ApiException
import com.google.android.gms.common.api.CommonStatusCodes
import com.google.android.gms.common.api.Scope
import com.google.android.gms.tasks.Tasks
import java.util.concurrent.TimeUnit

/**
 * "Sign in with Google" on the phone, for an account that signs in with Google
 * on the desktop: the phone reads that account's Sheets with it when the
 * desktop sent no view-only key. Android's own account picker; no typing.
 *
 * The app asks only for drive.file (the files this app made: the desktop and
 * the phone share one Google Cloud project, so the Sheets the desktop made
 * count) and the email. Nothing secret is in the app: Google recognises it by
 * its package name and signing key (an Android client in that project).
 * Google keeps the grant; this file keeps only which account was picked.
 */
object GoogleAuth {
    private const val PREFS = "google_sign_in"
    private const val EMAIL = "email"
    private const val SIGNED_IN = "signed_in"
    private val SCOPES = listOf(Scope("https://www.googleapis.com/auth/drive.file"), Scope("email"))

    /** What signing in needs next: the token, or Google's account picker to show. */
    sealed interface Step {
        data class Done(val email: String?) : Step
        data class Ask(val intent: PendingIntent) : Step
    }

    private fun request(email: String?) = AuthorizationRequest.builder()
        .setRequestedScopes(SCOPES)
        .apply { email?.takeIf { it.isNotBlank() }?.let { setAccount(Account(it, "com.google")) } }
        .build()

    fun signedIn(context: Context): Boolean = prefs(context).getBoolean(SIGNED_IN, false)

    /** The account picked, when Google said which. */
    fun email(context: Context): String? = prefs(context).getString(EMAIL, null)

    private fun prefs(context: Context) = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    private fun remember(context: Context, result: AuthorizationResult): String? {
        @Suppress("DEPRECATION") // the only way AuthorizationResult names the account
        val email = result.toGoogleSignInAccount()?.email
        prefs(context).edit().putBoolean(SIGNED_IN, true).putString(EMAIL, email).apply()
        return email
    }

    /** Blocks: never on the main thread. pickAgain: no account named, so Google may ask which. */
    fun begin(context: Context, pickAgain: Boolean): Step {
        val result = Tasks.await(
            Identity.getAuthorizationClient(context).authorize(request(if (pickAgain) null else email(context))),
            60, TimeUnit.SECONDS,
        )
        val ask = result.pendingIntent
        return if (result.hasResolution() && ask != null) Step.Ask(ask) else Step.Done(remember(context, result))
    }

    /** What Google's picker answered. */
    fun finish(context: Context, data: Intent?): String? =
        remember(context, Identity.getAuthorizationClient(context).getAuthorizationResultFromIntent(data))

    /** For Python (viewers.py, through link_glue.py): a fresh access token, or null when not signed in or it needs asking again. */
    @JvmStatic
    fun token(context: Context): String? {
        if (!signedIn(context)) return null
        return try {
            val result = Tasks.await(Identity.getAuthorizationClient(context).authorize(request(email(context))), 30, TimeUnit.SECONDS)
            if (result.hasResolution()) null else result.accessToken
        } catch (e: Exception) {
            Log.e("GoogleAuth", "No Google token", e)
            null
        }
    }

    /** Forgets the account here; the grant itself is removed under the Google account's third-party access. */
    fun signOut(context: Context) {
        prefs(context).edit().clear().apply()
    }

    /** Google's error, in words for the screen. */
    fun message(e: Throwable): String {
        val cause = (e as? ApiException) ?: (e.cause as? ApiException)
        return when (cause?.statusCode) {
            CommonStatusCodes.DEVELOPER_ERROR ->
                "Google sign-in isn't set up for this app yet: it needs an Android client in the app's Google Cloud project."
            CommonStatusCodes.NETWORK_ERROR -> "No connection to Google."
            CommonStatusCodes.CANCELED -> "Not signed in."
            else -> e.message ?: "Google sign-in didn't work."
        }
    }
}
