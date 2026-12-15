package com.plaintxtoffice.plainopenpdf

import androidx.navigation3.runtime.NavKey
import kotlinx.serialization.Serializable

/** The reader, which is also the first screen. */
@Serializable
data object ReaderKey : NavKey

/** The feedback screen, with the links to the policies. */
@Serializable
data object FeedbackKey : NavKey

/** The About screen, with the app's details and links. */
@Serializable
data object AboutKey : NavKey

/** The licence notices. */
@Serializable
data object NoticesKey : NavKey
