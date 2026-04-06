"""Core package for Career Agent [runtime package]."""

__version__ = "0.1.20"

__all__ = ["main", "__version__"]


def main() -> int:
    """Forward package execution to the unified command-line entrypoint [CLI entrypoint]."""

    from .cli import main as cli_main

    return cli_main()
