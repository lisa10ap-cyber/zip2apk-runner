# ZIP2APK Security & Data Retention Policy

## Threat Model & Core Safeguards

Uploaded Android Gradle projects contain executable build scripts (`build.gradle`, `settings.gradle`, `gradlew`). ZIP2APK treats **all uploaded ZIP files as untrusted code**.

### 1. Archive Security (Defense in Depth)
Both the Android client (`LocalZipInspector.kt`) and the FastAPI backend (`zip_processor.py`) plus the cloud runner enforce:
- **ZIP Magic-Byte Verification**: Rejects disguised non-ZIP files.
- **Zip Slip / Path Traversal Protection**: Blocks `..`, absolute paths, drive-qualified paths, null bytes, and verifies every resolved extraction target remains inside its sandbox directory (`is_relative_to`).
- **Symlink Blocking**: Rejects symbolic link entries inside ZIP archives.
- **ZIP Bomb Protection**: Enforces upload size ceiling (50 MB), streaming extracted size ceiling (200 MB), max file count (4,000), and single-entry compression ratio limit (100x).

### 2. Build Isolation & Credential Boundaries
- **Zero Execution on Backend Host**: The FastAPI backend never runs Gradle or user scripts.
- **Ephemeral Cloud Runners**: Compilation runs inside a fresh GitHub-hosted Ubuntu VM with a 20-minute hard timeout, `-Xmx2048m` JVM cap, and `--no-daemon`.
- **Secret Isolation**: `GITHUB_TOKEN` stays strictly on the backend server. The runner receives only a single-job ephemeral `X-Worker-Token` to download the validated ZIP over HTTPS and post status updates.
- **Log Redaction**: `log_sanitizer.py` strips Bearer tokens, `X-API-Key` headers, GitHub tokens (`ghp_`, `github_pat_`), and URL credentials before returning build logs.

### 3. Authentication, Rate Limiting & Isolation
- All protected `/api/v1/*` routes verify `Authorization: Bearer <ZIP2APK_API_KEY>` using constant-time `hmac.compare_digest` and fail closed if the server key is unset.
- Build jobs are bound to a hashed `owner_hash` (`api_key + X-Client-Id`), preventing cross-user access or APK downloads.
- Sliding-window rate limiting protects backend endpoints from abuse.
- Android app sets `android:usesCleartextTraffic="false"` and rejects non-HTTPS backend URLs.

### 4. Data Retention Policy
- Uploaded ZIP archives and compiled Debug APKs are stored ephemerally and automatically deleted after **24 hours** (`ZIP2APK_JOB_TTL_HOURS=24`).
- GitHub Actions APK artifacts expire after **1 day** (`retention-days: 1`).
- Users can immediately delete any build job and its stored files via `DELETE /api/v1/build/{build_id}` or the **History** tab trash button.
- No project source code is committed to any Git repository.

### 5. Release Signing Policy
- Version 1 generates **Debug APKs only**.
- Release signing keys will never be generated silently or placed inside untrusted build workspaces.
