package com.sd.budgetdashboard

import android.annotation.SuppressLint
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.view.ContextThemeWrapper
import android.view.ViewGroup
import android.webkit.CookieManager
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebChromeClient
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebView
import android.webkit.WebViewClient

const val DASHBOARD_URL = "http://127.0.0.1:$PORT"

/** Only this phone's own server. Anything else belongs in the browser. */
internal fun isDashboard(url: String): Boolean = url == DASHBOARD_URL || url.startsWith("$DASHBOARD_URL/")

/** Opens a web address in the phone's browser; nothing else a page could ask for. */
fun openInBrowser(context: Context, url: String) {
    if (!url.startsWith("http://") && !url.startsWith("https://")) return
    runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
}

/**
 * The dashboard inside the app. In a browser tab it would be another app, so
 * this one would lock. One page is kept while the app runs, so going to the
 * app's home screen, or unlocking, comes back to the same place, still logged in.
 */
class Dashboard(private val context: Context) {
    private var page: WebView? = null
    private var dark = false
    private var failed = false

    /** The page, loaded again if it couldn't be last time. */
    fun view(dark: Boolean): WebView {
        // The theme is what the site sees as the system's light or dark, and is fixed once made.
        if (this.dark != dark) close()
        this.dark = dark
        val view = page ?: create().also { page = it; it.loadUrl(DASHBOARD_URL) }
        if (failed) {
            failed = false
            view.reload()
        }
        (view.parent as? ViewGroup)?.removeView(view)
        return view
    }

    /** False when there is nowhere to go back to. */
    fun back(): Boolean = page?.takeIf { it.canGoBack() }?.goBack() != null

    fun close() {
        page?.let {
            (it.parent as? ViewGroup)?.removeView(it)
            it.destroy()
        }
        page = null
        failed = false
    }

    /** The login cookie is otherwise written to storage only now and then. */
    fun saveLogin() {
        if (page != null) CookieManager.getInstance().flush()
    }

    @SuppressLint("SetJavaScriptEnabled") // our own site, and isDashboard keeps others out
    private fun create(): WebView {
        val theme = if (dark) android.R.style.Theme_Material_NoActionBar else android.R.style.Theme_Material_Light_NoActionBar
        return WebView(ContextThemeWrapper(context, theme)).apply {
            // Otherwise the page is told its screen is 0 high, and "full height" collapses.
            layoutParams = ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT)
            settings.javaScriptEnabled = true
            settings.domStorageEnabled = true
            settings.allowFileAccess = false
            settings.allowContentAccess = false
            setBackgroundColor(if (dark) 0xFF131211.toInt() else 0xFFF9F9F7.toInt())
            // Only our own pages load here (shouldOverrideUrlLoading below).
            addJavascriptInterface(ShareBridge(this@Dashboard.context), "BudgetApp")
            webChromeClient = WebChromeClient()
            webViewClient = object : WebViewClient() {
                override fun shouldOverrideUrlLoading(view: WebView, request: WebResourceRequest): Boolean {
                    val url = request.url.toString()
                    if (isDashboard(url)) return false
                    if (request.isForMainFrame) openInBrowser(view.context, url)
                    return true
                }

                override fun onReceivedError(view: WebView, request: WebResourceRequest, error: WebResourceError) {
                    if (request.isForMainFrame) failed = true
                }

                // Without this, Android ends the whole app, and with it the server.
                override fun onRenderProcessGone(view: WebView, detail: RenderProcessGoneDetail): Boolean {
                    if (view === page) failed = true
                    return true
                }
            }
        }
    }
}
