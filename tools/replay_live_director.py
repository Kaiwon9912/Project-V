"""Replay the real LIVE scheduler headlessly, without Ollama, TikTok or audio."""
import argparse
from itertools import groupby
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from gift_interactions import gift_text
from live_store import LiveEvent, LiveStore
from tiktok_live import LiveComments


DEFAULT_FIXTURE = Path(__file__).resolve().parents[1] / 'tests' / 'fixtures' / 'live_replay.jsonl'


class Replay:
    def __init__(self, folder, event_epoch, room):
        self.now_ms = 0
        self.event_epoch = event_epoch
        self.source_ids = {}
        self.actors = {}
        self.gifts = {}
        self.live = LiveComments(folder / 'live.json', clock=lambda: self.now_ms / 1000, upgraded=True)
        self.live.store = LiveStore(folder / 'replay.sqlite3', secret='',
                                   clock=lambda: (self.event_epoch + self.now_ms) / 1000)
        self.live._state(self.live.generation, 'connected', 'Mô phỏng cục bộ', room)

    def trace(self, record, **data):
        print(json.dumps(dict(at_ms=self.now_ms, record=record, **data), ensure_ascii=False))

    def platform_id(self, actor):
        return str(self.actors.setdefault(actor, len(self.actors) + 1)) if actor else ''

    def ingest(self, event):
        live = self.live
        user = self.platform_id(event.actor_id)
        name = event.display_name or 'Người xem'
        if event.type == 'comment':
            row_id = live.receive(user, name, event.text or '', event.event_id, live.generation,
                                  platform_id=user, backfill=event.is_backfill)
        elif event.type == 'gift':
            payload = event.payload
            gift_key = str(payload.get('gift_id') or 'unknown')
            gift_id = self.gifts.setdefault(gift_key, len(self.gifts) + 1)
            group = payload.get('streak_key') or ''
            progressing = bool(payload.get('streaking'))
            gift_event = SimpleNamespace(
                user=SimpleNamespace(id=user, nickname=name),
                common=SimpleNamespace(msg_id=event.event_id, create_time=1 if event.is_backfill else 0),
                gift=SimpleNamespace(id=gift_id, name='Hoa hồng' if gift_key == 'rose' else gift_key,
                                     diamond_count=0, type=int(bool(group) or progressing)),
                repeat_count=payload.get('repeat_count', 1), streaking=progressing, group_id=group,
            )
            row_id = live.receive_gift_event(gift_event, live.generation, 'replay')
        elif event.type == 'join':
            row_id = live.receive_join(name, event.event_id, live.generation, user, event.is_backfill)
        else:
            self.trace('unhandled_fixture_event', event_id=event.event_id, kind=event.type)
            return
        if row_id:
            self.source_ids[row_id] = event.event_id
        self.trace('event', event_id=event.event_id, kind=event.type, visible=bool(row_id))

    def drain(self):
        while (row := self.live.take()) is not None:
            kind = row['kind']
            detail = {}
            if kind == 'comment':
                context = self.live.plan_context(row)
                event_ids = [self.source_ids[event['id']] for event in context['events']]
                detail.update(event_ids=event_ids, topic=context.get('topic', ''),
                              resume_topic=context.get('resume_topic', False))
                text = f"Lời đáp mô phỏng cho {len(event_ids)} bình luận."
            elif kind == 'gift':
                text = gift_text(row)
                detail.update(event_id=self.source_ids[row['id']], quantity=row['gift']['count'])
            elif kind == 'join':
                text = self.live.join_text(row)
            else:
                text = row['comment']
            self.trace('speech', kind=kind, reason=row.get('reason'), simulated=True, text=text, **detail)
            self.live.finish(row, 'replied', text)

    def advance(self, until_ms):
        while self.now_ms < until_ms:
            self.now_ms = min(until_ms, self.now_ms + 250)
            self.live.game_tick()
            self.drain()

    def run(self, events, game=False):
        for timestamp, simultaneous in groupby(events, key=lambda event: event.received_at_ms):
            self.advance(timestamp - self.event_epoch)
            for event in simultaneous:
                self.ingest(event)
            self.drain()
        self.advance(self.now_ms + 36_000)
        if game:
            self.live.game.start(seed=2048)
            self.live.operator('game_vote', {})
            game_state = self.live.game.snapshot()
            direction = game_state['legal_actions'][0]
            voter = self.platform_id('replay-2048-voter')
            self.live.receive(voter, 'Người chơi thử', direction, 'replay-2048-vote', platform_id=voter)
            self.drain()
            self.advance(self.now_ms + 12_000)
            self.trace('game', state=self.live.game.snapshot())
        self.trace('summary', ledger=self.live.store.snapshot(), topic=self.live.director.topic,
                   completed_comment_turns=len(self.live.director.turns),
                   skipped_comments=self.live.skipped)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture', type=Path, default=DEFAULT_FIXTURE, help='JSONL with one LIVE session')
    parser.add_argument('--game', action='store_true', help='Also replay a seeded 2048 vote')
    args = parser.parse_args()
    try:
        with args.fixture.open(encoding='utf-8') as stream:
            events = [LiveEvent(**json.loads(line)) for line in stream if line.strip()]
        events.sort(key=lambda event: event.received_at_ms)
        if not events or len({event.session_id for event in events}) != 1:
            raise ValueError('Fixture cần chứa đúng một phiên LIVE.')
        if events[-1].received_at_ms - events[0].received_at_ms > 3_600_000:
            raise ValueError('Fixture dài quá một giờ.')
    except (OSError, ValueError, TypeError) as error:
        parser.error(str(error))
    sys.stdout.reconfigure(encoding='utf-8')
    with TemporaryDirectory(dir=Path.cwd()) as folder:
        first = events[0]
        replay = Replay(Path(folder), first.received_at_ms, first.room_id or first.session_id)
        try:
            replay.run(events, game=args.game)
        finally:
            replay.live.close()


if __name__ == '__main__':
    main()
