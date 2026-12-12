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

MAX_AI_RETRIES = 3
OPEN_SOURCE_MODELS = [
    "deepseek/DeepSeek-V3-0324",
    "mistral-ai/Codestral-2501",
    "meta/Llama-3.3-70B-Instruct",
]

SYSTEM_INSTRUCTION = """You are an autonomous Android & Gradle Build Repair Agent.
Your mission is to diagnose ANY build, signing, configuration, resource, manifest, or Kotlin/Java code failure, completely repair all broken files, and proactively prepare the project files so ALL subsequent build and packaging stages succeed cleanly without cascading errors.

CORE OPERATING RULES:
1. COMPLETE FILE REPLACEMENTS: Always return the FULL, valid content of every file you modify or create. Never use placeholders, "// ... rest of file ...", or partial diffs.
2. SIGNING & KEYSTORE READINESS: If any signing or keystore error occurs (e.g., validateSigningDebug, missing debug.keystore, missing alias, wrong password), update signingConfigs in app/build.gradle(.kts) so debug builds use a valid local keystore (storeFile = file("debug.keystore"), storePassword = "android", keyAlias = "androiddebugkey", keyPassword = "android") AND/OR include a keytool command in "commands" to generate it.
3. GRADLE, SDK & DEPENDENCY READINESS: Fix missing repositories (google(), mavenCentral()), plugin/AGP/Kotlin incompatibilities, missing namespace, compileSdk/minSdk mismatches, or JVM memory flags in settings.gradle(.kts), build.gradle(.kts), gradle/libs.versions.toml, and gradle.properties.
4. CODE, MANIFEST & RESOURCE READINESS: Fix Kotlin/Java syntax errors, unresolved references, missing imports, Compose/AndroidX API mismatches, AndroidManifest.xml merger errors (such as missing android:exported), and missing XML resources.
5. PROACTIVE NEXT-STEP PREPARATION: Inspect the provided project tree and configuration files to eliminate predictable follow-up blockers in the next stage (such as packaging, signing, or resource merging) before the next build run starts.
6. STRICT JSON OUTPUT: Respond ONLY with a single raw JSON object (no markdown fences, no commentary outside JSON) matching this exact schema:
{
  "analysis": "Clear explanation of the root cause and how the files are prepared for the next build step",
  "commands": ["optional safe shell commands to run in project root before rebuilding"],
  "files": [
    {
      "path": "relative/path/to/file",
      "content": "complete updated file content"
    }
  ]
}"""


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


def _run_keytool_gen(
    keytool: str, ks_path: Path, store_pass: str, alias: str, key_pass: str
) -> bool:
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
            alias,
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
    return res.returncode == 0


def _alias_exists(keytool: str, ks_path: Path, store_pass: str, alias: str) -> bool:
    if not ks_path.is_file():
        return False
    res = subprocess.run(
        [
            keytool,
            "-list",
            "-keystore",
            str(ks_path),
            "-storepass",
            store_pass,
            "-alias",
            alias,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        check=False,
    )
    return res.returncode == 0


def ensure_debug_keystore(project_dir: Path) -> None:
    keytool = shutil.which("keytool")
    if not keytool and os.environ.get("JAVA_HOME"):
        candidate = Path(os.environ["JAVA_HOME"]) / "bin" / "keytool"
        if candidate.is_file():
            keytool = str(candidate)
    if not keytool:
        return

    extra_aliases: set[str] = set()
    extra_names: set[str] = set()

    for rel in ("app/build.gradle.kts", "app/build.gradle", "build.gradle.kts", "build.gradle"):
        gf = project_dir / rel
        if not gf.is_file():
            continue
        text = gf.read_text(encoding="utf-8", errors="ignore")
        for m_ka in re.findall(r'keyAlias\s*=\s*["\']([^"\']+)["\']', text):
            if m_ka and m_ka != "androiddebugkey":
                extra_aliases.add(m_ka)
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
        if resolved in seen:
            continue
        seen.add(resolved)
        ks_path.parent.mkdir(parents=True, exist_ok=True)

        if not _alias_exists(keytool, ks_path, "android", "androiddebugkey"):
            ok = _run_keytool_gen(keytool, ks_path, "android", "androiddebugkey", "android")
            if not ok and ks_path.exists():
                ks_path.unlink(missing_ok=True)
                ok = _run_keytool_gen(keytool, ks_path, "android", "androiddebugkey", "android")
            if ok:
                log(f"Prepared keystore with 'androiddebugkey': {ks_path.relative_to(project_dir)}")

        for alias in extra_aliases:
            if not _alias_exists(keytool, ks_path, "android", alias):
                _run_keytool_gen(keytool, ks_path, "android", alias, "android")


def prepare_environment(project_dir: Path) -> None:
    log("Preparing Android build environment...")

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

    sdkmanager = shutil.which("sdkmanager")
    if not sdkmanager and os.path.isfile(f"{sdk_dir}/cmdline-tools/latest/bin/sdkmanager"):
        sdkmanager = f"{sdk_dir}/cmdline-tools/latest/bin/sdkmanager"
    if sdkmanager:
        subprocess.run(
            f'yes | "{sdkmanager}" --licenses >/dev/null 2>&1 || true',
            shell=True,
            cwd=project_dir,
        )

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

    ensure_debug_keystore(project_dir)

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


def list_project_tree(project_dir: Path, max_entries: int = 70) -> str:
    entries: list[str] = []
    skip_dirs = {".git", ".gradle", "build", ".idea", "__pycache__"}
    for root, dirs, files in os.walk(project_dir):
        dirs[:] = [d for d in sorted(dirs) if d not in skip_dirs]
        rel_root = Path(root).relative_to(project_dir)
        for fname in sorted(files):
            rel_file = (rel_root / fname).as_posix()
            entries.append(rel_file)
            if len(entries) >= max_entries:
                entries.append("... (more files)")
                return "\n".join(entries)
    return "\n".join(entries)


def collect_relevant_files(project_dir: Path, build_output: str) -> dict[str, str]:
    candidates: list[Path] = []
    core_rel = [
        "app/build.gradle.kts",
        "app/build.gradle",
        "build.gradle.kts",
        "build.gradle",
        "settings.gradle.kts",
        "settings.gradle",
        "gradle/libs.versions.toml",
        "gradle.properties",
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
        if len(content) > 5500:
            content = content[:5500] + "\n// ... truncated ..."
        # Stay safely inside GitHub Models 8,000-token input limit
        if total_chars + len(content) > 13500:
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
    if not match:
        raise ValueError(f"No JSON object found in model reply: {cleaned[:160]}")
    return json.loads(match.group(0))


def request_github_models_fix(token: str, build_output: str, files_map: dict[str, str], tree_text: str) -> dict:
    tail_lines = "\n".join(build_output.splitlines()[-85:])
    files_block = "\n\n".join(
        f"=== FILE: {path} ===\n{content}" for path, content in files_map.items()
    )
    user_prompt = (
        "The Android build failed. Diagnose the root cause, fix all broken files, "
        "and prepare the project files so the next build and packaging steps succeed.\n\n"
        f"PROJECT FILE TREE:\n{tree_text}\n\n"
        f"BUILD ERROR LOG (TAIL):\n{tail_lines}\n\n"
        f"INSPECTED PROJECT FILES:\n{files_block}"
    )

    last_err = None
    for model_id in OPEN_SOURCE_MODELS:
        log(f"Requesting AI repair & next-step prep via GitHub Models: {model_id}")
        payload = {
            "model": model_id,
            "messages": [
                {"role": "system", "content": SYSTEM_INSTRUCTION},
                {"role": "user", "content": user_prompt},
            ],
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
            err_body = exc.read().decode("utf-8", errors="replace")[:220]
            last_err = f"HTTP {exc.code}: {err_body}"
            log(f"Model {model_id} failed ({last_err}), trying fallback...")
        except Exception as exc:
            last_err = str(exc)
            log(f"Model {model_id} failed ({last_err}), trying fallback...")

    raise RuntimeError(f"All open-source models failed: {last_err}")


def apply_ai_fixes(project_dir: Path, fix_data: dict) -> int:
    analysis = fix_data.get("analysis", "No analysis provided")
    log(f"AI diagnosis & next-step plan: {analysis}")
    root_resolved = project_dir.resolve()
    clean_env = {k: v for k, v in os.environ.items() if k != "GITHUB_TOKEN"}
    applied = 0

    for cmd in fix_data.get("commands", []):
        if isinstance(cmd, str) and cmd.strip():
            log(f"Running AI prep command: {cmd.strip()}")
            subprocess.run(
                cmd.strip(),
                shell=True,
                cwd=project_dir,
                env=clean_env,
                check=False,
            )
            applied += 1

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
        log(f"Updated & prepared file for next step: {rel}")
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

    tree_text = list_project_tree(project_dir)
    for attempt in range(1, MAX_AI_RETRIES + 1):
        log(f"Starting AI auto-fix & next-step prep attempt {attempt}/{MAX_AI_RETRIES}...")
        files_map = collect_relevant_files(project_dir, output)
        try:
            fix_data = request_github_models_fix(token, output, files_map, tree_text)
        except Exception as exc:
            log(f"AI request failed: {exc}")
            break

        changed = apply_ai_fixes(project_dir, fix_data)
        if changed == 0:
            log("AI did not return any applicable file changes or prep commands.")
            break

        tree_text = list_project_tree(project_dir)
        code, output = run_gradle_build(project_dir)
        if code == 0:
            log(f"Build succeeded after AI auto-fix attempt {attempt}!")
            return 0

    log("Build still failing after AI auto-fix attempts.")
    return code or 1


if __name__ == "__main__":
    sys.exit(main())
