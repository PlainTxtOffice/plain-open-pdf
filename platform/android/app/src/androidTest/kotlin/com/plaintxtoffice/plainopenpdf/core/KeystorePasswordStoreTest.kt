package com.plaintxtoffice.plainopenpdf.core

import androidx.test.platform.app.InstrumentationRegistry
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Checks on a device that passwords are kept through the Android Keystore and deleted. */
class KeystorePasswordStoreTest {
    private val store =
        KeystorePasswordStore(InstrumentationRegistry.getInstrumentation().targetContext)

    @After
    fun tearDown() = runBlocking {
        store.forgetAll()
        store.setRemembering(false)
    }

    @Test
    fun rememberingIsOffUntilTurnedOn() = runBlocking {
        assertFalse(store.remembering.first())

        store.setRemembering(true)

        assertTrue(store.remembering.first())
    }

    @Test
    fun savesReadsAndForgetsPasswordsByAddress() = runBlocking {
        store.save("content://a", "first pässword")
        store.save("content://b", "second")

        assertEquals("first pässword", store.password("content://a"))
        assertEquals("second", store.password("content://b"))
        assertNull(store.password("content://c"))

        store.forget("content://a")
        assertNull(store.password("content://a"))
        assertEquals("second", store.password("content://b"))

        store.forgetAll()
        assertNull(store.password("content://b"))
    }
}
