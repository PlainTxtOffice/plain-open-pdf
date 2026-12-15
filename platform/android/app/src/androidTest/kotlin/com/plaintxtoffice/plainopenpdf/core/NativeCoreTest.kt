package com.plaintxtoffice.plainopenpdf.core

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** Checks on a device that the Rust tablet core loads and both engines work. */
class NativeCoreTest {
    @Test
    fun tabletCoreLoadsAndPassesItsCheck() {
        val status = runBlocking { NativeEngineInfo(Dispatchers.Default).status() }

        assertEquals(EngineStatus(version = "0.1.0", ready = true), status)
    }

    @Test
    fun tabletCoreHandsOutItsLicenceNotices() {
        val notices = runBlocking { NativeEngineInfo(Dispatchers.Default).notices() }.orEmpty()

        assertTrue(notices.startsWith("PlainOpenPDF Licence Notices"))
        assertTrue(notices.contains("DejaVu Sans"))
    }
}
