package com.plaintxtoffice.plainopenpdf.feature.feedback

import android.content.ActivityNotFoundException
import android.content.Context
import android.content.Intent
import android.os.Build
import androidx.core.net.toUri
import com.plaintxtoffice.plainopenpdf.BuildConfig

/** Address that receives bug reports and feature requests. */
const val FEEDBACK_ADDRESS = "feedback@plaintxtoffice.com"

/** The web form for people without an email app. */
const val WEB_FORM_URL = "https://plaintxtoffice.com/feedback/"

/** PlainOpenPDF's page on plaintxtoffice.com. */
const val WEBSITE_URL = "https://plaintxtoffice.com/apps/plain-open-pdf/"

/** The user manual on GitHub. */
const val USER_MANUAL_URL =
    "https://github.com/PlainTxtOffice/plain-open-pdf/blob/main/docs/USER_MANUAL.md"

/** The privacy policy that covers PlainOpenPDF. */
const val PRIVACY_POLICY_URL = "https://plaintxtoffice.com/apps/plain-open-pdf/privacy/"

/** The Terms of Service for PlainOpenPDF. */
const val TERMS_URL = "https://plaintxtoffice.com/apps/plain-open-pdf/terms/"

/** The About screen's version line, such as `0.1.0 (1)`. */
fun versionText(version: String, build: Int): String = "$version ($build)"

/** Three lines: app version and build, Android version, then device model. */
fun deviceSummary(
    version: String,
    build: Int,
    androidVersion: String,
    apiLevel: Int,
    manufacturer: String,
    model: String,
): String =
    "PlainOpenPDF $version ($build)\nAndroid $androidVersion (API $apiLevel)\n$manufacturer $model"

/** Draft body: blank lines for the user's message, ending with the device summary. */
fun emailBody(deviceSummary: String): String = "\n\n" + deviceSummary

/**
 * Opens the user's email app with a drafted message to [FEEDBACK_ADDRESS].
 *
 * The draft holds only the subject and the device summary; documents, file names, notes and
 * passwords are never added. Nothing is sent unless the user sends it. Returns false when no
 * email app can take the draft.
 */
fun openFeedbackEmail(context: Context, subject: String): Boolean {
    val summary = deviceSummary(
        version = BuildConfig.VERSION_NAME,
        build = BuildConfig.VERSION_CODE,
        androidVersion = Build.VERSION.RELEASE,
        apiLevel = Build.VERSION.SDK_INT,
        manufacturer = Build.MANUFACTURER,
        model = Build.MODEL,
    )
    val intent = Intent(Intent.ACTION_SENDTO, "mailto:".toUri())
        .putExtra(Intent.EXTRA_EMAIL, arrayOf(FEEDBACK_ADDRESS))
        .putExtra(Intent.EXTRA_SUBJECT, subject)
        .putExtra(Intent.EXTRA_TEXT, emailBody(summary))
    return start(context, intent)
}

/** Opens a web page in the browser. Returns false when no browser is available. */
fun openPage(context: Context, url: String): Boolean =
    start(context, Intent(Intent.ACTION_VIEW, url.toUri()))

private fun start(context: Context, intent: Intent): Boolean = try {
    context.startActivity(intent)
    true
} catch (_: ActivityNotFoundException) {
    false
}
