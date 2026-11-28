"""Soak test: run the app on simulated comments for hours, as one continuous LIVE, and watch it.

Before a long real LIVE (6–24 h): finds memory leaks, slowdowns, stalls and errors that a
45-minute LIVE never shows. Nothing is broadcast; nothing is written to the real LIVE memory
(a simulation keeps its memory in RAM).

How to run (the app must be open, and NOT connected to TikTok LIVE):
  1. In the control room, copy the address from the browser bar
     (http://127.0.0.1:<port>/control.html#<token>).
  2. .\\env\\Scripts\\python.exe tools\\soak_test.py --url "<address>" --hours 8
  3. Leave it running (Ctrl+C stops early and still writes the report).

Traffic: one comment session that never restarts (scenarios reset the short-term memory, so
comments are injected one by one). A cycle (60 min by default) has a busy stretch (a comment
every 2–6 s, sometimes several at once), normal talk (every 8–20 s), a quiet stretch with no
comment (the AI talks by itself) and normal talk again; test gifts now and then.

Every ``--every`` seconds it records: app RAM (working set, private bytes), handles and threads,
the stage window's RAM (Edge), Ollama RAM and loaded models, GPU memory, temperature, load and
power, the queue, and from the response log the turns, their latency, interruptions and errors.
Output in ``data/soak/``: ``soak-<time>.csv`` (one row per sample) and ``soak-<time>.md``
(trends per hour and a verdict: ĐẠT / CẦN XEM / KHÔNG ĐẠT).
"""
import argparse
from datetime import datetime
import csv
import json
from pathlib import Path
import random
import statistics
import subprocess
import sys
import time
from urllib.error import URLError, HTTPError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent.parent
LOG = ROOT / 'data' / 'telemetry' / 'responses.jsonl'
OUT = ROOT / 'data' / 'soak'
WARMUP_MIN = 30  # memory settles (models, caches) before a trend means a leak

FIELDS = ['time', 'elapsed_min', 'phase', 'comments_sent', 'gifts_sent', 'reachable', 'status', 'pending',
          'app_ws_mb', 'app_private_mb', 'app_handles', 'app_threads', 'stage_mb', 'stage_processes',
          'ollama_mb', 'models_vram_mb', 'gpu_mem_mb', 'gpu_temp_c', 'gpu_util', 'gpu_power_w',
          'turns', 'completed', 'interrupted', 'errors', 'idle_turns', 'fillers',
          'first_audio_p50_s', 'first_audio_p90_s', 'first_audio_max_s', 'total_p90_s', 'since_last_turn_s']

BUILT_IN = ['Miu ơi hôm nay ăn gì chưa', 'chào Miu nha', 'Miu hát một bài đi', 'mới vào, đang nói gì vậy',
            'Miu có người yêu chưa', 'hôm nay mình buồn quá', 'Miu thích mèo hay chó', 'kể chuyện ma đi Miu',
            'trời mưa to quá', 'Miu mấy tuổi rồi', 'cho mình xin tên bài nhạc', 'Miu là AI hả',
            'mình vừa đi làm về mệt ghê', 'haha Miu hài thật', 'Miu dễ thương quá', 'ở đây có ai Hà Nội không',
            'tối nay live đến mấy giờ', 'Miu biết chơi game gì', 'cho mình lời khuyên học tiếng Anh', '❤️❤️❤️']
NAMES = ['Lan', 'Minh', 'Hùng', 'Trang', 'Tuấn', 'Ngọc', 'Phúc', 'Vy', 'Khoa', 'Linh', 'Bảo', 'An', 'Duy',
         'Mai', 'Quân', 'Thảo', 'Huy', 'Yến', 'Long', 'Nhi']
GIFTS = [dict(gift_id=5655, name='Rose', diamonds=1), dict(gift_id=5269, name='TikTok', diamonds=1),
         dict(gift_id=6064, name='GG', diamonds=1), dict(gift_id=5827, name='Ice Cream Cone', diamonds=1)]


# -- the app's control API ------------------------------------------------------------------
def parse_url(url):
    """(base, port, token) from the control room address."""
    parts = urlsplit(url.strip())
    if parts.scheme != 'http' or parts.hostname not in ('127.0.0.1', 'localhost') or not parts.port or not parts.fragment:
        raise ValueError('Cần địa chỉ phòng điều khiển dạng http://127.0.0.1:<cổng>/control.html#<mã>.')
    return f'http://127.0.0.1:{parts.port}', parts.port, parts.fragment


class App:
    def __init__(self, base, token, timeout=10):
        self.base, self.token, self.timeout = base, token, timeout

    def get(self, path):
        request = Request(self.base + path, headers={'X-Avatar-Token': self.token})
        with urlopen(request, timeout=self.timeout) as response:
            return json.loads(response.read())

    def post(self, path, body):
        request = Request(self.base + path, data=json.dumps(body).encode(), method='POST',
                          headers={'X-Avatar-Token': self.token, 'Origin': self.base,
                                   'Content-Type': 'application/json'})
        try:
            with urlopen(request, timeout=self.timeout) as response:
                return json.loads(response.read())
        except HTTPError as error:
            try:
                message = json.loads(error.read()).get('error')
            except ValueError:
                message = None
            raise ValueError(message or f'HTTP {error.code}') from None


# -- machine readings (Windows; no extra packages) ------------------------------------------
def run(command, timeout=20):
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=timeout,
                              creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout
    except (OSError, subprocess.SubprocessError):
        return ''


def listening_pid(port, netstat=None):
    """PID of the process listening on 127.0.0.1:<port> (the app)."""
    text = netstat if netstat is not None else run(['netstat', '-ano', '-p', 'TCP'])
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[3] == 'LISTENING' and parts[1].endswith(f':{port}'):
            return int(parts[4])
    return None


PROCESS_SCRIPT = r"""
$p = Get-Process -Id {pid} -ErrorAction SilentlyContinue
$edge = @(Get-CimInstance Win32_Process -Filter "Name='msedge.exe'" | Where-Object {{ $_.CommandLine -like '*stage-browser-profile*' }})
$ollama = @(Get-Process -Name 'ollama*' -ErrorAction SilentlyContinue)
[pscustomobject]@{{
  ws = if ($p) {{ $p.WorkingSet64 }} else {{ $null }}; priv = if ($p) {{ $p.PrivateMemorySize64 }} else {{ $null }}
  handles = if ($p) {{ $p.HandleCount }} else {{ $null }}; threads = if ($p) {{ $p.Threads.Count }} else {{ $null }}
  edge = ($edge | Measure-Object -Property WorkingSetSize -Sum).Sum; edgen = $edge.Count
  ollama = ($ollama | Measure-Object -Property WorkingSet64 -Sum).Sum
}} | ConvertTo-Json -Compress
"""


def mb(value):
    return None if value in (None, '') else round(float(value) / 2**20, 1)


def process_stats(pid):
    text = run(['powershell', '-NoProfile', '-NonInteractive', '-Command', PROCESS_SCRIPT.format(pid=int(pid or 0))])
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    return dict(app_ws_mb=mb(data.get('ws')), app_private_mb=mb(data.get('priv')), app_handles=data.get('handles'),
                app_threads=data.get('threads'), stage_mb=mb(data.get('edge')), stage_processes=data.get('edgen'),
                ollama_mb=mb(data.get('ollama')))


def gpu_stats(text=None):
    text = text if text is not None else run(['nvidia-smi', '--query-gpu=memory.used,temperature.gpu,utilization.gpu,power.draw',
                                              '--format=csv,noheader,nounits'])
    try:
        used, temp, util, power = [part.strip() for part in text.splitlines()[0].split(',')[:4]]
        number = lambda v: None if v in ('', '[N/A]', 'N/A') else float(v)
        return dict(gpu_mem_mb=number(used), gpu_temp_c=number(temp), gpu_util=number(util), gpu_power_w=number(power))
    except (IndexError, ValueError):
        return {}


def ollama_vram(host='http://127.0.0.1:11434'):
    try:
        with urlopen(host + '/api/ps', timeout=5) as response:
            models = json.loads(response.read()).get('models', [])
        return dict(models_vram_mb=mb(sum(m.get('size_vram') or 0 for m in models)),
                    models=[m.get('name') for m in models])
    except (OSError, ValueError, URLError):
        return dict(models_vram_mb=None, models=[])


# -- the response log ------------------------------------------------------------------------
class LogTail:
    """New simulated turns appended to the response log since the last read."""
    def __init__(self, path):
        self.path = Path(path)
        self.offset = self.path.stat().st_size if self.path.exists() else 0
        self.last_turn_at = None

    def read(self):
        if not self.path.exists():
            return []
        size = self.path.stat().st_size
        if size < self.offset:  # the log was cleared
            self.offset = 0
        rows = []
        with self.path.open('rb') as source:
            source.seek(self.offset)
            data = source.read()
        end = data.rfind(b'\n') + 1  # a line still being written waits for the next read
        self.offset += end
        for line in data[:end].splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get('kind') == 'simulation':
                rows.append(row)
        if rows:
            self.last_turn_at = time.time()
        return rows


def percentile(values, share):
    values = sorted(v for v in values if v is not None)
    if not values:
        return None
    return values[min(len(values) - 1, int(round(share * (len(values) - 1))))]


def turn_stats(rows):
    audio = [r['first_audio_ms'] / 1000 for r in rows if r.get('first_audio_ms') and r.get('event_type') != 'idle']
    total = [r['total_ms'] / 1000 for r in rows if r.get('total_ms') and r.get('event_type') != 'idle']
    status = [r.get('status') for r in rows]
    rounded = lambda v: None if v is None else round(v, 2)
    return dict(turns=len(rows), completed=status.count('completed'), interrupted=status.count('interrupted'),
                errors=status.count('error'), idle_turns=sum(r.get('event_type') == 'idle' for r in rows),
                fillers=sum(bool(r.get('filler')) for r in rows),
                first_audio_p50_s=rounded(percentile(audio, .5)), first_audio_p90_s=rounded(percentile(audio, .9)),
                first_audio_max_s=rounded(max(audio) if audio else None), total_p90_s=rounded(percentile(total, .9)))


# -- traffic -----------------------------------------------------------------------------------
PHASES = (('đông', .17, (2, 6)), ('vừa', .33, (8, 20)), ('vắng', .25, None), ('vừa', .25, (8, 20)))


def comment_pool():
    texts = []
    for path in sorted((ROOT / 'data' / 'comment-scenarios').glob('*.json')):
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        texts += [e.get('text') for e in data.get('events', []) if isinstance(e, dict) and isinstance(e.get('text'), str)]
        for user in data.get('users', []):
            texts += [c if isinstance(c, str) else (c or {}).get('text') for c in user.get('comments', [])]
    seed = ROOT / 'tools' / 'comment_screen_seed.jsonl'
    if seed.exists():
        for line in seed.read_text(encoding='utf-8').splitlines():
            try:
                texts.append(json.loads(line)['text'])
            except (ValueError, KeyError):
                pass
    texts = [t.strip()[:300] for t in texts + BUILT_IN if isinstance(t, str) and t.strip() and '<' not in t]
    return list(dict.fromkeys(texts))


class Traffic:
    """When to send the next comment or gift: cycles of busy, normal, quiet, normal."""
    def __init__(self, cycle_s=3600, seed=7, gifts_every_s=480, pool=None):
        self.cycle_s, self.gifts_every_s = cycle_s, gifts_every_s
        self.random = random.Random(seed)
        self.pool = pool or BUILT_IN
        self.regulars = [f'{n} {self.random.randint(10, 99)}' for n in self.random.sample(NAMES, 8)]
        self.next_comment = 0.
        self.next_gift = gifts_every_s * self.random.uniform(.3, 1)

    def phase(self, elapsed):
        at = (elapsed % self.cycle_s) / self.cycle_s
        for name, share, gap in PHASES:
            if at < share:
                return name, gap
            at -= share
        return PHASES[-1][0], PHASES[-1][2]

    def viewer(self):
        if self.random.random() < .45:
            return self.random.choice(self.regulars)
        return f'{self.random.choice(NAMES)} {self.random.randint(100, 999)}'

    def due(self, elapsed):
        """Actions due at ``elapsed`` seconds: ('comment', name, text, count) or ('gift', gift dict)."""
        actions = []
        name, gap = self.phase(elapsed)
        if gap is None:
            self.next_comment = max(self.next_comment, elapsed)
        elif elapsed >= self.next_comment:
            burst = self.random.random() < (.3 if name == 'đông' else .05)
            for _ in range(self.random.randint(2, 4) if burst else 1):
                actions.append(('comment', self.viewer(), self.random.choice(self.pool), 1))
            self.next_comment = elapsed + self.random.uniform(*gap)
        if self.gifts_every_s and gap is not None and elapsed >= self.next_gift:
            gift = dict(self.random.choice(GIFTS), viewer=self.viewer(), count=self.random.choice((1, 1, 1, 5, 10)), combo=False)
            actions.append(('gift', gift))
            self.next_gift = elapsed + self.gifts_every_s * self.random.uniform(.6, 1.4)
        return actions


# -- the report ----------------------------------------------------------------------------------
def slope_per_hour(samples, key, after_min=WARMUP_MIN):
    """Least-squares trend of ``key`` in units per hour, after the warm-up."""
    points = [(s['elapsed_min'] / 60, s[key]) for s in samples
              if s.get(key) is not None and s['elapsed_min'] >= after_min]
    if len(points) < 3 or points[-1][0] - points[0][0] < .25:
        return None
    mean_x = statistics.fmean(x for x, _ in points)
    mean_y = statistics.fmean(y for _, y in points)
    spread = sum((x - mean_x) ** 2 for x, _ in points)
    return sum((x - mean_x) * (y - mean_y) for x, y in points) / spread if spread else None


def verdict(samples, turns, stalls, unreachable_runs):
    """[(level, text)] with level 0 ok, 1 to look at, 2 failed."""
    checks = []

    def check(value, warn, fail, text):
        if value is None:
            return
        level = 2 if fail is not None and value > fail else 1 if value > warn else 0
        checks.append((level, text))

    for key, warn, fail, label in (('app_private_mb', 30, 100, 'RAM riêng của app'), ('stage_mb', 50, 150, 'RAM cửa sổ sân khấu'),
                                   ('gpu_mem_mb', 100, 300, 'bộ nhớ GPU'), ('ollama_mb', 100, 300, 'RAM Ollama')):
        value = slope_per_hour(samples, key)
        check(value, warn, fail, f'{label}: {value:+.0f} MB/giờ sau {WARMUP_MIN} phút đầu' if value is not None else '')
    handles = slope_per_hour(samples, 'app_handles')
    check(handles, 300, 1500, f'handle của app: {handles:+.0f}/giờ' if handles is not None else '')
    threads = slope_per_hour(samples, 'app_threads')
    check(threads, 5, 30, f'luồng của app: {threads:+.1f}/giờ' if threads is not None else '')
    total = len(turns)
    if not total:
        checks.append((2, 'Không có lượt nói nào được ghi: app không trả lời bình luận giả lập.'))
    else:
        errors = sum(t.get('status') == 'error' for t in turns)
        check(errors / total * 100, 1, 5, f'lỗi: {errors}/{total} lượt ({errors / total:.1%})')
        cut = sum(t.get('status') == 'interrupted' for t in turns)
        check(cut / total * 100, 20, 40, f'bị ngắt: {cut}/{total} lượt ({cut / total:.1%})')
        audio = [(t['_at'], t['first_audio_ms'] / 1000) for t in turns if t.get('first_audio_ms') and t.get('event_type') != 'idle']
        if len(audio) >= 20:
            quarter = len(audio) // 4
            first, last = percentile([a for _, a in audio[:quarter]], .5), percentile([a for _, a in audio[-quarter:]], .5)
            growth = last - first
            check(growth, 1, 3, f'độ trễ tới câu đầu (trung vị): {first:.1f}s lúc đầu → {last:.1f}s lúc cuối')
            p90 = percentile([a for _, a in audio], .9)
            check(p90, 6, 10, f'độ trễ tới câu đầu, 90% lượt dưới {p90:.1f}s')
    longest = max(stalls, default=0)
    check(longest / 60, 3, 5, f'lần đứng lâu nhất (có bình luận chờ mà không nói): {longest / 60:.1f} phút'
          if stalls else 'không lần nào bị đứng (có bình luận chờ mà không nói)')
    check(unreachable_runs, 0, 2, f'app không phản hồi: {unreachable_runs} lần liên tiếp dài nhất')
    temps = [s['gpu_temp_c'] for s in samples if s.get('gpu_temp_c') is not None]
    if temps:
        check(max(temps), 80, 87, f'nhiệt độ GPU cao nhất: {max(temps):.0f}°C')
    return [(level, text) for level, text in checks if text]


def write_report(path, args, samples, turns, stalls, unreachable_runs, started, ended, stop_reason):
    checks = verdict(samples, turns, stalls, unreachable_runs)
    worst = max((level for level, _ in checks), default=0)
    title = ('ĐẠT', 'CẦN XEM', 'KHÔNG ĐẠT')[worst]
    marks = ('✅', '⚠️', '❌')
    hours = (ended - started) / 3600
    lines = [f'# Chạy thử dài: {title}', '',
             f'- Từ {datetime.fromtimestamp(started):%d/%m %H:%M} đến {datetime.fromtimestamp(ended):%d/%m %H:%M} '
             f'({hours:.1f} giờ, dự kiến {args.hours} giờ). Dừng vì: {stop_reason}.',
             f'- Gửi {samples[-1]["comments_sent"] if samples else 0} bình luận, {samples[-1]["gifts_sent"] if samples else 0} quà thử; '
             f'{len(turns)} lượt nói, {sum(t.get("event_type") == "idle" for t in turns)} lượt tự nói, '
             f'{sum(bool(t.get("filler")) for t in turns)} câu chờ.', '', '## Kết quả', '']
    lines += [f'- {marks[level]} {text}' for level, text in checks] or ['- Chưa đủ dữ liệu.']
    lines += ['', '## Theo giờ', '', '| Giờ | RAM app (MB) | Sân khấu (MB) | GPU (MB) | Nhiệt GPU | Lượt | Lỗi | Trễ trung vị (s) |',
              '|---|---|---|---|---|---|---|---|']
    for hour in range(int(hours) + 1):
        chunk = [s for s in samples if hour * 60 <= s['elapsed_min'] < (hour + 1) * 60]
        if not chunk:
            continue
        hour_turns = [t for t in turns if hour * 3600 <= t['_at'] - started < (hour + 1) * 3600]
        last = lambda key: next((s[key] for s in reversed(chunk) if s.get(key) is not None), '—')
        audio = [t['first_audio_ms'] / 1000 for t in hour_turns if t.get('first_audio_ms') and t.get('event_type') != 'idle']
        median = percentile(audio, .5)
        lines.append(f'| {hour + 1} | {last("app_private_mb")} | {last("stage_mb")} | {last("gpu_mem_mb")} | {last("gpu_temp_c")} | '
                     f'{len(hour_turns)} | {sum(t.get("status") == "error" for t in hour_turns)} | '
                     f'{"—" if median is None else f"{median:.1f}"} |')
    lines += ['', f'Số liệu từng lần đo: `{path.with_suffix(".csv").name}`. Lỗi trong log: tìm `"status": "error"` '
              'với `"kind": "simulation"` trong `data/telemetry/responses.jsonl`.']
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return title, checks


# -- the run ---------------------------------------------------------------------------------------
def main(argv=None, clock=time.time, sleep=time.sleep):
    parser = argparse.ArgumentParser(description='Chạy thử dài bằng bình luận giả lập và theo dõi app.')
    parser.add_argument('--url', required=True, help='địa chỉ phòng điều khiển (có #mã)')
    parser.add_argument('--hours', type=float, default=8)
    parser.add_argument('--every', type=float, default=60, help='giây giữa hai lần đo')
    parser.add_argument('--cycle-min', type=float, default=60, help='độ dài một vòng đông–vừa–vắng–vừa (phút)')
    parser.add_argument('--gift-every-min', type=float, default=8, help='0 = không gửi quà thử')
    parser.add_argument('--stall-min', type=float, default=3, help='bao lâu không nói khi có bình luận chờ thì coi là đứng')
    parser.add_argument('--seed', type=int, default=7)
    parser.add_argument('--out', default=str(OUT))
    parser.add_argument('--log', default=str(LOG), help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    base, port, token = parse_url(args.url)
    app = App(base, token)
    try:
        health = app.get('/healthz')
    except (OSError, ValueError, URLError) as error:
        sys.exit(f'Không mở được app ở {base}: {error}. App đã mở chưa, địa chỉ có đúng không?')
    if health.get('source') == 'tiktok' and health.get('tiktok') in ('connected', 'connecting'):
        sys.exit('App đang kết nối TikTok LIVE thật. Ngắt kết nối trước khi chạy thử.')
    if not health.get('engine_ready'):
        print('Cảnh báo: app chưa nạp xong model, các lượt đầu sẽ chậm.', flush=True)
    pid = listening_pid(port)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d-%H%M')
    csv_path, report_path = out / f'soak-{stamp}.csv', out / f'soak-{stamp}.md'
    traffic = Traffic(cycle_s=args.cycle_min * 60, seed=args.seed, gifts_every_s=args.gift_every_min * 60,
                      pool=comment_pool())
    tail = LogTail(args.log)
    samples, turns, stalls = [], [], []
    sent = dict(comments=0, gifts=0)
    unreachable = unreachable_runs = 0
    stall_since = None
    started = clock()
    next_sample = started
    end = started + args.hours * 3600
    stop_reason = 'hết thời gian'
    pending = 0
    print(f'Chạy thử {args.hours} giờ · app PID {pid or "?"} · ghi vào {csv_path}', flush=True)
    with csv_path.open('w', newline='', encoding='utf-8-sig') as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, extrasaction='ignore')
        writer.writeheader()
        try:
            while clock() < end:
                now = clock()
                elapsed = now - started
                for action in traffic.due(elapsed):
                    try:
                        if action[0] == 'comment':
                            app.post('/api/simulator', dict(action='inject', name=action[1], comment=action[2], count=action[3]))
                            sent['comments'] += action[3]
                        else:
                            app.post('/api/gifts', dict(action='test', gift=action[1]))
                            sent['gifts'] += 1
                    except (OSError, ValueError, URLError) as error:
                        print(f'  không gửi được {action[0]}: {error}', flush=True)
                if now >= next_sample:
                    next_sample = now + args.every
                    new = tail.read()
                    for row in new:
                        row['_at'] = now
                    turns += new
                    sample = dict(time=datetime.now().strftime('%Y-%m-%d %H:%M:%S'), elapsed_min=round(elapsed / 60, 2),
                                  phase=traffic.phase(elapsed)[0], comments_sent=sent['comments'], gifts_sent=sent['gifts'])
                    try:
                        state = app.get('/api/live')
                        pending = state.get('pending') or 0
                        sample.update(reachable=1, status=state.get('status'), pending=pending)
                        if state.get('source') == 'tiktok' and state.get('status') in ('connected', 'connecting'):
                            stop_reason = 'có người kết nối TikTok LIVE thật'
                            break
                        unreachable = 0
                    except (OSError, ValueError, URLError):
                        sample.update(reachable=0)
                        unreachable += 1
                        unreachable_runs = max(unreachable_runs, unreachable)
                    sample.update(process_stats(pid), **gpu_stats())
                    sample.update({k: v for k, v in ollama_vram().items() if k != 'models'})
                    sample.update(turn_stats(new))
                    last_turn = tail.last_turn_at or started
                    sample['since_last_turn_s'] = round(now - last_turn)
                    if pending and now - last_turn >= args.stall_min * 60:
                        stall_since = stall_since or last_turn
                    elif stall_since is not None:
                        stalls.append(now - stall_since)
                        stall_since = None
                    samples.append(sample)
                    writer.writerow(sample)
                    handle.flush()
                    print(f'{sample["time"][11:]} · {sample["phase"]:4} · RAM app {sample.get("app_private_mb")} MB · '
                          f'sân khấu {sample.get("stage_mb")} MB · GPU {sample.get("gpu_mem_mb")} MB {sample.get("gpu_temp_c")}°C · '
                          f'chờ {pending} · {sample["turns"]} lượt'
                          + (f', trễ {sample["first_audio_p50_s"]}s' if sample['first_audio_p50_s'] is not None else '')
                          + (f' · ĐỨNG {round((now - stall_since) / 60, 1)} phút' if stall_since else ''), flush=True)
                sleep(.5)
        except KeyboardInterrupt:
            stop_reason = 'bấm Ctrl+C'
        finally:
            if stall_since is not None:
                stalls.append(clock() - stall_since)
            try:
                app.post('/api/simulator', dict(action='stop'))
            except (OSError, ValueError, URLError):
                pass
    title, checks = write_report(report_path, args, samples, turns, stalls, unreachable_runs, started, clock(), stop_reason)
    print(f'\nKết quả: {title}', flush=True)
    for level, text in checks:
        print(f'  {("OK  ", "XEM ", "LỖI ")[level]}{text}', flush=True)
    print(f'Báo cáo: {report_path}', flush=True)
    return title


if __name__ == '__main__':
    main()
