import argparse
import os
import platform
import requests
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent

VERSION_MARKER = b'version_string = "MultiRok (dev)"'

SPHINX_RUN = "uv run sphinx-build"
SPHINX_TARGET = "html"
SPHINX_BUILD_DIR = "docs/build"
SPHINX_SOURCE_DIR = "docs/source"

GO2RTC_REPO = "https://github.com/AlexxIT/go2rtc"
GO2RTC_VERSION = "v1.10.0"


def detect_target():
    """
    Detect and store the architecture and download name for the build platform
    """
    global GO2RTC_ARCH, DOWNLOAD_NAME

    machine = platform.machine().lower()
    if sys.platform == "win32" and machine in ("amd64", "x86_64"):
        GO2RTC_ARCH = "win64"
        DOWNLOAD_NAME = "win"
        return
    if sys.platform == "darwin":
        if machine == "x86_64":
            GO2RTC_ARCH = "darwin_amd64"
            DOWNLOAD_NAME = "mac_intel"
            return
        if machine in ("arm64", "aarch64"):
            GO2RTC_ARCH = "darwin_arm64"
            DOWNLOAD_NAME = "mac"
            return
    raise RuntimeError(f"Unsupported build platform: {sys.platform} {machine}")


def download(url, destination):
    """
    Download a file from a URL to a local destination.

    Args:
        url (str): URL of the file to download
        destination (Path): Local path where the downloaded file is written
    """
    print(f"Downloading {url}")
    with requests.get(url, stream=True) as response:
        response.raise_for_status()
        with open(destination, "wb") as out_file:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    out_file.write(chunk)


def extract_binary(archive_path, destination, member_name):
    """
    Extract a binary from an archive

    Args:
        archive_path (Path): Path to the archive
        destination (Path): Local path where the binary is written
        member_name (str): Base name of the archive member to extract
    """
    with zipfile.ZipFile(archive_path) as archive:
        candidates = [name for name in archive.namelist() if Path(name).name.lower() == member_name.lower()]
        if not candidates:
            raise RuntimeError(f"{member_name} was not found in {archive_path}")
        with archive.open(candidates[0]) as source, destination.open("wb") as target:
            shutil.copyfileobj(source, target)


def download_binaries():
    """
    Download go2rtc and ffmpeg binaries for the detected platform
    """
    go2rtc_arch = GO2RTC_ARCH

    binary_dir = ROOT / "bin"
    binary_dir.mkdir(exist_ok=True)
    go2rtc_path = binary_dir / "go2rtc"
    ffmpeg_path = binary_dir / "ffmpeg.bin"
    for path in (go2rtc_path, binary_dir / "go2rtc.exe", ffmpeg_path):
        path.unlink(missing_ok=True)

    with tempfile.TemporaryDirectory() as temporary_directory:
        temporary_path = Path(temporary_directory)
        go2rtc_archive = temporary_path / "go2rtc.zip"
        download(
            f"{GO2RTC_REPO}/releases/download/{GO2RTC_VERSION}/go2rtc_{go2rtc_arch}.zip",
            go2rtc_archive,
        )
        go2rtc_member = "go2rtc_windows_amd64.exe" if go2rtc_arch == "win64" else "go2rtc"
        extract_binary(go2rtc_archive, go2rtc_path, go2rtc_member)

        ffmpeg_archive = temporary_path / "ffmpeg.zip"
        if go2rtc_arch == "win64":
            ffmpeg_url = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
            ffmpeg_member = "ffmpeg.exe"
        else:
            architecture = go2rtc_arch.removeprefix("mac_")
            ffmpeg_url = f"https://ffmpeg.martin-riedl.de/redirect/latest/macos/{architecture}/snapshot/ffmpeg.zip"
            ffmpeg_member = "ffmpeg"
        download(ffmpeg_url, ffmpeg_archive)
        extract_binary(ffmpeg_archive, ffmpeg_path, ffmpeg_member)

    if os.name != "nt":
        go2rtc_path.chmod(go2rtc_path.stat().st_mode | 0o111)
        ffmpeg_path.chmod(ffmpeg_path.stat().st_mode | 0o111)


def build_exe():
    """
    Build and stage the packaged MultiRok executable

    The source version marker is temporarily updated with the project version and
    abbreviated Git commit hash, then restored after the build
    """
    download_name = DOWNLOAD_NAME
    print(f"Building {DOWNLOAD_NAME} target ({GO2RTC_ARCH})")

    with (ROOT / "pyproject.toml").open("rb") as project_file:
        version = tomllib.load(project_file)["project"]["version"]
    commit_hash = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()[:6]

    source_path = ROOT / "MultiRok.py"
    original_source = source_path.read_bytes()
    if original_source.count(VERSION_MARKER) != 1:
        raise RuntimeError(f"Expected one version marker in {source_path.name}")
    version_string = f"MultiRok {version}+{commit_hash}"
    source_path.write_bytes(
        original_source.replace(
            VERSION_MARKER,
            f"version_string = {version_string!r}".encode(),
            1,
        )
    )

    try:
        dist_dir = ROOT / "dist"
        dist_dir.mkdir(exist_ok=True)
        executable = dist_dir / ("MultiRok.exe" if sys.platform == "win32" else "MultiRok")
        executable.unlink(missing_ok=True)
        subprocess.run(["uv", "sync"], cwd=ROOT, check=True)
        subprocess.run(["uv", "run", "pyinstaller", "pyinstaller.spec"], cwd=ROOT, check=True)
    finally:
        source_path.write_bytes(original_source)

    if not executable.is_file():
        raise RuntimeError(f"PyInstaller did not produce {executable.name}")
    shutil.copy2(ROOT / "settings.ini", dist_dir / "settings.ini")

    artifact_name = f"MultiRok_{version}_{commit_hash}_{download_name}"
    github_env = os.environ.get("GITHUB_ENV")
    if github_env:
        with open(github_env, "a", encoding="utf-8") as environment_file:
            environment_file.write(f"ARTIFACT_NAME={artifact_name}\n")
    print(f"Artifact name: {artifact_name}")


def build_docs():
    """
    Clean and build the Sphinx HTML documentation
    """
    sourcedir = ROOT / SPHINX_SOURCE_DIR
    builddir = ROOT / SPHINX_BUILD_DIR
    print("Building Sphinx documentation")

    subprocess.run(["uv", "sync", "--group", "docs"], cwd=ROOT, check=True)
    subprocess.run(SPHINX_RUN.split() + ["-M", "clean", str(sourcedir), str(builddir)], cwd=ROOT, check=True)
    result = subprocess.run(SPHINX_RUN.split() + ["-M", SPHINX_TARGET, str(sourcedir), str(builddir)], cwd=ROOT)
    sys.exit(result.returncode)


def main():
    """
    Parse command-line arguments and run the selected build tasks
    """
    parser = argparse.ArgumentParser(description="Manage build tasks for MultiRok")

    parser.add_argument(
        "--docs",
        action="store_true",
        help="Clean and build Sphinx documentation",
    )
    parser.add_argument(
        "--download",
        action="store_true",
        help="Download binary dependencies",
    )
    parser.add_argument(
        "--exe",
        action="store_true",
        help="Package MultiRok executable",
    )

    args = parser.parse_args()

    detect_target()

    if args.docs:
        build_docs()

    if args.download:
        download_binaries()

    if args.exe:
        build_exe()


if __name__ == "__main__":
    main()
