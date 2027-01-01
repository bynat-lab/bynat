"""Module entry point for running ``python -m bynat._mcp``."""

from . import main

__all__: list[str] = []

if __name__ == "__main__":  # pragma: no cover - CLI entry point
    main()
