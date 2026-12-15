"""One optional atmosphere generation per run; all turn narration is local."""

from __future__ import annotations

# Cache and formatting use Python; the SDK is imported only when a request is needed.
import hashlib
import json
import os
from pathlib import Path
from typing import TYPE_CHECKING

from .motor import Game, Scene, atomic_json, utc_now
from .texts import tr

if TYPE_CHECKING:
    from google import genai

ATMOSPHERE_VERSION = 2
LABELS = ("TITLE:", "INTRO:", "ROOM_1:", "ROOM_2:", "ROOM_3:")
LIMITS = (90, 650, 400, 400, 400)
SYSTEM_PROMPT = """Write atmospheric prose for a fixed zombie survival game.
Python already owns the map, enemies, inventory, choices, hazards, and all endings.
You only describe sounds, smells, light, weather, and scenery. Never invent usable items,
allies, exits, actions, rescue, victories, deaths, or changes to the supplied game facts.
The prose must fit any legal decision and must not mention the player's name.
Return exactly five plain-text lines, with the protocol labels TITLE:, INTRO:,
ROOM_1:, ROOM_2:, ROOM_3:. Keep labels in English. No JSON or Markdown.
Use at most 8 words for the title, 45 for the intro, and 25 for each room.
"""


def clean_text(text: str) -> str:
    return " ".join("".join(char for char in text if char.isprintable() or char.isspace()).split())


def parse_atmosphere(text: str) -> dict:
    """Validate decorative text only; no model output ever becomes a game rule."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) != len(LABELS):
        raise ValueError("invalid_atmosphere_format")
    values = []
    for line, label, limit in zip(lines, LABELS, LIMITS):
        if not line.startswith(label):
            raise ValueError("invalid_atmosphere_label")
        value = clean_text(line[len(label):])
        if not value or len(value) > limit:
            raise ValueError("invalid_atmosphere_length")
        values.append(value)
    return {"title": values[0], "intro": values[1], "rooms": values[2:], "source": "gemini"}


def generate_response(prompt: str, client: genai.Client, model: str, language: str) -> tuple[str, str]:
    """Make the sole generation request; keep its real ID for deletion after saving."""
    language_rule = "Write all prose in Spanish." if language == "es" else "Write all prose in English."
    interaction = client.interactions.create(
        model=model, input=prompt, system_instruction=SYSTEM_PROMPT + language_rule,
        generation_config={"max_output_tokens": 1024, "thinking_level": "low"}, store=True,
    )
    return interaction.output_text or "", interaction.id


def http_status(error: Exception) -> int | None:
    # SDK versions use different error classes; never log their raw credential-bearing messages.
    for value in (getattr(error, "code", None), getattr(error, "status_code", None),
                  getattr(getattr(error, "response", None), "status_code", None)):
        if isinstance(value, int) and 100 <= value <= 599:
            return value
    return None


class Master:
    def __init__(self, model: str, offline: bool = False):
        self.model = model
        self.offline = offline
        self.client = None
        self.prepared = False
        self.cache_path: Path | None = None
        self.cache_key = ""
        self.cache_written = False

    def _ensure_client(self) -> None:
        if self.client is None:
            from google import genai
            from google.genai import types

            self.client = genai.Client(
                api_key=os.environ["GEMINI_API_KEY"].strip(),
                http_options=types.HttpOptions(timeout=180_000,
                                               retry_options=types.HttpRetryOptions(attempts=1)),
            )

    def prepare(self, game: Game, cache_directory: Path) -> None:
        """Try a local cache first; otherwise generate once, or keep the built-in prose."""
        if self.prepared:
            return
        self.prepared = True
        if self.offline:
            game.mode = "offline"
            return

        # Identical worlds share prose across names and seeds, separately for each language/model.
        facts = {"version": ATMOSPHERE_VERSION, "language": game.language,
                 "model": self.model, "world": game.initial_world}
        self.cache_key = hashlib.sha256(json.dumps(facts, sort_keys=True).encode()).hexdigest()[:24]
        self.cache_path = cache_directory / f"atmosphere_{self.cache_key}.json"
        try:
            cached = json.loads(self.cache_path.read_text(encoding="utf-8"))
            if cached["key"] != self.cache_key or not isinstance(cached["rooms"], list) or len(cached["rooms"]) != 3:
                raise ValueError("cache_mismatch")
            values = [cached["title"], cached["intro"], *cached["rooms"]]
            if not all(isinstance(value, str) for value in values):
                raise ValueError("cache_type")
            game.atmosphere = parse_atmosphere("\n".join(label + " " + value for label, value in zip(LABELS, values)))
            game.atmosphere["source"] = "cache"
            game.mode = "cached"
            self.cache_written = True
            return
        except (OSError, ValueError, KeyError, TypeError):
            pass

        if self.client is None and not os.getenv("GEMINI_API_KEY", "").strip():
            game.mode = "offline"
            game.atmosphere_warning = tr(game.language, "no_key")
            return
        try:
            self._ensure_client()
            game.api_calls += 1
            game.generation_calls += 1
            prompt = "Create only the atmosphere for this five-decision route. FACTS:\n" + json.dumps(facts, ensure_ascii=False)
            text, interaction_id = generate_response(prompt, self.client, self.model, game.language)
            if not isinstance(interaction_id, str) or not interaction_id.strip():
                raise ValueError("missing_interaction_id")

            # Even an empty or malformed answer must be deleted after its fallback is saved.
            game.interactions.append({
                "id": interaction_id, "created_at_utc": utc_now(), "deletion_status": "pending",
                "delete_attempts": 0, "deleted_at_utc": None, "deletion_error": None,
            })
            game.atmosphere = parse_atmosphere(text)
            game.mode = "gemini"
        except ValueError:
            game.mode = "local_fallback"
            game.atmosphere_warning = tr(game.language, "invalid_atmosphere")
        except Exception as error:
            game.mode = "local_fallback"
            status = http_status(error)
            detail = f"HTTP {status}" if status else type(error).__name__
            game.atmosphere_warning = tr(game.language, "api_error", detail=detail)

    def cache_atmosphere(self, game: Game) -> None:
        """Called only after the game JSON is saved; Python also writes this cache."""
        if self.cache_path and not self.cache_written and game.atmosphere["source"] == "gemini":
            atomic_json(self.cache_path, dict(game.atmosphere, key=self.cache_key, version=ATMOSPHERE_VERSION))
            self.cache_written = True

    def delete_saved_interactions(self, game: Game) -> list[str]:
        """Delete only this run's known interaction after its local record exists."""
        warnings = []
        if self.client is None:
            return warnings
        for item in game.interactions:
            if item["deletion_status"] in ("deleted", "not_found"):
                continue
            item["delete_attempts"] += 1
            game.api_calls += 1
            game.deletion_calls += 1
            try:
                self.client.interactions.delete(id=item["id"])
            except Exception as error:
                status = http_status(error)
                if status == 404:
                    item["deletion_status"] = "not_found"
                    item["deletion_error"] = tr(game.language, "delete_missing")
                    continue
                detail = f"HTTP {status}" if status else type(error).__name__
                item["deletion_status"] = "failed"
                item["deletion_error"] = detail
                warnings.append(tr(game.language, "delete_failed", id=item["id"], detail=detail))
            else:
                item["deletion_status"] = "deleted"
                item["deleted_at_utc"] = utc_now()
                item["deletion_error"] = None
        return warnings

    def get_scene(self, game: Game) -> Scene:
        """No request here: only cached prose plus the engine's current encounter facts."""
        index = min(game.state.position, len(game.rooms) - 1)
        clue = tr(game.language, "searched" if game.room.searched else f"clue_{game.room.kind}")
        narrative = game.atmosphere["rooms"][index] + "\n\n" + clue
        options = tuple(tr(game.language, f"act_{action.code}") for action in game.actions())
        return Scene(narrative, options, game.atmosphere["source"])

    def get_ending(self, game: Game) -> str:
        """The final result and its prose are local, too."""
        return (game.reason or "") + "\n\n" + tr(game.language, "ending_survived" if game.result == "survived" else "ending_died")

    def close(self) -> None:
        if self.client is not None:
            self.client.close()
