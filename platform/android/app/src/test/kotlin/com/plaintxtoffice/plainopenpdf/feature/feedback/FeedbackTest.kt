package com.plaintxtoffice.plainopenpdf.feature.feedback

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** The feedback email draft carries only its subject and the device summary. */
class FeedbackTest {
    @Test
    fun deviceSummaryHasThreeLines() {
        val summary = deviceSummary(
            version = "0.1.0",
            build = 1,
            androidVersion = "15",
            apiLevel = 35,
            manufacturer = "Google",
            model = "Pixel Tablet",
        )
        assertEquals("PlainOpenPDF 0.1.0 (1)\nAndroid 15 (API 35)\nGoogle Pixel Tablet", summary)
    }

    @Test
    fun emailBodyLeavesRoomAboveTheSummary() {
        assertEquals("\n\nS", emailBody("S"))
    }

    @Test
    fun linksPointAtTheAppsOwnPages() {
        assertEquals("https://plaintxtoffice.com/apps/plain-open-pdf/privacy/", PRIVACY_POLICY_URL)
        assertEquals("https://plaintxtoffice.com/apps/plain-open-pdf/terms/", TERMS_URL)
        assertEquals("https://plaintxtoffice.com/feedback/", WEB_FORM_URL)
        assertEquals("https://plaintxtoffice.com/apps/plain-open-pdf/", WEBSITE_URL)
        assertEquals(
            "https://github.com/PlainTxtOffice/plain-open-pdf/blob/main/docs/USER_MANUAL.md",
            USER_MANUAL_URL,
        )
    }

    @Test
    fun everyLinkIsAWebAddress() {
        val links = listOf(
            WEB_FORM_URL,
            WEBSITE_URL,
            PRIVACY_POLICY_URL,
            TERMS_URL,
            USER_MANUAL_URL,
        )
        links.forEach { assertTrue(it, it.startsWith("https://")) }
    }

    @Test
    fun versionTextShowsVersionAndBuild() {
        assertEquals("0.1.0 (7)", versionText("0.1.0", 7))
    }

    @Test
    fun noticesAreCutIntoBlocksThatKeepEveryLine() {
        val text = (1..95).joinToString("\n") { "line $it" } + "\n"
        val blocks = noticeBlocks(text)
        assertEquals(3, blocks.size)
        assertEquals(text.trimEnd(), blocks.joinToString("\n"))
    }
}
