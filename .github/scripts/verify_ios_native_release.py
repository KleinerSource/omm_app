#!/usr/bin/env python3
"""Verify the latest iOS component Release and its internal source metadata."""

import json
import plistlib
import re
from pathlib import Path
import sys
import zipfile


FRAMEWORKS = {
    "FFmpegKit": "pods/FFmpegKit/Frameworks/FFmpegKit.xcframework/Info.plist",
    "Libass": "pods/FFmpegKit/Frameworks/libass.xcframework/Info.plist",
    "libfreetype": "pods/FFmpegKit/Frameworks/libfreetype.xcframework/Info.plist",
    "libfribidi": "pods/FFmpegKit/Frameworks/libfribidi.xcframework/Info.plist",
    "libharfbuzz": "pods/FFmpegKit/Frameworks/libharfbuzz.xcframework/Info.plist",
}
for name in (
    "Libavcodec", "Libavdevice", "Libavfilter", "Libavformat", "Libavutil",
    "Libswresample", "Libswscale", "libdav1d", "libsrt", "gmp", "nettle",
    "hogweed", "gnutls",
):
    FRAMEWORKS[name] = f"pods/FFmpegKit/Frameworks/{name}.xcframework/Info.plist"


EXPECTED_VERSIONS = {
    "ios-native-latest": ("n8.1", "62.28.100"),
    "ios-native-dev": ("n9.0.2", "63.1.102"),
}


def verify(archive_path, manifest_path, release_tag):
    with zipfile.ZipFile(archive_path) as archive:
        manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
        embedded_manifest = json.loads(archive.read("release-manifest.json"))
        if embedded_manifest != manifest:
            raise ValueError("Release 外部清单与归档内清单不一致")
        if manifest.get("tag") != release_tag:
            raise ValueError("Release 清单标签与下载标签不匹配")
        fingerprint = manifest.get("fingerprint", {})
        if fingerprint.get("tag") != release_tag:
            raise ValueError("Release 构建指纹标签与下载标签不匹配")
        ffmpegkit_revision = fingerprint.get("ffmpegkit_revision", "")
        if not re.fullmatch(r"[0-9a-f]{40}", ffmpegkit_revision):
            raise ValueError("Release 的组件提交格式无效")
        sources = manifest.get("sources", {})
        for component, expected in (
            ("FFmpegKit", ffmpegkit_revision),
            ("Libass", ffmpegkit_revision),
        ):
            if sources.get(component) != expected:
                raise ValueError(f"Release 源码提交不匹配: {component}")
        expected_ffmpeg, expected_libavcodec = EXPECTED_VERSIONS.get(
            release_tag, EXPECTED_VERSIONS["ios-native-latest"]
        )
        if manifest.get("ffmpeg_version") != expected_ffmpeg:
            raise ValueError(f"Release FFmpeg 版本不是 {expected_ffmpeg}")
        if manifest.get("libav_versions", {}).get("libavcodec") != expected_libavcodec:
            raise ValueError("Release libavcodec ABI 版本不匹配")
        versions = json.loads(archive.read("pods/FFmpegKit/native-versions.json"))
        if versions.get("components") != manifest.get("sources"):
            raise ValueError("Release 清单的组件提交与 Pod 元数据不一致")

        for name, path in FRAMEWORKS.items():
            try:
                info = plistlib.loads(archive.read(path))
            except KeyError as error:
                raise ValueError(f"Release 缺少 XCFramework 元数据: {name}") from error
            libraries = info.get("AvailableLibraries", [])
            has_device = any(
                row.get("SupportedPlatform") == "ios"
                and "arm64" in row.get("SupportedArchitectures", [])
                for row in libraries
            )
            has_simulator = any(
                row.get("SupportedPlatform") == "ios"
                and row.get("SupportedPlatformVariant") == "simulator"
                and {"arm64", "x86_64"}.issubset(set(row.get("SupportedArchitectures", [])))
                for row in libraries
            )
            if not has_device:
                raise ValueError(f"{name} 缺少真机 arm64 slice")
            if not has_simulator:
                raise ValueError(f"{name} 缺少模拟器 arm64/x86_64 slice")


def main():
    if len(sys.argv) != 4:
        raise SystemExit("usage: verify_ios_native_release.py ZIP MANIFEST RELEASE_TAG")
    verify(sys.argv[1], sys.argv[2], sys.argv[3])


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, json.JSONDecodeError, zipfile.BadZipFile, ValueError) as error:
        raise SystemExit(str(error)) from error
