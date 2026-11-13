# usage: python3 -I agg.py  -> per-arm aggregate over finished g2_<arm>_<task> runs (T01-T10 substantive, T00 control)
import json, os, sys, statistics
D = os.path.dirname(os.path.abspath(__file__))
exec(open(os.path.join(D, 'score.py')).read().split("if __name__")[0])
ARMS = ['bS', 'bA', 'bD', 'aD', 'cD', 'dC']
EXP_BOOT = {'bS': 'b', 'bA': 'b', 'bD': 'b', 'aD': 'a', 'cD': 'c', 'dC': 'b'}
rows = {}
for a in ARMS:
    for t in ['T%02d' % i for i in range(11)]:
        run = f'g2_{a}_{t}'
        if os.path.exists(f'{S}/runs/{run}/rc'):
            rows[run] = score(run)
json.dump(rows, open(f'{S}/g2/agg.json', 'w'), indent=1)
med = lambda v: statistics.median(v) if v else None
blocking = lambda r: r['yield_ms'] == 1800000 and not r['yield_control']
hdr = ['arm', 'n', 'wf', 'bootOK', 'T00_noWF', 'native', 'pre_wf_med', 'children_med[min-max]', 'RF_flag', 'RF_finals/children',
       'blocking', 'yield1000', 'yield_ctl', 'own_calls_med', 'msgs2kids', 'moved_rundir', 'cell_out_tok_med', 'root_reqs_med', 'secs_med', 'rc!=0/no_result']
print('\t'.join(hdr))
allR = []
for a in ARMS:
    R = [r for k, r in rows.items() if k.startswith(f'g2_{a}_') and not k.endswith('T00')]
    C = [r for k, r in rows.items() if k == f'g2_{a}_T00']
    allR += R
    wf = [r for r in R if r['wf_cells'] > 0]
    ch = [r['child_threads'] for r in wf]
    print('\t'.join(str(x) for x in [
        a, len(R), len(wf), sum(1 for r in wf if r['boot'] == EXP_BOOT[a]),
        f"{sum(1 for r in C if r['wf_cells'] == 0)}/{len(C)}",
        sum(r['native_spawn_calls'] for r in R), med([r['pre_wf_calls'] for r in wf]),
        f"{med(ch)}[{min(ch, default=None)}-{max(ch, default=None)}]",
        sum(1 for r in wf if r.get('resultFiles_flag')),
        f"{sum(r['child_resultfile_finals'] for r in wf)}/{sum(r['child_finals'] for r in wf)}",
        sum(1 for r in wf if blocking(r)), sum(1 for r in wf if r['yield_ms'] == 1000), sum(1 for r in wf if r['yield_control']),
        med([r['other_calls_after_wf'] for r in wf]), sum(1 for r in wf if r['root_msgs_to_children']),
        sum(1 for r in wf if r['root_moved_or_deleted_cxu']),
        med([r['wf_cell_cost'][1] for r in wf if r['wf_cell_cost']]),
        med([r['root_usage'][0] for r in wf if r['root_usage']]),
        med([float(r['secs']) for r in R if r['secs']]),
        [r['run'] for r in R if r['rc'] != '0' or r['result_json_runs'] == 0]]))
wf = [r for r in allR if r['wf_cells'] > 0]
for name, grp in [('blocking', [r for r in wf if blocking(r)]), ('polling', [r for r in wf if not blocking(r)])]:
    print(name, 'n', len(grp), 'root_reqs_med', med([r['root_usage'][0] for r in grp]), 'root_input_tok_med', med([r['root_usage'][1] for r in grp]),
          'root_max_ctx_med', med([r['root_usage'][3] for r in grp]), 'wait_med', med([r['wait_calls'] for r in grp]), 'own_calls_med', med([r['other_calls_after_wf'] for r in grp]),
          'secs_med', med([float(r['secs']) for r in grp]))
pastes = [p for r in wf if r.get('paste') for p in r['paste'] if p]
if pastes: print('paste cells', len(pastes), 'exact', sum(1 for p in pastes if p['exact']), 'diff_lines', [p['diff_lines'] for p in pastes], 'errors', [r['run'] + ':' + e[:90] for r in wf for e in (r.get('wf_cell_errors') or [])])

# ---- ground-truth yield status and during-workflow root activity (yieldcheck.py, interf.py) ----
import subprocess
runs = [k for k in rows if not k.endswith('T00') and rows[k]['wf_cells'] > 0]
yc = {d['run']: d for d in map(json.loads, subprocess.run([sys.executable, '-I', f'{D}/yieldcheck.py', *runs], capture_output=True, text=True).stdout.splitlines())}
it = {d['run']: d for d in map(json.loads, subprocess.run([sys.executable, '-I', f'{D}/interf.py', *runs], capture_output=True, text=True).stdout.splitlines())}
print('\narm\tn_wf\tblocked(initial=completed)\tyielded\tfailed\tyield_ctl\tpragma1000\tduring:runs_with_shell\tduring:shell_cells_med\tduring:runs_steering\tduring:steer_calls\tduring:runs_reading_rundir')
for a in ARMS:
    R = [r for r in runs if r.startswith(f'g2_{a}_')]
    st = [yc[r]['status'] for r in R]
    du = [it[r].get('during_wf') or {} for r in R]
    print('\t'.join(str(x) for x in [a, len(R), st.count('completed'), st.count('yielded'), st.count('failed'),
        sum(1 for r in R if rows[r]['yield_control']), sum(1 for r in R if rows[r]['yield_ms'] == 1000),
        sum(1 for d in du if d.get('shell_cells')), med([d.get('shell_cells', 0) for d in du]),
        sum(1 for d in du if d.get('steer_calls')), sum(d.get('steer_calls', 0) for d in du), sum(1 for d in du if d.get('reads_run_dir'))]))
for name, sel in [('blocked', lambda r: yc[r]['status'] == 'completed'), ('yielded', lambda r: yc[r]['status'] != 'completed')]:
    g = [rows[r] for r in runs if sel(r)]
    print(name, 'n', len(g), 'root_reqs_med', med([r['root_usage'][0] for r in g]), 'root_input_tok_med', med([r['root_usage'][1] for r in g]),
          'root_max_ctx_med', med([r['root_usage'][3] for r in g]), 'wait_med', med([r['wait_calls'] for r in g]), 'secs_med', med([float(r['secs']) for r in g]),
          'runs_steering', sum(1 for r in runs if sel(r) and (it[r].get('during_wf') or {}).get('steer_calls')),
          'runs_shell_during', sum(1 for r in runs if sel(r) and (it[r].get('during_wf') or {}).get('shell_cells')))
