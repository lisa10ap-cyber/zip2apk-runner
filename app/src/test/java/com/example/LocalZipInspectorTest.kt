package com.example

import com.example.data.LocalZipInspector
import com.example.network.Zip2ApkNetworkClient
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

class LocalZipInspectorTest {

    private fun buildZipBytes(entries: Map<String, String>): ByteArray {
        val baos = ByteArrayOutputStream()
        ZipOutputStream(baos).use { zos ->
            entries.forEach { (name, content) ->
                zos.putNextEntry(ZipEntry(name))
                zos.write(content.toByteArray(Charsets.UTF_8))
                zos.closeEntry()
            }
        }
        return baos.toByteArray()
    }

    @Test
    fun validatesKotlinDslAndroidProject() {
        val bytes = buildZipBytes(
            mapOf(
                "MyApp/settings.gradle.kts" to "rootProject.name = \"MyApp\"\ninclude(\":app\")",
                "MyApp/build.gradle.kts" to "// root",
                "MyApp/gradlew" to "#!/bin/sh",
                "MyApp/gradle/wrapper/gradle-wrapper.properties" to "distributionUrl=gradle-8.9-bin.zip",
                "MyApp/app/build.gradle.kts" to "plugins { id(\"com.android.application\") }",
                "MyApp/app/src/main/AndroidManifest.xml" to "<manifest/>",
                "MyApp/app/src/main/java/com/demo/MainActivity.kt" to "class MainActivity",
            )
        )
        val result = LocalZipInspector.inspectStream(
            inputStream = ByteArrayInputStream(bytes),
            displayName = "MyApp.zip",
            knownSizeBytes = bytes.size.toLong(),
        )
        assertTrue(result.isValid)
        assertEquals("MyApp", result.projectRoot)
        assertEquals("kotlin_dsl", result.dslType)
        assertTrue(result.languages.contains("Kotlin"))
        assertEquals(listOf(":app"), result.applicationModules)
        assertTrue(result.hasGradleWrapper)
    }

    @Test
    fun rejectsZipSlipPathTraversal() {
        val bytes = buildZipBytes(mapOf("../../etc/passwd" to "root:x:0:0"))
        val result = LocalZipInspector.inspectStream(
            inputStream = ByteArrayInputStream(bytes),
            displayName = "evil.zip",
            knownSizeBytes = bytes.size.toLong(),
        )
        assertFalse(result.isValid)
        assertTrue(result.errors.first().contains("path traversal", ignoreCase = true))
    }

    @Test
    fun rejectsUnsupportedFlutterArchive() {
        val bytes = buildZipBytes(
            mapOf(
                "flutter_demo/pubspec.yaml" to "name: demo",
                "flutter_demo/lib/main.dart" to "void main() {}",
            )
        )
        val result = LocalZipInspector.inspectStream(
            inputStream = ByteArrayInputStream(bytes),
            displayName = "flutter_demo.zip",
            knownSizeBytes = bytes.size.toLong(),
        )
        assertFalse(result.isValid)
        assertEquals("Flutter", result.unsupportedFramework)
    }

    @Test
    fun enforcesHttpsBackendUrlsOnly() {
        assertNull(Zip2ApkNetworkClient.validateBackendUrl("https://zip2apk.onrender.com"))
        assertNotNull(Zip2ApkNetworkClient.validateBackendUrl("http://insecure.example.com"))
        assertNotNull(Zip2ApkNetworkClient.validateBackendUrl(""))
    }
}
