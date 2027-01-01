"""Save slow lookups so they aren't repeated.

Some methods (translation, geocoding, exchange rates, entity extraction)
call outside services, which can be slow. Caching saves their results on
disk, so the next run reuses them. Cleaning methods do this for you
automatically. You only need this module to choose where results are
stored, or to manage the saved results yourself.

- `CacheManager`: reads and writes the saved results.
- `shared_cache_manager`: gives you one `CacheManager` per folder, so everything shares it.
- `CACHE_DIR_ENV_VAR`: the name of the environment variable (`BYNAT_CACHE_DIR`) that sets the folder.
- `DEFAULT_CACHE_DIR`: the folder used when you don't set one.

Saved values must be simple data: text, numbers, `None`, lists, and dictionaries.

Quick try:
```python
from bynat.caching import CacheManager

cache = CacheManager(".cache/bynat")
translations = cache.get_column_cache("translate_categorical_column", "status")
translations["pending"] = "Pending"
cache.save_function_cache("translate_categorical_column")
```
"""

from .manager import (
    CACHE_DIR_ENV_VAR,
    DEFAULT_CACHE_DIR,
    CacheManager,
    shared_cache_manager,
)

__all__ = ['CacheManager', 'CACHE_DIR_ENV_VAR', 'DEFAULT_CACHE_DIR', 'shared_cache_manager']
