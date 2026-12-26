"""Snapshot only SvelteKit's public hashed files. Run immediately before and after a web rollout."""
import os
import subprocess
import tempfile
import time
from pathlib import Path

RETENTION = 14 * 86400


def publish(source: Path, public: Path) -> None:
    if not all(any((source / 'entry').glob(name)) for name in ('start.*.js', 'app.*.js')):
        raise ValueError('Missing SvelteKit entry points')
    root = public / '_app' / 'immutable'
    root.mkdir(parents=True, exist_ok=True)
    now = time.time()
    for asset in source.rglob('*'):
        if not asset.is_file() or asset.is_symlink() or asset.suffix in ('.map', '.br', '.gz'):
            continue
        target = root / asset.relative_to(source)
        target.parent.mkdir(parents=True, exist_ok=True)
        # Extraction occurs in a sibling temporary directory on this same filesystem.
        # Never serve a partially copied file. Refresh the age of unchanged shared chunks.
        asset.chmod(0o644)
        os.utime(asset, (now, now))
        os.replace(asset, target)
    for asset in root.rglob('*'):
        if asset.is_file() and asset.stat().st_mtime < now - RETENTION:
            asset.unlink()


if __name__ == '__main__':
    os.umask(0o022)  # Only the hashed public tree is mounted into nginx, read-only.
    with tempfile.TemporaryDirectory(dir='.') as staging:
        # Copy the immutable directory itself, not the complete client/server build.
        subprocess.run(['docker', 'compose', 'cp', os.environ.get('ASSET_SERVICE', 'web') + ':/app/build/client/_app/immutable', staging], check=True)
        publish(Path(staging) / 'immutable', Path('.deploy-assets'))
