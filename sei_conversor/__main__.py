"""`python -m sei_conversor`: sem argumentos abre a janela; com argumentos usa a linha de comando."""

import sys


def main() -> int:
    if len(sys.argv) > 1:
        from .cli import main as cli
        return cli()
    from .gui import main as gui
    return gui([])


if __name__ == "__main__":
    sys.exit(main())
