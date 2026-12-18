package com.sd.budgetdashboard

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class DashboardTest {
    @Test
    fun onlyThisPhonesServerStaysInside() {
        assertTrue(isDashboard("http://127.0.0.1:8000") && isDashboard("http://127.0.0.1:8000/queue"))
        for (other in listOf("http://127.0.0.1:80001/", "http://127.0.0.1:8000.evil.com/", "http://127.0.0.1:8000@evil.com/", "https://example.com/", "file:///x", "intent://x"))
            assertFalse(other, isDashboard(other))
    }
}
