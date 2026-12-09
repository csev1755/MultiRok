import argparse
import os
import platform
import requests
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parent

VERSION_MARKER = b'version_string = "MultiRok (dev)"'

SPHINX_RUN = "uv run sphinx-build"
SPHINX_TARGET = "html"
SPHINX_BUILD_DIR = "docs/build"
SPHINX_SOURCE_DIR = "docs/source"

GO2RTC_REPO = "https://github.com/AlexxIT/go2rtc"
GO2RTC_VERSION = "v1.10.0"


@dataclass
class Target:
    """
    Values that differ between build platforms
    """

    arch_friendly: str
    executable_name: str
    go2rtc_archive: str
    go2rtc_binary: str
    ffmpeg_url: str
    ffmpeg_binary: str


def detect_target():
    """
    Return the build settings for the current platform and architecture
    """
    machine = platform.machine().lower()

    if sys.platform == "win32" and machine in ("amd64", "x86_64"):
        return Target(
            arch_friendly="win",
            executable_name="MultiRok.exe",
            go2rtc_archive="go2rtc_win64.zip",
            go2rtc_binary="go2rtc_windows_amd64.exe",
            ffmpeg_url="https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",
            ffmpeg_binary="ffmpeg.exe",
        )

    if sys.platform == "darwin":
        if machine == "x86_64":
            arch, arch_friendly = "amd64", "mac_intel"
        elif machine in ("arm64", "aarch64"):
            arch, arch_friendly = "arm64", "mac"
        else:
            raise RuntimeError(f"Unsupported architecture: {machine}")

        return Target(
            arch_friendly=arch_friendly,
            executable_name="MultiRok",
            go2rtc_archive=f"go2rtc_darwin_{arch}.tar.gz",
            go2rtc_binary=f"go2rtc_darwin_{arch}",
            ffmpeg_url=f"https://ffmpeg.martin-riedl.de/redirect/latest/macos/{arch}/snapshot/ffmpeg.zip",
            ffmpeg_binary="ffmpeg",
        )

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
    Extract a binary from a zip or tar archive

    Args:
        archive_path (Path): Path to the archive
        destination (Path): Local path where the binary is written
        member_name (str): Base name of the archive member to extract
    """
    if zipfile.is_zipfile(archive_path):
        with zipfile.ZipFile(archive_path) as archive:
            for name in archive.namelist():
                if Path(name).name == member_name:
                    with archive.open(name) as source, destination.open("wb") as target:
                        shutil.copyfileobj(source, target)
                    return
    elif tarfile.is_tarfile(archive_path):
        with tarfile.open(archive_path) as archive:
            for member in archive:
                if member.isfile() and Path(member.name).name == member_name:
                    with archive.extractfile(member) as source, destination.open("wb") as target:
                        shutil.copyfileobj(source, target)
                    return
    else:
        raise RuntimeError(f"Unsupported archive format: {archive_path}")

    raise RuntimeError(f"{member_name} was not found in {archive_path}")


def download_binaries(target):
    """
    Download go2rtc and ffmpeg binaries

    Args:
        target (Target): Build settings for the current platform
    """
    go2rtc_url = f"{GO2RTC_REPO}/releases/download/{GO2RTC_VERSION}/{target.go2rtc_archive}"

    binary_dir = ROOT / "bin"
    binary_dir.mkdir(exist_ok=True)
    (binary_dir / "go2rtc.exe").unlink(missing_ok=True)

    with tempfile.TemporaryDirectory() as temporary_directory:
        for url, member, name in (
            (go2rtc_url, target.go2rtc_binary, "go2rtc"),
            (target.ffmpeg_url, target.ffmpeg_binary, "ffmpeg.bin"),
        ):
            destination = binary_dir / name
            destination.unlink(missing_ok=True)

            archive_path = Path(temporary_directory) / f"{name}.archive"
            download(url, archive_path)
            extract_binary(archive_path, destination, member)

            if os.name != "nt":
                destination.chmod(destination.stat().st_mode | 0o111)


def build_exe(target):
    """
    Build and stage the packaged MultiRok executable

    The source version marker is temporarily updated with the project version and
    abbreviated Git commit hash, then restored after the build

    Args:
        target (Target): Build settings for the current platform
    """
    print(f"Building target: {target.arch_friendly}")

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
        executable = dist_dir / target.executable_name
        executable.unlink(missing_ok=True)
        subprocess.run(["uv", "sync"], cwd=ROOT, check=True)
        subprocess.run(["uv", "run", "pyinstaller", "pyinstaller.spec"], cwd=ROOT, check=True)
    finally:
        source_path.write_bytes(original_source)

    if not executable.is_file():
        raise RuntimeError(f"PyInstaller did not produce {executable.name}")
    shutil.copy2(ROOT / "settings.ini", dist_dir / "settings.ini")

    artifact_name = f"MultiRok_{version}_{commit_hash}_{target.arch_friendly}"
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

    target = detect_target()

    if args.docs:
        build_docs()

    if args.download:
        download_binaries(target)

    if args.exe:
        build_exe(target)


if __name__ == "__main__":
    main()
