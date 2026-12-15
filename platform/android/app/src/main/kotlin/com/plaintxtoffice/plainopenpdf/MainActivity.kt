package com.plaintxtoffice.plainopenpdf

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.ui.Modifier
import com.plaintxtoffice.plainopenpdf.core.OpenRequests
import com.plaintxtoffice.plainopenpdf.ui.theme.PlainOpenPDFTheme
import dagger.hilt.android.AndroidEntryPoint
import javax.inject.Inject

/** The app's single activity. */
@AndroidEntryPoint
class MainActivity : ComponentActivity() {
    @Inject lateinit var openRequests: OpenRequests

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        // A recreated activity gets its first intent again; the file is already open.
        if (savedInstanceState == null) openFrom(intent)
        enableEdgeToEdge()
        setContent {
            PlainOpenPDFTheme {
                Surface(
                    modifier = Modifier.fillMaxSize(),
                    color = MaterialTheme.colorScheme.background,
                ) {
                    MainNavigation()
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        openFrom(intent)
    }

    /** Opens the PDF another app sent with "Open with". */
    private fun openFrom(intent: Intent?) {
        if (intent?.action != Intent.ACTION_VIEW) return
        intent.data?.let { openRequests.add(it.toString()) }
    }
}
