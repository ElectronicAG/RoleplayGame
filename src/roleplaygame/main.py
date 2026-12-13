"""Bilingual terminal interface; only atmosphere preparation can generate AI text."""

from __future__ import annotations

# CLI configuration stays in Python; no project or uv files need changing.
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
from .motor import MAX_TURNS, Game
from .texts import tr
from .world import CAPS, LOOT


def find_project_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "pyproject.toml").is_file():
            return parent
    return Path.cwd()


PROJECT_ROOT = find_project_root()
load_dotenv(PROJECT_ROOT / ".env")
console = Console(highlight=False)


def show_header(language: str) -> None:
    console.print(Panel(Text.assemble(("A U R O R A\n", "bold bright_green"),
                                     (tr(language, "tagline"), "dim")), border_style="green"))


def ask_menu(language: str, prompt: str, choices: tuple[str, ...], default: str | None = None) -> str:
    # A bad menu choice never creates a game or calls Gemini.
    while True:
        answer = Prompt.ask(prompt, default=default).strip()
        if answer in choices:
            return answer
        console.print(tr(language, "menu_invalid", options=", ".join(choices)), style="yellow")


def ask_valid_option(game: Game) -> int:
    """Only repeat input on rejection: no new scene, time, roll, or API call."""
    while True:
        raw = Prompt.ask(tr(game.language, "action_prompt"))
        try:
            option = int(raw)
        except ValueError:
            reason = tr(game.language, "number_required")
        else:
            try:
                game.validate_option(option)
            except ValueError as error:
                reason = str(error)
            else:
                return option
        console.print(Text(tr(game.language, "invalid_choice", reason=reason), style="yellow"))


def show_state(game: Game) -> None:
    # Display persistent injuries and attention as well as spendable resources.
    language, state = game.language, game.state
    table = Table.grid(expand=True, padding=(0, 2))
    table.add_row(Text(game.name, style="bold cyan"),
                  Text(f"{tr(language, 'turn')}: {len(game.turns)}/{MAX_TURNS}"),
                  Text(f"{tr(language, 'position')}: {min(state.position + 1, 3)}/3"))
    table.add_row(Text(f"{tr(language, 'health')}: {state.health}/{CAPS['health']}", style="red" if state.health <= 15 else "green"),
                  Text(f"{tr(language, 'energy')}: {state.energy}/{CAPS['energy']}"),
                  Text(f"{tr(language, 'supplies')}: {state.supplies}"))
    table.add_row(Text(f"{tr(language, 'ammo')}: {state.ammo}"),
                  Text(f"{tr(language, 'bandages')}: {state.bandages}"),
                  Text(f"{tr(language, 'keycards')}: {state.keycards}"))
    table.add_row(Text(f"{tr(language, 'bleeding')}: {state.bleeding}", style="red" if state.bleeding else "dim"),
                  Text(f"{tr(language, 'noise')}: {state.noise}", style="yellow"), Text(""))
    console.print(Panel(table, border_style="dim"))


def show_route(game: Game) -> None:
    # Reveal where supplies are, so route planning is possible before the first choice.
    table = Table(title=tr(game.language, "briefing"), box=box.SIMPLE, show_header=False, expand=True)
    for index, room in enumerate(game.rooms, 1):
        loot = ", ".join(f"{tr(game.language, resource)} +{amount}" for resource, amount in LOOT[room.kind])
        table.add_row(str(index), Text(tr(game.language, f"room_{room.kind}")), Text(loot, style="dim"))
    console.print(table)


def show_choices(game: Game, scene) -> None:
    """Make costs and exact, deterministic danger visible before committing."""
    language = game.language
    console.print(Text(tr(language, game.room.intent, damage=game.room.attack), style="bold yellow"))
    table = Table(box=box.ROUNDED, expand=True, show_header=False, padding=(0, 1))
    table.add_column(width=3, style="bold cyan")
    table.add_column(ratio=1)
    for number, action in enumerate(game.actions(), 1):
        reason = game.blocked_reason(number)
        row = Text(scene.options[number - 1], style="dim" if reason else "bold")
        costs = ", ".join(f"{tr(language, resource)} {cost}" for resource, cost in action.costs)
        row.append("\n" + (f"{tr(language, 'cost')}: {costs}" if costs else tr(language, "free")), style="dim")
        if action.gains:
            row.append(" · " + tr(language, "gain") + ": " + ", ".join(
                f"{tr(language, resource)} +{amount}" for resource, amount in action.gains), style="dim")
        if action.move:
            row.append("\n" + tr(language, "advance"), style="cyan")
        if action.evade:
            row.append(" · " + tr(language, "evades"), style="cyan")
        if action.guard:
            row.append("\n" + tr(language, "guard_hint", damage=action.guard), style="cyan")
        if reason:
            row.append(f"\n{tr(language, 'locked')}: {reason}", style="red")
        else:
            prediction = game.preview(number)
            total = sum(prediction["damage"].values())
            row.append("\n" + tr(language, "preview", damage=total), style="red" if total else "green")
            details = ", ".join(f"{tr(language, 'damage_' + key)} {amount}" for key, amount in prediction["damage"].items() if amount)
            if details:
                row.append(" (" + details + ")", style="dim")
            if prediction["state_after"]["health"] <= 0:
                row.append(" · " + tr(language, "lethal"), style="bold red")
        table.add_row(str(number), row)
    console.print(table)


def save_game(game: Game, directory: Path, master: Master | None = None) -> Path | None:
    """Persist facts before deleting the sole remote interaction or caching its prose."""
    try:
        path = game.save(directory)
    except OSError as error:
        console.print(Text(tr(game.language, "save_failed", error=str(error)), style="red"))
        return None
    if master:
        try:
            master.cache_atmosphere(game)
        except OSError as error:
            console.print(Text(tr(game.language, "cache_failed", error=str(error)), style="yellow"))
        if any(item["deletion_status"] in ("pending", "failed") for item in game.interactions):
            with console.status(tr(game.language, "saving")):
                warnings = master.delete_saved_interactions(game)
            for warning in warnings:
                console.print(Text(warning, style="yellow"))
            try:
                game.save(directory)
            except OSError as error:
                console.print(Text(tr(game.language, "cleanup_save_failed", error=str(error)), style="yellow"))
    return path


def play(args: argparse.Namespace) -> None:
    master = Master(args.model, args.offline)
    game = None
    try:
        while True:
            name = clean_text(Prompt.ask(tr(args.language, "name")))
            if 1 <= len(name) <= 40:
                break
            console.print(tr(args.language, "invalid_name"), style="yellow")
        game = Game(name, args.model,
                    args.seed if args.seed is not None else secrets.randbits(64), language=args.language)

        # This is the only generation opportunity. Cached/offline runs need no request.
        with console.status(tr(game.language, "preparing")):
            master.prepare(game, args.cache_dir)
        if game.atmosphere_warning:
            console.print(Text(game.atmosphere_warning, style="yellow"))
        save_game(game, args.output, master)
        console.print(Panel(Text(game.atmosphere["intro"]), title=Text(game.atmosphere["title"]), border_style="green"))
        console.print(Panel(tr(game.language, "objective"), title=tr(game.language, "objective_title"), border_style="cyan"))
        show_route(game)

        # The engine may finish early through escape or death; five is an upper bound.
        while game.status == "in_progress":
            console.rule(f"[bold green]{tr(game.language, 'turn')} {len(game.turns) + 1} / {MAX_TURNS}")
            show_state(game)
            scene = master.get_scene(game)
            console.print(Panel(Text(scene.narrative), title=tr(game.language, f"room_{game.room.kind}"), border_style="green"))
            show_choices(game, scene)
            event = game.choose(scene, ask_valid_option(game))
            changes = ", ".join(f"{tr(game.language, key)} {amount:+d}" for key, amount in event["actual_changes"].items() if amount)
            console.print(Text(changes, style="cyan"))
            save_game(game, args.output, master)

        # The ending is factual local prose, so there is no final model request.
        survived = game.result == "survived"
        console.print(Panel(Text(master.get_ending(game)), title=tr(game.language, "won" if survived else "lost"),
                            border_style="green" if survived else "red", padding=(1, 2)))
        show_state(game)
    except (KeyboardInterrupt, EOFError):
        if game:
            game.abandon()
        raise
    finally:
        if game:
            path = save_game(game, args.output, master)
            if path:
                console.print(Text(f"{tr(game.language, 'json_log')}: {path.resolve()}", style="dim"))
        master.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="AURORA: five decisions, deterministic danger, one optional AI generation.")
    parser.add_argument("--offline", "--demo", dest="offline", action="store_true", help="Play without any API access.")
    parser.add_argument("--language", choices=["en", "es"], default="en")
    parser.add_argument("--model", default=os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"))
    parser.add_argument("--seed", type=int, help="Replay the same world and learn its route.")
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "saves")
    parser.add_argument("--cache-dir", type=Path, default=PROJECT_ROOT / "atmosphere_cache")
    args = parser.parse_args()
    try:
        while True:
            show_header(args.language)
            mode = tr(args.language, "api_off" if args.offline else "api_on")
            console.print(f"[bold cyan]1[/bold cyan]  {tr(args.language, 'start')}\n"
                          f"[bold cyan]2[/bold cyan]  {tr(args.language, 'exit')}\n"
                          f"[bold cyan]3[/bold cyan]  {tr(args.language, 'language_menu')}\n"
                          f"[bold cyan]4[/bold cyan]  {tr(args.language, 'atmosphere_menu')}: {mode}")
            choice = ask_menu(args.language, tr(args.language, "choose"), ("1", "2", "3", "4"))
            if choice == "2":
                break
            if choice == "3":
                console.print(f"1  English ({tr(args.language, 'default')})\n2  Español")
                selected = ask_menu(args.language, tr(args.language, "choose_language"), ("1", "2"), default="1")
                args.language = "en" if selected == "1" else "es"
            elif choice == "4":
                args.offline = not args.offline
            else:
                play(args)
    except (KeyboardInterrupt, EOFError):
        console.print("\n" + tr(args.language, "goodbye"), style="dim")


if __name__ == "__main__":
    main()
