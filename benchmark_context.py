"""Reproducible synthetic benchmark; no real user conversation is sent.
Run: env/Scripts/python benchmark_context.py [--ollama]
"""
import argparse
import json
import os
import statistics
import tempfile
import time
from pathlib import Path
from conversation import Memory
from main import PROMPT, voice_thinking


def baseline(memory, query):
    words = set(query.lower().split())
    facts = [r[0] for r in memory.db.execute('SELECT content FROM memories ORDER BY rowid DESC')]
    facts.sort(key=lambda text: -len(words & set(text.lower().split())))
    return [dict(role='system', content=PROMPT+'\nBộ nhớ:\n'+'\n'.join(facts[:12])[:4000])] + memory.recent()


def measure_ollama(context):
    import ollama
    client = ollama.Client(host=os.getenv('OLLAMA_HOST', 'http://127.0.0.1:11434'), timeout=120)
    thinking = voice_thinking(client)
    started, first, final = time.perf_counter(), None, None
    stream = client.chat(model=os.getenv('OLLAMA_MODEL', 'gemma4:e4b'), messages=context,
                         stream=True, keep_alive='15m', think=thinking,
                         options={'num_predict':32, 'temperature':0})
    try:
        for event in stream:
            if event['message']['content'] and first is None:
                first = (time.perf_counter()-started)*1000
            if event.get('done'):
                final = event
    finally:
        stream.close()
    return dict(first_token_ms=round(first, 1) if first else None,
                prompt_tokens=final.get('prompt_eval_count') if final else None,
                prompt_eval_ms=round(final.get('prompt_eval_duration',0)/1e6,1) if final else None)


def run(with_ollama=False):
    with tempfile.TemporaryDirectory() as folder:
        memory = Memory(Path(folder)/'bench.db')
        try:
            memory.add('user', 'Dự án Sao Mai dùng SQLite và Python, chạy offline tại Đà Nẵng.')
            memory.add('assistant', 'Dự án Sao Mai chạy offline, dùng SQLite và Python.')
            filler = ('Đây là một lượt trao đổi về lịch đọc sách và sinh hoạt trong ngày. '*12)
            rows = [(role, f'Lượt {i}: '+filler) for i in range(5000)
                    for role in ('user','assistant')]
            with memory.db:
                memory.db.executemany('INSERT INTO history(role,content) VALUES (?,?)', rows)
            for i in range(40):
                memory.remember(f'Tôi thích món ăn số {i} vào cuối tuần. '+ 'Thông tin sở thích cá nhân. '*5)
            query = 'Dự án Sao Mai dùng công nghệ gì?'
            memory.add('user', query)
            old = baseline(memory, query)
            latencies = []
            for _ in range(100):
                new = memory.build_context(PROMPT, query)
                latencies.append(memory.last_context_stats['build_ms'])
            old_chars = sum(len(m['content']) for m in old)
            new_chars = sum(len(m['content']) for m in new)
            result = dict(history_messages=memory.db.execute('SELECT count(*) FROM history').fetchone()[0],
                          samples=100, baseline_chars=old_chars, optimized_chars=new_chars,
                          reduction_percent=round(100*(1-new_chars/old_chars),1),
                          context_build_p50_ms=statistics.median(latencies),
                          context_build_p95_ms=sorted(latencies)[94],
                          old_fact_retrieved=any('SQLite' in m['content'] for m in new))
            if with_ollama:
                # Warm the model before measurements. These two single observations
                # are not a latency guarantee; cache reuse and GPU load affect timing.
                measure_ollama([dict(role='user',content='Chào')])
                result['ollama_baseline'] = measure_ollama(old)
                result['ollama_optimized'] = measure_ollama(new)
            return result
        finally:
            memory.db.close()

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--ollama', action='store_true')
    args = parser.parse_args()
    print(json.dumps(run(args.ollama), ensure_ascii=False, indent=2))
