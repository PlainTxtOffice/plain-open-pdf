package com.plaintxtoffice.plainopenpdf

import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.navigation3.runtime.entryProvider
import androidx.navigation3.runtime.rememberNavBackStack
import androidx.navigation3.ui.NavDisplay
import com.plaintxtoffice.plainopenpdf.feature.feedback.AboutRoute
import com.plaintxtoffice.plainopenpdf.feature.feedback.FeedbackRoute
import com.plaintxtoffice.plainopenpdf.feature.feedback.NoticesRoute
import com.plaintxtoffice.plainopenpdf.feature.reader.ReaderRoute

/** The app's screens and the back stack that moves between them. */
@Composable
fun MainNavigation(modifier: Modifier = Modifier) {
    val backStack = rememberNavBackStack(ReaderKey)

    NavDisplay(
        backStack = backStack,
        modifier = modifier,
        onBack = { backStack.removeLastOrNull() },
        entryProvider =
            entryProvider {
                entry<ReaderKey> {
                    ReaderRoute(
                        onSendFeedback = { backStack.add(FeedbackKey) },
                        onAbout = { backStack.add(AboutKey) },
                    )
                }
                entry<FeedbackKey> { FeedbackRoute(onBack = { backStack.removeLastOrNull() }) }
                entry<AboutKey> {
                    AboutRoute(
                        onBack = { backStack.removeLastOrNull() },
                        onSendFeedback = { backStack.add(FeedbackKey) },
                        onNotices = { backStack.add(NoticesKey) },
                    )
                }
                entry<NoticesKey> { NoticesRoute(onBack = { backStack.removeLastOrNull() }) }
            },
    )
}
