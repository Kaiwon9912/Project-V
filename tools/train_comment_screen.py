"""M10: train the comment screen that replaces the decision model (d3) on LIVE.

Two logistic regressions on the bge-m3 vector of a comment: "spam" and "worth an answer".
The labels are the decision model's own answers (distillation) on every comment the app has
seen (telemetry, comment scenarios, the replay fixture), plus hand labels in
``tools/comment_screen_seed.jsonl`` that always win. d3 answers are cached in
``data/comment-screen-labels.jsonl``, so d3 is only needed for comments not labelled yet;
without d3 the cached and hand labels are used.

    env\\Scripts\\python.exe tools\\train_comment_screen.py            # label new comments, train, save
    env\\Scripts\\python.exe tools\\train_comment_screen.py --no-label # train on cached labels only

Output: ``data/comment-screen.json`` (read by ``live_actions.ScreenModel``).

Measured 19/11/2026 (675 comments, 5-fold): "worth" follows d3 well (correlation ~0.62), but
the skip decision (spam >= .85 and worth < .5) agreed with d3 on only a few comments, so the
vector screen scores comments and never drops them; ``noise_reason`` still drops the obvious ones.
"""
import argparse
from datetime import datetime, timezone
import glob
import json
from pathlib import Path
import sys
import time

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from live_actions import CommentScreen, Decider, SCREEN_MODEL_PATH  # noqa: E402

LABELS = ROOT / 'data' / 'comment-screen-labels.jsonl'
SEED = ROOT / 'tools' / 'comment_screen_seed.jsonl'
SEED_WEIGHT = 3.0


def comment_texts():
    """Distinct comment texts the app has seen."""
    texts = []
    log = ROOT / 'data' / 'telemetry' / 'responses.jsonl'
    if log.exists():
        for line in log.open(encoding='utf-8', errors='replace'):
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get('event_type') == 'comment' or row.get('kind') == 'user':
                texts.extend((row.get('input') or '').split(' | '))
    for path in glob.glob(str(ROOT / 'data' / 'comment-scenarios' / '*.json')):
        try:
            data = json.loads(Path(path).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        texts.extend(event.get('text', '') for event in data.get('events', []) if isinstance(event, dict))
        for user in data.get('users', []):
            for comment in user.get('comments', []):
                texts.append(comment if isinstance(comment, str) else (comment or {}).get('text', ''))
    replay = ROOT / 'tests' / 'fixtures' / 'live_replay.jsonl'
    if replay.exists():
        for line in replay.open(encoding='utf-8'):
            try:
                texts.append(json.loads(line).get('text', ''))
            except ValueError:
                pass
    return list(dict.fromkeys(t.strip()[:300] for t in texts if isinstance(t, str) and t.strip()))


def read_jsonl(path):
    if not path.exists():
        return []
    rows = []
    for line in path.open(encoding='utf-8'):
        try:
            rows.append(json.loads(line))
        except ValueError:
            pass
    return rows


def label_with_decider(texts, cached, model):
    """Ask the decision model about texts without a cached answer; appends to LABELS."""
    todo = [t for t in texts if t not in cached]
    if not todo:
        return 0
    decider = Decider(model, timeout=10)
    print(f'Nạp {model} để gán nhãn {len(todo)} bình luận mới…', flush=True)
    if not decider.warm():
        print(f'Không gọi được {model}: chỉ dùng nhãn đã lưu và nhãn tay.', flush=True)
        return 0
    done = 0
    LABELS.parent.mkdir(parents=True, exist_ok=True)
    with LABELS.open('a', encoding='utf-8') as output:
        for index, text in enumerate(todo, 1):
            try:
                spam, worth = decider.screen(text)
            except Exception as error:  # one failure is not fatal; three in a row rest the decider
                print(f'  bỏ qua ({type(error).__name__}): {text[:40]}', flush=True)
                time.sleep(.2)
                continue
            cached[text] = (spam, worth)
            output.write(json.dumps(dict(text=text, spam=round(spam, 4), worth=round(worth, 4), source=model),
                                    ensure_ascii=False) + '\n')
            done += 1
            if index % 50 == 0:
                print(f'  {index}/{len(todo)}', flush=True)
    return done


def embed_all(texts, model, batch=32):
    from long_memory import ollama_embed, unit
    embed = ollama_embed(model, timeout=60)
    vectors = []
    for start in range(0, len(texts), batch):
        vectors.extend(unit(v) for v in embed(texts[start:start + batch]))
    return np.stack(vectors).astype(np.float32)


def fit(x, y, weight, l2=1e-2, steps=3000, rate=.1):
    """Logistic regression with soft targets ``y`` and per-sample ``weight`` (Adam on the
    standardized features). Returns (w, b) for the raw features."""
    mean, std = x.mean(0), x.std(0) + 1e-6
    z = (x - mean) / std
    w, b = np.zeros(x.shape[1]), 0.
    m = [np.zeros_like(w), 0.]
    v = [np.zeros_like(w), 0.]
    total = weight.sum()
    for step in range(1, steps + 1):
        p = 1 / (1 + np.exp(-np.clip(z @ w + b, -40, 40)))
        error = (p - y) * weight / total
        grads = [z.T @ error + l2 * w, error.sum()]
        for i, grad in enumerate(grads):
            m[i] = .9 * m[i] + .1 * grad
            v[i] = .999 * v[i] + .001 * grad * grad
            update = rate * (m[i] / (1 - .9 ** step)) / (np.sqrt(v[i] / (1 - .999 ** step)) + 1e-8)
            if i == 0:
                w = w - update
            else:
                b = b - update
    return w / std, b - float((w * mean / std).sum())


def predict(x, w, b):
    return 1 / (1 + np.exp(-np.clip(x @ w + b, -40, 40)))


def evaluate(x, spam, worth, weight, folds=5, seed=7):
    """Cross-validated agreement with the labels: per head at .5, and on the skip decision."""
    order = np.random.default_rng(seed).permutation(len(x))
    hits = dict(spam=0, worth=0, skip=0)
    predicted = np.zeros(len(x))
    skip_true = skip_found = skip_both = 0
    for fold in range(folds):
        test = order[fold::folds]
        train = np.setdiff1d(order, test)
        ws, bs = fit(x[train], spam[train], weight[train])
        ww, bw = fit(x[train], worth[train], weight[train])
        ps, pw = predict(x[test], ws, bs), predict(x[test], ww, bw)
        hits['spam'] += int(((ps >= .5) == (spam[test] >= .5)).sum())
        hits['worth'] += int(((pw >= .5) == (worth[test] >= .5)).sum())
        predicted[test] = pw
        truth = np.array([CommentScreen.is_spam(s, w) for s, w in zip(spam[test], worth[test])])
        found = np.array([CommentScreen.is_spam(s, w) for s, w in zip(ps, pw)])
        hits['skip'] += int((truth == found).sum())
        skip_true += int(truth.sum())
        skip_found += int(found.sum())
        skip_both += int((truth & found).sum())
    scores = {key: round(value / len(x), 3) for key, value in hits.items()}
    scores.update(worth_corr=round(float(np.corrcoef(predicted, worth)[0, 1]), 3),
                  skip_labelled=skip_true, skip_predicted=skip_found, skip_agreed=skip_both)
    return scores


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--decider', default='d3', help='decision model that labels new comments')
    parser.add_argument('--embed', default='bge-m3', help='embedding model (must match the LIVE setting)')
    parser.add_argument('--no-label', action='store_true', help='do not call the decision model')
    parser.add_argument('--output', default=SCREEN_MODEL_PATH)
    args = parser.parse_args()

    cached = {row['text']: (float(row['spam']), float(row['worth'])) for row in read_jsonl(LABELS)
              if isinstance(row.get('text'), str)}
    seed = {row['text']: (float(row['spam']), float(row['worth'])) for row in read_jsonl(SEED)}
    texts = comment_texts()
    if not args.no_label:
        added = label_with_decider([t for t in texts if t not in seed], cached, args.decider)
        print(f'Nhãn mới từ {args.decider}: {added}', flush=True)
    labelled = {text: cached[text] for text in texts if text in cached}
    labelled.update(seed)
    if len(labelled) < 40:
        sys.exit(f'Chỉ có {len(labelled)} bình luận có nhãn; cần ít nhất 40.')
    names = list(labelled)
    spam = np.array([labelled[t][0] for t in names])
    worth = np.array([labelled[t][1] for t in names])
    weight = np.array([SEED_WEIGHT if t in seed else 1. for t in names])
    print(f'Tạo vector {args.embed} cho {len(names)} bình luận…', flush=True)
    x = embed_all(names, args.embed)
    scores = evaluate(x, spam, worth, weight)
    print('Kiểm tra chéo 5 phần:', json.dumps(scores, ensure_ascii=False), flush=True)
    # No class balancing: the probabilities stay calibrated to the labels (measured better).
    ws, bs = fit(x, spam, weight)
    ww, bw = fit(x, worth, weight)
    data = dict(model=args.embed, trained_at=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                samples=dict(total=len(names), seed=len(seed), decider=args.decider), scores=scores,
                spam=dict(w=[round(float(value), 6) for value in ws], b=round(bs, 6)),
                worth=dict(w=[round(float(value), 6) for value in ww], b=round(bw, 6)))
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
    temporary.replace(output)
    print(f'Đã lưu {output}', flush=True)


if __name__ == '__main__':
    main()
