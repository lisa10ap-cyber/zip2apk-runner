#!/usr/bin/env python3
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

MAX_REPAIR_CYCLES = 3
DEFAULT_GRADLE_VERSION = "8.11.1"
LOCAL_MODEL = "qwen2.5-coder:3b"


def log(msg: str) -> None:
    print(f"[AUTO-HEAL] {msg}", flush=True)


def load_skill_tunnel() -> str:
    ws = Path(os.environ.get("GITHUB_WORKSPACE", "."))
    skills_dir = ws / "skills"
    chunks = []
    if skills_dir.is_dir():
        for md in sorted(skills_dir.glob("*.md")):
            chunks.append(md.read_text(encoding="utf-8", errors="ignore"))
            log(f"Loaded skill from GitHub tunnel: skills/{md.name}")
    skill_text = "\n\n".join(chunks).strip()
    if not skill_text:
        skill_text = "You are a Senior Android & Gradle Build Engineer. Fix all errors and prepare files for the next build stage."
    return (
        f"{skill_text}\n\n"
        "Respond ONLY with a valid JSON object matching this exact schema:\n"
        '{"analysis": "brief root cause", "files": [{"path": "relative/path", "content": "complete full file content"}]}'
    )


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


def set_gradle_wrapper_version(project_dir: Path, version: str) -> bool:
    props = project_dir / "gradle" / "wrapper" / "gradle-wrapper.properties"
    if not props.is_file():
        sys_gradle = shutil.which("gradle")
        if sys_gradle:
            subprocess.run([sys_gradle, "wrapper", "--gradle-version", version], cwd=project_dir, check=False)
    if props.is_file():
        text = props.read_text(encoding="utf-8", errors="ignore")
        new_url = f"distributionUrl=https\\://services.gradle.org/distributions/gradle-{version}-bin.zip"
        if "distributionUrl=" in text:
            text = re.sub(r"distributionUrl=.*", new_url, text)
        else:
            text = text.rstrip() + "\n" + new_url + "\n"
        props.write_text(text, encoding="utf-8")
        gradlew = project_dir / "gradlew"
        if gradlew.exists():
            gradlew.write_bytes(gradlew.read_bytes().replace(b"\r\n", b"\n"))
            gradlew.chmod(gradlew.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        log(f"Configured Gradle wrapper version: {version}")
        return True
    return False


def ensure_keystores(project_dir: Path) -> None:
    keytool = shutil.which("keytool")
    if not keytool and os.environ.get("JAVA_HOME"):
        cand = Path(os.environ["JAVA_HOME"]) / "bin" / "keytool"
        if cand.is_file():
            keytool = str(cand)
    if not keytool:
        return

    targets = [project_dir / "debug.keystore"]
    if (project_dir / "app").is_dir():
        targets.append(project_dir / "app" / "debug.keystore")

    for ks in targets:
        if ks.exists():
            ks.unlink(missing_ok=True)
        res = subprocess.run(
            [
                keytool, "-genkeypair", "-noprompt",
                "-keystore", str(ks), "-storepass", "android",
                "-alias", "androiddebugkey", "-keypass", "android",
                "-keyalg", "RSA", "-keysize", "2048", "-validity", "10000",
                "-dname", "CN=Android Debug,O=Android,C=US",
            ],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False,
        )
        if res.returncode == 0:
            log(f"Prepared debug keystore: {ks.relative_to(project_dir)}")


def prepare_environment(project_dir: Path) -> None:
    log("Preparing Android build environment...")
    sdk_dir = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or "/usr/local/lib/android/sdk"
    if os.path.isdir(sdk_dir):
        escaped = sdk_dir.replace("\\", "\\\\").replace(":", "\\:")
        (project_dir / "local.properties").write_text(f"sdk.dir={escaped}\n", encoding="utf-8")

    gp = project_dir / "gradle.properties"
    gp_text = gp.read_text(encoding="utf-8", errors="ignore") if gp.exists() else ""
    extra = []
    if "org.gradle.jvmargs" not in gp_text:
        extra.append("org.gradle.jvmargs=-Xmx2048m -Dfile.encoding=UTF-8")
    if "android.useAndroidX" not in gp_text:
        extra.append("android.useAndroidX=true")
    if "org.gradle.configuration-cache" not in gp_text:
        extra.append("org.gradle.configuration-cache=false")
    if extra:
        sep = "\n" if gp_text and not gp_text.endswith("\n") else ""
        gp.write_text(gp_text + sep + "\n".join(extra) + "\n", encoding="utf-8")

    ensure_keystores(project_dir)

    gradlew = project_dir / "gradlew"
    wrapper_jar = project_dir / "gradle" / "wrapper" / "gradle-wrapper.jar"
    if gradlew.exists():
        gradlew.write_bytes(gradlew.read_bytes().replace(b"\r\n", b"\n"))
        gradlew.chmod(gradlew.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    if not gradlew.exists() or not wrapper_jar.exists():
        set_gradle_wrapper_version(project_dir, DEFAULT_GRADLE_VERSION)


def apply_skill_rule_repairs(project_dir: Path, build_output: str) -> bool:
    changed = False

    # Rule 1: Upgrade Gradle wrapper when AGP demands newer Gradle
    m_gradle = re.search(r"Minimum supported Gradle version is ([0-9]+(?:\.[0-9]+)+)", build_output)
    if m_gradle:
        if set_gradle_wrapper_version(project_dir, m_gradle.group(1)):
            changed = True

    # Rule 2: Inject missing namespace from AndroidManifest.xml
    if "Namespace not specified" in build_output:
        manifest = project_dir / "app" / "src" / "main" / "AndroidManifest.xml"
        if manifest.is_file():
            m_pkg = re.search(r'package\s*=\s*["\']([^"\']+)["\']', manifest.read_text(encoding="utf-8", errors="ignore"))
            if m_pkg:
                pkg = m_pkg.group(1)
                for bg in (project_dir / "app" / "build.gradle.kts", project_dir / "app" / "build.gradle"):
                    if bg.is_file():
                        txt = bg.read_text(encoding="utf-8", errors="ignore")
                        if "namespace" not in txt and "android {" in txt:
                            bg.write_text(txt.replace("android {", f'android {{\n    namespace = "{pkg}"', 1), encoding="utf-8")
                            log(f"Skill Rule Fix: Added namespace '{pkg}'")
                            changed = True

    # Rule 3: Bump compileSdk when a dependency requires a higher SDK version
    m_sdk = re.search(r"(?:compile against version|requires compileSdk)\s+(\d+)", build_output)
    if m_sdk:
        req_sdk = m_sdk.group(1)
        for bg in (project_dir / "app" / "build.gradle.kts", project_dir / "app" / "build.gradle"):
            if bg.is_file():
                txt = bg.read_text(encoding="utf-8", errors="ignore")
                new_txt = re.sub(r"(compileSdk\s*=?\s*)\d+", rf"\g<1>{req_sdk}", txt)
                if new_txt != txt:
                    bg.write_text(new_txt, encoding="utf-8")
                    log(f"Skill Rule Fix: Bumped compileSdk to {req_sdk}")
                    changed = True

    # Rule 4: Enable buildConfig if BuildConfig reference fails
    if "Unresolved reference: BuildConfig" in build_output or "Unresolved reference 'BuildConfig'" in build_output:
        for bg in (project_dir / "app" / "build.gradle.kts", project_dir / "app" / "build.gradle"):
            if bg.is_file():
                txt = bg.read_text(encoding="utf-8", errors="ignore")
                if "buildConfig" not in txt and "android {" in txt:
                    bg.write_text(txt.replace("android {", "android {\n    buildFeatures {\n        buildConfig = true\n    }", 1), encoding="utf-8")
                    log("Skill Rule Fix: Enabled buildConfig = true")
                    changed = True

    # Rule 5: Fix missing android:exported in AndroidManifest.xml
    if "android:exported needs to be explicitly specified" in build_output:
        manifest = project_dir / "app" / "src" / "main" / "AndroidManifest.xml"
        if manifest.is_file():
            m_txt = manifest.read_text(encoding="utf-8", errors="ignore")
            def add_exported(match: re.Match) -> str:
                tag = match.group(0)
                if "android:exported" in tag:
                    return tag
                has_filter = "<intent-filter" in tag
                val = "true" if has_filter else "false"
                return re.sub(r"<(activity|service|receiver)\b", rf'<\1 android:exported="{val}"', tag, count=1)
            fixed_m = re.sub(r"<(activity|service|receiver)\b[\s\S]*?(?:/>|</\1>)", add_exported, m_txt)
            if fixed_m != m_txt:
                manifest.write_text(fixed_m, encoding="utf-8")
                log("Skill Rule Fix: Added missing android:exported attributes")
                changed = True

    return changed


def ensure_local_ollama() -> bool:
    if not shutil.which("ollama"):
        log("Installing local open-source AI engine (Ollama) inside runner...")
        subprocess.run(
            "which zstd >/dev/null 2>&1 || (sudo apt-get update -qq && sudo apt-get install -y -qq zstd)",
            shell=True, check=False,
        )
        res = subprocess.run("curl -fsSL https://ollama.com/install.sh | sh", shell=True, check=False)
        if res.returncode != 0 or not shutil.which("ollama"):
            log("Failed to install local Ollama.")
            return False

    try:
        urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=2)
    except Exception:
        log("Starting local Ollama server...")
        subprocess.Popen(["ollama", "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(25):
            time.sleep(1)
            try:
                urllib.request.urlopen("http://127.0.0.1:11434/api/tags", timeout=2)
                break
            except Exception:
                pass

    log(f"Loading local coding model ({LOCAL_MODEL}) — no API key required...")
    pull = subprocess.run(["ollama", "pull", LOCAL_MODEL], check=False)
    return pull.returncode == 0


def collect_context(project_dir: Path, build_output: str) -> dict[str, str]:
    core = [
        "app/build.gradle.kts", "app/build.gradle",
        "build.gradle.kts", "build.gradle",
        "settings.gradle.kts", "settings.gradle",
        "gradle/libs.versions.toml", "app/src/main/AndroidManifest.xml",
    ]
    files = [project_dir / r for r in core if (project_dir / r).is_file()]
    root_res = project_dir.resolve()
    for pat in (r"file://([^\s:()]+?\.(?:kt|java|xml|kts|gradle))", r"([A-Za-z0-9_./\\-]+\.(?:kt|java|xml|kts|gradle)):\d+"):
        for m in re.findall(pat, build_output):
            p = (Path(m) if Path(m).is_absolute() else project_dir / m).resolve()
            try:
                p.relative_to(root_res)
                if p.is_file():
                    files.append(p)
            except ValueError:
                pass

    result, total, seen = {}, 0, set()
    for p in files:
        rel = p.relative_to(project_dir).as_posix()
        if rel in seen:
            continue
        seen.add(rel)
        txt = p.read_text(encoding="utf-8", errors="replace")[:4500]
        if total + len(txt) > 11000:
            break
        result[rel] = txt
        total += len(txt)
    return result


def call_local_ai(system_skill: str, build_output: str, files_map: dict[str, str]) -> dict | None:
    if not ensure_local_ollama():
        return None

    tail = "\n".join(build_output.splitlines()[-70:])
    fblock = "\n\n".join(f"=== {k} ===\n{v}" for k, v in files_map.items())
    user_msg = f"Fix the Android build error shown below and prepare files for the next step:\n\nERROR LOG:\n{tail}\n\nFILES:\n{fblock}"

    log(f"Running local AI code repair with {LOCAL_MODEL}...")
    body = json.dumps({
        "model": LOCAL_MODEL,
        "messages": [
            {"role": "system", "content": system_skill},
            {"role": "user", "content": user_msg},
        ],
        "format": "json",
        "stream": False,
        "options": {"temperature": 0.1, "num_ctx": 8192},
    }).encode("utf-8")

    req = urllib.request.Request(
        "http://127.0.0.1:11434/api/chat",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=240) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        data = json.loads(raw)
        content = (data.get("message") or {}).get("content", "").strip()
        m = re.search(r"\{.*\}", content, re.DOTALL)
        if m:
            return json.loads(m.group(0))
    except Exception as exc:
        log(f"Local AI error: {exc}")
    return None


def apply_ai_plan(project_dir: Path, plan: dict) -> int:
    log(f"Local AI Repair Plan: {plan.get('analysis', '')}")
    root_res = project_dir.resolve()
    count = 0
    for f in plan.get("files", []):
        rel = (f.get("path") or "").strip().lstrip("/")
        txt = f.get("content")
        if not rel or txt is None or ".." in Path(rel).parts:
            continue
        target = (project_dir / rel).resolve()
        try:
            target.relative_to(root_res)
        except ValueError:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(txt, encoding="utf-8")
        log(f"Repaired & prepared: {rel}")
        count += 1
    return count


def run_gradle(project_dir: Path) -> tuple[int, str]:
    task = os.environ.get("GRADLE_TASK", ":app:assembleDebug").strip() or ":app:assembleDebug"
    gradlew = project_dir / "gradlew"
    cmd = ["./gradlew", task, "--no-daemon", "--stacktrace"] if gradlew.exists() else ["gradle", task, "--no-daemon", "--stacktrace"]
    clean_env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_TOKEN", "GROQ_API_KEY", "OPENROUTER_API_KEY")}
    log(f"Running: {' '.join(cmd)}")
    proc = subprocess.run(cmd, cwd=project_dir, env=clean_env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace")
    out = proc.stdout or ""
    print(out, flush=True)
    return proc.returncode, out


def main() -> int:
    system_skill = load_skill_tunnel()
    project_dir = find_project_dir()
    prepare_environment(project_dir)

    code, out = run_gradle(project_dir)
    if code == 0:
        log("APK build succeeded!")
        return 0

    for attempt in range(1, MAX_REPAIR_CYCLES + 1):
        log(f"Zero-Key Repair Cycle {attempt}/{MAX_REPAIR_CYCLES}...")
        fixed_by_rule = apply_skill_rule_repairs(project_dir, out)
        if not fixed_by_rule:
            ctx = collect_context(project_dir, out)
            plan = call_local_ai(system_skill, out, ctx)
            if not plan or apply_ai_plan(project_dir, plan) == 0:
                break

        code, out = run_gradle(project_dir)
        if code == 0:
            log(f"APK build succeeded after repair cycle #{attempt}!")
            return 0

    return code or 1


if __name__ == "__main__":
    sys.exit(main())
