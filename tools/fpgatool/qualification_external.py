"""Record externally supervised destructive tests without accessing hardware."""
from datetime import datetime
import json
from pathlib import Path
import re
import shutil

from build_manifest import file_identity, sha256, reserve_attempt, timestamp
from qualification_checks import QualificationError
from qualification_physical import validate_firmware_review, FLASH_WRITE_TARGETS, QUAD_ENABLE_SCOPE


def require(condition, message):
    if not condition:
        raise QualificationError(message)


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def instant(value):
    require(nonempty(value), 'missing timestamp')
    try:
        date = datetime.fromisoformat(value.replace('Z', '+00:00'))
        require(date.utcoffset() is not None, 'timestamp must include timezone')
        return date
    except ValueError as exc:
        raise QualificationError('invalid timestamp') from exc


def digest_string(value):
    return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}', value) is not None


def validate(tool, recipe, qualification, record, authorization, report, root, verify_file):
    """Validate an explicit prior authorization and the actual supervised result.

    Evidence and operator attestations are supplied by the existing supervised
    workflow; this function never contacts the device or executes a command.
    """
    if report.get('schema') == 'flash-write-machine-v1':
        from flash_qualification import validate_machine_write
        return validate_machine_write(tool,recipe,qualification,record,authorization,report,root,verify_file)
    qhash = sha256(record)
    bit = qualification['build']['artifact']['sha256']
    require(recipe.kind == 'board' and not qualification['source']['dirty'] and not qualification['build']['source']['dirty'], 'external physical evidence requires clean board source')
    keys = {'schema','target','test','qualification_sha256','bitstream_sha256','device','operator','authorized_at','expires_at','lease_id','operations','initial_state','expected_final_state','firmware_review'}
    if recipe.id == 'fpgatool/flash-qspi-write':
        keys.add('flash_register_authorization')
    require(isinstance(authorization,dict) and set(authorization) == keys and authorization['schema'] == 1, 'incomplete destructive authorization')
    if recipe.id == 'fpgatool/flash-qspi-write':
        require(authorization['flash_register_authorization'] == QUAD_ENABLE_SCOPE, 'separate exact quad-enable authorization required')
    require(authorization['target'] == recipe.id and authorization['qualification_sha256'] == qhash and authorization['bitstream_sha256'] == bit, 'destructive authorization artifact identity differs')
    tests = [t for t in recipe.physical_tests if t.id == authorization['test'] and t.destructive]
    require(len(tests) == 1 and tests[0].operations, 'not a declared destructive test')
    test = tests[0]
    validate_firmware_review(recipe, qualification, qhash, authorization['firmware_review'])
    device = authorization['device']
    require(isinstance(device,dict) and set(device) == {'idcode','part','ftdi_serial','mode'} and device['idcode'] == '0x0362d093' and device['part'] == tool.board_config(recipe.board)['fpga']['part'] and device['mode'] == 'volatile-sram' and nonempty(device['ftdi_serial']) and re.fullmatch(r'[A-Za-z0-9_-]+',device['ftdi_serial']), 'invalid authorized device identity')
    require(all(nonempty(authorization[k]) for k in ('operator','lease_id','initial_state','expected_final_state')), 'missing destructive operator, lease, or state')
    authorized, expires = instant(authorization['authorized_at']), instant(authorization['expires_at'])
    require(instant(authorization['firmware_review']['reviewed_at']) <= authorized, 'firmware review must precede destructive authorization')
    require(authorized < expires and (expires-authorized).total_seconds() <= 3600, 'invalid destructive authorization window')
    operations = authorization['operations']
    require(isinstance(operations,list) and 0 < len(operations) <= 4096, 'missing bounded concrete flash operations')
    for i, operation in enumerate(operations):
        require(isinstance(operation,dict) and set(operation) == {'sequence','kind','start','length','payload_sha256','effect'} and type(operation['sequence']) is int and operation['sequence'] == i+1, 'invalid concrete operation sequence')
        start, length = operation['start'], operation['length']
        require(type(start) is int and type(length) is int and start >= 0 and length > 0 and nonempty(operation['effect']), 'invalid concrete flash address/effect')
        require(any(operation['kind'] == scope.kind and scope.start <= start and start+length <= scope.start+scope.length for scope in test.operations), 'flash operation exceeds recipe scope')
        require((operation['kind'] == 'flash-write' and digest_string(operation['payload_sha256'])) or (operation['kind'] == 'flash-erase' and operation['payload_sha256'] is None), 'missing exact flash payload identity')
    required = {'schema','authorization_sha256','qualification_sha256','bitstream_sha256','device','operator','lease_id','started_at','finished_at','operations','initial_state','final_state','restored','attestations','evidence','verdict'}
    require(isinstance(report,dict) and set(report) == required and report['schema'] == 1, 'incomplete external execution evidence')
    for field in ('qualification_sha256','bitstream_sha256','device','operator','lease_id','initial_state'):
        require(report[field] == authorization[field], f'external execution differs from authorization: {field}')
    started, finished = instant(report['started_at']), instant(report['finished_at'])
    require(authorized <= started < finished <= expires and finished <= instant(timestamp()), 'execution outside authorized window')
    require(report['verdict'] in ('passed','failed') and type(report['restored']) is bool and nonempty(report['final_state']), 'missing explicit execution verdict or final state')
    if report['verdict'] == 'passed':
        require(report['restored'] is True and report['final_state'] == authorization['expected_final_state'], 'passing destructive test requires authorized restoration/final state')
    evidence = report['evidence']
    roles = {'authorization','lease','device','execution','initial-readback','final-readback','operator-observations'}
    require(isinstance(evidence,dict) and set(evidence) == roles, 'missing independent destructive evidence roles')
    paths = {role: verify_file(root,row) for role,row in evidence.items()}
    require(len(set(paths.values())) == len(roles) and all(row['bytes'] > 0 for row in evidence.values()), 'empty or reused destructive evidence files')
    require(sha256(paths['authorization']) == report['authorization_sha256'] and json.loads(paths['authorization'].read_text()) == authorization, 'prior authorization evidence differs')
    require(all(path.relative_to(root).as_posix() != 'external.json' for path in paths.values()), 'reserved external record path')
    actual = report['operations']
    require(isinstance(actual,list) and len(actual) == len(operations), 'incomplete actual operation sequence')
    seen = set(paths.values())
    extra = []
    payloads = []
    for planned, executed in zip(operations, actual):
        require(isinstance(executed,dict) and set(executed) == set(planned)|{'status','evidence'} and all(executed[k] == v for k,v in planned.items()), 'actual flash operation differs from authorized scope')
        require(executed['status'] in ('passed','failed') and (report['verdict'] != 'passed' or executed['status'] == 'passed'), 'flash operation did not pass')
        proof = verify_file(root,executed['evidence'])
        require(proof not in seen and proof.relative_to(root).as_posix() != 'external.json' and executed['evidence']['bytes'] > 0, 'missing distinct operation evidence')
        seen.add(proof)
        operation_result = json.loads(proof.read_text())
        require(isinstance(operation_result,dict) and set(operation_result) == {'operation','status','log','payload'} and operation_result['operation'] == planned and operation_result['status'] == executed['status'], 'operation result differs from authorization or actual status')
        operation_log = verify_file(root,operation_result['log'])
        require(operation_log not in seen and operation_result['log']['bytes'] > 0, 'missing distinct raw operation transcript')
        seen.add(operation_log); extra.append(operation_result['log'])
        if planned['kind'] == 'flash-write':
            payload = verify_file(root,operation_result['payload'])
            require(operation_result['payload']['sha256'] == planned['payload_sha256'] and operation_result['payload']['bytes'] == planned['length'], 'actual flash payload bytes differ from authorization')
            extra.append(operation_result['payload'])
            payloads.append(payload)
        else:
            require(operation_result['payload'] is None, 'erase cannot have write payload')
            payloads.append(None)
    attestations = report['attestations']
    phases = ['scene-replaced','scene-restored','font-replaced','font-restored'] if (recipe.id,test.id) == ('raster-engine/runtime','live-asset-replacement') else ['observed']
    require(isinstance(attestations,list) and len(attestations) == len(phases), 'missing required human transition attestations')
    previous = started
    for phase,a in zip(phases,attestations):
        require(isinstance(a,dict) and set(a) == {'phase','operator','observed_at','observation','verdict'} and a['phase'] == phase and a['operator'] == report['operator'] and nonempty(a['observation']) and a['verdict'] in ('passed','failed'), 'invalid human transition attestation')
        observed = instant(a['observed_at'])
        require(previous <= observed <= finished, 'human observation outside execution or out of order')
        previous = observed
        require(report['verdict'] != 'passed' or a['verdict'] == 'passed', 'failed human transition cannot qualify')
    # Structured summaries are prepared from the actual supervised workflow,
    # not inferred from the fact that a log has a checksum. Retain the original
    # command/readback logs as well as the normalized summaries in that workflow.
    lease = json.loads(paths['lease'].read_text())
    require(lease == {'lease_id':report['lease_id'],'operator':report['operator'],'device':device,
                      'acquired_at':lease.get('acquired_at'),'released_at':lease.get('released_at')}
            and instant(lease['acquired_at']) <= started and finished <= instant(lease['released_at']), 'lease evidence does not cover actual execution')
    observed_device = json.loads(paths['device'].read_text())
    require(observed_device == {'device':device,'bitstream_sha256':bit,'configuration_done':True}, 'device/loaded firmware evidence differs')
    require(json.loads(paths['execution'].read_text()) == {'operations':actual,'verdict':report['verdict'],'initial_state':report['initial_state'],'final_state':report['final_state'],'restored':report['restored']}, 'execution summary differs from report')
    require(json.loads(paths['operator-observations'].read_text()) == attestations, 'retained human observations differ')
    if (recipe.id,test.id) == ('raster-engine/runtime','live-asset-replacement'):
        initial = json.loads(paths['initial-readback'].read_text())
        final = json.loads(paths['final-readback'].read_text())
        def readback_bytes(readback):
            require(set(readback) == {'assets','index','expected_index'} and isinstance(readback['assets'],dict) and set(readback['assets']) == {'scene','font'}, 'missing raw scene/font or index readback identities')
            identities = {}
            for name,row in {**readback['assets'],'index':readback['index'],'expected_index':readback['expected_index']}.items():
                path = verify_file(root,row)
                require(row['bytes'] > 0 and (name not in ('index','expected_index') or row['bytes'] == 65536), 'invalid raw filesystem readback size')
                require(path not in seen, 'readback roles must reference distinct retained files')
                seen.add(path); extra.append(row)
                identities[name] = (row['sha256'],row['bytes'])
            return identities
        before,after = readback_bytes(initial),readback_bytes(final)
        if report['verdict'] == 'passed':
            require(all(before[k] == after[k] for k in ('scene','font')) and before['index'] == before['expected_index'] and after['index'] == after['expected_index'], 'original assets or authorized journal readback do not match')
            # Independently reconstruct the index from the original bytes and
            # concrete authorized operations; matching submitted digests alone
            # cannot establish that only the agreed journal changes occurred.
            index_start = 0x240000
            reconstructed = bytearray(verify_file(root,initial['index']).read_bytes())
            for operation,payload in zip(operations,payloads):
                start = max(index_start,operation['start'])
                end = min(index_start+len(reconstructed),operation['start']+operation['length'])
                if start >= end:
                    continue
                if payload is None:
                    reconstructed[start-index_start:end-index_start] = b'\xff'*(end-start)
                else:
                    raw = payload.read_bytes()[start-operation['start']:end-operation['start']]
                    for offset,value in enumerate(raw,start-index_start):
                        require(reconstructed[offset] & value == value, 'authorized journal write would require an unauthorized erase')
                        reconstructed[offset] = value
            require(bytes(reconstructed) == verify_file(root,final['index']).read_bytes(), 'actual journal differs from reconstruction of authorized operations')
    if recipe.id in FLASH_WRITE_TARGETS:
        from flash_qualification import validate_external_write
        extra.extend(validate_external_write(recipe, report, operations, payloads, paths, root, verify_file, seen))
    # Reject the reserved record filename even for nested evidence references.
    require(all(row['path'] != 'external.json' for row in extra), 'reserved external record path')
    return test, extra


def record_external(tool, record, report_path, *, confirmed):
    from qualification import read_json, verify_qualification, verify_file, atomic_json
    from recipes import discover_recipes
    require(confirmed is True, 'explicit confirmation of actual separately authorized destructive test evidence required')
    recipe = discover_recipes().resolve(read_json(record)['target'])
    data,_ = verify_qualification(tool,recipe,record)
    report = read_json(report_path)
    source = report_path.parent
    authorization = read_json(verify_file(source,report['evidence']['authorization']))
    test, extra = validate(tool,recipe,data,record,authorization,report,source,verify_file)
    directory = reserve_attempt(tool.BUILD_ROOT/'external-physical-qualification',recipe.board,recipe.id)
    # Snapshot the actual evidence, checking each digest again after copying.
    for row in [*report['evidence'].values(),*(op['evidence'] for op in report.get('operations', [])),*extra]:
        src = verify_file(source,row)
        dst = directory/row['path']
        dst.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(src,dst)
        verify_file(directory,row)
    validate(tool,recipe,data,record,authorization,report,directory,verify_file)
    result = {'schema':1,'record_kind':'supervised-destructive','attempt_id':directory.name,'recorded_at':timestamp(),'confirmed':True,'target':recipe.id,'test':test.id,'authorization':authorization,'report':report}
    path = directory/'external.json'
    atomic_json(path,result)
    print(path)
    return 0 if report['verdict'] == 'passed' else 1


def verify_external(tool,recipe,data,record,path):
    from qualification import read_json,verify_file
    session = read_json(path)
    require(session.get('schema') == 1 and session.get('record_kind') == 'supervised-destructive' and session.get('attempt_id') == path.parent.name and session.get('confirmed') is True and session.get('target') == recipe.id, 'invalid supervised destructive record')
    test, _ = validate(tool,recipe,data,record,session['authorization'],session['report'],path.parent,verify_file)
    require(session['test'] == test.id and session['report']['verdict'] == 'passed', 'cannot promote failed destructive evidence')
    return test, {'status':'passed','external_session':file_identity(path,path.parent),'session_id':session['attempt_id'],'authorization':session['authorization'],'execution':session['report']}
