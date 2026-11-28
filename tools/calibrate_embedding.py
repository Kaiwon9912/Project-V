"""Calibrate the cosine thresholds of M8.3 for one embedding model (run again after changing it).

    env\\Scripts\\python.exe tools\\calibrate_embedding.py [--model bge-m3]

Three uses, each with Vietnamese pairs labelled same (1) or different (0):
- recall:   a viewer comment vs a remembered item; above the threshold the item may be recalled
            (``long_memory.Recall.COSINE_MIN``, plan default 0.55);
- question: a question vs one the AI already asked; above it counts as asking again
            (``RepeatGuard`` ``question_cosine``, plan default 0.85);
- same:     two memory items; above it they are one fact (M8.4 dedupe, plan default 0.88).

For each use the script prints the scores and the threshold that separates the two groups best
(the midpoint of the widest gap that keeps every "different" pair below it, when one exists).
"""
import argparse
import os
import sys

import numpy as np

RECALL = [
    # comment, memory item, related?
    ('Miu có sợ ma không?', 'Miu sợ game kinh dị nhưng vẫn chơi', 1),
    ('Miu thích màu gì nhất', 'Màu yêu thích của Miu là tím pastel', 1),
    ('hôm trước chơi 2048 được bao nhiêu điểm', 'Buổi 16/11: chơi 2048, kỷ lục 4096 điểm', 1),
    ('Miu ăn trà sữa vị gì', 'Miu mê trà sữa trân châu đường đen', 1),
    ('nhớ vụ nước Miu không', 'Phòng gọi nước đi 2048 sai là "nước Miu"', 1),
    ('Miu hứa hát bài gì cuối buổi', 'Miu hứa với phòng sẽ hát một bài cuối buổi', 1),
    ('bữa trước live nói chuyện gì vậy', 'Buổi 15/11: bàn về phim hoạt hình và poll trà sữa', 1),
    ('Miu có nuôi con gì không', 'Miu kể mình có một con mèo ảo tên Bơ', 1),
    ('Miu học giỏi môn nào', 'Miu tự nhận dốt toán nhưng thích văn', 1),
    ('mấy giờ Miu ngủ', 'Miu hay thức khuya xem phim', 1),
    ('Miu có thích mưa không', 'Miu thích nghe tiếng mưa khi live buổi tối', 1),
    ('game kinh dị nào hay', 'Miu sợ game kinh dị nhưng vẫn chơi', 1),
    ('Miu có sợ ma không?', 'Màu yêu thích của Miu là tím pastel', 0),
    ('Miu thích màu gì nhất', 'Miu mê trà sữa trân châu đường đen', 0),
    ('hôm nay trời nóng quá', 'Buổi 16/11: chơi 2048, kỷ lục 4096 điểm', 0),
    ('Miu ăn cơm chưa', 'Phòng gọi nước đi 2048 sai là "nước Miu"', 0),
    ('chào Miu nha', 'Miu hứa với phòng sẽ hát một bài cuối buổi', 0),
    ('bạn ở đâu vậy', 'Miu tự nhận dốt toán nhưng thích văn', 0),
    ('cho xin bài hát hay', 'Miu kể mình có một con mèo ảo tên Bơ', 0),
    ('mình mới đi làm về', 'Miu sợ game kinh dị nhưng vẫn chơi', 0),
    ('Miu có người yêu chưa', 'Buổi 15/11: bàn về phim hoạt hình và poll trà sữa', 0),
    ('tối nay ăn gì ta', 'Miu hay thức khuya xem phim', 0),
    ('điện thoại mình bị lag', 'Miu thích nghe tiếng mưa khi live buổi tối', 0),
    ('Miu biết nấu ăn không', 'Màu yêu thích của Miu là tím pastel', 0),
]
QUESTION = [
    # question asked before, new question, same question?
    ('Mọi người hôm nay ăn gì chưa?', 'Cả nhà đã ăn tối chưa nè?', 1),
    ('Bạn thích game kinh dị không?', 'Bạn có mê mấy game ma không?', 1),
    ('Mọi người đang làm gì đó?', 'Cả nhà đang bận gì thế?', 1),
    ('Hôm nay mọi người thế nào?', 'Ngày hôm nay của mọi người ổn không?', 1),
    ('Có ai đang học bài không?', 'Ai còn đang ôn bài đó?', 1),
    ('Bạn ở tỉnh nào vậy?', 'Bạn đang sống ở đâu thế?', 1),
    ('Mọi người thích trà sữa vị gì?', 'Cả nhà hay uống trà sữa loại nào?', 1),
    ('Bạn thức khuya vậy không mệt hả?', 'Thức muộn thế không thấy mệt sao?', 1),
    ('Có ai chơi 2048 bao giờ chưa?', 'Mọi người từng chơi 2048 chưa?', 1),
    ('Bạn thích mùa nào nhất?', 'Mùa yêu thích của bạn là mùa gì?', 1),
    ('Mọi người hôm nay ăn gì chưa?', 'Mọi người thích ăn món gì nhất?', 0),
    ('Bạn thích game kinh dị không?', 'Bạn chơi game kinh dị bao lâu rồi?', 0),
    ('Mọi người đang làm gì đó?', 'Mọi người làm nghề gì vậy?', 0),
    ('Có ai đang học bài không?', 'Bạn học lớp mấy rồi?', 0),
    ('Bạn ở tỉnh nào vậy?', 'Ở chỗ bạn trời có mưa không?', 0),
    ('Mọi người thích trà sữa vị gì?', 'Mọi người thích cà phê hay trà?', 0),
    ('Có ai chơi 2048 bao giờ chưa?', 'Kỷ lục 2048 của bạn bao nhiêu?', 0),
    ('Bạn thích mùa nào nhất?', 'Bạn thích phim nào nhất?', 0),
    ('Hôm nay mọi người thế nào?', 'Mai mọi người có đi làm không?', 0),
    ('Bạn thức khuya vậy không mệt hả?', 'Mấy giờ bạn đi ngủ?', 0),
]
SAME = [
    # memory item, memory item, the same fact?
    ('Miu sợ game kinh dị nhưng vẫn chơi', 'Miu chơi game kinh dị dù rất sợ', 1),
    ('Màu yêu thích của Miu là tím pastel', 'Miu thích nhất màu tím nhạt', 1),
    ('Miu mê trà sữa trân châu đường đen', 'Món khoái của Miu là trà sữa trân châu đường đen', 1),
    ('Miu hứa với phòng sẽ hát một bài cuối buổi', 'Miu đã hứa hát một bài khi kết thúc live', 1),
    ('Phòng gọi nước đi 2048 sai là "nước Miu"', 'Trong phòng, nước 2048 hỏng được gọi là "nước Miu"', 1),
    ('Miu có một con mèo ảo tên Bơ', 'Con mèo ảo của Miu tên là Bơ', 1),
    ('Miu tự nhận dốt toán nhưng thích văn', 'Miu học kém toán, giỏi văn', 1),
    ('Miu sợ game kinh dị nhưng vẫn chơi', 'Miu thích game giải đố hơn game bắn súng', 0),
    ('Màu yêu thích của Miu là tím pastel', 'Miu không thích màu cam', 0),
    ('Miu mê trà sữa trân châu đường đen', 'Miu không uống được cà phê', 0),
    ('Miu hứa với phòng sẽ hát một bài cuối buổi', 'Miu hứa mai sẽ chơi 2048 tiếp', 0),
    ('Miu có một con mèo ảo tên Bơ', 'Miu muốn nuôi thêm một con chó', 0),
    ('Buổi 16/11: chơi 2048, kỷ lục 4096 điểm', 'Buổi 15/11: chơi 2048, thua ở 512', 0),
    ('Miu tự nhận dốt toán nhưng thích văn', 'Miu thích đọc truyện tranh', 0),
]
PLAN = dict(recall=.55, question=.85, same=.88)


def cosine_scores(embed, pairs):
    texts = sorted({t for a, b, _ in pairs for t in (a, b)})
    vectors = np.asarray(embed(texts), dtype=np.float32)
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    index = {t: v for t, v in zip(texts, vectors)}
    return [(float(index[a] @ index[b]), label, a, b) for a, b, label in pairs]


def best_threshold(scores):
    """Midpoint of the widest gap above every "different" score, else the most accurate cut."""
    pos = sorted(s for s, label, *_ in scores if label)
    neg = sorted(s for s, label, *_ in scores if not label)
    if pos and neg and pos[0] > neg[-1]:
        return (pos[0] + neg[-1]) / 2, 1.0
    cuts = sorted({s for s, *_ in scores})
    best = max(cuts, key=lambda c: (sum((s >= c) == bool(label) for s, label, *_ in scores), -c))
    accuracy = sum((s >= best) == bool(label) for s, label, *_ in scores) / len(scores)
    return best, accuracy


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--model', default='bge-m3')
    parser.add_argument('-v', '--verbose', action='store_true')
    args = parser.parse_args()
    import ollama
    client = ollama.Client(host=os.getenv('OLLAMA_HOST', 'http://127.0.0.1:11434'), timeout=120)

    def embed(texts):
        return client.embed(model=args.model, input=texts, keep_alive='5m')['embeddings']

    for name, pairs in (('recall', RECALL), ('question', QUESTION), ('same', SAME)):
        scores = cosine_scores(embed, pairs)
        pos = [s for s, label, *_ in scores if label]
        neg = [s for s, label, *_ in scores if not label]
        cut, accuracy = best_threshold(scores)
        at_plan = sum((s >= PLAN[name]) == bool(label) for s, label, *_ in scores) / len(scores)
        print(f'{name:9} same: {min(pos):.3f}–{max(pos):.3f}  different: {min(neg):.3f}–{max(neg):.3f}  '
              f'best cut {cut:.3f} ({accuracy:.0%})  plan {PLAN[name]:.2f} ({at_plan:.0%})')
        if args.verbose:
            for s, label, a, b in sorted(scores, reverse=True):
                print(f'   {s:.3f} {"=" if label else "≠"} {a} | {b}')
    return 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())
