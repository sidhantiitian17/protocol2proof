"""Exercise the built image over verified loopback TLS; synthetic and disposable only."""
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import httpx
from protocol2proof.shared_workbench import provision

def main():
    native=sys.argv[1:]==['--native']
    if not native and (len(sys.argv)!=1 or os.geteuid()!=10001):
        raise RuntimeError('Image smoke requires the unprivileged image user')
    if sys.flags.optimize:
        raise RuntimeError('Assertions must be enabled')
    # Input is an ephemeral self-signed localhost fixture, not operator credentials.
    payload=json.load(sys.stdin)
    with TemporaryDirectory() as tmp:
        root=Path(tmp); cert=root/'localhost.crt'; key=root/'localhost.key'
        cert.write_text(payload['cert']);key.write_text(payload['key']);key.chmod(0o600)
        state=root/'state' if native else Path('/state')
        tokens={role:provision(state,role,role,'smoke',['lantern:1']) for role in ('viewer','reviewer')}
        with socket.socket() as s:
            s.bind(('127.0.0.1',0));port=s.getsockname()[1]
        origin=f'https://localhost:{port}'
        proc=subprocess.Popen([sys.executable,'-m','protocol2proof.shared_workbench','--state-dir',
                              str(state),'serve','--port',str(port),'--cert',str(cert),'--key',str(key)])
        try:
            with httpx.Client(base_url=origin,verify=ssl.create_default_context(cafile=str(cert)),timeout=5,trust_env=False) as c:
                for _ in range(100):
                    if proc.poll() is not None: raise RuntimeError('App exited before accepting TLS')
                    try: c.get('/').raise_for_status(); break
                    except httpx.TransportError: time.sleep(.1)
                else: raise RuntimeError('TLS startup timed out')
                base='/shared/lantern/1/'
                for path in ('/','/shared.js','/shared.css'):
                    assert c.get(path).status_code==200
                assert c.get(base+'proposals').status_code==401
                for role in ('viewer','reviewer'):
                    session=c.post('/shared/session',headers={'Origin':origin},json=dict(user=role,key=tokens[role]))
                    h={'Origin':origin,'X-P2P-CSRF':session.raise_for_status().json()['csrf']}
                    r=next(p for p in c.get(base+'proposals').raise_for_status().json()['proposals'] if p['can_approve'])
                    body={k:r[k] for k in ('activity_id','proposal_sha256','revision')}
                    body.update(state='approved',reason='Synthetic image check',selected_forms=r['approvable_forms'][:1])
                    assert c.post(base+'proposal-decision',headers=h,json=body).status_code==(403 if role=='viewer' else 200)
                pin=c.get(base+'decision-snapshot').raise_for_status().json()['sha256']
                preview=c.get(base+'approved-artifacts',params=dict(preview='true',snapshot_sha256=pin)).raise_for_status().json()
                assert len(preview['reviewed_links']['crf_rows'])==1
                assert c.get(base+'approved-artifacts',params=dict(snapshot_sha256=pin,generation_sha256=preview['generation_sha256'],format='xlsx')).raise_for_status().content.startswith(b'PK')
        finally:
            proc.terminate()
            try:proc.wait(timeout=5)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
    print('PASS: synthetic verified TLS, viewer refusal, reviewer approval and pinned workbook')
if __name__=='__main__':main()
