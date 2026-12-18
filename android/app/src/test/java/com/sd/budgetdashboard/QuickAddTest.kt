package com.sd.budgetdashboard

import com.sd.budgetdashboard.ui.cleanAmount
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.util.Calendar
import java.util.TimeZone

class QuickAddTest {
    @Test
    fun days() {
        // Half past midnight in India is still yesterday in UTC.
        val now = Calendar.getInstance(TimeZone.getTimeZone("Asia/Kolkata")).apply { clear(); set(2026, 0, 1, 0, 30) }
        val today = dayOf(now)
        assertEquals("2026-01-01", formatDay(today, "yyyy-MM-dd"))
        val day = 24 * 60 * 60 * 1000L
        assertEquals("Today", dayLabel(today, today))
        assertEquals("Yesterday", dayLabel(today - day, today))
        assertEquals("30 Dec 2025", dayLabel(today - 2 * day, today))
        assertEquals("3 Jan", dayLabel(today + 2 * day, today))
    }

    @Test
    fun amounts() {
        assertEquals("1200.50", cleanAmount("₹1,200.50"))
        assertEquals("1200.50", cleanAmount("$1,200.50"))
        for (ok in listOf("", "1", "1.", ".5")) assertEquals(ok, cleanAmount(ok))
        for (bad in listOf("1.234", "1.2.3", "-5", "1e9", "abc", "1".repeat(12))) assertNull(cleanAmount(bad))
    }
}
