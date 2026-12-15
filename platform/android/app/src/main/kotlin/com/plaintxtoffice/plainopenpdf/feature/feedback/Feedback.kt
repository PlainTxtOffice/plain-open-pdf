package com.plaintxtoffice.plainopenpdf.feature.feedback

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Button
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.tooling.preview.PreviewLightDark
import androidx.compose.ui.unit.dp
import com.plaintxtoffice.plainopenpdf.BuildConfig
import com.plaintxtoffice.plainopenpdf.R
import com.plaintxtoffice.plainopenpdf.ui.theme.PlainOpenPDFTheme

/** What could not be opened from the feedback screen. */
enum class FeedbackError { NoEmailApp, WebForm }

/** What the user can do on the feedback screen. */
class FeedbackActions(
    val reportBug: () -> Unit = {},
    val requestFeature: () -> Unit = {},
    val webForm: () -> Unit = {},
    val back: () -> Unit = {},
)

/**
 * Lets the user draft a bug report or feature request email or open the web form. The privacy
 * policy, the Terms of Service and the licence notices are on the About screen.
 */
@Composable
fun FeedbackRoute(onBack: () -> Unit, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    var error by rememberSaveable { mutableStateOf<FeedbackError?>(null) }
    val bugSubject = stringResource(R.string.feedback_subject_bug)
    val featureSubject = stringResource(R.string.feedback_subject_feature)
    val actions = remember(context, bugSubject, featureSubject, onBack) {
        fun attempt(opened: Boolean, otherwise: FeedbackError) {
            error = if (opened) null else otherwise
        }
        FeedbackActions(
            reportBug = {
                attempt(openFeedbackEmail(context, bugSubject), FeedbackError.NoEmailApp)
            },
            requestFeature = {
                attempt(openFeedbackEmail(context, featureSubject), FeedbackError.NoEmailApp)
            },
            webForm = { attempt(openPage(context, WEB_FORM_URL), FeedbackError.WebForm) },
            back = onBack,
        )
    }
    FeedbackScreen(
        error = error,
        appVersion = BuildConfig.VERSION_NAME,
        actions = actions,
        modifier = modifier,
    )
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun FeedbackScreen(
    error: FeedbackError?,
    appVersion: String,
    actions: FeedbackActions,
    modifier: Modifier = Modifier,
) {
    Scaffold(
        modifier = modifier,
        topBar = {
            TopAppBar(
                title = { Text(stringResource(R.string.feedback_title)) },
                navigationIcon = {
                    IconButton(onClick = actions.back) {
                        Icon(
                            Icons.AutoMirrored.Filled.ArrowBack,
                            contentDescription = stringResource(R.string.feedback_back),
                        )
                    }
                },
            )
        },
        contentWindowInsets = WindowInsets.safeDrawing,
    ) { padding ->
        Box(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .consumeWindowInsets(padding)
                .verticalScroll(rememberScrollState()),
            contentAlignment = Alignment.TopCenter,
        ) {
            Column(
                modifier = Modifier.widthIn(max = 600.dp).fillMaxWidth().padding(24.dp),
                verticalArrangement = Arrangement.spacedBy(16.dp),
            ) {
                Text(
                    stringResource(R.string.feedback_intro),
                    style = MaterialTheme.typography.bodyLarge,
                )
                Text(
                    stringResource(R.string.feedback_privacy),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Button(
                    onClick = actions.reportBug,
                    modifier = Modifier.fillMaxWidth().testTag("feedbackReportBug"),
                ) { Text(stringResource(R.string.feedback_bug)) }
                Button(
                    onClick = actions.requestFeature,
                    modifier = Modifier.fillMaxWidth().testTag("feedbackRequestFeature"),
                ) { Text(stringResource(R.string.feedback_feature)) }
                OutlinedButton(
                    onClick = actions.webForm,
                    modifier = Modifier.fillMaxWidth().testTag("feedbackWebForm"),
                ) { Text(stringResource(R.string.feedback_web_form)) }
                if (error != null) {
                    Text(
                        text = errorText(error),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.error,
                        modifier = Modifier.testTag("feedbackError"),
                    )
                }
                Text(
                    stringResource(R.string.feedback_about, appVersion),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
        }
    }
}

@Composable
private fun errorText(error: FeedbackError): String = stringResource(
    when (error) {
        FeedbackError.NoEmailApp -> R.string.feedback_no_email_app
        FeedbackError.WebForm -> R.string.feedback_web_form_not_opened
    },
)

@PreviewLightDark
@Composable
private fun FeedbackScreenPreview() {
    PlainOpenPDFTheme {
        FeedbackScreen(
            error = FeedbackError.NoEmailApp,
            appVersion = "0.1.0",
            actions = FeedbackActions(),
        )
    }
}
