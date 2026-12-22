package com.sd.budgetdashboard

import org.junit.Assert.assertEquals
import org.junit.Test
import java.util.Calendar
import java.util.TimeZone

class OneLineTest {
    // Tuesday 22 December 2026, the way the form counts days.
    private val today = day(2026, 12, 22)

    private fun day(y: Int, m: Int, d: Int) =
        Calendar.getInstance(TimeZone.getTimeZone("UTC")).apply { clear(); set(y, m - 1, d) }.timeInMillis

    private fun read(text: String) = readLine(text, today)

    @Test
    fun amountAndDescription() {
        assertEquals(Line("Chai", "20", null, null), read("chai 20"))
        assertEquals(Line("Chai", "20", null, null), read("  20   chai "))
        assertEquals(Line("2 coffees", "180", null, null), read("2 coffees 180"))  // the last number is the amount
        assertEquals(Line("Groceries", "1200.5", null, null), read("groceries ₹1,200.50"))
        assertEquals(Line("Groceries", "450", null, null), read("groceries rs 450"))
        assertEquals(Line("Rent", "15000", null, null), read("rent 15k"))
        assertEquals(Line("Rent", "1500", null, null), read("rent 1.5K"))
        assertEquals(Line("Just words", null, null, null), read("just words"))
        assertEquals(Line("", null, null, null), read(""))
    }

    @Test
    fun incomeOrExpense() {
        assertEquals(Line("Freelance", "5000", true, null), read("+5000 freelance"))
        assertEquals(Line("Refund", "300", false, null), read("refund -300"))
    }

    @Test
    fun days() {
        assertEquals(today - 86_400_000L, read("uber 245 yesterday").day)
        assertEquals(today - 86_400_000L, read("uber 245 yday").day)
        assertEquals(today, read("today chai 20").day)
        assertEquals("Uber", read("uber 245 yesterday").description)
        assertEquals(day(2026, 12, 18), read("dinner 900 fri").day)  // the last Friday
        assertEquals(day(2026, 12, 22), read("dinner 900 tuesday").day)  // today is a Tuesday
        assertEquals(day(2026, 12, 21), read("dinner 900 Mon").day)
        assertEquals(day(2026, 12, 1), read("rent 15k 1/12").day)
        assertEquals(day(2025, 12, 25), read("cake 600 25/12").day)  // not in the future
        assertEquals(day(2026, 3, 5), read("cake 600 5-3-26").day)
        assertEquals(null, read("cake 600 31/2").day)  // no such day: left in the description
        assertEquals("Cake 31/2", read("cake 600 31/2").description)
        assertEquals("Monitor", read("monitor 9000").description)  // not a weekday
    }
}
