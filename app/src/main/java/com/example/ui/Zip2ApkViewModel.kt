package com.example.ui

import android.app.Application
import android.net.Uri
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.example.data.AppLanguage
import com.example.data.AppPreferences
import com.example.data.AppPreferencesStore
import com.example.data.ApkArtifactDto
import com.example.data.AuthVerifyResponse
import com.example.data.BuildJobResponse
import com.example.data.BuildStatus
import com.example.data.DetectedProjectInfoDto
import com.example.data.HealthResponse
import com.example.data.LocalZipValidationResult
import com.example.data.SavedBuildRecord
import com.example.repository.BuildRepository
import com.example.ui.theme.AppThemeMode
import com.example.worker.BuildStatusPoller
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class Zip2ApkUiState(
    val preferences: AppPreferences = AppPreferences(),
    val selectedZipUri: Uri? = null,
    val localValidation: LocalZipValidationResult? = null,
    val isInspectingLocalZip: Boolean = false,
    val activeBuildId: String? = null,
    val buildStatus: BuildStatus = BuildStatus.IDLE,
    val stageProgress: Int = 0,
    val uploadProgress: Float = 0f,
    val downloadProgress: Float = 0f,
    val isDownloadingApk: Boolean = false,
    val statusHeadline: String = "Waiting for ZIP",
    val statusDetail: String = "",
    val remoteProjectInfo: DetectedProjectInfoDto? = null,
    val selectedModule: String? = null,
    val artifact: ApkArtifactDto? = null,
    val buildLogs: List<String> = emptyList(),
    val errorBanner: String? = null,
    val infoBanner: String? = null,
    val serverHealth: HealthResponse? = null,
    val authVerify: AuthVerifyResponse? = null,
    val isCheckingHealth: Boolean = false,
    val showInstallGuideDialog: Boolean = false,
    val lastSavedApkName: String? = null,
) {
    val isServerConfigured: Boolean
        get() = preferences.backendUrl.isNotBlank() && preferences.apiKey.isNotBlank()

    val canStartBuild: Boolean
        get() {
            val localOk = localValidation?.isValid == true
            val notBusy = buildStatus != BuildStatus.UPLOADING &&
                buildStatus != BuildStatus.QUEUED &&
                buildStatus != BuildStatus.BUILDING
            return selectedZipUri != null && localOk && notBusy
        }

    val canDownloadApk: Boolean
        get() = buildStatus == BuildStatus.SUCCESS && artifact != null && !isDownloadingApk
}

class Zip2ApkViewModel(application: Application) : AndroidViewModel(application) {

    private val prefsStore = AppPreferencesStore(application)
    private val repository = BuildRepository(application)
    private val poller = BuildStatusPoller(repository)

    private val _uiState = MutableStateFlow(Zip2ApkUiState())
    val uiState: StateFlow<Zip2ApkUiState> = _uiState.asStateFlow()

    init {
        viewModelScope.launch {
            prefsStore.ensureClientId()
            prefsStore.preferencesFlow.collect { prefs ->
                _uiState.update { it.copy(preferences = prefs) }
            }
        }
    }

    fun onZipSelected(uri: Uri) {
        poller.stop()
        _uiState.update {
            it.copy(
                selectedZipUri = uri,
                isInspectingLocalZip = true,
                localValidation = null,
                activeBuildId = null,
                remoteProjectInfo = null,
                artifact = null,
                buildLogs = emptyList(),
                errorBanner = null,
                infoBanner = null,
                buildStatus = BuildStatus.VALIDATING,
                stageProgress = 15,
                statusHeadline = "Inspecting ZIP archive...",
                statusDetail = "Checking security and Android Gradle structure on device.",
            )
        }

        viewModelScope.launch {
            val result = repository.inspectLocalZip(uri)
            val defaultModule = result.applicationModules.firstOrNull { it == ":app" }
                ?: result.applicationModules.firstOrNull()

            _uiState.update {
                if (result.isValid) {
                    it.copy(
                        isInspectingLocalZip = false,
                        localValidation = result,
                        selectedModule = defaultModule,
                        buildStatus = BuildStatus.VALIDATING,
                        stageProgress = 25,
                        statusHeadline = "Android project ready",
                        statusDetail = "Detected ${result.projectName} (${defaultModule ?: ":app"})",
                        buildLogs = listOf(
                            "[LOCAL] Verified '${result.displayName}' (${result.fileCount} files).",
                            "[LOCAL] Root: '${result.projectRoot.ifEmpty { "." }}', Modules: ${result.applicationModules.joinToString()}",
                        ) + result.warnings.map { w -> "[WARN] $w" },
                    )
                } else {
                    it.copy(
                        isInspectingLocalZip = false,
                        localValidation = result,
                        selectedModule = null,
                        buildStatus = BuildStatus.FAILED,
                        stageProgress = 0,
                        statusHeadline = "Project validation failed",
                        statusDetail = result.errors.firstOrNull() ?: "Unsupported archive.",
                        errorBanner = result.errors.joinToString("\n"),
                        buildLogs = result.errors.map { e -> "[ERROR] $e" },
                    )
                }
            }
        }
    }

    fun selectModule(module: String) {
        _uiState.update { it.copy(selectedModule = module) }
    }

    fun startUploadAndBuild() {
        val state = _uiState.value
        val uri = state.selectedZipUri ?: return
        val local = state.localValidation
        if (local == null || !local.isValid) {
            _uiState.update {
                it.copy(errorBanner = "Please select a valid Android Gradle project ZIP first.")
            }
            return
        }
        if (!state.isServerConfigured) {
            _uiState.update {
                it.copy(
                    errorBanner = "Backend server is not configured yet. Open the Setup tab to enter your HTTPS Backend URL and API Key.",
                )
            }
            return
        }

        poller.stop()
        val prefs = state.preferences

        viewModelScope.launch {
            _uiState.update {
                it.copy(
                    buildStatus = BuildStatus.UPLOADING,
                    stageProgress = 10,
                    uploadProgress = 0f,
                    errorBanner = null,
                    infoBanner = null,
                    artifact = null,
                    statusHeadline = "Uploading ZIP...",
                    statusDetail = "Sending ${local.displayName} securely over HTTPS.",
                )
            }

            val uploadResult = repository.uploadZip(
                backendUrl = prefs.backendUrl,
                apiKey = prefs.apiKey,
                clientId = prefs.clientId,
                zipUri = uri,
                displayName = local.displayName,
                fileSizeBytes = local.fileSizeBytes,
                onProgress = { fraction ->
                    _uiState.update { it.copy(uploadProgress = fraction) }
                },
            )

            uploadResult.onFailure { err ->
                _uiState.update {
                    it.copy(
                        buildStatus = BuildStatus.FAILED,
                        stageProgress = 0,
                        statusHeadline = "Upload failed",
                        statusDetail = err.message ?: "Network error during ZIP upload.",
                        errorBanner = err.message ?: "Upload failed.",
                        buildLogs = it.buildLogs + "[ERROR] Upload failed: ${err.message}",
                    )
                }
                return@launch
            }

            val uploadedJob = uploadResult.getOrThrow()
            applyRemoteJob(uploadedJob)

            if (uploadedJob.projectInfo?.isValidAndroid != true) {
                val reason = uploadedJob.projectInfo?.errors?.joinToString("; ")
                    ?: uploadedJob.message
                _uiState.update {
                    it.copy(
                        buildStatus = BuildStatus.FAILED,
                        statusHeadline = "Server validation failed",
                        statusDetail = reason,
                        errorBanner = reason,
                    )
                }
                return@launch
            }

            _uiState.update {
                it.copy(
                    buildStatus = BuildStatus.QUEUED,
                    stageProgress = 35,
                    statusHeadline = "Starting cloud build...",
                    statusDetail = "Requesting isolated GitHub Actions Android runner.",
                )
            }

            val startResult = repository.startBuild(
                backendUrl = prefs.backendUrl,
                apiKey = prefs.apiKey,
                clientId = prefs.clientId,
                buildId = uploadedJob.buildId,
                module = state.selectedModule ?: uploadedJob.selectedModule,
            )

            startResult.onSuccess { queuedJob ->
                applyRemoteJob(queuedJob)
                beginPolling(queuedJob.buildId)
            }.onFailure { err ->
                _uiState.update {
                    it.copy(
                        buildStatus = BuildStatus.FAILED,
                        statusHeadline = "Could not start build",
                        statusDetail = err.message ?: "Build trigger failed.",
                        errorBanner = err.message ?: "Build trigger failed.",
                        buildLogs = it.buildLogs + "[ERROR] ${err.message}",
                    )
                }
            }
        }
    }

    private fun beginPolling(buildId: String) {
        val prefs = _uiState.value.preferences
        if (prefs.backendUrl.isBlank()) return
        poller.startPolling(
            scope = viewModelScope,
            backendUrl = prefs.backendUrl,
            apiKey = prefs.apiKey,
            clientId = prefs.clientId,
            buildId = buildId,
            onStatusUpdate = { job -> applyRemoteJob(job) },
            onLogsUpdate = { logs ->
                _uiState.update { it.copy(buildLogs = logs) }
            },
            onNetworkWarning = { msg ->
                _uiState.update { it.copy(errorBanner = "Connection issue: $msg") }
            },
            onPollingStopped = { },
        )
    }

    private fun applyRemoteJob(job: BuildJobResponse) {
        val status = BuildStatus.fromApi(job.status)
        val headline = when (status) {
            BuildStatus.UPLOADING -> "Uploading ZIP..."
            BuildStatus.VALIDATING -> "Project Validated"
            BuildStatus.QUEUED -> "Queued on Cloud Runner"
            BuildStatus.BUILDING -> "Building Debug APK..."
            BuildStatus.SUCCESS -> "APK Ready to Download"
            BuildStatus.FAILED -> "Build Failed"
            BuildStatus.EXPIRED -> "Build Expired"
            BuildStatus.CANCELLED -> "Build Cancelled"
            BuildStatus.IDLE -> "Waiting for ZIP"
        }

        _uiState.update { current ->
            current.copy(
                activeBuildId = job.buildId,
                buildStatus = status,
                stageProgress = job.progress,
                statusHeadline = headline,
                statusDetail = job.message,
                remoteProjectInfo = job.projectInfo ?: current.remoteProjectInfo,
                selectedModule = job.selectedModule ?: current.selectedModule,
                artifact = job.artifact ?: current.artifact,
                errorBanner = if (status == BuildStatus.FAILED || status == BuildStatus.EXPIRED) {
                    job.message
                } else {
                    null
                },
            )
        }

        viewModelScope.launch {
            prefsStore.upsertBuildRecord(
                SavedBuildRecord(
                    buildId = job.buildId,
                    projectName = job.projectInfo?.projectName?.ifBlank { job.originalFilename }
                        ?: job.originalFilename,
                    originalFilename = job.originalFilename,
                    status = status.apiValue,
                    message = job.message,
                    createdAt = job.createdAt,
                    selectedModule = job.selectedModule,
                    apkFilename = job.artifact?.filename,
                    apkSizeBytes = job.artifact?.sizeBytes,
                    packageName = job.artifact?.packageName ?: job.projectInfo?.packageName,
                    versionName = job.artifact?.versionName ?: job.projectInfo?.versionName,
                )
            )
        }
    }

    fun downloadApkToUri(destinationUri: Uri, buildIdOverride: String? = null) {
        val state = _uiState.value
        val targetBuildId = buildIdOverride ?: state.activeBuildId ?: return
        val prefs = state.preferences

        viewModelScope.launch {
            _uiState.update {
                it.copy(
                    isDownloadingApk = true,
                    downloadProgress = 0f,
                    errorBanner = null,
                    infoBanner = "Downloading verified Debug APK...",
                )
            }

            val result = repository.downloadApkToUri(
                backendUrl = prefs.backendUrl,
                apiKey = prefs.apiKey,
                clientId = prefs.clientId,
                buildId = targetBuildId,
                destinationUri = destinationUri,
                onProgress = { p -> _uiState.update { it.copy(downloadProgress = p) } },
            )

            result.onSuccess { dl ->
                _uiState.update {
                    it.copy(
                        isDownloadingApk = false,
                        downloadProgress = 1f,
                        lastSavedApkName = it.artifact?.filename ?: "app-debug.apk",
                        infoBanner = "APK saved and SHA-256 verified (${dl.bytesWritten / 1024} KB).",
                        showInstallGuideDialog = true,
                    )
                }
            }.onFailure { err ->
                _uiState.update {
                    it.copy(
                        isDownloadingApk = false,
                        errorBanner = err.message ?: "APK download failed.",
                        infoBanner = null,
                    )
                }
            }
        }
    }

    fun refreshActiveBuild() {
        val buildId = _uiState.value.activeBuildId ?: return
        val prefs = _uiState.value.preferences
        if (prefs.backendUrl.isBlank()) return

        viewModelScope.launch {
            repository.getBuildStatus(prefs.backendUrl, prefs.apiKey, prefs.clientId, buildId)
                .onSuccess { job ->
                    applyRemoteJob(job)
                    if (BuildStatus.fromApi(job.status).isActiveRemote) {
                        beginPolling(buildId)
                    }
                }
                .onFailure { err ->
                    _uiState.update { it.copy(errorBanner = err.message) }
                }

            repository.getBuildLogs(prefs.backendUrl, prefs.apiKey, prefs.clientId, buildId)
                .onSuccess { logs -> _uiState.update { it.copy(buildLogs = logs.logs) } }
        }
    }

    fun inspectHistoryJob(buildId: String) {
        val prefs = _uiState.value.preferences
        if (prefs.backendUrl.isBlank()) {
            _uiState.update { it.copy(errorBanner = "Configure backend server in Setup to refresh jobs.") }
            return
        }
        _uiState.update { it.copy(activeBuildId = buildId, errorBanner = null) }
        refreshActiveBuild()
    }

    fun deleteBuildJob(buildId: String) {
        val prefs = _uiState.value.preferences
        viewModelScope.launch {
            if (prefs.backendUrl.isNotBlank() && prefs.apiKey.isNotBlank()) {
                repository.deleteBuild(prefs.backendUrl, prefs.apiKey, prefs.clientId, buildId)
            }
            prefsStore.removeBuildRecord(buildId)
            if (_uiState.value.activeBuildId == buildId) {
                poller.stop()
                _uiState.update {
                    it.copy(
                        activeBuildId = null,
                        buildStatus = BuildStatus.IDLE,
                        artifact = null,
                        statusHeadline = "Waiting for ZIP",
                        statusDetail = "",
                        infoBanner = "Build job deleted and temporary files cleaned up.",
                    )
                }
            }
        }
    }

    fun saveServerConfigAndTest(backendUrl: String, apiKey: String) {
        viewModelScope.launch {
            prefsStore.saveServerConfig(backendUrl, apiKey)
            testServerHealth(backendUrl, apiKey)
        }
    }

    fun testServerHealth(
        urlOverride: String? = null,
        keyOverride: String? = null,
    ) {
        val prefs = _uiState.value.preferences
        val url = (urlOverride ?: prefs.backendUrl).trim()
        val key = (keyOverride ?: prefs.apiKey).trim()

        viewModelScope.launch {
            _uiState.update {
                it.copy(isCheckingHealth = true, errorBanner = null, infoBanner = null)
            }
            val result = repository.checkHealth(url, key, prefs.clientId)
            result.onSuccess { health ->
                val authResult = repository.verifyAuth(url, key, prefs.clientId)
                authResult.onSuccess { auth ->
                    _uiState.update {
                        it.copy(
                            isCheckingHealth = false,
                            serverHealth = health,
                            authVerify = auth,
                            infoBanner = if (auth.readyForCloudBuilds) {
                                "All checks passed! Backend authenticated and GitHub Actions cloud runner is ready."
                            } else {
                                "Backend & API key verified, but GitHub Actions env vars (GITHUB_TOKEN / PUBLIC_BASE_URL) still need setup on server."
                            },
                        )
                    }
                }.onFailure { authErr ->
                    _uiState.update {
                        it.copy(
                            isCheckingHealth = false,
                            serverHealth = health,
                            authVerify = null,
                            errorBanner = "Server online, but API Key check failed: ${authErr.message}",
                        )
                    }
                }
            }.onFailure { err ->
                _uiState.update {
                    it.copy(
                        isCheckingHealth = false,
                        serverHealth = null,
                        authVerify = null,
                        errorBanner = err.message ?: "Could not reach backend server.",
                    )
                }
            }
        }
    }

    fun setThemeMode(mode: AppThemeMode) {
        viewModelScope.launch { prefsStore.setThemeMode(mode) }
    }

    fun setLanguage(language: AppLanguage) {
        viewModelScope.launch { prefsStore.setLanguage(language) }
    }

    fun dismissInstallGuide() {
        _uiState.update { it.copy(showInstallGuideDialog = false) }
    }

    fun openInstallGuide() {
        _uiState.update { it.copy(showInstallGuideDialog = true) }
    }

    fun clearBanners() {
        _uiState.update { it.copy(errorBanner = null, infoBanner = null) }
    }

    override fun onCleared() {
        poller.stop()
        super.onCleared()
    }
}
