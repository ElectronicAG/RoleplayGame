"""Allow uv run python -m roleplaygame as another way to start the game."""

from .main import main

# Delegate module execution to the same CLI used by the installed command.
if __name__ == "__main__":
    main()
