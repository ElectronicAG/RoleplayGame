# AURORA — Five Decisions Before Dawn

AURORA is a bilingual zombie survival RPG played entirely in the terminal. You must cross three dangerous zones and enter the Aurora shelter in **no more than five decisions**.

The world rewards planning: resources are limited, enemy attacks are announced, wounds persist, and waiting can kill you. Python controls the complete game. Gemini can optionally write a small atmosphere pack before the run starts.

**A legal action is not necessarily a safe action.** The game always lets you wait, but it never guarantees an escape.

## Features

- Short runs with a five-decision deadline and possible early death or early escape.
- Four contextual choices per decision, with resource costs and exact damage previews.
- Enemy attack patterns, bleeding, hunger, noise, and finite loot.
- Seeded worlds and deterministic consequences after world generation.
- English by default, with Spanish selectable from the menu.
- Rich panels, tables, colors, and input prompts.
- A complete offline mode with no Gemini requests.
- At most one optional atmosphere generation per run, plus interaction cleanup.
- Local atmosphere caching for zero-request replays.
- Factual JSON logs built and written by Python.
- An offline test suite covering the engine, interface, cache, and API lifecycle.

## Requirements

- Python **3.10 or newer**, subject to your project's `requires-python` setting.
- [uv](https://docs.astral.sh/uv/) for dependency management and execution.
- A terminal with Unicode support for the best display.

The runtime dependencies are:

| Dependency | Purpose |
| --- | --- |
| `rich` | Terminal panels, tables, styling, prompts, and status indicators. |
| `python-dotenv` | Optional configuration from a project-root `.env` file. |
| `google-genai` | Optional Gemini atmosphere generation and interaction deletion. |

Gemini access additionally requires an API key, Internet connectivity, and access to the selected model. Once dependencies are installed, offline gameplay does not require a key or contact Gemini. The first dependency installation may still require Internet access.

## Quick start

Run commands from the project root, beside `pyproject.toml`.

```bash
uv sync
uv run roleplaygame --offline
```

To start with Gemini atmosphere enabled:

```bash
uv run roleplaygame
```

If there is no valid cached atmosphere and no API key, the game automatically uses its built-in local text.

You can also start the package through its module entry point:

```bash
uv run python -m roleplaygame
```

### Optional Gemini configuration

Create `.env` in the project root:

```dotenv
GEMINI_API_KEY=your_api_key_here
GEMINI_MODEL=gemini-4-hydrogen
```

Existing environment variables take priority over `.env`. Keep your real key out of version control. The key is not included in game logs.

The selected model must support the SDK's Interactions API and the `low` thinking level used by this project. You can override the model with `--model`.

## Main menu and controls

| Menu choice | Behavior |
| --- | --- |
| **1 — Start** | Enter your survivor's name and begin a new run. |
| **2 — Exit** | Close the application. |
| **3 — Language / Idioma** | Choose English or Spanish. English is the default. |
| **4 — Atmosphere** | Toggle between optional Gemini atmosphere and local text with no API access. |

During a run, type **1**, **2**, **3**, or **4** to select an action.

Invalid input or an unaffordable action produces a message explaining the problem and asks again. Rejection does **not** consume a decision, change resources, advance an enemy, or call Gemini.

Press **Ctrl+C**, or close the input stream, to exit. An unfinished run is saved as `abandoned`; a result that was already completed is preserved.

Language and atmosphere changes in the menu apply to subsequent runs during the current application session.

## How to play

### Your objective

Cross the three zones and enter Aurora while you still have health, by the end of decision five.

- You can escape before using all five decisions.
- Health reaching zero ends the run immediately.
- Ending the fifth decision outside Aurora is fatal.
- Entering the shelter still requires surviving all damage associated with that final decision.

At the gate, you have two routes:

| Gate action | Upfront cost | Other consequences |
| --- | --- | --- |
| Use a keycard | 1 keycard and 4 energy | Evades the current enemy strike. |
| Force the gate | 22 energy | Causes 7 injury damage, adds 2 noise, and leaves you exposed to the enemy. |

Being able to pay 22 energy does not mean forcing the gate will leave you alive. Check the damage preview.

### Starting resources

| Resource | Starting value | Maximum | Role |
| --- | --- | --- | --- |
| Health | 30 | 40 | Reaching zero means death. |
| Energy | 32 | 50 | Pays for movement, searching, and other demanding actions. |
| Rations | 1 | 4 | Pay for meals, eating, or certain distractions. |
| Ammo | 1 | 3 | Enables the shooting route where offered. |
| Bandages | 1 | 2 | Stop bleeding and restore some health when the utility action offers treatment. |
| Keycards | 0 | 1 | Open Aurora's gate without forcing it. |
| Bleeding | 0 | Status effect | Its current value is damage taken each decision until treated. |
| Noise | 0 | 8 | Persistent attention that causes pursuit damage. |

Resource gains respect these caps. Loot collected at a cap is not reserved for later.

### The route and finite loot

The route is generated once from the run's seed:

| Zone | Possible location | Searchable loot |
| --- | --- | --- |
| First | Dead Street | 1 keycard and 1 ration. |
| First | Shattered Market | 2 rations and 1 round of ammo. No keycard. |
| Second | Flooded Tunnel | 1 keycard and 1 bandage. |
| Second | Razor Rooftops | 1 ration and 1 round of ammo. No keycard. |
| Third | Aurora Gate | 1 keycard and 1 bandage. |

The route briefing shows which locations and supplies are present before you make your first decision.

Searching costs **3 energy**, consumes a decision, and leaves you exposed. A location can be searched only once. Searching a useful cache may cost the time or health you need to reach the exit, so plan ahead.

### What the four choices mean

The choices change with your current location and condition:

| Choice | General purpose |
| --- | --- |
| **1** | The primary route forward, or unlocking the final gate. |
| **2** | An alternative route that may spend ammo or food, create noise, or cause injuries. At the gate, this forces the entrance. |
| **3** | A contextual utility action: treatment, searching, eating, or guarding. |
| **4** | Wait and recover up to 10 energy without paying an upfront resource cost. |

Choice 3 follows this priority:

1. If you are bleeding and have a bandage, use one to stop bleeding and restore **4 health**.
2. Otherwise, if the room has not been searched, search its finite loot.
3. Otherwise, if you have a ration, eat it to restore **16 energy and 4 health**.
4. Otherwise, guard: recover **2 energy** and block up to **10 enemy damage**.

Treatment, searching, eating, and waiting do not automatically avoid attacks. Guarding only reduces enemy strike damage.

### Enemy intent

Enemies repeat a readable cycle while you remain in their room:

| Intent | What happens this decision | Next intent |
| --- | --- | --- |
| **Windup** | No enemy strike. | Lunge |
| **Lunge** | The displayed enemy damage applies unless the action evades it or guarding reduces it. | Recover |
| **Recover** | No enemy strike. | Windup |

A room's starting phase and enemy damage are seeded. Current enemy damage ranges from **14 to 18**.

The ledge and rooftop climbing routes cost **16 energy normally** and **20 during a lunge**. The displayed action cost already includes this difference.

Evading a strike does not prevent bleeding, hunger, pursuit, or an action's direct injury damage.

### Persistent hazards

**Bleeding:** Cuts from some routes set bleeding to 2. That damage applies every decision, including the decision that causes the cut. Treatment clears bleeding before that decision's bleeding damage is calculated, but the enemy may still strike you while you bandage.

**Noise:** Shooting and breaking through obstacles can increase noise. The pursuit damage applied each decision is:

```text
2 * max(0, noise - 1)
```

For example, noise 3 causes 4 pursuit damage per decision. This is calculated after the action's noise change. Only actions that explicitly reduce noise make you quieter; waiting does not.

**Hunger:** At the end of decisions **2 and 4**, one ration is consumed. If none is available, you take **6 damage**. Food spent on an action is no longer available for that decision's meal.

**Time:** Every accepted action uses one of your five decisions. Waiting and other zero-cost actions still advance time and enemy intent. There is no unlimited safe recovery loop.

### Understanding previews

Before accepting a choice, Python displays its costs, gains, expected damage sources, and a **FATAL** marker if it would leave you dead.

The preview is exact for the current state: there are no hidden combat rolls after world generation. Healing applies before incoming damage, so the displayed incoming damage is not necessarily the same as the final change in health.

Resource eligibility and survival are separate checks. A lethal choice remains legal if you can afford its upfront costs. You may deliberately accept it; the game will not invent a rescue.

### Practical advice

- Read the route briefing before spending your first ration or bullet.
- Budget for the final gate before choosing an expensive route.
- Use enemy recovery and windup windows for exposed utility actions.
- Compare guarding with waiting: their energy recovery and protection differ.
- Check whether an action causes bleeding or increases future pursuit damage.
- Remember that a ration may be needed by the automatic meal after the action.
- Replay the same seed to learn a route without changing its mechanical outcomes.

## Offline, cached, and Gemini atmosphere

Gemini supplies **decorative prose only**: one title, one introduction, and three short location descriptions. Python supplies the map, loot, enemies, options, resource checks, damage, and ending.

| Situation | Atmosphere source | Normal API requests |
| --- | --- | --- |
| `--offline`, `--demo`, or local mode selected in the menu | Built-in English or Spanish text. | 0 |
| Valid cache for this world, language, model, and atmosphere format | Previously saved prose. | 0 |
| No cache, with usable Gemini credentials and a successful request | One generated atmosphere pack. | 1 generation + 1 deletion |
| No cache and no API key | Built-in local text. | 0 |
| Generation failure or invalid output | Built-in local text, with a warning. | No second generation attempt. |

**There are no generation requests during decisions or for the ending.** If deletion fails, later saves retry it, so the deletion request count can exceed one.

Gemini returns five labeled plain-text lines. Python validates their format and length. The generated text cannot grant resources or change engine rules.

### Local atmosphere cache

Cached prose is stored in:

```text
atmosphere_cache/atmosphere_<hash>.json
```

The cache key includes the initial generated world, language, model, and atmosphere format version. It excludes the player's name. Mechanically identical worlds can therefore reuse prose.

Explicit offline mode uses built-in text without reading the atmosphere cache. With Gemini atmosphere enabled, the cache is checked before credentials are needed.

### Saving and interaction deletion

After an atmosphere interaction has been created:

1. Python records its real interaction ID.
2. The initial game JSON is saved locally.
3. Valid generated prose is cached when possible.
4. The application calls `client.interactions.delete(id=...)` for that run's interaction.
5. The JSON is updated with the actual cleanup result.

A failed local game save does not trigger remote deletion. Failed deletion is recorded and retried after a later successful save. HTTP 404 is recorded as `not_found`, rather than claiming a successful deletion response.

Deleting the remote interaction does not erase your local game log or atmosphere cache. Gameplay never depends on a server-side conversation history.

## Command-line options

| Option | Meaning | Default |
| --- | --- | --- |
| `--offline` | Disable Gemini access and use built-in prose. | Off; atmosphere can still fall back locally. |
| `--demo` | Alias for `--offline`; uses the same game rules. | Off |
| `--language en` or `--language es` | Select the initial interface and story language. | `en` |
| `--seed INTEGER` | Generate the same world again. | New random seed for each run. |
| `--model MODEL` | Select the atmosphere model. | `GEMINI_MODEL`, otherwise `gemini-4-hydrogen`. |
| `--output PATH` | Choose the game-log directory. | `saves/` in the project root. |
| `--cache-dir PATH` | Choose the atmosphere-cache directory. | `atmosphere_cache/` in the project root. |
| `--help` | Show CLI help and exit. | — |

Examples:

```bash
uv run roleplaygame --offline --seed 42
uv run roleplaygame --offline --language es
uv run roleplaygame --output ./my_runs --cache-dir ./my_atmosphere
uv run roleplaygame --model gemini-4-hydrogen
uv run roleplaygame --help
```

With the same code version, seed, and choices, the mechanics repeat. Names, timestamps, generated prose, and language do not make the entire JSON file byte-identical.

## JSON game logs

Each run has its own file:

```text
saves/game_<id>.json
```

Python creates it before the first decision, updates it after accepted decisions, and attempts a final save on completion or interruption.

The log includes:

- Player, seed, language, selected model, timestamps in UTC, and run mode.
- Status: `in_progress`, `completed`, or `abandoned`.
- Result: `survived`, `died`, or `null` before a completed result exists.
- Initial and current resources, initial and current world, and the five-decision rules.
- The actual atmosphere used and its source: `local`, `gemini`, or `cache`.
- Every displayed scene, four options, availability reasons, selected action, and room state.
- State before and after each decision, damage breakdown, meal consumption, and actual resource changes.
- Generation/deletion attempt counters and interaction cleanup status.

`api_calls` counts application-level generation and deletion attempts. `generation_calls` and `deletion_calls` separate the two.

Both the game log and cache are built with Python dictionaries and written with `json.dump()`. Gemini does not generate either JSON file. Writing uses a temporary file and replacement of the previous completed file to reduce partial-write problems.

**Logs are records, not resumable saves.** This version does not implement loading or continuing a recorded run. Replaying a seed starts a fresh run.

## Project files and module responsibilities

All application modules live in `src/roleplaygame/`.

| File | Responsibility |
| --- | --- |
| [`main.py`](src/roleplaygame/main.py) | CLI, menu, Rich interface, input handling, and the run loop. |
| [`motor.py`](src/roleplaygame/motor.py) | Authoritative state, rules, damage resolution, outcomes, and JSON logs. |
| [`world.py`](src/roleplaygame/world.py) | Seeded locations, enemy patterns, finite loot, and action definitions. |
| [`master.py`](src/roleplaygame/master.py) | Optional atmosphere generation, parsing, caching, deletion, and local scene assembly. |
| [`texts.py`](src/roleplaygame/texts.py) | English and Spanish interface messages, action labels, clues, and built-in prose. |
| [`test_juego.py`](src/roleplaygame/test_juego.py) | Offline regression tests and bounded route-search helpers. |
| [`__init__.py`](src/roleplaygame/__init__.py) | Package definition and export of the callable `main` function. |
| [`__main__.py`](src/roleplaygame/__main__.py) | Supports `python -m roleplaygame`. |

### `main.py` — Application and terminal interface

`main()` reads flags and runs the menu. `play()` creates a run, prepares optional atmosphere once, displays the briefing, and loops until escape or death.

`ask_valid_option()` repeats only the input prompt when validation fails. `show_choices()` asks the engine for previews and marks locked or fatal choices. `save_game()` coordinates local persistence, atmosphere caching, remote interaction cleanup, and recording cleanup results.

`find_project_root()` searches upward for `pyproject.toml`, falling back to the working directory. This keeps `.env`, logs, and cache outside the source package during normal project execution.

### `motor.py` — Rules and persistence

`State` holds health, inventory, position, bleeding, and noise. `Scene` contains the displayed narrative and labels. `Game` owns the run and its event history.

The key methods are:

- `blocked_reason()` and `validate_option()` enforce affordability locally.
- `action_data()` describes the actual available choices.
- `preview()` calculates consequences without modifying the run.
- `choose()` applies one validated decision, advances the enemy pattern, records facts, and resolves death or escape.
- `to_dict()` builds the JSON export; `save()` writes it through `atomic_json()`.
- `abandon()` records an interruption without overwriting an already completed result.

This module makes no API requests.

### `world.py` — World and action catalog

`Action` describes upfront costs, gains, movement, evasion, injuries, bleeding, noise, guarding, searching, and treatment. `Room` holds a location's enemy phase, attack strength, and searched state.

`generate_world(seed)` chooses the route, initial phases, and attack values once. `room_actions()` supplies the four current choices, including the contextual utility priority and the extra energy cost of elevated routes during a lunge. `LOOT` and `CAPS` define finite supplies and carrying limits. `world_data()` produces serializable world facts.

### `master.py` — Optional atmosphere service

`Master.prepare()` runs once: explicit offline mode, a valid cache, missing credentials, or a single generation attempt determine the prose source.

`generate_response()` calls the Interactions API. `parse_atmosphere()` accepts only the five expected text fields with bounded lengths. `cache_atmosphere()` persists valid prose after the game log exists, and `delete_saved_interactions()` manages the known interaction ID and cleanup retries.

`get_scene()` combines prepared prose with Python's current clue and action labels. `get_ending()` formats the result locally. Neither makes a generation request. The SDK client is created lazily and closed with `close()`.

### `texts.py` — Localization

`TEXT` stores matching English and Spanish keys. `tr(language, key, **values)` resolves a message and inserts runtime values. English is the default.

User-facing text is translated, while internal action codes and JSON keys remain stable English identifiers. Translating the interface never changes the game rules.

### `test_juego.py` — Offline regression tests

The 30 tests cover affordability, lethal legal choices, enemy phases, evasion, bleeding, hunger, pursuit, finite loot, gate costs, seeded routes, resource caps, and JSON persistence.

Mock clients verify the single-generation budget, zero-request cache reuse, deletion after saving, cleanup retries, and malformed-response fallback. Interface tests check bilingual messages, input rejection, and the callable package entry point.

The test helpers fork game state and search bounded five-decision routes. The suite checks for a winning path across 100 seeded worlds. Tests do not contact Gemini or need an API key.

### `__init__.py` — Callable package entry point

The package re-exports the function using `from .main import main`. This supports project entry points that reference `roleplaygame:main` and avoids exposing the `main` module as the callable command.

### `__main__.py` — Module execution

This module imports and calls the same CLI function when you run:

```bash
uv run python -m roleplaygame
```

### Project configuration and generated files

| File or directory | Purpose |
| --- | --- |
| `pyproject.toml` | Project metadata, dependencies, build backend, and installed command entry point. |
| `uv.lock` | Resolved dependency versions managed by uv. |
| `README.md` | Project and gameplay documentation. |
| `.env` | Optional local Gemini configuration. |
| `saves/` | Generated game logs, unless overridden with `--output`. |
| `atmosphere_cache/` | Generated prose cache, unless overridden with `--cache-dir`. |

## Runtime flow

1. The CLI reads configuration and the player selects a language and atmosphere mode.
2. Python creates the seeded world and initial state.
3. The master uses local prose, loads a valid cache, or requests one atmosphere pack.
4. The initial log is saved; generated prose is cached and its interaction is deleted when possible.
5. For each decision, Python builds four choices, previews consequences, validates input, applies the chosen action, and saves the result.
6. Python ends the run on death, successful entry, or the fifth-decision deadline.
7. A local ending is displayed and the final log is saved.

## Running the tests

From the project root:

```bash
uv run python -m unittest roleplaygame.test_juego -v
```

To run just the engine tests:

```bash
uv run python -m unittest roleplaygame.test_juego.EngineTests -v
```

The supplied validation used mocked Gemini clients and offline gameplay. Live behavior with your own Gemini account is separate from those tests.

## Troubleshooting

**`TypeError: 'module' object is not callable`**

Check that `src/roleplaygame/__init__.py` exports the function:

```python
from .main import main

__all__ = ["main"]
```

**Relative-import errors when starting a source file directly**

Run `uv run roleplaygame` or `uv run python -m roleplaygame` from the project root instead of executing a file inside `src/roleplaygame/` directly.

**Missing Gemini key or an API error**

The run continues with local prose. For explicit zero-request play, use `--offline` or menu option 4.

**An action is locked**

You cannot pay one of its upfront costs. The message identifies the missing resource. Waiting is always legal, but may still be fatal.

**A deletion or save warning appears**

Read the warning and the JSON cleanup record. A failed deletion remains recorded for retry during the current run. A failed game save leaves the in-memory run intact and does not trigger deletion of an unsaved interaction.

## Extending the project

- Add locations, loot, and actions in `world.py`, then provide matching English and Spanish text in `texts.py`.
- Change consequence rules or resource state in `motor.py`; keep previews and applied outcomes consistent.
- Change display or menu behavior in `main.py`.
- Change atmosphere prompting or parsing in `master.py`. Bump `ATMOSPHERE_VERSION` when old cached prose should no longer be reused.
- When changing the decision limit, also review meal turns, world balance, menu instructions, atmosphere prompts, and tests.
- Add regression tests for new effects and check that planning can still produce a viable route.

## AI-assisted development

This project was developed with AI assistance from **ChatGPT**, using **GPT-6.1 Sol** with the **Extra High** reasoning setting. The assistance covered project structure, Python code generation and refinement, debugging, automated tests, gameplay balancing, and documentation.

During gameplay, the optional Gemini integration generates initial atmospheric prose. Python controls the game rules, resource validation, damage, and outcomes.

## Further reading

- [uv project guide](https://docs.astral.sh/uv/guides/projects/)
- [uv command entry points](https://docs.astral.sh/uv/concepts/projects/config/#command-line-interfaces)
- [Google Gen AI Python SDK](https://googleapis.github.io/python-genai/)
- [Rich documentation](https://rich.readthedocs.io/en/stable/)
