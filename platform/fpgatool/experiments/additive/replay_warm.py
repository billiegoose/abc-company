"""Warm-only host-to-guest strict audit; never realize or import a decoder closure."""
import json
import shlex
import subprocess
import sys
import uuid
from pathlib import Path

from replay_strategy import REPO, digest, evaluate, require


def warm_audit(attempt, owner, peak):
    from replay_strategy import require_historical_decoder
    require_historical_decoder()
    sys.path.insert(0, str(REPO / 'platform/fpgatool'))
    from nix_execution import (Admission, WRITE_MARGIN, container_command,
                               create_marker, provisioned_store, remove_container,
                               verify_absent, guest_available)
    from storage_policy import require_no_unresolved_nix
    from bounded_podman import monitor_bounded_command

    admission = Admission(REPO, owner, peak)
    with admission.reservation.lock_scratch():
        require_no_unresolved_nix()
        admission.begin()
        admission.check(WRITE_MARGIN)
        decoder = evaluate('fpgaStrictAdditiveDecoder.x86_64-linux')
        admission.check(WRITE_MARGIN)
        image, mount = provisioned_store()
        require(guest_available('/var') >= WRITE_MARGIN, 'Insufficient guest storage for warm replay')
        evidence = attempt.parent.parent
        require(evidence.resolve() == evidence and evidence.stat().st_dev == admission.home.stat().st_dev,
                'Unaccounted evidence mount')
        parent = admission.home / '.local/share/abc-company/fpga/evidence/nix'
        require(parent.resolve() == parent, 'Unsafe replay evidence location')
        parent.mkdir(parents=True, exist_ok=True)
        require(parent.stat().st_dev == admission.home.stat().st_dev, 'Unaccounted replay output filesystem')
        output = parent / ('strict-additive-68-' + uuid.uuid4().hex)
        output.mkdir()
        name = 'fpga-strict-replay-' + output.name[-12:]
        # Only the host-evaluated identity is passed to this fresh process.
        # The guest does not evaluate Nix or accept a saved audit receipt.
        script = ('export PATH=' + shlex.quote(str(Path(decoder['bitread']).parent)) + ':$PATH; exec '
                  + shlex.join([decoder['python'], '-B', '-c',
                    'import json,sys; sys.path.insert(0,"/workspace/platform/fpgatool/experiments/additive"); '
                    'from pathlib import Path; from replay_strategy import pinned_decoder,decode; '
                    'd=json.loads(sys.argv[1]); db=Path(d["database"]); pinned_decoder(db,d); '
                    'print(json.dumps(decode(Path(sys.argv[2]),db),sort_keys=True))',
                    json.dumps(decoder), '/evidence/' + str(attempt.relative_to(evidence))]))
        cmd = container_command(name, image, 120, '/bin/sh', '-ec', script, readonly=True)
        i = cmd.index(image)
        cmd[i:i] = ['-v', str(REPO)+':/workspace:ro', '-v', str(evidence)+':/evidence:ro',
                    '--workdir', '/workspace', '--env', 'PYTHONPATH='+decoder['pythonPath'],
                    '--env', 'PYTHONDONTWRITEBYTECODE=1']
        marker = create_marker(name, output, 'strict-replay')
        created = False
        try:
            admission.check(WRITE_MARGIN)
            subprocess.run(cmd, check=True, timeout=30, stdout=subprocess.DEVNULL)
            created = True
            result = monitor_bounded_command(['podman', 'start', '--attach', name],
                        output/'fresh-audit.json', lambda: admission.check(WRITE_MARGIN), seconds=130)
            result.check_returncode()
        finally:
            remove_container(name, quiet=True)
            verify_absent(name)
            if created:
                admission.check(WRITE_MARGIN)
                marker.unlink()
        fresh = json.loads((output/'fresh-audit.json').read_text())
        receipt = {'decoder': decoder, 'image': image, 'guest_mount': mount,
                   'lease_sha256': owner, 'capacity': admission.check(WRITE_MARGIN),
                   'source': subprocess.check_output(['git','rev-parse','HEAD'],cwd=REPO,text=True).strip(),
                   'source_dirty': bool(subprocess.check_output(['git','status','--porcelain'],cwd=REPO)),
                   'fresh_audit_sha256': digest(output/'fresh-audit.json')}
        (output/'execution.json').write_text(json.dumps(receipt, indent=2, sort_keys=True)+'\n')
        print('Fresh audit retained: '+str(output), file=sys.stderr)
        return decoder, fresh
