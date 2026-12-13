"""Five-turn survival rules and factual JSON logs. This module never calls an API."""

from __future__ import annotations

# The world is seeded once; all action outcomes afterwards are deterministic.
import json
import os
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .texts import tr
from .world import CAPS, Action, Room, generate_world, room_actions, world_data

MAX_TURNS = 5
MEAL_TURNS = (2, 4)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def atomic_json(path: Path, data: dict) -> Path:
    """Python writes a complete temporary JSON before replacing the previous file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    try:
        with temporary.open("w", encoding="utf-8") as output:
            json.dump(data, output, ensure_ascii=False, indent=2)
            output.write("\n")
            output.flush()
            os.fsync(output.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)
    return path


# Health is separate from energy: being able to pay for an action does not make it safe.
@dataclass
class State:
    health: int = 30
    energy: int = 32
    supplies: int = 1
    ammo: int = 1
    bandages: int = 1
    keycards: int = 0
    position: int = 0
    bleeding: int = 0
    noise: int = 0


@dataclass(frozen=True)
class Scene:
    narrative: str
    options: tuple[str, ...]
    source: str = "local"


# This object owns rules, inventory, encounters, the optional atmosphere, and the log.
@dataclass
class Game:
    name: str
    model: str
    seed: int
    mode: str = "local"
    language: str = "en"
    id: str = field(default_factory=lambda: uuid4().hex)
    started_at: str = field(default_factory=utc_now)
    state: State = field(default_factory=State)
    turns: list[dict] = field(default_factory=list)
    status: str = "in_progress"
    result: str | None = None
    reason: str | None = None
    finished_at: str | None = None
    atmosphere: dict = field(default_factory=dict)
    atmosphere_warning: str = ""
    interactions: list[dict] = field(default_factory=list)
    api_calls: int = 0
    generation_calls: int = 0
    deletion_calls: int = 0
    rooms: list[Room] = field(init=False)
    initial_world: list[dict] = field(init=False)

    def __post_init__(self) -> None:
        if self.language not in ("en", "es"):
            raise ValueError("Unsupported language")
        self.rooms = generate_world(self.seed)
        self.initial_world = world_data(self.rooms)
        if not self.atmosphere:
            self.atmosphere = {
                "title": tr(self.language, "local_title"),
                "intro": tr(self.language, "local_intro"),
                "rooms": [tr(self.language, f"flavor_{room.kind}") for room in self.rooms],
                "source": "local",
            }

    @property
    def room(self) -> Room:
        return self.rooms[min(self.state.position, len(self.rooms) - 1)]

    def actions(self) -> tuple[Action, ...]:
        return room_actions(self.room, self.state)

    def blocked_reason(self, option: int) -> str | None:
        """Only affordability blocks a choice. Known lethal choices remain legal."""
        if type(option) is not int or not 1 <= option <= 4:
            return tr(self.language, "number_required")
        for resource, required in self.actions()[option - 1].costs:
            available = getattr(self.state, resource)
            if available < required:
                return tr(self.language, "resource_required", required=required,
                          available=available, resource=tr(self.language, resource))
        return None

    def validate_option(self, option: int) -> None:
        if self.status != "in_progress":
            raise ValueError(tr(self.language, "finished"))
        reason = self.blocked_reason(option)
        if reason:
            raise ValueError(reason)

    def action_data(self) -> list[dict]:
        return [dict(asdict(action), number=number,
                     available=self.blocked_reason(number) is None,
                     blocked_reason=self.blocked_reason(number))
                for number, action in enumerate(self.actions(), 1)]

    def preview(self, option: int) -> dict:
        """Resolve a possible choice without changing any state or encounter."""
        self.validate_option(option)
        action = self.actions()[option - 1]
        after = replace(self.state)
        number = len(self.turns) + 1

        # Pay upfront costs, then apply finite loot, healing, and recovery.
        for resource, cost in action.costs:
            setattr(after, resource, getattr(after, resource) - cost)
        for resource, gain in action.gains:
            setattr(after, resource, min(CAPS[resource], getattr(after, resource) + gain))
        after.bleeding = 0 if action.cure_bleeding else max(after.bleeding, action.bleeding)
        after.noise = max(0, min(8, after.noise + action.noise))

        # Only the announced lunge strikes. Evasion does not prevent other hazards.
        enemy = self.room.attack if self.room.intent == "lunge" and not action.evade else 0
        damage = {
            "injury": action.injury,
            "enemy": max(0, enemy - action.guard),
            "bleeding": after.bleeding,
            "pursuit": max(0, after.noise - 1) * 2,
            "starvation": 0,
            "deadline": 0,
        }
        ration_used = number in MEAL_TURNS and after.supplies > 0
        if ration_used:
            after.supplies -= 1
        elif number in MEAL_TURNS:
            damage["starvation"] = 6
        after.health = max(0, after.health - sum(damage.values()))
        if action.move:
            after.position += 1

        # At the deadline, anyone still outside is overrun, even after a free wait.
        if number >= MAX_TURNS and after.position < len(self.rooms) and after.health > 0:
            damage["deadline"] = after.health
            after.health = 0
        return {"state_after": asdict(after), "damage": damage, "ration_used": ration_used}

    def choose(self, scene: Scene, option: int) -> dict:
        """Apply one legal decision; invalid input cannot spend time or resources."""
        self.validate_option(option)
        if len(scene.options) != 4:
            raise ValueError(tr(self.language, "four_options"))
        before = asdict(self.state)
        available = self.action_data()
        action = self.actions()[option - 1]
        room_before = asdict(self.room)
        resolution = self.preview(option)

        # A search can only yield loot once. Waiting advances the readable enemy pattern.
        if action.search:
            self.room.searched = True
        self.room.phase = (self.room.phase + 1) % 3
        self.state = State(**resolution["state_after"])
        number = len(self.turns) + 1

        if self.state.health <= 0:
            reason = "reason_deadline" if resolution["damage"]["deadline"] else "reason_died"
            self._finish("died", reason)
        elif self.state.position >= len(self.rooms):
            self._finish("survived", "reason_survived")

        # Record displayed prose separately from Python's exact action and damage data.
        event = {
            "turn": number, "timestamp_utc": utc_now(),
            "narration_source": scene.source, "narrative": scene.narrative,
            "room_before": room_before,
            "options": [dict(item, text=scene.options[index]) for index, item in enumerate(available)],
            "chosen_option": option, "action": action.code, "decision": scene.options[option - 1],
            "state_before": before, **resolution,
            "actual_changes": {key: getattr(self.state, key) - value for key, value in before.items()},
            "status_after": self.status,
        }
        self.turns.append(event)
        return event

    def _finish(self, result: str, reason_key: str) -> None:
        self.status = "completed"
        self.result = result
        self.reason = tr(self.language, reason_key)
        self.finished_at = utc_now()

    def abandon(self) -> None:
        if self.status == "in_progress":
            self.status = "abandoned"
            self.finished_at = utc_now()
            self.reason = tr(self.language, "reason_abandoned")

    def to_dict(self) -> dict:
        """Build the export in Python. Atmosphere is prose, never authoritative game data."""
        return {
            "version": 2, "id": self.id, "player": self.name, "seed": self.seed,
            "language": self.language, "model": self.model, "mode": self.mode,
            "started_at_utc": self.started_at, "finished_at_utc": self.finished_at,
            "status": self.status, "result": self.result, "reason": self.reason,
            "maximum_turns": MAX_TURNS, "turns_played": len(self.turns),
            "rules": {"zones_to_cross": 3, "meal_turns": list(MEAL_TURNS),
                      "starvation_damage": 6, "noise_damage": "2 * max(0, noise - 1)",
                      "enemy_pattern": ["windup", "lunge", "recover"],
                      "deterministic_actions": True, "resource_caps": CAPS},
            "initial_state": asdict(State()), "current_state": asdict(self.state),
            "initial_world": self.initial_world, "current_world": world_data(self.rooms),
            "atmosphere": self.atmosphere, "atmosphere_warning": self.atmosphere_warning,
            "api_calls": self.api_calls, "generation_calls": self.generation_calls,
            "deletion_calls": self.deletion_calls, "interactions": self.interactions,
            "turns": self.turns,
        }

    def save(self, directory: Path) -> Path:
        return atomic_json(directory / f"game_{self.id}.json", self.to_dict())
