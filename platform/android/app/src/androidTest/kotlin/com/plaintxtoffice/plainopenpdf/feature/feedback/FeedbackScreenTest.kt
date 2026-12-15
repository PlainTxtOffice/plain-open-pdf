package com.plaintxtoffice.plainopenpdf.feature.feedback

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertTextEquals
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import com.plaintxtoffice.plainopenpdf.MainActivity
import org.junit.Rule
import org.junit.Test

/** Checks on a device that the feedback screen, About and the licence notices open from the reader. */
class FeedbackScreenTest {
    @get:Rule
    val rule = createAndroidComposeRule<MainActivity>()

    private fun openFromMoreMenu(tag: String) {
        rule.onNodeWithContentDescription("More").performClick()
        rule.onNodeWithTag(tag).performClick()
    }

    private fun assertFeedbackScreen() {
        rule.onNodeWithTag("feedbackReportBug").assertIsDisplayed()
        rule.onNodeWithTag("feedbackRequestFeature").assertIsDisplayed()
        rule.onNodeWithTag("feedbackWebForm").assertIsDisplayed()
        rule.onNodeWithTag("feedbackPrivacyPolicy").assertDoesNotExist()
        rule.onNodeWithTag("feedbackNotices").assertDoesNotExist()
    }

    @Test
    fun moreMenuOpensFeedback() {
        openFromMoreMenu("menuSendFeedback")
        assertFeedbackScreen()
    }

    @Test
    fun homeScreenSendFeedbackButtonOpensFeedback() {
        rule.onNodeWithTag("homeSendFeedback").performClick()
        assertFeedbackScreen()
    }

    @Test
    fun moreMenuOpensAboutWithTheAppsDetailsAndLinks() {
        openFromMoreMenu("menuAbout")
        rule.onNodeWithTag("aboutIcon").assertIsDisplayed()
        rule.onNodeWithTag("aboutName").assertTextEquals("PlainOpenPDF")
        rule.onNodeWithTag("aboutVersion").assertIsDisplayed()
        listOf(
            "aboutWebsite",
            "aboutPrivacyPolicy",
            "aboutTerms",
            "aboutUserManual",
            "aboutSendFeedback",
            "aboutNotices",
        ).forEach { rule.onNodeWithTag(it).performScrollTo().assertIsDisplayed() }
    }

    @Test
    fun aboutOpensTheLicenceNotices() {
        openFromMoreMenu("menuAbout")
        rule.onNodeWithTag("aboutNotices").performScrollTo().performClick()
        rule.waitUntil(timeoutMillis = 10_000) {
            rule.onAllNodes(hasText("PlainOpenPDF Licence Notices", substring = true))
                .fetchSemanticsNodes().isNotEmpty()
        }
        rule.onNodeWithContentDescription("Back").performClick()
        rule.onNodeWithTag("aboutNotices").assertIsDisplayed()
    }

    @Test
    fun aboutOpensFeedbackAndBackReturnsToAbout() {
        openFromMoreMenu("menuAbout")
        rule.onNodeWithTag("aboutSendFeedback").performScrollTo().performClick()
        assertFeedbackScreen()
        rule.onNodeWithContentDescription("Back").performClick()
        rule.onNodeWithTag("aboutSendFeedback").assertIsDisplayed()
    }
}
