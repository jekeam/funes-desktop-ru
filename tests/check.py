"""Run with the installed runtime against an installed copy, no real profile writes."""
from pathlib import Path
import tempfile,sys,tomllib,zipfile
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'panel')]
from connector import inspect,connect
from install import restore
base=Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as d:
    p=Path(d)
    source=lambda:p
    (p/'sessions').mkdir()
    config=p/'config.toml'
    initial=b'[desktop]\n# keep this line\n'
    config.write_bytes(initial)
    assert not inspect(base,source)['connected']
    assert connect(base,source)['connected']
    result=config.read_bytes()
    assert result.startswith(initial)
    assert list(p.glob('config.toml.before-*'))[0].read_bytes()==initial
    assert tomllib.loads(result.decode())['mcp_servers']['funes_local']['args']==['mcp','local']
    assert connect(base,source)['connected'] and result==config.read_bytes()
    config.write_text('[mcp_servers.funes_local]\ncommand="other"',encoding='utf8')
    assert not inspect(base,source)['available']
    with zipfile.ZipFile(p/'test.zip','w') as z:
        z.writestr('work/memory/test','ok')
        z.writestr('settings/client/config.toml','ignored')
    restore(p/'test.zip',p/'restored')
    assert (p/'restored/memory/test').read_text()=='ok'
    assert not (p/'restored/settings').exists()
    with zipfile.ZipFile(p/'bad.zip','w') as z:
        z.writestr('work/memory/../../outside','bad')
    try:restore(p/'bad.zip',p/'bad')
    except ValueError:pass
    else:raise AssertionError('unsafe archive accepted')
print('OK: MCP, conflict detection, backup, repeat registration, ZIP validation')
