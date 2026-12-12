package com.example.ui.screens

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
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
import androidx.compose.material.icons.outlined.Build
import androidx.compose.material.icons.outlined.Download
import androidx.compose.material.icons.outlined.FolderZip
import androidx.compose.material.icons.outlined.HelpOutline
import androidx.compose.material.icons.outlined.Terminal
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Task
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.example.data.AppLanguage
import com.example.data.BuildStatus
import com.example.data.formatByteSize
import com.example.ui.Zip2ApkUiState
import com.example.ui.components.DashedZipDropzone
import com.example.ui.components.InlineMessageBanner
import com.example.ui.components.MetadataChip
import com.example.ui.components.StatusPillBadge
import com.example.ui.components.WarningBox
import com.example.ui.components.Zip2ApkTopHeader
import com.example.ui.theme.AmberZipAccent
import com.example.ui.theme.EmeraldBright
import com.example.ui.theme.EmeraldPrimary
import com.example.ui.theme.MonoFontFamily

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun HomeScreen(
    uiState: Zip2ApkUiState,
    onChooseZipClick: () -> Unit,
    onBuildApkClick: () -> Unit,
    onDownloadApkClick: () -> Unit,
    onOpenLogsClick: () -> Unit,
    onOpenSetupClick: () -> Unit,
    onSelectModule: (String) -> Unit,
    onOpenInstallGuide: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val lang = uiState.preferences.language
    val scrollState = rememberScrollState()

    Column(
        modifier = modifier
            .fillMaxSize()
            .verticalScroll(scrollState)
            .padding(horizontal = 20.dp, vertical = 12.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Column(
            modifier = Modifier.widthIn(max = 600.dp),
            verticalArrangement = Arrangement.spacedBy(18.dp),
        ) {
            Zip2ApkTopHeader(badgeText = "Builder")

            if (!uiState.isServerConfigured) {
                Surface(
                    shape = RoundedCornerShape(14.dp),
                    color = MaterialTheme.colorScheme.secondaryContainer,
                    border = BorderStroke(1.dp, MaterialTheme.colorScheme.secondary.copy(alpha = 0.35f)),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Row(
                        modifier = Modifier.padding(horizontal = 14.dp, vertical = 10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Text(
                            text = if (lang == AppLanguage.BENGALI) {
                                "Cloud Build চালু করতে Setup ট্যাবে সার্ভার URL সেট করুন।"
                            } else {
                                "Connect your free backend in Setup to run cloud builds."
                            },
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSecondaryContainer,
                            modifier = Modifier.weight(1f),
                        )
                        TextButton(
                            onClick = onOpenSetupClick,
                            modifier = Modifier.testTag("quick_setup_button"),
                        ) {
                            Text("Setup")
                        }
                    }
                }
            }

            // 1. Main Upload Card (faithful to user mockup)
            Surface(
                shape = RoundedCornerShape(22.dp),
                color = MaterialTheme.colorScheme.surfaceVariant,
                border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(
                    modifier = Modifier.padding(horizontal = 20.dp, vertical = 22.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    Icon(
                        imageVector = Icons.Outlined.FolderZip,
                        contentDescription = "ZIP Archive",
                        tint = AmberZipAccent,
                        modifier = Modifier.size(44.dp),
                    )
                    Spacer(modifier = Modifier.height(12.dp))
                    Text(
                        text = if (lang == AppLanguage.BENGALI) {
                            "আপনার ZIP প্রজেক্ট আপলোড করুন"
                        } else {
                            "Upload Your ZIP Project"
                        },
                        style = MaterialTheme.typography.titleLarge,
                        color = MaterialTheme.colorScheme.onSurface,
                        textAlign = TextAlign.Center,
                    )
                    Spacer(modifier = Modifier.height(6.dp))
                    Text(
                        text = when (lang) {
                            AppLanguage.BENGALI -> "আপনার Android সোর্স কোড ZIP ফাইল নির্বাচন করুন"
                            AppLanguage.ENGLISH -> "Select your Android Gradle source code ZIP file"
                            AppLanguage.BILINGUAL -> "Select your source code ZIP file • Android Gradle (Kotlin/Java)"
                        },
                        style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        textAlign = TextAlign.Center,
                    )
                    Spacer(modifier = Modifier.height(18.dp))

                    val local = uiState.localValidation
                    DashedZipDropzone(
                        buttonLabel = if (lang == AppLanguage.BENGALI) "ZIP ফাইল বাছাই করুন" else "Choose ZIP File",
                        selectedFilename = local?.displayName,
                        selectedSizeLabel = local?.let { formatByteSize(it.fileSizeBytes) },
                        onChooseZipClick = onChooseZipClick,
                    )

                    // On-device + server Project Validation Summary
                    AnimatedVisibility(visible = local != null || uiState.isInspectingLocalZip) {
                        Column(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(top = 14.dp),
                            verticalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            if (uiState.isInspectingLocalZip) {
                                Row(
                                    verticalAlignment = Alignment.CenterVertically,
                                    horizontalArrangement = Arrangement.Center,
                                    modifier = Modifier.fillMaxWidth(),
                                ) {
                                    CircularProgressIndicator(
                                        modifier = Modifier.size(18.dp),
                                        strokeWidth = 2.dp,
                                    )
                                    Spacer(modifier = Modifier.width(8.dp))
                                    Text(
                                        text = "Validating ZIP integrity & Android Gradle structure...",
                                        style = MaterialTheme.typography.bodySmall,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                }
                            } else if (local != null) {
                                FlowRow(
                                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                                    verticalArrangement = Arrangement.spacedBy(8.dp),
                                ) {
                                    MetadataChip(
                                        label = if (local.isValid) "Valid Android" else "Invalid Project",
                                        accentColor = if (local.isValid) EmeraldBright else MaterialTheme.colorScheme.error,
                                    )
                                    if (local.languages.isNotEmpty()) {
                                        MetadataChip(label = local.languages.joinToString(" / "))
                                    }
                                    if (local.dslType != "unknown") {
                                        MetadataChip(
                                            label = if (local.dslType == "kotlin_dsl") "Kotlin DSL" else "Groovy DSL",
                                        )
                                    }
                                    MetadataChip(label = "${local.fileCount} files")
                                    uiState.remoteProjectInfo?.recommendedJdk?.let { jdk ->
                                        MetadataChip(label = "JDK $jdk")
                                    }
                                }

                                val modules = uiState.remoteProjectInfo?.applicationModules
                                    ?.takeIf { it.isNotEmpty() }
                                    ?: local.applicationModules
                                if (modules.size > 1) {
                                    Text(
                                        text = "Select Android Application Module:",
                                        style = MaterialTheme.typography.labelMedium,
                                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                                    )
                                    FlowRow(
                                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                                    ) {
                                        modules.forEach { mod ->
                                            FilterChip(
                                                selected = uiState.selectedModule == mod,
                                                onClick = { onSelectModule(mod) },
                                                label = { Text(mod, fontFamily = MonoFontFamily) },
                                            )
                                        }
                                    }
                                }
                                WarningBox(warnings = uiState.remoteProjectInfo?.warnings ?: local.warnings)
                            }
                        }
                    }
                }
            }

            // 2. PROJECT STATUS Header & Live Progress
            Column(
                modifier = Modifier.fillMaxWidth(),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text(
                    text = "PROJECT STATUS",
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = uiState.statusHeadline,
                        style = MaterialTheme.typography.titleLarge,
                        color = MaterialTheme.colorScheme.onBackground,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier
                            .weight(1f)
                            .testTag("project_status_headline"),
                    )
                    Spacer(modifier = Modifier.width(12.dp))
                    StatusPillBadge(status = uiState.buildStatus)
                }

                if (uiState.statusDetail.isNotBlank()) {
                    Text(
                        text = uiState.statusDetail,
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }

                if (uiState.buildStatus == BuildStatus.UPLOADING) {
                    LinearProgressIndicator(
                        progress = { uiState.uploadProgress.coerceIn(0f, 1f) },
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(6.dp),
                        color = MaterialTheme.colorScheme.secondary,
                    )
                } else if (uiState.buildStatus == BuildStatus.QUEUED || uiState.buildStatus == BuildStatus.BUILDING) {
                    LinearProgressIndicator(
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(6.dp),
                        color = EmeraldPrimary,
                    )
                }
            }

            // Error / Info Feedback Banners
            uiState.errorBanner?.let { err ->
                InlineMessageBanner(message = err, isError = true)
            }
            uiState.infoBanner?.let { info ->
                InlineMessageBanner(message = info, isError = false)
            }

            // 3. Primary Emerald BUILD APK CTA Button
            Button(
                onClick = onBuildApkClick,
                enabled = uiState.canStartBuild,
                shape = RoundedCornerShape(16.dp),
                colors = ButtonDefaults.buttonColors(
                    containerColor = EmeraldPrimary,
                    contentColor = MaterialTheme.colorScheme.onPrimary,
                    disabledContainerColor = EmeraldPrimary.copy(alpha = 0.35f),
                    disabledContentColor = MaterialTheme.colorScheme.onPrimary.copy(alpha = 0.65f),
                ),
                contentPadding = PaddingValues(vertical = 16.dp),
                modifier = Modifier
                    .fillMaxWidth()
                    .height(58.dp)
                    .testTag("build_apk_button"),
            ) {
                if (uiState.buildStatus == BuildStatus.UPLOADING ||
                    uiState.buildStatus == BuildStatus.QUEUED ||
                    uiState.buildStatus == BuildStatus.BUILDING
                ) {
                    CircularProgressIndicator(
                        modifier = Modifier.size(20.dp),
                        strokeWidth = 2.5.dp,
                        color = MaterialTheme.colorScheme.onPrimary,
                    )
                    Spacer(modifier = Modifier.width(10.dp))
                    Text(
                        text = when (uiState.buildStatus) {
                            BuildStatus.UPLOADING -> "UPLOADING..."
                            BuildStatus.QUEUED -> "QUEUED..."
                            else -> "BUILDING APK..."
                        },
                        style = MaterialTheme.typography.labelLarge,
                    )
                } else {
                    Icon(
                        imageVector = Icons.Outlined.Build,
                        contentDescription = null,
                        modifier = Modifier.size(22.dp),
                    )
                    Spacer(modifier = Modifier.width(10.dp))
                    Text(
                        text = if (uiState.buildStatus == BuildStatus.FAILED) "RETRY BUILD APK" else "BUILD APK",
                        style = MaterialTheme.typography.labelLarge,
                    )
                }
            }

            // Quick link to live build logs whenever logs exist
            if (uiState.buildLogs.isNotEmpty()) {
                OutlinedButton(
                    onClick = onOpenLogsClick,
                    shape = RoundedCornerShape(14.dp),
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(48.dp)
                        .testTag("open_logs_button"),
                ) {
                    Icon(
                        imageVector = Icons.Outlined.Terminal,
                        contentDescription = null,
                        modifier = Modifier.size(18.dp),
                    )
                    Spacer(modifier = Modifier.width(8.dp))
                    Text("View Build Logs (${uiState.buildLogs.size} lines)")
                }
            }

            // 4. Bottom "Your APK" Card (faithful to user mockup)
            Surface(
                shape = RoundedCornerShape(22.dp),
                color = MaterialTheme.colorScheme.surface,
                border = BorderStroke(
                    1.dp,
                    if (uiState.canDownloadApk) EmeraldPrimary.copy(alpha = 0.6f)
                    else MaterialTheme.colorScheme.outlineVariant,
                ),
                modifier = Modifier
                    .fillMaxWidth()
                    .testTag("your_apk_card"),
            ) {
                Column(
                    modifier = Modifier.padding(20.dp),
                    verticalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = "Your APK",
                            style = MaterialTheme.typography.titleLarge,
                            color = MaterialTheme.colorScheme.onSurface,
                        )
                        Icon(
                            imageVector = if (uiState.canDownloadApk) Icons.Rounded.CheckCircle else Icons.Rounded.Task,
                            contentDescription = "APK Status",
                            tint = EmeraldBright,
                            modifier = Modifier.size(26.dp),
                        )
                    }

                    val artifact = uiState.artifact
                    if (artifact == null) {
                        Text(
                            text = when (lang) {
                                AppLanguage.ENGLISH -> "Your compiled Debug APK will appear here after the build finishes."
                                AppLanguage.BENGALI -> "Build শেষ হলে APK এখানে দেখা যাবে।"
                                AppLanguage.BILINGUAL -> "Build শেষ হলে APK এখানে দেখা যাবে।"
                            },
                            style = MaterialTheme.typography.bodyMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    } else {
                        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                            Text(
                                text = artifact.filename,
                                style = MaterialTheme.typography.titleMedium,
                                fontFamily = MonoFontFamily,
                                color = MaterialTheme.colorScheme.onSurface,
                            )
                            FlowRow(
                                horizontalArrangement = Arrangement.spacedBy(8.dp),
                                verticalArrangement = Arrangement.spacedBy(6.dp),
                            ) {
                                MetadataChip(label = formatByteSize(artifact.sizeBytes), accentColor = EmeraldBright)
                                MetadataChip(label = "Debug APK")
                                artifact.packageName?.let { MetadataChip(label = it) }
                                artifact.versionName?.let { MetadataChip(label = "v$it") }
                            }
                            if (artifact.buildTimestamp.isNotBlank()) {
                                Text(
                                    text = "Built: ${artifact.buildTimestamp}",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                        }
                    }

                    if (uiState.isDownloadingApk) {
                        LinearProgressIndicator(
                            progress = { uiState.downloadProgress.coerceIn(0f, 1f) },
                            modifier = Modifier
                                .fillMaxWidth()
                                .height(6.dp),
                            color = EmeraldPrimary,
                        )
                    }

                    Button(
                        onClick = onDownloadApkClick,
                        enabled = uiState.canDownloadApk,
                        shape = RoundedCornerShape(14.dp),
                        colors = ButtonDefaults.buttonColors(
                            containerColor = if (uiState.canDownloadApk) EmeraldPrimary else MaterialTheme.colorScheme.surfaceContainerHighest,
                            contentColor = if (uiState.canDownloadApk) MaterialTheme.colorScheme.onPrimary else MaterialTheme.colorScheme.onSurface,
                            disabledContainerColor = MaterialTheme.colorScheme.surfaceContainerHighest,
                            disabledContentColor = MaterialTheme.colorScheme.onSurface.copy(alpha = 0.72f),
                        ),
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(64.dp)
                            .testTag("download_apk_button"),
                    ) {
                        Column(
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.Center,
                        ) {
                            Icon(
                                imageVector = Icons.Outlined.Download,
                                contentDescription = null,
                                modifier = Modifier.size(20.dp),
                            )
                            Spacer(modifier = Modifier.height(2.dp))
                            Text(
                                text = if (uiState.isDownloadingApk) "SAVING APK..." else "DOWNLOAD APK",
                                style = MaterialTheme.typography.labelLarge,
                                fontWeight = FontWeight.SemiBold,
                            )
                        }
                    }

                    if (uiState.artifact != null || uiState.lastSavedApkName != null) {
                        TextButton(
                            onClick = onOpenInstallGuide,
                            modifier = Modifier.align(Alignment.End),
                        ) {
                            Icon(
                                imageVector = Icons.Outlined.HelpOutline,
                                contentDescription = null,
                                modifier = Modifier.size(16.dp),
                            )
                            Spacer(modifier = Modifier.width(6.dp))
                            Text("Install Help / ইনস্টল গাইড")
                        }
                    }
                }
            }

            Spacer(modifier = Modifier.height(12.dp))
        }
    }
}
