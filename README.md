# Proscenic M8 Pro (Local) for Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Control a **Proscenic M8 Pro** robot vacuum from Home Assistant over your local network:

- **Controls:** start, pause and send it to the dock.
- **Room cleaning:** clean single rooms or areas you've drawn in the Proscenic app.
- **Readings:** battery, the last clean's time and area, and lifetime totals.

Commands and status updates go straight to the vacuum on your network, with no cloud involved. You only need the
Proscenic cloud login twice: once during setup to get the vacuum's local key, and to refresh the list of areas
(see [Rooms and areas](#rooms-and-areas)).

You keep using the Proscenic app for maps, naming rooms and drawing areas.

> This is an adaptation of [its-tech-nik/Proscenic-Local-Vacuum-for-Home-Assistant](https://github.com/its-tech-nik/Proscenic-Local-Vacuum-for-Home-Assistant),
> which was written for the Proscenic Q8. The M8 Pro speaks a different dialect of the protocol, so this version
> only supports the M8 Pro. If you have a Q8, use the original. The two can be installed side by side.

## What you get

| Entity | What it shows |
|---|---|
| `vacuum.<name>` | Cleaning / docked / returning / paused / idle; start, pause, return to dock. Attributes: `rooms`, `areas`, `battery_level`, `raw_status` |
| Battery | % |
| Clean time, Clean area | The current or last clean |
| Total cleans, Total area cleaned, Total cleaning time | Lifetime totals, as shown in the app |

There's also an action, `proscenic_m8_local.clean_rooms`, for cleaning particular rooms or areas.

It doesn't offer suction level, mop settings, consumables or the map image. The M8 Pro doesn't send these over
the local connection, or they haven't been worked out yet. See [PROTOCOL.md](PROTOCOL.md).

## Installation

### HACS

1. In HACS, open the menu (⋮) → **Custom repositories**.
2. Add `https://github.com/JedRoughley/proscenic-m8-local` with type **Integration**.
3. Find **Proscenic M8 Pro (Local)**, download it, then restart Home Assistant.

### Manually

Copy `custom_components/proscenic_m8_local` into your Home Assistant `config/custom_components/` folder and restart.

## Setup

**Settings → Devices & services → Add integration → Proscenic M8 Pro (Local)**, then either:

- **Log in with the Proscenic app account** (easiest): pick your vacuum and confirm its IP address. The login is only used
  to read the vacuum's local key and isn't stored.
- **Enter device ID and local key manually**: if you already have them, for example from the
  [tinytuya wizard](https://github.com/jasonacox/tinytuya#setup-wizard---getting-local-keys).

Notes:

- **IP address:** give the vacuum a fixed IP address in your router. The integration looks for it again if the address changes, but a fixed one is more reliable.
- **Protocol version:** leave it at 3.3.

## Rooms and areas

**Rooms** are the rooms the vacuum divided your home into, renamed in the app as you like. The vacuum sends their
names when you open the map in the Proscenic app, so after renaming rooms, open the map in the app once.

**Areas** are the cleaning areas you draw in the app. The vacuum only reports these to the Proscenic cloud, so after
adding or changing an area:

1. Open the map in the Proscenic app.
2. In Home Assistant, go to **Settings → Devices & services → Proscenic M8 Pro (Local) → Configure**, enter your
   Proscenic login and submit. This logs in once, reads the latest room and area list, and doesn't store your login.

The configure step also picks up room names, so it's a quick way to sync everything. No-go zones are left out:
they're not something you can clean.

The vacuum entity's `rooms` and `areas` attributes show what Home Assistant knows about.

## Cleaning a room or an area

```yaml
action: proscenic_m8_local.clean_rooms
target:
  entity_id: vacuum.m8_pro
data:
  rooms: ["Kitchen", "Hall"]   # rooms, or areas, by name (or id)
```

- Several rooms can go in one clean. The vacuum picks the order, and docks when it's done.
- Areas work the same way, e.g. `rooms: ["Worktops"]`.
- Rooms and areas can't be mixed in one clean (it's untested), so run them as two cleans.

### Dashboard buttons

A simple set of buttons for a dashboard (replace the entity and names with yours):

```yaml
type: grid
columns: 4
square: false
cards:
  - type: button
    name: Kitchen
    icon: mdi:silverware-fork-knife
    tap_action:
      action: perform-action
      perform_action: proscenic_m8_local.clean_rooms
      target: { entity_id: vacuum.m8_pro }
      data: { rooms: ["Kitchen"] }
  - type: button
    name: Hall
    icon: mdi:door
    tap_action:
      action: perform-action
      perform_action: proscenic_m8_local.clean_rooms
      target: { entity_id: vacuum.m8_pro }
      data: { rooms: ["Hall"] }
```

## Troubleshooting

- **"Area unreachable" in the app:** usually the vacuum couldn't plan a route at that moment. Trying again normally
  works.
- **Rooms or areas missing or out of date:** open the map in the Proscenic app, then run **Configure** (see above).
- **Vacuum shows as unavailable:** check it's on your Wi-Fi and the IP address is right (**Reconfigure** on the
  integration). Only a few local connections are allowed at once, so close other local tools that talk to it.
- **Debug logs:**

  ```yaml
  logger:
    logs:
      custom_components.proscenic_m8_local: debug
  ```

## How it works

The M8 Pro pushes most of its data, rather than answering when asked. So the integration keeps one connection
open and listens, instead of polling. The protocol details, and what's known and unknown, are in
[PROTOCOL.md](PROTOCOL.md). Improvements and reports from other owners are welcome.

## Licence

MIT. See [LICENSE](LICENSE). Based on work by its-tech-nik.
