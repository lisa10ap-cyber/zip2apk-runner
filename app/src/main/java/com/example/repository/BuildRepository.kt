package com.example.repository

import android.content.Context
import android.net.Uri
import com.example.data.AuthVerifyResponse
import com.example.data.BuildJobResponse
import com.example.data.BuildLogsResponse
import com.example.data.HealthResponse
import com.example.data.LocalZipInspector
import com.example.data.LocalZipValidationResult
import com.example.data.StartBuildRequestDto
import com.example.network.ApiException
import com.example.network.Zip2ApkApiService
import com.example.network.Zip2ApkNetworkClient
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.RequestBody
import okio.BufferedSink
import java.io.IOException
import java.security.MessageDigest

data class DownloadedApkResult(
    val bytesWritten: Long,
    val sha256: String,
    val expectedSha256: String?,
    val checksumMatched: Boolean,
)

class BuildRepository(
    private val context: Context,
) {
    private fun requireService(
        backendUrl: String,
        apiKey: String,
        clientId: String,
    ): Zip2ApkApiService {
        val urlError = Zip2ApkNetworkClient.validateBackendUrl(backendUrl)
        if (urlError != null) {
            throw ApiException(0, "INVALID_BACKEND_URL", urlError)
        }
        return Zip2ApkNetworkClient.createService(backendUrl, apiKey, clientId)
    }

    suspend fun inspectLocalZip(uri: Uri): LocalZipValidationResult = withContext(Dispatchers.IO) {
        LocalZipInspector.inspectUri(context, uri)
    }

    suspend fun checkHealth(
        backendUrl: String,
        apiKey: String,
        clientId: String,
    ): Result<HealthResponse> = withContext(Dispatchers.IO) {
        runCatching {
            val service = requireService(backendUrl, apiKey, clientId)
            val response = service.getHealth()
            if (response.isSuccessful && response.body() != null) {
                response.body()!!
            } else {
                throw Zip2ApkNetworkClient.parseApiError(response.code(), response.errorBody())
            }
        }
    }

    suspend fun verifyAuth(
        backendUrl: String,
        apiKey: String,
        clientId: String,
    ): Result<AuthVerifyResponse> = withContext(Dispatchers.IO) {
        runCatching {
            val service = requireService(backendUrl, apiKey, clientId)
            val response = service.verifyAuth()
            if (response.isSuccessful && response.body() != null) {
                response.body()!!
            } else {
                throw Zip2ApkNetworkClient.parseApiError(response.code(), response.errorBody())
            }
        }
    }

    suspend fun uploadZip(
        backendUrl: String,
        apiKey: String,
        clientId: String,
        zipUri: Uri,
        displayName: String,
        fileSizeBytes: Long,
        onProgress: (Float) -> Unit,
    ): Result<BuildJobResponse> = withContext(Dispatchers.IO) {
        runCatching {
            val service = requireService(backendUrl, apiKey, clientId)
            val requestBody = ContentUriProgressRequestBody(
                context = context,
                uri = zipUri,
                contentType = "application/zip".toMediaType(),
                knownLength = fileSizeBytes,
                onProgress = onProgress,
            )
            val part = MultipartBody.Part.createFormData("file", displayName, requestBody)
            val response = service.uploadZip(part)
            if (response.isSuccessful && response.body() != null) {
                response.body()!!
            } else {
                throw Zip2ApkNetworkClient.parseApiError(response.code(), response.errorBody())
            }
        }
    }

    suspend fun startBuild(
        backendUrl: String,
        apiKey: String,
        clientId: String,
        buildId: String,
        module: String?,
    ): Result<BuildJobResponse> = withContext(Dispatchers.IO) {
        runCatching {
            val service = requireService(backendUrl, apiKey, clientId)
            val response = service.startBuild(
                StartBuildRequestDto(
                    buildId = buildId,
                    module = module,
                    buildVariant = "debug",
                )
            )
            if (response.isSuccessful && response.body() != null) {
                response.body()!!
            } else {
                throw Zip2ApkNetworkClient.parseApiError(response.code(), response.errorBody())
            }
        }
    }

    suspend fun getBuildStatus(
        backendUrl: String,
        apiKey: String,
        clientId: String,
        buildId: String,
    ): Result<BuildJobResponse> = withContext(Dispatchers.IO) {
        runCatching {
            val service = requireService(backendUrl, apiKey, clientId)
            val response = service.getBuildStatus(buildId)
            if (response.isSuccessful && response.body() != null) {
                response.body()!!
            } else {
                throw Zip2ApkNetworkClient.parseApiError(response.code(), response.errorBody())
            }
        }
    }

    suspend fun getBuildLogs(
        backendUrl: String,
        apiKey: String,
        clientId: String,
        buildId: String,
    ): Result<BuildLogsResponse> = withContext(Dispatchers.IO) {
        runCatching {
            val service = requireService(backendUrl, apiKey, clientId)
            val response = service.getBuildLogs(buildId)
            if (response.isSuccessful && response.body() != null) {
                response.body()!!
            } else {
                throw Zip2ApkNetworkClient.parseApiError(response.code(), response.errorBody())
            }
        }
    }

    suspend fun downloadApkToUri(
        backendUrl: String,
        apiKey: String,
        clientId: String,
        buildId: String,
        destinationUri: Uri,
        onProgress: (Float) -> Unit,
    ): Result<DownloadedApkResult> = withContext(Dispatchers.IO) {
        runCatching {
            val service = requireService(backendUrl, apiKey, clientId)
            val response = service.downloadApk(buildId)
            if (!response.isSuccessful || response.body() == null) {
                throw Zip2ApkNetworkClient.parseApiError(response.code(), response.errorBody())
            }

            val expectedSha = response.headers()["X-APK-SHA256"]
            val body = response.body()!!
            val totalLength = body.contentLength()
            val digest = MessageDigest.getInstance("SHA-256")
            var written = 0L

            val outputStream = context.contentResolver.openOutputStream(destinationUri)
                ?: throw IOException("Unable to write to the selected storage location.")

            body.byteStream().use { input ->
                outputStream.use { output ->
                    val buffer = ByteArray(16 * 1024)
                    while (true) {
                        val read = input.read(buffer)
                        if (read == -1) break
                        output.write(buffer, 0, read)
                        digest.update(buffer, 0, read)
                        written += read
                        if (totalLength > 0L) {
                            onProgress((written.toFloat() / totalLength.toFloat()).coerceIn(0f, 1f))
                        }
                    }
                    output.flush()
                }
            }

            val actualSha = digest.digest().joinToString("") { "%02x".format(it) }
            val matched = expectedSha == null || expectedSha.equals(actualSha, ignoreCase = true)
            if (!matched) {
                throw IOException("Downloaded APK checksum mismatch. File may have been corrupted in transit.")
            }

            onProgress(1f)
            DownloadedApkResult(
                bytesWritten = written,
                sha256 = actualSha,
                expectedSha256 = expectedSha,
                checksumMatched = matched,
            )
        }
    }

    suspend fun deleteBuild(
        backendUrl: String,
        apiKey: String,
        clientId: String,
        buildId: String,
    ): Result<Boolean> = withContext(Dispatchers.IO) {
        runCatching {
            val service = requireService(backendUrl, apiKey, clientId)
            val response = service.deleteBuild(buildId)
            if (response.isSuccessful) {
                true
            } else {
                throw Zip2ApkNetworkClient.parseApiError(response.code(), response.errorBody())
            }
        }
    }
}

private class ContentUriProgressRequestBody(
    private val context: Context,
    private val uri: Uri,
    private val contentType: MediaType,
    private val knownLength: Long,
    private val onProgress: (Float) -> Unit,
) : RequestBody() {

    override fun contentType(): MediaType = contentType

    override fun contentLength(): Long = if (knownLength > 0L) knownLength else -1L

    override fun writeTo(sink: BufferedSink) {
        val stream = context.contentResolver.openInputStream(uri)
            ?: throw IOException("Could not open ZIP file for upload.")
        stream.use { input ->
            val buffer = ByteArray(16 * 1024)
            var uploaded = 0L
            while (true) {
                val read = input.read(buffer)
                if (read == -1) break
                sink.write(buffer, 0, read)
                uploaded += read
                if (knownLength > 0L) {
                    onProgress((uploaded.toFloat() / knownLength.toFloat()).coerceIn(0f, 1f))
                }
            }
        }
    }
}
