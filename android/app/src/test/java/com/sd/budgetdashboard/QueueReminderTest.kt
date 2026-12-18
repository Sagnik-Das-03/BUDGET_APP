package com.sd.budgetdashboard

import org.junit.Assert.assertEquals
import org.junit.Test
import java.util.Calendar
import java.util.TimeZone

class QueueReminderTest {
    private fun at(zone: String, month: Int, day: Int, hour: Int, minute: Int = 0) =
        Calendar.getInstance(TimeZone.getTimeZone(zone)).apply {
            clear()
            set(2026, month, day, hour, minute)
        }

    @Test
    fun laterToday() =
        assertEquals(at("Asia/Kolkata", 11, 18, 20).timeInMillis, nextReminder(at("Asia/Kolkata", 11, 18, 9, 30)))

    @Test
    fun tomorrowOnceItRang() {
        assertEquals(at("Asia/Kolkata", 11, 19, 20).timeInMillis, nextReminder(at("Asia/Kolkata", 11, 18, 20)))
        assertEquals(at("Asia/Kolkata", 11, 19, 20).timeInMillis, nextReminder(at("Asia/Kolkata", 11, 18, 23, 59)))
    }

    @Test
    fun stillEightAfterAClockChange() =
        assertEquals(at("Europe/Berlin", 9, 25, 20).timeInMillis, nextReminder(at("Europe/Berlin", 9, 24, 21)))
}
