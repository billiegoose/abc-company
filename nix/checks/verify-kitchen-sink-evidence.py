"""Replay the composed smoke test and exact subsystem-check input bindings."""
import hashlib
import json
from pathlib import Path
import re
import sys


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def verify(root, mapped=None):
    def read(name):
        return json.loads((root/name).read_text())
    def sha(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()
    inputs = read('inputs.json')
    bars, black, uart = (read(name+'-link.json') for name in ('bars', 'black', 'uart'))
    components = bars['components']
    require(set(components) == set(inputs['components']) == {'userIo','uart','echo','generator','mouse'}, 'incomplete component bindings')
    require(all(components[k]['artifact'] == p for k,p in inputs['components'].items()), 'subsystem check used different component outputs')
    require(all(components[k] == black['components'][k] for k in ('userIo','uart','echo','mouse')), 'substitution changed unrelated components')
    require(components['generator']['netlistSha256'] != black['components']['generator']['netlistSha256'], 'vacuous replacement')
    if mapped is not None:
        require(bars == json.loads((mapped/'link-receipt.json').read_text()) and bars['netlistSha256'] == sha(mapped/'netlist.json'), 'proof does not bind actual implemented map')
    smoke = read('smoke/result.json')
    require(smoke['status'] == 'passed' and smoke['physicalQualification'] is False and smoke['reused'] == ['userIo','uart','echo','mouse'], 'missing composed smoke verdict')
    require(set(smoke['mappedSimulation']) == {'bars','black'}, 'missing integrated variant')
    for variant,link in (('bars',bars),('black',black)):
        row = smoke['mappedSimulation'][variant]
        require(row['netlistSha256'] == link['netlistSha256'] and row['cycles'] == 19964 and len(row['uartStarts']) == 1, 'incomplete or mismatched integration smoke evidence')
        match = re.fullmatch(r'VIDEO (\d+) (\d+)',row['video'])
        require(match is not None and int(match[1]) >= 4 and (int(match[2]) > 0 if variant == 'bars' else int(match[2]) == 0), 'incorrect integrated RGB/sync response')
    require((root/'userIo/mapped-path.txt').read_text().strip() == components['userIo']['artifact'] and sha(root/'userIo/receipt.json') == components['userIo']['receiptSha256'] and read('userIo/receipt.json')['netlistSha256'] == components['userIo']['netlistSha256'] and (root/'userIo/vectors.txt').stat().st_size > 0, 'user-I/O regression identity differs')
    require(uart['components'] == {k:components[k] for k in ('uart','echo')}, 'UART linked component identities differ')
    echo = read('uart/result.json')
    require(echo['status'] == 'passed' and echo['physicalQualification'] is False and echo['netlistSha256'] == uart['netlistSha256'] and echo['payload'] == '414100ffa5414e414e4121' and echo['baud'] == 115200 and echo['divisor'] == 868 and echo['format'] == '8-N-1' and len(echo['starts']) == 11 and echo['starts'] == sorted(set(echo['starts'])), 'UART native/HDL evidence differs')
    logs = ['coarse-'+name+'.log' for name in ('boundaries','fixtures','mouse_test','test')] + ['mapped-'+name+'.log' for name in ('boundaries','fixtures','mouse_test','test')] + ['platform.log']
    require({p.name for p in (root/'video').iterdir()} == set(logs), 'incomplete video HDL log inventory')
    expected = {'test.log':'timing, geometry, replacement and RGB/sync alignment PASS', 'mouse_test.log':'PS/2 pin packets, parity, signed movement, button colors, cursor geometry, pipeline retention and resume PASS', 'boundaries.log':'15 accelerated geometry/timing cases PASS (including frame wrap and cursor/sync)', 'platform.log':'platform cascaded lock, asynchronous release, two-edge recovery, open-drain and pad sensing PASS'}
    for name in logs:
        text = (root/'video'/name).read_text()
        require(bool(text.strip()) and not re.search(r'(?im)^\s*(?:FAIL|ERROR|FATAL):', text) and (name.endswith('-fixtures.log') or sum(line.strip() == expected[name.removeprefix('coarse-').removeprefix('mapped-')] for line in text.splitlines()) == 1), 'video HDL regression did not pass: '+name)
    return {'status':'passed','coverage':'19964-cycle digital integration smoke plus bound native and HDL subsystem regressions; not full-frame or physical qualification','mappedSha256':bars['netlistSha256'],'components':components,'checks':inputs['checks']}


if __name__ == '__main__':
    print(json.dumps(verify(Path(sys.argv[1])),sort_keys=True))
