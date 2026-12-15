# Read-only progress page for the Ghidra runs: http://<server>:1111/ (vast.ai maps it to a public port).
# Jobs: /opt/z50/work (full: auto-analysis) and /opt/z50/work_quick (no analysis, parallel export).
# Shows per job: phase, minutes in phase, current analyzer, decompile rate and ETA; machine CPU use.
import html
import json
import os
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path('/opt/z50')
JOBS = {'full': ROOT/'work', 'flow(A)': ROOT/'work_flow', 'diff(C)': ROOT/'work_diff',
        'z30(B)': ROOT/'work_z30', 'z6(B)': ROOT/'work_z6', 'z7(B)': ROOT/'work_z7'}
ANALYZER = re.compile(r'\((\w+Analyzer|\w+Cmd|AutoAnalysisManager)\)')


def read(path, default=''):
    try:
        return Path(path).read_text(errors='replace')
    except OSError:
        return default


def cpu_busy(sample=0.5):
    def snap():
        v = list(map(int, read('/proc/stat').splitlines()[0].split()[1:]))
        return sum(v), v[3] + v[4]
    t1, i1 = snap(); time.sleep(sample); t2, i2 = snap()
    return round(100 * (1 - (i2 - i1) / max(1, t2 - t1)), 1)


def job(name, work):
    phase = read(work/'phase.txt').splitlines() + ['', '', '0']
    if not phase[0]:
        return dict(job=name, phase='not started')
    status = {}
    try:
        status = json.loads(read(work/'status.json') or '{}')
    except ValueError:
        pass
    minutes = (time.time()*1000 - int(phase[2])) / 60000 if phase[2].isdigit() else None
    log = read(work/'headless.log').splitlines()
    analyzers = [m.group(1) for l in log[-400:] for m in [ANALYZER.search(l)] if m]
    warn = sum(1 for l in log if ' WARN ' in l)
    err = [l for l in log if ' ERROR ' in l][-5:]
    tar = sorted(p.name for p in ROOT.glob('z50-ghidra-*.tar.gz')
                 if (name == 'quick') == ('quick' in p.name))
    out = dict(job=name, phase=phase[0], detail=phase[1], minutes_in_phase=round(minutes, 1) if minutes else None,
               current_analyzer=analyzers[-1] if analyzers else None, log_lines=len(log), warnings=warn,
               recent_errors=err, decompile=status, result=tar, exit_code=read(work/'exit_code').strip() or None)
    if status.get('total') and status.get('phase') == 'decompile':
        out['percent'] = round(100 * status['done'] / status['total'], 1)
    return out


def quota_cores():
    try:
        q = int(read('/sys/fs/cgroup/cpu/cpu.cfs_quota_us').strip()); p = int(read('/sys/fs/cgroup/cpu/cpu.cfs_period_us').strip())
        return round(q / p, 1) if q > 0 else os.cpu_count()
    except ValueError:
        return os.cpu_count()


def state():
    mem = dict(l.split(':', 1) for l in read('/proc/meminfo').splitlines()[:3])
    busy = cpu_busy(); quota = quota_cores()
    return dict(time=time.strftime('%H:%M:%S'), cpu_busy_percent=busy, cpus=os.cpu_count(), quota_cores=quota,
                quota_used_percent=round(min(100.0, busy * os.cpu_count() / quota), 1),
                load=os.getloadavg(), mem={k: v.strip() for k, v in mem.items()},
                jobs=[job(n, w) for n, w in JOBS.items()])


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        s = state()
        if self.path.startswith('/status.json'):
            body = json.dumps(s, indent=2).encode(); ctype = 'application/json'
        else:
            rows = ''
            for j in s['jobs']:
                d = j.get('decompile', {})
                speed = (f"{d.get('done')}/{d.get('total')} ({j.get('percent', '')}%), {d.get('per_sec', '')} func/s, "
                         f"ETA {d.get('eta_min', '')} min, failed {d.get('failed', '')}") if d.get('total') else '-'
                rows += (f"<tr><td><b>{j['job']}</b></td><td>{html.escape(j['phase'])}</td>"
                         f"<td>{j.get('minutes_in_phase', '')}</td><td>{html.escape(str(j.get('current_analyzer') or ''))}</td>"
                         f"<td>{html.escape(speed)}</td><td>{j.get('warnings', '')}</td>"
                         f"<td>{html.escape(', '.join(j.get('result') or []))}</td></tr>")
            errs = ''.join(f"<pre>{html.escape(chr(10).join(j.get('recent_errors') or []))}</pre>" for j in s['jobs'])
            body = (f"<html><head><meta http-equiv='refresh' content='20'><title>Z50 Ghidra</title></head>"
                    f"<body style='font-family:monospace'><h2>Z50 Ghidra - quota {s['quota_cores']} cores used {s['quota_used_percent']}% (host {s['cpu_busy_percent']}% of {s['cpus']}) "
                    f"(load {s['load'][0]:.1f})</h2><p>{s['time']} mem {html.escape(str(s['mem']))}</p>"
                    f"<table border=1 cellpadding=4><tr><th>job</th><th>phase</th><th>min in phase</th>"
                    f"<th>current analyzer</th><th>decompile speed / ETA</th><th>warnings</th><th>result</th></tr>{rows}</table>"
                    f"<h3>recent errors</h3>{errs}</body></html>").encode()
            ctype = 'text/html; charset=utf-8'
        self.send_response(200); self.send_header('Content-Type', ctype); self.end_headers(); self.wfile.write(body)

    def log_message(self, *a):
        pass


ThreadingHTTPServer(('0.0.0.0', 1111), H).serve_forever()
