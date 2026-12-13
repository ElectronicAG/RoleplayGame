"""Game rules and JSON logging, controlled entirely by Python."""

from __future__ import annotations

# Standard-library tools handle rules, timestamps, random rolls, and files.
import json
import os
import random
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

# These constants define the deadline, destination, and cost of missing food.
MAX_TURNS = 10
TARGET_PROGRESS = 100
HUNGER_PENALTY = 12


def utc_now() -> str:
    """Use unambiguous UTC timestamps in every saved game."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# Each action has fixed roll ranges; Gemini only describes how it looks.
@dataclass(frozen=True)
class Action:
    code: str
    name: str
    energy: tuple[int, int]
    progress: tuple[int, int]
    supplies: tuple[int, int]

    @property
    def hint(self) -> str:
        def signed_range(values: tuple[int, int]) -> str:
            low, high = values
            return f"{low:+d}" if low == high else f"{low:+d} to {high:+d}"

        return (f"Energy {signed_range(self.energy)} · Route {signed_range(self.progress)} · "
                f"Rations {signed_range(self.supplies)}")


# Tuple order matches the four numbered choices shown in the terminal.
ACTIONS = (
    Action("advance", "Move carefully", (-10, -6), (12, 16), (-1, -1)),
    Action("scavenge", "Search for supplies", (-12, -6), (4, 7), (2, 4)),
    Action("rest", "Rest and eat", (18, 25), (0, 2), (-2, -2)),
    Action("risk", "Take a dangerous shortcut", (-22, -14), (20, 25), (-1, -1)),
)


# Mutable resources belong to the engine, never to the language model.
@dataclass
class State:
    energy: int = 80
    supplies: int = 4
    progress: int = 0


# The master provides prose and four labels, plus a compact story memory.
@dataclass(frozen=True)
class Scene:
    narrative: str
    memory: str
    options: tuple[str, ...]
    source: str = "gemini"
    warning: str = ""


# A game stores the current state and a chronological list of actual decisions.
@dataclass
class Game:
    name: str
    model: str
    seed: int
    mode: str = "gemini"
    id: str = field(default_factory=lambda: uuid4().hex)
    started_at: str = field(default_factory=utc_now)
    state: State = field(default_factory=State)
    turns: list[dict] = field(default_factory=list)
    memory: str = "The outbreak has cut off the city. Reach the Aurora shelter before dawn."
    status: str = "in_progress"
    result: str | None = None
    reason: str | None = None
    epilogue: str | None = None
    epilogue_source: str | None = None
    epilogue_warning: str = ""
    finished_at: str | None = None
    api_calls: int = 0
    _random: random.Random = field(init=False, repr=False)

    def __post_init__(self) -> None:
        # A local generator makes mechanical rolls repeatable with the same seed.
        self._random = random.Random(self.seed)

    def choose(self, scene: Scene, option: int) -> dict:
        """Apply exactly one valid decision and record its real effects."""
        # Validate before rolling, so invalid inputs consume neither turns nor luck.
        if self.status != "in_progress" or len(self.turns) >= MAX_TURNS:
            raise ValueError("This game cannot accept any more decisions.")
        if type(option) is not int or not 1 <= option <= 4:
            raise ValueError("Choose an option from 1 to 4.")
        if len(scene.options) != 4:
            raise ValueError("Every scene must contain exactly four options.")

        # Roll base effects, then charge energy for any rations the player lacks.
        action = ACTIONS[option - 1]
        before = asdict(self.state)
        energy = self._random.randint(*action.energy)
        progress = self._random.randint(*action.progress)
        supplies = self._random.randint(*action.supplies)
        missing_rations = max(0, -(self.state.supplies + supplies))
        hunger = missing_rations * HUNGER_PENALTY
        self.state.energy = max(0, min(100, self.state.energy + energy - hunger))
        self.state.supplies = max(0, min(12, self.state.supplies + supplies))
        self.state.progress = min(TARGET_PROGRESS, self.state.progress + progress)
        after = asdict(self.state)

        # Build a factual event from displayed choices, rolls, and state snapshots.
        event = {
            "turn": len(self.turns) + 1,
            "timestamp_utc": utc_now(),
            "narration_source": scene.source,
            "warning": scene.warning,
            "narrative": scene.narrative,
            "memory": scene.memory,
            "options": [
                {"number": number, "action": item.code, "text": text}
                for number, (item, text) in enumerate(zip(ACTIONS, scene.options), 1)
            ],
            "chosen_option": option,
            "action": action.code,
            "decision": scene.options[option - 1],
            "state_before": before,
            "rolls": {"energy": energy, "progress": progress, "supplies": supplies},
            "missing_rations": missing_rations,
            "hunger_penalty": hunger,
            "actual_changes": {key: after[key] - before[key] for key in before},
            "state_after": after,
        }
        self.turns.append(event)
        self.memory = scene.memory
        if len(self.turns) == MAX_TURNS:
            self._finish()
        return event

    def _finish(self) -> None:
        # Only the tenth decision resolves life or death, using explicit rules.
        self.status = "completed"
        self.finished_at = utc_now()
        survived = self.state.progress >= TARGET_PROGRESS and self.state.energy > 0
        self.result = "survived" if survived else "died"
        if survived:
            self.reason = "You reached Aurora and still had energy when dawn arrived."
        elif self.state.energy <= 0:
            self.reason = "At dawn, exhaustion left you defenseless against the horde."
        else:
            self.reason = "You missed Aurora's deadline, and the horde caught you at dawn."

    def abandon(self) -> None:
        # Preserve an already completed result if the player interrupts the epilogue.
        if self.status == "in_progress":
            self.status = "abandoned"
            self.finished_at = utc_now()
            self.reason = "The player interrupted the game."

    def to_dict(self) -> dict:
        # Python defines every JSON field. Gemini is never asked for this object.
        return {
            "version": 1, "id": self.id, "player": self.name,
            "started_at_utc": self.started_at, "finished_at_utc": self.finished_at,
            "model": self.model, "mode": self.mode, "seed": self.seed,
            "status": self.status, "result": self.result, "reason": self.reason,
            "total_turns": MAX_TURNS, "turns_played": len(self.turns),
            "rules": {
                "target_progress": TARGET_PROGRESS, "minimum_final_energy": 1,
                "energy_penalty_per_missing_ration": HUNGER_PENALTY,
                "actions": [asdict(action) for action in ACTIONS],
            },
            "initial_state": asdict(State()), "current_state": asdict(self.state),
            "api_calls": self.api_calls, "turns": self.turns,
            "epilogue": self.epilogue, "epilogue_source": self.epilogue_source,
            "epilogue_warning": self.epilogue_warning,
        }

    def save(self, directory: Path) -> Path:
        """Update the same JSON file atomically after each decision."""
        # Write a temporary file first, then replace the previous complete save.
        directory.mkdir(parents=True, exist_ok=True)
        destination = directory / f"game_{self.id}.json"
        temporary = destination.with_suffix(".json.tmp")
        try:
            with temporary.open("w", encoding="utf-8") as output:
                json.dump(self.to_dict(), output, ensure_ascii=False, indent=2)
                output.write("\n")
                output.flush()
                os.fsync(output.fileno())
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)
        return destination
