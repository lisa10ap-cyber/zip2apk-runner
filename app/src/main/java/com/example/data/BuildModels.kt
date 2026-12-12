package com.example.data

import com.squareup.moshi.Json
import com.squareup.moshi.JsonClass

enum class BuildStatus(val apiValue: String) {
    IDLE("IDLE"),
    UPLOADING("UPLOADING"),
    VALIDATING("VALIDATING"),
    QUEUED("QUEUED"),
    BUILDING("BUILDING"),
    SUCCESS("SUCCESS"),
    FAILED("FAILED"),
    EXPIRED("EXPIRED"),
    CANCELLED("CANCELLED");

    val isTerminal: Boolean
        get() = this == SUCCESS || this == FAILED || this == EXPIRED || this == CANCELLED

    val isActiveRemote: Boolean
        get() = this == QUEUED || this == BUILDING

    companion object {
        fun fromApi(raw: String?): BuildStatus {
            return entries.firstOrNull { it.apiValue.equals(raw, ignoreCase = true) } ?: FAILED
        }
    }
}

enum class AppLanguage {
    BILINGUAL,
    ENGLISH,
    BENGALI,
}

@JsonClass(generateAdapter = true)
data class DetectedProjectInfoDto(
    @Json(name = "is_valid_android") val isValidAndroid: Boolean = false,
    @Json(name = "project_root") val projectRoot: String = "",
    @Json(name = "project_name") val projectName: String = "",
    @Json(name = "dsl_type") val dslType: String = "unknown",
    @Json(name = "languages") val languages: List<String> = emptyList(),
    @Json(name = "application_modules") val applicationModules: List<String> = emptyList(),
    @Json(name = "selected_module") val selectedModule: String? = null,
    @Json(name = "recommended_task") val recommendedTask: String? = null,
    @Json(name = "has_gradle_wrapper") val hasGradleWrapper: Boolean = false,
    @Json(name = "gradle_version") val gradleVersion: String? = null,
    @Json(name = "recommended_jdk") val recommendedJdk: Int = 17,
    @Json(name = "is_multi_module") val isMultiModule: Boolean = false,
    @Json(name = "package_name") val packageName: String? = null,
    @Json(name = "version_name") val versionName: String? = null,
    @Json(name = "min_sdk") val minSdk: Int? = null,
    @Json(name = "compile_sdk") val compileSdk: Int? = null,
    @Json(name = "file_count") val fileCount: Int = 0,
    @Json(name = "total_uncompressed_bytes") val totalUncompressedBytes: Long = 0L,
    @Json(name = "warnings") val warnings: List<String> = emptyList(),
    @Json(name = "errors") val errors: List<String> = emptyList(),
    @Json(name = "unsupported_framework") val unsupportedFramework: String? = null,
)

@JsonClass(generateAdapter = true)
data class ApkArtifactDto(
    @Json(name = "filename") val filename: String,
    @Json(name = "size_bytes") val sizeBytes: Long,
    @Json(name = "sha256") val sha256: String,
    @Json(name = "package_name") val packageName: String? = null,
    @Json(name = "version_name") val versionName: String? = null,
    @Json(name = "build_timestamp") val buildTimestamp: String = "",
)

@JsonClass(generateAdapter = true)
data class BuildJobResponse(
    @Json(name = "build_id") val buildId: String,
    @Json(name = "status") val status: String,
    @Json(name = "progress") val progress: Int = 0,
    @Json(name = "message") val message: String = "",
    @Json(name = "original_filename") val originalFilename: String = "",
    @Json(name = "upload_size_bytes") val uploadSizeBytes: Long = 0L,
    @Json(name = "selected_module") val selectedModule: String? = null,
    @Json(name = "gradle_task") val gradleTask: String? = null,
    @Json(name = "build_variant") val buildVariant: String = "debug",
    @Json(name = "created_at") val createdAt: String = "",
    @Json(name = "updated_at") val updatedAt: String = "",
    @Json(name = "expires_at") val expiresAt: String = "",
    @Json(name = "error_code") val errorCode: String? = null,
    @Json(name = "project_info") val projectInfo: DetectedProjectInfoDto? = null,
    @Json(name = "artifact") val artifact: ApkArtifactDto? = null,
)

@JsonClass(generateAdapter = true)
data class StartBuildRequestDto(
    @Json(name = "build_id") val buildId: String,
    @Json(name = "module") val module: String? = null,
    @Json(name = "build_variant") val buildVariant: String = "debug",
)

@JsonClass(generateAdapter = true)
data class BuildLogsResponse(
    @Json(name = "build_id") val buildId: String,
    @Json(name = "status") val status: String,
    @Json(name = "line_count") val lineCount: Int = 0,
    @Json(name = "logs") val logs: List<String> = emptyList(),
)

@JsonClass(generateAdapter = true)
data class DeleteBuildResponse(
    @Json(name = "build_id") val buildId: String,
    @Json(name = "deleted") val deleted: Boolean,
)

@JsonClass(generateAdapter = true)
data class QuotaInfoDto(
    @Json(name = "active_builds") val activeBuilds: Int = 0,
    @Json(name = "max_concurrent_builds") val maxConcurrentBuilds: Int = 2,
    @Json(name = "daily_builds_used") val dailyBuildsUsed: Int = 0,
    @Json(name = "daily_build_limit") val dailyBuildLimit: Int = 20,
    @Json(name = "monthly_minutes_estimated") val monthlyMinutesEstimated: Int = 0,
    @Json(name = "monthly_minutes_limit") val monthlyMinutesLimit: Int = 1800,
    @Json(name = "remaining_daily_builds") val remainingDailyBuilds: Int = 20,
    @Json(name = "remaining_monthly_minutes") val remainingMonthlyMinutes: Int = 1800,
)

@JsonClass(generateAdapter = true)
data class ServerLimitsDto(
    @Json(name = "max_upload_mb") val maxUploadMb: Int = 50,
    @Json(name = "max_extracted_mb") val maxExtractedMb: Int = 200,
    @Json(name = "max_files") val maxFiles: Int = 4000,
    @Json(name = "job_ttl_hours") val jobTtlHours: Int = 24,
)

@JsonClass(generateAdapter = true)
data class HealthResponse(
    @Json(name = "status") val status: String = "unknown",
    @Json(name = "service") val service: String = "ZIP2APK Backend",
    @Json(name = "version") val version: String = "1.0.0",
    @Json(name = "github_runner_configured") val githubRunnerConfigured: Boolean = false,
    @Json(name = "release_builds_enabled") val releaseBuildsEnabled: Boolean = false,
    @Json(name = "quota") val quota: QuotaInfoDto? = null,
    @Json(name = "limits") val limits: ServerLimitsDto? = null,
)

@JsonClass(generateAdapter = true)
data class AuthVerifyResponse(
    @Json(name = "authenticated") val authenticated: Boolean = false,
    @Json(name = "owner_scope") val ownerScope: String = "",
    @Json(name = "github_runner_configured") val githubRunnerConfigured: Boolean = false,
    @Json(name = "public_url_configured") val publicUrlConfigured: Boolean = false,
    @Json(name = "ready_for_cloud_builds") val readyForCloudBuilds: Boolean = false,
    @Json(name = "quota") val quota: QuotaInfoDto? = null,
)

@JsonClass(generateAdapter = true)
data class SavedBuildRecord(
    val buildId: String,
    val projectName: String,
    val originalFilename: String,
    val status: String,
    val message: String,
    val createdAt: String,
    val selectedModule: String? = null,
    val apkFilename: String? = null,
    val apkSizeBytes: Long? = null,
    val packageName: String? = null,
    val versionName: String? = null,
)

data class LocalZipValidationResult(
    val isValid: Boolean,
    val displayName: String,
    val fileSizeBytes: Long,
    val projectName: String,
    val projectRoot: String,
    val dslType: String,
    val languages: List<String>,
    val applicationModules: List<String>,
    val hasGradleWrapper: Boolean,
    val fileCount: Int,
    val warnings: List<String>,
    val errors: List<String>,
    val unsupportedFramework: String? = null,
)

fun formatByteSize(bytes: Long): String {
    if (bytes <= 0L) return "0 B"
    val kb = 1024.0
    val mb = kb * 1024.0
    return when {
        bytes >= mb -> String.format("%.2f MB", bytes / mb)
        bytes >= kb -> String.format("%.1f KB", bytes / kb)
        else -> "$bytes B"
    }
}
