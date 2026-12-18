package com.sd.budgetdashboard

import com.sd.budgetdashboard.ui.cleanAmount
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class QuickAddTest {
    @Test
    fun amounts() {
        assertEquals("1200.50", cleanAmount("₹1,200.50"))
        for (ok in listOf("", "1", "1.", ".5")) assertEquals(ok, cleanAmount(ok))
        for (bad in listOf("1.234", "1.2.3", "-5", "1e9", "abc", "1".repeat(12))) assertNull(cleanAmount(bad))
    }
}
