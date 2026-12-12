package com.example

import android.content.Context
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [36])
class ExampleRobolectricTest {

    @get:Rule
    val composeTestRule = createAndroidComposeRule<MainActivity>()

    @Test
    fun appNameMatchesZip2Apk() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        assertEquals("Zip2Apk", context.getString(R.string.app_name))
    }

    @Test
    fun homeScreenDisplaysBuilderControlsAndNavigatesTabs() {
        composeTestRule.waitForIdle()

        // Verify Home screen core mockup elements
        composeTestRule.onNodeWithTag("brand_title").assertIsDisplayed()
        composeTestRule.onNodeWithTag("choose_zip_button").assertIsDisplayed()
        composeTestRule.onNodeWithTag("project_status_headline").assertIsDisplayed()
        composeTestRule.onNodeWithTag("build_apk_button").assertIsDisplayed().assertIsNotEnabled()
        composeTestRule.onNodeWithTag("download_apk_button").assertIsDisplayed().assertIsNotEnabled()

        // Navigate to Logs tab
        composeTestRule.onNodeWithTag("nav_logs").performClick()
        composeTestRule.waitForIdle()
        composeTestRule.onNodeWithText("Build Logs").assertIsDisplayed()

        // Navigate to History tab
        composeTestRule.onNodeWithTag("nav_history").performClick()
        composeTestRule.waitForIdle()
        composeTestRule.onNodeWithText("Build History").assertIsDisplayed()

        // Navigate to Setup tab
        composeTestRule.onNodeWithTag("nav_setup").performClick()
        composeTestRule.waitForIdle()
        composeTestRule.onNodeWithTag("backend_url_input").assertIsDisplayed()
        composeTestRule.onNodeWithTag("api_key_input").assertIsDisplayed()
    }
}
