package com.sd.budgetdashboard

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The samples are written from the phone's real Python by
 *  backend/tests/test_phone_json.py, which also fails when they go stale. */
class PhoneJsonTest {
    private fun sample(name: String): String =
        requireNotNull(javaClass.classLoader?.getResource("phone_json/$name.json")) { "no sample $name.json" }.readText()

    @Test
    fun readsTheStatus() {
        val status = PhoneJson.status(sample("status"))
        assertTrue(status.hasKey)
        assertEquals("", status.error)
        assertTrue(status.lastRefreshMs > 1_000_000_000_000)  // seconds became milliseconds
        assertEquals(listOf("Asha-HDFC", "Asha-SBI", "Ravi"), status.profiles.map { it.name })
        assertEquals(Profile("Asha-HDFC", "Asha", 59), status.profiles[0])
    }

    @Test
    fun readsTheConnections() {
        val (row) = PhoneJson.connections(sample("traffic"))
        assertEquals("192.168.1.20", row.ip)
        assertEquals("Chrome on Android", row.device)
        assertEquals("Asha-HDFC", row.profile)
        assertTrue(row.active)
        assertFalse(row.blocked || row.loopback)
        assertEquals(1, row.requests)
        assertTrue(row.lastSeenMs > 1_000_000_000_000)
    }

    @Test
    fun readsTheQuickAddProfiles() {
        val profiles = PhoneJson.quickProfiles(sample("quick_profiles"))
        assertEquals(listOf("Asha-HDFC", "Asha-SBI"), profiles.map { it.name })
        assertEquals("$", profiles[0].currency)
        assertEquals("₹", profiles[1].currency)
        assertTrue("Food" in profiles[0].categories)
        assertNull(profiles[0].incomeCategory)  // the made-up data marks no category as income
    }

    @Test
    fun readsTheDesktopLink() {
        val link = PhoneJson.desktopLink(sample("desktop_link"))
        assertEquals(DesktopLink(desktop = "", nearby = false, secondsLeft = 0, code = "", codeFrom = "", confirmed = false, lastContact = 0), link)
    }
}
