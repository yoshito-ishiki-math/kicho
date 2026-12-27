"""Append artifact hashes and installed TeX tool versions to a Kicho manifest."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time


VERSION_TTL = 24 * 60 * 60


def hashes(root, excluded=None):
    result = {}
    for directory, names, files in os.walk(root, followlinks=False):
        names[:] = sorted(name for name in names
                          if not (Path(directory) / name).is_symlink())
        for name in sorted(files):
            path = Path(directory) / name
            if path == excluded or path.is_symlink() or not path.is_file():
                continue
            digest = hashlib.sha256()
            with path.open('rb') as source:
                for chunk in iter(lambda: source.read(1024 * 1024), b''):
                    digest.update(chunk)
            result[path.relative_to(root).as_posix()] = digest.hexdigest()
    return dict(sorted(result.items()))


def version_cache_path():
    if os.environ.get('KICHO_NO_CACHE') == '1':
        return None
    try:
        if 'KICHO_CACHE_DIR' in os.environ:
            directory = Path(os.environ['KICHO_CACHE_DIR'])
        else:
            base = Path(os.environ.get('XDG_CACHE_HOME', ''))
            if not base.is_absolute():
                base = Path.home() / ('Library/Caches' if sys.platform == 'darwin' else '.cache')
            directory = base / 'kicho'
        if not directory.is_absolute():
            return None
        directory = directory.resolve()
        if directory.is_relative_to(Path.cwd()):
            return None
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = directory.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o022:
            return None
        path = directory / 'tool-versions-v1.json'
        if path.is_symlink() or (path.exists() and not path.is_file()):
            return None
        return path
    except (OSError, RuntimeError):
        return None


def read_versions(path):
    if path is not None:
        try:
            if path.stat().st_size <= 128 * 1024:
                data = json.loads(path.read_text(encoding='utf-8'))
                if isinstance(data, dict):
                    return data
        except (OSError, ValueError, RecursionError):
            pass
    return {}


def write_versions(path, entries):
    # Readers see either the old or the complete new file, even during parallel exports.
    try:
        fd, name = tempfile.mkstemp(dir=path.parent)
        try:
            with os.fdopen(fd, 'w', encoding='ascii') as output:
                json.dump(entries, output)
            os.replace(name, path)
        finally:
            Path(name).unlink(missing_ok=True)
    except OSError:
        pass  # A read-only or full cache must never block an export.


def executable_key(executable, flag):
    info = os.stat(executable)
    return [executable, os.path.realpath(executable), flag, info.st_dev, info.st_ino,
            info.st_size, info.st_mtime_ns, info.st_ctime_ns]


def cached_version(entry, key, now):
    if not isinstance(entry, dict) or entry.get('key') != key:
        return None
    checked, version = entry.get('checked'), entry.get('version')
    if (isinstance(checked, int) and 0 <= now - checked < VERSION_TTL
            and isinstance(version, str) and version.strip() and len(version) <= 512
            and version.splitlines() == [version] and version.isprintable()):
        return version
    return None


def tool_versions():
    path = version_cache_path()
    previous = read_versions(path)
    result, entries = {}, {}
    # Resolve PATH relative to the isolated probe directory, including empty
    # entries. Invoke the original name, since TeX engines can share a binary.
    with tempfile.TemporaryDirectory(prefix='kicho-tool-versions-') as directory:
        search = os.pathsep.join(os.path.join(directory, p) for p in os.get_exec_path())
        for tool, flag in (('latexmk', '-v'), ('lualatex', '--version'),
                           ('pdflatex', '--version'), ('xelatex', '--version'),
                           ('biber', '--version')):
            result[tool] = None
            executable = shutil.which(tool, path=search)
            if executable is None:
                continue
            try:
                key = executable_key(executable, flag)
                now = int(time.time())
                version = cached_version(previous.get(tool), key, now)
                if version:
                    result[tool] = version
                    entries[tool] = previous[tool]
                    continue
                process = subprocess.run([executable, flag], capture_output=True, text=True,
                                         errors='replace', timeout=5, cwd=directory)
                lines = (process.stdout + process.stderr).strip().splitlines()
                if process.returncode == 0 and lines:
                    result[tool] = lines[0][:512]
                    if path is not None and executable_key(executable, flag) == key:
                        entries[tool] = dict(key=key, checked=now, version=result[tool])
            except (OSError, subprocess.TimeoutExpired):
                pass
    if path is not None and entries != previous:
        write_versions(path, entries)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--root', required=True, type=Path)
    parser.add_argument('--sources', type=Path)
    parser.add_argument('--pdf-status', choices=('stale', 'no_newer_inputs', 'missing', 'unknown'))
    parser.add_argument('--newer-input')
    args = parser.parse_args()
    if args.manifest.is_symlink():
        parser.error('manifest must not be a symbolic link')
    root = args.root.resolve(strict=True)
    manifest = args.manifest.resolve(strict=True)
    manifest.relative_to(root)
    record = json.loads(manifest.read_text(encoding='utf-8'))
    record['schema_version'] = 2
    record['files'] = hashes(root, manifest)
    if args.pdf_status:
        record['pdf_status'] = args.pdf_status
        record['newer_input'] = args.newer_input or None
    if args.sources is not None:
        record['source_files'] = hashes(args.sources.resolve(strict=True))
    record['tools'] = tool_versions()
    manifest.write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n',
                        encoding='utf-8')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError) as error:
        print(f'Error: could not record artifact provenance: {error}', file=sys.stderr)
        sys.exit(1)
