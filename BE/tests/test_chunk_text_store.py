import importlib
import json
import threading
import app.domains.vectorstore.store as store

def _setup(tmp_path):
    store.INDEX_DIR = tmp_path
    store.META_PATH = str(tmp_path / "index.json")
    store.INDEX_PATH = str(tmp_path / "index.faiss")
    # Force reload of chunk_text_store so it picks up the patched INDEX_DIR
    import app.domains.vectorstore.chunk_text_store as cts
    importlib.reload(cts)
    cts.reset_cache()
    return cts

def test_put_get_iter(tmp_path):
    cts = _setup(tmp_path)
    cts.put_many([(0, "alpha"), (1, "beta")])
    assert cts.get_text(0) == "alpha"
    assert cts.get_texts([0, 1]) == {0: "alpha", 1: "beta"}
    assert sorted(cts.iter_all()) == [(0, "alpha"), (1, "beta")]

def test_get_text_falls_back_to_inline_meta(tmp_path, monkeypatch):
    cts = _setup(tmp_path)  # sqlite is empty
    monkeypatch.setattr(store, "load_meta", lambda: {"5": {"text": "legacy"}})
    assert cts.get_text(5) == "legacy"

def test_iter_all_uses_inline_when_sqlite_empty(tmp_path, monkeypatch):
    cts = _setup(tmp_path)
    monkeypatch.setattr(store, "load_meta", lambda: {"0": {"text": "x"}, "1": {"text": "y"}})
    assert sorted(cts.iter_all()) == [(0, "x"), (1, "y")]


def test_concurrent_reads_and_writes_share_sqlite_connection_safely(tmp_path):
    cts = _setup(tmp_path)
    cts.put_many([(0, "seed")])
    start = threading.Barrier(8)
    errors = []

    def worker(i):
        try:
            start.wait(timeout=10)
            for n in range(80):
                if i < 4:
                    cts.put_many([(i * 1000 + n + 1, f"{i}:{n}")])
                else:
                    cts.get_text(0)
                    list(cts.iter_all())
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert all(not thread.is_alive() for thread in threads)
    assert not errors
    assert len(list(cts.iter_all())) == 321
