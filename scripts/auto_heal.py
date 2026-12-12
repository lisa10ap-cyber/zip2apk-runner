#!/usr/bin/env python3
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

MAX_AI_RETRIES = 2
MODELS_LIST = [
    "openai/gpt-4.1-mini",
    "deepseek/DeepSeek-V3-0324",
    "meta/Llama-3.3-70B-Instruct",
]


def log(msg: str) -> None:
    print(f"[AUTO-HEAL] {msg}", flush=True)


def find_project_dir() -> Path:
    cwd = Path.cwd()
    markers = ("build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts")
    if any((cwd / m).exists() for m in markers):
        return cwd
    for child in sorted(cwd.iterdir()):
        if child.is_dir() and not child.name.startswith("."):
            if any((child / m).exists() for m in markers):
                log(f"Found Android project inside subfolder: {child.name}")
                return child
    return cwd


def ensure_debug_keystore(project_dir: Path) -> None:
    keytool = shutil.which("keytool")
    if not keytool and os.environ.get("JAVA_HOME"):
        candidate = Path(os.environ["JAVA_HOME"]) / "bin" / "keytool"
        if candidate.is_file():
            keytool = str(candidate)
    if not keytool:
        log("keytool not found; skipping automatic keystore generation")
        return

    store_pass = "android"
    key_alias = "androiddebugkey"
    key_pass = "android"
    extra_names: set[str] = set()

    for rel in ("app/build.gradle.kts", "app/build.gradle", "build.gradle.kts", "build.gradle"):
        gf = project_dir / rel
        if not gf.is_file():
            continue
        text = gf.read_text(encoding="utf-8", errors="ignore")
        m_sp = re.search(r'storePassword\s*=?\s*["\']([^"\']+)["\']', text)
        m_ka = re.search(r'keyAlias\s*=?\s*["\']([^"\']+)["\']', text)
        m_kp = re.search(r'keyPassword\s*=?\s*["\']([^"\']+)["\']', text)
        if m_sp:
            store_pass = m_sp.group(1)
        if m_ka:
            key_alias = m_ka.group(1)
        if m_kp:
            key_pass = m_kp.group(1)
        for m_sf in re.findall(r'["\']([^"\']*?\.(?:keystore|jks))["\']', text):
            clean_name = Path(m_sf).name
            if clean_name:
                extra_names.add(clean_name)

    targets = [project_dir / "debug.keystore"]
    if (project_dir / "app").is_dir():
        targets.append(project_dir / "app" / "debug.keystore")
    for name in extra_names:
        targets.append(project_dir / name)
        if (project_dir / "app").is_dir():
            targets.append(project_dir / "app" / name)

    seen = set()
    for ks_path in targets:
        resolved = ks_path.resolve()
        if resolved in seen or ks_path.exists():
            continue
        seen.add(resolved)
        ks_path.parent.mkdir(parents=True, exist_ok=True)
        res = subprocess.run(
            [
                keytool,
                "-genkeypair",
                "-noprompt",
                "-keystore",
                str(ks_path),
                "-storepass",
                store_pass,
                "-alias",
                key_alias,
                "-keypass",
                key_pass,
                "-keyalg",
                "RSA",
                "-keysize",
                "2048",
                "-validity",
                "10000",
                "-dname",
                "CN=Android Debug,O=Android,C=US",
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            check=False,
        )
        if res.returncode == 0 and ks_path.exists():
            log(f"Generated missing keystore: {ks_path.relative_to(project_dir)}")


def prepare_environment(project_dir: Path) -> None:
    log("Preparing Android build environment...")

    # 1. Configure local.properties with Android SDK path
    sdk_dir = (
        os.environ.get("ANDROID_HOME")
        or os.environ.get("ANDROID_SDK_ROOT")
        or "/usr/local/lib/android/sdk"
    )
    if os.path.isdir(sdk_dir):
        escaped_sdk = sdk_dir.replace("\\", "\\\\").replace(":", "\\:")
        (project_dir / "local.properties").write_text(
            f"sdk.dir={escaped_sdk}\n", encoding="utf-8"
        )
        log(f"Configured local.properties (sdk.dir={sdk_dir})")

    # 2. Accept Android SDK licenses automatically
    sdkmanager = shutil.which("sdkmanager")
    if not sdkmanager and os.path.isfile(f"{sdk_dir}/cmdline-tools/latest/bin/sdkmanager"):
        sdkmanager = f"{sdk_dir}/cmdline-tools/latest/bin/sdkmanager"
    if sdkmanager:
        subprocess.run(
            f'yes | "{sdkmanager}" --licenses >/dev/null 2>&1 || true',
            shell=True,
            cwd=project_dir,
        )

    # 3. Ensure safe JVM memory & AndroidX settings in gradle.properties
    gp_path = project_dir / "gradle.properties"
    gp_text = gp_path.read_text(encoding="utf-8", errors="ignore") if gp_path.exists() else ""
    additions = []
    if "org.gradle.jvmargs" not in gp_text:
        additions.append("org.gradle.jvmargs=-Xmx2048m -Dfile.encoding=UTF-8")
    if "android.useAndroidX" not in gp_text:
        additions.append("android.useAndroidX=true")
    if additions:
        sep = "\n" if gp_text and not gp_text.endswith("\n") else ""
        gp_path.write_text(gp_text + sep + "\n".join(additions) + "\n", encoding="utf-8")
        log("Updated gradle.properties defaults")

    # 4. Generate missing debug.keystore for signing configs
    ensure_debug_keystore(project_dir)

    # 5. Fix gradlew line endings & execute permissions, or generate wrapper if missing
    gradlew = project_dir / "gradlew"
    wrapper_jar = project_dir / "gradle" / "wrapper" / "gradle-wrapper.jar"
    if gradlew.exists():
        raw = gradlew.read_bytes().replace(b"\r\n", b"\n")
        gradlew.write_bytes(raw)
        gradlew.chmod(gradlew.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        log("Normalized gradlew line endings and permissions")

    if not gradlew.exists() or not wrapper_jar.exists():
        system_gradle = shutil.which("gradle")
        if system_gradle:
            log("Gradle wrapper missing; generating wrapper automatically...")
            subprocess.run(
                [system_gradle, "wrapper", "--gradle-version", "8.7"],
                cwd=project_dir,
                check=False,
            )
            if gradlew.exists():
                gradlew.chmod(gradlew.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def run_gradle_build(project_dir: Path) -> tuple[int, str]:
    task = os.environ.get("GRADLE_TASK", ":app:assembleDebug").strip() or ":app:assembleDebug"
    gradlew = project_dir / "gradlew"
    cmd = (
        ["./gradlew", task, "--no-daemon", "--stacktrace"]
        if gradlew.exists()
        else ["gradle", task, "--no-daemon", "--stacktrace"]
    )
    clean_env = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
    log(f"Running build command: {' '.join(cmd)}")
    proc = subprocess.run(
        cmd,
        cwd=project_dir,
        env=clean_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    )
    output = proc.stdout or ""
    print(output, flush=True)
    return proc.returncode, output


def collect_relevant_files(project_dir: Path, build_output: str) -> dict[str, str]:
    candidates: list[Path] = []
    core_rel = [
        "settings.gradle.kts",
        "settings.gradle",
        "build.gradle.kts",
        "build.gradle",
        "gradle/libs.versions.toml",
        "app/build.gradle.kts",
        "app/build.gradle",
        "app/src/main/AndroidManifest.xml",
    ]
    for rel in core_rel:
        p = project_dir / rel
        if p.is_file():
            candidates.append(p)

    patterns = [
        r"file://([^\s:()]+?\.(?:kt|java|xml|kts|gradle|properties))",
        r"([A-Za-z0-9_./\\-]+\.(?:kt|java|xml|kts|gradle)):\d+",
    ]
    root_resolved = project_dir.resolve()
    for pat in patterns:
        for match in re.findall(pat, build_output):
            m_path = Path(match)
            full = m_path.resolve() if m_path.is_absolute() else (project_dir / m_path).resolve()
            try:
                full.relative_to(root_resolved)
                if full.is_file():
                    candidates.append(full)
            except ValueError:
                pass

    files_map: dict[str, str] = {}
    total_chars = 0
    seen = set()
    for p in candidates:
        rel_str = p.relative_to(project_dir).as_posix()
        if rel_str in seen:
            continue
        seen.add(rel_str)
        content = p.read_text(encoding="utf-8", errors="replace")
        if len(content) > 6500:
            content = content[:6500] + "\n// ... truncated ..."
        if total_chars + len(content) > 14000:
            break
        files_map[rel_str] = content
        total_chars += len(content)
    return files_map


def parse_json_text(raw_text: str) -> dict:
    cleaned = (raw_text or "").strip()
    if not cleaned:
        raise ValueError("Model returned empty content")
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if match:
        cleaned = match.group(0)
    return json.loads(cleaned)


def request_github_models_fix(token: str, build_output: str, files_map: dict[str, str]) -> dict:
    tail_lines = "\n".join(build_output.splitlines()[-90:])
    files_block = "\n\n".join(
        f"=== FILE: {path} ===\n{content}" for path, content in files_map.items()
    )
    prompt = (
        "You are an expert Android and Gradle build engineer. "
        "Fix the Android build error shown below by returning complete, valid replacements "
        "for only the broken files. Output strictly valid JSON with no markdown.\n\n"
        'Schema: {"analysis": "brief root cause", "files": [{"path": "relative/path", "content": "full file content"}]}\n\n'
        f"BUILD ERROR LOG (TAIL):\n{tail_lines}\n\n"
        f"PROJECT FILES:\n{files_block}"
    )

    last_err = None
    for model_id in MODELS_LIST:
        log(f"Requesting open-source AI fix via GitHub Models: {model_id}")
        payload = {
            "model": model_id,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.1,
            "max_tokens": 4096,
        }
        req = urllib.request.Request(
            "https://models.github.ai/inference/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "X-GitHub-Api-Version": "2022-11-28",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=90) as resp:
                raw_resp = resp.read().decode("utf-8", errors="replace")
            if not raw_resp.strip():
                raise ValueError("Empty HTTP 200 response body")
            data = json.loads(raw_resp)
            text = (data.get("choices") or [{}])[0].get("message", {}).get("content", "")
            return parse_json_text(text)
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")[:250]
            last_err = f"HTTP {exc.code}: {err_body}"
            log(f"Model {model_id} failed ({last_err}), trying fallback...")
        except Exception as exc:
            last_err = str(exc)
            log(f"Model {model_id} failed ({last_err}), trying fallback...")

    raise RuntimeError(f"All AI models failed: {last_err}")


def apply_ai_fixes(project_dir: Path, fix_data: dict) -> int:
    analysis = fix_data.get("analysis", "No analysis provided")
    log(f"AI diagnosis: {analysis}")
    root_resolved = project_dir.resolve()
    applied = 0
    for item in fix_data.get("files", []):
        rel = (item.get("path") or "").strip().lstrip("/")
        content = item.get("content")
        if not rel or content is None or ".." in Path(rel).parts:
            continue
        target = (project_dir / rel).resolve()
        try:
            target.relative_to(root_resolved)
        except ValueError:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        log(f"Updated file: {rel}")
        applied += 1
    return applied


def main() -> int:
    project_dir = find_project_dir()
    prepare_environment(project_dir)

    code, output = run_gradle_build(project_dir)
    if code == 0:
        log("Build succeeded on first attempt!")
        return 0

    token = os.environ.get("GITHUB_TOKEN", "").strip()
    if not token:
        log("Build failed and GITHUB_TOKEN is unavailable.")
        return code

    for attempt in range(1, MAX_AI_RETRIES + 1):
        log(f"Starting AI auto-fix attempt {attempt}/{MAX_AI_RETRIES}...")
        files_map = collect_relevant_files(project_dir, output)
        try:
            fix_data = request_github_models_fix(token, output, files_map)
        except Exception as exc:
            log(f"AI request failed: {exc}")
            break

        changed = apply_ai_fixes(project_dir, fix_data)
        if changed == 0:
            log("AI did not return any applicable file changes.")
            break

        code, output = run_gradle_build(project_dir)
        if code == 0:
            log(f"Build succeeded after AI auto-fix attempt {attempt}!")
            return 0

    log("Build still failing after AI auto-fix attempts.")
    return code or 1


if __name__ == "__main__":
    sys.exit(main())
