package com.sd.budgetdashboard.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TextField
import androidx.compose.material3.TextFieldDefaults
import androidx.compose.material3.rememberDatePickerState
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
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.sd.budgetdashboard.PyHost
import com.sd.budgetdashboard.QuickAdd
import com.sd.budgetdashboard.QuickProfile
import com.sd.budgetdashboard.R
import com.sd.budgetdashboard.dayLabel
import com.sd.budgetdashboard.dayOf
import com.sd.budgetdashboard.formatDay
import com.sd.budgetdashboard.readLine
import com.sd.budgetdashboard.userMessage
import java.util.Calendar
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

@Composable
fun QuickAddSheet(onClose: () -> Unit, onOpenApp: () -> Unit, onSaved: () -> Unit, startIncome: Boolean = false) {
    val context = LocalContext.current
    val accounts = remember { QuickAdd.accounts(context) }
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
                if (accounts.isEmpty()) NotSetUp(onOpenApp) else Form(accounts, onSaved, startIncome)
            }
        }
    }
}

@Composable
private fun NotSetUp(onOpenApp: () -> Unit) {
    Title("Quick add is off")
    Text("Switch on an account for it in the app, under Quick add.", color = MaterialTheme.colorScheme.onSurfaceVariant)
    Button(onClick = onOpenApp, modifier = Modifier.fillMaxWidth().height(50.dp)) { Text("Open the app") }
}

@Composable
private fun Title(text: String) =
    Text(text, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold)

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun Form(accounts: List<String>, onSaved: () -> Unit, startIncome: Boolean) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val focus = remember { FocusRequester() }
    var account by rememberSaveable { mutableStateOf(QuickAdd.account(context) ?: accounts.first()) }
    // Null while Python starts, which takes a moment. Typing works meanwhile.
    var profiles by remember { mutableStateOf<List<QuickProfile>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var saving by remember { mutableStateOf(false) }
    var amount by rememberSaveable { mutableStateOf("") }
    var description by rememberSaveable { mutableStateOf("") }
    var income by rememberSaveable { mutableStateOf(startIncome) }
    // Money moved to another of the account's profiles: the desktop makes both sides.
    var transfer by rememberSaveable { mutableStateOf(false) }
    var chosenTo by rememberSaveable { mutableStateOf<String?>(null) }
    // "chai 20 yesterday": fills the fields below, which can still be changed.
    var line by rememberSaveable { mutableStateOf("") }
    var dayFromLine by rememberSaveable { mutableStateOf(false) }
    var chosenProfile by rememberSaveable { mutableStateOf<String?>(null) }
    var chosenCategory by rememberSaveable { mutableStateOf<String?>(null) }
    val today = remember { dayOf(Calendar.getInstance()) }
    var day by rememberSaveable { mutableStateOf(today) }
    var choosingDay by remember { mutableStateOf(false) }
    val keyboard = LocalFocusManager.current
    var usual by remember { mutableStateOf("") }

    LaunchedEffect(Unit) { focus.requestFocus() }
    LaunchedEffect(account) {
        profiles = null
        error = null
        try {
            profiles = withContext(Dispatchers.IO) {
                PyHost.start(context)
                PyHost.quickProfiles(account)
            }
        } catch (e: Exception) {
            error = e.userMessage()
        }
    }

    val profile = profiles?.let { all -> all.find { it.name == (chosenProfile ?: QuickAdd.lastProfile(context, account)) } ?: all.firstOrNull() }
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
    val others = profiles.orEmpty().map { it.name }.filter { it != profile?.name }
    val toProfile = (chosenTo?.takeIf { it in others } ?: others.firstOrNull()).takeIf { transfer }
    val ready = profile != null && (if (transfer) toProfile != null else category != null) &&
        description.isNotBlank() && (amount.toDoubleOrNull() ?: 0.0) > 0

    fun save() {
        if (!ready || saving) return
        saving = true
        error = null
        scope.launch {
            try {
                withContext(Dispatchers.IO) {
                    PyHost.quickAdd(
                        account, profile!!.name, formatDay(day, "yyyy-MM-dd"), amount.toDouble(), description.trim(),
                        income && !transfer, category ?: "", toProfile,
                    )
                }
                QuickAdd.rememberProfile(context, account, profile!!.name)
                onSaved()
            } catch (e: Exception) {
                error = e.userMessage()
                saving = false
            }
        }
    }

    if (choosingDay) {
        val picker = rememberDatePickerState(initialSelectedDateMillis = day)
        DatePickerDialog(
            onDismissRequest = { choosingDay = false },
            confirmButton = {
                TextButton(onClick = {
                    picker.selectedDateMillis?.let { day = it }
                    choosingDay = false
                }) { Text("OK") }
            },
            dismissButton = { TextButton(onClick = { choosingDay = false }) { Text("Cancel") } },
        ) { DatePicker(picker) }
    }

    Row(verticalAlignment = Alignment.CenterVertically) {
        Logo(40.dp)
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Title("Quick add")
            Text(
                account, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                maxLines = 1, overflow = TextOverflow.Ellipsis,
            )
        }
        FilledTonalButton(
            onClick = { keyboard.clearFocus(); choosingDay = true }, shape = RoundedCornerShape(12.dp),
            contentPadding = PaddingValues(horizontal = 12.dp),
        ) {
            Icon(painterResource(R.drawable.ic_calendar), "Date", Modifier.size(16.dp))
            Spacer(Modifier.width(8.dp))
            Text(dayLabel(day, today))
        }
    }
    TextField(
        value = line,
        onValueChange = { typed ->
            line = typed.take(300)
            val read = readLine(line, today)
            description = read.description
            amount = read.amount ?: ""
            read.income?.let { income = it; if (it) transfer = false }
            if (read.day != null) {
                day = read.day
                dayFromLine = true
            } else if (dayFromLine) {
                day = today
                dayFromLine = false
            }
        },
        placeholder = { Text("chai 20 · uber 245 yesterday") }, singleLine = true,
        keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.None, imeAction = ImeAction.Done),
        keyboardActions = KeyboardActions(onDone = { save() }),
        shape = FieldShape, colors = fieldColors(),
        modifier = Modifier.fillMaxWidth().focusRequester(focus).semantics { contentDescription = "One line" },
    )
    SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
        listOf("Expense", "Income", "Transfer").forEachIndexed { i, label ->
            SegmentedButton(
                selected = if (transfer) i == 2 else income == (i == 1),
                onClick = { transfer = i == 2; income = i == 1 },
                shape = SegmentedButtonDefaults.itemShape(i, 3), icon = {},
            ) { Text(label) }
        }
    }
    if (accounts.size > 1) {
        // What was typed stays; the choices belong to the account left behind.
        Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            accounts.forEach { option ->
                FilterChip(selected = option == account, label = { Text(option) }, onClick = {
                    if (option != account && !saving) {
                        account = option
                        chosenProfile = null
                        chosenCategory = null
                        chosenTo = null
                        profiles = null
                        QuickAdd.choose(context, option)
                    }
                })
            }
        }
    }
    TextField(
        value = amount, onValueChange = { amount = cleanAmount(it) ?: amount },
        placeholder = { Text("0", style = MaterialTheme.typography.headlineMedium) },
        prefix = { Text(profile?.currency?.let { "$it " } ?: "", style = MaterialTheme.typography.headlineMedium) }, singleLine = true,
        textStyle = MaterialTheme.typography.headlineMedium.copy(fontWeight = FontWeight.SemiBold),
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal, imeAction = ImeAction.Next),
        shape = FieldShape, colors = fieldColors(),
        modifier = Modifier.fillMaxWidth().semantics { contentDescription = "Amount" },
    )
    TextField(
        value = description, onValueChange = { description = it.take(255) },
        placeholder = { Text("What was it for?") }, singleLine = true,
        keyboardOptions = KeyboardOptions(capitalization = KeyboardCapitalization.Sentences, imeAction = ImeAction.Done),
        keyboardActions = KeyboardActions(onDone = { save() }),
        shape = FieldShape, colors = fieldColors(),
        modifier = Modifier.fillMaxWidth().semantics { contentDescription = "Description" },
    )
    when {
        profiles?.isEmpty() == true -> Text(
            "Account $account has no profiles on this phone. Open the app and refresh its data, or choose another account there.",
            color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall,
        )
        else -> Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Choice(if (transfer) "From" else "Profile", profile?.name ?: "Loading…", profiles.orEmpty().map { it.name }, Modifier.weight(1f)) { chosenProfile = it }
            if (transfer) {
                Choice("To", toProfile ?: "No other profile", others, Modifier.weight(1f)) { chosenTo = it }
            } else {
                Choice("Category", category ?: "Choose", known, Modifier.weight(1f)) { chosenCategory = it }
            }
        }
    }
    error?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
    Button(enabled = ready && !saving, onClick = { save() }, shape = FieldShape, modifier = Modifier.fillMaxWidth().height(52.dp)) { Text("Add to queue") }
    Text(
        "It counts once you send it and accept it on the desktop.",
        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
    )
}

/** What may stay in the amount field, or null to refuse the keystroke. "1,200.50" can be pasted. */
internal fun cleanAmount(typed: String): String? =
    typed.filterNot { it == ',' || it == ' ' || it.category == CharCategory.CURRENCY_SYMBOL }.takeIf { Regex("""\d{0,11}(\.\d{0,2})?""").matches(it) }

private val FieldShape = RoundedCornerShape(14.dp)

@Composable
private fun fieldColors() = TextFieldDefaults.colors(
    focusedContainerColor = MaterialTheme.colorScheme.surfaceVariant, unfocusedContainerColor = MaterialTheme.colorScheme.surfaceVariant,
    focusedIndicatorColor = Color.Transparent, unfocusedIndicatorColor = Color.Transparent,
)

@Composable
private fun Choice(what: String, shown: String, options: List<String>, modifier: Modifier, onChoose: (String) -> Unit) {
    var open by remember { mutableStateOf(false) }
    Box(modifier) {
        Surface(
            onClick = { open = true }, enabled = options.isNotEmpty(), shape = FieldShape,
            color = MaterialTheme.colorScheme.surfaceVariant, modifier = Modifier.fillMaxWidth(),
        ) {
            Row(Modifier.padding(horizontal = 14.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(what, style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(
                        shown, maxLines = 1, overflow = TextOverflow.Ellipsis,
                        style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurface,
                    )
                }
                Icon(painterResource(R.drawable.ic_down), null, Modifier.size(16.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
        DropdownMenu(
            open, onDismissRequest = { open = false }, modifier = Modifier.heightIn(max = 320.dp),
            shape = FieldShape, containerColor = MaterialTheme.colorScheme.surfaceContainerHigh,
        ) {
            options.forEach { option ->
                DropdownMenuItem(text = { Text(option) }, onClick = { open = false; onChoose(option) })
            }
        }
    }
}
