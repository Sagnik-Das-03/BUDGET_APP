package com.sd.budgetdashboard

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class UpdaterTest {
    @Test
    fun readsTheVersionCodeFromTheAssetName() {
        assertEquals(245, Updater.codeOf("budget-tracker-v1.19-245.apk"))
        assertEquals(250, Updater.codeOf("budget-tracker-v1.19+2-250.apk"))
    }

    @Test
    fun ignoresAnythingElseOnTheRelease() {
        assertNull(Updater.codeOf("budget-tracker-v1.19-245.apk.sha256"))
        assertNull(Updater.codeOf("app-release.apk"))
        assertNull(Updater.codeOf("budget-tracker-v1.19.apk"))
        assertNull(Updater.codeOf("other-v1.19-245.apk"))
    }
}
