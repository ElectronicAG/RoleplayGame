"""Seeded encounters and actions. No model decides what exists in this world."""

from dataclasses import asdict, dataclass
import random

# Every enemy repeats this readable pattern while the player stays in its room.
INTENTS = ("windup", "lunge", "recover")
CAPS = {"health": 40, "energy": 50, "supplies": 4, "ammo": 3, "bandages": 2, "keycards": 1}


@dataclass(frozen=True)
class Action:
    """Costs are paid first; gains and hazards resolve afterwards."""
    code: str
    costs: tuple[tuple[str, int], ...] = ()
    gains: tuple[tuple[str, int], ...] = ()
    move: bool = False
    evade: bool = False
    injury: int = 0
    bleeding: int = 0
    noise: int = 0
    guard: int = 0
    search: bool = False
    cure_bleeding: bool = False


@dataclass
class Room:
    kind: str
    phase: int
    attack: int
    searched: bool = False

    @property
    def intent(self) -> str:
        return INTENTS[self.phase]


# Loot is finite and advertised in the room description, so planning can beat luck.
LOOT = {
    "street": (("keycards", 1), ("supplies", 1)),
    "market": (("supplies", 2), ("ammo", 1)),
    "tunnel": (("keycards", 1), ("bandages", 1)),
    "rooftops": (("supplies", 1), ("ammo", 1)),
    "gate": (("keycards", 1), ("bandages", 1)),
}


def generate_world(seed: int) -> list[Room]:
    """Roll the world once. Decisions themselves contain no hidden dice rolls."""
    rng = random.Random(seed)
    kinds = (rng.choice(("street", "market")), rng.choice(("tunnel", "rooftops")), "gate")
    return [Room(kind, rng.randrange(3), rng.randint(14, 18)) for kind in kinds]


def room_actions(room: Room, state) -> tuple[Action, ...]:
    """Two ways forward, one contextual utility action, and one risky free wait."""
    # Elevated routes cost four extra energy during a lunge; the displayed cost includes it.
    routes = {
        "street": (
            Action("slip", (("energy", 14),), move=True, evade=True, noise=-1),
            Action("shoot", (("energy", 2), ("ammo", 1)), move=True, evade=True, noise=3),
        ),
        "market": (
            Action("stalls", (("energy", 12),), move=True, evade=True, noise=-1),
            Action("glass", (("energy", 5),), move=True, injury=4, bleeding=2, noise=2),
        ),
        "tunnel": (
            Action("ledge", (("energy", 20 if room.intent == "lunge" else 16),), move=True, evade=True),
            Action("bait", (("energy", 4), ("supplies", 1)), move=True, evade=True, noise=-1),
        ),
        "rooftops": (
            Action("climb", (("energy", 20 if room.intent == "lunge" else 16),), move=True, evade=True),
            Action("wire", (("energy", 6),), move=True, injury=5, bleeding=2),
        ),
        "gate": (
            Action("unlock", (("energy", 4), ("keycards", 1)), move=True, evade=True),
            Action("force", (("energy", 22),), move=True, injury=7, noise=2),
        ),
    }

    # A wound changes what is urgent; recovery still exposes the player to attacks.
    if state.bleeding and state.bandages:
        utility = Action("bandage", (("bandages", 1),), (("health", 4),), cure_bleeding=True)
    elif not room.searched:
        utility = Action("search", (("energy", 3),), LOOT[room.kind], search=True)
    elif state.supplies:
        utility = Action("eat", (("supplies", 1),), (("energy", 16), ("health", 4)))
    else:
        utility = Action("guard", gains=(("energy", 2),), guard=10)
    wait = Action("wait", gains=(("energy", 10),))
    return (*routes[room.kind], utility, wait)


def world_data(rooms: list[Room]) -> list[dict]:
    """Serialize Python's world facts for the log and the optional atmosphere prompt."""
    return [dict(asdict(room), loot=dict(LOOT[room.kind])) for room in rooms]
