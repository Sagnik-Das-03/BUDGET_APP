package com.sd.budgetdashboard.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.key
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import com.sd.budgetdashboard.DASHBOARD_URL
import com.sd.budgetdashboard.Dashboard
import com.sd.budgetdashboard.R
import com.sd.budgetdashboard.openInBrowser

@Composable
fun DashboardScreen(dashboard: Dashboard, dark: Boolean, onHome: () -> Unit) {
    val context = LocalContext.current
    BackHandler { if (!dashboard.back()) onHome() }
    Column(Modifier.fillMaxSize().background(MaterialTheme.colorScheme.surface).safeDrawingPadding()) {
        Row(Modifier.fillMaxWidth().height(48.dp), verticalAlignment = Alignment.CenterVertically) {
            TextButton(onClick = onHome) {
                Icon(painterResource(R.drawable.ic_back), null, Modifier.size(18.dp))
                Spacer(Modifier.width(8.dp))
                Text("App home")
            }
            Spacer(Modifier.weight(1f))
            IconButton(onClick = { openInBrowser(context, DASHBOARD_URL) }) {
                Icon(
                    painterResource(R.drawable.ic_open), "Open in the browser", Modifier.size(18.dp),
                    tint = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
        HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
        key(dark) { AndroidView(factory = { dashboard.view(dark) }, modifier = Modifier.fillMaxWidth().weight(1f)) }
    }
}
