"""Verify an immutable architecture-specific Rosemary release candidate for Windows."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import zipfile
from pathlib import Path
from typing import cast

EXPECTED_FILES = frozenset(
    {
        'Rosemary/bin/rosemary.exe',
        'Rosemary/source.json',
        'Rosemary/LICENSE',
        'Rosemary/usage.md',
    }
)
SOURCE_PATTERN = re.compile(r'[0-9a-f]{40}\Z')
SUM_PATTERN = re.compile(r'([0-9a-f]{64})  ([^/\\\s]+)\Z')
ARCHES = frozenset({'arm64', 'x86_64'})


def verify(directory: Path, arch: str, source_commit: str) -> None:
    """Verify checksums, upstream identity, manifest and zip archive members."""
    if arch not in ARCHES or not SOURCE_PATTERN.fullmatch(source_commit):
        msg = 'Invalid Rosemary source commit or architecture'
        raise ValueError(msg)

    basename = f'Rosemary-Fleasion-{source_commit[:12]}-windows-{arch}'
    archive_path = directory / f'{basename}.zip'
    manifest_path = directory / f'{basename}.json'
    sums_path = directory / f'SHA256SUMS.{arch}'
    expected_names = {archive_path.name, manifest_path.name}
    expected_directory = expected_names | {sums_path.name}
    if {entry.name for entry in directory.iterdir()} != expected_directory or any(
        entry.is_symlink() for entry in directory.iterdir()
    ):
        msg = f'{arch}: unexpected or missing artifact files'
        raise ValueError(msg)

    checksums: dict[str, str] = {}
    for line in sums_path.read_text().splitlines():
        match = SUM_PATTERN.fullmatch(line)
        if match is None or match.group(2) in checksums:
            msg = f'{arch}: invalid or duplicate SHA256SUMS entry'
            raise ValueError(msg)
        checksums[match.group(2)] = match.group(1)
    if set(checksums) != expected_names:
        msg = f'{arch}: missing or unexpected SHA256SUMS entries'
        raise ValueError(msg)
    for path in (archive_path, manifest_path):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != checksums[path.name]:
            msg = f'{arch}: incorrect checksum for {path.name}'
            raise ValueError(msg)

    manifest_bytes = manifest_path.read_bytes()
    manifest_obj: object = json.loads(manifest_bytes)
    if not isinstance(manifest_obj, dict):
        msg = f'{arch}: manifest must be an object'
        raise TypeError(msg)
    manifest = cast('dict[str, object]', manifest_obj)
    expected = {
        'schema_version': 1,
        'source_commit': source_commit,
        'upstream_base': source_commit,
        'platform': 'windows',
        'arch': arch,
    }
    if any(manifest.get(key) != value for key, value in expected.items()):
        msg = f'{arch}: wrong source or runtime manifest identity'
        raise ValueError(msg)

    value = manifest.get('binary_sha256')
    if not isinstance(value, str) or not re.fullmatch(r'[0-9a-f]{64}', value):
        msg = f'{arch}: missing or invalid binary_sha256'
        raise ValueError(msg)

    with zipfile.ZipFile(archive_path, 'r') as bundle:
        members = bundle.infolist()
        paths = [member.filename for member in members if not member.is_dir()]
        if (
            len(paths) != len(EXPECTED_FILES)
            or set(paths) != EXPECTED_FILES
            or any(
                member.filename.startswith('/')
                or '..' in Path(member.filename).parts
                for member in members
            )
        ):
            msg = f'{arch}: unexpected zip archive content or paths'
            raise ValueError(msg)

        checks = {
            'Rosemary/source.json': hashlib.sha256(manifest_bytes).hexdigest(),
            'Rosemary/bin/rosemary.exe': manifest['binary_sha256'],
        }
        for name, expected_digest in checks.items():
            with bundle.open(name) as stream:
                digest = hashlib.file_digest(stream, 'sha256').hexdigest()
            if digest != expected_digest:
                msg = f'{arch}: archived {name} does not match its manifest'
                raise ValueError(msg)

    print(f'{arch}: verified {basename} (exact upstream {source_commit})')


def main() -> None:
    """Check an artifact downloaded from a GitHub Actions run."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', required=True, type=Path)
    parser.add_argument('--arch', required=True, choices=sorted(ARCHES))
    parser.add_argument('--source-commit', required=True)
    arguments = parser.parse_args()
    verify(arguments.directory, arguments.arch, arguments.source_commit)


if __name__ == '__main__':
    main()

