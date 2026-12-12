package com.example.worker

import com.example.data.BuildJobResponse
import com.example.data.BuildStatus
import com.example.repository.BuildRepository
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

/**
 * Coroutine-based build monitor that polls status and logs with graceful network recovery.
 */
class BuildStatusPoller(
    private val repository: BuildRepository,
) {
    private var pollingJob: Job? = null

    fun startPolling(
        scope: CoroutineScope,
        backendUrl: String,
        apiKey: String,
        clientId: String,
        buildId: String,
        intervalMs: Long = 4000L,
        onStatusUpdate: (BuildJobResponse) -> Unit,
        onLogsUpdate: (List<String>) -> Unit,
        onNetworkWarning: (String) -> Unit,
        onPollingStopped: () -> Unit,
    ) {
        stop()
        pollingJob = scope.launch {
            var consecutiveErrors = 0
            while (isActive) {
                val statusResult = repository.getBuildStatus(backendUrl, apiKey, clientId, buildId)
                statusResult.onSuccess { jobResp ->
                    consecutiveErrors = 0
                    onStatusUpdate(jobResp)

                    repository.getBuildLogs(backendUrl, apiKey, clientId, buildId)
                        .onSuccess { logsResp -> onLogsUpdate(logsResp.logs) }

                    val status = BuildStatus.fromApi(jobResp.status)
                    if (status.isTerminal) {
                        onPollingStopped()
                        return@launch
                    }
                }.onFailure { err ->
                    consecutiveErrors++
                    onNetworkWarning(
                        err.message ?: "Temporary network interruption while checking build status."
                    )
                    if (consecutiveErrors >= 8) {
                        onPollingStopped()
                        return@launch
                    }
                }
                delay(intervalMs)
            }
        }
    }

    fun stop() {
        pollingJob?.cancel()
        pollingJob = null
    }
}
