package com.plaintxtoffice.plainopenpdf.di

import com.plaintxtoffice.plainopenpdf.core.CoreDispatcher
import com.plaintxtoffice.plainopenpdf.core.EngineInfo
import com.plaintxtoffice.plainopenpdf.core.KeystorePasswordStore
import com.plaintxtoffice.plainopenpdf.core.NativeEngineInfo
import com.plaintxtoffice.plainopenpdf.core.NativePdfEngine
import com.plaintxtoffice.plainopenpdf.core.PasswordStore
import com.plaintxtoffice.plainopenpdf.core.PdfEngine
import dagger.Binds
import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.components.SingletonComponent
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.Dispatchers

/** Provides the tablet core to the rest of the app. */
@Module
@InstallIn(SingletonComponent::class)
abstract class CoreModule {
    @Binds
    abstract fun engineInfo(native: NativeEngineInfo): EngineInfo

    @Binds
    abstract fun pdfEngine(native: NativePdfEngine): PdfEngine

    @Binds
    abstract fun passwordStore(keystore: KeystorePasswordStore): PasswordStore

    companion object {
        @Provides
        @CoreDispatcher
        fun coreDispatcher(): CoroutineDispatcher = Dispatchers.Default
    }
}
