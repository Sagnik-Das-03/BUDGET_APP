package com.sd.budgetdashboard

import java.net.Inet4Address
import java.net.NetworkInterface

/** This phone's address on the local network: Wi-Fi (or its own hotspot) before anything else. */
fun localIpAddress(): String? = try {
    NetworkInterface.getNetworkInterfaces().toList()
        .filter { it.isUp && !it.isLoopback }
        .flatMap { nic -> nic.inetAddresses.toList().filterIsInstance<Inet4Address>().map { nic.name to it } }
        .filter { (_, address) -> address.isSiteLocalAddress }
        .sortedBy { (name, _) -> if (listOf("wlan", "swlan", "ap").any(name::startsWith)) 0 else 1 }
        .firstOrNull()?.second?.hostAddress
} catch (_: Exception) {
    null
}
