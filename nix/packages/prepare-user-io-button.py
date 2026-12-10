"""Project verified elaborated button state into the user-I/O synthesis boundary."""
import hashlib
import json
from pathlib import Path
import sys

elaboration, destination = map(Path, sys.argv[1:])
receipt = json.loads((elaboration / 'receipt.json').read_text())
source = elaboration / 'coarse.json'
assert hashlib.sha256(source.read_bytes()).hexdigest() == receipt['coarseSha256']
request = receipt['request']
assert request['identity'] == {'vendor': 'anana', 'library': 'button', 'name': 'button-events', 'version': '1'}
assert request['synthesis'] == 'xc7-ooc-button-stateful-v1'
assert request['top'] == 'button_events'
data = json.loads(source.read_text())
module = data['modules']['button_events']
for alias, state in (('meta', 'sync_meta'), ('sampled', 'sync_value')):
    bits = receipt['registerBindings'][state]
    assert len(bits) == 1 and type(bits[0]) is int
    assert alias not in module['netnames']
    module['netnames'][alias] = {'hide_name': 0, 'bits': bits, 'attributes': {'ASYNC_REG': 'TRUE'}}
    for net in module['netnames'].values():
        if net['bits'] == bits:
            net.setdefault('attributes', {})['ASYNC_REG'] = 'TRUE'
# Yosys may select any visible alias as the Verilog register name.
# Preserve the verified power-up value on every exact state alias.
for state, bits in receipt['registerBindings'].items():
    aliases = [net for net in module['netnames'].values() if net['bits'] == bits]
    assert aliases, state
    initial = {net.get('attributes', {}).get('init') for net in aliases} - {None}
    assert initial == {'0' * len(bits)}, (state, initial)
    for net in aliases:
        net.setdefault('attributes', {})['init'] = next(iter(initial))
destination.write_text(json.dumps(data, sort_keys=True) + '\n')
