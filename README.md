# Jellyfin Guide for Home Assistant

This custom integration finds the Jellyfin Live TV channel that carries a team's next game.
It also gives Home Assistant LLM agents and the MCP Server read-only tools for the guide.

The integration only reads data. It never schedules recordings and never changes Jellyfin settings.

## What it does

- For each [TeamTracker](https://github.com/vasqued2/ha-teamtracker) sensor that you select, it
  creates `sensor.jellyfin_next_channel_<name>`. For example, `sensor.home_team` gives
  `sensor.jellyfin_next_channel_home_team`.
- Every 15 minutes it reads the kickoff time, venue, teams, league and TV network from TeamTracker.
  It then searches the Jellyfin guide from 3 hours before kickoff to 3 hours after.
- It registers the **Jellyfin Guide** LLM API with four tools:
  `search_guide`, `list_channels`, `whats_on` and `next_game_channel`.

### Sensor states

| State | Meaning |
|---|---|
| Channel name, for example `USA: METRO SPORTS [720p]` | A program matched the game. |
| `none` | The guide covers kickoff but no program matched, or the game is over. |
| `unknown` | Kickoff is past the end of the guide, or the TeamTracker sensor has no data. |
| `unavailable` | Jellyfin cannot be reached. |

Attributes: `channel_number`, `channel_id`, `program_name`, `program_id`, `start`, `end`,
`confidence` (`high`, `medium` or `low`), `match_status`, `kickoff`, `event_name`,
`guide_horizon`, `source_entity_id` and up to three `alternatives`.

## How the match works

Guide titles seldom name the teams. Most game programs are called "Live: NBA Basketball" and
give only the venue in the overview. The matcher gives each program in the window a score:

| Signal | Points |
|---|---|
| Starts within 10 min of kickoff (within 30 min) | 4 (3) |
| Venue in the overview, for example "From Riverside Arena in River City." | 4 |
| Team name / opponent name | 3 / 2 |
| Team abbreviation, for example `RVR` on ESPN+ event channels (each) | 2 |
| Channel is in the TeamTracker `tv_network` value | 3 |
| League word in the title (`NHL`, `hockey`, ...) | 2 |
| Channel is on the preferred list | 2 |
| Title starts with "Live:" | 1 |
| Pregame, postgame, talk or highlight show | −6 |
| College or other level | −4 |

A program needs a venue, team or abbreviation signal, or a league word on an expected channel.
The program with the highest score of 6 or more wins. The matcher does not use Jellyfin's
`IsSports` flag, because many guide sources do not set it.

## Installation

1. In HACS, add this repository as a custom repository of type **Integration**.
2. Install **Jellyfin Guide** and restart Home Assistant.
3. Go to **Settings → Devices & services → Add integration → Jellyfin Guide**.
4. Enter the Jellyfin URL (for example `http://jellyfin.local:8096`) and a Jellyfin API key.
   Create a key just for this integration in Jellyfin under **Dashboard → API Keys**.
5. Pick your TeamTracker sensors and describe your local channels (see below). You can leave
   these empty and fill them in later from **Configure**.

To point the integration at a new address for the same server, use **Reconfigure**. If
Jellyfin refuses the key, Home Assistant asks for a new one.

### Teams and channels

Nothing here has a default: every market has different channels.

- **TeamTracker sensors**: the teams to follow. Each gets its own sensor.
- **Preferred channels**: comma-separated channel names or call signs that usually carry your
  teams, for example `Metro Sports, Metro Sports 2, KXYZ`. A program on one of them scores higher.
  A name must have the same words as the channel name without its country prefix and quality
  tag; a call sign matches `KXYZ-HD` or `KXYZ-TV`.
- **Network aliases**: maps the networks TeamTracker reports to your local stations, for example
  `CBS=KXYZ, NBC=KABC, FOX=KDEF`. Without them a game listed on "CBS" can only match on its
  venue, teams and time.

### MCP Server

To give Claude or another MCP client the guide tools, open the Home Assistant **Model Context
Protocol Server** integration and select the **Jellyfin Guide** LLM API. Home Assistant allows
only administrator users to use APIs other than Assist.

| Tool | Arguments | Result |
|---|---|---|
| `search_guide` | `query`, optional `start`, `hours` (≤ 48), `limit` | Programs whose name, overview or channel contain all query words |
| `list_channels` | optional `query`, `limit` | Channel names, numbers and ids |
| `whats_on` | optional `channel`, `at`, `limit` | Programs that air at a time |
| `next_game_channel` | `team` | The current match for a configured team |

## Diagnostics

**Settings → Devices & services → Jellyfin Guide → ⋮ → Download diagnostics** gives the installed
version, the last update result and error, the guide horizon and each team's match. The API key
and URL are redacted.

## Removing the integration

Delete the entry under **Settings → Devices & services**, then remove the repository from HACS
if you no longer want it. Nothing is stored in Jellyfin.

## Development

```bash
uv venv -p 3.14 .venv
uv pip install --python .venv/bin/python pytest-homeassistant-custom-component \
  hassil home-assistant-intents gazetteer-matcher ruff
.venv/bin/python -m pytest
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```

To see the matcher's decisions, set the log level of `custom_components.jellyfin_guide` to `debug`.
