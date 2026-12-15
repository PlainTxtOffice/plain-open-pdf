package com.plaintxtoffice.plainopenpdf.core

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import dagger.hilt.android.qualifiers.ApplicationContext
import java.security.GeneralSecurityException
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map

/**
 * The passwords of protected PDFs the user asked the app to remember. Nothing is kept unless
 * the user turns remembering on.
 */
interface PasswordStore {
    /** Whether the user turned remembering on. Off until they do. */
    val remembering: Flow<Boolean>

    /** Turns remembering on or off. Turning it off keeps what is saved but stops using it. */
    suspend fun setRemembering(on: Boolean)

    /** The password saved for the file at [address], if any. */
    suspend fun password(address: String): String?

    /** Saves the password that opened the file at [address]. */
    suspend fun save(address: String, password: String)

    /** Deletes the password saved for the file at [address]. */
    suspend fun forget(address: String)

    /** Deletes every saved password. */
    suspend fun forgetAll()
}

private val Context.passwordData: DataStore<Preferences> by preferencesDataStore("pdf-passwords")

/**
 * [PasswordStore] that keeps each password encrypted with a key in the Android Keystore,
 * which never leaves the device, so the saved file alone gives no password away. Passwords
 * are kept by the file's address; the same file reached another way asks again.
 */
@Singleton
class KeystorePasswordStore @Inject constructor(
    @param:ApplicationContext private val context: Context,
) : PasswordStore {
    override val remembering: Flow<Boolean> =
        context.passwordData.data.map { it[REMEMBERING] ?: false }

    override suspend fun setRemembering(on: Boolean) {
        context.passwordData.edit { it[REMEMBERING] = on }
    }

    override suspend fun password(address: String): String? {
        val saved = context.passwordData.data.first()[entry(address)] ?: return null
        return try {
            val bytes = Base64.decode(saved, Base64.NO_WRAP)
            val cipher = Cipher.getInstance(TRANSFORMATION)
            val nonce = GCMParameterSpec(TAG_BITS, bytes, 0, NONCE_BYTES)
            cipher.init(Cipher.DECRYPT_MODE, key(), nonce)
            String(cipher.doFinal(bytes, NONCE_BYTES, bytes.size - NONCE_BYTES), Charsets.UTF_8)
        } catch (_: GeneralSecurityException) {
            // The key is gone, such as after the app's data was restored to another tablet.
            forget(address)
            null
        } catch (_: IllegalArgumentException) {
            forget(address)
            null
        }
    }

    override suspend fun save(address: String, password: String) {
        val saved = try {
            val cipher = Cipher.getInstance(TRANSFORMATION)
            cipher.init(Cipher.ENCRYPT_MODE, key())
            val sealed = cipher.iv + cipher.doFinal(password.toByteArray(Charsets.UTF_8))
            Base64.encodeToString(sealed, Base64.NO_WRAP)
        } catch (_: GeneralSecurityException) {
            // Without the Keystore nothing is saved; the app asks again next time.
            return
        }
        context.passwordData.edit { it[entry(address)] = saved }
    }

    override suspend fun forget(address: String) {
        context.passwordData.edit { it.remove(entry(address)) }
    }

    override suspend fun forgetAll() {
        context.passwordData.edit { data ->
            data.asMap().keys.filter {
                it.name.startsWith(ENTRY_PREFIX)
            }.forEach { data.remove(it) }
        }
    }

    private fun entry(address: String) = stringPreferencesKey(ENTRY_PREFIX + address)

    private fun key(): SecretKey {
        val keystore = KeyStore.getInstance(KEYSTORE).apply { load(null) }
        (keystore.getKey(KEY_ALIAS, null) as? SecretKey)?.let { return it }
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, KEYSTORE)
        generator.init(
            KeyGenParameterSpec.Builder(
                KEY_ALIAS,
                KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
            )
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .build(),
        )
        return generator.generateKey()
    }

    private companion object {
        val REMEMBERING = booleanPreferencesKey("remember_passwords")
        const val ENTRY_PREFIX = "password:"
        const val KEYSTORE = "AndroidKeyStore"
        const val KEY_ALIAS = "pdf-passwords"
        const val TRANSFORMATION = "AES/GCM/NoPadding"
        const val NONCE_BYTES = 12
        const val TAG_BITS = 128
    }
}
