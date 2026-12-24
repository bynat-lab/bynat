"""Contract: export validation and behavior are identical on all three surfaces."""

import sqlite3

import pandas as pd
import pytest

from bynat.cleaning import BaseData, io

pytestmark = pytest.mark.unit

IF_EXISTS_ERROR = "Invalid if_exists value 'bogus'. Use 'fail', 'replace', or 'append'."
PATH_ERROR = "file_path cannot be empty."


def _frame():
    return pd.DataFrame({"name": ["Ada", "Grace"], "value": [1, 2]})


def _capture(call):
    try:
        return ("ok", call())
    except BaseException as exc:
        return (type(exc).__name__, str(exc))


def _json_calls(frame, path, **kwargs):
    return (
        lambda: io.save_to_json(frame, path, **kwargs),
        lambda: BaseData(frame).save_to_json(path, **kwargs),
        lambda: frame.copy().bynat.save_to_json(path, **kwargs),
    )


def _sql_calls(frame, if_exists="append", database_name=":memory:"):
    return (
        lambda: io.save_to_sql(frame, "t", "sqlite", "", "", "", "", database_name,
                               if_exists=if_exists),
        lambda: BaseData(frame).save_to_sql("t", "sqlite", "", "", "", "", database_name,
                                            if_exists=if_exists),
        lambda: frame.copy().bynat.save_to_sql("t", "sqlite", "", "", "", "", database_name,
                                               if_exists=if_exists),
    )


def test_valid_json_writes_identical_files_on_all_surfaces(tmp_path):
    results = []
    for call in _json_calls(_frame(), tmp_path / "out.json"):
        assert call() is None
        results.append((tmp_path / "out.json").read_text(encoding="utf-8"))
    assert results[0] == results[1] == results[2]


def test_invalid_json_paths_raise_the_same_error():
    observed = [_capture(call) for call in _json_calls(_frame(), "")]
    assert observed == [("ValueError", PATH_ERROR)] * 3


def test_invalid_json_orient_raises_the_same_error(tmp_path):
    observed = [_capture(call) for call in
                _json_calls(_frame(), tmp_path / "out.json", orient="bogus")]
    assert all(kind == "ValueError" for kind, _ in observed)
    assert observed[0] == observed[1] == observed[2]


def test_invalid_if_exists_raises_the_same_error_before_any_import():
    observed = [_capture(call) for call in _sql_calls(_frame(), if_exists="bogus")]
    assert observed == [("ValueError", IF_EXISTS_ERROR)] * 3


def test_valid_sqlite_write_is_identical_on_all_surfaces(tmp_path):
    pytest.importorskip("sqlalchemy")
    for index, call in enumerate(_sql_calls(_frame(), database_name=str(tmp_path / "db.sqlite3"))):
        assert call() is None
        with sqlite3.connect(tmp_path / "db.sqlite3") as connection:
            assert connection.execute("select count(*) from t").fetchone()[0] == 2 * (index + 1)

def _sql_calls_fields(frame, **fields):
    values = {
        "table_name": "t", "database_type": "sqlite", "database_user": "",
        "database_password": "", "database_host": "", "database_port": "",
        "database_name": ":memory:", "if_exists": "append",
    }
    values.update(fields)
    args = tuple(values[key] for key in (
        "table_name", "database_type", "database_user", "database_password",
        "database_host", "database_port", "database_name",
    ))

    return (
        lambda: io.save_to_sql(frame, *args, if_exists=values["if_exists"]),
        lambda: BaseData(frame).save_to_sql(*args, if_exists=values["if_exists"]),
        lambda: frame.copy().bynat.save_to_sql(*args, if_exists=values["if_exists"]),
    )


@pytest.mark.parametrize("fields", [
    {"table_name": ""},
    {"database_type": ""},
    {"if_exists": "bogus"},
    {"table_name": "  "},
    {"database_type": "  "},
])
def test_sql_validation_table_has_not_drifted(fields):
    observed = [_capture(call) for call in _sql_calls_fields(_frame(), **fields)]

    assert observed == [observed[0]] * 3
    assert observed[0][0] == "ValueError"


def test_sql_field_normalization_has_not_drifted():
    pytest.importorskip("sqlalchemy")
    fields = {
        "table_name": "  t  ", "database_type": "  SQLite  ",
        "database_user": "  u  ", "database_password": "  p  ",
        "database_host": "  h  ", "database_port": "  1  ",
    }
    observed = [_capture(call) for call in _sql_calls_fields(_frame(), **fields)]

    assert observed == [("ok", None)] * 3


def test_json_path_normalization_has_not_drifted(tmp_path):
    frame = _frame()
    targets = [tmp_path / f"spaced{index}.json" for index in range(3)]
    calls = (
        lambda: io.save_to_json(frame, f"  {targets[0]}  "),
        lambda: BaseData(frame).save_to_json(f"  {targets[1]}  "),
        lambda: frame.copy().bynat.save_to_json(f"  {targets[2]}  "),
    )
    observed = [_capture(call) for call in calls]

    assert observed == [("ok", None)] * 3
    contents = [target.read_text(encoding="utf-8") for target in targets]
    assert contents[0] == contents[1] == contents[2]
