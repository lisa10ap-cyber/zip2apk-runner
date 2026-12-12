# ZIP2APK — Zero-Budget Automatic Android Project ZIP to APK Builder

ZIP2APK converts a supported **native Kotlin or Java Android Gradle project `.zip`** into a real, verified **Debug APK** without needing Android Studio, Java, or Gradle installed on your device.

> **Version 1 Scope**: Native Android Gradle projects (Kotlin, Java, Kotlin DSL, Groovy DSL, single & multi-module). Flutter, React Native, Python, and Web projects are detected and rejected with a clear explanation rather than producing fake builds.

---

## System Architecture

1. **Android Mobile App (`/app`)**: Kotlin + Jetpack Compose + Material 3, zero-permission Storage Access Framework (SAF) ZIP picker & APK saver, on-device ZIP pre-validation, HTTPS Retrofit client, live build polling, terminal log viewer, and bilingual English + Bengali labels.
2. **FastAPI Backend (`/backend`)**: Validates ZIP integrity, blocks Zip Slip / symlinks / ZIP bombs, detects Android Gradle project root, application modules, and JDK compatibility, enforces zero-budget quotas and rate limits, dispatches builds to GitHub Actions, and streams verified APKs.
3. **Cloud Build Worker (`/.github/workflows/android-build.yml`)**: Ephemeral Ubuntu GitHub-hosted runner with OpenJDK (11/17/21) and Android SDK. Compiles untrusted user code in `/tmp/zip2apk_workspace` isolated from repository secrets, validates the output APK, and publishes a 1-day artifact.

---

## REST API Endpoints

| Method | Endpoint | Auth | Purpose |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/health` | Public | Server health, runner status, and free-tier quota snapshot |
| `POST` | `/api/v1/upload` | Bearer / `X-API-Key` | Upload & validate Android project `.zip` |
| `POST` | `/api/v1/build` | Bearer / `X-API-Key` | Dispatch isolated Debug APK Gradle build |
| `GET` | `/api/v1/build/{build_id}/status` | Bearer / `X-API-Key` | Poll build job state & artifact metadata |
| `GET` | `/api/v1/build/{build_id}/logs` | Bearer / `X-API-Key` | Retrieve secret-redacted Gradle build logs |
| `GET` | `/api/v1/build/{build_id}/download` | Bearer / `X-API-Key` | Stream SHA-256 verified Debug `.apk` |
| `DELETE` | `/api/v1/build/{build_id}` | Bearer / `X-API-Key` | Cancel job and delete temporary data |

---

## Mobile-Only Zero-Budget Setup Guide (Android Chrome Only — No Computer Required)

### Step 1: Put ZIP2APK on GitHub (Free Account)
1. Open **Chrome** on your Android phone and go to `https://github.com`.
2. Sign in (or tap **Sign up** for a free GitHub account).
3. Tap the **`+`** button at top-right → **New repository**.
4. Name it `zip2apk-runner` (keep it **Public** for unlimited public GitHub Actions minutes, or **Private** within the 2,000 free minutes/month quota) and tap **Create repository**.
5. Upload/push this repository's files (including `.github/workflows/android-build.yml`, `.github/workflows/backend-tests.yml`, and `backend/`).

### Step 2: Create a Least-Privilege GitHub Token
1. In Chrome, open `https://github.com/settings/personal-access-tokens/new`.
2. Give it a name like `zip2apk-backend`.
3. Under **Repository access**, select **Only select repositories** → choose `zip2apk-runner`.
4. Under **Repository permissions**, set **Actions** to **Read and write** (leave everything else as No access).
5. Tap **Generate token** and copy it safely (never paste tokens into source code or chat).

### Step 3: Deploy the FastAPI Backend on a Free HTTPS Host
You can deploy `/backend` (using `/backend/Dockerfile`) for **$0** on free-tier container platforms (verify current free-tier terms before deploying, and never enter billing info unless you choose to):
- **Render Free Web Service** (`https://render.com`): Connect your GitHub repo, set Root Directory = `backend`, Runtime = `Docker`.
- **Koyeb Free Tier** (`https://app.koyeb.com`) or **GitHub Codespaces** (for personal testing within free monthly hours).

Add these environment variables in your host's dashboard (see `.env.example`):
- `ZIP2APK_API_KEY`: Create a strong random password/key for your Android app.
- `ZIP2APK_PUBLIC_BASE_URL`: Your deployed HTTPS URL (e.g. `https://zip2apk-api.onrender.com`).
- `GITHUB_TOKEN`: The fine-grained GitHub token from Step 2.
- `GITHUB_REPO_OWNER`: Your GitHub username.
- `GITHUB_REPO_NAME`: `zip2apk-runner`.

Verify deployment by opening `https://<your-host>/api/v1/health` in Chrome — you should see `"status": "ok"` and `"github_runner_configured": true`.

### Step 4: Connect the ZIP2APK Android App
1. Open **ZIP2APK** on your Android phone.
2. Tap the **Setup** tab at the bottom.
3. Enter your **HTTPS Backend URL** and **API Key** (`ZIP2APK_API_KEY`).
4. Tap **Save & Test Connection**.
5. Go to **Builder**, tap **Choose ZIP File**, select `sample_projects/hello_zip2apk.zip` (or your own Android Gradle ZIP), tap **BUILD APK**, and tap **DOWNLOAD APK** once finished.

---

## Free-Tier Safeguards & Honest Limitations

- **GitHub Actions Free Tier**: Private repos include 2,000 Linux runner minutes/month and 500 MB artifact storage (subject to GitHub's current terms). ZIP2APK defaults to `ZIP2APK_MONTHLY_BUILD_MINUTES_LIMIT=1800`, `ZIP2APK_DAILY_BUILD_LIMIT=20`, `ZIP2APK_MAX_CONCURRENT_BUILDS=2`, and 1-day artifact retention so builds pause safely before incurring charges.
- **Upload Limits**: Default 50 MB ZIP upload, 200 MB extracted limit, 4,000 files max, 20-minute build timeout, 24-hour automatic job cleanup.
- **APK Installation**: Android does not allow silent app installation. After saving the `.apk` to Downloads, open it in your phone's Files app and grant "Allow from this source" when Android prompts you.
- **Release APKs**: Disabled in Version 1 to protect your private signing keystore. Never upload a release keystore into untrusted build workspaces; losing a release keystore prevents updating your app identity on Google Play.
