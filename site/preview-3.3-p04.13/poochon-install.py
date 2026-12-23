import hashlib, os, pathlib, stat, subprocess, sys, tempfile, zipfile
EXPECTED = '281dc607ed45baa5f7cd1193a286ac75717b0b4e145991aef4d5a1224e424bb7'
ALLOWED = ('LICENSE', 'install.py', 'poochon/SKILL.md', 'poochon/ASSURANCE.md', 'poochon/check.py', 'poochon/display.py', 'poochon/obligations.py', 'poochon/room.py', 'poochon/session.py')
if sys.version_info < (3, 10):
    raise SystemExit('Python 3.10+ is required')
import argparse
args=argparse.ArgumentParser()
scope=args.add_mutually_exclusive_group(required=True)
scope.add_argument('--project',help='Existing Git project root')
scope.add_argument('--user',action='store_true',help='User-wide Skill')
change=args.add_mutually_exclusive_group()
change.add_argument('--remove',action='store_true')
change.add_argument('--upgrade',action='store_true')
options=args.parse_args()
target=['--user'] if options.user else ['--project',str(pathlib.Path(options.project).absolute())]
archive=pathlib.Path(__file__).absolute().with_name('poochon-preview.zip')
if not archive.is_file() or archive.is_symlink():
    raise SystemExit('Keep the reviewed poochon-preview.zip next to this file.')
if archive.stat().st_size > 4_000_000:
    raise SystemExit('Archive too large')
import io
raw = archive.read_bytes()
if hashlib.sha256(raw).hexdigest() != EXPECTED:
    raise SystemExit('Archive SHA-256 does not match the reviewed page')
with zipfile.ZipFile(io.BytesIO(raw)) as z:
    entries = z.infolist()
    dirs = [i for i in entries if i.is_dir()]
    if dirs and (len(dirs) != 1 or dirs[0].filename != 'poochon/' or dirs[0].file_size or
                 (dirs[0].external_attr >> 16 and not stat.S_ISDIR(dirs[0].external_attr >> 16))):
        raise SystemExit('Unexpected directory')
    entries = [i for i in entries if not i.is_dir()]
    if len(entries) != len(ALLOWED) or [i.filename for i in entries] != list(ALLOWED):
        if len(entries) != len(ALLOWED) or set(i.filename for i in entries) != set(ALLOWED):
            raise SystemExit('Archive file allowlist differs')
    contents = {}
    for info in entries:
        name = info.filename
        mode = (info.external_attr >> 16) & 0xffff
        if name not in ALLOWED or name.startswith('/') or '..' in pathlib.PurePosixPath(name).parts or info.is_dir():
            raise SystemExit('Unsafe archive path')
        if info.flag_bits & 1 or (mode and not stat.S_ISREG(mode)):
            raise SystemExit('Archive has encrypted or non-regular entry')
        if info.file_size > 2_000_000 or info.compress_size > 4_000_000:
            raise SystemExit('Archive entry too large')
        data = z.read(info)
        if len(data) != info.file_size:
            raise SystemExit('Archive entry size mismatch')
        contents[name] = data
    if set(contents) != set(ALLOWED) or sum(map(len, contents.values())) > 8_000_000:
        raise SystemExit('Archive inventory exceeds reviewed limits')
with tempfile.TemporaryDirectory(prefix='poochon-verified-') as temp:
    base = pathlib.Path(temp)
    for name, data in contents.items():
        path = base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    action=['--remove'] if options.remove else ['--upgrade'] if options.upgrade else []
    result = subprocess.run([sys.executable, '-ISB', str(base / 'install.py'),*target,*action],check=False)
    raise SystemExit(result.returncode)
