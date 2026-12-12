"""Android Gradle project structure detection engine.

Inspects validated ZIP archives directly in memory (without executing untrusted scripts)
to discover:
- Android project root (including single enclosing directories and nested roots)
- Gradle Kotlin DSL vs Groovy DSL
- Kotlin / Java source languages
- Actual Android application modules (never assuming ':app')
- Multi-module layouts and dynamic Gradle assembleDebug task
- Gradle wrapper version and compatible JDK version (11 / 17 / 21)
- Package name (namespace / applicationId), versionName, minSdk, compileSdk
- Clear diagnostic errors for unsupported frameworks (Flutter, React Native, Python, Web)
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import Optional

from app.models.schemas import DetectedProjectInfo
from app.services.zip_processor import ZipInspectionSummary

APP_PLUGIN_PATTERNS = [
    re.compile(r"""id\s*\(\s*["']com\.android\.application["']\s*\)"""),
    re.compile(r"""id\s+["']com\.android\.application["']"""),
    re.compile(r"""apply\s+plugin\s*:\s*["']com\.android\.application["']"""),
    re.compile(r"""alias\s*\(\s*libs\.plugins\.android\.application\s*\)"""),
    re.compile(r"""alias\s*\(\s*libs\.plugins\.androidApplication\s*\)"""),
]

GRADLE_DIST_RE = re.compile(r"gradle-(\d+)\.(\d+)(?:\.(\d+))?")
NAMESPACE_RE = re.compile(r"""namespace\s*=?\s*["']([A-Za-z0-9_.]+)["']""")
APP_ID_RE = re.compile(r"""applicationId\s*=?\s*["']([A-Za-z0-9_.]+)["']""")
VERSION_NAME_RE = re.compile(r"""versionName\s*=?\s*["']([^"'\n]+)["']""")
MIN_SDK_RE = re.compile(r"""minSdk(?:Version)?\s*=?\s*(\d+)""")
COMPILE_SDK_RE = re.compile(r"""compileSdk(?:Version)?\s*(?:=|\s)\s*(\d+)""")
COMPILE_SDK_RELEASE_RE = re.compile(r"""release\s*\(\s*(\d+)\s*\)""")
MANIFEST_PKG_RE = re.compile(r"""package\s*=\s*["']([A-Za-z0-9_.]+)["']""")
SETTINGS_INCLUDE_RE = re.compile(r"""include\s*\(?([^)\n]+)\)?""")
MODULE_TOKEN_RE = re.compile(r"""["'](:?[A-Za-z0-9_:-]+)["']""")
ROOT_PROJECT_NAME_RE = re.compile(r"""rootProject\.name\s*=\s*["']([^"'\n]+)["']""")

MAX_TEXT_READ_BYTES = 512 * 1024


def _read_text(zf: zipfile.ZipFile, entry: str) -> str:
    try:
        with zf.open(entry, "r") as fh:
            data = fh.read(MAX_TEXT_READ_BYTES)
        return data.decode("utf-8", errors="ignore")
    except (KeyError, RuntimeError):
        return ""


def _ignore_macos_junk(entry: str) -> bool:
    return entry.startswith("__MACOSX/") or "/__MACOSX/" in entry or entry.endswith(".DS_Store")


def _select_jdk_for_gradle(gradle_version: Optional[str]) -> int:
    if not gradle_version:
        return 17
    parts = gradle_version.split(".")
    try:
        major = int(parts[0])
        minor = int(parts[1]) if len(parts) > 1 else 0
    except ValueError:
        return 17

    if major >= 9:
        return 21
    if major == 8 and minor >= 5:
        return 17
    if major == 8:
        return 17
    if major == 7 and minor >= 3:
        return 17
    return 11


def _detect_unsupported_framework(clean_entries: list[str]) -> Optional[str]:
    names = {e.split("/")[-1] for e in clean_entries}
    if "pubspec.yaml" in names and any(e.endswith(".dart") for e in clean_entries):
        return "Flutter"
    if "package.json" in names and any(
        e.endswith((".tsx", ".jsx", "app.json", "metro.config.js")) for e in clean_entries
    ):
        return "React Native / JavaScript"
    if "buildozer.spec" in names or (
        any(e.endswith(".py") for e in clean_entries)
        and not any(e.endswith((".gradle", ".gradle.kts")) for e in clean_entries)
    ):
        return "Python"
    if "index.html" in names and not any(
        e.endswith((".gradle", ".gradle.kts")) for e in clean_entries
    ):
        return "Web (HTML/CSS/JS)"
    return None


def _find_project_root(clean_entries: list[str]) -> str:
    """Locate the Android Gradle root directory (supports root, enclosing folder, or nested)."""
    settings_candidates: list[str] = []
    build_candidates: list[str] = []

    for entry in clean_entries:
        base = entry.split("/")[-1]
        parent = entry.rsplit("/", 1)[0] if "/" in entry else ""
        if base in ("settings.gradle", "settings.gradle.kts"):
            settings_candidates.append(parent)
        elif base in ("build.gradle", "build.gradle.kts"):
            build_candidates.append(parent)

    if settings_candidates:
        # Prefer the shallowest settings.gradle(.kts)
        settings_candidates.sort(key=lambda p: (0 if p == "" else p.count("/") + 1, len(p)))
        return settings_candidates[0]

    if build_candidates:
        build_candidates.sort(key=lambda p: (0 if p == "" else p.count("/") + 1, len(p)))
        return build_candidates[0]

    return ""


def _rel_to_root(entry: str, root: str) -> Optional[str]:
    if not root:
        return entry
    prefix = f"{root}/"
    if entry.startswith(prefix):
        return entry[len(prefix) :]
    return None


def _dir_to_module_path(rel_dir: str) -> str:
    if not rel_dir:
        return ":"
    return ":" + rel_dir.strip("/").replace("/", ":")


def detect_android_project(
    zip_path: Path, summary: ZipInspectionSummary, fallback_name: str = "AndroidProject"
) -> DetectedProjectInfo:
    """Analyze a validated ZIP archive and return detailed Android project metadata."""
    clean_entries = [e for e in summary.entries if not _ignore_macos_junk(e)]
    project_root = _find_project_root(clean_entries)

    rel_map: dict[str, str] = {}
    for entry in clean_entries:
        rel = _rel_to_root(entry, project_root)
        if rel is not None:
            rel_map[rel] = entry

    has_settings = "settings.gradle.kts" in rel_map or "settings.gradle" in rel_map
    has_root_build = "build.gradle.kts" in rel_map or "build.gradle" in rel_map
    has_wrapper_props = "gradle/wrapper/gradle-wrapper.properties" in rel_map
    has_gradlew = "gradlew" in rel_map

    kotlin_dsl_files = [r for r in rel_map if r.endswith(".gradle.kts")]
    groovy_dsl_files = [r for r in rel_map if r.endswith(".gradle")]
    if kotlin_dsl_files and groovy_dsl_files:
        dsl_type = "mixed"
    elif kotlin_dsl_files:
        dsl_type = "kotlin_dsl"
    elif groovy_dsl_files:
        dsl_type = "groovy_dsl"
    else:
        dsl_type = "unknown"

    languages: list[str] = []
    if any(r.endswith(".kt") for r in rel_map):
        languages.append("Kotlin")
    if any(r.endswith(".java") for r in rel_map):
        languages.append("Java")

    warnings: list[str] = []
    errors: list[str] = []

    unsupported = _detect_unsupported_framework(clean_entries)

    # Check Gradle project presence first
    if not has_settings and not has_root_build:
        if unsupported:
            errors.append(
                f"Unsupported project type detected: {unsupported}. "
                "ZIP2APK Version 1 supports native Kotlin/Java Android Gradle projects only."
            )
        else:
            errors.append(
                "Missing Gradle project files (settings.gradle / settings.gradle.kts or build.gradle / build.gradle.kts)."
            )
        return DetectedProjectInfo(
            is_valid_android=False,
            project_root=project_root,
            project_name=fallback_name,
            dsl_type=dsl_type,
            languages=languages,
            file_count=summary.file_count,
            total_uncompressed_bytes=summary.total_uncompressed_bytes,
            warnings=warnings,
            errors=errors,
            unsupported_framework=unsupported,
        )

    project_name = Path(project_root).name if project_root else fallback_name
    gradle_version: Optional[str] = None
    included_modules: set[str] = set()
    app_modules: list[str] = []
    package_name: Optional[str] = None
    version_name: Optional[str] = None
    min_sdk: Optional[int] = None
    compile_sdk: Optional[int] = None

    with zipfile.ZipFile(zip_path, "r") as zf:
        # Parse settings.gradle(.kts)
        for s_file in ("settings.gradle.kts", "settings.gradle"):
            if s_file in rel_map:
                text = _read_text(zf, rel_map[s_file])
                name_match = ROOT_PROJECT_NAME_RE.search(text)
                if name_match:
                    project_name = name_match.group(1).strip()
                for inc_match in SETTINGS_INCLUDE_RE.finditer(text):
                    for tok in MODULE_TOKEN_RE.findall(inc_match.group(1)):
                        normalized_mod = tok if tok.startswith(":") else f":{tok}"
                        included_modules.add(normalized_mod)

        # Parse gradle-wrapper.properties
        if has_wrapper_props:
            wrapper_text = _read_text(zf, rel_map["gradle/wrapper/gradle-wrapper.properties"])
            ver_match = GRADLE_DIST_RE.search(wrapper_text)
            if ver_match:
                parts = [p for p in ver_match.groups() if p is not None]
                gradle_version = ".".join(parts)

        # Inspect version catalog if present to detect custom alias for com.android.application
        catalog_app_aliases: list[str] = []
        if "gradle/libs.versions.toml" in rel_map:
            toml_text = _read_text(zf, rel_map["gradle/libs.versions.toml"])
            for line in toml_text.splitlines():
                if "com.android.application" in line and "=" in line:
                    alias_key = line.split("=", 1)[0].strip()
                    if alias_key:
                        dot_alias = alias_key.replace("-", ".")
                        catalog_app_aliases.append(dot_alias)

        # Inspect all build.gradle(.kts) files to find actual Android application modules
        module_build_files = [
            rel
            for rel in rel_map
            if rel.endswith("/build.gradle.kts")
            or rel.endswith("/build.gradle")
            or rel in ("build.gradle.kts", "build.gradle")
        ]

        # Prioritize non-root module build files first, then root if single-module
        module_build_files.sort(key=lambda r: (0 if "/" in r else 1, r.count("/"), r))

        for rel_build in module_build_files:
            content = _read_text(zf, rel_map[rel_build])
            is_app_module = any(pat.search(content) for pat in APP_PLUGIN_PATTERNS)
            if not is_app_module and catalog_app_aliases:
                is_app_module = any(
                    f"libs.plugins.{alias}" in content for alias in catalog_app_aliases
                )

            if is_app_module:
                rel_dir = rel_build.rsplit("/", 1)[0] if "/" in rel_build else ""
                mod_path = _dir_to_module_path(rel_dir)
                if mod_path not in app_modules:
                    app_modules.append(mod_path)

                # Extract metadata from the primary app module
                if package_name is None:
                    app_id_m = APP_ID_RE.search(content)
                    ns_m = NAMESPACE_RE.search(content)
                    if app_id_m:
                        package_name = app_id_m.group(1)
                    elif ns_m:
                        package_name = ns_m.group(1)

                if version_name is None:
                    vn_m = VERSION_NAME_RE.search(content)
                    if vn_m:
                        version_name = vn_m.group(1)

                if min_sdk is None:
                    ms_m = MIN_SDK_RE.search(content)
                    if ms_m:
                        min_sdk = int(ms_m.group(1))

                if compile_sdk is None:
                    cs_m = COMPILE_SDK_RE.search(content) or COMPILE_SDK_RELEASE_RE.search(content)
                    if cs_m:
                        compile_sdk = int(cs_m.group(1))

        # Check for AndroidManifest.xml and fallback package attribute
        manifest_files = [r for r in rel_map if r.endswith("AndroidManifest.xml")]
        if not manifest_files:
            errors.append("Missing AndroidManifest.xml in project sources.")
        elif package_name is None:
            for mf in manifest_files:
                m_text = _read_text(zf, rel_map[mf])
                pkg_m = MANIFEST_PKG_RE.search(m_text)
                if pkg_m:
                    package_name = pkg_m.group(1)
                    break

    if not app_modules:
        if unsupported:
            errors.append(
                f"Detected {unsupported} project without an Android application Gradle module. "
                "Version 1 builds native Kotlin/Java Android Gradle projects only."
            )
        else:
            errors.append(
                "No Android application module (com.android.application plugin) found. "
                "Library-only projects cannot produce an APK."
            )

    if not has_wrapper_props or not has_gradlew:
        warnings.append(
            "Gradle Wrapper (gradlew / gradle-wrapper.properties) is missing or incomplete. "
            "Cloud worker will fall back to a compatible system Gradle installation."
        )

    if not languages:
        warnings.append("No .kt or .java source files detected; build may only package resources.")

    # Select primary application module (:app if present, else first discovered application module)
    selected_module: Optional[str] = None
    recommended_task: Optional[str] = None
    if app_modules:
        selected_module = ":app" if ":app" in app_modules else app_modules[0]
        recommended_task = (
            "assembleDebug" if selected_module == ":" else f"{selected_module}:assembleDebug"
        )

    is_multi_module = len(included_modules) > 1 or len(
        [r for r in rel_map if r.endswith("/build.gradle") or r.endswith("/build.gradle.kts")]
    ) > 1

    recommended_jdk = _select_jdk_for_gradle(gradle_version)
    is_valid_android = len(errors) == 0 and selected_module is not None

    return DetectedProjectInfo(
        is_valid_android=is_valid_android,
        project_root=project_root,
        project_name=project_name,
        dsl_type=dsl_type,
        languages=languages,
        application_modules=app_modules,
        selected_module=selected_module,
        recommended_task=recommended_task,
        has_gradle_wrapper=has_wrapper_props and has_gradlew,
        gradle_version=gradle_version,
        recommended_jdk=recommended_jdk,
        is_multi_module=is_multi_module,
        package_name=package_name,
        version_name=version_name,
        min_sdk=min_sdk,
        compile_sdk=compile_sdk,
        file_count=summary.file_count,
        total_uncompressed_bytes=summary.total_uncompressed_bytes,
        warnings=warnings,
        errors=errors,
        unsupported_framework=unsupported if not is_valid_android else None,
    )
