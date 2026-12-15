package com.plaintxtoffice.plainopenpdf.feature.feedback

import androidx.compose.foundation.Image
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.consumeWindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.ListItem
import androidx.compose.material3.MaterialTheme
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
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.tooling.preview.PreviewLightDark
import androidx.compose.ui.unit.dp
import com.plaintxtoffice.plainopenpdf.BuildConfig
import com.plaintxtoffice.plainopenpdf.R
import com.plaintxtoffice.plainopenpdf.ui.theme.PlainOpenPDFTheme

/** What the user can do on the About screen. */
class AboutActions(
    val website: () -> Unit = {},
    val privacyPolicy: () -> Unit = {},
    val terms: () -> Unit = {},
    val userManual: () -> Unit = {},
    val sendFeedback: () -> Unit = {},
    val notices: () -> Unit = {},
    val back: () -> Unit = {},
)

/** The About screen, connected to the system browser. */
@Composable
fun AboutRoute(
    onBack: () -> Unit,
    onSendFeedback: () -> Unit,
    onNotices: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    var linkFailed by rememberSaveable { mutableStateOf(false) }
    val actions = remember(context, onBack, onSendFeedback, onNotices) {
        fun page(url: String): () -> Unit = { linkFailed = !openPage(context, url) }
        AboutActions(
            website = page(WEBSITE_URL),
            privacyPolicy = page(PRIVACY_POLICY_URL),
            terms = page(TERMS_URL),
            userManual = page(USER_MANUAL_URL),
            sendFeedback = onSendFeedback,
            notices = onNotices,
            back = onBack,
        )
    }
    AboutScreen(
        versionText = versionText(BuildConfig.VERSION_NAME, BuildConfig.VERSION_CODE),
        linkFailed = linkFailed,
        actions = actions,
        modifier = modifier,
    )
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun AboutScreen(
    versionText: String,
    linkFailed: Boolean,
    actions: AboutActions,
    modifier: Modifier = Modifier,
) {
    Scaffold(
        modifier = modifier,
        topBar = {
            TopAppBar(
                title = { Text(stringResource(R.string.about_title)) },
                navigationIcon = {
                    IconButton(onClick = actions.back) {
                        Icon(
                            Icons.AutoMirrored.Filled.ArrowBack,
                            contentDescription = stringResource(R.string.about_back),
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
                modifier = Modifier.widthIn(max = 600.dp).fillMaxWidth().padding(vertical = 24.dp),
            ) {
                Column(
                    modifier = Modifier.fillMaxWidth().padding(bottom = 24.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Image(
                        painter = painterResource(R.drawable.about_icon),
                        contentDescription = stringResource(R.string.about_icon),
                        modifier = Modifier.size(96.dp).testTag("aboutIcon"),
                    )
                    Text(
                        stringResource(R.string.app_name),
                        style = MaterialTheme.typography.headlineSmall,
                        textAlign = TextAlign.Center,
                        modifier = Modifier.testTag("aboutName"),
                    )
                    Text(
                        stringResource(R.string.about_version, versionText),
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.testTag("aboutVersion"),
                    )
                }
                HorizontalDivider()
                AboutRow(R.string.about_website, "aboutWebsite", actions.website)
                AboutRow(R.string.about_privacy_policy, "aboutPrivacyPolicy", actions.privacyPolicy)
                AboutRow(R.string.about_terms, "aboutTerms", actions.terms)
                AboutRow(R.string.about_user_manual, "aboutUserManual", actions.userManual)
                AboutRow(R.string.about_send_feedback, "aboutSendFeedback", actions.sendFeedback)
                AboutRow(R.string.about_notices, "aboutNotices", actions.notices)
                if (linkFailed) {
                    Text(
                        stringResource(R.string.about_link_not_opened),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.error,
                        modifier = Modifier.padding(16.dp).testTag("aboutError"),
                    )
                }
            }
        }
    }
}

@Composable
private fun AboutRow(label: Int, tag: String, onClick: () -> Unit) {
    ListItem(
        headlineContent = { Text(stringResource(label)) },
        modifier = Modifier.clickable(onClick = onClick).testTag(tag),
    )
}

@PreviewLightDark
@Composable
private fun AboutScreenPreview() {
    PlainOpenPDFTheme {
        AboutScreen(versionText = "0.1.0 (1)", linkFailed = false, actions = AboutActions())
    }
}
