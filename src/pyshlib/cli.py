"""shtest CLI."""

import click

from ._version import __version__


@click.group()
@click.version_option(version=__version__, prog_name="shtest")
def shtest() -> None:
    """shtest command-line interface."""


def main(argv: list[str] | None = None) -> int:
    try:
        shtest(standalone_mode=False, args=argv)
        return 0
    except click.exceptions.Abort:
        return 1
    except click.ClickException as exc:
        exc.show()
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
