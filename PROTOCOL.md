# Proscenic M8 Pro: local protocol notes

These notes come from watching one M8 Pro on the local network (Tuya protocol 3.3, via
[tinytuya](https://github.com/jasonacox/tinytuya)), and from its message history in the Proscenic cloud.
They aren't from any official documentation. Ids, names and coordinates in the examples are made up. Where something was only tried once, it says so.

## Data points

| DP | Type | Meaning |
|---|---|---|
| 1 | bool | Unused here (the Q8's start flag) |
| 2 | bool | Writing `false` pauses or stops cleaning; the status becomes `standby` |
| 3 | str | Mode/command: write `smart` to start a whole-house clean, `chargego` to dock |
| 5 | str | Status: `smart_clean` (whole house), `cleaning` (rooms/areas), `standby`, `goto_charge`, `charging`, `charge_done` |
| 102 | base64 JSON | Messages and commands (below) |
| 107 | base64 JSON | Lifetime totals (infoType 21009) |
| 106, 108, 109 | base64 | Serial number, product key and device id |
| 110, 111 | int | Unknown (0 and about 6000) |

A plain status request returns DPs 1 to 5. Battery and statistics only arrive as pushed JSON messages,
so the integration keeps one connection open and listens. The vacuum accepts at least two local
connections at once.

## JSON messages (DP 102 / 107)

Each is base64-encoded JSON: `{"infoType": <n>, "data": {...}, "message": "ok"}`.

| infoType | Direction | Content |
|---|---|---|
| 20001 | vacuum → | Either live position `{pos: [x, y], phi, timeStamp}`, or a status report `{elec, elecReal, cleanArea, cleanTime (s), mode, subMode}` |
| 21004 | vacuum → | Room list (see below). Sent when the app's map screen opens, often inside a 30000 echo |
| 21009 | vacuum → | Totals `{counts, sweepArea (m²), mopArea, time (s)}`, on DP 107 |
| 21011 | vacuum → | Cleaning path `{pathID, startPos, pointCounts, posArray: [[x, y], ...], totalPoints}`. Only sent while the app has the map open |
| 21012 | vacuum → | Sent when a clean ends (no data) |
| 21015 | vacuum → | Consumables `{battery, filter, mainBrush, sensors, sideBrush}`, in seconds used |
| 30000 | both | Command wrapper `{cmds: [...], mainCmds or fastCmds: [...]}`; the vacuum echoes commands back as acks |
| 21003 | → vacuum | Area list (sent by the app when areas are saved, and before an area clean). Contents not seen: the local echo is just `{infoType: 21003, message: "ok"}` |
| 21005 | → vacuum | Clean mode, e.g. `{mode: "reAppointClean"}` |
| 21023 | → vacuum | What to clean (see below) |
| 21024 | → vacuum | Sent by the app with every room/area clean; contents unknown, and not needed |

Coordinates are in millimetres, with the dock near (0, 0).

### Room list (21004)

```json
{
  "mapId": 1700000000,
  "autoAreaValue": [
    {"id": 1, "name": "Kitchen", "tag": "1", "mode": "autolayer", "active": "normal",
     "vertexs": [[0, 0], [0, 0], [0, 0], [0, 0]], "wall": false, "appModel": "default"}
  ],
  "value": [
    {"id": 102, "name": "Worktops", "active": "normal", "mode": "default",
     "vertexs": [[1500, -300], [1500, 1200], [3000, 1200], [3000, -300]], "wall": false},
    {"id": 101, "name": "Pet bowls", "active": "forbid", "forbidType": "all", "vertexs": [...]}
  ]
}
```

- **`autoAreaValue`:** the rooms the vacuum detected. Ids are small integers. The `vertexs` are always zero.
- **`value`:** the areas drawn in the app. `active: normal` is a cleaning area; `active: forbid` is a no-go zone. Ids start at 101.
- **`mapId`:** was `-1` until areas were saved in the app, and a timestamp-like number after that.

Over the local connection the vacuum sends this message only sometimes, and the version with areas
never arrived locally in testing. It always reaches the cloud, though. The integration reads the
latest one from the cloud's message history (`tuya.m.smart.operate.all.log`, DP 102) when you run
**Configure**.

### Cleaning rooms or areas (21023 + 21005)

Sent on DP 102, wrapped in a 30000 command:

```json
{"infoType": 30000, "message": "ok", "data": {
  "cmds": [
    {"infoType": 21023, "data": {"cleanId": [-3], "extraAreas": [], "mapId": <mapId>, "segmentId": [2, 4]}},
    {"infoType": 21005, "data": {"mode": "reAppointClean"}}
  ],
  "mainCmds": [21005]}}
```

- **Rooms:** `cleanId: [-3]` and `segmentId: [room ids]`. Tested with each of four rooms. The status
  becomes `cleaning`, and the vacuum docks when it's done. Worked with `mapId: -1` while the vacuum
  reported -1.
- **Areas:** `cleanId: [area ids]` and `segmentId: []`, with the real `mapId`. Tested with one area.
  The app showed "area cleaning", and the vacuum went to the right place.
- **What didn't work for areas:**

  | Tried | Result |
  |---|---|
  | `segmentId: [102]` | the app said "area unreachable" and the vacuum docked |
  | `extraAreas: [102]` | ignored, even alongside a room |
  | `segmentId: [2, 102]` | cleaned room 2 only |
  | the full area object in `extraAreas` | not reached in testing |

- **Mixing rooms and areas** in one command hasn't been tried.

## Not available locally

- **Map image:** the floor plan never appears on the local connection. The path (21011) only does while the app has the map open.
- **Area shapes:** they're only in the cloud copy of the room list.
- **Suction level and mop settings:** not identified.
