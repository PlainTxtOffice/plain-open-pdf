package com.plaintxtoffice.plainopenpdf.core

import javax.inject.Inject
import javax.inject.Qualifier
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.withContext

/** The dispatcher that calls into the tablet core run on, off the main thread. */
@Qualifier
@Retention(AnnotationRetention.BINARY)
annotation class CoreDispatcher

/** What the tablet core reports about itself. A null [version] means it did not load. */
data class EngineStatus(val version: String?, val ready: Boolean)

/** Reports whether the PDF and OCR engines work in this build. */
interface EngineInfo {
    /** Loads the tablet core if needed and asks it to check itself. */
    suspend fun status(): EngineStatus

    /** The licence notices of what is built into the core, or null when it did not load. */
    suspend fun notices(): String?
}

/** [EngineInfo] backed by the Rust tablet core. */
class NativeEngineInfo @Inject constructor(
    @param:CoreDispatcher private val dispatcher: CoroutineDispatcher,
) : EngineInfo {
    override suspend fun status(): EngineStatus = withContext(dispatcher) {
        try {
            EngineStatus(version = NativeCore.version(), ready = NativeCore.selfCheck())
        } catch (_: UnsatisfiedLinkError) {
            // The library is missing from this build; the screen says so.
            EngineStatus(version = null, ready = false)
        }
    }

    override suspend fun notices(): String? = withContext(dispatcher) {
        try {
            NativeCore.notices()
        } catch (_: UnsatisfiedLinkError) {
            null
        }
    }
}
