package com.plaintxtoffice.plainopenpdf.core

import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.channels.BufferOverflow
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.asSharedFlow

/**
 * PDFs another app asked this one to open, such as a file tapped in a file manager. The
 * activity adds them and the reader takes them; one waits here until the reader is ready.
 */
@Singleton
class OpenRequests @Inject constructor() {
    private val requests = MutableSharedFlow<String>(
        replay = 1,
        onBufferOverflow = BufferOverflow.DROP_OLDEST,
    )

    /** The addresses asked for, each a content or file URI as text. */
    val addresses: SharedFlow<String> = requests.asSharedFlow()

    /** Asks the reader to open the PDF at [address]. */
    fun add(address: String) {
        requests.tryEmit(address)
    }

    /** The reader took the request, so it is not handed out again. */
    @OptIn(kotlinx.coroutines.ExperimentalCoroutinesApi::class)
    fun taken() = requests.resetReplayCache()
}
