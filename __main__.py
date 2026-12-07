"""Allow running `python -m ctx_lint`."""

from ctx_lint.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
