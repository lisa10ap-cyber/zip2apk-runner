package com.example.ui

import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Build
import androidx.compose.material.icons.filled.History
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.Terminal
import androidx.compose.material.icons.outlined.Build
import androidx.compose.material.icons.outlined.History
import androidx.compose.material.icons.outlined.Settings
import androidx.compose.material.icons.outlined.Terminal
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.NavigationRail
import androidx.compose.material3.NavigationRailItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import com.example.R
import com.example.ui.screens.HistoryScreen
import com.example.ui.screens.HomeScreen
import com.example.ui.screens.LogsScreen
import com.example.ui.screens.SettingsScreen
import com.example.ui.theme.Zip2ApkTheme

private enum class Zip2ApkRoute(
    val route: String,
    val labelRes: Int,
    val selectedIcon: ImageVector,
    val unselectedIcon: ImageVector,
    val tag: String,
) {
    HOME("home", R.string.nav_builder, Icons.Filled.Build, Icons.Outlined.Build, "nav_builder"),
    LOGS("logs", R.string.nav_logs, Icons.Filled.Terminal, Icons.Outlined.Terminal, "nav_logs"),
    HISTORY("history", R.string.nav_history, Icons.Filled.History, Icons.Outlined.History, "nav_history"),
    SETUP("setup", R.string.nav_setup, Icons.Filled.Settings, Icons.Outlined.Settings, "nav_setup"),
}

@Composable
fun Zip2ApkApp(
    viewModel: Zip2ApkViewModel,
) {
    val uiState by viewModel.uiState.collectAsStateWithLifecycle()
    val navController = rememberNavController()
    val backStackEntry by navController.currentBackStackEntryAsState()
    val currentRoute = backStackEntry?.destination?.route ?: Zip2ApkRoute.HOME.route

    // Track which buildId is being saved via SAF CreateDocument
    var pendingDownloadBuildId by remember { mutableStateOf<String?>(null) }

    // Zero-permission Android Storage Access Framework (SAF) ZIP Picker
    val zipPickerLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.OpenDocument(),
    ) { uri ->
        if (uri != null) {
            viewModel.onZipSelected(uri)
        }
    }

    // Zero-permission SAF APK Save Location Picker
    val apkSaveLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.CreateDocument("application/vnd.android.package-archive"),
    ) { uri ->
        if (uri != null) {
            viewModel.downloadApkToUri(uri, buildIdOverride = pendingDownloadBuildId)
        }
        pendingDownloadBuildId = null
    }

    val launchZipPicker = {
        zipPickerLauncher.launch(
            arrayOf(
                "application/zip",
                "application/x-zip-compressed",
                "application/octet-stream",
            )
        )
    }

    val launchApkDownload: (String?, String) -> Unit = { buildId, suggestedName ->
        pendingDownloadBuildId = buildId
        val safeName = if (suggestedName.endsWith(".apk")) suggestedName else "$suggestedName.apk"
        apkSaveLauncher.launch(safeName)
    }

    val navigateTo: (Zip2ApkRoute) -> Unit = { dest ->
        if (currentRoute != dest.route) {
            navController.navigate(dest.route) {
                popUpTo(Zip2ApkRoute.HOME.route) { saveState = true }
                launchSingleTop = true
                restoreState = true
            }
        }
    }

    Zip2ApkTheme(themeMode = uiState.preferences.themeMode) {
        BoxWithConstraints(modifier = Modifier.fillMaxSize()) {
            val useNavigationRail = maxWidth >= 600.dp

            Scaffold(
                contentWindowInsets = WindowInsets.safeDrawing,
                containerColor = MaterialTheme.colorScheme.background,
                bottomBar = {
                    if (!useNavigationRail) {
                        NavigationBar(
                            containerColor = MaterialTheme.colorScheme.surface,
                        ) {
                            Zip2ApkRoute.entries.forEach { dest ->
                                val selected = currentRoute == dest.route
                                NavigationBarItem(
                                    selected = selected,
                                    onClick = { navigateTo(dest) },
                                    icon = {
                                        Icon(
                                            imageVector = if (selected) dest.selectedIcon else dest.unselectedIcon,
                                            contentDescription = stringResource(dest.labelRes),
                                        )
                                    },
                                    label = { Text(stringResource(dest.labelRes)) },
                                    modifier = Modifier.testTag(dest.tag),
                                )
                            }
                        }
                    }
                },
            ) { innerPadding ->
                Row(
                    modifier = Modifier
                        .fillMaxSize()
                        .padding(innerPadding),
                ) {
                    if (useNavigationRail) {
                        NavigationRail(
                            containerColor = MaterialTheme.colorScheme.surface,
                        ) {
                            Zip2ApkRoute.entries.forEach { dest ->
                                val selected = currentRoute == dest.route
                                NavigationRailItem(
                                    selected = selected,
                                    onClick = { navigateTo(dest) },
                                    icon = {
                                        Icon(
                                            imageVector = if (selected) dest.selectedIcon else dest.unselectedIcon,
                                            contentDescription = stringResource(dest.labelRes),
                                        )
                                    },
                                    label = { Text(stringResource(dest.labelRes)) },
                                    modifier = Modifier.testTag(dest.tag),
                                )
                            }
                        }
                    }

                    NavHost(
                        navController = navController,
                        startDestination = Zip2ApkRoute.HOME.route,
                        modifier = Modifier.weight(1f),
                    ) {
                        composable(Zip2ApkRoute.HOME.route) {
                            HomeScreen(
                                uiState = uiState,
                                onChooseZipClick = launchZipPicker,
                                onBuildApkClick = { viewModel.startUploadAndBuild() },
                                onDownloadApkClick = {
                                    val name = uiState.artifact?.filename ?: "app-debug.apk"
                                    launchApkDownload(uiState.activeBuildId, name)
                                },
                                onOpenLogsClick = { navigateTo(Zip2ApkRoute.LOGS) },
                                onOpenSetupClick = { navigateTo(Zip2ApkRoute.SETUP) },
                                onSelectModule = { viewModel.selectModule(it) },
                                onOpenInstallGuide = { viewModel.openInstallGuide() },
                            )
                        }
                        composable(Zip2ApkRoute.LOGS.route) {
                            LogsScreen(
                                uiState = uiState,
                                onRefreshLogs = { viewModel.refreshActiveBuild() },
                            )
                        }
                        composable(Zip2ApkRoute.HISTORY.route) {
                            HistoryScreen(
                                uiState = uiState,
                                onInspectJob = { buildId ->
                                    viewModel.inspectHistoryJob(buildId)
                                    navigateTo(Zip2ApkRoute.HOME)
                                },
                                onDownloadJobApk = { buildId, filename ->
                                    launchApkDownload(buildId, filename)
                                },
                                onDeleteJob = { viewModel.deleteBuildJob(it) },
                                onRefreshQuota = { viewModel.testServerHealth() },
                            )
                        }
                        composable(Zip2ApkRoute.SETUP.route) {
                            SettingsScreen(
                                uiState = uiState,
                                onSaveAndTestServer = { url, key ->
                                    viewModel.saveServerConfigAndTest(url, key)
                                },
                                onSetThemeMode = { viewModel.setThemeMode(it) },
                                onSetLanguage = { viewModel.setLanguage(it) },
                            )
                        }
                    }
                }
            }

            if (uiState.showInstallGuideDialog) {
                AlertDialog(
                    onDismissRequest = { viewModel.dismissInstallGuide() },
                    title = { Text(stringResource(R.string.install_guide_title)) },
                    text = { Text(stringResource(R.string.install_guide_body)) },
                    confirmButton = {
                        TextButton(onClick = { viewModel.dismissInstallGuide() }) {
                            Text("Got It")
                        }
                    },
                )
            }
        }
    }
}
