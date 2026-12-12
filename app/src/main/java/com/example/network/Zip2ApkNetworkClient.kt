package com.example.network

import com.squareup.moshi.Moshi
import okhttp3.HttpUrl.Companion.toHttpUrlOrNull
import okhttp3.Interceptor
import okhttp3.OkHttpClient
import okhttp3.ResponseBody
import org.json.JSONObject
import retrofit2.Retrofit
import retrofit2.converter.moshi.MoshiConverterFactory
import java.util.concurrent.TimeUnit

class ApiException(
    val httpCode: Int,
    val errorCode: String?,
    override val message: String,
) : Exception(message)

object Zip2ApkNetworkClient {

    private val moshi: Moshi = Moshi.Builder().build()

    /**
     * Validates that the backend URL is well-formed and uses HTTPS.
     */
    fun validateBackendUrl(rawUrl: String): String? {
        val trimmed = rawUrl.trim().trimEnd('/')
        if (trimmed.isEmpty()) return "Backend server URL is required. Open Setup to configure it."
        val parsed = trimmed.toHttpUrlOrNull()
            ?: return "Invalid server URL. Example: https://your-zip2apk-server.onrender.com"
        if (parsed.scheme != "https") {
            return "Only HTTPS server URLs are permitted for secure ZIP and APK transfers."
        }
        return null
    }

    fun createService(
        baseUrl: String,
        apiKey: String,
        clientId: String,
    ): Zip2ApkApiService {
        val normalizedBase = baseUrl.trim().trimEnd('/') + "/"
        val authInterceptor = Interceptor { chain ->
            val reqBuilder = chain.request().newBuilder()
                .header("Accept", "application/json")
                .header("User-Agent", "ZIP2APK-Android/1.0")
            if (apiKey.isNotBlank()) {
                reqBuilder.header("Authorization", "Bearer ${apiKey.trim()}")
            }
            if (clientId.isNotBlank()) {
                reqBuilder.header("X-Client-Id", clientId.trim())
            }
            chain.proceed(reqBuilder.build())
        }

        val okHttp = OkHttpClient.Builder()
            .addInterceptor(authInterceptor)
            .connectTimeout(25, TimeUnit.SECONDS)
            .readTimeout(180, TimeUnit.SECONDS)
            .writeTimeout(180, TimeUnit.SECONDS)
            .retryOnConnectionFailure(true)
            .build()

        return Retrofit.Builder()
            .baseUrl(normalizedBase)
            .client(okHttp)
            .addConverterFactory(MoshiConverterFactory.create(moshi))
            .build()
            .create(Zip2ApkApiService::class.java)
    }

    fun parseApiError(httpCode: Int, errorBody: ResponseBody?): ApiException {
        val raw = runCatching { errorBody?.string() }.getOrNull().orEmpty()
        var code: String? = null
        var message: String? = null

        if (raw.isNotBlank()) {
            runCatching {
                val root = JSONObject(raw)
                val detail = root.opt("detail")
                when (detail) {
                    is JSONObject -> {
                        code = detail.optString("code").takeIf { it.isNotBlank() }
                        message = detail.optString("message").takeIf { it.isNotBlank() }
                    }
                    is String -> {
                        message = detail
                    }
                }
            }
        }

        val fallback = when (httpCode) {
            401 -> "Authentication failed. Check your API Key in Setup."
            403 -> "Access denied for this build job."
            404 -> "Build job or endpoint not found on backend."
            410 -> "Build job or APK artifact has expired. Please upload and build again."
            413 -> "ZIP file exceeds the server's 50 MB zero-budget upload limit."
            429 -> "Rate limit or daily/monthly free quota reached. Wait before starting new builds."
            503 -> "Cloud build runner is currently unavailable or not configured on server."
            else -> "Server returned HTTP $httpCode."
        }

        return ApiException(
            httpCode = httpCode,
            errorCode = code,
            message = message ?: fallback,
        )
    }
}
