"""Operator-editable content for LIVE: fillers, topics, quiz, stories, openings, persona, deflections.

Defaults ship in code. On first run they are written to ``data/live-content/*.json`` so the
operator can edit them without touching code. A missing or invalid file falls back to the
default for that file only.
"""
import json
from pathlib import Path
import random
import threading

DEFAULTS = {
    # Interjections the repeat guard counts (live_memory.RepeatGuard). One or two letters count
    # only at the start of a line.
    'interjections': [
        'ôi', 'ôi trời', 'ôi chao', 'trời ơi', 'trời đất ơi', 'trời đất', 'ui', 'ui da', 'úi',
        'úi chà', 'oa', 'woa', 'wow', 'oà', 'chà', 'chà chà', 'ái chà', 'ồ', 'à', 'á', 'ơ', 'ê', 'ừ',
        'ừm', 'hừm', 'hmm', 'hửm', 'hihi', 'hehe', 'haha', 'hì hì', 'ehehe', 'uầy', 'ối', 'eo ơi',
        'thật hả', 'thiệt luôn', 'dữ vậy', 'quá trời', 'đỉnh thật', 'xịn ghê', 'ghê chưa', 'hay ghê',
        'vui ghê', 'dễ thương ghê', 'thú vị ghê',
    ],
    # Short in-character lines spoken when the LLM is late (no LLM call, pre-synthesized).
    'fillers': [
        'Hừm, để Miu nghĩ một chút nha.',
        'Ơ, câu này hay nè, cho Miu vài giây.',
        'Khoan khoan, Miu đang sắp xếp lại ý.',
        'Ehehe, Miu hơi chậm một nhịp, đợi xíu nhé.',
        'Hmm, để Miu nhớ lại đã.',
        'Mọi người đợi Miu một xíu thôi nha.',
        'À, cái này Miu phải nghĩ cho kỹ.',
        'Ừm, Miu đang tìm từ cho đúng nè.',
        'Một giây thôi, đầu Miu đang chạy hết công suất.',
        'Ơ kìa, ý tưởng vừa lướt qua, để Miu bắt lại.',
        'Hì, Miu đang lục lại trí nhớ đây.',
        'Câu hỏi khó ghê, Miu nghĩ thêm chút nha.',
        'Đợi Miu uống ngụm nước đã nè.',
        'Hửm, để Miu xem nào.',
        'Miu đang sắp chữ trong đầu, xíu xíu thôi.',
        'Ồ, cái này thú vị, Miu nghĩ chút nhé.',
        'Hmm hmm, Miu đang cân nhắc nè.',
        'Để Miu gom ý lại rồi nói cho tròn nha.',
        'À ừm, Miu đang nghĩ cách kể cho vui.',
        'Mọi người cứ chat tiếp nha, Miu đang nghe hết đó.',
    ],
    # Small topics with an easy open question for the room.
    'topics': [
        {'topic': 'đồ ăn đêm', 'question': 'Giờ này mọi người thèm món gì nhất?'},
        {'topic': 'trà sữa', 'question': 'Trà sữa thì team trân châu đen hay thạch?'},
        {'topic': 'mèo và chó', 'question': 'Mọi người là team mèo hay team chó?'},
        {'topic': 'giấc ngủ', 'question': 'Mọi người hay ngủ lúc mấy giờ?'},
        {'topic': 'thời tiết', 'question': 'Chỗ mọi người hôm nay nắng hay mưa?'},
        {'topic': 'phim hoạt hình', 'question': 'Bộ hoạt hình đầu tiên mọi người nhớ là bộ nào?'},
        {'topic': 'game giải đố', 'question': 'Có ai thích game giải đố giống Miu không?'},
        {'topic': 'nhạc không lời', 'question': 'Mọi người nghe nhạc gì khi làm việc?'},
        {'topic': 'du lịch', 'question': 'Nếu được đi đâu ngay ngày mai, mọi người chọn đâu?'},
        {'topic': 'món ăn tuổi thơ', 'question': 'Món ăn vặt hồi nhỏ mọi người nhớ nhất là gì?'},
        {'topic': 'buổi sáng', 'question': 'Mọi người là người dậy sớm hay cú đêm?'},
        {'topic': 'sở thích mới', 'question': 'Gần đây mọi người có tập thói quen gì mới không?'},
        {'topic': 'nấu ăn', 'question': 'Món tủ mọi người tự nấu được là món gì?'},
        {'topic': 'đọc sách', 'question': 'Cuốn sách gần nhất mọi người đọc là gì?'},
        {'topic': 'vẽ tranh', 'question': 'Ai ở đây biết vẽ không, vẽ gì vậy?'},
        {'topic': 'mùa yêu thích', 'question': 'Mọi người thích mùa nào nhất trong năm?'},
        {'topic': 'cà phê', 'question': 'Cà phê sữa đá hay bạc xỉu?'},
        {'topic': 'thú cưng', 'question': 'Mọi người có nuôi thú cưng không, tên gì vậy?'},
        {'topic': 'siêu năng lực', 'question': 'Được chọn một siêu năng lực, mọi người chọn gì?'},
        {'topic': 'cuối tuần', 'question': 'Cuối tuần lý tưởng của mọi người là thế nào?'},
        {'topic': 'âm nhạc', 'question': 'Bài hát nào mọi người nghe đi nghe lại gần đây?'},
        {'topic': 'trò chơi tuổi thơ', 'question': 'Hồi nhỏ mọi người hay chơi trò gì?'},
        {'topic': 'học ngoại ngữ', 'question': 'Có ai đang học ngoại ngữ không, tiếng gì vậy?'},
        {'topic': 'màu sắc', 'question': 'Màu yêu thích của mọi người là màu gì?'},
        {'topic': 'mưa', 'question': 'Mọi người thích nghe tiếng mưa không?'},
        {'topic': 'bánh ngọt', 'question': 'Bánh ngọt hay bánh mặn, mọi người chọn bên nào?'},
        {'topic': 'thói quen kỳ lạ', 'question': 'Mọi người có thói quen nhỏ nào hơi kỳ không?'},
        {'topic': 'quê hương', 'question': 'Mọi người đang xem live từ tỉnh nào vậy?'},
        {'topic': 'ước mơ nhỏ', 'question': 'Một ước mơ nhỏ mọi người muốn làm trong năm nay?'},
        {'topic': 'trò chơi điện tử', 'question': 'Game mọi người chơi lâu nhất là game gì?'},
    ],
    # Riddles. Answers are matched loosely against chat (accents and case ignored).
    'quiz': [
        {'q': 'Con gì đầu dê mình ốc?', 'a': ['con dốc', 'dốc']},
        {'q': 'Cái gì càng rửa càng bẩn?', 'a': ['nước', 'nước rửa']},
        {'q': 'Cái gì có cổ mà không có đầu?', 'a': ['cái áo', 'áo', 'chai', 'cái chai']},
        {'q': 'Con gì càng to càng nhỏ?', 'a': ['con cua', 'cua']},
        {'q': 'Cái gì đen khi bạn mua, đỏ khi dùng và xám khi vứt đi?', 'a': ['than', 'cục than', 'than củi']},
        {'q': 'Cái gì có răng mà không cắn?', 'a': ['cái lược', 'lược', 'cưa', 'cái cưa']},
        {'q': 'Cái gì có chân mà không biết đi?', 'a': ['cái bàn', 'bàn', 'ghế', 'cái ghế']},
        {'q': 'Cái gì của bạn nhưng người khác dùng nhiều hơn bạn?', 'a': ['tên', 'cái tên']},
        {'q': 'Cái gì càng lấy đi càng to ra?', 'a': ['cái lỗ', 'lỗ', 'cái hố', 'hố']},
        {'q': 'Con gì không có chân, không có cánh mà vẫn đi khắp nơi?', 'a': ['con đường', 'đường']},
        {'q': 'Cái gì luôn ở phía trước bạn nhưng không bao giờ nhìn thấy?', 'a': ['tương lai']},
        {'q': 'Cái gì có mắt mà không nhìn thấy?', 'a': ['cây kim', 'kim', 'cái kim']},
        {'q': 'Cái gì ướt khi đang lau khô?', 'a': ['khăn', 'cái khăn', 'khăn tắm']},
        {'q': 'Cái gì có một mặt, hai tay mà không có chân?', 'a': ['đồng hồ', 'cái đồng hồ']},
        {'q': 'Cái gì bay lên mà không bao giờ rơi xuống?', 'a': ['tuổi', 'tuổi tác']},
    ],
    # Two-option polls: viewers type 1 or 2.
    'polls': [
        {'q': 'Đi biển hay đi núi?', 'options': ['biển', 'núi']},
        {'q': 'Trà sữa hay cà phê?', 'options': ['trà sữa', 'cà phê']},
        {'q': 'Mèo hay chó?', 'options': ['mèo', 'chó']},
        {'q': 'Thức khuya hay dậy sớm?', 'options': ['thức khuya', 'dậy sớm']},
        {'q': 'Phim kinh dị hay phim hài?', 'options': ['kinh dị', 'hài']},
        {'q': 'Mùa hè hay mùa đông?', 'options': ['mùa hè', 'mùa đông']},
        {'q': 'Ăn cay hay không ăn cay?', 'options': ['ăn cay', 'không cay']},
        {'q': 'Đọc truyện tranh hay xem hoạt hình?', 'options': ['truyện tranh', 'hoạt hình']},
        {'q': 'Ở nhà cuối tuần hay ra ngoài chơi?', 'options': ['ở nhà', 'ra ngoài']},
        {'q': 'Game giải đố hay game hành động?', 'options': ['giải đố', 'hành động']},
        {'q': 'Bánh mì hay phở cho bữa sáng?', 'options': ['bánh mì', 'phở']},
        {'q': 'Nghe nhạc bằng loa hay tai nghe?', 'options': ['loa', 'tai nghe']},
    ],
    # Multi-episode stories. Each episode is a seed the LLM retells in character (2–3 sentences).
    'stories': [
        {'title': 'Con mèo trên mái nhà', 'episodes': [
            'Một con mèo mướp ngày nào cũng ngồi trên mái nhà đối diện cửa sổ phòng Miu, đúng 9 giờ tối.',
            'Một hôm Miu để ý nó ngậm theo một chiếc lá khô, đặt cạnh ống khói rồi bỏ đi.',
            'Ngày nào cũng thêm một chiếc lá, đến ngày thứ bảy thì thành một hàng thẳng tắp.',
            'Miu thử để một chiếc lá lên bậu cửa sổ, sáng hôm sau chiếc lá biến mất.',
            'Tối đó con mèo ngồi lâu hơn thường lệ, và hàng lá trên mái có thêm một chiếc màu xanh.',
        ]},
        {'title': 'Tiệm bánh lúc nửa đêm', 'episodes': [
            'Gần nhà Miu có một tiệm bánh chỉ mở cửa từ nửa đêm đến 2 giờ sáng.',
            'Chủ tiệm là một ông cụ không bao giờ nói giá, khách tự để tiền vào hộp gỗ.',
            'Mỗi chiếc bánh có một mẩu giấy nhỏ bên trong, ghi một câu dặn dò rất cụ thể.',
            'Mẩu giấy của Miu ghi: mai nhớ mang ô. Hôm sau trời mưa thật.',
            'Lần gần nhất Miu ghé, tiệm đóng cửa, chỉ còn chiếc hộp gỗ và một mẩu giấy ghi tên Miu.',
        ]},
        {'title': 'Chiếc máy ảnh cũ', 'episodes': [
            'Miu mua được một chiếc máy ảnh phim cũ ở chợ đồ cũ, bên trong còn sẵn một cuộn phim.',
            'Miu chụp nốt cuộn phim rồi mang đi rửa, nhưng có năm tấm không phải do Miu chụp.',
            'Năm tấm ảnh chụp cùng một con phố, mỗi tấm cách nhau đúng một năm.',
            'Miu tìm ra con phố đó, và cửa hàng trong ảnh vẫn còn mở.',
            'Người bán hàng nhìn chiếc máy ảnh, cười rồi bảo: cuối cùng nó cũng về rồi.',
        ]},
    ],
    # Opening lines, one per LIVE. ``{name}`` is the character name. Rotated across sessions
    # (``_rotation.json``) so a line comes back only after all the others were used.
    'openings': [
        'Chào mọi người, {name} đây! Hôm nay mình trò chuyện và chơi vài trò nhỏ nha, ai có câu hỏi thì chat cho {name} nhé.',
        'Xin chào cả nhà, {name} lên sóng rồi đây! Mình là AI VTuber, tối nay tám chuyện với nhau nha, ai hỏi gì cứ chat.',
        'Ê mọi người ơi, {name} vào live rồi nè! Hôm nay có chuyện để kể, có trò để chơi, bạn nào muốn hỏi gì thì gõ liền nha.',
    ],
    # Fixed facts about the character, retold in her voice. Edit to match the persona.
    'persona': [
        'Miu từng nướng bánh quy và quên hẹn giờ, cả nhà thơm mùi bánh cháy suốt buổi tối.',
        'Miu thích nghe tiếng mưa khi đọc sách, nhưng hay ngủ quên sau ba trang.',
        'Miu có một cây xương rồng tên Gai, đã sống sót qua hai lần Miu quên tưới.',
        'Miu hay đặt báo thức năm cái cách nhau năm phút, rồi tắt cả năm.',
        'Miu từng thử học vẽ chân dung, kết quả là bức nào cũng giống một chú cá.',
        'Món Miu nấu ngon nhất là mì gói, nhưng có bí quyết thêm trứng lòng đào.',
        'Miu sợ côn trùng biết bay, nhưng không sợ phim kinh dị.',
        'Miu từng chơi một game giải đố liền sáu tiếng chỉ vì không chịu xem hướng dẫn.',
        'Miu có thói quen đặt tên cho đồ vật, cái gối ôm tên là Bông.',
        'Miu thích đi dạo buổi tối và đếm xem có bao nhiêu nhà còn sáng đèn.',
        'Miu đang tập dậy sớm, đến giờ thành công được đúng hai ngày.',
        'Miu từng hát karaoke lạc tông cả bài mà vẫn được chín mươi điểm.',
    ],
    # Fixed deflections. Sensitive topics never go to the LLM.
    'deflect': {
        'politics': [
            'Chuyện chính trị Miu xin phép không bàn trên live nha, mình chuyển sang chuyện vui hơn nhé.',
            'Cái này Miu không rành và cũng không muốn nói bừa, mình nói chuyện khác nha.',
        ],
        'religion': [
            'Chuyện tín ngưỡng là chuyện riêng của mỗi người, Miu xin không bàn nha.',
        ],
        'medical': [
            'Chuyện sức khỏe thì mọi người hỏi bác sĩ mới chắc chắn nha, Miu không dám nói bừa.',
        ],
        'legal': [
            'Chuyện pháp lý thì mọi người nên hỏi người có chuyên môn nha, Miu không tư vấn được.',
        ],
        'gambling': [
            'Miu không nói về cá cược đâu nha, mình chơi trò khác vui hơn nhé.',
        ],
        'self_harm': [
            'Miu thấy lo cho bạn đó. Bạn hãy nói chuyện ngay với người thân, hoặc gọi đường dây hỗ trợ ở nơi bạn sống nhé. Bạn không phải chịu một mình đâu.',
        ],
        'gift_request': [
            'Mọi người cứ xem và trò chuyện với Miu là vui rồi, không cần tặng gì đâu nha.',
        ],
        'off_platform': [
            'Miu chỉ trò chuyện ở đây thôi nha, không chia sẻ liên lạc bên ngoài.',
        ],
    },
}

FILES = tuple(DEFAULTS)
ROTATION_FILE = '_rotation.json'
# Content told at most once until every other item was told, across sessions: item -> key.
ROTATION_KEYS = {'openings': lambda item: item}
USED_STORIES_FILE = 'stories-used.json'  # stories already told on LIVE, removed from stories.json


def _valid(name, value):
    expected = DEFAULTS[name]
    if type(value) is not type(expected) or (not value and name != 'stories'):
        return False  # stories may run out: each one is removed from the file once told
    if name in ('fillers', 'persona', 'interjections', 'openings'):
        return all(isinstance(item, str) and item.strip() for item in value)
    if name == 'topics':
        return all(isinstance(item, dict) and isinstance(item.get('topic'), str)
                   and isinstance(item.get('question'), str) for item in value)
    if name == 'polls':
        return all(isinstance(item, dict) and isinstance(item.get('q'), str)
                   and isinstance(item.get('options'), list) and len(item['options']) == 2 for item in value)
    if name == 'quiz':
        return all(isinstance(item, dict) and isinstance(item.get('q'), str)
                   and isinstance(item.get('a'), list) and item['a'] for item in value)
    if name == 'stories':
        return all(isinstance(item, dict) and isinstance(item.get('title'), str)
                   and isinstance(item.get('episodes'), list) and item['episodes'] for item in value)
    if name == 'deflect':
        return all(isinstance(v, list) and v and all(isinstance(s, str) for s in v) for v in value.values())
    return False


class ContentBank:
    """Read-mostly content shared by the director and its deep copies."""

    def __init__(self, root=None, seed=None):
        self.root = Path(root) if root else None
        self.random = random.Random(seed)
        self.lock = threading.Lock()
        self.data = {name: json.loads(json.dumps(value)) for name, value in DEFAULTS.items()}
        self.errors = []
        self.rotation = {}  # name -> keys already used, oldest first (on disk with a root)
        if self.root is not None:
            self.load()
            self._load_rotation()

    def __deepcopy__(self, memo):
        return self  # Shared: previews must not duplicate content.

    def load(self):
        self.errors = []
        try:
            self.root.mkdir(parents=True, exist_ok=True)
        except OSError:
            return
        for name in FILES:
            path = self.root / f'{name}.json'
            if not path.exists():
                try:
                    path.write_text(json.dumps(DEFAULTS[name], ensure_ascii=False, indent=2), encoding='utf-8')
                except OSError:
                    pass
                continue
            try:
                value = json.loads(path.read_text(encoding='utf-8'))
                if not _valid(name, value):
                    raise ValueError
                with self.lock:
                    self.data[name] = value
            except (OSError, ValueError):
                self.errors.append(name)

    def get(self, name):
        with self.lock:
            return self.data[name]

    def pick(self, name, avoid=()):
        items = self.get(name)
        indexes = [i for i in range(len(items)) if i not in avoid] or list(range(len(items)))
        index = self.random.choice(indexes)
        return index, items[index]

    # -- rotation across sessions -----------------------------------------------------------
    def _load_rotation(self):
        try:
            value = json.loads((self.root / ROTATION_FILE).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return
        if isinstance(value, dict):
            self.rotation = {name: [k for k in keys if isinstance(k, str)]
                             for name, keys in value.items() if name in ROTATION_KEYS and isinstance(keys, list)}

    def _save_rotation(self):
        if self.root is None:
            return
        path = self.root / ROTATION_FILE
        try:
            temporary = path.with_suffix('.tmp')
            temporary.write_text(json.dumps(self.rotation, ensure_ascii=False, indent=1), encoding='utf-8')
            temporary.replace(path)
        except OSError:
            pass  # rotation is best effort: never fail a LIVE line because of it

    def rotation_pick(self, name):
        """Index of an item not told yet (in this or an earlier session); random among those."""
        key = ROTATION_KEYS[name]
        with self.lock:
            items = self.data[name]
            used = set(self.rotation.get(name, []))
            last = self.rotation.get(name, [None])[-1] if self.rotation.get(name) else None
            fresh = [i for i, item in enumerate(items) if key(item) not in used]
            if not fresh:
                fresh = [i for i, item in enumerate(items) if key(item) != last] or list(range(len(items)))
            return self.random.choice(fresh)

    def mark_used(self, name, item):
        """Record an item as told. Once every item was told the round starts over, without
        the item just told (so it never comes twice in a row)."""
        key = ROTATION_KEYS[name]
        value = key(item)
        with self.lock:
            current = {key(entry) for entry in self.data[name]}
            used = [k for k in self.rotation.get(name, []) if k != value and k in current] + [value]
            if current <= set(used):
                used = [value]
            self.rotation[name] = used
            self._save_rotation()

    def retire_story(self, title):
        """A story was begun on LIVE: remove it from ``stories.json`` and keep it in
        ``stories-used.json`` (with the time) so it is never told again. False when not found."""
        from datetime import datetime
        with self.lock:
            stories = self.data['stories']
            index = next((i for i, item in enumerate(stories) if item.get('title') == title), None)
            if index is None:
                return False
            story = stories[index]
            self.data['stories'] = stories[:index] + stories[index + 1:]
            if self.root is None:
                return True
            try:
                used_path = self.root / USED_STORIES_FILE
                try:
                    used = json.loads(used_path.read_text(encoding='utf-8'))
                    used = used if isinstance(used, list) else []
                except (OSError, ValueError):
                    used = []
                used.append(dict(story, used_at=datetime.now().isoformat(timespec='seconds')))
                self._write(used_path, used)
                self._write(self.root / 'stories.json', self.data['stories'])
            except OSError:
                pass  # the story is gone for this run; the file catches up on the next one
            return True

    @staticmethod
    def _write(path, value):
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
        temporary.replace(path)

    def filler(self, avoid=()):
        return self.pick('fillers', avoid)

    def deflection(self, kind):
        lines = self.get('deflect').get(kind) or DEFAULTS['deflect'].get(kind) or DEFAULTS['deflect']['politics']
        return self.random.choice(lines)
