"""Coordinator for the Proscenic M8 Pro (local Tuya protocol).

Based on its-tech-nik/Proscenic-Local-Vacuum-for-Home-Assistant v1.1.0 (written for the Q8),
adapted for the M8 Pro, which speaks a different dialect (see PROTOCOL.md):

* DPS 3 is the mode/command ("smart" starts, "chargego" docks), DPS 2 = False stops/pauses,
  DPS 5 is the status (smart_clean, standby, goto_charge, charging, ...).
* Battery, clean time and clean area only arrive inside base64 JSON messages pushed on DPS 102
  ({"data": {"elec": .., "cleanTime": .., "cleanArea": ..}}), now and then, and lifetime totals
  on DPS 107 (infoType 21009). A plain status poll doesn't return them.

So instead of polling, one background thread keeps a persistent connection open, listens for
pushes, and sends commands over the same socket (Tuya devices accept few local connections).
"""
from __future__ import annotations

import asyncio
import base64
from datetime import datetime, timedelta
import json
import logging
import queue
import threading
import time
from typing import Any

import tinytuya

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    CONF_DEVICE_ID,
    CONF_LOCAL_KEY,
    CONF_MAC,
    CONF_PROTOCOL_VERSION,
    DEFAULT_PROTOCOL_VERSION,
    DOMAIN,
    DPS_MODE,
    DPS_POWER_GO,
    DPS_STATUS,
    KEY_BATTERY,
    KEY_CLEAN_AREA,
    KEY_CLEAN_TIME,
    KEY_TOTAL_AREA,
    KEY_TOTAL_CLEANS,
    KEY_TOTAL_TIME,
    MODE_DOCK,
    MODE_SMART,
)
from .device import async_scan_lan

_LOGGER = logging.getLogger(__name__)

SOCKET_TIMEOUT = 2  # seconds; receive() returns empty after this, so commands are picked up quickly
HEARTBEAT_EVERY = 10  # seconds
STATUS_EVERY = 60  # seconds; re-read DPS 3/5 in case a push was missed
RECONNECT_DELAY = 10  # seconds
STALE_AFTER = 120  # seconds without any reply before the vacuum is shown unavailable
COMMAND_TIMEOUT = 15  # seconds
HOST_RESOLVE_COOLDOWN = timedelta(minutes=5)
NOISY_INFO_TYPES = {21011}  # map path, several a second while cleaning (only with the app open)
ROOM_LIST_INFO_TYPE = 21004  # sent when the app's map screen opens, usually inside a 30000 echo
ROOMS_STORE_VERSION = 1
# infoType 20001 is mostly live position ({"pos", "phi"}) but also carries the status report
# ({"elec", "cleanArea", "cleanTime", "mode"}), so it's read, just not logged when it's position only.

type ProscenicConfigEntry = ConfigEntry[ProscenicLocalCoordinator]


class ProscenicLocalCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Holds the latest values pushed by the vacuum."""

    config_entry: ProscenicConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ProscenicConfigEntry) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=30),  # only checks the connection is alive
        )
        self.device_id: str = entry.data[CONF_DEVICE_ID]
        self._host: str = entry.data[CONF_HOST]
        self._local_key: str = entry.data[CONF_LOCAL_KEY]
        self._protocol_version: float = float(
            entry.data.get(CONF_PROTOCOL_VERSION, DEFAULT_PROTOCOL_VERSION)
        )
        self.device_mac: str | None = None
        if raw_mac := entry.data.get(CONF_MAC):
            try:
                self.device_mac = format_mac(str(raw_mac))
            except ValueError:
                _LOGGER.warning("Invalid stored MAC ignored: %s", raw_mac)
        self._cache: dict[str, Any] = {}
        self._last_seen: float | None = None  # monotonic time of the last reply
        self._commands: queue.Queue[tuple[int, Any, asyncio.Future]] = queue.Queue()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_host_resolve_attempt: datetime | None = None
        # Rooms as named in the Proscenic app (event-loop side only), kept across restarts.
        self.rooms: list[dict[str, Any]] = []  # [{"id": 1, "name": "Kitchen"}, ...]
        self.map_id: int | None = None
        self.areas: list[Any] = []  # the room list's "value" field; possibly the app's custom areas
        self._store: Store[dict[str, Any]] = Store(
            hass, ROOMS_STORE_VERSION, f"{DOMAIN}.{self.device_id}.map"
        )

    # ------------------------------------------------------------------ lifecycle

    def start(self) -> None:
        """Start the background connection."""
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run, name=f"{DOMAIN}_{self.device_id[-6:]}", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        """Stop the background connection (it exits within a few seconds)."""
        self._stop.set()

    # ------------------------------------------------------------------ thread

    def _run(self) -> None:
        while not self._stop.is_set():
            device = None
            try:
                device = tinytuya.Device(
                    dev_id=self.device_id,
                    address=self._host,
                    local_key=self._local_key,
                    version=self._protocol_version,
                )
                device.set_socketPersistent(True)
                device.set_socketTimeout(SOCKET_TIMEOUT)
                self._check(device.status(), must_have_dps=True)
                last_hb = last_status = time.monotonic()
                while not self._stop.is_set():
                    try:
                        dps_id, value, fut = self._commands.get_nowait()
                    except queue.Empty:
                        pass
                    else:
                        result = device.set_value(dps_id, value)
                        ok = not _is_error(result)
                        if ok:
                            self._handle(result)
                        self.hass.loop.call_soon_threadsafe(_resolve, fut, ok, result)
                        continue

                    msg = device.receive()
                    if _is_error(msg):
                        self._check(msg)  # raises on connection errors, ignores timeouts
                    else:
                        self._handle(msg)

                    now = time.monotonic()
                    if now - last_status > STATUS_EVERY:
                        self._check(device.status(), must_have_dps=True)
                        last_status = last_hb = now
                    elif now - last_hb > HEARTBEAT_EVERY:
                        self._check(device.heartbeat())
                        last_hb = now
            except Exception as err:  # noqa: BLE001 - any failure means reconnect
                _LOGGER.debug("Vacuum connection to %s dropped: %s", self._host, err)
            finally:
                if device is not None:
                    try:
                        device.close()
                    except Exception:  # noqa: BLE001
                        pass
            self._stop.wait(RECONNECT_DELAY)

    def _check(self, msg: Any, must_have_dps: bool = False) -> None:
        """Handle a reply; raise if it says the connection is broken."""
        if _is_error(msg):
            code = str(msg.get("Err", ""))
            # 904 = no data (timeout) is normal while idle; anything else means reconnect.
            if code != "904":
                raise ConnectionError(f"{msg.get('Error')} ({code})")
            if must_have_dps:
                raise ConnectionError("No status reply")
            return
        self._handle(msg)

    def _handle(self, msg: Any) -> None:
        """Merge pushed values into the cache and notify HA when something changed."""
        if not isinstance(msg, dict):
            return
        self._last_seen = time.monotonic()
        dps = msg.get("dps")
        if not isinstance(dps, dict):
            return
        before = dict(self._cache)
        for key, value in dps.items():
            if key in ("102", "107") and isinstance(value, str):
                self._handle_json(key, value)
            else:
                self._cache[key] = value
        if self._cache != before:
            data = dict(self._cache)
            self.hass.loop.call_soon_threadsafe(self.async_set_updated_data, data)

    def _handle_json(self, key: str, value: str) -> None:
        try:
            message = json.loads(base64.b64decode(value))
        except (ValueError, TypeError):
            return
        info_type = message.get("infoType")
        data = message.get("data")
        if not isinstance(data, dict):
            return
        # The room list goes to the event loop. It usually arrives inside a 30000 command echo.
        if info_type == 30000:
            for cmd in data.get("cmds") or []:
                if isinstance(cmd, dict) and cmd.get("infoType") == ROOM_LIST_INFO_TYPE and isinstance(cmd.get("data"), dict):
                    self._to_loop(cmd["data"])
        if info_type == ROOM_LIST_INFO_TYPE:
            self._to_loop(data)
        if info_type in NOISY_INFO_TYPES:
            return
        if not (info_type == 20001 and "elec" not in data):
            _LOGGER.debug("DPS %s infoType %s: %s", key, info_type, sorted(data))
        if "elec" in data:
            self._cache[KEY_BATTERY] = data["elec"]
        if "cleanArea" in data:
            self._cache[KEY_CLEAN_AREA] = data["cleanArea"]
        if "cleanTime" in data:
            self._cache[KEY_CLEAN_TIME] = round(data["cleanTime"] / 60)  # seconds -> minutes
        if info_type == 21009:  # lifetime totals
            if "counts" in data:
                self._cache[KEY_TOTAL_CLEANS] = data["counts"]
            if "sweepArea" in data:
                self._cache[KEY_TOTAL_AREA] = data["sweepArea"]
            if "time" in data:
                self._cache[KEY_TOTAL_TIME] = round(data["time"] / 3600, 1)  # seconds -> hours

    def _to_loop(self, data: dict[str, Any]) -> None:
        self.hass.loop.call_soon_threadsafe(self._on_room_list, data)

    # ------------------------------------------------------------------ rooms (event loop)

    async def async_load_rooms(self) -> None:
        """Restore the room list saved before a restart."""
        stored = await self._store.async_load() or {}
        self.rooms = stored.get("rooms", [])
        self.map_id = stored.get("map_id")
        self.areas = stored.get("areas", [])

    @callback
    def apply_room_list(self, data: dict[str, Any]) -> None:
        """Apply a room list fetched some other way (the cloud refresh in the options flow)."""
        self._on_room_list(data)

    @callback
    def _on_room_list(self, data: dict[str, Any]) -> None:
        rooms = [
            {"id": r["id"], "name": str(r.get("name") or f"Room {r['id']}")}
            for r in data.get("autoAreaValue") or []
            if isinstance(r, dict) and isinstance(r.get("id"), int)
        ]
        map_id = data.get("mapId")
        areas = data.get("value") if isinstance(data.get("value"), list) else self.areas
        if not rooms or (rooms == self.rooms and map_id == self.map_id and areas == self.areas):
            return
        _LOGGER.debug("Rooms: %s (map %s), areas: %s", rooms, map_id, areas)
        self.rooms = sorted(rooms, key=lambda r: r["id"])
        self.map_id = map_id if isinstance(map_id, int) else self.map_id
        self.areas = areas
        self._store.async_delay_save(
            lambda: {"rooms": self.rooms, "map_id": self.map_id, "areas": self.areas}, 1
        )
        self.async_update_listeners()

    @property
    def cleanable_areas(self) -> list[dict[str, Any]]:
        """Areas drawn in the app that can be cleaned (no-go zones and walls left out)."""
        return [
            {"id": a["id"], "name": str(a.get("name") or f"Area {a['id']}")}
            for a in self.areas
            if isinstance(a, dict) and isinstance(a.get("id"), int)
            and a.get("active") == "normal" and not a.get("wall")
        ]

    def resolve_targets(self, targets: list[Any]) -> tuple[list[int], list[int]]:
        """Turn room/area names or ids into (room ids, area ids)."""
        areas = self.cleanable_areas
        area_ids = {a["id"] for a in areas}
        rooms_by_name = {r["name"].casefold(): r["id"] for r in self.rooms}
        areas_by_name = {a["name"].casefold(): a["id"] for a in areas}
        room_ids: list[int] = []
        found_areas: list[int] = []
        for target in targets:
            text = str(target).strip()
            if text.isdigit():
                (found_areas if int(text) in area_ids else room_ids).append(int(text))
            elif text.casefold() in rooms_by_name:
                room_ids.append(rooms_by_name[text.casefold()])
            elif text.casefold() in areas_by_name:
                found_areas.append(areas_by_name[text.casefold()])
            else:
                known = ", ".join([r["name"] for r in self.rooms] + [a["name"] for a in areas])
                raise HomeAssistantError(
                    f"Unknown room or area '{target}'. Known: {known or 'none yet'}"
                )
        return room_ids, found_areas

    async def async_clean_rooms(
        self, rooms: list[Any], map_id: int | None = None, dps: str = "102"
    ) -> None:
        """Clean only the given rooms or areas, with the command the Proscenic app sends.

        Rooms go in segmentId with cleanId [-3]; app-drawn areas go in cleanId with no segments
        (found by testing, 8 Dec 2026). Mixing the two hasn't been tested, so it's refused.
        """
        room_ids, area_ids = self.resolve_targets(rooms)
        if not room_ids and not area_ids:
            raise HomeAssistantError("No rooms or areas given")
        if room_ids and area_ids:
            raise HomeAssistantError("Clean rooms and areas separately")
        if map_id is None:
            map_id = self.map_id if self.map_id is not None else -1
        select = (
            {"cleanId": area_ids, "extraAreas": [], "mapId": map_id, "segmentId": []}
            if area_ids
            else {"cleanId": [-3], "extraAreas": [], "mapId": map_id, "segmentId": room_ids}
        )
        message = {
            "infoType": 30000,
            "data": {
                "cmds": [
                    {"infoType": 21023, "data": select},
                    {"infoType": 21005, "data": {"mode": "reAppointClean"}},
                ],
                "mainCmds": [21005],
            },
            "message": "ok",
        }
        payload = base64.b64encode(json.dumps(message, separators=(",", ":")).encode()).decode()
        _LOGGER.debug("Clean %s (map %s) on DPS %s", select, map_id, dps)
        await self._async_send(dps, payload)

    # ------------------------------------------------------------------ HA side

    async def _async_update_data(self) -> dict[str, Any]:
        """Report the cached values, or fail if the vacuum stopped answering."""
        self.start()
        # First refresh: give the connection a moment to come up.
        for _ in range(20):
            if self._last_seen is not None:
                break
            await asyncio.sleep(0.5)
        if self._last_seen is not None and time.monotonic() - self._last_seen < STALE_AFTER:
            self._last_host_resolve_attempt = None
            return dict(self._cache)
        await self._async_try_resolve_host()
        raise UpdateFailed(f"No reply from vacuum at {self._host}")

    async def _async_try_resolve_host(self) -> None:
        """Look for the vacuum on the LAN in case its IP changed (at most every 5 minutes)."""
        now = dt_util.utcnow()
        if (
            self._last_host_resolve_attempt is not None
            and now - self._last_host_resolve_attempt < HOST_RESOLVE_COOLDOWN
        ):
            return
        self._last_host_resolve_attempt = now
        for found in await async_scan_lan(self.hass, self.device_id):
            if found.device_id != self.device_id or found.ip == self._host:
                continue
            _LOGGER.warning("Vacuum moved: %s -> %s", self._host, found.ip)
            self._host = found.ip  # the thread picks this up on its next reconnect
            self.hass.config_entries.async_update_entry(
                self.config_entry, data={**self.config_entry.data, CONF_HOST: found.ip}
            )
            return

    async def _async_send(self, dps_id: str, value: Any) -> None:
        fut: asyncio.Future = self.hass.loop.create_future()
        self._commands.put((int(dps_id), value, fut))
        try:
            ok, result = await asyncio.wait_for(fut, COMMAND_TIMEOUT)
        except TimeoutError as err:
            raise HomeAssistantError("The vacuum didn't respond") from err
        if not ok:
            raise HomeAssistantError(f"The vacuum rejected the command: {result}")

    async def async_start_cleaning(self) -> None:
        """Start a whole-house smart clean."""
        await self._async_send(DPS_MODE, MODE_SMART)

    async def async_pause(self) -> None:
        """Stop/pause cleaning where it is."""
        await self._async_send(DPS_POWER_GO, False)

    async def async_return_home(self) -> None:
        """Go back to the dock."""
        await self._async_send(DPS_MODE, MODE_DOCK)

    @property
    def status(self) -> str | None:
        """Raw status (DPS 5)."""
        return self.data.get(DPS_STATUS) if self.data else None


def _is_error(msg: Any) -> bool:
    return isinstance(msg, dict) and ("Err" in msg or "Error" in msg)


def _resolve(fut: asyncio.Future, ok: bool, result: Any) -> None:
    if not fut.done():
        fut.set_result((ok, result))
