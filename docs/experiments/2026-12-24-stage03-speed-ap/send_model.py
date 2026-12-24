from pathlib import Path
import hashlib
import sys
import base64
import re
sys.path.insert(0,'tools/s100')
from serial_console import Console
path = Path(sys.argv[1]).resolve()
remote = '/home/sunrise/.stage03-speed.raZcEA/'+path.name
data = path.read_bytes()
digest = hashlib.sha256(data).hexdigest()
c = Console()
try:
    c.connect()
    out = c.run(f"if test -f {remote}; then wc -c < {remote}; else echo 0; fi")
    offset = int(re.search(r'(?m)^(\d+)$',out)[1])
    if offset:
        assert offset<=len(data) and hashlib.sha256(data[:offset]).hexdigest() in c.run('sha256sum '+remote)
    while offset<len(data):
        chunk = data[offset:offset+1048576]
        encoded = base64.b64encode(chunk)
        name = remote+'.part'+str(offset)
        c.run('stty -echo')
        try:
            c.ser.write(f'cat > {name}\r'.encode())
            c.ser.flush()
            import time
            time.sleep(.2)
            for i in range(0,len(encoded),512):
                c.ser.write(encoded[i:i+512]+b'\n')
                c.ser.flush()
            c.ser.write(b'\x04')
            c.ser.flush()
            c.read_until_prompt()
        finally:
            c.run('stty echo',verify_echo=False)
        h = hashlib.sha256(chunk).hexdigest()
        output = c.run(f'base64 -d {name} > {name}.bin && sha256sum {name}.bin')
        if h not in output:
            raise RuntimeError('transfer error at '+str(offset))
        out = c.run(f'cat {name}.bin >> {remote} && rm -f {name} {name}.bin && wc -c < {remote}')
        offset += len(chunk)
        assert str(offset) in out.splitlines()
        print(offset,len(data),flush=True)
    assert digest in c.run('sha256sum '+remote)
    print('verified',digest,flush=True)
    print(c.run(f'cd /home/sunrise/.stage03-speed.raZcEA && python3 -u run_board.py {path.name} fixtures.npz {path.stem}.json > {path.stem}.log 2>&1 &'))
finally:
    c.close()
