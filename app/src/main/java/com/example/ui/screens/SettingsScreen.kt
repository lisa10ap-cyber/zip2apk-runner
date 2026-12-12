package com.example.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Lock
import androidx.compose.material.icons.outlined.Visibility
import androidx.compose.material.icons.outlined.VisibilityOff
import androidx.compose.material.icons.rounded.CloudDone
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import com.example.data.AppLanguage
import com.example.ui.Zip2ApkUiState
import com.example.ui.components.InlineMessageBanner
import com.example.ui.theme.AppThemeMode
import com.example.ui.theme.EmeraldPrimary

@Composable
fun SettingsScreen(
    uiState: Zip2ApkUiState,
    onSaveAndTestServer: (String, String) -> Unit,
    onSetThemeMode: (AppThemeMode) -> Unit,
    onSetLanguage: (AppLanguage) -> Unit,
    modifier: Modifier = Modifier,
) {
    var backendUrl by remember { mutableStateOf(uiState.preferences.backendUrl) }
    var apiKey by remember { mutableStateOf(uiState.preferences.apiKey) }
    var showKey by remember { mutableStateOf(false) }

    LaunchedEffect(uiState.preferences.backendUrl, uiState.preferences.apiKey) {
        if (backendUrl.isBlank() && uiState.preferences.backendUrl.isNotBlank()) {
            backendUrl = uiState.preferences.backendUrl
        }
        if (apiKey.isBlank() && uiState.preferences.apiKey.isNotBlank()) {
            apiKey = uiState.preferences.apiKey
        }
    }

    Column(
        modifier = modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 20.dp, vertical = 12.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Column(
            modifier = Modifier.widthIn(max = 640.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            Text(
                text = "Setup & Settings",
                style = MaterialTheme.typography.headlineMedium,
                color = MaterialTheme.colorScheme.onBackground,
            )

            // Backend Connection Card
            Surface(
                shape = RoundedCornerShape(18.dp),
                color = MaterialTheme.colorScheme.surfaceVariant,
                border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(
                    modifier = Modifier.padding(18.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Text(
                        text = "Backend Server (HTTPS)",
                        style = MaterialTheme.typography.titleMedium,
                        color = MaterialTheme.colorScheme.onSurface,
                    )
                    Text(
                        text = "Enter your free-tier FastAPI backend URL and API key. Keys stay on your device and are sent only over HTTPS.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )

                    OutlinedTextField(
                        value = backendUrl,
                        onValueChange = { backendUrl = it },
                        label = { Text("HTTPS Backend URL") },
                        placeholder = { Text("https://zip2apk-api.onrender.com") },
                        singleLine = true,
                        modifier = Modifier
                            .fillMaxWidth()
                            .testTag("backend_url_input"),
                    )

                    OutlinedTextField(
                        value = apiKey,
                        onValueChange = { apiKey = it },
                        label = { Text("API Key (ZIP2APK_API_KEY)") },
                        placeholder = { Text("Paste your backend API key") },
                        singleLine = true,
                        visualTransformation = if (showKey) VisualTransformation.None else PasswordVisualTransformation(),
                        trailingIcon = {
                            IconButton(onClick = { showKey = !showKey }) {
                                Icon(
                                    imageVector = if (showKey) Icons.Outlined.VisibilityOff else Icons.Outlined.Visibility,
                                    contentDescription = if (showKey) "Hide API key" else "Show API key",
                                )
                            }
                        },
                        modifier = Modifier
                            .fillMaxWidth()
                            .testTag("api_key_input"),
                    )

                    Button(
                        onClick = { onSaveAndTestServer(backendUrl, apiKey) },
                        enabled = !uiState.isCheckingHealth,
                        shape = RoundedCornerShape(14.dp),
                        colors = ButtonDefaults.buttonColors(containerColor = EmeraldPrimary),
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(50.dp)
                            .testTag("save_server_button"),
                    ) {
                        if (uiState.isCheckingHealth) {
                            CircularProgressIndicator(
                                modifier = Modifier.size(18.dp),
                                strokeWidth = 2.dp,
                                color = MaterialTheme.colorScheme.onPrimary,
                            )
                            Spacer(modifier = Modifier.width(8.dp))
                            Text("Testing Connection...")
                        } else {
                            Icon(
                                imageVector = Icons.Rounded.CloudDone,
                                contentDescription = null,
                                modifier = Modifier.size(18.dp),
                            )
                            Spacer(modifier = Modifier.width(8.dp))
                            Text("Save & Test Connection")
                        }
                    }

                    uiState.errorBanner?.let { InlineMessageBanner(message = it, isError = true) }
                    uiState.infoBanner?.let { InlineMessageBanner(message = it, isError = false) }
                }
            }

            // Appearance & Language
            Surface(
                shape = RoundedCornerShape(18.dp),
                color = MaterialTheme.colorScheme.surfaceVariant,
                border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(
                    modifier = Modifier.padding(18.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Text(
                        text = "Appearance & Language",
                        style = MaterialTheme.typography.titleMedium,
                        color = MaterialTheme.colorScheme.onSurface,
                    )
                    Text(
                        text = "Theme",
                        style = MaterialTheme.typography.labelMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        listOf(
                            AppThemeMode.DARK to "Dark",
                            AppThemeMode.LIGHT to "Light",
                            AppThemeMode.SYSTEM to "System",
                        ).forEach { (mode, label) ->
                            FilterChip(
                                selected = uiState.preferences.themeMode == mode,
                                onClick = { onSetThemeMode(mode) },
                                label = { Text(label) },
                                modifier = Modifier.testTag("theme_${mode.name.lowercase()}"),
                            )
                        }
                    }

                    Text(
                        text = "Labels / ভাষা",
                        style = MaterialTheme.typography.labelMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        listOf(
                            AppLanguage.BILINGUAL to "EN + বাংলা",
                            AppLanguage.ENGLISH to "English",
                            AppLanguage.BENGALI to "বাংলা",
                        ).forEach { (lang, label) ->
                            FilterChip(
                                selected = uiState.preferences.language == lang,
                                onClick = { onSetLanguage(lang) },
                                label = { Text(label) },
                            )
                        }
                    }
                }
            }

            // Release APK Architecture Notice (Disabled safely in v1)
            Surface(
                shape = RoundedCornerShape(18.dp),
                color = MaterialTheme.colorScheme.surface,
                border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Row(
                    modifier = Modifier.padding(16.dp),
                    verticalAlignment = Alignment.Top,
                ) {
                    Icon(
                        imageVector = Icons.Outlined.Lock,
                        contentDescription = null,
                        tint = MaterialTheme.colorScheme.tertiary,
                        modifier = Modifier.size(22.dp),
                    )
                    Spacer(modifier = Modifier.width(12.dp))
                    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text(
                            text = "Release APK Signing (Disabled in Version 1)",
                            style = MaterialTheme.typography.titleSmall,
                            color = MaterialTheme.colorScheme.onSurface,
                        )
                        Text(
                            text = "Version 1 produces verified Debug APKs only. Release signing keys are kept separate and never uploaded into untrusted build workspaces. Losing a release signing key prevents future updates to the same app ID.",
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                }
            }

            // Live Automatic Setup Checklist
            Surface(
                shape = RoundedCornerShape(18.dp),
                color = MaterialTheme.colorScheme.surfaceVariant,
                border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
                modifier = Modifier
                    .fillMaxWidth()
                    .testTag("setup_checklist_card"),
            ) {
                val httpsOk = backendUrl.trim().startsWith("https://")
                val healthOk = uiState.serverHealth?.status == "ok"
                val authOk = uiState.authVerify?.authenticated == true
                val runnerOk = uiState.authVerify?.githubRunnerConfigured == true ||
                    uiState.serverHealth?.githubRunnerConfigured == true
                val publicUrlOk = uiState.authVerify?.publicUrlConfigured == true
                val quotaOk = (uiState.serverHealth?.quota?.remainingDailyBuilds ?: 1) > 0

                Column(
                    modifier = Modifier.padding(18.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Text(
                        text = "Automatic Integration Checklist",
                        style = MaterialTheme.typography.titleMedium,
                        color = MaterialTheme.colorScheme.onSurface,
                    )
                    ChecklistRow("1. HTTPS Backend URL configured", httpsOk)
                    ChecklistRow("2. Backend /api/v1/health reachable", healthOk)
                    ChecklistRow("3. API Key authenticated (/api/v1/auth/verify)", authOk)
                    ChecklistRow("4. GitHub Actions runner configured on server", runnerOk)
                    ChecklistRow("5. HTTPS runner callback URL set on server", publicUrlOk)
                    ChecklistRow("6. Free-tier build quota available", quotaOk)

                    Spacer(modifier = Modifier.height(4.dp))
                    Text(
                        text = "Mobile-Only Free Account Setup (Chrome Android)",
                        style = MaterialTheme.typography.titleSmall,
                        color = MaterialTheme.colorScheme.onSurface,
                    )
                    Text(
                        text = "• GitHub Repo: Open github.com → tap '+' → New repository → name 'zip2apk-runner' → upload this repo.\n" +
                            "• Least-Privilege Token: Open github.com/settings/personal-access-tokens/new → select ONLY 'zip2apk-runner' → Repository permissions → Actions: Read and write → Generate token.\n" +
                            "• Free Backend Deploy (No Billing): Open dashboard.render.com/blueprints → New Blueprint Instance → select 'zip2apk-runner' (uses render.yaml Free plan) → enter GITHUB_TOKEN, GITHUB_REPO_OWNER, and ZIP2APK_PUBLIC_BASE_URL.\n" +
                            "• Connect App: Copy Render's auto-generated ZIP2APK_API_KEY and HTTPS URL above → tap Save & Test Connection until all 6 checks turn green.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }

            Spacer(modifier = Modifier.height(16.dp))
        }
    }
}

@Composable
private fun ChecklistRow(label: String, passed: Boolean) {
    Row(
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Icon(
            imageVector = if (passed) Icons.Rounded.CloudDone else Icons.Outlined.Lock,
            contentDescription = if (passed) "Verified" else "Pending",
            tint = if (passed) EmeraldPrimary else MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.size(18.dp),
        )
        Text(
            text = label,
            style = MaterialTheme.typography.bodySmall,
            color = if (passed) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}
