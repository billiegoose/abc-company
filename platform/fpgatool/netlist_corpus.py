"""Retrospective evaluation of synthesis-only structural rankings.

Timing reports are loaded only after ranking is complete. A failed or ambiguous
endpoint correlation is reported, never silently counted as a prediction hit.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
from statistics import median
import sys
from time import perf_counter

from netlist_analysis import analyze, digest, load_netlist

METRICS = ('depth', 'cone_cells', 'max_fanout', 'path_pressure')


def match_endpoint(top, index, path):
    segments = path['path']
    endpoint = segments[-1]['to']
    cell, port = endpoint['cell'], endpoint['port']
    net = next((s['net'] for s in reversed(segments) if 'net' in s), None)
    alias = top.get('netnames', {}).get(net, {}).get('bits', [])
    name = cell
    if name not in top['cells'] and re.search(r'/DPR[0-9]+$', name):
        name = re.sub(r'/DPR[0-9]+$', '', name)
        if top['cells'].get(name, {}).get('type') not in ('RAM32M', 'RAM64M'):
            return None, 'unmatched-distributed-memory'
    candidates = index.get(name, [])
    if not candidates:
        return None, 'unmatched-cell'
    # Direct scalar port identities survive packing for most FF endpoints.
    # For renamed BRAM and SR pins require an exact surviving net alias.
    direct = [r for r in candidates if r['port'] == port]
    if len(direct) == 1 and name == cell:
        if alias and direct[0]['bit'] not in alias:
            return None, 'direct-port-net-conflict'
        return direct[0], 'direct-port-and-net' if alias else 'direct-port-only'
    if not alias:
        return None, 'missing-net-alias'
    hits = [r for r in candidates if r['bit'] in alias]
    if direct:
        hits = [r for r in hits if r in direct]
    # Multiple pins of the same RAM may share a physical net. Accept only
    # identical signal/domain identity; do not select the highest-ranked hit.
    if hits and len({(r['bit'], r['clock_bit']) for r in hits}) == 1:
        return hits[0], 'cell-and-exact-net-alias'
    return None, 'ambiguous-net-alias' if hits else 'unmatched-net-alias'


def evaluate(top, result, report):
    index = defaultdict(list)
    for row in result['endpoints']:
        index[row['cell']].append(row)
    out = []
    for path in report['critical_paths']:
        segments = path['path']
        if not segments:
            continue
        end = segments[-1].get('to', {})
        event = path['to']
        clock = event.split(' ',1)[-1]
        fmax = report['fmax'].get(clock)
        same_domain = path['from'] == event and fmax is not None
        row, method = match_endpoint(top, index, path)
        entry = {'from':path['from'], 'to':event, 'same_domain':same_domain,
                 'setup_failed':same_domain and fmax['achieved'] < fmax['constraint'],
                 'clock_mhz':fmax, 'cell':end.get('cell'), 'port':end.get('port'),
                 'delay_ns':sum(s['delay'] for s in segments),
                 'routing_ns':sum(s['delay'] for s in segments if s['type']=='routing'),
                 'match':method}
        if row is not None:
            # Check surviving clock aliases when possible. No inference about
            # clock phase relationships or cross-clock exceptions is made.
            clock_alias = top.get('netnames',{}).get(clock,{}).get('bits',[])
            if clock_alias and row['clock_bit'] not in clock_alias:
                entry['match'] = 'clock-alias-conflict'
            else:
                entry['endpoint'] = row
                entry['clock_alias_verified'] = row['clock_bit'] in clock_alias
                entry['percentiles'] = {m:{'first':100*row[m+'_net_rank']/row['domain_nets'],
                                            'last':100*row[m+'_net_rank_end']/row['domain_nets']} for m in METRICS}
        out.append(entry)
    return out


def aggregate(cases):
    paths = [p for c in cases for p in c.get('paths',[]) if p['same_domain'] and p['setup_failed']]
    matched = [p for p in paths if 'endpoint' in p]
    stats = {'failing_clock_paths':len(paths),'matched':len(matched),'unmatched':len(paths)-len(matched)}
    for m in METRICS:
        values = [p['percentiles'][m]['last'] for p in matched]
        stats[m] = {'median_worst_tie_percentile':median(values) if values else None,
                    'top_1_percent':sum(v<=1 for v in values),
                    'top_5_percent':sum(v<=5 for v in values),
                    'top_10_percent':sum(v<=10 for v in values)}
    return stats


def cases_under(root):
    for netlist in sorted((root/'out/validation').rglob('top.json')):
        timing = netlist.with_name('top-timing.json')
        if timing.is_file():
            yield netlist,timing,'historical'
    # Retained pre-migration builds and current named Nix releases. Pair only
    # sibling artifacts from the same attempt, never a routed JSON netlist.
    for build in (root/'platform/fpgatool/build', root/'tools/fpgatool/build'):
        for folder in sorted((build/'basys3').glob('*/pipelinec/top')):
            for a,b in [('fixed-route-input.json','fixed-60-timing.json'),('top.json','timing.json')]:
                if (folder/a).is_file() and (folder/b).is_file():
                    yield folder/a,folder/b,'recent'
        for folder in sorted((build/'basys3').glob('*/nix')):
            netlist, timing = folder/'map/netlist.json', folder/'route/reports/timing.json'
            if netlist.is_file() and timing.is_file():
                yield netlist,timing,'nix'


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root',type=Path)
    args=parser.parse_args(argv)
    cases=[]; seen=set()
    for net,timing,group in cases_under(args.root):
        record={'netlist':str(net.relative_to(args.root)),'timing':str(timing.relative_to(args.root)),'group':group}
        try:
            identity=(digest(net),digest(timing))
            record.update(netlist_sha256=identity[0],timing_sha256=identity[1])
            if identity in seen:
                record['duplicate']=True
                cases.append(record)
                continue
            seen.add(identity)
            t=perf_counter(); top=load_netlist(net); result,witness=analyze(top)
            record['analysis_seconds']=round(perf_counter()-t,3)
            record['endpoint_count']=result['endpoint_count']
            record['undriven_bits']=result['undriven_bits']
            record['clock_domains']=result['clock_domains']
            report=json.loads(timing.read_bytes())
            record['paths']=evaluate(top,result,report)
            record['fmax']=report['fmax']
            print(f"{record['netlist']}: {record['analysis_seconds']} s, {len(record['paths'])} reported paths",file=sys.stderr,flush=True)
            del top,result,witness,report
        except (OSError,ValueError,TypeError,KeyError,RecursionError) as exc:
            record['error']=str(exc)
            print(f"{record['netlist']}: {exc}",file=sys.stderr,flush=True)
        cases.append(record)
    print(json.dumps({'schema':1,'method':'retrospective, unique-net worst-tie percentiles, no timing data in scoring','aggregate':aggregate(cases),'historical':aggregate([c for c in cases if c['group']=='historical']),'recent':aggregate([c for c in cases if c['group']=='recent']),'nix':aggregate([c for c in cases if c['group']=='nix']),'cases':cases},indent=2))
    return int(not cases or any('error' in case for case in cases))


if __name__=='__main__':
    raise SystemExit(main())
