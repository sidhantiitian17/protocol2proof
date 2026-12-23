"""Kernel-state preflight in the actual proof container, before opening fixtures or starting CORE."""
import json
import os
import socket
import tempfile
from pathlib import Path

CAP = 8 * 1024**3
REASONS = ('IDENTITY','PRIVILEGES','NETWORK','ROOTFS','TMPFS','LIMITS','CREDENTIALS','LOCAL_IPC','UNOBSERVED')
def classify(uid, gid, status, interfaces, mounts, size, memory, pids, cpu, env, sock_absent):
    if uid != [65534]*4 or gid != [65534]*4 or 0 in status['Groups']: return 'IDENTITY'
    if any(status[k] != 0 for k in ('CapInh','CapPrm','CapEff','CapBnd','CapAmb')) or status['NoNewPrivs'] != 1 or status['Seccomp'] != 2: return 'PRIVILEGES'
    if set(interfaces) != {'lo'}: return 'NETWORK'
    if any('ro' not in mounts[n][1] for n in ('/','/proof')): return 'ROOTFS'
    typ,opts = mounts['/tmp']
    if typ != 'tmpfs' or not {'rw','nosuid','nodev'} <= opts or not 0 < size <= CAP: return 'TMPFS'
    if memory != CAP or pids != 512 or cpu[0] != 2*cpu[1] or cpu[1] <= 0: return 'LIMITS'
    if not sock_absent or set(env) - {'PATH','HOME','LANG','PYTHONDONTWRITEBYTECODE','PWD','SHLVL','_','LC_CTYPE'}: return 'CREDENTIALS'
    return None

def run():
    p=Path('/proc/self/status').read_text()
    raw=dict(line.split(':',1) for line in p.splitlines() if ':' in line)
    status={k:int(raw[k],16) for k in ('CapInh','CapPrm','CapEff','CapBnd','CapAmb')}
    status.update(Groups=list(map(int,raw['Groups'].split())),Seccomp=int(raw['Seccomp']),NoNewPrivs=int(raw['NoNewPrivs']))
    mounts={}
    for line in Path('/proc/self/mountinfo').read_text().splitlines():
        left,right=line.split(' - ',1); fields=left.split()
        mounts[fields[4]]=(right.split()[0],set(fields[5].split(',')))
    cg=Path('/sys/fs/cgroup'); fs=os.statvfs('/tmp')
    reason=classify(list(map(int,raw['Uid'].split())),list(map(int,raw['Gid'].split())),status,os.listdir('/sys/class/net'),mounts,fs.f_blocks*fs.f_frsize,int((cg/'memory.max').read_text()),int((cg/'pids.max').read_text()),list(map(int,(cg/'cpu.max').read_text().split())),os.environ,not Path('/var/run/docker.sock').exists())
    if reason: return reason
    try:
        with tempfile.TemporaryDirectory() as d, socket.socket(socket.AF_UNIX) as server, socket.socket(socket.AF_UNIX) as client:
            server.settimeout(2); client.settimeout(2); server.bind(d+'/s'); server.listen(1); client.connect(d+'/s')
            conn,_=server.accept()
            with conn:
                conn.settimeout(2);client.sendall(b'x')
                if conn.recv(1)!=b'x':return 'LOCAL_IPC'
    except OSError:return 'LOCAL_IPC'
    return None
if __name__=='__main__':
    try: reason=run()
    except (OSError, ValueError, KeyError, IndexError): reason='UNOBSERVED'
    print(json.dumps({'managed_preflight': reason or 'CONFIRMED'}),flush=True)
    raise SystemExit(3 if reason else 0)

