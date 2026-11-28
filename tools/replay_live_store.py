"""Replay normalized JSONL into an isolated LIVE ledger without API calls."""
import argparse
from contextlib import closing
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from live_store import LiveEvent, LiveStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture', type=Path, default=Path('tests/fixtures/live_replay.jsonl'))
    args = parser.parse_args()
    with TemporaryDirectory() as folder, closing(LiveStore(Path(folder) / 'replay.sqlite3', secret='')) as store:
        sessions = {}
        with args.fixture.open(encoding='utf-8') as stream:
            for line in stream:
                if not line.strip():
                    continue
                event = LiveEvent(**json.loads(line))
                if event.session_id not in sessions:
                    sessions[event.session_id] = store.start_session(event.room_id or event.session_id)
                result = store.record_result(replace(event, session_id=sessions[event.session_id],
                                                     room_id=event.room_id or event.session_id, actor_id=None))
                print(json.dumps({'event_id': event.event_id, 'type': event.type, 'reason': result.reason}))
        print(json.dumps(store.snapshot()))


if __name__ == '__main__':
    main()
