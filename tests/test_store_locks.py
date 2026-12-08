"""store.py — блокировки id: стабилизация inode, освобождение, зачистка."""
import errno
import os

import pytest

from multi_cli import store


def test_same_inode_handles_missing_path(tmp_path):
    fd = os.open(tmp_path / "f", os.O_CREAT | os.O_RDWR, 0o600)
    try:
        assert store._same_inode(fd, tmp_path / "f") is True
        assert store._same_inode(fd, tmp_path / "missing") is False
    finally:
        os.close(fd)


def test_acquire_returns_none_when_busy():
    fd = store.acquire_id_lock("busy")
    assert fd is not None
    try:
        assert store.acquire_id_lock("busy") is None
    finally:
        store.release_id_lock(fd)


def test_acquire_raises_when_inode_never_stabilizes(monkeypatch):
    monkeypatch.setattr(store, "_same_inode", lambda fd, path: False)
    with pytest.raises(OSError) as exc:
        store.acquire_id_lock("unstable")
    assert exc.value.errno == errno.EAGAIN
    assert "cannot stabilize id lock" in str(exc.value)


def test_acquire_reraises_unexpected_flock_error(monkeypatch):
    def boom(fd, op):
        raise OSError(errno.EPERM, "denied")

    monkeypatch.setattr(store.fcntl, "flock", boom)
    with pytest.raises(OSError):
        store.acquire_id_lock("perm")


def test_release_unlinks_and_tolerates_unknown_fd(tmp_path):
    fd = store.acquire_id_lock("release-me")
    path = store._lock_path("release-me")
    assert path.is_file()
    store.release_id_lock(fd)
    assert not path.exists()

    raw = os.open(tmp_path / "plain", os.O_CREAT | os.O_RDWR, 0o600)
    store.release_id_lock(raw)  # fd не в _HELD_LOCKS: только close


def test_release_skips_unlink_when_inode_changed(monkeypatch):
    fd = store.acquire_id_lock("changed")
    monkeypatch.setattr(store, "_same_inode", lambda fd, path: False)
    store.release_id_lock(fd)
    assert store._lock_path("changed").is_file()
    store._lock_path("changed").unlink()


def test_release_swallows_unlink_error(monkeypatch):
    fd = store.acquire_id_lock("unlink-fails")

    def boom(path):
        raise OSError("busy")

    monkeypatch.setattr(store.os, "unlink", boom)
    store.release_id_lock(fd)


def test_sweep_locks_removes_free_and_keeps_busy(tmp_path):
    import fcntl

    root = tmp_path / "root"
    locks = root / ".locks"
    locks.mkdir(parents=True)
    (locks / "note.txt").write_text("x")
    (locks / "link.lock").symlink_to(locks / "note.txt")
    free = locks / "free.lock"
    free.write_text("")
    busy = locks / "busy.lock"
    busy.write_text("")
    busy_fd = os.open(busy, os.O_RDWR)
    fcntl.flock(busy_fd, fcntl.LOCK_EX)
    try:
        store._sweep_locks(root)
    finally:
        os.close(busy_fd)
    assert not free.exists()
    assert busy.exists()
    assert (locks / "link.lock").is_symlink()
    assert (locks / "note.txt").exists()


def test_sweep_locks_skips_unlink_when_inode_changed(tmp_path, monkeypatch):
    root = tmp_path / "root"
    locks = root / ".locks"
    locks.mkdir(parents=True)
    (locks / "keep.lock").write_text("")
    monkeypatch.setattr(store, "_same_inode", lambda fd, path: False)
    store._sweep_locks(root)
    assert (locks / "keep.lock").exists()


def test_sweep_locks_missing_dir_and_open_errors(tmp_path, monkeypatch):
    store._sweep_locks(tmp_path / "no-root")  # iterdir → OSError → return

    root = tmp_path / "root"
    locks = root / ".locks"
    locks.mkdir(parents=True)
    (locks / "a.lock").write_text("")
    (locks / "b.lock").write_text("")

    real_open = os.open

    def flaky_open(path, *args, **kwargs):
        if str(path).endswith("a.lock"):
            raise OSError("cannot open")
        return real_open(path, *args, **kwargs)

    def flaky_unlink(path, *args, **kwargs):
        raise OSError("cannot unlink")

    monkeypatch.setattr(store.os, "open", flaky_open)
    monkeypatch.setattr(store.os, "unlink", flaky_unlink)
    store._sweep_locks(root)
    assert (locks / "a.lock").exists() and (locks / "b.lock").exists()
