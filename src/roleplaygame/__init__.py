"""AURORA: a terminal zombie survival RPG with Gemini as the game master."""

# Export the function expected by the package's command-line entry point.
from .main import main

# Declare the package's public entry point explicitly.
__all__ = ["main"]
