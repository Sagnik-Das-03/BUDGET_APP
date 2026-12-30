package com.sd.budgetdashboard

import org.junit.Assert.assertEquals
import org.junit.Test
import java.util.Calendar
import java.util.TimeZone

class BillReminderTest {
    private fun bill(name: String, due: String, late: Boolean = false, amount: Double = 15000.0) =
        FileBill("Asha-SBI", name, amount, due, late, "₹", "en-IN")
    private fun mention(written: String, vararg items: FileBill) = billsToMention(written, items.toList(), "2026-12-03", "2026-12-02", "2026-12-04")

    @Test
    fun todayAndTomorrowOnly() = assertEquals(
        listOf("Rent", "Phone"),
        mention("2026-12-03", bill("Rent", "2026-12-03"), bill("Phone", "2026-12-04"), bill("Gym", "2026-12-08")).map { it.name },
    )

    @Test
    fun lateOnesOnlyWhileTheFileIsFresh() {
        assertEquals(listOf("Streaming"), mention("2026-12-02", bill("Streaming", "2026-12-01", late = true)).map { it.name })
        assertEquals(emptyList<String>(), mention("2026-11-28", bill("Streaming", "2026-12-01", late = true)).map { it.name })
    }

    @Test
    fun whatALineSays() = assertEquals(
        listOf("Rent, ₹15,000, due today", "Phone, ₹15,000, due tomorrow", "Streaming, ₹649, not seen yet"),
        mention("2026-12-03", bill("Rent", "2026-12-03"), bill("Phone", "2026-12-04"), bill("Streaming", "2026-12-01", true, 649.0))
            .map { describe(it, "2026-12-03") },
    )

    @Test
    fun anOldFileSaysSo() {
        assertEquals(null, staleNote("2026-12-02", "2026-12-02"))
        assertEquals("From the refresh on 2026-11-28: open the app to check", staleNote("2026-11-28", "2026-12-02"))
    }

    @Test
    fun indianGrouping() = assertEquals("₹1,50,000", mention("2026-12-03", bill("Car", "2026-12-03", amount = 150000.0))[0].amount)

    @Test
    fun groupsOfThree() {
        assertEquals("150,000", grouped(150000, "en-US"))
        assertEquals("1,23,45,678", grouped(12345678, "en-IN"))
        assertEquals("649", grouped(649, "en-IN"))
    }

    private fun at(hour: Int, day: Int = 18) = Calendar.getInstance(TimeZone.getTimeZone("Asia/Kolkata")).apply { clear(); set(2026, 11, day, hour, 0) }

    @Test
    fun nineInTheMorning() {
        assertEquals(at(9).timeInMillis, nextMorning(at(7)))
        assertEquals(at(9, 19).timeInMillis, nextMorning(at(9)))
    }

    @Test
    fun daysAsText() {
        assertEquals("2026-12-18", isoDay(at(9)))
        assertEquals("2027-01-01", isoDay(at(9, 31), 1))
    }
}
