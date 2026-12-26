"""删除录制任务记录不得影响「录制管理」中的视频文件。

Issue #2: 删除录制任务时原实现无条件删除 task.file_path 对应的 mp4，导致
录制管理/视频管理里的 VideoFile 虽然还在数据库中，但文件已被删，打开裁剪
或播放时/`/vod/` 404。

修复后：
- 有 VideoFile 关联（task_id 或同名录制文件）时，只删任务记录并把 task_id 置空，
  视频记录和 mp4 文件保留；
- 只有没有任何 VideoFile 引用的残留文件（例如失败录制的半成品）才随任务清理。
"""
import asyncio
import os
import types

from app.api import tasks as tasks_api


class _FakeScalars:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class _FakeResult:
    def __init__(self, row=None, rows=None):
        self._row = row
        self._rows = rows

    def scalar_one_or_none(self):
        return self._row

    def scalars(self):
        return _FakeScalars(self._rows or [])


class _FakeDB:
    """Returns pre-canned results in query order: task lookup, task_id videos, legacy videos."""

    def __init__(self, task=None, task_videos=None, legacy_videos=None):
        self._results = [
            _FakeResult(row=task),
            _FakeResult(rows=task_videos or []),
            _FakeResult(rows=legacy_videos or []),
        ]
        self._idx = 0
        self.deleted = []

    async def execute(self, stmt):
        if self._idx < len(self._results):
            result = self._results[self._idx]
            self._idx += 1
            return result
        return _FakeResult(rows=[])

    async def delete(self, obj):
        self.deleted.append(obj)

    async def commit(self):
        pass


def _run_delete(task, task_videos=None, legacy_videos=None):
    db = _FakeDB(task=task, task_videos=task_videos, legacy_videos=legacy_videos)
    asyncio.run(tasks_api.delete_task(task.id, db=db, current_user=types.SimpleNamespace(id=1)))
    return db


def test_delete_task_keeps_linked_video_and_file(tmp_path):
    mp4 = tmp_path / "record_20261226_144951.mp4"
    mp4.write_bytes(b"fake-mp4")
    task = types.SimpleNamespace(id=7, status="completed", file_path=str(mp4))
    video = types.SimpleNamespace(id=21, task_id=7, file_path=str(mp4))

    db = _run_delete(task, task_videos=[video])

    assert mp4.exists(), "linked video's mp4 must survive task deletion"
    assert video.task_id is None, "video row stays but is unlinked from the deleted task"
    assert db.deleted == [task]


def test_delete_task_removes_orphan_recording_file(tmp_path):
    mp4 = tmp_path / "record_20261226_failed.mp4"
    mp4.write_bytes(b"partial")
    task = types.SimpleNamespace(id=8, status="failed", file_path=str(mp4))

    db = _run_delete(task)

    assert not mp4.exists(), "orphan recording artifact with no VideoFile can be cleaned up"
    assert db.deleted == [task]


def test_delete_task_keeps_legacy_unlinked_video_matched_by_filename(tmp_path):
    mp4 = tmp_path / "record_20261226_100000.mp4"
    mp4.write_bytes(b"mp4")
    task = types.SimpleNamespace(id=9, status="completed", file_path=str(mp4))
    # Older delete already unlinked task_id; the file is still owned by this video row.
    video = types.SimpleNamespace(id=30, task_id=None, file_path=os.path.join("data", "videos", mp4.name))

    db = _run_delete(task, legacy_videos=[video])

    assert mp4.exists(), "video matched by recording filename must keep the file"
    assert db.deleted == [task]
