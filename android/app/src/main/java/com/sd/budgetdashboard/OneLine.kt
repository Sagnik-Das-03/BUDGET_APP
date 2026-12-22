package com.sd.budgetdashboard

import com.sd.budgetdashboard.ui.cleanAmount
import java.util.Calendar
import java.util.TimeZone

/** What one typed line says. Null where it says nothing, so the form keeps its own choice. */
data class Line(val description: String, val amount: String?, val income: Boolean?, val day: Long?)

private val AMOUNT = Regex("""^([+-])?(?:₹|\$|rs\.?|inr)?(\d[\d,]*(?:\.\d{1,2})?)(k)?$""", RegexOption.IGNORE_CASE)
private val CURRENCY_WORD = Regex("""^(?:₹|\$|rs\.?|inr)$""", RegexOption.IGNORE_CASE)
private val SLASH_DATE = Regex("""^(\d{1,2})[/-](\d{1,2})(?:[/-](\d{2}|\d{4}))?$""")
private val WEEKDAYS = listOf("sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday")

/**
 * "chai 20", "uber 245 yesterday", "+5000 freelance", "rent 15k 1/12".
 * The last number is the amount (a leading + makes it income, k means thousand),
 * a day word or d/m is the date, and the rest is the description.
 */
internal fun readLine(text: String, today: Long): Line {
    val words = text.trim().split(Regex("""\s+""")).filter { it.isNotEmpty() }.toMutableList()
    var amount: String? = null
    var income: Boolean? = null
    words.indices.reversed().firstOrNull { AMOUNT.matches(words[it]) }?.let { i ->
        val m = AMOUNT.find(words[i])!!
        val number = m.groupValues[2].replace(",", "").toBigDecimal().let { if (m.groupValues[3].isNotEmpty()) it * 1000.toBigDecimal() else it }
        amount = number.stripTrailingZeros().toPlainString().takeIf { cleanAmount(it) != null }
        income = when (m.groupValues[1]) { "+" -> true; "-" -> false; else -> null }
        words.removeAt(i)
    }
    var day: Long? = null
    words.indices.firstOrNull { dayOfWord(words[it], today) != null }?.let { i ->
        day = dayOfWord(words[i], today)
        words.removeAt(i)
    }
    words.removeAll { CURRENCY_WORD.matches(it) }
    val description = words.joinToString(" ").replaceFirstChar { it.uppercaseChar() }.take(255)
    return Line(description, amount, income, day)
}

private fun dayOfWord(word: String, today: Long): Long? {
    val w = word.lowercase().trimEnd('.', ',')
    val cal = Calendar.getInstance(TimeZone.getTimeZone("UTC")).apply { timeInMillis = today }
    when (w) {
        "today" -> return today
        "yesterday", "yday", "yest" -> return cal.apply { add(Calendar.DAY_OF_MONTH, -1) }.timeInMillis
    }
    // A weekday is the last one on or before today.
    WEEKDAYS.indexOfFirst { w.length >= 3 && it.startsWith(w) }.takeIf { it >= 0 }?.let { wanted ->
        val back = (cal.get(Calendar.DAY_OF_WEEK) - 1 - wanted + 7) % 7
        return cal.apply { add(Calendar.DAY_OF_MONTH, -back) }.timeInMillis
    }
    // d/m, d/m/yy or d/m/yyyy; without a year, the last such day on or before today.
    val m = SLASH_DATE.find(w) ?: return null
    val (d, mo, y) = m.destructured
    val year = when (y.length) { 0 -> cal.get(Calendar.YEAR); 2 -> 2000 + y.toInt(); else -> y.toInt() }
    val out = Calendar.getInstance(TimeZone.getTimeZone("UTC")).apply { isLenient = false; clear(); set(year, mo.toInt() - 1, d.toInt()) }
    val millis = runCatching { out.timeInMillis }.getOrNull() ?: return null
    return if (y.isEmpty() && millis > today) out.apply { add(Calendar.YEAR, -1) }.timeInMillis else millis
}
