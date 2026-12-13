"""AURORA: an English zombie survival RPG for the terminal."""

from __future__ import annotations

# Import CLI helpers and Rich components used to display the game.
import argparse
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv
from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt
from rich.table import Table
from rich.text import Text

from .master import Master, clean_text
from .motor import ACTIONS, MAX_TURNS, Game


def find_project_root() -> Path:
    """Find the uv project so .env and saves stay outside src/."""
    for parent in Path(__file__).resolve().parents:
        if (parent / "pyproject.toml").is_file():
            return parent
    return Path.cwd()


# Read credentials from the project root; existing environment variables take priority.
PROJECT_ROOT = find_project_root()
load_dotenv(PROJECT_ROOT / ".env")
console = Console(highlight=False)


def show_header() -> None:
    """Display the title and the game's deadline."""
    console.print(Panel(
        Text.assemble(("A U R O R A\n", "bold bright_green"),
                      ("10 decisions before dawn", "dim")),
        border_style="green", padding=(1, 3),
    ))


def show_state(game: Game) -> None:
    """Show the player's current resources and completed decisions."""
    state = game.state
    table = Table.grid(expand=True, padding=(0, 2))
    table.add_row(Text(game.name, style="bold cyan"),
                  Text(f"Decisions: {len(game.turns)}/{MAX_TURNS}"))
    table.add_row(Text(f"Energy: {state.energy}/100", style="green" if state.energy > 25 else "red"),
                  Text(f"Route: {state.progress}/100 · Rations: {state.supplies}/12", style="yellow"))
    console.print(Panel(table, border_style="dim", title="Survivor"))


def save_game(game: Game, directory: Path) -> Path | None:
    """Report file errors without throwing away the in-memory game."""
    try:
        return game.save(directory)
    except OSError as error:
        console.print(Text(f"Could not save the JSON file: {error}", style="bold red"))
        return None


def play(args: argparse.Namespace) -> None:
    # Create one master per game; missing credentials return the player to the menu.
    try:
        master = Master(args.model, args.demo)
    except ValueError as error:
        console.print(Text(str(error), style="red"))
        return

    game = None
    try:
        # Validate the character name before creating the initial save.
        while True:
            name = clean_text(Prompt.ask("[bold cyan]Survivor name[/bold cyan]"))
            if 1 <= len(name) <= 40:
                break
            console.print("Use a name between 1 and 40 characters.", style="yellow")
        game = Game(name, args.model,
                    args.seed if args.seed is not None else secrets.randbits(64),
                    mode="demo" if args.demo else "gemini")
        console.print(Panel(
            "Aurora closes its gates at dawn. You have exactly 10 decisions.\n"
            "Survive by finishing with route 100 and energy above 0.\n"
            "Arrive early? Keep holding out. Energy 0 is recoverable exhaustion.\n"
            "Every ration you lack when acting costs 12 extra energy.\n"
            "Choose with 1–4. Ctrl+C saves your partial log and exits.",
            title="Your objective", border_style="cyan",
        ))
        save_game(game, args.output)

        # Generate a scene, display four actions, and apply one decision per turn.
        for number in range(1, MAX_TURNS + 1):
            console.rule(f"[bold green]Turn {number} / {MAX_TURNS}")
            show_state(game)
            with console.status("The game master is preparing the scene…", spinner="dots"):
                scene = master.get_scene(game)
            if scene.warning:
                console.print(Text(scene.warning, style="yellow"))
            console.print(Panel(Text(scene.narrative), title="The night", border_style="green", padding=(1, 2)))
            choices = Table(box=box.ROUNDED, expand=True, show_header=False, padding=(0, 1))
            choices.add_column(width=3, style="bold cyan", justify="center")
            choices.add_column(ratio=1)
            for index, (action, text) in enumerate(zip(ACTIONS, scene.options), 1):
                choices.add_row(str(index), Text.assemble(
                    (text, "bold"), (f"\n{action.name} · {action.hint}", "dim")))
            console.print(choices)
            option = int(Prompt.ask("[bold cyan]What do you do?[/bold cyan]", choices=["1", "2", "3", "4"]))
            event = game.choose(scene, option)

            # Show actual changes, including resource caps and any hunger penalty.
            changes = event["actual_changes"]
            console.print(Text(
                f"Energy {changes['energy']:+d} · Route {changes['progress']:+d} · "
                f"Rations {changes['supplies']:+d}", style="cyan"))
            if event["hunger_penalty"]:
                console.print(f"Hunger cost {event['hunger_penalty']} energy (already included above).", style="red")
            save_game(game, args.output)

        # The tenth decision resolves the rules; the master narrates that fixed ending.
        with console.status("Dawn is breaking over Aurora…", spinner="dots"):
            game.epilogue, game.epilogue_source, game.epilogue_warning = master.get_ending(game)
        if game.epilogue_warning:
            console.print(Text(game.epilogue_warning, style="yellow"))
        survived = game.result == "survived"
        console.print(Panel(Text(game.epilogue), title="YOU SURVIVED" if survived else "YOU DIED",
                            border_style="green" if survived else "red", padding=(1, 2)))
        show_state(game)
    except (KeyboardInterrupt, EOFError):
        # An interrupted game keeps its completed turns and does not invent a death.
        if game:
            game.abandon()
        raise
    finally:
        # Always attempt a final save and release the master's HTTP connections.
        if game:
            path = save_game(game, args.output)
            if path:
                console.print(Text(f"JSON log: {path.resolve()}", style="dim"))
        master.close()


def main() -> None:
    """Entry point used by uv run roleplaygame."""
    # Read optional flags; all output files default to saves/ in the project root.
    parser = argparse.ArgumentParser(description="AURORA: 10 turns of zombie survival.")
    parser.add_argument("--demo", action="store_true", help="Play locally without an API key.")
    parser.add_argument("--model", default=os.getenv("GEMINI_MODEL", "gemini-4-hydrogen"))
    parser.add_argument("--seed", type=int, help="Repeat mechanical rolls with the same choices.")
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "saves", help="Directory for JSON logs.")
    args = parser.parse_args()

    # Return to the menu after each completed game, until the player chooses Exit.
    try:
        while True:
            show_header()
            if args.demo:
                console.print("DEMO · Local narration, no Gemini calls.", style="yellow")
            console.print("[bold cyan]1[/bold cyan]  Start\n[bold cyan]2[/bold cyan]  Exit")
            if Prompt.ask("Choose", choices=["1", "2"]) == "2":
                break
            play(args)
    except (KeyboardInterrupt, EOFError):
        console.print("\nSee you next night.", style="dim")


# This also supports uv run python -m roleplaygame.main.
if __name__ == "__main__":
    main()
