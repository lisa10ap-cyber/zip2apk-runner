package com.example.network

import com.example.data.AuthVerifyResponse
import com.example.data.BuildJobResponse
import com.example.data.BuildLogsResponse
import com.example.data.DeleteBuildResponse
import com.example.data.HealthResponse
import com.example.data.StartBuildRequestDto
import okhttp3.MultipartBody
import okhttp3.ResponseBody
import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.Multipart
import retrofit2.http.POST
import retrofit2.http.Part
import retrofit2.http.Path
import retrofit2.http.Streaming

interface Zip2ApkApiService {

    @GET("api/v1/health")
    suspend fun getHealth(): Response<HealthResponse>

    @GET("api/v1/auth/verify")
    suspend fun verifyAuth(): Response<AuthVerifyResponse>

    @Multipart
    @POST("api/v1/upload")
    suspend fun uploadZip(
        @Part file: MultipartBody.Part,
    ): Response<BuildJobResponse>

    @POST("api/v1/build")
    suspend fun startBuild(
        @Body request: StartBuildRequestDto,
    ): Response<BuildJobResponse>

    @GET("api/v1/build/{buildId}/status")
    suspend fun getBuildStatus(
        @Path("buildId") buildId: String,
    ): Response<BuildJobResponse>

    @GET("api/v1/build/{buildId}/logs")
    suspend fun getBuildLogs(
        @Path("buildId") buildId: String,
    ): Response<BuildLogsResponse>

    @Streaming
    @GET("api/v1/build/{buildId}/download")
    suspend fun downloadApk(
        @Path("buildId") buildId: String,
    ): Response<ResponseBody>

    @DELETE("api/v1/build/{buildId}")
    suspend fun deleteBuild(
        @Path("buildId") buildId: String,
    ): Response<DeleteBuildResponse>
}
