package com.example.data

import android.content.Context
import android.net.Uri
import android.provider.OpenableColumns
import java.io.BufferedInputStream
import java.io.InputStream
import java.util.zip.ZipInputStream

/**
 * On-device zero-permission SAF ZIP pre-validator.
 * Inspects archive headers and Android Gradle markers before uploading over mobile data.
 */
object LocalZipInspector {

    const val MAX_UPLOAD_BYTES: Long = 50L * 1024L * 1024L
    const val MAX_FILES: Int = 4000

    private val appPluginMarkers = listOf(
        "com.android.application",
        "libs.plugins.android.application",
        "libs.plugins.androidApplication",
    )

    fun queryFileMeta(context: Context, uri: Uri): Pair<String, Long> {
        var name = "project.zip"
        var size = -1L
        context.contentResolver.query(uri, null, null, null, null)?.use { cursor ->
            val nameIdx = cursor.getColumnIndex(OpenableColumns.DISPLAY_NAME)
            val sizeIdx = cursor.getColumnIndex(OpenableColumns.SIZE)
            if (cursor.moveToFirst()) {
                if (nameIdx >= 0) {
                    cursor.getString(nameIdx)?.takeIf { it.isNotBlank() }?.let { name = it }
                }
                if (sizeIdx >= 0 && !cursor.isNull(sizeIdx)) {
                    size = cursor.getLong(sizeIdx)
                }
            }
        }
        return name to size
    }

    fun inspectUri(context: Context, uri: Uri): LocalZipValidationResult {
        val (displayName, queriedSize) = queryFileMeta(context, uri)
        val input = context.contentResolver.openInputStream(uri)
            ?: return invalidResult(
                displayName = displayName,
                size = queriedSize.coerceAtLeast(0L),
                error = "Could not open selected file. Please pick the ZIP file again.",
            )
        return input.use { stream ->
            inspectStream(
                inputStream = stream,
                displayName = displayName,
                knownSizeBytes = queriedSize,
            )
        }
    }

    fun inspectStream(
        inputStream: InputStream,
        displayName: String,
        knownSizeBytes: Long = -1L,
    ): LocalZipValidationResult {
        if (!displayName.lowercase().endsWith(".zip")) {
            return invalidResult(
                displayName = displayName,
                size = knownSizeBytes.coerceAtLeast(0L),
                error = "Only .zip files are supported. Selected: $displayName",
            )
        }
        if (knownSizeBytes == 0L) {
            return invalidResult(
                displayName = displayName,
                size = 0L,
                error = "Selected ZIP file is empty (0 bytes).",
            )
        }
        if (knownSizeBytes > MAX_UPLOAD_BYTES) {
            return invalidResult(
                displayName = displayName,
                size = knownSizeBytes,
                error = "File size (${formatByteSize(knownSizeBytes)}) exceeds the 50 MB zero-budget limit.",
            )
        }

        val buffered = BufferedInputStream(inputStream)
        buffered.mark(8)
        val header = ByteArray(4)
        val readHeader = buffered.read(header)
        buffered.reset()
        val isZipMagic = readHeader == 4 &&
            header[0] == 'P'.code.toByte() &&
            header[1] == 'K'.code.toByte() &&
            (header[2] == 3.toByte() || header[2] == 5.toByte() || header[2] == 7.toByte())

        if (!isZipMagic) {
            return invalidResult(
                displayName = displayName,
                size = knownSizeBytes.coerceAtLeast(0L),
                error = "File is corrupted or not a valid ZIP archive (invalid ZIP header).",
            )
        }

        val entries = mutableListOf<String>()
        val buildFileContents = mutableMapOf<String, String>()
        var fileCount = 0

        try {
            ZipInputStream(buffered).use { zis ->
                while (true) {
                    val entry = zis.nextEntry ?: break
                    val raw = entry.name.replace("\\", "/")
                    if (raw.contains('\u0000') || raw.startsWith("/") || raw.split("/").any { it == ".." }) {
                        return invalidResult(
                            displayName = displayName,
                            size = knownSizeBytes.coerceAtLeast(0L),
                            error = "Security check failed: ZIP contains unsafe path traversal entry '$raw'.",
                        )
                    }
                    if (!entry.isDirectory) {
                        fileCount++
                        if (fileCount > MAX_FILES) {
                            return invalidResult(
                                displayName = displayName,
                                size = knownSizeBytes.coerceAtLeast(0L),
                                error = "ZIP exceeds maximum file count ($MAX_FILES files).",
                            )
                        }
                        if (!raw.startsWith("__MACOSX/") && !raw.endsWith(".DS_Store")) {
                            entries.add(raw)
                            if (raw.endsWith("build.gradle") ||
                                raw.endsWith("build.gradle.kts") ||
                                raw.endsWith("settings.gradle") ||
                                raw.endsWith("settings.gradle.kts")
                            ) {
                                val text = readLimitedUtf8(zis, 128 * 1024)
                                buildFileContents[raw] = text
                            }
                        }
                    }
                    zis.closeEntry()
                }
            }
        } catch (ex: Exception) {
            return invalidResult(
                displayName = displayName,
                size = knownSizeBytes.coerceAtLeast(0L),
                error = "ZIP archive could not be read: ${ex.message ?: "corrupted archive"}",
            )
        }

        if (entries.isEmpty()) {
            return invalidResult(
                displayName = displayName,
                size = knownSizeBytes.coerceAtLeast(0L),
                error = "ZIP archive contains no files.",
            )
        }

        val projectRoot = findProjectRoot(entries)
        val relEntries = entries.mapNotNull { entry ->
            if (projectRoot.isEmpty()) entry
            else if (entry.startsWith("$projectRoot/")) entry.removePrefix("$projectRoot/")
            else null
        }

        val hasSettings = relEntries.any { it == "settings.gradle.kts" || it == "settings.gradle" }
        val hasBuild = relEntries.any { it == "build.gradle.kts" || it == "build.gradle" }
        val hasManifest = relEntries.any { it.endsWith("AndroidManifest.xml") }
        val hasWrapper = relEntries.contains("gradlew") &&
            relEntries.contains("gradle/wrapper/gradle-wrapper.properties")

        val languages = buildList {
            if (relEntries.any { it.endsWith(".kt") }) add("Kotlin")
            if (relEntries.any { it.endsWith(".java") }) add("Java")
        }

        val hasKts = relEntries.any { it.endsWith(".gradle.kts") }
        val hasGroovy = relEntries.any { it.endsWith(".gradle") }
        val dslType = when {
            hasKts && hasGroovy -> "mixed"
            hasKts -> "kotlin_dsl"
            hasGroovy -> "groovy_dsl"
            else -> "unknown"
        }

        val unsupported = detectUnsupportedFramework(entries)
        val errors = mutableListOf<String>()
        val warnings = mutableListOf<String>()

        if (!hasSettings && !hasBuild) {
            if (unsupported != null) {
                errors.add("Unsupported $unsupported project. Version 1 supports native Kotlin/Java Android Gradle projects only.")
            } else {
                errors.add("Missing settings.gradle(.kts) or build.gradle(.kts). Not an Android Gradle project.")
            }
        }
        if (!hasManifest) {
            errors.add("Missing AndroidManifest.xml inside project sources.")
        }

        val appModules = mutableListOf<String>()
        for ((fullPath, content) in buildFileContents) {
            val rel = if (projectRoot.isEmpty()) fullPath
            else if (fullPath.startsWith("$projectRoot/")) fullPath.removePrefix("$projectRoot/")
            else continue
            if ((rel.endsWith("/build.gradle") || rel.endsWith("/build.gradle.kts") ||
                    rel == "build.gradle" || rel == "build.gradle.kts") &&
                appPluginMarkers.any { content.contains(it) }
            ) {
                val modDir = if ("/" in rel) rel.substringBeforeLast("/") else ""
                val modPath = if (modDir.isEmpty()) ":" else ":${modDir.replace("/", ":")}"
                if (modPath !in appModules) appModules.add(modPath)
            }
        }

        if (appModules.isEmpty() && errors.isEmpty()) {
            errors.add("No Android application module (com.android.application) found.")
        }
        if (!hasWrapper && errors.isEmpty()) {
            warnings.add("Gradle wrapper (gradlew) missing; cloud worker will use system Gradle.")
        }

        val fallbackName = displayName.removeSuffix(".zip").ifBlank { "AndroidProject" }
        val projectName = projectRoot.substringAfterLast("/").ifBlank { fallbackName }

        return LocalZipValidationResult(
            isValid = errors.isEmpty(),
            displayName = displayName,
            fileSizeBytes = knownSizeBytes.coerceAtLeast(0L),
            projectName = projectName,
            projectRoot = projectRoot,
            dslType = dslType,
            languages = languages,
            applicationModules = appModules,
            hasGradleWrapper = hasWrapper,
            fileCount = fileCount,
            warnings = warnings,
            errors = errors,
            unsupportedFramework = if (errors.isNotEmpty()) unsupported else null,
        )
    }

    private fun findProjectRoot(entries: List<String>): String {
        val settingsParents = entries
            .filter {
                val base = it.substringAfterLast("/")
                base == "settings.gradle" || base == "settings.gradle.kts"
            }
            .map { if ("/" in it) it.substringBeforeLast("/") else "" }
            .sortedWith(compareBy({ if (it.isEmpty()) 0 else it.count { ch -> ch == '/' } + 1 }, { it.length }))
        if (settingsParents.isNotEmpty()) return settingsParents.first()

        val buildParents = entries
            .filter {
                val base = it.substringAfterLast("/")
                base == "build.gradle" || base == "build.gradle.kts"
            }
            .map { if ("/" in it) it.substringBeforeLast("/") else "" }
            .sortedWith(compareBy({ if (it.isEmpty()) 0 else it.count { ch -> ch == '/' } + 1 }, { it.length }))
        return buildParents.firstOrNull() ?: ""
    }

    private fun detectUnsupportedFramework(entries: List<String>): String? {
        val baseNames = entries.map { it.substringAfterLast("/") }.toSet()
        val hasGradle = entries.any { it.endsWith(".gradle") || it.endsWith(".gradle.kts") }
        return when {
            "pubspec.yaml" in baseNames && entries.any { it.endsWith(".dart") } -> "Flutter"
            "package.json" in baseNames && entries.any { it.endsWith(".tsx") || it.endsWith(".jsx") } -> "React Native"
            "buildozer.spec" in baseNames || (entries.any { it.endsWith(".py") } && !hasGradle) -> "Python"
            "index.html" in baseNames && !hasGradle -> "Web (HTML/CSS/JS)"
            else -> null
        }
    }

    private fun readLimitedUtf8(stream: InputStream, maxBytes: Int): String {
        val buffer = ByteArray(4096)
        val out = java.io.ByteArrayOutputStream()
        var total = 0
        while (total < maxBytes) {
            val read = stream.read(buffer, 0, minOf(buffer.size, maxBytes - total))
            if (read <= 0) break
            out.write(buffer, 0, read)
            total += read
        }
        return out.toString(Charsets.UTF_8.name())
    }

    private fun invalidResult(displayName: String, size: Long, error: String) =
        LocalZipValidationResult(
            isValid = false,
            displayName = displayName,
            fileSizeBytes = size,
            projectName = displayName.removeSuffix(".zip"),
            projectRoot = "",
            dslType = "unknown",
            languages = emptyList(),
            applicationModules = emptyList(),
            hasGradleWrapper = false,
            fileCount = 0,
            warnings = emptyList(),
            errors = listOf(error),
        )
}
