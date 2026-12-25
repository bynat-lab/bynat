# Examples for bynat 0.7.0

## Profile a CSV and fill missing salaries within each department

```pycon
>>> from pathlib import Path
>>> from tempfile import TemporaryDirectory
>>> import bynat
>>> with TemporaryDirectory() as folder:
...     path = Path(folder) / "pay.csv"
...     _ = path.write_text("department,base.pay\nA,10\nA,20\nA,\nB,100\nB,\n", encoding="utf-8")
...     raw = bynat.read_csv(path)
>>> before = raw.bynat.profile()
>>> renamed = raw.bynat.rename_all_DOTS()
>>> cleaned = renamed.bynat.fill_missing("base_pay", hierarchy_cols=["department"])
>>> after = cleaned.bynat.profile()
>>> cleaned["base_pay"].tolist()
[10.0, 20.0, 15.0, 100.0, 100.0]
>>> bool(cleaned["base_pay"].notna().all())
True
>>> int(raw["base.pay"].isna().sum())
2

```

## Find unusual values without counting existing gaps

```pycon
>>> import pandas as pd
>>> import bynat
>>> data = pd.DataFrame({"team": ["A"] * 7, "pay": [1, 2, 3, 4, 5, 100, None]})
>>> masked = data.bynat.handle_outliers("pay", hierarchy_cols=["team"])
>>> flagged = data["pay"].notna() & masked["pay"].isna()
>>> data.loc[flagged, "pay"].tolist()
[100.0]

```

## Extract a color while keeping the description

```pycon
>>> import pandas as pd
>>> import bynat
>>> items = pd.DataFrame({"description": ["blue bag"]})
>>> labeled = items.bynat.extract_keywords("description", colors=["blue", "red"])
>>> labeled.loc[0, ["description", "colors"]].tolist()
['blue bag', 'Blue']

```
