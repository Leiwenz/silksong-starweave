"""Package an already validated private combination for the local player's own use."""
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
import hashlib,json,sys
base=Path(sys.argv[1]).resolve()
files={p.relative_to(base).as_posix():p for p in base.rglob('*') if p.is_file() and p.name!='game-path.txt'}
t=base.with_suffix(base.suffix+'.zip')
assert (base/'payload'/'manifest.json').is_file()
m=json.loads((base/'payload'/'manifest.json').read_text("utf-8-sig"))
assert set(files).issuperset(('Manage.ps1','安装.cmd','管理模组.ps1','织星说明.md'))
for name in files:
    assert '/' not in name or name.startswith(('payload/','第三方说明/'))
    assert not name.lower().endswith(('.dat','.bak','.log','.zip','.jpg'))
    assert all(n not in name.lower() for n in ['probe','silkpad','userprofile','userdata','game-path'])
with ZipFile(t,'x',compression=ZIP_DEFLATED,compresslevel=9) as z:
    for name,path in sorted(files.items()):z.write(path,name)
with ZipFile(t) as z:
    assert z.testzip() is None and set(z.namelist())==set(files)
    assert all(z.read(name)==file.read_bytes() for name,file in files.items())
print(m["Version"],m["MiyabiVersion"],len(files),t.stat().st_size,hashlib.sha256(t.read_bytes()).hexdigest())
