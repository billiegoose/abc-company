"""Restricted, cooperative recovery. No arbitrary command or payload entry point.

The flash adapter is intentionally limited to the reviewed task-14 scratch
contract. Other incidents need independent operator evidence; no inferred
permission to perform additional writes.
"""
import hashlib
import json
import os
from pathlib import Path
import re
from contextlib import contextmanager
from datetime import datetime, timezone
import subprocess
import time

import applepie

BASE = 0x3f0000
SIZE = 65536
TOTAL = 0x400000
LEGACY_AUTH = '022bd94175664ef9157a38d0e7a56ab4717d41aa702d0243f9c6c97576b441ee'
LEGACY_BACKUP = '2d82e496c9e857fc361f353d5cf50e9790902965ffd2eef53e7854dd605bac46'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message):
    if not condition:
        raise applepie.LeaseError(message)


def read_plan(directory):
    """Offline verification of immutable prior authorization and backup bytes."""
    directory = directory.resolve(strict=True)
    raw = (directory/'authorization.json').read_bytes()
    auth = json.loads(raw)
    before = (directory/'backup.bin').read_bytes()
    repeat = (directory/'repeat.bin').read_bytes()
    require(digest(raw) == LEGACY_AUTH, 'unrecognized prior authorization; no recovery writes permitted')
    require(len(before) == TOTAL and before == repeat and digest(before) == LEGACY_BACKUP,
            'backup differs from prior authorization')
    require(before[BASE+4:] == b'\xff'*(SIZE-4), 'unsupported restoration payload')
    require((directory/'initial-registers.bin').read_bytes() == b'\x00\x02', 'prior register evidence differs')
    restore = auth['operations'][-2:]
    require([(o['kind'], o['start'], o['length'], o['payload_sha256']) for o in restore] ==
            [('flash-erase', BASE, SIZE, None), ('flash-write', BASE, 4, digest(before[BASE:BASE+4]))],
            'restoration exceeds recorded scope')
    return auth, before, digest(raw)


def validate_current(before, current, registers):
    require(len(current) == TOTAL and current[:BASE] == before[:BASE],
            'outside-scratch bytes differ: stop, retain evidence, do not write')
    require(registers == b'\x00\x02', 'flash not idle or register state differs')


class Bridge:
    def __init__(self, engine, log):
        from pyftdi.bits import BitSequence
        self.engine, self.log, self.bits = engine, log, BitSequence

    def exchange(self, opcode, payload=b''):
        applepie.remaining(required=True)
        n = 1+len(payload)
        require(1 <= n <= 250, 'invalid bridge length')
        mode = int(n <= 32)
        header = bytes([((n & 31)<<3)|(mode<<1)|1])+(bytes([n>>5]) if not mode else b'')
        packet = bytes(int(f'{x:08b}'[::-1], 2) for x in header)+bytes([opcode])+payload+b'\x00'
        self.engine.write_ir(self.bits(2, length=6))
        self.engine.change_state('shift_dr')
        out = self.engine.shift_and_update_register(self.bits(bytes_=packet, msb=True, msby=True))
        self.engine.reset(); self.engine.sync()
        raw = bytes(out.tobytes(msb=True, msby=False)); index = len(header)+1
        data = bytes(((raw[i]<<1)&255)|(raw[i+1]>>7) for i in range(index,index+len(payload)))
        self.log.write(f'{datetime.now(timezone.utc).isoformat()} opcode={opcode:02x} tx={payload.hex()} rx={data.hex()}\n')
        self.log.flush()
        return data

    def registers(self):
        return self.exchange(5,b'\0')+self.exchange(0x35,b'\0')

    def read(self, address, length):
        require(0 <= address <= address+length <= TOTAL, 'read outside flash array')
        chunks=[]
        while length:
            count=min(length,240)
            chunks.append(self.exchange(3,address.to_bytes(3,'big')+bytes(count))[3:])
            address+=count; length-=count
        return b''.join(chunks)

    def mutate(self, opcode, payload, old):
        require((opcode,payload) in ((0xd8,BASE.to_bytes(3,'big')), (2,BASE.to_bytes(3,'big')+old)),
                'mutation outside prior restoration scope')
        require(self.registers()==b'\x00\x02', 'flash not idle')
        applepie.set_flash_write_pending(True)
        self.exchange(6)
        require(self.registers()==b'\x02\x02', 'write enable not confirmed')
        self.exchange(opcode,payload)
        deadline=time.monotonic()+30
        while True:
            regs=self.registers()
            if not regs[0]&1: break
            require(time.monotonic()<deadline,'flash busy; recovery remains unresolved')
            time.sleep(.02)
        require(regs==b'\x00\x02','unexpected final registers')
        applepie.set_flash_write_pending(False)


@contextmanager
def bridge(serial, log):
    from pyftdi.jtag import JtagEngine
    from pyftdi.ftdi import Ftdi
    from pyftdi.usbtools import UsbTools
    closed=applepie.reserve_usb()
    e=JtagEngine(trst=False,frequency=3_000_000)
    try:
        UsbTools.flush_cache(); e.configure('ftdi://0x0403:0x6010:'+serial+'/1')
        c=e._ctrl; c._ftdi.timeouts=(250,250); c._ftdi.set_latency_timer(1); c.direction=0xeb
        c._ftdi.write_data(bytes((Ftdi.SET_BITS_LOW,0xe8,0xeb,Ftdi.SET_BITS_HIGH,0,0x60)))
        e.reset(); j=Bridge(e,log)
        require(j.exchange(0x9f,bytes(3))==bytes.fromhex('010215'),'wrong flash JEDEC identity')
        yield j
    finally:
        with applepie.confirm_cleanup(): e.close(freeze=True); closed()


def restore_flash(auth, before, out, *, restore=False):
    from qualification_physical import validate_detection
    serial=auth['device']['ftdi_serial']
    require(re.fullmatch('[A-Za-z0-9_-]+',serial), 'invalid device identity')
    loader=Path('/usr/local/Cellar/openfpgaloader/1.1.1/bin/openFPGALoader')
    bit=loader.parent.parent/'share/openFPGALoader/spiOverJtag_xc7a35tcpg236.bit.gz'
    require(digest(loader.read_bytes())=='33104587fac833dafae281324b9858f4f5ca80bb7937dedfdabfbf5a30549c1b' and digest(bit.read_bytes())=='7fa2a5bb9445990939fbf4d84421f5c30f9e6e8f79737206cde309bd3efa0040', 'independent recovery tool or bridge differs')
    prefix=[str(loader),'--board','basys3','--ftdi-serial',serial]
    def run(name,args):
        p=out/(name+'.log')
        with p.open('x') as f: applepie.run_hardware(prefix+args,stdout=f,stderr=subprocess.STDOUT)
        return p.read_text()
    def dump(name):
        p=out/(name+'.bin')
        t=run(name,['--dump-flash','--offset','0','--file-size',str(TOTAL),'--skip-reset',str(p)])
        require(all(x in t for x in ('SOJ version: 2.000000','Jedec ID          : 01','memory type       : 02','memory capacity   : 15')), 'independent bridge identity differs')
        data=p.read_bytes(); require(len(data)==TOTAL,'incomplete flash dump'); return data
    validate_detection(run('detect',['--detect']))
    current=dump('current'); repeat=dump('current-repeat')
    require(current==repeat,'independent current dumps differ')
    with (out/'registers-before.log').open('x') as log, bridge(serial,log) as j:
        registers=j.registers()
    validate_current(before,current,registers)
    if current!=before:
        require(restore,'diagnostic only: restoration required; request separate scoped restoration approval')
        with (out/'restore.log').open('x') as log, bridge(serial,log) as j:
            require(j.read(BASE,SIZE)==current[BASE:], 'scratch changed after independent dump')
            j.mutate(0xd8,BASE.to_bytes(3,'big'),before[BASE:BASE+4])
            require(j.read(BASE,SIZE)==b'\xff'*SIZE, 'scratch erase not verified')
            j.mutate(2,BASE.to_bytes(3,'big')+before[BASE:BASE+4],before[BASE:BASE+4])
            require(j.read(BASE,SIZE)==before[BASE:], 'scratch program not verified')
    final=dump('final'); final_repeat=dump('final-repeat')
    with (out/'registers-after.log').open('x') as log, bridge(serial,log) as j:
        registers=j.registers()
    validate_current(before,final,registers)
    require(final==final_repeat==before,'complete restoration not verified')


def cli(args):
    session=applepie.session_id()
    if args.action=='inspect':
        status=applepie.request(session,'status')['lease_status']
        print(json.dumps(status,indent=2)); return
    auth=before=None
    if args.plan:
        auth,before,identity=read_plan(args.plan)
        plan=('restore:' if args.restore else 'diagnose:')+identity
    else:
        require(not args.restore,'restoration requires exact prior authorization')
        require(args.evidence is not None,'supply independent operator evidence file, or a supported prior authorization directory')
        plan='operator-evidence:'+digest(args.evidence.read_bytes())
    response=applepie.request(session,'recovery_request',plan=plan)
    recovery=response.get('recovery',{})
    if 'recovery_token' not in response:
        print('Recovery requested. Operator: review incident and exact plan in APPLEPIE, then approve. Repeat this command.'); return
    token=applepie.token(response['recovery_token'])
    root=Path.home()/'.yardmaster/resources/abc-company'
    out=applepie.app_directory()/'recovery-evidence'/str(applepie.token(recovery['attempt']['id']))
    with applepie.controller_fence(root) as fd:
        out.mkdir(mode=0o700,parents=True,exist_ok=False)
        deadline=time.monotonic()+600
        applepie.request(session,'recovery_begin',recovery_token=token)
        class Active:
            uncertain=False
            flash_write_pending=False
            uart_handles=0
            usb_handles=0
        active=Active()
        active.deadline=deadline
        ctx=applepie._ACTIVE.set(active)
        fence=applepie._RECOVERY_FENCE.set(fd)
        try:
            if auth is not None:
                raw = (args.plan/'authorization.json').read_bytes()
                require(digest(raw)==LEGACY_AUTH, 'authorization changed since approval')
                (out/'authorization.json').write_bytes(raw)
                restore_flash(auth,before,out,restore=args.restore)
            else:
                evidence=args.evidence.read_bytes()
                require(plan=='operator-evidence:'+digest(evidence),'evidence changed since approval')
                (out/'operator-evidence.txt').write_bytes(evidence)
            require(time.monotonic() < deadline, 'recovery deadline expired')
            require(not (active.uncertain or active.flash_write_pending or active.uart_handles or active.usb_handles),'unconfirmed cleanup')
            result='verified'
        except BaseException as exc:
            result='failed'
            (out/'failure.txt').write_text(type(exc).__name__+': '+str(exc))
            raise
        finally:
            applepie._RECOVERY_FENCE.reset(fence)
            applepie._ACTIVE.reset(ctx)
            manifest={p.name:digest(p.read_bytes()) for p in sorted(out.iterdir()) if p.is_file()}
            (out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
            for path in out.iterdir():
                if path.is_file():
                    with path.open('rb') as stream: os.fsync(stream.fileno())
            applepie.request(session,'recovery_report',recovery_token=token,result=result,evidence=str(out))
    print('Recovery evidence retained; operator final review required:',out)
