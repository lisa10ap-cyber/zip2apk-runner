plugins {
    id("com.android.application")
}

android {
    namespace = "com.zip2apk.sample"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.zip2apk.sample"
        minSdk = 24
        targetSdk = 36
        versionCode = 1
        versionName = "1.0.0"
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_11
        targetCompatibility = JavaVersion.VERSION_11
    }
}
