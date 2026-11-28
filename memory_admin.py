"""M11: the private chat's memory for the Memory tab (view, delete one item, reset).

The private chat (not LIVE) keeps ``data/conversation.sqlite3``: the conversation history and the
explicit memories ("nhớ rằng …", the "AI nhớ gì về bạn" list). LIVE memory is handled by
``tiktok_live.LiveComments``.
"""
from pathlib import Path
import sqlite3

from conversation import Memory


def _readable(function):
    """Database errors reach the panel as a message, like the other memory actions."""
    def run(*args, **kwargs):
        try:
            return function(*args, **kwargs)
        except sqlite3.Error:
            raise ValueError('Chưa đọc hoặc sửa được bộ nhớ chat riêng do lỗi cơ sở dữ liệu.') from None
    run.__name__, run.__doc__ = function.__name__, function.__doc__
    return run


def _open(path):
    return Memory(Path(path)) if Path(path).is_file() else None


@_readable
def chat_memory(path):
    """Explicit memories (newest first) and the number of history messages."""
    memory = _open(path)
    if memory is None:
        return dict(memories=[], history=0)
    try:
        return dict(memories=[dict(id=rowid, text=text) for rowid, text in memory.list_memories()],
                    history=memory.history_count())
    finally:
        memory.db.close()


@_readable
def delete_chat_memory(path, rowid):
    if not isinstance(rowid, int) or isinstance(rowid, bool):
        raise ValueError('Chọn một điều AI đang nhớ.')
    memory = _open(path)
    if memory is None:
        raise ValueError('Không tìm thấy điều này trong bộ nhớ.')
    try:
        if not memory.db.execute('SELECT 1 FROM memories WHERE rowid = ?', (rowid,)).fetchone():
            raise ValueError('Không tìm thấy điều này trong bộ nhớ.')
        memory.delete_memory(rowid)
        return 1
    finally:
        memory.db.close()


@_readable
def reset_chat(path):
    """Delete the whole private history and every explicit memory; the file is compacted so the
    deleted text does not stay readable in free pages. Settings are kept."""
    memory = _open(path)
    if memory is None:
        return dict(history=0, memories=0)
    try:
        memories = len(memory.list_memories())
        history = memory.delete_history()
        memory.forget()
        with memory.db:
            memory.db.execute('DELETE FROM response_metrics')
        try:
            for table in ('history_fts', 'memories_fts'):
                memory.db.execute(f"INSERT INTO {table}({table}) VALUES('optimize')")
            memory.db.commit()
            memory.db.execute('VACUUM')
            memory.db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
        except sqlite3.Error:
            pass  # rows are already deleted; compaction waits for the next reset
        return dict(history=history, memories=memories)
    finally:
        memory.db.close()
