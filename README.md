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

The state is a short channel name: "USA: SUMMIT SPORTS [720p]" shows as "Summit Sports" and
"KXAA-HD" as "KXAA". The region prefix and quality tag are removed, and all-caps names are
title-cased while call signs and network names such as NBC, ESPN2 and FOX stay uppercase.

Attributes: `channel_name_raw` (the guide's full name), `region`, `quality`, `channel_number`, `channel_id`, `program_name`, `program_id`, `start`, `end`,
`confidence` (`high`, `medium` or `low`), `match_status`, `detail` (the status in one sentence), `kickoff`, `event_name`,
`guide_horizon`, `source_entity_id`, up to three `alternatives`, the `reasons` behind the score,
and what the team was matched against: `market`, `preferred_channels` and `network_aliases`.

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
| Channel is one of the team's channels (team map or your additions) | 2 |
| Title starts with "Live:" | 1 |
| Pregame, postgame, talk or highlight show | −6 |
| College or other level | −4 |

A program needs a venue, team or abbreviation signal, or a league word on an expected channel.
The program with the highest score of 6 or more wins. When no program qualifies, a program that
starts within 10 minutes of kickoff with the league in its title still matches with `low`
confidence, as long as it is the only such program in the guide (HD and SD feeds of one channel
count once). Two league programs at kickoff on different channels give no match, and shows such
as "FBI: Most Wanted" never match on time alone. The matcher does not use Jellyfin's
`IsSports` flag, because many guide sources do not set it.

## Installation

1. In HACS, add this repository as a custom repository of type **Integration**.
2. Install **Jellyfin Guide** and restart Home Assistant.
3. Go to **Settings → Devices & services → Add integration → Jellyfin Guide**.
4. Enter the Jellyfin URL (for example `http://jellyfin.local:8096`) and a Jellyfin API key.
   Create a key just for this integration in Jellyfin under **Dashboard → API Keys**.
5. Pick your TeamTracker sensors (see below). You can leave them empty and add them later from
   **Configure**.

To point the integration at a new address for the same server, use **Reconfigure**. If
Jellyfin refuses the key, Home Assistant asks for a new one.

### Teams and channels

A built-in team map covers every MLB, NBA, NHL and NFL team, keyed by the `league` and
`team_abbr` attributes of the TeamTracker sensor. For each team it knows the regional and local
channels that carry its games, and for each US market the local CBS, NBC, ABC, FOX and CW
stations. For an NFL team the channel is its conference's Sunday network (CBS for the AFC, FOX
for the NFC) in that market. The map is applied when the sensors update, so a release with newer
data reaches an existing install without changing any settings. Every entry in
`custom_components/jellyfin_guide/data/teams.json` names its source and a confidence:
`verified` (checked against a real guide), `likely` (from the source) or `unknown`.

- **TeamTracker sensors**: the teams to follow. Each gets its own sensor.
- **Home market**: whose local stations to use for network aliases. Keep "Each team's own market"
  unless you watch from another city, for example a Summit City fan who lives in Harbor City.
- **Additional channels** (optional): comma-separated channel names or call signs to add to the
  map's, for example `Metro Sports, Metro Sports 2, KXYZ`. A name must have the same words as the
  channel name without its country prefix and quality tag; a call sign matches `KXYZ-HD` or
  `KXYZ-TV`.
- **Additional network aliases** (optional): `CBS=KXYZ, NBC=KABC` adds a network or replaces the
  map's station for it.
- **Channel name overrides** (optional): one `channel=Display name` per line, where the channel
  is its full guide name or its Jellyfin channel id, for example
  `USA: SUMMIT SPORTS [720p]=Summit`. An override wins over the automatic name.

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
