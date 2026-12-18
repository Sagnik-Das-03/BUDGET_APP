package com.sd.budgetdashboard.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.sd.budgetdashboard.PyHost
import com.sd.budgetdashboard.R
import com.sd.budgetdashboard.ui.theme.BrandBlue
import com.sd.budgetdashboard.userMessage
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

@Composable
fun Logo(size: Dp) {
    Box(
        Modifier.size(size).background(BrandBlue, RoundedCornerShape(size * 0.28f)),
        contentAlignment = Alignment.Center,
    ) {
        Icon(painterResource(R.drawable.ic_book), null, Modifier.size(size * 0.58f), tint = Color.White)
    }
}

@Composable
private fun CenteredScreen(content: @Composable () -> Unit) {
    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
        Column(
            Modifier.fillMaxSize().safeDrawingPadding().padding(28.dp),
            verticalArrangement = Arrangement.Center,
            horizontalAlignment = Alignment.CenterHorizontally,
        ) { content() }
    }
}

@Composable
private fun Heading(title: String, text: String) {
    Logo(64.dp)
    Spacer(Modifier.height(20.dp))
    Text(title, style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.SemiBold, textAlign = TextAlign.Center)
    Spacer(Modifier.height(8.dp))
    Text(
        text, style = MaterialTheme.typography.bodyMedium, textAlign = TextAlign.Center,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
    )
    Spacer(Modifier.height(24.dp))
}

@Composable
fun LockScreen(onUnlock: () -> Unit) = CenteredScreen {
    Heading("Budget Tracker", "Locked. Unlock to manage the server.")
    Button(onClick = onUnlock, modifier = Modifier.fillMaxWidth().height(50.dp)) { Text("Unlock") }
}

@Composable
fun LoadingScreen(error: String?) = CenteredScreen {
    if (error == null) {
        Heading("Budget Tracker", "Getting ready…")
        CircularProgressIndicator()
    } else {
        Heading("Couldn't start", error)
    }
}

@Composable
fun SetPasswordScreen(onSaved: () -> Unit) = CenteredScreen {
    Heading(
        "Set a LAN password",
        "Every device on your Wi-Fi has to enter it before it can reach the dashboard. " +
            "Logging in to an account comes after that.",
    )
    PasswordForm(onSaved = onSaved)
}

/** New password twice; saves it itself. Used by the first-run screen and the Change dialog. */
@Composable
fun PasswordForm(onSaved: () -> Unit) {
    var password by remember { mutableStateOf("") }
    var confirm by remember { mutableStateOf("") }
    var error by remember { mutableStateOf<String?>(null) }
    var saving by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        PasswordField(password, "New password") { password = it; error = null }
        PasswordField(confirm, "Confirm password") { confirm = it; error = null }
        error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
        Button(
            enabled = !saving,
            modifier = Modifier.fillMaxWidth().height(50.dp),
            onClick = {
                when {
                    password.length < 4 -> error = "Use at least 4 characters"
                    password != confirm -> error = "Passwords don't match"
                    else -> scope.launch {
                        saving = true
                        try {
                            withContext(Dispatchers.IO) { PyHost.setPassword(password) }
                            onSaved()
                        } catch (e: Exception) {
                            error = e.userMessage()
                        }
                        saving = false
                    }
                }
            },
        ) { Text("Save password") }
    }
}

@Composable
private fun PasswordField(value: String, label: String, onChange: (String) -> Unit) = OutlinedTextField(
    value = value,
    onValueChange = onChange,
    label = { Text(label) },
    visualTransformation = PasswordVisualTransformation(),
    // Without this the keyboard may auto-capitalize or autocorrect, and the
    // saved password no longer matches what's typed in the browser.
    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password),
    singleLine = true,
    modifier = Modifier.fillMaxWidth(),
)
