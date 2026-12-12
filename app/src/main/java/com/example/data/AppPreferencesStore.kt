package com.example.data

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import com.example.ui.theme.AppThemeMode
import com.squareup.moshi.Moshi
import com.squareup.moshi.Types
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import java.util.UUID

private val Context.zip2ApkDataStore: DataStore<Preferences> by preferencesDataStore(
    name = "zip2apk_settings"
)

data class AppPreferences(
    val backendUrl: String = "",
    val apiKey: String = "",
    val clientId: String = "",
    val themeMode: AppThemeMode = AppThemeMode.DARK,
    val language: AppLanguage = AppLanguage.BILINGUAL,
    val buildHistory: List<SavedBuildRecord> = emptyList(),
)

class AppPreferencesStore(private val context: Context) {

    private val moshi = Moshi.Builder().build()
    private val historyType = Types.newParameterizedType(List::class.java, SavedBuildRecord::class.java)
    private val historyAdapter = moshi.adapter<List<SavedBuildRecord>>(historyType)

    private object Keys {
        val BACKEND_URL = stringPreferencesKey("backend_url")
        val API_KEY = stringPreferencesKey("api_key")
        val CLIENT_ID = stringPreferencesKey("client_id")
        val THEME_MODE = stringPreferencesKey("theme_mode")
        val LANGUAGE = stringPreferencesKey("language")
        val BUILD_HISTORY = stringPreferencesKey("build_history_json")
    }

    val preferencesFlow: Flow<AppPreferences> = context.zip2ApkDataStore.data.map { prefs ->
        val rawHistory = prefs[Keys.BUILD_HISTORY].orEmpty()
        val parsedHistory = runCatching {
            if (rawHistory.isBlank()) emptyList() else historyAdapter.fromJson(rawHistory).orEmpty()
        }.getOrDefault(emptyList())

        AppPreferences(
            backendUrl = prefs[Keys.BACKEND_URL].orEmpty(),
            apiKey = prefs[Keys.API_KEY].orEmpty(),
            clientId = prefs[Keys.CLIENT_ID].orEmpty(),
            themeMode = runCatching {
                AppThemeMode.valueOf(prefs[Keys.THEME_MODE] ?: AppThemeMode.DARK.name)
            }.getOrDefault(AppThemeMode.DARK),
            language = runCatching {
                AppLanguage.valueOf(prefs[Keys.LANGUAGE] ?: AppLanguage.BILINGUAL.name)
            }.getOrDefault(AppLanguage.BILINGUAL),
            buildHistory = parsedHistory,
        )
    }

    suspend fun ensureClientId(): String {
        val existing = context.zip2ApkDataStore.data.first()[Keys.CLIENT_ID]
        if (!existing.isNullOrBlank()) return existing
        val generated = UUID.randomUUID().toString()
        context.zip2ApkDataStore.edit { it[Keys.CLIENT_ID] = generated }
        return generated
    }

    suspend fun saveServerConfig(backendUrl: String, apiKey: String) {
        context.zip2ApkDataStore.edit { prefs ->
            prefs[Keys.BACKEND_URL] = backendUrl.trim().trimEnd('/')
            prefs[Keys.API_KEY] = apiKey.trim()
        }
    }

    suspend fun setThemeMode(mode: AppThemeMode) {
        context.zip2ApkDataStore.edit { it[Keys.THEME_MODE] = mode.name }
    }

    suspend fun setLanguage(language: AppLanguage) {
        context.zip2ApkDataStore.edit { it[Keys.LANGUAGE] = language.name }
    }

    suspend fun upsertBuildRecord(record: SavedBuildRecord) {
        context.zip2ApkDataStore.edit { prefs ->
            val current = runCatching {
                val raw = prefs[Keys.BUILD_HISTORY].orEmpty()
                if (raw.isBlank()) emptyList() else historyAdapter.fromJson(raw).orEmpty()
            }.getOrDefault(emptyList())
            val updated = listOf(record) + current.filterNot { it.buildId == record.buildId }
            prefs[Keys.BUILD_HISTORY] = historyAdapter.toJson(updated.take(25))
        }
    }

    suspend fun removeBuildRecord(buildId: String) {
        context.zip2ApkDataStore.edit { prefs ->
            val current = runCatching {
                val raw = prefs[Keys.BUILD_HISTORY].orEmpty()
                if (raw.isBlank()) emptyList() else historyAdapter.fromJson(raw).orEmpty()
            }.getOrDefault(emptyList())
            prefs[Keys.BUILD_HISTORY] = historyAdapter.toJson(current.filterNot { it.buildId == buildId })
        }
    }
}
