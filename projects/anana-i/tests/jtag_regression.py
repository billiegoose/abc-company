"""Independent host-generated scan vectors and GHDL BSCAN/CDC benches."""
import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path
from anana_i.jtag import framing as w
from test_live_jtag_vhdl import SUPPORT
from filesystem_regression import elaborate, run
from journal_vectors import reference as abi, flash_fixture, row, digest
from PY_TO_LOGIC import _sanitize_vhdl_name
from anana_i.inspection_host import decode_inspection

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def literal(raw):
    return 'x"'+raw[::-1].hex()+'"'


def request(op, **fields):
    # Independent frozen ABI encoder: no hardware layout or struct packing.
    dest = (2,) if op in (1,2,3,4) else (5,) if op < 48 else (6,)
    return abi.encode('request', dict(abi.blank('request'), version=2, opcode=op, domain=101,
                         destination=abi.address(dest), endpoint_incarnation=1, **fields))


def named(op, name, **kw):
    return request(op, selector=1, name=name.ljust(32,b'\0'), name_length=len(name), **kw)


SCAN = '''
    procedure tick(n : natural := 1) is begin
      for j in 1 to n loop clk <= '0'; wait for 3 ns; clk <= '1'; wait for 3 ns; end loop;
      clk <= '0'; wait for 1 ns;
    end;
    procedure exchange(value : cell_t; variable rx : out cell_t; n : natural := 1280;
                       half_period : time := 1 ns; concurrent_clk : boolean := false) is
      procedure pulse is begin
        drck(2) <= '0'; wait for half_period; drck(2) <= '1';
        if concurrent_clk then tick; end if;
        wait for half_period; drck(2) <= '0'; wait for half_period;
      end;
    begin
      rx := (others => '0'); sel(2) <= '1'; cap(2) <= '1'; pulse;
      cap(2) <= '0'; shift(2) <= '1'; wait for half_period;
      for i in 0 to n-1 loop
        if i < 1280 then rx(i) := tdo(2); tdi(2) <= value(i);
        else tdi(2) <= '0'; end if;
        pulse;
      end loop;
      shift(2) <= '0'; wait for half_period; upd(2) <= '1'; wait for half_period;
      upd(2) <= '0'; wait for half_period;
    end;
    procedure rpc(value : cell_t; expected : natural; variable rx : out cell_t;
                  wait_clocks : natural := 12) is
      variable dummy : cell_t;
      variable line_out : line;
    begin
      exchange(ZERO_CELL,dummy); exchange(value,dummy); tick(wait_clocks);
      for attempt in 1 to 4 loop
        exchange(ZERO_CELL,rx); exit when rx(255 downto 224) = value(255 downto 224);
        tick(140);
      end loop;
      assert rx(31 downto 0) = x"314a4e41" and rx(39 downto 32) = value(39 downto 32)
        and rx(255 downto 224) = value(255 downto 224) report "RPC response/cookie watchdog" severity failure;
      assert unsigned(rx(47 downto 40)) = expected report "RPC status " & integer'image(to_integer(unsigned(rx(47 downto 40)))) severity failure;
      hwrite(line_out,rx); writeline(trace,line_out);
    end;
    variable rx, dummy : cell_t;
'''


class Script:
    def __init__(self):
        self.cookie = 0
        self.commands = []
        self.replies = []
        self.domain = 101
        self.transactions = {}

    def cmd(self, kind, seq=0, status=0, body=b'', offset=0, clocks=12, check=None, domain=101):
        self.cookie += 1
        data = w.command(kind,self.cookie,seq,domain if kind!=w.STATUS else 0,offset,body)
        self.commands.append(f'rpc({literal(data)},{status},rx,{clocks});')
        self.replies.append((self.cookie,kind,seq,status,offset,check,self.domain))
        if kind == w.SUBMIT and status == w.OK:
            self.transactions[(self.domain,seq)] = body[1]
        return data

    def terminal(self, seq, status, data, clocks=12):
        self.cmd(w.TERMINAL,seq,clocks=clocks,check=('terminal',status,len(data)))
        for offset in range(0,len(data),128):
            self.cmd(w.PAGE,seq,offset=offset,clocks=150,check=data[offset:offset+128])
        self.cmd(w.RELEASE,seq)

    def check(self, path):
        lines=path.read_text().splitlines()
        assert len(lines)==len(self.replies),(len(lines),len(self.replies))
        for line,(cookie,kind,seq,status,offset,expected,domain) in zip(lines,self.replies):
            reply=w.decode(bytes.fromhex(line)[::-1])
            assert (reply.cookie,reply.kind,reply.sequence,reply.status,reply.offset,reply.domain)==(cookie,kind,seq,status,offset,domain),reply
            if isinstance(expected,bytes): assert reply.data==expected,(reply,expected)
            elif expected and expected[0]=='terminal':
                decoded=abi.decode('response',reply.data)
                assert decoded['status']==expected[1] and decoded['length']==expected[2] and decoded['domain']==domain and decoded['transaction']==self.transactions[(domain,seq)],decoded
            elif expected and expected[0]=='status':
                high=int.from_bytes(reply.data[:8],'little')
                assert (high,*reply.data[8:10],int.from_bytes(reply.data[10:12],'little'))==expected[1:],reply


def bench(folder, script, extra, declarations='', before='', integrated=False):
    top=(folder/'vhdl/top/top.vhd').read_text()
    ports=re.findall(r'^(\w+) : (in|out) ([^;\n]+)[;\n]',top,re.M)
    signals=[]; mappings=['clk_100p0 => clk']
    for n,d,t in ports:
        if n=='clk_100p0':continue
        initial = '' if d=='out' else ' := '+("(others => '0')" if t.startswith('unsigned') else t+'_NULL')
        signals.append(f'signal {n} : {t}{initial};'); mappings.append(f'{n} => {n}')
    return '''library ieee; use ieee.std_logic_1164.all; use ieee.numeric_std.all;
use ieee.std_logic_textio.all; use std.textio.all; use work.c_structs_pkg.all; use work.bscan_test.all;
entity tb is end; architecture test of tb is
signal clk : std_logic := '0';
subtype cell_t is std_logic_vector(1279 downto 0);
constant ZERO_CELL : cell_t := (others => '0');
file trace : text open write_mode is "scan-trace.txt";
'''+ '\n'.join(signals)+declarations+'\nbegin\ndut : entity work.top port map ('+', '.join(mappings)+');\n'+before+'\nprocess\n'+SCAN+extra+'\nbegin\n'+'\n'.join(script.commands)+'''\nreport "JTAG SCAN PASS"; std.env.stop; wait; end process; end architecture;\n'''


def standalone(folder):
    s=Script(); s.commands += ["reset <= \"1\"; domain <= to_unsigned(101,64); tick(3); reset <= \"0\"; mounted <= \"1\"; tick(3);"]
    s.cmd(w.STATUS,check=('status',0,0,1,0))
    r=request(1,selector=1,length=8191,transaction=7)
    s.commands.append('mounted <= "0"; fault <= to_unsigned(257,16); tick;')
    s.cmd(w.STATUS,check=('status',0,0,0,257))
    s.cmd(w.SUBMIT,1,body=r,status=w.INTERNAL)
    s.commands.append('fault <= to_unsigned(0,16); tick;')
    s.cmd(w.SUBMIT,1,body=r,status=w.NOT_READY)
    s.commands.append('mounted <= "1"; tick;')
    s.cookie+=1; malformed=w.command(w.SUBMIT,s.cookie,1,101,request=r)
    s.commands += [f'exchange({literal(malformed)},dummy,1279); tick(20); exchange({literal(malformed)},dummy,1281); tick(20);',
                   "assert result.valid = 0 report \"partial/overflow scan admitted\" severity failure;"]
    bad=bytearray(w.command(w.SUBMIT,0x123,1,101,request=r));bad[6]=1
    s.commands += [f'rpc({literal(bytes(bad))},3,rx);']
    s.replies.append((0x123,w.SUBMIT,1,w.MALFORMED,0,None,101))
    s.cmd(w.SUBMIT,1,body=named(32,b"f",subject_application=10,subject_incarnation=1,rights=1),status=w.DENIED)
    raw_flash=bytearray(r); raw_flash[4:12]=abi.address((1,))
    s.cmd(w.SUBMIT,1,body=bytes(raw_flash),status=w.DENIED)
    s.cmd(w.SUBMIT,1,body=r)
    s.commands += ['assert result.valid = 1 and result.request.transaction = 7 and result.attest.source = 769 severity failure;',
                   # Application clock stopped while a second command is shifted; no mailbox overwrite.
                   f'exchange({literal(w.command(w.SUBMIT,0x124,2,101,request=r))},dummy,1280,2 ns);',
                   f'exchange({literal(w.command(w.DISCONNECT,0x125,1,101))},dummy,1280,1 ns); tick(12);',
                   'assert result.valid = 1 and result.request.transaction = 7 severity failure;']
    # The pending SUBMIT(2) is BUSY; the immediately following disconnect was not accepted.
    s.cmd(w.CANCEL,1)
    s.commands += ['assert result.control_valid = 0 severity failure;',
                   'request_ready <= "1"; tick; request_ready <= "0"; tick;',
                   'assert result.control_valid = 1 and result.control.opcode = 64 and result.control.transaction = 7 severity failure;',
                   'cancel_ready <= "1"; tick; cancel_ready <= "0";',
                   'response.version <= to_unsigned(2,8); response.transaction <= to_unsigned(7,8); response.domain <= domain; response.status <= to_unsigned(13,8); response_valid <= "1"; tick; response_valid <= "0";']
    s.terminal(1,13,b'')
    s.cmd(w.SUBMIT,1,status=w.STALE,body=r)
    s.cmd(w.SUBMIT,2,body=r)
    s.cmd(w.SUBMIT,3,status=w.BUSY,body=r)
    s.commands += ['request_ready <= "1"; tick; request_ready <= "0";',
        'for i in 0 to 8190 loop assert result.payload_ready = 1 severity failure; payload_valid <= "1"; payload.transaction <= to_unsigned(7,8); payload.data <= to_unsigned(i mod 251,8); tick; end loop;',
        'payload_valid <= "0"; response.status <= to_unsigned(0,8); response.length <= to_unsigned(8191,16); response_valid <= "1"; tick; response_valid <= "0";']
    s.cmd(w.TERMINAL,2,check=('terminal',0,8191))
    for offset in (0,127,8064,8190):
        s.cmd(w.PAGE,2,offset=offset,clocks=150,check=bytes(i%251 for i in range(offset,min(offset+128,8191))))
    s.cmd(w.PAGE,2,offset=8191,status=w.NO_RESULT)
    s.cmd(w.RELEASE,2)
    s.cmd(w.SUBMIT,3,body=r)
    s.commands += ['request_ready <= "1"; tick; request_ready <= "0";']
    s.cmd(w.DISCONNECT,3)
    s.commands += ['cancel_ready <= "1"; tick; cancel_ready <= "0"; response.status <= to_unsigned(13,8); response.length <= to_unsigned(0,16); response_valid <= "1"; tick; response_valid <= "0";']
    s.cmd(w.STATUS,check=('status',3,0,1,0))
    s.cmd(w.CANCEL,3,status=w.STALE)
    s.cmd(w.SUBMIT,4,body=r)
    s.commands += ['request_ready <= "1"; tick; request_ready <= "0";',
        'payload_valid <= "1"; tick(8192); payload_valid <= "0";',
        'response.length <= to_unsigned(8191,16); response_valid <= "1"; tick; response_valid <= "0";']
    s.cmd(w.PAGE,4,status=w.INTERNAL)
    s.commands += ['rst(2) <= \'1\'; tick(100); rst(2) <= \'0\';']
    s.cmd(w.STATUS,check=('status',4,3,3,0))
    s.commands.append('reset <= "1"; tick(3); domain <= to_unsigned(102,64); reset <= "0"; tick(3);')
    s.domain=102
    s.cmd(w.SUBMIT,5,body=r,status=w.STALE)
    s.cmd(w.STATUS,check=('status',0,0,1,0))
    # Different concurrent scan/system clock ratios; TAP reset is not fabric reset.
    s.commands += [f'exchange({literal(w.command(w.STATUS,0x126))},dummy,1280,7 ns,true); tick(10);',
                   'exchange(ZERO_CELL,dummy,1280,1 ns,true); exchange(ZERO_CELL,rx,1280,1 ns,true); assert rx(255 downto 224) = x"00000126" severity failure;']
    # Also drive the system clock from an independent oscillator, with a
    # different phase and faster/slower periods than either scan clock. No
    # app-clock ticks are generated by the TAP stimulus during these scans.
    for cookie, half, sys_half in ((0x127,1,7),(0x128,7,1)):
        status=w.command(w.STATUS,cookie)
        s.commands.append(f'auto_half <= {sys_half} ns; wait for 19 ns; exchange(ZERO_CELL,dummy,1280,{half} ns); exchange({literal(status)},dummy,1280,{half} ns);')
        s.commands.append(f'exchange(ZERO_CELL,dummy,1280,{half} ns); exchange(ZERO_CELL,rx,1280,{half} ns); assert rx(255 downto 224) = x"{cookie:08x}" severity failure; auto_half <= 0 ns; wait for 30 ns;')
    vhdl=bench(folder,s,'')
    vhdl=vhdl.replace("signal clk : std_logic := '0';", "signal clk, manual_clk, osc : std_logic := '0';\nsignal auto_half : time := 0 ns;")
    vhdl=vhdl.replace("clk <= '0'", "manual_clk <= '0'").replace("clk <= '1'", "manual_clk <= '1'")
    oscillator="""
clk <= manual_clk when auto_half = 0 ns else osc;
process begin
  wait until auto_half > 0 ns;
  while auto_half > 0 ns loop
    wait for auto_half;
    if auto_half > 0 ns then osc <= not osc; end if;
  end loop;
  osc <= '0';
end process;
"""
    vhdl=vhdl.replace('\nbegin\ndut :', '\nbegin\n'+oscillator+'dut :',1)
    return s,vhdl


def integrated(folder):
    # Old bytes under a separately authorized exact Name; no arbitrary issuance
    # for the superseded snapshot of f (the immutable mount cannot rebind f).
    old, new = b'old content', b'new content'
    flash = flash_fixture([row(0,b'f',old,253),row(1,b'f',new),row(2,b'archive',old)])
    volume = abi.Volume(flash)
    lookup = []
    for addr in range(0x240000, 0x250300):
        if flash[addr] != 255:
            lookup.append(f'when {addr} => return x"{flash[addr]:02x}";')
    declarations = '''\nsignal finished_count, flash_reads : natural := 0;\nsignal pending_valid : unsigned(0 downto 0) := "0";\nsignal pending_data : unsigned(511 downto 0) := (others => '0');\nfunction flash_byte(a : natural) return std_logic_vector is begin case a is\n'''+ '\n'.join(lookup)+"\nwhen others => return x\"ff\"; end case; end;\n"
    before = """
flash.ready <= "1"; flash.boot_ready <= "1";
process(clk) variable block_data : std_logic_vector(511 downto 0); begin
  if rising_edge(clk) then
    flash.valid <= pending_valid; flash.data <= pending_data; pending_valid <= "0";
    if result.response_valid(1) = 1 then finished_count <= finished_count+1; end if;
    if result.block_v.valid = 1 and reset = 0 then
      assert result.block_v.length > 0 and result.block_v.length <= 64 severity failure;
      block_data := (others => '0');
      for i in 0 to 63 loop
        if i < to_integer(result.block_v.length) then
          block_data(8*i+7 downto 8*i) := flash_byte(to_integer(result.block_v.address)+i);
        end if;
      end loop;
      pending_data <= unsigned(block_data); pending_valid <= "1"; flash_reads <= flash_reads+1;
    end if;
  end if;
end process;
"""
    assigns=[]; cursor=0
    for field,n in abi.LAYOUTS['request']:
        assigns.append(f'root_request.{_sanitize_vhdl_name(field)} <= unsigned(value({cursor+n*8-1} downto {cursor}));')
        cursor+=n*8
    procedures = """
    procedure admin(value : std_logic_vector(1023 downto 0); is_protected : boolean := false) is begin
      """+'\n'.join(assigns)+"""
      root_valid <= "1"; if is_protected then inspection_admin <= "1"; end if; wait for 1 ns;
      for i in 1 to 64 loop exit when result.request_ready(0) = 1; tick; end loop;
      assert result.request_ready(0) = 1 report "root admission deadline" severity failure;
      tick; root_valid <= "0"; wait for 1 ns;
      for i in 1 to 4096 loop exit when result.response_valid(0) = 1; tick; end loop;
      assert result.response_valid(0) = 1 and result.response(0).status = 0 report "root terminal" severity failure;
      tick; inspection_admin <= "0"; wait for 1 ns;
    end;
    procedure check_name(name : unsigned(255 downto 0); n : natural) is begin
      for i in 1 to 100 loop exit when result.verify_ready = 1; tick; end loop;
      assert result.verify_ready = 1 severity failure;
      verify.name <= name; verify.length <= to_unsigned(n,8); verify.valid <= "1"; tick; verify.valid <= "0";
      for i in 1 to 4000 loop exit when result.verify_done = 1; tick; end loop;
      assert result.verify_done = 1 and result.verify_status = 0 report "verified name deadline" severity failure;
      tick;
    end;
    procedure wait_result is begin
      for i in 1 to 12000 loop
        assert result.fault = 0 report "fabric fault" severity failure;
        if result.response_valid(1) = 1 then tick; return; end if;
        tick;
      end loop;
      assert false report "resident terminal deadline" severity failure;
    end;
""".replace('protected :','is_protected :').replace('if is_protected then','if is_protected then')
    s=Script()
    s.commands += ['reset <= "1"; domain <= to_unsigned(101,64); root_attest.source <= to_unsigned(1025,64); root_attest.endpoint <= to_unsigned(1,32); root_attest.domain <= domain; tick(2); reset <= "0"; root_attest.domain <= to_unsigned(101,64); tick(2);',
                   'for i in 1 to 20000 loop exit when result.mounted = 1; assert result.fault = 0 severity failure; tick; end loop; assert result.mounted = 1 report "mount deadline, flash reads=" & integer\'image(flash_reads) severity failure;']
    s.cmd(w.STATUS,check=('status',0,0,1,0))
    s.commands.append(f'admin({literal(request(48,subject_application=10,subject_incarnation=1))});')
    b=abi.Broker(101); subject=(10,1); b.register(b.root,subject)
    def grant(name,rights,obj=None,service=2):
        if obj is not None:
            b.bindings[(service,name)] = obj
        b.install(b.root,abi.Grant(subject,(service,name,obj),rights))
        frame=request(32,selector=2 if obj else 1,name=name.ljust(32,b'\0'),name_length=len(name),object=obj or bytes(16),subject_application=10,subject_incarnation=1,rights=rights)
        s.commands.append(f'admin({literal(frame)}'+(',true' if service==5 else '')+');')
    def transact(seq,raw,status,data):
        # SUBMIT reply itself is not completion; tick while TCK is stopped.
        s.cmd(w.SUBMIT,seq,body=raw,clocks=5)
        s.commands.append(f'for clk_i in 1 to 12000 loop exit when finished_count = {seq}; assert result.fault = 0 severity failure; tick; end loop; assert finished_count = {seq} report "resident terminal deadline" severity failure;')
        s.terminal(seq,status,data)
    transact(1,named(1,b'f',length=len(new)),3,b'')
    grant(b'f',29)
    grant(b'@inspection',1,service=5)
    archive_name=literal(b"archive".ljust(32,bytes(1)))
    s.commands.append(f"check_name(unsigned'({archive_name}),7);")
    grant(b'archive',3,digest(old))
    # The exact reference dump is compared across multiple independently read pages.
    expected=b.inspect(subject,True); decode_inspection(expected,domain=101,epoch=b.epoch)
    transact(2,request(17),0,expected)
    rows=b''.join(r['raw'] for r in volume.records if r['name']==b'f')
    transact(3,named(3,b'f',length=1),0,rows[64:])
    transact(4,named(4,b'f',length=2),0,rows)
    transact(5,named(1,b'f',length=len(new)),0,new)
    transact(6,request(2,selector=2,name=b'archive'.ljust(32,b'\0'),name_length=7,object=digest(old)),0,digest(old)+len(old).to_bytes(4,'little'))
    transact(7,request(1,selector=2,name=b'archive'.ljust(32,b'\0'),name_length=7,object=digest(old),length=len(old)),0,old)
    transact(8,request(1,selector=2,name=b'f'.ljust(32,b'\0'),name_length=1,object=digest(old),length=len(old)),3,b'')
    malicious=bytearray(request(17));malicious[79:83]=(1).to_bytes(4,'little')
    transact(9,bytes(malicious),1,b'')
    s.cmd(w.SUBMIT,10,body=named(32,b'f',subject_application=10,subject_incarnation=1,rights=1),status=w.DENIED)
    return s,bench(folder,s,'',declarations,before,True).replace('    variable rx, dummy : cell_t;',procedures+'\n    variable rx, dummy : cell_t;')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def evidence(folder, files, script, real, synthesised=None, *, static=False):
    from jtag_audit import audit
    from anana_i.jtag.adapter import _VHDL
    cdc=audit(files)
    actual=next(f for f in files if f.name==cdc['source'])
    assert _VHDL.strip() in actual.read_text(), 'emitted wrapper differs from production VHDL'
    manifest={str(f.relative_to(folder/'vhdl')):sha(f) for f in files}
    digest_manifest=hashlib.sha256(json.dumps(manifest,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    data=dict(rtl_files=len(manifest),rtl_manifest_sha256=digest_manifest,adapter_rtl_sha256=sha(actual),
              cdc=cdc,bench_sha256=sha(folder/'tb.vhd'),bscan_model_sha256=sha(folder/'support.vhd'),
              replies=len(script.replies),
              compiler_sha256={n:sha(Path(sys.modules[n].__file__)) for n in ('pypeline','PY_TO_LOGIC','C_TO_LOGIC','AUTO_PIPELINE','SYN','VHDL')},
              ghdl=run(folder,['ghdl','--version']).splitlines()[0])
    if real: data['rtl_sha256']=manifest
    if not static: data['scan_trace_sha256']=sha(folder/'scan-trace.txt')
    if synthesised is not None: data['synthesized_sha256']=synthesised
    destination=HERE/('jtag-fabric-validation.json' if real else 'jtag-validation.json')
    if '--record' in sys.argv:
        assert not static, 'cannot record without the independent scan scoreboard'
        destination.write_text(json.dumps(data,indent=2,sort_keys=True)+'\n')
    else:
        expected=json.loads(destination.read_text())
        if static: del expected['scan_trace_sha256']
        if real:
            saved=expected['rtl_sha256']
            changed=[p for p in sorted(set(saved)|set(manifest)) if saved.get(p)!=manifest.get(p)]
            assert not changed, 'resident JTAG RTL files differ: '+', '.join(changed)
        assert data==expected, 'resident JTAG evidence mismatch: '+', '.join(
            k for k in sorted(set(data)|set(expected)) if data.get(k)!=expected.get(k))
    print(json.dumps({k:v for k,v in data.items() if k!='rtl_sha256'},sort_keys=True),flush=True)


def main():
    with tempfile.TemporaryDirectory(prefix='anana-jtag-') as t:
        folder=Path(t); real='--integrated' in sys.argv
        if '--minimal' in sys.argv:
            files=elaborate(folder,'../../anana_core.py')
            assert files and all('BSCANE2' not in f.read_text() for f in files)
            relative=[str(f.relative_to(folder)) for f in files]
            run(folder,['ghdl','-i','--std=08','-frelaxed',*relative],seconds=300)
            run(folder,['ghdl','-m','--std=08','-frelaxed','top'],seconds=300)
            manifest={str(f.relative_to(folder/'vhdl')):sha(f) for f in files}
            data=dict(rtl_files=len(files),bscane2_instances=0,rtl_manifest_sha256=hashlib.sha256(json.dumps(manifest,sort_keys=True,separators=(',',':')).encode()).hexdigest())
            path=HERE/'jtag-minimal-validation.json'
            if '--record' in sys.argv: path.write_text(json.dumps(data,indent=2,sort_keys=True)+'\n')
            else: assert data==json.loads(path.read_text()),'minimal specialization evidence mismatch'
            print('MINIMAL ELABORATION PASS',data,flush=True); return
        files=elaborate(folder,'jtag_boundary.py' if real else 'jtag_adapter_boundary.py')
        s,source=(integrated if real else standalone)(folder)
        (folder/'support.vhd').write_text(SUPPORT);(folder/'tb.vhd').write_text(source)
        if '--elaborate-only' in sys.argv:
            assert real and '--record' not in sys.argv
            evidence(folder,files,s,real,static=True)
            print('INTEGRATED RTL REPRODUCIBILITY PASS',flush=True); return
        relative=[str(f.relative_to(folder)) for f in files]
        synthesized=None
        if not real:
            run(folder,['ghdl','-i','--std=08','-frelaxed',*relative],seconds=300)
            run(folder,['ghdl','-m','--std=08','-frelaxed','top'],seconds=300)
            run(folder,['ghdl','--synth','--std=08','-frelaxed','top'],seconds=300,output='synth.vhd')
            synthesized=sha(folder/'synth.vhd')
            print('SYNTHESIS SHA256',synthesized,flush=True)
        run(folder,['ghdl','-i','--std=08','-frelaxed','support.vhd',*relative,'tb.vhd'],seconds=300)
        run(folder,['ghdl','-m','--std=08','-frelaxed','tb'],seconds=300)
        output=run(folder,['ghdl','-r','--std=08','-frelaxed','tb','--assert-level=error','--ieee-asserts=disable-at-0','--stop-time=20ms'],seconds=6000 if real else 120)
        assert 'JTAG SCAN PASS' in output,output
        s.check(folder/'scan-trace.txt')
        evidence(folder,files,s,real,synthesized)
        print(output,flush=True)

if __name__=='__main__':main()
