import pytest

from bynat.caching import CacheManager

pytestmark = pytest.mark.integration


def test_incremental_baseline_tracks_add_modify_delete_and_rollback(
    tmp_path, monkeypatch
):
    manager = CacheManager(tmp_path)
    bucket = manager.get_column_cache("fn", "col")

    bucket["a"] = {"nested": [1, 2]}
    manager.save_function_cache("fn")

    bucket["a"]["nested"].append(3)
    bucket["b"] = "hello"
    manager.save_function_cache("fn")

    reloaded = CacheManager(tmp_path).load_function_cache("fn")
    assert reloaded["col"]["a"] == {"nested": [1, 2, 3]}
    assert reloaded["col"]["b"] == "hello"

    def fail_save(*args, **kwargs):
        return False

    monkeypatch.setattr(manager._storage, "save_diff", fail_save)
    bucket["c"] = "pending"
    manager.save_function_cache("fn")
    assert "c" not in manager._baselines["fn"]["col"]

    monkeypatch.undo()
    manager.save_function_cache("fn")
    assert manager._baselines["fn"]["col"]["c"] == "pending"

    manager.delete_column_cache("fn", "col")
    assert "col" not in manager._baselines["fn"]
    assert CacheManager(tmp_path).load_function_cache("fn") == {}
