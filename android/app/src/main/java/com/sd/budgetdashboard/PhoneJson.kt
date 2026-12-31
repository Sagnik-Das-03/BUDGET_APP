package com.sd.budgetdashboard

import org.json.JSONArray
import org.json.JSONObject

/** Reads the JSON the phone's Python writes (traffic.py, viewers.py,
 *  quick_add.py, app/phone_link/host.py). Kept apart from PyHost so the
 *  phone's unit tests can read the samples backend/tests/test_phone_json.py
 *  writes from the real Python. */
object PhoneJson {
    private fun JSONArray.objects(): List<JSONObject> = List(length()) { getJSONObject(it) }

    fun connections(json: String): List<Connection> = JSONArray(json).objects().map {
        it.run {
            Connection(
                ip = getString("ip"),
                device = getString("device"),
                profile = getString("profile"),
                loopback = getBoolean("loopback"),
                active = getBoolean("active"),
                blocked = getBoolean("blocked"),
                lastSeenMs = (getDouble("last_seen") * 1000).toLong(),
                requests = getInt("requests"),
                wrongPasswords = getInt("wrong_passwords"),
            )
        }
    }

    fun desktopLink(json: String): DesktopLink = JSONObject(json).run {
        DesktopLink(
            desktop = getString("desktop"),
            nearby = getBoolean("nearby"),
            secondsLeft = getInt("seconds_left"),
            code = getString("code"),
            codeFrom = getString("code_from"),
            confirmed = getBoolean("confirmed"),
            lastContact = optLong("last_contact", 0),
        )
    }

    fun quickProfiles(json: String): List<QuickProfile> = JSONArray(json).objects().map { row ->
        val categories = row.getJSONArray("categories").objects()
        QuickProfile(
            name = row.getString("name"),
            currency = row.getJSONObject("currency").getString("symbol").trim(),
            categories = categories.map { it.getString("name") },
            incomeCategory = categories.find { it.getBoolean("is_income") }?.getString("name"),
        )
    }

    fun status(json: String): DataStatus = JSONObject(json).run {
        DataStatus(
            lastRefreshMs = (getDouble("last_refresh") * 1000).toLong(),
            error = getString("error"),
            busy = getString("busy"),
            hasKey = getBoolean("has_key"),
            profiles = getJSONArray("profiles").objects().map { Profile(it.getString("name"), it.getString("account"), it.getInt("transactions")) },
        )
    }
}
