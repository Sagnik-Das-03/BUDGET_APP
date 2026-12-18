package com.sd.budgetdashboard.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.sd.budgetdashboard.PyHost
import com.sd.budgetdashboard.QuickAdd
import com.sd.budgetdashboard.QuickProfile
import com.sd.budgetdashboard.userMessage
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

@Composable
fun QuickAddSheet(account: String?, onClose: () -> Unit, onOpenApp: () -> Unit, onSaved: () -> Unit) {
    val still = remember { MutableInteractionSource() }
    Box(
        Modifier.fillMaxSize().background(Color.Black.copy(alpha = 0.5f))
            .clickable(still, indication = null, onClick = onClose).safeDrawingPadding(),
        contentAlignment = Alignment.BottomCenter,
    ) {
        Surface(
            // Its own click handler, so a tap next to a field doesn't close it.
            Modifier.padding(12.dp).widthIn(max = 480.dp).fillMaxWidth().clickable(still, indication = null) {},
            shape = RoundedCornerShape(24.dp), color = MaterialTheme.colorScheme.background,
        ) {
            Column(
                Modifier.verticalScroll(rememberScrollState()).padding(18.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                if (account == null) NotSetUp(onOpenApp) else Form(account, onSaved)
            }
        }
    }
}

@Composable
private fun NotSetUp(onOpenApp: () -> Unit) {
    Title("Quick add is off")
    Text("Choose an account for it in the app, under Quick add.", color = MaterialTheme.colorScheme.onSurfaceVariant)
    Button(onClick = onOpenApp, modifier = Modifier.fillMaxWidth().height(50.dp)) { Text("Open the app") }
}

@Composable
private fun Title(text: String) =
    Text(text, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)

@Composable
private fun Form(account: String, onSaved: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val focus = remember { FocusRequester() }
    // Null while Python starts, which takes a moment. Typing works meanwhile.
    var profiles by remember { mutableStateOf<List<QuickProfile>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var saving by remember { mutableStateOf(false) }
    var amount by rememberSaveable { mutableStateOf("") }
    var description by rememberSaveable { mutableStateOf("") }
    var income by rememberSaveable { mutableStateOf(false) }
    var chosenProfile by rememberSaveable { mutableStateOf(QuickAdd.lastProfile(context)) }
    var chosenCategory by rememberSaveable { mutableStateOf<String?>(null) }
    var usual by remember { mutableStateOf("") }

    LaunchedEffect(Unit) {
        focus.requestFocus()
        try {
            profiles = withContext(Dispatchers.IO) {
                PyHost.start(context)
                PyHost.quickProfiles(account)
            }
        } catch (e: Exception) {
            error = e.userMessage()
        }
    }

    val profile = profiles?.let { all -> all.find { it.name == chosenProfile } ?: all.firstOrNull() }
    LaunchedEffect(profile, description, income) {
        usual = ""
        if (profile == null || description.trim().length < 3) return@LaunchedEffect
        delay(300)
        usual = withContext(Dispatchers.IO) {
            runCatching { PyHost.usualCategory(account, profile.name, description.trim(), income) }.getOrDefault("")
        }
    }
    val known = profile?.categories.orEmpty()
    val category = chosenCategory?.takeIf { it in known } ?: usual.takeIf { it in known }
        ?: profile?.incomeCategory.takeIf { income }
    val ready = profile != null && category != null && description.isNotBlank() && (amount.toDoubleOrNull() ?: 0.0) > 0

    fun save() {
        if (!ready || saving) return
        saving = true
        error = null
        scope.launch {
            try {
                withContext(Dispatchers.IO) {
                    PyHost.quickAdd(account, profile!!.name, amount.toDouble(), description.trim(), income, category!!)
                }
                QuickAdd.rememberProfile(context, profile!!.name)
                onSaved()
            } catch (e: Exception) {
                error = e.userMessage()
                saving = false
            }
        }
    }

    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Box(Modifier.weight(1f)) { Title("Quick add") }
        SingleChoiceSegmentedButtonRow {
            listOf("Expense", "Income").forEachIndexed { i, label ->
                SegmentedButton(
                    selected = income == (i == 1), onClick = { income = i == 1 },
                    shape = SegmentedButtonDefaults.itemShape(i, 2), icon = {},
                ) { Text(label) }
            }
        }
    }
    OutlinedTextField(
        value = amount, onValueChange = { amount = cleanAmount(it) ?: amount },
        label = { Text("Amount") }, prefix = { Text("₹") }, singleLine = true,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal, imeAction = ImeAction.Next),
        modifier = Modifier.fillMaxWidth().focusRequester(focus),
    )
    OutlinedTextField(
        value = description, onValueChange = { description = it.take(255) },
        label = { Text("Description") }, singleLine = true,
        keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences, imeAction = ImeAction.Done),
        keyboardActions = KeyboardActions(onDone = { save() }),
        modifier = Modifier.fillMaxWidth(),
    )
    when {
        profiles?.isEmpty() == true -> Text(
            "Account $account has no profiles on this phone. Open the app and refresh its data, or choose another account there.",
            color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall,
        )
        else -> Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Choice(profile?.name ?: "Loading…", profiles.orEmpty().map { it.name }, Modifier.weight(1f)) { chosenProfile = it }
            Choice(category ?: "Category", known, Modifier.weight(1f)) { chosenCategory = it }
        }
    }
    error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
    Button(enabled = ready && !saving, onClick = { save() }, modifier = Modifier.fillMaxWidth().height(50.dp)) { Text("Add to queue") }
    Text(
        "Dated today. It counts once you send it and accept it on the desktop.",
        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
    )
}

/** What may stay in the amount field, or null to refuse the keystroke. "1,200.50" can be pasted. */
internal fun cleanAmount(typed: String): String? =
    typed.filterNot { it == ',' || it == ' ' || it == '₹' }.takeIf { Regex("""\d{0,11}(\.\d{0,2})?""").matches(it) }

@Composable
private fun Choice(shown: String, options: List<String>, modifier: Modifier, onChoose: (String) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Box(modifier) {
        OutlinedButton(
            onClick = { open = true }, enabled = options.isNotEmpty(), shape = RoundedCornerShape(10.dp),
            colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.onSurface),
            modifier = Modifier.fillMaxWidth().height(48.dp),
        ) { Text(shown, maxLines = 1, overflow = TextOverflow.Ellipsis) }
        DropdownMenu(open, onDismissRequest = { open = false }, modifier = Modifier.heightIn(max = 320.dp)) {
            options.forEach { option ->
                DropdownMenuItem(text = { Text(option) }, onClick = { open = false; onChoose(option) })
            }
        }
    }
}
