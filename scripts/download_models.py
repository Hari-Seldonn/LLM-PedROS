#!/usr/bin/env python3
"""Download reference models, checking hashes before using them."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tarfile
import tempfile
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]


def sha256(path):
    result = hashlib.sha256()
    with path.open('rb') as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            result.update(chunk)
    return result.hexdigest()


def verify(path, expected):
    if not path.is_file() or sha256(path) != expected:
        raise RuntimeError(f'Model missing or SHA-256 mismatch: {path.name}')


def prepare_asr(root, config, verify_only):
    directory = root / config['directory']
    try:
        for filename, expected in config['files'].items():
            verify(directory / filename, expected)
        print('ASR model: verified')
        return
    except RuntimeError:
        if verify_only:
            raise
    with tempfile.TemporaryDirectory(prefix='voice-robot-model-') as temporary:
        archive = Path(temporary) / 'asr.tar.bz2'
        print('Downloading ASR model from the official release...')
        request = Request(config['archive_url'], headers={'User-Agent': 'voice-pedestrian-robot'})
        with urlopen(request, timeout=90) as response, archive.open('wb') as output:
            shutil.copyfileobj(response, output)
        verify(archive, config['archive_sha256'])
        # Read only the explicitly allowlisted regular files. Never extract paths from the archive.
        with tarfile.open(archive, 'r:bz2') as bundle:
            for filename, expected in config['files'].items():
                member = bundle.getmember(config['directory'] + '/' + filename)
                if not member.isfile():
                    raise RuntimeError('Expected a regular model file: ' + filename)
                staged = Path(temporary) / filename
                with bundle.extractfile(member) as source, staged.open('wb') as output:
                    shutil.copyfileobj(source, output)
                verify(staged, expected)
            directory.mkdir(parents=True, exist_ok=True)
            for filename in config['files']:
                shutil.copyfile(Path(temporary) / filename, directory / filename)
    print('ASR model: downloaded and verified')


def prepare_yolo(root, config, verify_only):
    target = root / config['filename']
    if not target.is_file() and not verify_only:
        from ultralytics.utils.downloads import attempt_download_asset
        print('Downloading YOLO weights using the official Ultralytics downloader...')
        attempt_download_asset(str(target))
    verify(target, config['sha256'])
    print('YOLO model: verified')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--directory', type=Path, default=(
        Path.home() / '.cache' / 'voice-pedestrian-robot'))
    parser.add_argument('--only', choices=('all', 'asr', 'yolo'), default='all')
    parser.add_argument('--verify-only', action='store_true')
    args = parser.parse_args()
    root = args.directory.expanduser().resolve()
    if not args.verify_only:
        root.mkdir(parents=True, exist_ok=True)
    config = json.loads((ROOT / 'models' / 'manifest.json').read_text(encoding='utf-8'))
    if args.only in ('all', 'asr'):
        prepare_asr(root, config['asr'], args.verify_only)
    if args.only in ('all', 'yolo'):
        prepare_yolo(root, config['yolo'], args.verify_only)
    print('Model directory:', root)


if __name__ == '__main__':
    main()
